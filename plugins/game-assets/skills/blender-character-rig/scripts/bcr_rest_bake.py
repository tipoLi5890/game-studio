#!/usr/bin/env python3
"""bcr_rest_bake.py — bake a mesh modelled in one pose into another skeleton's rest pose, skeleton untouched.

The fit route turns a mesh modelled in an A-pose into the T rest pose of the clip pack's skeleton once,
and that result is the bind shape. Positional weights blended linearly leave the outer deltoid on the
clavicle: the shoulder top sinks, and no weight set applied later lifts it (rest_gate measures it). The bake
is offline, so it does what a game skin cannot:

  handover   on the OUTER side of each shoulder the whole deltoid goes with the arm chain; the arm's share
             falls from 1 to 0 by the angle theta about the shoulder joint in the modelled arm's frontal
             plane (0 down the arm, 90 straight out of the deltoid, about 150 the shoulder top, 180+ toward
             the neck), smoothstep from T0 to T1 (--handover T0,T1). The armpit side keeps the transport
             weights, their arm share averaged --armpit-smooth times over mesh edges near the joint.
  blend      dual-quaternion blending of the per-bone rigid moves (--blend dqs): a vertex shared by two
             bones turns part of the way about the joint instead of cutting the corner; lbs is linear.
  relax      --relax passes of delta mush: smooth the baked mesh, add back the modelled detail (modelled
             minus its own smoothing) turned by each vertex's blended rotation.
  mask       only the upper body moves: the share of each vertex's weight on the upper bones, / 0.5 and
             smoothstepped. A vertex at mask 0 keeps the --base mesh's stored coordinates bit for bit; with
             no --base it takes the plain linear bake of the transport weights (reported as such).

The defaults (dqs, handover 100,200, armpit smooth 20, relax 4) are one tested combination, not constants
of anatomy: another body or arm angle is held by the gates, not by these numbers. When a gate fails, move the
handover first: too narrow (T1 - T0 small) squeezes a fold out over the shoulder top, too wide presses a dent
above the clavicle; then the armpit smoothing (a pinched web under the arm); relax last.

usage (inside Blender):
    blender -b --factory-startup --python bcr_rest_bake.py -- \\
        --modelled A.blend [--modelled-object NAME] \\
        --modelled-rig A_RIG.(blend|json) [--modelled-armature N] --rest-rig T_RIG.(blend|json) [--rest-armature N] \\
        [--weights W.blend [--weights-object NAME]] [--map MAP.json] [--upper B1,B2,...] \\
        [--blend dqs|lbs] [--handover 100,200|none] [--armpit-smooth 20] [--relax 4] \\
        [--base REST.blend [--base-object NAME]] --out OUT.blend [--report REPORT.json]
    blender -b --factory-startup --python bcr_rest_bake.py -- --selftest
or from Python inside Blender: `bcr_rest_bake.run({"modelled": ..., "modelled_rig": ..., "rest_rig": ...,
"out": ..., ...})` (keys are the flags with "_" for "-"; handover as "100,200", [100, 200] or None) returns the
report; `exit_code(report)` is the CLI's exit code.

Inputs:
  mesh       the modelled mesh (default: the one with the most vertices), world coordinates of its data
             (modifiers not applied). Frame: Z up, facing -Y, the character's left on +X, centred on X = 0
             between the shoulder joints. Every length is a share of H, its Z extent.
  rigs       two skeletons with the same deform bone names: one laid out on the modelled mesh, the target
             rest one. A .blend armature (bone matrix_local in world space, use_deform), or JSON
             {"bones": {name: {"head": [x, y, z], "rotation": 3x3 rows | "matrix": 4x4 rows, "parent": name,
             "deform": bool}}} (world space; the columns of the rotation are the bone's axes). Each bone's
             rigid move: R = rest rotation x modelled rotation^-1 (columns normalised, scale dropped),
             t = rest head - R x modelled head (head to head, so bone lengths may differ).
  weights    transport weights: the modelled mesh's vertex groups, or --weights (the largest mesh of that
             .blend, same vertex count). Groups that name no deform bone are dropped; deform bones with no
             weight do not move anything; a vertex with no kept weight stays put (mask 0). All reported.
  --map      role map as rest_gate reads it ({"bones": {contract: name | [candidates]}}); roles per side
             Shoulder, UpperArm, LowerArm, Hand are required; Chest, Neck, Head span the upper body.
  --upper    the upper-body bones by name, replacing the default: Chest, Neck, Head and both arm chains
             (clavicle to hand), with every descendant of those bones the rigs name (fingers).
  --base     an existing rest mesh, same topology (repairing a bake): it is also the file written out, so its
             rig, other objects and texture paths come along. Without it the modelled file is written out.
The output is the container file with only its mesh's vertex positions replaced (order, count, UVs,
materials, vertex groups, custom normals as they were), saved with relative_remap off. No input is
overwritten; the rigs are only read (their SHA-256 before and after is in the report).

Gates (gate/1, stdout and --report; default OUT with .json for .blend):
  fit.rest_notch, fit.rest_deltoid_drop, fit.vertex_order    rest_gate's measurement of the saved mesh against
                                         the modelled one (its report-only readings come along)
  bake.outside_mask_move                 the largest move of a mask-0 vertex from its reference (the --base
                                         mesh, else the linear bake), read back from the saved file; == 0
  bake.rigid_check                       mask-1 vertices one bone holds alone (> 0.999) and whose --relax-ring
                                         neighbourhood it holds alone too, which the bake moves rigidly: the
                                         largest distance from that bone's rigid move; <= 0.0005 (x H). It
                                         checks the bake, not the inputs: a sound blend and relax read float
                                         noise there (a weight of 0.999 a few 1e-5), a relax that shrinks or a
                                         mask that blends toward the wrong mesh reads more. A wrong bone frame
                                         moves its vertices rigidly too: check the rigs, not this. Not measured
                                         when no bone has such vertices (weights spread over every vertex).
  bake.rig_unchanged                     both rig files hash the same after the run
Report only: bake.moved_p50 / _p95 / _max (x H, every vertex against the reference: the --base mesh, else the
linear bake), bake.handover_changed (vertices whose arm share moved > 0.01), bake.rigid_single_median (the
worst bone's median over every vertex it holds alone, smoothing near joints included); extras: masked /
untouched counts, parameters, transport ("vertex_groups" | "file"), dropped groups, unweighted bones and
vertices, per-bone rigid readings.

Exit codes: 0 every gate passed; 2 a gate failed; 3 a file or object could not be read (nothing was
verified); 1 a usage error, a refused input (bone names that do not match, a role with no bone, an output
path that is an input) or a failed selftest. The bake is numpy only; bpy is imported where files are read.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import sys
import tempfile

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rest_gate as G  # noqa: E402

TOOL = "bcr_rest_bake"

# Shares of H, for an adult figure; they scale with height.
SAME_SIDE = (0.01176, 0.02941)        # |x| from the centre line over which a vertex counts as this side's
NEAR_ARM = (0.07647, 0.05882)         # along the arm: radius from its axis, full to none
NEAR_JOINT = (0.08235, 0.05882)       # inside the joint: distance from it, full to none
NEAR_SPLIT = 0.01176                  # along-arm distance where the axis radius takes over
ARMPIT = (0.11765, 0.07059)           # armpit smoothing: distance from the joint, none to full
OUTER = (-35.0, 5.0, 215.0, 250.0)    # theta band (degrees) of the outer side: in from..to, out from..to
UPPER_SHARE = 0.5                     # upper-body weight at which the mask is full
RIGID_ONLY = 0.999
RIGID_MAX = 0.0005

DEFAULTS = {"blend": "dqs", "handover": (100.0, 200.0), "armpit_smooth": 20, "relax": 4}
SIDES = (("L", 1.0), ("R", -1.0))
CHAIN = ("UpperArm", "LowerArm", "Hand")
TORSO = ("Chest", "Neck", "Head")


class Refused(Exception):
    """An input this will not bake (exit 1)."""


class Harness(Exception):
    """A file or object that could not be read (exit 3)."""


# ----------------------------------------------------------------------------- the bake (numpy)

def quat(R) -> np.ndarray:
    """Unit quaternion (w, x, y, z) of a rotation matrix."""
    t = np.trace(R)
    if t > 0:
        s = math.sqrt(t + 1.0) * 2
        q = [0.25 * s, (R[2, 1] - R[1, 2]) / s, (R[0, 2] - R[2, 0]) / s, (R[1, 0] - R[0, 1]) / s]
    else:
        i = int(np.argmax(np.diag(R)))
        j, k = (i + 1) % 3, (i + 2) % 3
        s = math.sqrt(1.0 + R[i, i] - R[j, j] - R[k, k]) * 2
        q = [0.0, 0.0, 0.0, 0.0]
        q[0] = (R[k, j] - R[j, k]) / s
        q[1 + i] = 0.25 * s
        q[1 + j] = (R[j, i] + R[i, j]) / s
        q[1 + k] = (R[k, i] + R[i, k]) / s
    q = np.array(q)
    return q / np.linalg.norm(q)


def qmul(a, b):
    aw, ax, ay, az = a[..., 0], a[..., 1], a[..., 2], a[..., 3]
    bw, bx, by, bz = b[..., 0], b[..., 1], b[..., 2], b[..., 3]
    return np.stack([aw * bw - ax * bx - ay * by - az * bz, aw * bx + ax * bw + ay * bz - az * by,
                     aw * by - ax * bz + ay * bw + az * bx, aw * bz + ax * by - ay * bx + az * bw], axis=-1)


def dqs(V, W, Rs, ts):
    """Dual-quaternion blend of rigid moves (Rs[b], ts[b]) by weights W[v, b] (rows sum to 1).
    Returns the moved points and each vertex's blended rotation."""
    q0 = np.array([quat(R) for R in Rs])
    tq = np.concatenate([np.zeros((len(ts), 1)), np.asarray(ts)], axis=1)
    qe = 0.5 * qmul(tq, q0)
    lead = q0[W.argmax(axis=1)]                      # one hemisphere: the heaviest bone's
    Ws = W * np.where(lead @ q0.T < 0, -1.0, 1.0)
    b0, be = Ws @ q0, Ws @ qe
    n = np.linalg.norm(b0, axis=1, keepdims=True)
    b0, be = b0 / n, be / n
    w, x, y, z = b0[:, 0], b0[:, 1], b0[:, 2], b0[:, 3]
    R = np.stack([1 - 2 * (y * y + z * z), 2 * (x * y - w * z), 2 * (x * z + w * y),
                  2 * (x * y + w * z), 1 - 2 * (x * x + z * z), 2 * (y * z - w * x),
                  2 * (x * z - w * y), 2 * (y * z + w * x), 1 - 2 * (x * x + y * y)], axis=1).reshape(-1, 3, 3)
    t = 2 * qmul(be, b0 * np.array([1, -1, -1, -1]))[:, 1:]
    return np.einsum("vij,vj->vi", R, V) + t, R


def lbs(V, W, Rs, ts):
    out = np.zeros_like(V)
    for b in range(len(Rs)):
        if W[:, b].any():
            out += W[:, [b]] * (V @ Rs[b].T + ts[b])
    return out


def tri_edges(tris) -> np.ndarray:
    e = np.vstack([tris[:, [0, 1]], tris[:, [1, 2]], tris[:, [2, 0]]])
    return np.unique(np.sort(e, axis=1), axis=0)


def smooth(V, e, passes, lam=0.5):
    """Laplacian smoothing over edges e, `passes` times."""
    deg = np.zeros(len(V))
    np.add.at(deg, e[:, 0], 1)
    np.add.at(deg, e[:, 1], 1)
    deg = np.maximum(deg, 1)[:, None]
    for _ in range(passes):
        acc = np.zeros_like(V)
        np.add.at(acc, e[:, 0], V[e[:, 1]])
        np.add.at(acc, e[:, 1], V[e[:, 0]])
        V = V + lam * (acc / deg - V)
    return V


def sstep(a, b, x):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def shape_shoulders(A, W, cols, roles, jm, H, t0, t1, armpit, edges, centre_x=0.0):
    """Re-split W between each arm chain and everything else on the outer side of the shoulder (see the
    module doc). cols: bone -> column; roles: {side: {role: bone}} with the chain's descendants in
    roles[side]["chain"]; jm: modelled heads by bone. Returns (W, info)."""
    W = W.copy()
    info = {"theta_full_deg": t0, "theta_zero_deg": t1, "armpit_smooth": armpit}
    for side, sg in SIDES:
        r = roles[side]
        chain = [cols[b] for b in r["chain"] if b in cols]
        clav = cols.get(r["Shoulder"])
        j = np.asarray(jm[r["UpperArm"]], float)
        u = np.asarray(jm[r["LowerArm"]], float) - j
        u /= np.linalg.norm(u)
        x = np.array([sg, 0.0, 0.0])
        e = x - (x @ u) * u
        e /= np.linalg.norm(e)
        d = A - j
        sv, p = d @ u, d @ e
        rho = np.linalg.norm(d, axis=1)
        rad = np.linalg.norm(d - np.outer(sv, u), axis=1)
        th = np.degrees(np.arctan2(p, sv))
        th = np.where(th < -90, th + 360, th)
        outer = sstep(OUTER[0], OUTER[1], th) * (1 - sstep(OUTER[2], OUTER[3], th))
        near = np.where(sv > NEAR_SPLIT * H, sstep(NEAR_ARM[0] * H, NEAR_ARM[1] * H, rad),
                        sstep(NEAR_JOINT[0] * H, NEAR_JOINT[1] * H, rho))
        o = outer * near * sstep(SAME_SIDE[0] * H, SAME_SIDE[1] * H, sg * (A[:, 0] - centre_x))
        S = 1 - sstep(t0, t1, th)
        c_old = W[:, chain].sum(axis=1)
        if armpit:
            region = sstep(ARMPIT[0] * H, ARMPIT[1] * H, rho)
            c_s = smooth(c_old[:, None], edges, armpit)[:, 0]
            c_in = c_old + region * (c_s - c_old)
        else:
            c_in = c_old
        c_new = o * S + (1 - o) * c_in
        weighted = W.sum(axis=1) > 0
        c_new = np.where(weighted, c_new, 0.0)
        other = [i for i in range(W.shape[1]) if i not in chain]
        arm = W[:, chain].copy()                     # the chain keeps its own split; none -> the upper arm
        none = c_old < 1e-6
        arm[none] = 0
        arm[none, 0] = 1.0
        arm = arm / arm.sum(axis=1, keepdims=True) * c_new[:, None]
        rest = W[:, other].copy()                    # the rest keeps its split; none -> the clavicle
        empty = rest.sum(axis=1) < 1e-6
        if clav is not None:
            rest[empty] = 0
            rest[empty, other.index(clav)] = 1.0
        tot = rest.sum(axis=1, keepdims=True)
        rest = np.where(tot > 0, rest / np.where(tot > 0, tot, 1), 0) * (1 - c_new)[:, None]
        W[:, chain] = arm
        W[:, other] = rest
        dc = np.abs(c_new - c_old)
        info[side] = {"changed_vertices": int((dc > 0.01).sum()), "max_change": float(dc.max())}
    return W, info


def bake(A, W, Rs, ts, edges, upper_cols, blend="dqs", relax=0):
    """The bake of A by weights W (rows sum to 1, or 0 for an unweighted vertex, which stays) and rigid
    moves, and the upper-body mask. Returns (T, mask)."""
    ok = W.sum(axis=1) > 0
    Tn, Rv = A.copy(), np.tile(np.eye(3), (len(A), 1, 1))
    Td, Rd = dqs(A[ok], W[ok], Rs, ts)
    Rv[ok] = Rd
    Tn[ok] = Td if blend == "dqs" else lbs(A[ok], W[ok], Rs, ts)
    if relax:
        detail = A - smooth(A, edges, relax)
        Tn = smooth(Tn, edges, relax) + np.einsum("vij,vj->vi", Rv, detail)
    m = sstep(0.0, 1.0, np.clip(W[:, upper_cols].sum(axis=1) / UPPER_SHARE, 0, 1))
    m[~ok] = 0.0
    return Tn, m


def rigid_check(A, T, W, Rs, ts, m, H, names, edges, rings):
    """Per bone, x H: the distance from its rigid move of the mask-1 vertices it holds alone (`single`), and
    of those whose whole `rings`-edge neighbourhood it holds alone too (`interior`: delta mush over `rings`
    passes moves them rigidly, so a correct transform reads float noise there)."""
    out = {}
    for i, b in enumerate(names):
        single = W[:, i] > RIGID_ONLY
        sel = single & (m >= 1.0)
        if not sel.any():
            continue
        other = ~single
        for _ in range(rings):
            grown = other.copy()
            np.logical_or.at(grown, edges[:, 0], other[edges[:, 1]])
            np.logical_or.at(grown, edges[:, 1], other[edges[:, 0]])
            other = grown
        d = np.linalg.norm(A @ Rs[i].T + ts[i] - T, axis=1) / H
        inner = sel & ~other
        out[b] = {"single": int(sel.sum()), "single_median": float(np.median(d[sel])),
                  "single_max": float(d[sel].max()), "interior": int(inner.sum()),
                  "interior_max": float(d[inner].max()) if inner.any() else None}
    return out


# ----------------------------------------------------------------------------- rigs and roles

def _unit_cols(R):
    R = np.asarray(R, float)
    return R / np.linalg.norm(R, axis=0)


def rig_from_json(path: str) -> dict:
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except FileNotFoundError:
        raise Harness(f"no such file: {path}") from None
    except (OSError, ValueError) as e:
        raise Harness(f"cannot read {path}: {e}") from None
    bones = data.get("bones") if isinstance(data, dict) else None
    if not isinstance(bones, dict) or not bones:
        raise Refused(f"{path}: no 'bones' object")
    out = {}
    for b, v in bones.items():
        if not isinstance(v, dict):
            raise Refused(f"{path}: bones.{b} is not an object")
        try:
            if "matrix" in v:
                M = np.asarray(v["matrix"], float)
                rot, head = M[:3, :3], np.asarray(v.get("head", M[:3, 3]), float)
            else:
                rot, head = np.asarray(v["rotation"], float), np.asarray(v["head"], float)
            if rot.shape != (3, 3) or head.shape != (3,):
                raise ValueError
        except (KeyError, ValueError, TypeError):
            raise Refused(f"{path}: bones.{b} needs head [x, y, z] and rotation 3x3 (or matrix 4x4)") from None
        out[b] = {"head": head, "rot": _unit_cols(rot), "parent": v.get("parent"), "deform": v.get("deform", True)}
    return out


def rig_from_blend(path: str, name: str | None) -> dict:
    bpy = G._open(path)
    rig = G._pick(bpy, path, "ARMATURE", name)
    mw = np.array(rig.matrix_world)
    out = {}
    for b in rig.data.bones:
        M = mw @ np.array(b.matrix_local)
        out[b.name] = {"head": M[:3, 3].copy(), "rot": _unit_cols(M[:3, :3]),
                       "parent": b.parent.name if b.parent else None, "deform": bool(b.use_deform)}
    return out


def load_rig(path: str, name: str | None) -> dict:
    if path.lower().endswith(".json"):
        return rig_from_json(path)
    return rig_from_blend(path, name)


def transforms(rig_m: dict, rig_r: dict, names: list) -> tuple[list, list]:
    Rs, ts = [], []
    for b in names:
        R = rig_r[b]["rot"] @ rig_m[b]["rot"].T
        Rs.append(R)
        ts.append(rig_r[b]["head"] - R @ rig_m[b]["head"])
    return Rs, ts


def descendants(rig: dict, roots) -> set:
    kids = {}
    for b, v in rig.items():
        if v.get("parent"):
            kids.setdefault(v["parent"], []).append(b)
    out, todo = set(), list(roots)
    while todo:
        b = todo.pop()
        for c in kids.get(b, []):
            if c not in out:
                out.add(c)
                todo.append(c)
    return out


def resolve(role_map: dict, key: str, names, required: bool):
    hit = next((c for c in role_map.get(key, [key]) if c in names), None)
    if hit is None and required:
        raise Refused(f"no bone for {key} (tried {role_map.get(key, [key])})")
    return hit


def roles_of(role_map: dict, rig: dict, deform: list, upper: list | None):
    """{side: {role: bone, "chain": [...]}} and the upper-body bone list."""
    roles = {}
    for side, _ in SIDES:
        r = {role: resolve(role_map, f"{role}.{side}", deform, True) for role in ("Shoulder", *CHAIN)}
        r["chain"] = [r[c] for c in CHAIN] + sorted(b for b in descendants(rig, [r["Hand"]]) if b in deform)
        roles[side] = r
    if upper:
        missing = [b for b in upper if b not in deform]
        if missing:
            raise Refused(f"--upper names bones that are not deform bones of both rigs: {missing}")
        return roles, list(upper)
    torso = [b for b in (resolve(role_map, k, deform, False) for k in TORSO) if b]
    if not torso:
        raise Refused("no Chest, Neck or Head bone for the upper body: map one or give --upper")
    roots = torso + [roles[s][k] for s, _ in SIDES for k in ("Shoulder", *CHAIN)]
    ups = set(roots) | {b for b in descendants(rig, roots) if b in deform}
    return roles, [b for b in deform if b in ups]


# ----------------------------------------------------------------------------- files (bpy)

def sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def read_mesh(path: str, name: str | None) -> dict:
    """rest_gate's mesh read plus the raw local coordinates, the world matrix and the triangulation."""
    mesh = G.load_mesh(path, name)
    import bpy
    o = bpy.data.objects[mesh["object"]]
    me = o.data
    raw = np.empty(len(me.vertices) * 3, dtype=np.float32)
    me.vertices.foreach_get("co", raw)
    me.calc_loop_triangles()
    tris = np.empty(len(me.loop_triangles) * 3, dtype=np.int64)
    me.loop_triangles.foreach_get("vertices", tris)
    mesh.update({"raw": raw.reshape(-1, 3), "matrix": np.array(o.matrix_world), "tris": tris.reshape(-1, 3),
                 "shape_keys": me.shape_keys is not None, "custom_normals": bool(me.has_custom_normals),
                 "modifiers": [m.type for m in o.modifiers]})
    return mesh


def write_mesh(container: str, name: str, out: str, local: np.ndarray) -> None:
    import bpy
    G._open(container)
    o = bpy.data.objects[name]
    o.data.vertices.foreach_set("co", np.ascontiguousarray(local, dtype=np.float32).ravel())
    o.data.update()
    bpy.ops.wm.save_as_mainfile(filepath=out, relative_remap=False)


# ----------------------------------------------------------------------------- run

def _norm_params(params: dict) -> dict:
    p = dict(params)
    for k, v in DEFAULTS.items():
        if p.get(k, "unset") == "unset" or (p.get(k) is None and k != "handover"):
            p[k] = v
    h = p.get("handover")
    if isinstance(h, str):
        if h.strip().lower() == "none":
            h = None
        else:
            try:
                h = tuple(float(x) for x in h.split(","))
            except ValueError:
                raise Refused(f"--handover takes T0,T1 or none, not {h}") from None
    if h is not None:
        h = tuple(float(x) for x in h)
        if len(h) != 2 or not h[0] < h[1]:
            raise Refused(f"--handover takes T0,T1 with T0 < T1, not {h}")
    p["handover"] = h
    if p["blend"] not in ("dqs", "lbs"):
        raise Refused(f"--blend is dqs or lbs, not {p['blend']}")
    try:
        p["armpit_smooth"], p["relax"] = int(p["armpit_smooth"]), int(p["relax"])
    except (TypeError, ValueError):
        raise Refused("--armpit-smooth and --relax are counts") from None
    if p["armpit_smooth"] < 0 or p["relax"] < 0:
        raise Refused("--armpit-smooth and --relax are counts, >= 0")
    up = p.get("upper")
    if isinstance(up, str):
        up = [b.strip() for b in up.split(",") if b.strip()]
    p["upper"] = up or None
    return p


def _refuse_overwrite(p: dict) -> None:
    ins = {os.path.realpath(p[k]) for k in ("modelled", "modelled_rig", "rest_rig", "weights", "base", "map")
           if p.get(k)}
    for k in ("out", "report"):
        if p.get(k) and os.path.realpath(p[k]) in ins:
            raise Refused(f"--{k} {p[k]} is an input; write somewhere else")
    if p.get("report") and p.get("out") and os.path.realpath(p["report"]) == os.path.realpath(p["out"]):
        raise Refused("--report and --out are the same file")


def refused_report(why: str) -> dict:
    return {"schema": "gate/1", "tool": TOOL, "pass": False, "verdict": "failed", "refused": why, "gates": []}


def harness_report(why: str) -> dict:
    return {"schema": "gate/1", "tool": TOOL, "pass": False, "verdict": "harness", "error": why, "gates": []}


def exit_code(rep: dict) -> int:
    if rep.get("verdict") == "harness":
        return 3
    if "refused" in rep:
        return 1
    return 0 if rep.get("pass") is True else 2


def _gate(name, value, limit, passed, **extra):
    g = {"name": name, "value": value, "limit": limit, "pass": bool(passed)}
    m = G.gate_margin(value, limit, "<=") if isinstance(limit, (int, float)) and not isinstance(limit, bool) else None
    if m is not None:
        g["margin"] = m
    g.update(extra)
    return g


def _report_only(name, value, **extra):
    return {"name": name, "value": value, "limit": None, "pass": True, "report_only": True, **extra}


def run(params: dict) -> dict:
    """Bake, write, measure; the gate/1 report (exit_code() maps it to the CLI's code)."""
    try:
        p = _norm_params(params)
        for k in ("modelled", "modelled_rig", "rest_rig", "out"):
            if not p.get(k):
                raise Refused(f"{k} is required")
        p["report"] = p.get("report") or os.path.splitext(p["out"])[0] + ".json"
        _refuse_overwrite(p)
        role_map = G.read_map(p.get("map"))
    except G.Refused as e:
        return refused_report(str(e))
    except Refused as e:
        return refused_report(str(e))
    except (OSError, ValueError) as e:
        return harness_report(f"cannot read an input: {e}")
    try:
        rig_files = {"modelled_rig": p["modelled_rig"], "rest_rig": p["rest_rig"]}
        for f in rig_files.values():
            if not os.path.isfile(f):
                raise Harness(f"no such file: {f}")
        hashes = {k: sha256(f) for k, f in rig_files.items()}
        rig_m = load_rig(p["modelled_rig"], p.get("modelled_armature"))
        rig_r = load_rig(p["rest_rig"], p.get("rest_armature"))
        wsrc = read_mesh(p["weights"], p.get("weights_object")) if p.get("weights") else None
        base = read_mesh(p["base"], p.get("base_object")) if p.get("base") else None
        mod = read_mesh(p["modelled"], p.get("modelled_object"))
    except Harness as e:
        return harness_report(str(e))
    except Refused as e:
        return refused_report(str(e))

    try:
        dm = sorted(b for b, v in rig_m.items() if v["deform"])
        dr = sorted(b for b, v in rig_r.items() if v["deform"])
        if dm != dr:
            raise Refused(f"the rigs' deform bones differ: modelled only {sorted(set(dm) - set(dr))}, "
                          f"rest only {sorted(set(dr) - set(dm))}")
        names = dm
        roles, upper = roles_of(role_map, rig_r, names, p["upper"])
        A = mod["co"]
        n = len(A)
        if wsrc is not None and len(wsrc["co"]) != n:
            raise Refused(f"--weights mesh has {len(wsrc['co'])} vertices, the modelled mesh {n}")
        if base is not None and not G.same_topology(mod, base):
            raise Refused("--base mesh does not have the modelled mesh's vertices and faces in the same order")
        container = base if base is not None else mod
        if container["shape_keys"]:
            raise Refused(f"{container['object']} has shape keys; bake a mesh without them")
    except Refused as e:
        return refused_report(str(e))
    H = float(A[:, 2].max() - A[:, 2].min())
    if H <= 0:
        return refused_report("the modelled mesh has no height")

    groups = (wsrc or mod)["weights"]
    cols = {b: i for i, b in enumerate(names)}
    W = np.zeros((n, len(names)))
    for b, w in groups.items():
        if b in cols:
            W[:, cols[b]] = w
    dropped = sorted(b for b in groups if b not in cols)
    tot = W.sum(axis=1)
    weighted = tot > 0
    W[weighted] /= tot[weighted, None]
    W0 = W.copy()
    unweighted_bones = [b for b in names if not W[:, cols[b]].any()]

    Rs, ts = transforms(rig_m, rig_r, names)
    edges = tri_edges(mod["tris"])
    jm = {b: v["head"] for b, v in rig_m.items()}
    shaped = None
    if p["handover"] is not None:
        cx = 0.5 * (jm[roles["L"]["UpperArm"]][0] + jm[roles["R"]["UpperArm"]][0])
        W, shaped = shape_shoulders(A, W, cols, roles, jm, H, p["handover"][0], p["handover"][1],
                                    p["armpit_smooth"], edges, cx)
    upper_cols = [cols[b] for b in upper]
    Tn, m = bake(A, W, Rs, ts, edges, upper_cols, p["blend"], p["relax"])
    mw = container["matrix"]
    inv = np.linalg.inv(mw)
    if base is not None:
        ref_world, ref_raw = base["co"], base["raw"]
    else:
        ref_world = lbs(A, W0, Rs, ts)
        ref_world[~weighted] = A[~weighted]
        ref_raw = (ref_world @ inv[:3, :3].T + inv[:3, 3]).astype(np.float32)
    T = ref_world + m[:, None] * (Tn - ref_world)
    local = (T @ inv[:3, :3].T + inv[:3, 3]).astype(np.float32)
    outside = m == 0
    local[outside] = ref_raw[outside]

    try:
        os.makedirs(os.path.dirname(os.path.abspath(p["out"])), exist_ok=True)
        write_mesh(p["modelled"] if base is None else p["base"], container["object"], p["out"], local)
        saved = read_mesh(p["out"], container["object"])
        after = {k: sha256(f) for k, f in rig_files.items()}
    except Harness as e:
        return harness_report(str(e))
    except (OSError, RuntimeError) as e:
        return harness_report(f"cannot write {p['out']}: {e}")

    Ts = saved["co"]
    same = G.same_topology(mod, saved)
    dv = (saved["raw"][outside].astype(np.float64) - ref_raw[outside].astype(np.float64)) @ mw[:3, :3].T
    d_out_world = float(np.linalg.norm(dv, axis=1).max() / H) if outside.any() else 0.0

    # rest_gate's readings of the saved mesh against the modelled one
    jr = {b: v["head"] for b, v in rig_r.items()}
    jm_roles = {s: {k: jm[roles[s][k]] for k in G.ROLES} for s, _ in SIDES}
    jr_roles = {s: {k: jr[roles[s][k]] for k in G.ROLES} for s, _ in SIDES}
    tris_fan = G.fan_triangles(mod["ls"], mod["lt"], mod["lv"])
    gw = {k + s: W[:, cols[roles[s][k]]] for s, _ in SIDES for k in ("LowerArm", "Hand")}
    sides = G.measure(A, Ts, tris_fan, tris_fan, mod["edges"], jm_roles, jr_roles, H, same, gw)
    fit_gates, not_measured = G.gates_of(sides, same, True)

    rig = rigid_check(A, Ts, W, Rs, ts, m, H, names, edges, p["relax"])
    inner = [(v["interior_max"], b) for b, v in rig.items() if v["interior_max"] is not None]
    worst = max(inner) if inner else None
    single = [(v["single_median"], b) for b, v in rig.items()]
    ref_saved = ref_raw.astype(np.float64) @ mw[:3, :3].T + mw[:3, 3]
    moved = np.linalg.norm(Ts - ref_saved, axis=1) / H
    changed = sum(v["changed_vertices"] for k, v in (shaped or {}).items() if k in ("L", "R"))
    gates = fit_gates + [
        _gate("bake.outside_mask_move", G._r(d_out_world), 0, d_out_world == 0.0,
              reference="base" if base is not None else "linear_bake", vertices=int(outside.sum())),
        _gate("bake.rigid_check", G._r(worst[0]) if worst else None, RIGID_MAX,
              worst is not None and worst[0] <= RIGID_MAX, bone=worst[1] if worst else None,
              vertices=sum(v["interior"] for v in rig.values())),
        _gate("bake.rig_unchanged", after == hashes, True, after == hashes),
        _report_only("bake.rigid_single_median", G._r(max(single)[0]) if single else None,
                     bone=max(single)[1] if single else None),
        _report_only("bake.moved_p50", G._r(np.percentile(moved, 50))),
        _report_only("bake.moved_p95", G._r(np.percentile(moved, 95))),
        _report_only("bake.moved_max", G._r(moved.max())),
        _report_only("bake.handover_changed", changed if shaped else None),
    ]
    if worst is None:
        not_measured.append({"name": "bake.rigid_check",
                             "why": "no mask-1 vertex whose neighbourhood one bone holds alone"})
    if not shaped:
        not_measured.append({"name": "bake.handover_changed", "why": "handover off"})
    warnings = []
    if base is None:
        warnings.append("no --base: vertices outside the upper-body mask take the linear bake of the transport weights")
    if container["custom_normals"]:
        warnings.append("custom normals kept as they were; recompute or transfer them for the rest shape")
    if container["modifiers"]:
        warnings.append(f"modifiers kept on {container['object']}: {container['modifiers']}")
    if dropped:
        warnings.append(f"vertex groups that name no deform bone were dropped: {dropped}")
    if not weighted.all():
        warnings.append(f"{int((~weighted).sum())} vertices have no kept weight and stay where the reference has them")
    ok = all(g["pass"] is True for g in gates)
    rep = {"schema": "gate/1", "tool": TOOL, "pass": ok, "verdict": "green" if ok else "failed",
           "height": G._r(H), "units": "share of height H",
           "params": {"blend": p["blend"], "handover": list(p["handover"]) if p["handover"] else None,
                      "armpit_smooth": p["armpit_smooth"] if p["handover"] else None, "relax": p["relax"],
                      "upper": upper},
           "transport": "file" if wsrc is not None else "vertex_groups",
           "container": "base" if base is not None else "modelled",
           "out": os.path.abspath(p["out"]),
           "modelled": {"object": mod["object"], "vertices": n},
           "rigs": {k: {"path": os.path.abspath(f), "sha256_before": hashes[k], "sha256_after": after[k]}
                    for k, f in rig_files.items()},
           "bones": {"deform": len(names), "unweighted": unweighted_bones, "dropped_groups": dropped,
                     "unweighted_vertices": int((~weighted).sum())},
           "bake": {"masked_vertices": int((m > 0).sum()), "untouched_vertices": int(outside.sum()),
                    "handover": shaped, "rigid": {b: G._rr(v) for b, v in rig.items()}},
           "sides": {k: {kk: G._rr(vv) for kk, vv in v.items()} for k, v in sides.items()},
           "gates": gates, "warnings": warnings}
    if not_measured:
        rep["not_measured"] = not_measured
    if p.get("report"):
        with open(p["report"], "w", encoding="utf-8") as fh:
            json.dump(rep, fh, indent=1)
            fh.write("\n")
    return rep


# ----------------------------------------------------------------------------- selftest

def _gv(rep, name):
    return next((g for g in rep["gates"] if g["name"] == name), {})


def selftest() -> int:
    import contextlib
    import io

    checks, failed, notes = 0, [], {}

    def ok(name, cond):
        nonlocal checks
        checks += 1
        if not cond:
            failed.append(name)

    tmp = tempfile.mkdtemp(prefix="bcr_rest_bake_")
    fig = G.figure()
    s = fig["height"] / G.FIG_H
    rename = {f"{r}.{sd}": f"{n}_{sd.lower()}" for sd in "LR"
              for r, n in (("Shoulder", "clavicle"), ("UpperArm", "upperarm"), ("LowerArm", "lowerarm"), ("Hand", "hand"))}
    mapfile = os.path.join(tmp, "map.json")
    with open(mapfile, "w", encoding="utf-8") as fh:
        json.dump({"bones": {**{k: [f"missing_{v}", v] for k, v in rename.items()}, "Chest": "Chest", "Head": "Head"}}, fh)
    wbad = G.bad_weights(fig)                    # positional weights: clavicle and upper arm half each near the joint
    wprop = {**wbad, "Prop": (fig["co"][:, 2] > 1.6 * s).astype(float)}      # a group no bone names
    A = os.path.join(tmp, "modelled.blend")
    G.write_blend(A, fig["co"], fig["faces"], joints=fig["joints_modelled"], weights=wprop, rename=rename)
    T = os.path.join(tmp, "rest_rig.blend")
    G.write_blend(T, fig["co"], fig["faces"], joints=fig["joints_rest"], rename=rename)
    Wf = os.path.join(tmp, "weights.blend")
    G.write_blend(Wf, fig["co"], fig["faces"], weights=wbad, rename=rename)
    base = os.path.join(tmp, "old_bake.blend")
    G.write_blend(base, G.bake_bad(fig), fig["faces"])
    odd = os.path.join(tmp, "rest_odd.blend")
    G.write_blend(odd, fig["co"], fig["faces"], joints=fig["joints_rest"], rename={**rename, "Head": "Head_end"})
    rig_hash = sha256(T)

    p = parser()

    def go(*argv):
        a = p.parse_args(list(argv))
        return run(_params(a))

    common = ("--modelled", A, "--modelled-rig", A, "--rest-rig", T, "--map", mapfile)

    # 1. the old bake: positional weights, linear, no handover, no relax -> the shoulder notch
    out1 = os.path.join(tmp, "old.blend")
    rep = go(*common, "--blend", "lbs", "--handover", "none", "--relax", "0", "--out", out1)
    notes["old"] = {g["name"]: g["value"] for g in rep["gates"]}
    ok("old: exit 2", exit_code(rep) == 2)
    ok("old: notch fails", _gv(rep, "fit.rest_notch").get("pass") is False)
    ok("old: deltoid drop fails", _gv(rep, "fit.rest_deltoid_drop").get("pass") is False)
    ok("old: the bake bookkeeping passes", all(_gv(rep, n).get("pass") is True for n in
                                               ("bake.outside_mask_move", "bake.rigid_check", "bake.rig_unchanged")))
    got = G.load_mesh(out1, None)["co"]
    ok("old: equals rest_gate's careless bake", float(np.abs(got - G.bake_bad(fig)).max()) < 1e-5 * fig["height"])
    G.contract_sample(TOOL, "old", rep)

    # 2. the defaults, the same positional weights (the mesh's own groups)
    out2 = os.path.join(tmp, "new.blend")
    rep = go(*common, "--out", out2)
    notes["new"] = {g["name"]: g["value"] for g in rep["gates"]}
    ok("new: exit 0", exit_code(rep) == 0)
    ok("new: notch and deltoid pass", _gv(rep, "fit.rest_notch").get("pass") is True
       and _gv(rep, "fit.rest_deltoid_drop").get("pass") is True)
    ok("new: vertex order kept", _gv(rep, "fit.vertex_order").get("value") is True)
    rc = _gv(rep, "bake.rigid_check").get("value")
    ok("new: rigid check measured near 0", rc is not None and rc < 1e-5)
    ok("new: rest rig unchanged", sha256(T) == rig_hash and _gv(rep, "bake.rig_unchanged").get("pass") is True)
    ok("new: transport and dropped group reported", rep["transport"] == "vertex_groups"
       and rep["bones"]["dropped_groups"] == ["Prop"] and rep["container"] == "modelled")
    ok("new: the handover changed vertices", (_gv(rep, "bake.handover_changed").get("value") or 0) > 0)
    ok("new: groups and topology in the output", G.same_topology(G.load_mesh(A, None), G.load_mesh(out2, None))
       and "upperarm_l" in G.load_mesh(out2, None)["weights"])
    G.contract_sample(TOOL, "new", rep)

    # 3. repairing an existing bake: outside the mask its vertices stay bit for bit
    out3 = os.path.join(tmp, "repaired.blend")
    rep = go(*common, "--weights", Wf, "--base", base, "--out", out3)
    notes["base"] = {g["name"]: g["value"] for g in rep["gates"]}
    ok("base: exit 0", exit_code(rep) == 0)
    mv = _gv(rep, "bake.outside_mask_move")
    ok("base: outside the mask exactly 0", mv.get("value") == 0 and mv.get("pass") is True and mv.get("vertices", 0) > 0)
    import bpy
    G._open(base)
    raw0 = np.empty(len(fig["co"]) * 3, dtype=np.float32)
    bpy.data.objects["Body"].data.vertices.foreach_get("co", raw0)
    G._open(out3)
    raw1 = np.empty(len(fig["co"]) * 3, dtype=np.float32)
    bpy.data.objects["Body"].data.vertices.foreach_get("co", raw1)
    legs = (fig["side"] == 0) & (fig["co"][:, 2] < 0.9 * s)
    ok("base: the legs' stored coordinates identical", np.array_equal(raw0.reshape(-1, 3)[legs], raw1.reshape(-1, 3)[legs]))
    ok("base: transport from the file, container the base", rep["transport"] == "file" and rep["container"] == "base")
    G.contract_sample(TOOL, "base", rep)

    # JSON rigs read as the armatures do
    jdoc = {}
    for path, key in ((A, "m"), (T, "r")):
        jdoc[key] = {b: {"head": v["head"].tolist(), "rotation": v["rot"].tolist(), "parent": v["parent"]}
                     for b, v in rig_from_blend(path, None).items()}
    jm_, jr_ = os.path.join(tmp, "modelled_rig.json"), os.path.join(tmp, "rest_rig.json")
    for path, key in ((jm_, "m"), (jr_, "r")):
        with open(path, "w", encoding="utf-8") as fh:
            json.dump({"bones": jdoc[key]}, fh)
    rep_j = go("--modelled", A, "--modelled-rig", jm_, "--rest-rig", jr_, "--map", mapfile,
               "--out", os.path.join(tmp, "new_json.blend"))
    ok("json rigs: same notch", exit_code(rep_j) == 0 and abs(_gv(rep_j, "fit.rest_notch")["value"]
                                                              - notes["new"]["fit.rest_notch"]) < 1e-6)
    gp = G.parser()
    code_g, rep_g = G.run(gp.parse_args(["--modelled", A, "--rest", os.path.join(tmp, "new_json.blend"),
                                         "--modelled-rig", jm_, "--rest-rig", jr_, "--map", mapfile]))
    ok("json rigs: rest_gate reads the same files and agrees",
       code_g == 0 and all(abs(_gv(rep_g, n)["value"] - _gv(rep_j, n)["value"]) < 1e-6
                           for n in ("fit.rest_notch", "fit.rest_deltoid_drop")))

    # the rigid reading itself: 0 on a rigid carry, over the limit once smoothing shrinks the parts
    names = sorted(fig["weights"])
    tr = G.bone_transforms(fig)
    Wr = np.stack([fig["weights"][b] for b in names], axis=1)
    Rr, tr_ = [tr[b][:3, :3] for b in names], [tr[b][:3, 3] for b in names]
    ls, lt, lv = [], [], []
    for f in fig["faces"]:
        ls.append(len(lv))
        lt.append(len(f))
        lv += list(f)
    e = tri_edges(G.fan_triangles(ls, lt, lv))
    Tr, ones = G.bake_rigid(fig), np.ones(len(fig["co"]))
    good = rigid_check(fig["co"], Tr, Wr, Rr, tr_, ones, fig["height"], names, e, 4)
    bad = rigid_check(fig["co"], smooth(Tr, e, 4), Wr, Rr, tr_, ones, fig["height"], names, e, 4)
    gmax = max(v["interior_max"] for v in good.values() if v["interior_max"] is not None)
    bmax = max(v["interior_max"] for v in bad.values() if v["interior_max"] is not None)
    notes["rigid_reading"] = {"rigid_carry": gmax, "smoothed": bmax}
    ok("rigid reading: 0 on a rigid carry, fails on a smoothed one", gmax < 1e-6 and bmax > RIGID_MAX)

    # 4. refusals and the harness
    h = sha256(A)
    rep = go(*common, "--out", A)
    ok("overwrite the modelled file: exit 1", exit_code(rep) == 1 and "refused" in rep and sha256(A) == h)
    rep = go(*common, "--out", os.path.join(tmp, "x.blend"), "--report", T)
    ok("report over the rest rig: exit 1", exit_code(rep) == 1 and sha256(T) == rig_hash)
    rep = go("--modelled", A, "--modelled-rig", A, "--rest-rig", odd, "--map", mapfile, "--out", os.path.join(tmp, "y.blend"))
    ok("bone names differ: exit 1", exit_code(rep) == 1 and "Head_end" in rep.get("refused", ""))
    rep = go("--modelled", A, "--modelled-rig", A, "--rest-rig", T, "--out", os.path.join(tmp, "z.blend"))
    ok("renamed bones, no map: exit 1", exit_code(rep) == 1)
    rep = go(*common[:3], os.path.join(tmp, "nope.blend"), *common[4:], "--out", os.path.join(tmp, "w.blend"))
    ok("missing rig file: exit 3", exit_code(rep) == 3 and rep["verdict"] == "harness")
    try:
        with contextlib.redirect_stderr(io.StringIO()):
            main(["--no-such-flag"])
        ok("usage error exits 1", False)
    except SystemExit as e:
        ok("usage error exits 1", e.code == 1)

    print(json.dumps({"selftest": "pass" if not failed else "fail", "checks": checks, "failed": failed,
                      "gate_values": notes}, indent=1))
    return 0 if not failed else 1


# ----------------------------------------------------------------------------- cli

class UsageParser(argparse.ArgumentParser):
    """Usage errors exit 1, never 2: here 2 is a gate verdict."""

    def error(self, message):
        self.print_usage(sys.stderr)
        self.exit(1, f"{self.prog}: error: {message}\n")


def parser():
    p = UsageParser(prog="bcr_rest_bake.py", description=__doc__.split("\n")[0],
                    formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--modelled", help="the .blend holding the mesh as modelled")
    p.add_argument("--modelled-object", help="its mesh object (default: the one with the most vertices)")
    p.add_argument("--modelled-rig", help="the skeleton laid out on the modelled mesh (.blend armature or .json)")
    p.add_argument("--modelled-armature", help="its armature object (default: the only one)")
    p.add_argument("--rest-rig", help="the target rest skeleton (.blend armature or .json); only read")
    p.add_argument("--rest-armature", help="its armature object (default: the only one)")
    p.add_argument("--weights", help="transport weights from the largest mesh of this .blend (default: the modelled mesh's groups)")
    p.add_argument("--weights-object", help="the mesh object in --weights")
    p.add_argument("--map", help="role map JSON (contract bone -> name or candidates)")
    p.add_argument("--upper", help="comma-separated upper-body bones, replacing the default")
    p.add_argument("--blend", choices=("dqs", "lbs"), default=DEFAULTS["blend"])
    p.add_argument("--handover", default="100,200", help="T0,T1 degrees of the outer-shoulder handover, or none")
    p.add_argument("--armpit-smooth", type=int, default=DEFAULTS["armpit_smooth"])
    p.add_argument("--relax", type=int, default=DEFAULTS["relax"])
    p.add_argument("--base", help="an existing rest mesh (.blend): mask-0 vertices keep it; it is the file written out")
    p.add_argument("--base-object", help="its mesh object (default: the one with the most vertices)")
    p.add_argument("--out", help="the new rest mesh .blend (never an input)")
    p.add_argument("--report", help="the gate/1 report (default: OUT with .json)")
    p.add_argument("--selftest", action="store_true")
    return p


def _params(a) -> dict:
    return {k: v for k, v in vars(a).items() if k != "selftest"}


def main(argv=None) -> int:
    if argv is None:
        argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    if argv[:1] == ["selftest"]:                        # `selftest` and `--selftest` are one command
        argv = ["--selftest", *argv[1:]]
    p = parser()
    a = p.parse_args(argv)
    if not a.selftest:
        missing = [f"--{k.replace('_', '-')}" for k in ("modelled", "modelled_rig", "rest_rig", "out") if not getattr(a, k)]
        if missing:
            p.error(f"{', '.join(missing)} required")
    try:
        import bpy  # noqa: F401
    except ImportError:
        print(json.dumps(harness_report("run inside Blender: blender -b --python bcr_rest_bake.py -- ...")))
        return 1 if a.selftest else 3
    if a.selftest:
        return selftest()
    rep = run(_params(a))
    print(json.dumps(rep, indent=1))
    return exit_code(rep)


if __name__ == "__main__":
    code = main()
    sys.stdout.flush()
    sys.exit(code)
