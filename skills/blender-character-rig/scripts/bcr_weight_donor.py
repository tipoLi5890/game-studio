#!/usr/bin/env python3
"""bcr_weight_donor.py — carry another rig's skin weights onto the existing skeleton.

The fit route keeps the clip pack's skeleton as it is (names, parents, rest rotations), but weights
computed from position on that skeleton are limited. A rig bound by a solver (an Auto-Rig Pro export
from character-autorig, with twist and finger bones) usually weighs better. When both meshes come from
the same model in the same modelled pose (an A-pose), each target vertex takes the weights of the
nearest donor vertex, and the donor's bone names are folded onto the target's. The result serves as
the final skin and as the transport weights of the rest-pose bake.

usage (inside Blender):
    blender -b --factory-startup --python bcr_weight_donor.py -- \\
        --target A.blend [--target-object NAME] [--rig R.blend] [--armature NAME] \\
        --donor D.fbx|D.blend [--donor-object NAME] [--fold FOLD.json] [--map MAP.json] \\
        [--fingers fold|map] [--into I.blend [--into-object NAME]] --out OUT.blend [--report R.json] \\
        [--max-influences 4] [--min-weight 0.01] [--licence-source SOURCE]
    blender -b --factory-startup --python bcr_weight_donor.py -- --selftest
From Python inside Blender: run({"target": ..., "donor": ..., "out": ...}) returns the gate/1 report
(keys as the flags, with underscores).

Inputs:
  --target   the mesh in its modelled pose (default: the one with the most vertices); its world
             coordinates are what is matched.
  --rig      the .blend holding the target skeleton (default: the target's file); its deform bones are
             the bones weights may land on.
  --donor    a weighted mesh of the same model in the same pose (FBX or .blend); vertex count and order
             may differ (unwelded, reordered). Only groups naming a deform bone of the donor's armature
             count, when it has one.
  --fold     donor bone -> target bone (default: resources/arp_unity_fold.json, Auto-Rig Pro's Unity
             export onto the humanoid contract). JSON keys, all optional:
               donor_sides / target_sides  {"L": {"suffix": ".l"}, "R": {...}} (or "prefix"): how a side
                          is spelt in each skeleton
               exact      {donor name: target name}
               sided      {donor stem: target stem}: the same side on both, e.g. "arm_twist": "UpperArm"
               fingers    {"into": stem, "chains": {donor stem prefix: target finger stem}}: --fingers fold
                          folds every chain bone into `into`; --fingers map sends chain + N to finger N
                          (c_index2.l -> Index2.L), anything else in the chain still folds
               prefix     {donor name prefix: target name}: a batch fold, unsided target as written
             A target may be {"to": name, "tag": word}; tagged weight is reported as a folded share
             (finger folds are tagged "fingers"). Order: exact, sided, fingers, prefix. Many to one
             is a fold. "licence_source" names the source of weights made with that rig.
  --map      contract name -> actual bone name on the target (rest_gate's role map: {"bones": {contract:
             name | [candidates]}} or a contract_map report). With a map, a fold target the map does
             not name is unmapped; without one, the fold targets are the bone names.
  --into     the mesh that receives the groups (default: the target itself): same vertex count and order
             as the target, e.g. the fitted mesh beside its skeleton.
Frame: whatever both files share; the donor is moved so its bounding-box centre (X, Y) and lowest Z
meet the target's. Every length is a share of H, the target mesh's Z extent.

Weights per target vertex: the nearest donor vertex's groups, folded (summed per target bone); sorted
by weight (ties by bone name), the largest --max-influences kept, those under --min-weight dropped (the
largest stays when none reach it), normalised. Existing groups named after a target deform bone are
replaced, one group per deform bone; other groups are kept. The output is a new .blend (an input is
never overwritten), saved with relative_remap off so relative texture paths stay as written; no
modifier or parent is added.

Gates (gate/1, stdout and --report):
  donor.nearest_p95      p95 distance to the nearest donor vertex, after alignment; < 0.005 (x H)
  donor.unmapped         weighted donor groups with no fold, or folded onto a bone that is missing or not
                         deform; 0 (listed with the reason)
  donor.unweighted       target vertices with no weight; 0
  donor.max_influences   most groups on one vertex; <= --max-influences
  donor.weight_sum       largest |sum - 1| of a vertex's weights; < 1e-4
Report only: donor.empty_bones (deform bones that are no vertex's largest weight, listed),
  donor.folded_share (weight folded through a tagged rule, of all mapped weight, per tag),
  donor.source_max_influences, donor.source_vertices, donor.align_shift (x H).
licence_source / licence: --licence-source, else the fold file's; the territory of a known source.
transport: "donor".

Exit codes: 0 every gate passed; 2 a gate failed; 3 a file or object could not be read (nothing was
verified); 1 a usage error, a refused input (an output path that is an input, a vertex count that
differs, a bad fold file) or a failed selftest. bpy is imported where files are read.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tempfile

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import rest_gate as RG  # noqa: E402  (read_map, file and object helpers, the selftest figure)

TOOL = "bcr_weight_donor"
DEFAULT_FOLD = os.path.normpath(os.path.join(HERE, "..", "resources", "arp_unity_fold.json"))
NEAREST_MAX = 0.005
SUM_TOL = 1e-4
TERRITORY = {"auto-rig-pro": "worldwide"}   # art-asset-registry/reference/licences.md
CONTRACT_SIDES = {"L": {"suffix": ".L"}, "R": {"suffix": ".R"}}

Refused, Harness = RG.Refused, RG.Harness


# Between the shared:gate_margin markers: a copy of tools/shared-blocks/gate_margin.py;
# check-consistency keeps every copy equal.
# >>> shared:gate_margin
def gate_margin(value, limit, op=None):
    """A gate's signed distance to its limit (gate/1 `margin`, schemas/README.md): positive is safe,
    negative is failing, 0 sits on the limit. op "<=": (L - v) / |L|; ">=": (v - L) / |L|; "range"
    (limit [lo, hi]): min(v - lo, hi - v) / ((hi - lo) / 2). A zero |L| or hi - lo keeps the plain
    difference. With op None a string limit such as "<= 0.08" or ">= 0.9" gives both. None when the
    value or limit is a bool, a string, not finite, or the op is not known: write no margin then."""
    import math

    def num(x):
        if isinstance(x, bool) or not isinstance(x, (int, float)):
            return None
        return float(x) if math.isfinite(x) else None

    if op is None and isinstance(limit, str):
        s = limit.strip()
        for o in ("<=", ">="):
            if s.startswith(o):
                try:
                    op, limit = o, float(s[len(o):].strip())
                except ValueError:
                    return None
                break
    v = num(value)
    if v is None:
        return None
    if op == "range":
        if not isinstance(limit, (list, tuple)) or len(limit) != 2:
            return None
        lo, hi = num(limit[0]), num(limit[1])
        if lo is None or hi is None or hi < lo:
            return None
        d = min(v - lo, hi - v)
        half = (hi - lo) / 2
        m = d / half if half > 0 else d
    elif op in ("<=", ">="):
        lim = num(limit)
        if lim is None:
            return None
        d = lim - v if op == "<=" else v - lim
        m = d / abs(lim) if lim != 0 else d
    else:
        return None
    return round(m, 4) if math.isfinite(m) else None
# <<< shared:gate_margin


# ----------------------------------------------------------------------------- fold (pure python)

def _sides(spec, label):
    spec = spec or CONTRACT_SIDES
    out = {}
    for side in ("L", "R"):
        s = spec.get(side)
        if not isinstance(s, dict) or not (s.get("suffix") or s.get("prefix")):
            raise Refused(f"{label}.{side} needs a suffix or a prefix")
        out[side] = (s.get("prefix", ""), s.get("suffix", ""))
    return out


def _entry(v, where):
    if isinstance(v, str):
        return v, None
    if isinstance(v, dict) and isinstance(v.get("to"), str):
        return v["to"], v.get("tag")
    raise Refused(f"fold {where}: a target is a name or {{\"to\": name, \"tag\": word}}")


class Fold:
    """Donor bone name -> (contract or target name, tag) per the fold file's rules."""

    def __init__(self, data: dict, fingers: str = "fold"):
        if not isinstance(data, dict):
            raise Refused("the fold file is not a JSON object")
        self.licence_source = data.get("licence_source")
        self.dsides = _sides(data.get("donor_sides"), "donor_sides")
        self.tsides = _sides(data.get("target_sides"), "target_sides")
        self.exact = {k: _entry(v, f"exact.{k}") for k, v in (data.get("exact") or {}).items()}
        self.sided = {k: _entry(v, f"sided.{k}") for k, v in (data.get("sided") or {}).items()}
        self.prefix = sorted(((k, _entry(v, f"prefix.{k}")) for k, v in (data.get("prefix") or {}).items()),
                             key=lambda kv: -len(kv[0]))
        f = data.get("fingers") or {}
        self.finger_into = f.get("into")
        self.chains = sorted((f.get("chains") or {}).items(), key=lambda kv: -len(kv[0]))
        if self.chains and not self.finger_into:
            raise Refused("fold fingers: chains need an `into` stem")
        if fingers not in ("fold", "map"):
            raise Refused(f"--fingers {fingers}: fold or map")
        self.fingers = fingers

    def split(self, name):
        for side, (pre, suf) in self.dsides.items():
            if name.startswith(pre) and name.endswith(suf) and len(name) > len(pre) + len(suf):
                return name[len(pre):len(name) - len(suf)], side
        return name, None

    def join(self, stem, side):
        pre, suf = self.tsides[side]
        return pre + stem + suf

    def resolve(self, name):
        """(target name, tag) or (None, None)."""
        if name in self.exact:
            return self.exact[name]
        stem, side = self.split(name)
        if side:
            if stem in self.sided:
                to, tag = self.sided[stem]
                return self.join(to, side), tag
            for chain, finger in self.chains:
                if stem.startswith(chain):
                    m = re.fullmatch(re.escape(chain) + r"(\d+)", stem)
                    if self.fingers == "map" and m:
                        return self.join(f"{finger}{int(m.group(1))}", side), None
                    return self.join(self.finger_into, side), "fingers"
        for pre, (to, tag) in self.prefix:
            if name.startswith(pre):
                return to, tag
        return None, None


def load_fold(path, fingers):
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except OSError as e:
        raise Harness(f"cannot read the fold file {path}: {e}") from None
    except ValueError as e:
        raise Refused(f"{path}: not JSON: {e}") from None
    return Fold(data, fingers)


def resolve_bone(target, role_map, has_map, bones):
    """(bone, why): the target bone a fold target lands on, or None and the reason. bones: {name: deform}."""
    if has_map:
        if target not in role_map:
            return None, "not in --map"
        cands = role_map[target]
    else:
        cands = [target]
    deform = next((c for c in cands if bones.get(c)), None)
    if deform:
        return deform, None
    if any(c in bones for c in cands):
        return None, "not a deform bone"
    return None, "no such bone"


# ----------------------------------------------------------------------------- transfer (numpy)

def align_shift(target_co, donor_co):
    """Translation that puts the donor's box centre (X, Y) and lowest Z on the target's."""
    shift = (target_co.min(0) + target_co.max(0)) / 2 - (donor_co.min(0) + donor_co.max(0)) / 2
    shift[2] = target_co[:, 2].min() - donor_co[:, 2].min()
    return shift


def nearest(target_co, donor_co):
    from mathutils.kdtree import KDTree
    tree = KDTree(len(donor_co))
    for i, p in enumerate(donor_co):
        tree.insert(p, i)
    tree.balance()
    idx = np.empty(len(target_co), dtype=np.int64)
    dist = np.empty(len(target_co))
    for i, p in enumerate(target_co):
        _, j, d = tree.find(p)
        idx[i], dist[i] = j, d
    return idx, dist


def fold_weights(rows, columns, bones, limit, floor):
    """rows (n, g) donor weights picked per target vertex; columns[g] = target bone index or -1.
    -> (n, b) weights: summed per bone, top `limit` (ties by bone order), >= floor (or the largest), normalised."""
    n, nb = len(rows), len(bones)
    acc = np.zeros((n, nb))
    for g, b in enumerate(columns):
        if b >= 0:
            acc[:, b] += rows[:, g]
    order = np.argsort(-acc, axis=1, kind="stable")       # bones are sorted by name: ties by name
    keep = np.zeros_like(acc, dtype=bool)
    top = order[:, :limit]
    r = np.arange(n)[:, None]
    keep[r, top] = acc[r, top] >= floor
    first = order[:, 0]
    none = ~keep.any(axis=1) & (acc[np.arange(n), first] > 0)
    keep[np.arange(n)[none], first[none]] = True
    out = np.where(keep, acc, 0.0)
    tot = out.sum(axis=1, keepdims=True)
    return np.divide(out, tot, out=np.zeros_like(out), where=tot > 0)


# ----------------------------------------------------------------------------- files (bpy)

def _world(o):
    me = o.data
    co = np.empty(len(me.vertices) * 3)
    me.vertices.foreach_get("co", co)
    m = np.array(o.matrix_world)
    return co.reshape(-1, 3) @ m[:3, :3].T + m[:3, 3]


def _donor_armature(bpy, o):
    for m in o.modifiers:
        if m.type == 'ARMATURE' and m.object is not None:
            return m.object
    if o.parent is not None and o.parent.type == 'ARMATURE':
        return o.parent
    rigs = [x for x in bpy.data.objects if x.type == 'ARMATURE']
    return rigs[0] if len(rigs) == 1 else None


def load_donor(path, name):
    """World positions, the counted group names, their dense weights, groups set aside."""
    import bpy
    if not os.path.isfile(path):
        raise Harness(f"no such file: {path}")
    if path.lower().endswith(".fbx"):
        bpy.ops.wm.read_factory_settings(use_empty=True)
        try:
            bpy.ops.import_scene.fbx(filepath=path)
        except RuntimeError as e:
            raise Harness(f"cannot import {path}: {e}") from None
    else:
        RG._open(path)
    o = RG._pick(bpy, path, "MESH", name)
    rig = _donor_armature(bpy, o)
    deform = {b.name for b in rig.data.bones if b.use_deform} if rig else None
    names = {g.index: g.name for g in o.vertex_groups}
    counted = sorted(n for n in names.values() if deform is None or n in deform)
    col = {n: k for k, n in enumerate(counted)}
    W = np.zeros((len(o.data.vertices), len(counted)))
    weighted = set()
    for v in o.data.vertices:
        for ge in v.groups:
            n = names.get(ge.group)
            if ge.weight > 0 and n is not None:
                weighted.add(n)
                if n in col:
                    W[v.index, col[n]] = ge.weight
    return {"object": o.name, "armature": rig.name if rig else None, "co": _world(o), "groups": counted,
            "W": W, "ignored": sorted(weighted - set(counted))}


def load_bones(path, name):
    import bpy
    RG._open(path)
    rig = RG._pick(bpy, path, "ARMATURE", name)
    return rig.name, {b.name: bool(b.use_deform) for b in rig.data.bones}


def write_groups(o, bones, weights):
    """Replace the groups named after `bones` with these weights; other groups stay."""
    for g in list(o.vertex_groups):
        if g.name in bones:
            o.vertex_groups.remove(g)
    groups = [o.vertex_groups.new(name=b) for b in bones]
    rows, cols = np.nonzero(weights)
    for i, b in zip(rows.tolist(), cols.tolist()):
        groups[b].add([i], float(weights[i, b]), 'REPLACE')
    o.data.update()


def read_groups(o, bones):
    """Per vertex {bone: weight} over the groups named in `bones`, as stored."""
    names = {g.index: g.name for g in o.vertex_groups if g.name in bones}
    return [{names[ge.group]: ge.weight for ge in v.groups if ge.group in names and ge.weight > 0}
            for v in o.data.vertices]


# ----------------------------------------------------------------------------- report

def _r(v, digits=6):
    return None if v is None else round(float(v), digits) + 0.0


def harness_report(why):
    return {"schema": "gate/1", "tool": TOOL, "pass": False, "verdict": "harness", "error": why, "gates": [],
            "transport": "donor"}


def refused_report(why):
    return {"schema": "gate/1", "tool": TOOL, "pass": False, "verdict": "failed", "refused": why, "gates": [],
            "transport": "donor"}


def _ceiling(name, v, limit, passed, **extra):
    g = {"name": name, "value": v, "limit": limit, "pass": bool(passed), "margin": gate_margin(v, limit, "<=")}
    g.update(extra)
    return g


def _report_only(name, v, **extra):
    g = {"name": name, "value": v, "limit": None, "pass": True, "report_only": True}
    g.update(extra)
    return g


def exit_code(rep):
    if rep.get("pass") is True:
        return 0
    if "refused" in rep:
        return 1
    if "error" in rep:
        return 3
    return 2


# ----------------------------------------------------------------------------- run

def _params(params):
    base = vars(parser().parse_args([]))
    base.update(params if isinstance(params, dict) else vars(params))
    return argparse.Namespace(**base)


def _same(a, b):
    return bool(a and b) and os.path.realpath(a) == os.path.realpath(b)


def run(params) -> dict:
    """The gate/1 report of one transfer (params: a dict keyed as the flags, or the parsed flags)."""
    a = _params(params)
    if not a.target or not a.donor or not a.out:
        return refused_report("target, donor and out are required")
    inputs = [a.target, a.donor, a.rig, a.into, a.fold, a.map]
    if any(_same(a.out, p) for p in inputs):
        return refused_report(f"--out {a.out} is an input: write a new file")
    if a.max_influences < 1 or not (0 <= a.min_weight < 1):
        return refused_report("--max-influences >= 1 and 0 <= --min-weight < 1")
    fold_path = a.fold or DEFAULT_FOLD
    try:
        fold = load_fold(fold_path, a.fingers)
        role_map = RG.read_map(a.map)
    except Refused as e:
        return refused_report(str(e))
    except Harness as e:
        return harness_report(str(e))
    except (OSError, ValueError) as e:
        return harness_report(f"cannot read an input: {e}")

    try:
        donor = load_donor(a.donor, a.donor_object)
        rig_name, bones = load_bones(a.rig or a.target, a.armature)
        import bpy
        RG._open(a.target)
        tobj = RG._pick(bpy, a.target, "MESH", a.target_object)
        tco = _world(tobj)
        target_name = tobj.name
        if a.into and not _same(a.into, a.target):
            RG._open(a.into)
            obj = RG._pick(bpy, a.into, "MESH", a.into_object)
        else:
            obj = RG._pick(bpy, a.target, "MESH", a.into_object or target_name)
    except Harness as e:
        return harness_report(str(e))
    if len(obj.data.vertices) != len(tco):
        return refused_report(f"{obj.name} has {len(obj.data.vertices)} vertices, the target {len(tco)}")
    H = float(tco[:, 2].max() - tco[:, 2].min())
    if H <= 0:
        return refused_report("the target mesh has no height")
    if not len(donor["co"]):
        return refused_report("the donor mesh has no vertices")

    deform = sorted(n for n, d in bones.items() if d)
    bindex = {n: k for k, n in enumerate(deform)}
    weighted_count = (donor["W"] > 0).sum(axis=0)
    columns, tags, unmapped, folds = [], [], [], {}
    for g, name in enumerate(donor["groups"]):
        to, tag = fold.resolve(name)
        bone, why = (None, "no fold rule") if to is None else resolve_bone(to, role_map, bool(a.map), bones)
        columns.append(bindex[bone] if bone else -1)
        tags.append(tag if bone else None)
        if bone:
            folds.setdefault(bone, []).append(name)
        elif weighted_count[g]:
            unmapped.append({"group": name, "to": to, "why": why, "vertices": int(weighted_count[g]),
                             "weight": _r(donor["W"][:, g].sum(), 3)})

    shift = align_shift(tco, donor["co"])
    idx, dist = nearest(tco, donor["co"] + shift)
    rows = donor["W"][idx]
    W = fold_weights(rows, columns, deform, a.max_influences, a.min_weight)
    mapped = np.array([c >= 0 for c in columns], dtype=bool)
    total = float(rows[:, mapped].sum()) if mapped.any() else 0.0
    share = {}
    for t in sorted({t for t in tags if t}):
        sel = np.array([x == t for x in tags], dtype=bool)
        share[t] = _r(rows[:, sel].sum() / total) if total > 0 else None

    write_groups(obj, deform, W)
    stored = read_groups(obj, set(deform))
    unweighted = sum(1 for x in stored if not x)
    most = max((len(x) for x in stored), default=0)
    sum_err = max((abs(sum(x.values()) - 1.0) for x in stored if x), default=0.0)
    dominant = {n: 0 for n in deform}
    for x in stored:
        if x:
            dominant[max(x, key=x.get)] += 1
    empty = [n for n in deform if not dominant[n]]
    src_most = int((donor["W"] > 0).sum(axis=1).max()) if donor["W"].size else 0
    p95 = float(np.percentile(dist, 95)) / H
    if os.path.dirname(os.path.abspath(a.out)):
        os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    # relative_remap off: the target's relative texture paths stay as written, wherever OUT lies
    bpy.ops.wm.save_as_mainfile(filepath=os.path.abspath(a.out), relative_remap=False)

    gates = [
        _ceiling("donor.nearest_p95", _r(p95), NEAREST_MAX, p95 < NEAREST_MAX),
        _ceiling("donor.unmapped", len(unmapped), 0, not unmapped, groups=[u["group"] for u in unmapped]),
        _ceiling("donor.unweighted", unweighted, 0, unweighted == 0),
        _ceiling("donor.max_influences", most, a.max_influences, most <= a.max_influences),
        _ceiling("donor.weight_sum", _r(sum_err, 8), SUM_TOL, sum_err < SUM_TOL),
        _report_only("donor.empty_bones", len(empty), bones=empty),
        _report_only("donor.folded_share", _r(sum(v for v in share.values() if v)), by_tag=share),
        _report_only("donor.source_max_influences", src_most),
        _report_only("donor.source_vertices", len(donor["co"])),
        _report_only("donor.align_shift", _r(float(np.linalg.norm(shift)) / H), shift=[_r(x / H) for x in shift]),
    ]
    ok = all(g["pass"] for g in gates)
    source = a.licence_source or fold.licence_source
    warnings = []
    licence = None
    if source:
        licence = {"source": source}
        if source in TERRITORY:
            licence["territory"] = TERRITORY[source]
        else:
            warnings.append(f"licence source {source}: territory not known here; record it in the registry")
    return {
        "schema": "gate/1", "tool": TOOL, "pass": ok, "verdict": "green" if ok else "failed",
        "transport": "donor", "licence_source": source, "licence": licence,
        "height": _r(H), "units": "share of height H",
        "target": {"object": target_name, "vertices": len(tco), "armature": rig_name, "deform_bones": len(deform)},
        "written": {"object": obj.name, "out": os.path.abspath(a.out)},
        "donor": {"object": donor["object"], "armature": donor["armature"], "vertices": len(donor["co"]),
                  "groups": len(donor["groups"]), "ignored_groups": donor["ignored"]},
        "params": {"fold": os.path.basename(fold_path), "map": bool(a.map), "fingers": a.fingers,
                   "max_influences": a.max_influences, "min_weight": a.min_weight},
        "nearest": {"p50": _r(np.median(dist) / H), "p95": _r(p95), "max": _r(dist.max() / H)},
        "folds": folds, "unmapped": unmapped, "dominant_vertices": dominant,
        "warnings": warnings, "gates": gates,
    }


# ----------------------------------------------------------------------------- selftest

ARP_RENAME = {"Hips": "root.x", "Chest": "spine_02.x", "Head": "head.x"}


def _donor_weights(fig):
    """ARP-named weights on the figure: twist shares on the limbs, fingers on the hand, a five-bone band
    on the chest, a tiny share under --min-weight on the head."""
    co, side, t = fig["co"], fig["side"], fig["t"]
    s = fig["height"] / RG.FIG_H
    ua, fa, _ = (x * s for x in RG.FIG_LEN)
    n = len(co)
    w = {}

    def put(name, sel, val):
        w.setdefault(name, np.zeros(n))[sel] = val

    body = side == 0
    z = co[:, 2]
    put("root.x", body & (z < 1.0 * s), 1.0)
    chest = body & (z >= 1.0 * s) & (z < 1.47 * s)
    put("spine_02.x", chest, 1.0)
    band = chest & (z >= 1.30 * s) & (z < 1.38 * s) & (np.abs(co[:, 0]) < 0.08 * s)
    for name, v in (("root.x", 0.30), ("spine_02.x", 0.25), ("head.x", 0.20), ("shoulder.l", 0.13),
                    ("shoulder.r", 0.12)):
        put(name, band, v)
    head = body & (z >= 1.47 * s)
    put("head.x", head, 0.995)
    put("spine_02.x", head, 0.005)
    for sd, sign in (("l", 1.0), ("r", -1.0)):
        arm = side == sign
        top = arm & (t <= 0.04 * s)
        put(f"shoulder.{sd}", top, 0.2)
        put(f"arm_stretch.{sd}", top, 0.5)
        put(f"arm_twist.{sd}", top, 0.3)
        up = arm & (t > 0.04 * s) & (t <= ua)
        f = 0.4 * t[up] / ua
        put(f"arm_stretch.{sd}", up, 1 - f)
        put(f"arm_twist.{sd}", up, f)
        fore = arm & (t > ua) & (t <= ua + fa)
        f = 0.4 * (t[fore] - ua) / fa
        put(f"forearm_stretch.{sd}", fore, 1 - f)
        put(f"forearm_twist.{sd}", fore, f)
        hand = arm & (t > ua + fa)
        put(f"hand.{sd}", hand, 0.5)
        put(f"c_index1.{sd}", hand, 0.3)
        put(f"c_thumb1.{sd}", hand, 0.2)
    return w


def _write_donor(path, fig, weights, scale=1.0, extra_bones=()):
    """The figure unwelded (every face its own corners), reordered, on an object turned, scaled and moved;
    in world space the figure scaled by `scale` about its feet and shifted, with an ARP-named armature."""
    import bpy
    from mathutils import Matrix
    bpy.ops.wm.read_factory_settings(use_empty=True)
    corners = [i for f in fig["faces"] for i in f]
    perm = np.random.default_rng(3).permutation(len(corners))
    inv = np.argsort(perm)
    src = np.array(corners)[perm]                    # donor vertex k is figure vertex src[k]
    faces, k = [], 0
    for f in fig["faces"]:
        faces.append(tuple(int(inv[k + j]) for j in range(len(f))))
        k += len(f)
    world = fig["co"][src] * scale + np.array([0.12, -0.07, 0.05])
    M = Matrix.Translation((0.3, -0.2, 0.1)) @ Matrix.Rotation(0.5, 4, 'Z') @ Matrix.Scale(0.5, 4)
    local = np.array(M.inverted())
    co = world @ local[:3, :3].T + local[:3, 3]
    me = bpy.data.meshes.new("DonorBody")
    me.from_pydata([tuple(map(float, p)) for p in co], [], faces)
    me.update()
    obj = bpy.data.objects.new("DonorBody", me)
    bpy.context.scene.collection.objects.link(obj)
    obj.matrix_world = M
    arm = bpy.data.armatures.new("DonorRig")
    rig = bpy.data.objects.new("DonorRig", arm)
    bpy.context.scene.collection.objects.link(rig)
    bpy.context.view_layer.objects.active = rig
    bpy.ops.object.mode_set(mode='EDIT')
    for i, name in enumerate(["c_traj", *weights, *extra_bones]):
        eb = arm.edit_bones.new(name)
        eb.head, eb.tail = (0.0, 0.0, 0.01 * i), (0.0, 0.0, 0.01 * i + 0.05)
    bpy.ops.object.mode_set(mode='OBJECT')
    mod = obj.modifiers.new("Armature", 'ARMATURE')
    mod.object = rig
    for name, v in weights.items():
        g = obj.vertex_groups.new(name=name)
        for kk in np.nonzero(v[src] > 0)[0]:
            g.add([int(kk)], float(v[src][kk]), 'REPLACE')
    bpy.ops.wm.save_as_mainfile(filepath=path, relative_remap=False)


def selftest() -> int:
    import contextlib
    import io
    checks, failed, notes = 0, [], {}

    def ok(name, cond):
        nonlocal checks
        checks += 1
        if not cond:
            failed.append(name)

    def gate(rep, name):
        return next((g for g in rep.get("gates", []) if g["name"] == name), {})

    tmp = tempfile.mkdtemp(prefix="weight_donor_")
    fig = RG.figure()
    s = fig["height"] / RG.FIG_H
    rename = {"UpperArm.L": "upperarm_l", "UpperArm.R": "upperarm_r", "Hips": "pelvis"}
    mapfile = os.path.join(tmp, "map.json")
    with open(mapfile, "w", encoding="utf-8") as fh:
        bones = {b: ["missing_" + rename.get(b, b), rename.get(b, b)] for b in fig["joints_modelled"]}
        bones.update({f"{f}1.{sd}": f"{f.lower()}_01_{sd.lower()}" for f in ("Index", "Thumb") for sd in "LR"})
        json.dump({"bones": bones}, fh)
    target = os.path.join(tmp, "target.blend")
    old = {**fig["weights"], "Mask": (fig["side"] == 0).astype(float)}
    RG.write_blend(target, fig["co"], fig["faces"], joints=fig["joints_modelled"], weights=old, rename=rename)
    dw = _donor_weights(fig)
    donor = os.path.join(tmp, "donor.blend")
    _write_donor(donor, fig, dw)

    def go(**kw):
        p = {"target": target, "donor": donor, "map": mapfile, "out": os.path.join(tmp, "out.blend")}
        p.update(kw)
        rep = run(p)
        return exit_code(rep), rep

    # 1. same figure, unwelded and reordered, moved: every gate passes
    code, rep = go()
    notes["normal"] = {g["name"]: g["value"] for g in rep["gates"]}
    ok("normal: exit 0", code == 0)
    ok("normal: nearest ~ 0", gate(rep, "donor.nearest_p95").get("value", 1) < 1e-5)
    ok("normal: the box alignment undoes the shift",
       np.allclose(gate(rep, "donor.align_shift").get("shift", [0, 0, 0]), np.array([-0.12, 0.07, -0.05]) / 1.7,
                   atol=1e-5))
    ok("normal: at most 4 influences", gate(rep, "donor.max_influences").get("value") == 4)
    ok("normal: the unweighted c_traj is not unmapped", gate(rep, "donor.unmapped").get("value") == 0)
    ok("normal: twist and fingers folded", (gate(rep, "donor.folded_share").get("by_tag") or {}).get("twist", 0) > 0
       and (gate(rep, "donor.folded_share").get("by_tag") or {}).get("fingers", 0) > 0)
    ok("normal: licence", rep.get("licence_source") == "auto-rig-pro"
       and rep.get("licence") == {"source": "auto-rig-pro", "territory": "worldwide"} and rep["transport"] == "donor")
    ok("normal: donor read (source influences, vertices)", gate(rep, "donor.source_max_influences").get("value") == 5
       and gate(rep, "donor.source_vertices").get("value") == sum(len(f) for f in fig["faces"]))
    import bpy
    bpy.ops.wm.open_mainfile(filepath=os.path.join(tmp, "out.blend"))
    body = bpy.data.objects["Body"]
    deform = {b.name for b in bpy.data.objects["Rig"].data.bones}
    w = read_groups(body, deform)
    top = np.nonzero((fig["side"] == 1) & (fig["t"] > 0.01 * s) & (fig["t"] <= 0.04 * s))[0]
    v = int(top[0])
    exp = {"upperarm_l": (dw["arm_stretch.l"][v] + dw["arm_twist.l"][v]), "Shoulder.L": dw["shoulder.l"][v]}
    ok("normal: upper arm = stretch + twist at a shoulder vertex",
       set(w[v]) == set(exp) and all(abs(w[v][k] - exp[k]) < 1e-6 for k in exp))
    band = np.nonzero(dw.get("shoulder.r", np.zeros(1)) == 0.12)[0]
    b0 = int(band[0])
    ok("normal: a five-bone vertex keeps the four largest, normalised",
       set(w[b0]) == {"pelvis", "Chest", "Head", "Shoulder.L"} and abs(w[b0]["pelvis"] - 0.30 / 0.88) < 1e-6)
    hv = int(np.nonzero(dw["head.x"] == 0.995)[0][0])
    ok("normal: a share under --min-weight is dropped", w[hv] == {"Head": 1.0})
    mask = body.vertex_groups.get("Mask")
    ok("normal: a group that is no deform bone is kept", mask is not None)
    contract_sample("normal", rep)

    # relative texture paths: the output, saved in another folder, keeps them as the target wrote them
    textured = os.path.join(tmp, "textured.blend")
    bpy.ops.wm.open_mainfile(filepath=target)
    img = bpy.data.images.new("Skin", 4, 4)
    img.source, img.filepath, img.use_fake_user = "FILE", "//textures/skin.png", True
    bpy.ops.wm.save_as_mainfile(filepath=textured, relative_remap=False)
    code_t, _ = go(target=textured, out=os.path.join(tmp, "sub", "textured_out.blend"))
    bpy.ops.wm.open_mainfile(filepath=os.path.join(tmp, "sub", "textured_out.blend"))
    got = bpy.data.images.get("Skin")
    ok("relative texture path kept as written", code_t == 0 and got is not None
       and got.filepath == "//textures/skin.png")

    # 2. a donor at another scale: box alignment cannot pair the vertices
    off = os.path.join(tmp, "donor_scaled.blend")
    _write_donor(off, fig, dw, scale=0.9)
    code, rep = go(donor=off)
    notes["misaligned"] = {g["name"]: g["value"] for g in rep["gates"]}
    ok("misaligned: exit 2", code == 2)
    ok("misaligned: nearest_p95 fails", gate(rep, "donor.nearest_p95").get("pass") is False)
    contract_sample("misaligned", rep)

    # 3. a weighted group with no fold rule; and fingers mapped onto a target without finger bones
    extra = dict(dw)
    extra["breast.l"] = np.where((fig["side"] == 0) & (fig["co"][:, 2] > 1.2 * s) & (fig["co"][:, 0] > 0), 0.3, 0.0)
    extra["spine_02.x"] = np.where(extra["breast.l"] > 0, 0.7, dw["spine_02.x"])
    um = os.path.join(tmp, "donor_unmapped.blend")
    _write_donor(um, fig, extra)
    code, rep = go(donor=um)
    notes["unmapped"] = {g["name"]: g["value"] for g in rep["gates"]}
    ok("unmapped: exit 2", code == 2)
    ok("unmapped: the gate fails naming the group",
       gate(rep, "donor.unmapped").get("pass") is False and gate(rep, "donor.unmapped").get("groups") == ["breast.l"])
    contract_sample("unmapped", rep)
    code, rep = go(fingers="map")
    fingers = sorted(u["group"] for u in rep.get("unmapped", []))
    ok("fingers map: finger bones the target lacks are unmapped",
       code == 2 and fingers == ["c_index1.l", "c_index1.r", "c_thumb1.l", "c_thumb1.r"]
       and all(u["why"] == "no such bone" for u in rep["unmapped"]))
    code, rep = go(map=None)
    ok("no map: renamed target bones are unmapped", code == 2 and any(u["to"] == "UpperArm.L" for u in rep["unmapped"]))

    # 4. never overwrite an input
    code, rep = go(out=target)
    ok("overwrite: exit 1, refused", code == 1 and "refused" in rep)
    contract_sample("overwrite", rep)
    code, rep = go(out=donor)
    ok("overwrite donor: exit 1", code == 1)

    code, rep = go(donor=os.path.join(tmp, "nope.fbx"))
    ok("missing donor: exit 3, harness", code == 3 and rep["verdict"] == "harness")
    try:
        with contextlib.redirect_stderr(io.StringIO()):
            main(["--no-such-flag"])
        ok("usage error exits 1", False)
    except SystemExit as e:
        ok("usage error exits 1", e.code == 1)

    print(json.dumps({"selftest": "pass" if not failed else "fail", "checks": checks, "failed": failed,
                      "gate_values": notes}, indent=1))
    return 0 if not failed else 1


def contract_sample(case, doc):
    RG.contract_sample(TOOL, case, doc)


# ----------------------------------------------------------------------------- cli

class UsageParser(argparse.ArgumentParser):
    """Usage errors exit 1, never 2: here 2 is a gate verdict."""

    def error(self, message):
        self.print_usage(sys.stderr)
        self.exit(1, f"{self.prog}: error: {message}\n")


def parser():
    p = UsageParser(prog="bcr_weight_donor.py", description=__doc__.split("\n")[0],
                    formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--target", help="the .blend holding the mesh in its modelled pose")
    p.add_argument("--target-object", help="its mesh object (default: the one with the most vertices)")
    p.add_argument("--rig", help="the .blend holding the target skeleton (default: the target's file)")
    p.add_argument("--armature", help="its armature object (default: the only one)")
    p.add_argument("--donor", help="the weighted donor mesh: .fbx or .blend")
    p.add_argument("--donor-object", help="its mesh object (default: the one with the most vertices)")
    p.add_argument("--fold", help="donor bone -> target bone rules (default: resources/arp_unity_fold.json)")
    p.add_argument("--map", help="role map JSON (contract bone -> name or candidates) on top of the fold")
    p.add_argument("--fingers", choices=("fold", "map"), default="fold",
                   help="fold the fingers into the hand (default) or map them onto the target's finger bones")
    p.add_argument("--into", help="the .blend whose mesh receives the groups (default: the target's)")
    p.add_argument("--into-object", help="that mesh object (default: the one with the most vertices)")
    p.add_argument("--out", help="the new .blend written (never an input)")
    p.add_argument("--report", help="also write the gate/1 report here")
    p.add_argument("--max-influences", type=int, default=4)
    p.add_argument("--min-weight", type=float, default=0.01)
    p.add_argument("--licence-source", help="licence source of the donor's weights (default: the fold file's)")
    p.add_argument("--selftest", action="store_true")
    return p


def main(argv=None) -> int:
    if argv is None:
        argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    if argv[:1] == ["selftest"]:                        # `selftest` and `--selftest` are one command
        argv = ["--selftest", *argv[1:]]
    p = parser()
    a = p.parse_args(argv)
    if not a.selftest and not (a.target and a.donor and a.out):
        p.error("--target, --donor and --out are required")
    try:
        import bpy  # noqa: F401
    except ImportError:
        print(json.dumps(harness_report("run inside Blender: blender -b --python bcr_weight_donor.py -- ...")))
        return 1 if a.selftest else 3
    if a.selftest:
        return selftest()
    rep = run(a)
    text = json.dumps(rep, indent=1)
    if a.report:
        with open(a.report, "w", encoding="utf-8") as fh:
            fh.write(text + "\n")
    print(text)
    return exit_code(rep)


if __name__ == "__main__":
    code = main()
    sys.stdout.flush()
    sys.exit(code)
