#!/usr/bin/env python3
"""rig2d_to_scene.py — a layered 2D character's rig2d.json to a Godot scene (.tscn), as text.

Reads rig2d/1 (written by comfyui-asset-generation's layer_split beside one full-canvas PNG per
layer) and writes a Node2D with a Skeleton2D of Bone2D nodes and one part per layer:

  mesh (default)  a Polygon2D per part: the layer PNG as texture, the part's triangles, and
                  per-bone weights, skinned to the Skeleton2D
  cutout          a Sprite2D per part, a region of its layer PNG, parented to the part's
                  heaviest bone; draw order by z_index

  rig2d_to_scene.py game/art/courier/rig/rig2d.json --out game/art/courier/courier_rig.tscn --name Courier
  rig2d_to_scene.py game/art/courier/rig/rig2d.json --mode cutout --out game/art/courier/courier_cutout.tscn
  rig2d_to_scene.py game/art/courier/rig/rig2d.json --check-only

The conversion. rig2d/1 is image pixels of the layered file's canvas, y down; Godot 2D is y down
too, so nothing flips. What changes:
  - the origin: the scene's (0, 0) is a canvas point (--origin ground: the root bone's x and the
    lowest vertex of any part, so the feet stand on the node's position; root: the root bone's
    head; or X,Y in canvas pixels); every position is canvas minus origin;
  - bones: each Bone2D sits at its head relative to its parent's head, with no rotation at rest
    (rest = its transform); length and bone_angle come from head to tail, with
    auto_calculate_length_and_angle off. bone_angle is written in degrees, which is how the scene
    text stores it (the API reads radians);
  - weights: rig2d `bw` is two (bone index, weight) pairs per vertex; Polygon2D wants one dense
    array per bone, as long as the vertex list;
  - draw order: rig2d `layers` runs top to bottom; Godot draws later siblings on top, so the parts
    are written bottom first (cutout: z_index = layers - 1 - position);
  - swaps: the first state of each `swaps` category is shown, the rest hidden (manifest.json's
    `hidden` wins when it sits beside rig2d.json); the state paths go in the root's metadata
    rig2d_swaps for rig2d_builder.gd's set_swap(). `face` and `sway` go in as metadata too.

Checks, before anything is written (each failure is a FAIL line): every part names 1-8 bones that
exist, its name is a layer, its verts are pairs inside the canvas, its indices are triangles of
its own vertices, its bw holds two pairs per vertex with indices into its bones and weights that
sum to 1; bone names are unique, every parent exists, no cycle; swap layers exist.

Exit codes: 0 written (or checks passed with --check-only, or the selftest passed) · 2 the rig
failed a check (nothing written) · 1 usage, a stamp other than rig2d/1, JSON that is not a rig,
or a failed selftest · 3 a missing or unreadable file, or (selftest) no Godot binary, a timeout
or a missing sentinel. `rig2d_to_scene.py selftest` (or --selftest) needs GODOT_BIN or --godot.
"""
import argparse
import json
import math
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import zlib

RIG2D_REQUIRED = ("schema", "tool", "view", "width", "height", "layers", "bones", "parts")
BAD_NODE_CHARS = re.compile(r'[.:@/"%]')
WEIGHT_TOL = 1e-3


class Refused(Exception):
    pass


class IOFail(Exception):
    pass


class Parser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        print(f"rig2d_to_scene: error: {message}", file=sys.stderr)
        sys.exit(1)


def num(v):
    v = round(float(v), 4)
    return str(int(v)) if v == int(v) else repr(v)


def vec(x, y):
    return f"Vector2({num(x)}, {num(y)})"


def gd_str(s):
    return '"' + str(s).replace("\\", "\\\\").replace('"', '\\"') + '"'


def gd_value(v):
    """JSON to Godot scene-text Variant."""
    if v is None:
        return "null"
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return num(v) if isinstance(v, float) else str(v)
    if isinstance(v, str):
        return gd_str(v)
    if isinstance(v, list):
        return "[" + ", ".join(gd_value(x) for x in v) + "]"
    if isinstance(v, dict):
        return "{" + ", ".join(f"{gd_str(k)}: {gd_value(x)}" for k, x in v.items()) + "}"
    raise Refused(f"cannot write {v!r} as a Godot value")


def png_size(path):
    try:
        with open(path, "rb") as f:
            head = f.read(24)
    except OSError as e:
        raise IOFail(f"cannot read {path}: {e}")
    if len(head) < 24 or head[:8] != b"\x89PNG\r\n\x1a\n":
        raise IOFail(f"not a PNG: {path}")
    return struct.unpack(">II", head[16:24])


def find_project(path):
    d = os.path.dirname(os.path.abspath(path))
    while True:
        if os.path.isfile(os.path.join(d, "project.godot")):
            return d
        up = os.path.dirname(d)
        if up == d:
            return None
        d = up


def rel_res(target, from_file, project):
    t = os.path.abspath(target)
    if project and os.path.commonpath([t, project]) != project:
        raise Refused(f"{target} is outside the Godot project {project}; copy it into the project first")
    return os.path.relpath(t, os.path.dirname(os.path.abspath(from_file))).replace(os.sep, "/")


# ---------------------------------------------------------------- reading and checking

def load_rig(path):
    if not os.path.isfile(path):
        raise IOFail(f"{path} not found")
    try:
        rig = json.loads(open(path, encoding="utf-8").read())
    except OSError as e:
        raise IOFail(f"cannot read {path}: {e}")
    except ValueError as e:
        raise Refused(f"{path} is not JSON: {e}")
    if not isinstance(rig, dict):
        raise Refused(f"{path}: not a JSON object")
    stamp = rig.get("schema")
    if stamp is None:
        print(f"WARN {path}: unstamped rig file, read as rig2d/1", file=sys.stderr)
        missing = [k for k in RIG2D_REQUIRED[1:] if k not in rig]
    elif stamp == "rig2d/1":
        missing = [k for k in RIG2D_REQUIRED if k not in rig]
    else:
        raise Refused(f"{path}: schema {stamp!r}; this reader takes rig2d/1")
    if missing:
        raise Refused(f"{path}: {stamp or 'unstamped'} without {', '.join(missing)} (a producer bug)")
    if rig.get("y_down", True) is not True:
        raise Refused(f"{path}: y_down is not true; rig2d/1 is image pixels, y down")
    return rig


def check_rig(rig):
    """A list of problems; empty means the rig converts."""
    fails = []
    W, H = rig["width"], rig["height"]
    bones = {}
    for b in rig["bones"]:
        n = b.get("name")
        if not isinstance(n, str) or not n:
            fails.append(f"a bone without a name: {b!r}")
            continue
        if n in bones:
            fails.append(f"bone {n}: the name is used twice")
        if BAD_NODE_CHARS.search(n):
            fails.append(f"bone {n}: a Godot node name cannot hold . : @ / \" %")
        bones[n] = b
    for n, b in bones.items():
        p = b.get("parent", "")
        if p and p not in bones:
            fails.append(f"bone {n}: parent {p} is not a bone")
        seen, cur = {n}, p
        while cur and cur in bones:
            if cur in seen:
                fails.append(f"bone {n}: its parents loop")
                break
            seen.add(cur)
            cur = bones[cur].get("parent", "")
        if not all(isinstance(b.get(k), (int, float)) for k in ("hx", "hy", "tx", "ty")):
            fails.append(f"bone {n}: hx, hy, tx, ty must be numbers")
    if not any(not b.get("parent") for b in bones.values()):
        fails.append("no root bone (one with parent \"\")")
    layers = rig["layers"]
    names = set()
    for part in rig["parts"]:
        n = part.get("name")
        if n in names:
            fails.append(f"part {n}: the name is used twice")
        names.add(n)
        if n not in layers:
            fails.append(f"part {n}: not in layers")
        if isinstance(n, str) and BAD_NODE_CHARS.search(n):
            fails.append(f"part {n}: a Godot node name cannot hold . : @ / \" %")
        pb = part.get("bones", [])
        if not 1 <= len(pb) <= 8:
            fails.append(f"part {n}: {len(pb)} bones (a part names 1 to 8)")
        for b in pb:
            if b not in bones:
                fails.append(f"part {n}: bone {b} does not exist")
        verts, idx, bw = part.get("verts", []), part.get("indices", []), part.get("bw", [])
        if len(verts) % 2:
            fails.append(f"part {n}: an odd number of vertex coordinates")
            continue
        nv = len(verts) // 2
        if nv == 0:
            continue
        xs, ys = verts[0::2], verts[1::2]
        if min(xs) < -0.5 or max(xs) > W + 0.5 or min(ys) < -0.5 or max(ys) > H + 0.5:
            fails.append(f"part {n}: vertices outside the {W}x{H} canvas")
        if len(idx) % 3 or any((not isinstance(i, int)) or i < 0 or i >= nv for i in idx):
            fails.append(f"part {n}: indices are not triangles of its {nv} vertices")
        if len(bw) != 4 * nv:
            fails.append(f"part {n}: bw has {len(bw)} numbers, {4 * nv} expected (two pairs per vertex)")
            continue
        worst = 0.0
        for v in range(nv):
            i0, w0, i1, w1 = bw[4 * v:4 * v + 4]
            if i0 != int(i0) or i1 != int(i1) or not (0 <= i0 < len(pb) and 0 <= i1 < len(pb)):
                fails.append(f"part {n}: vertex {v} weights a bone index outside its {len(pb)} bones")
                break
            if w0 < 0 or w1 < 0:
                fails.append(f"part {n}: vertex {v} has a negative weight")
                break
            worst = max(worst, abs(w0 + w1 - 1.0))
        if worst > WEIGHT_TOL:
            fails.append(f"part {n}: weights sum to 1 +- {worst:.4f} at worst (limit {WEIGHT_TOL})")
    for s in rig.get("swaps", []) or []:
        for lay in s.get("layers", []):
            if lay not in layers:
                fails.append(f"swap {s.get('category')}: layer {lay} is not in layers")
    return fails


# ---------------------------------------------------------------- building the scene text

def bone_paths(rig):
    by = {b["name"]: b for b in rig["bones"]}

    def path(n):
        chain = []
        while n:
            chain.append(n)
            n = by[n].get("parent", "")
        return "/".join(reversed(chain))
    return {n: path(n) for n in by}


def pick_origin(rig, mode):
    roots = [b for b in rig["bones"] if not b.get("parent")]
    if mode == "root":
        return roots[0]["hx"], roots[0]["hy"]
    if mode == "ground":
        ys = [y for p in rig["parts"] for y in p.get("verts", [])[1::2]]
        return roots[0]["hx"], (max(ys) if ys else rig["height"])
    m = re.fullmatch(r"(-?\d+(?:\.\d+)?),(-?\d+(?:\.\d+)?)", mode)
    if not m:
        raise Refused("--origin takes ground, root or X,Y")
    return float(m.group(1)), float(m.group(2))


def hidden_layers(rig, rig_dir):
    man = os.path.join(rig_dir, "manifest.json")
    if os.path.isfile(man):
        try:
            data = json.loads(open(man, encoding="utf-8").read())
            return {l["name"] for l in data.get("layers", []) if l.get("hidden")}
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            print(f"WARN {man}: unreadable, hidden layers taken from swaps", file=sys.stderr)
    out = set()
    for s in rig.get("swaps", []) or []:
        out.update(s.get("layers", [])[1:])
    return out


def build_scene(rig, rig_path, out, name, mode, origin_mode, project):
    rig_dir = os.path.dirname(os.path.abspath(rig_path))
    ox, oy = pick_origin(rig, origin_mode)
    paths = bone_paths(rig)
    by = {b["name"]: b for b in rig["bones"]}
    layers = rig["layers"]
    order = {n: i for i, n in enumerate(layers)}
    parts = sorted([p for p in rig["parts"] if p.get("verts")], key=lambda p: order[p["name"]], reverse=True)
    skipped = [p["name"] for p in rig["parts"] if not p.get("verts")]
    hidden = hidden_layers(rig, rig_dir)
    ext, lines_parts = [], []
    for p in parts:
        png = os.path.join(rig_dir, p["name"] + ".png")
        if not os.path.isfile(png):
            raise IOFail(f"layer PNG {png} not found")
        w, h = png_size(png)
        if (w, h) != (rig["width"], rig["height"]):
            raise Refused(f"{png} is {w}x{h}; rig2d/1 layers are full-canvas {rig['width']}x{rig['height']}")
        ext.append(rel_res(png, out, project))
    swap_paths = {}
    body = []
    head = [f"; written by rig2d_to_scene.py from {os.path.basename(rig_path)} (rig2d/1, view {rig['view']}, "
            f"mode {mode}); origin {num(ox)},{num(oy)} in canvas pixels", "[gd_scene format=3]", ""]
    for i, e in enumerate(ext, 1):
        head.append(f'[ext_resource type="Texture2D" path="{e}" id="{i}"]')
    head.append("")
    body += [f'[node name="{name}" type="Node2D"]', f"metadata/rig2d_origin = {vec(ox, oy)}",
             f"metadata/rig2d_view = {gd_str(rig['view'])}"]
    for key in ("face", "sway"):
        if rig.get(key) is not None:
            body.append(f"metadata/rig2d_{key} = {gd_value(rig[key])}")
    swaps_line_at = len(body)
    body += ["", '[node name="Skeleton2D" type="Skeleton2D" parent="."]', ""]
    done = set()

    def emit_bone(n):
        if n in done:
            return
        b = by[n]
        par = b.get("parent", "")
        if par:
            emit_bone(par)
        px, py = (by[par]["hx"], by[par]["hy"]) if par else (ox, oy)
        x, y = b["hx"] - px, b["hy"] - py
        length = math.hypot(b["tx"] - b["hx"], b["ty"] - b["hy"])
        angle = math.degrees(math.atan2(b["ty"] - b["hy"], b["tx"] - b["hx"]))
        parent_path = "Skeleton2D" + ("/" + paths[par] if par else "")
        body.extend([f'[node name="{n}" type="Bone2D" parent="{parent_path}"]', f"position = {vec(x, y)}",
                     f"rest = Transform2D(1, 0, 0, 1, {num(x)}, {num(y)})",
                     "auto_calculate_length_and_angle = false", f"length = {num(max(length, 1.0))}",
                     f"bone_angle = {num(angle)}", ""])
        done.add(n)

    for b in rig["bones"]:
        emit_bone(b["name"])
    if mode == "mesh":
        body += ['[node name="Parts" type="Node2D" parent="."]', ""]
    for k, p in enumerate(parts, 1):
        verts = p["verts"]
        nv = len(verts) // 2
        n = p["name"]
        if mode == "mesh":
            dense = {i: [0.0] * nv for i in range(len(p["bones"]))}
            for v in range(nv):
                i0, w0, i1, w1 = p["bw"][4 * v:4 * v + 4]
                dense[int(i0)][v] += w0
                dense[int(i1)][v] += w1
            poly = ", ".join(f"{num(verts[2 * v] - ox)}, {num(verts[2 * v + 1] - oy)}" for v in range(nv))
            uv = ", ".join(num(c) for c in verts)
            tris = ", ".join("PackedInt32Array(" + ", ".join(str(i) for i in p["indices"][t:t + 3]) + ")"
                             for t in range(0, len(p["indices"]), 3))
            bones_v = ", ".join(f'{gd_str(paths[b])}, PackedFloat32Array({", ".join(num(w) for w in dense[i])})'
                                for i, b in enumerate(p["bones"]))
            body += [f'[node name="{n}" type="Polygon2D" parent="Parts"]']
            if n in hidden:
                body.append("visible = false")
            body += [f'texture = ExtResource("{k}")', 'skeleton = NodePath("../../Skeleton2D")',
                     f"polygon = PackedVector2Array({poly})", f"uv = PackedVector2Array({uv})",
                     f"polygons = [{tris}]", f"bones = [{bones_v}]", ""]
            node_path = f"Parts/{n}"
        else:
            totals = [0.0] * len(p["bones"])
            for v in range(nv):
                i0, w0, i1, w1 = p["bw"][4 * v:4 * v + 4]
                totals[int(i0)] += w0
                totals[int(i1)] += w1
            bone = p["bones"][max(range(len(totals)), key=lambda i: totals[i])]
            xs, ys = verts[0::2], verts[1::2]
            x0, y0 = max(0, math.floor(min(xs))), max(0, math.floor(min(ys)))
            x1, y1 = min(rig["width"], math.ceil(max(xs))), min(rig["height"], math.ceil(max(ys)))
            bx, by_ = by[bone]["hx"], by[bone]["hy"]
            child_bones = {c["name"] for c in rig["bones"] if c.get("parent") == bone}
            node = n + "_part" if n in child_bones else n
            parent = "Skeleton2D/" + paths[bone]
            body += [f'[node name="{node}" type="Sprite2D" parent="{parent}"]']
            if n in hidden:
                body.append("visible = false")
            body += [f"z_index = {len(layers) - 1 - order[n]}", f'texture = ExtResource("{k}")', "centered = false",
                     f"position = {vec(x0 - bx, y0 - by_)}", "region_enabled = true",
                     f"region_rect = Rect2({x0}, {y0}, {x1 - x0}, {y1 - y0})", ""]
            node_path = f"{parent}/{node}"
        for s in rig.get("swaps", []) or []:
            if n in s.get("layers", []):
                labels = s.get("labels", [])
                i = s["layers"].index(n)
                label = labels[i] if i < len(labels) else n
                swap_paths.setdefault(s["category"], {})[label] = node_path
    if swap_paths:
        sw = "{" + ", ".join(gd_str(c) + ": {" + ", ".join(f"{gd_str(l)}: NodePath({gd_str(p)})" for l, p in d.items()) + "}"
                             for c, d in swap_paths.items()) + "}"
        body.insert(swaps_line_at, f"metadata/rig2d_swaps = {sw}")
    try:
        os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
        with open(out, "w", encoding="utf-8") as f:
            f.write("\n".join(head + body).rstrip() + "\n")
    except OSError as e:
        raise IOFail(f"cannot write {out}: {e}")
    return len(by), len(parts), skipped, (ox, oy)


def run(args):
    rig = load_rig(args.rig)
    fails = check_rig(rig)
    for f in fails:
        print(f"FAIL {f}")
    nb, np_ = len(rig["bones"]), len(rig["parts"])
    if fails:
        print(f"rig2d_to_scene: FAIL {len(fails)} problems in {nb} bones and {np_} parts; nothing written")
        return 2
    if args.check_only:
        print(f"rig2d_to_scene: PASS {nb} bones, {np_} parts checked")
        return 0
    out = args.out or os.path.join(os.path.dirname(os.path.abspath(args.rig)), args.name.lower() + "_rig.tscn")
    if not out.endswith(".tscn"):
        raise Refused("--out must name a .tscn file")
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", args.name):
        raise Refused("--name: letters, digits and _ only")
    project = find_project(out)
    if project is None:
        print(f"WARN no project.godot above {out}: texture paths are written relative to it anyway", file=sys.stderr)
    nb, nparts, skipped, origin = build_scene(rig, args.rig, out, args.name, args.mode, args.origin, project)
    for s in skipped:
        print(f"NOTE part {s} has no mesh and was left out")
    print(f"wrote {out}")
    print(f"rig2d_to_scene: OK {nb} bones, {nparts} parts ({args.mode}), origin {num(origin[0])},{num(origin[1])}")
    return 0


# ---------------------------------------------------------------- selftest

def write_png(path, w, h, colour, box):
    x0, y0, x1, y1 = box
    row_off = b"\x00\x00\x00\x00"
    rows = []
    for y in range(h):
        line = bytearray(row_off * w)
        if y0 <= y < y1:
            line[x0 * 4:x1 * 4] = bytes(colour + (255,)) * (x1 - x0)
        rows.append(b"\x00" + bytes(line))

    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
                + chunk(b"IDAT", zlib.compress(b"".join(rows))) + chunk(b"IEND", b""))


def quad(x0, y0, x1, y1):
    return [x0, y0, x1, y0, x1, y1, x0, y1], [0, 1, 2, 0, 2, 3]


def sample_rig():
    """A small courier, front view, 64 x 96: hips > chest > head, one arm and one leg chain."""
    bones = [
        {"name": "hips", "parent": "", "hx": 32, "hy": 56, "tx": 32, "ty": 44},
        {"name": "chest", "parent": "hips", "hx": 32, "hy": 44, "tx": 32, "ty": 30},
        {"name": "head", "parent": "chest", "hx": 32, "hy": 30, "tx": 32, "ty": 8},
        {"name": "upperarm_R", "parent": "chest", "hx": 22, "hy": 32, "tx": 18, "ty": 46},
        {"name": "forearm_R", "parent": "upperarm_R", "hx": 18, "hy": 46, "tx": 16, "ty": 60},
        {"name": "hand_R", "parent": "forearm_R", "hx": 16, "hy": 60, "tx": 15, "ty": 66},
        {"name": "thigh_R", "parent": "hips", "hx": 28, "hy": 58, "tx": 28, "ty": 74},
        {"name": "shin_R", "parent": "thigh_R", "hx": 28, "hy": 74, "tx": 28, "ty": 90},
    ]

    def part(name, bnames, box, bw):
        v, i = quad(*box)
        return {"name": name, "bones": bnames, "verts": v, "indices": i, "bw": bw}
    parts = [
        part("arm_R", ["upperarm_R", "forearm_R"], (12, 30, 24, 62), [0, 1, 0, 0, 0, 1, 0, 0, 1, 1, 0, 0, 1, 1, 0, 0]),
        part("eyes_open", ["head"], (26, 16, 38, 22), [0, 1, 0, 0] * 4),
        part("eyes_closed", ["head"], (26, 16, 38, 22), [0, 1, 0, 0] * 4),
        part("head", ["head"], (22, 6, 42, 32), [0, 1, 0, 0] * 4),
        part("torso", ["hips", "chest"], (24, 30, 40, 58), [1, 1, 0, 0, 1, 1, 0, 0, 0, 0.5, 1, 0.5, 0, 0.5, 1, 0.5]),
        part("leg_R", ["thigh_R", "shin_R"], (24, 56, 32, 92), [0, 1, 0, 0, 0, 1, 0, 0, 1, 1, 0, 0, 1, 1, 0, 0]),
    ]
    return {"schema": "rig2d/1", "tool": "selftest", "view": "front", "facing": "front", "width": 64, "height": 96,
            "y_down": True, "sides": ["R", "L"], "layers": [p["name"] for p in parts], "bones": bones, "parts": parts,
            "swaps": [{"category": "eyes", "labels": ["open", "closed"], "layers": ["eyes_open", "eyes_closed"]}],
            "joints": [{"name": "shoulder_R", "x": 22, "y": 32}],
            "face": {"head_w": 20, "max_shift": 1.5, "parallax": [{"bone": "head", "k": 1}]},
            "sway": [{"bone": "head", "deg": 4, "period": 2, "phase": 0}]}


TEST_GD = r'''extends SceneTree
const Rig = preload("res://tools/rig2d_builder.gd")
var fails: PackedStringArray = []
var passes := 0
var rig: Dictionary
var mesh: Node2D
var cut: Node2D
var built: Node2D
var target: Marker2D
var n := 0

func check(ok: bool, what: String) -> void:
	if ok:
		passes += 1
	else:
		fails.append(what)
		print("CHECK FAIL ", what)

func _initialize() -> void:
	rig = JSON.parse_string(FileAccess.get_file_as_string("res://art/courier/rig/rig2d.json"))
	mesh = (load("res://art/courier/courier_rig.tscn") as PackedScene).instantiate()
	cut = (load("res://art/courier/courier_cutout.tscn") as PackedScene).instantiate()
	built = Rig.build("res://art/courier/rig/rig2d.json")
	check(built != null, "the in-engine builder builds")
	root.add_child.call_deferred(mesh)
	root.add_child.call_deferred(cut)
	if built:
		root.add_child.call_deferred(built)
	process_frame.connect(_tick)

func near(a: Vector2, b: Vector2, tol: float = 0.01) -> bool:
	return a.distance_to(b) <= tol

func check_scene(scene: Node2D, label: String) -> void:
	var origin: Vector2 = scene.get_meta(&"rig2d_origin")
	check(origin == Vector2(32, 92), "%s origin %s" % [label, origin])
	var sk: Skeleton2D = scene.get_node("Skeleton2D")
	check(sk.get_bone_count() == 8, "%s bone count %d" % [label, sk.get_bone_count()])
	for b: Dictionary in rig["bones"]:
		var bone := find_bone(sk, b["name"])
		check(bone != null, "%s bone %s" % [label, b["name"]])
		if bone == null:
			continue
		var head := Vector2(b["hx"], b["hy"]) - origin
		var tail := Vector2(b["tx"], b["ty"]) - origin
		check(near(bone.global_position, head), "%s %s head %s want %s" % [label, b["name"], bone.global_position, head])
		check(is_equal_approx(bone.get_bone_angle(), (tail - head).angle()), "%s %s angle %f" % [label, b["name"], bone.get_bone_angle()])
		check(is_equal_approx(bone.get_length(), maxf((tail - head).length(), 1.0)), "%s %s length" % [label, b["name"]])
		check(bone.rest == bone.transform and bone.rotation == 0.0, "%s %s rest" % [label, b["name"]])
	var problems := Rig.check(scene)
	check(problems.is_empty(), "%s check(): %s" % [label, problems])
	var parts: Node = scene.get_node("Parts")
	var names: PackedStringArray = []
	for c in parts.get_children():
		names.append(c.name)
	var want := PackedStringArray(rig["layers"])
	want.reverse()
	check(names == want, "%s draw order %s" % [label, names])
	var torso: Polygon2D = parts.get_node("torso")
	check(torso.get_bone_count() == 2 and str(torso.get_bone_path(1)) == "hips/chest", "%s torso bones" % label)
	check(torso.get_bone_weights(0) == PackedFloat32Array([0, 0, 0.5, 0.5]), "%s torso hips weights %s" % [label, torso.get_bone_weights(0)])
	check(torso.get_bone_weights(1) == PackedFloat32Array([1, 1, 0.5, 0.5]), "%s torso chest weights %s" % [label, torso.get_bone_weights(1)])
	for i in torso.polygon.size():
		check(near(torso.polygon[i] + origin, torso.uv[i]), "%s torso vertex %d at rest on its layer pixel" % [label, i])
	check(not parts.get_node("eyes_closed").visible and parts.get_node("eyes_open").visible, "%s swap rest state" % label)
	check(Rig.set_swap(scene, "eyes", "closed"), "%s set_swap" % label)
	check(parts.get_node("eyes_closed").visible and not parts.get_node("eyes_open").visible, "%s swap to closed" % label)
	check(not Rig.set_swap(scene, "eyes", "squint"), "%s unknown label refused" % label)

func find_bone(sk: Skeleton2D, bname: String) -> Bone2D:
	for i in sk.get_bone_count():
		if sk.get_bone(i).name == bname:
			return sk.get_bone(i)
	return null

func _tick() -> void:
	n += 1
	if n == 2:
		check_scene(mesh, "tscn")
		if built:
			check_scene(built, "built")
		# a broken weight is reported by check()
		var arm: Polygon2D = mesh.get_node("Parts/arm_R")
		var w := arm.get_bone_weights(0)
		w[0] = 0.7
		arm.set_bone_weights(0, w)
		var problems := Rig.check(mesh)
		check(problems.size() == 1 and "arm_R" in problems[0], "check() reports the broken weight: %s" % [problems])
		w[0] = 1.0
		arm.set_bone_weights(0, w)
		# cut-out: each part on its heaviest bone, z order from the layer order, at rest where the layer is
		var origin: Vector2 = cut.get_meta(&"rig2d_origin")
		var count: int = rig["layers"].size()
		for i in count:
			var lname: String = rig["layers"][i]
			var found := cut.find_children(lname, "Sprite2D", true, false)
			var spr: Sprite2D = found[0] if found.size() == 1 else null
			check(spr != null, "cutout part %s" % lname)
			if spr == null:
				continue
			check(spr.z_index == count - 1 - i, "cutout %s z %d" % [lname, spr.z_index])
			check(near(spr.global_position, spr.region_rect.position - origin), "cutout %s at rest %s" % [lname, spr.global_position])
		check(cut.find_children("arm_R", "Sprite2D", true, false)[0].get_parent().name == "upperarm_R", "cutout arm on its heaviest bone")
		# two-bone IK on the arm chain
		target = Marker2D.new()
		target.name = "Target"
		mesh.add_child(target)
		target.position = Vector2(-4, -40)
		var sk: Skeleton2D = mesh.get_node("Skeleton2D")
		Rig.add_two_bone_ik(sk, NodePath("hips/chest/upperarm_R"), NodePath("hips/chest/upperarm_R/forearm_R"), NodePath("../Target"))
		# the idle sway from the rig's metadata
		var anim := Rig.sway_idle(mesh)
		check(anim != null and anim.get_track_count() == 1, "sway idle has one track")
		var lib := AnimationLibrary.new()
		lib.add_animation(&"idle", anim)
		var player := AnimationPlayer.new()
		player.name = "AnimationPlayer"
		mesh.add_child(player)
		player.add_animation_library(&"", lib)
		player.play(&"idle")
		player.advance(0.5)
		var head: Bone2D = mesh.get_node("Skeleton2D/hips/chest/head")
		check(is_equal_approx(head.rotation, deg_to_rad(4.0)), "sway at t=0.5 s: %f rad" % head.rotation)
		player.advance(0.5)
		check(absf(head.rotation) < 1e-4, "sway at t=1 s: %f rad" % head.rotation)
	elif n == 8:
		var fore: Bone2D = mesh.get_node("Skeleton2D/hips/chest/upperarm_R/forearm_R")
		var tip := fore.global_transform * (Vector2.from_angle(fore.get_bone_angle()) * fore.get_length())
		check(near(tip, target.global_position, 0.5), "IK: forearm tip %s, target %s" % [tip, target.global_position])
		mesh.queue_free()
		cut.queue_free()
		if built:
			built.queue_free()
	elif n == 10:
		print("RIG_TEST_DONE pass=%d fail=%d" % [passes, fails.size()])
		quit(0 if fails.is_empty() else 1)
'''

MARKER = re.compile(r"^\s*(SCRIPT ERROR:|SHADER ERROR:|ERROR:|WARNING:)|handle_crash:|Program crashed with signal")
ANSI = re.compile(r"\x1b\[[0-9;]*m")


def resolve_godot(arg):
    g = arg or os.environ.get("GODOT_BIN")
    if not g:
        return None
    if g.endswith(".app") and os.path.isdir(g):
        g = os.path.join(g, "Contents", "MacOS", "Godot")
    return g


def run_godot(godot, proj, args, timeout):
    try:
        r = subprocess.run([godot, "--headless", "-l", "en", "--path", proj] + args,
                           capture_output=True, text=True, timeout=timeout)
    except (subprocess.TimeoutExpired, OSError):
        return None, ""
    return r.returncode, ANSI.sub("", r.stdout + "\n" + r.stderr)


def call(argv):
    try:
        return main(argv)
    except SystemExit as e:
        return e.code


def selftest(godot_arg):
    ok = True

    def expect(label, got, want):
        nonlocal ok
        good = got == want
        ok &= good
        print(f"{'ok  ' if good else 'FAIL'} {label}: exit {got} (want {want})")

    here = os.path.dirname(os.path.abspath(__file__))
    tmp = tempfile.mkdtemp(prefix="g2drig_")
    try:
        proj = os.path.join(tmp, "proj")
        rdir = os.path.join(proj, "art", "courier", "rig")
        os.makedirs(rdir)
        os.makedirs(os.path.join(proj, "tools"))
        with open(os.path.join(proj, "project.godot"), "w") as f:
            f.write('config_version=5\n\n[application]\n\nconfig/name="g2drig_selftest"\n')
        shutil.copy(os.path.join(here, "..", "resources", "rig2d_builder.gd"), os.path.join(proj, "tools", "rig2d_builder.gd"))
        rig = sample_rig()
        colours = [(200, 60, 60), (250, 250, 250), (20, 20, 20), (230, 190, 150), (60, 90, 200), (60, 60, 80)]
        for p, c in zip(rig["parts"], colours):
            xs, ys = p["verts"][0::2], p["verts"][1::2]
            write_png(os.path.join(rdir, p["name"] + ".png"), 64, 96, c, (min(xs), min(ys), max(xs), max(ys)))
        rp = os.path.join(rdir, "rig2d.json")
        json.dump(rig, open(rp, "w"), indent=1)
        art = os.path.join(proj, "art", "courier")
        expect("check-only", call([rp, "--check-only"]), 0)
        expect("mesh scene", call([rp, "--out", os.path.join(art, "courier_rig.tscn")]), 0)
        expect("cutout scene", call([rp, "--mode", "cutout", "--out", os.path.join(art, "courier_cutout.tscn")]), 0)
        bad = os.path.join(tmp, "bad")
        os.makedirs(bad)

        def variant(label, change, want, args=()):
            r = sample_rig()
            change(r)
            path = os.path.join(bad, re.sub(r"[^a-z0-9]+", "_", label) + ".json")
            json.dump(r, open(path, "w"))
            expect(label, call([path, "--check-only", *args]), want)
        variant("weights not summing to one", lambda r: r["parts"][0]["bw"].__setitem__(1, 0.6), 2)
        variant("part names a missing bone", lambda r: r["parts"][3]["bones"].__setitem__(0, "skull"), 2)
        variant("bone with a missing parent", lambda r: r["bones"][2].__setitem__("parent", "neck"), 2)
        variant("part not in layers", lambda r: r["layers"].remove("torso"), 2)
        variant("index past the vertices", lambda r: r["parts"][1]["indices"].__setitem__(2, 9), 2)
        variant("rig2d/2 stamp refused", lambda r: r.__setitem__("schema", "rig2d/2"), 1)
        variant("rig2d/1 without parts refused", lambda r: r.pop("parts"), 1)
        os.rename(os.path.join(rdir, "torso.png"), os.path.join(rdir, "torso.bak"))
        expect("missing layer PNG", call([rp, "--out", os.path.join(art, "x.tscn")]), 3)
        os.rename(os.path.join(rdir, "torso.bak"), os.path.join(rdir, "torso.png"))
        expect("bad flag", call([rp, "--no-such-flag"]), 1)
        godot = resolve_godot(godot_arg)
        if not godot:
            print("rig2d_to_scene selftest: UNVERIFIED no Godot binary (set GODOT_BIN or pass --godot)")
            return 3
        with open(os.path.join(proj, "run_test.gd"), "w") as f:
            f.write(TEST_GD)
        code, text = run_godot(godot, proj, ["--import"], 240)
        if code is None:
            print("rig2d_to_scene selftest: UNVERIFIED the import timed out or did not start")
            return 3
        bad_lines = [l.strip() for l in text.splitlines() if MARKER.search(l)]
        code, text = run_godot(godot, proj, ["--fixed-fps", "60", "--quit-after", "600", "-s", "res://run_test.gd"], 120)
        if code is None:
            print("rig2d_to_scene selftest: UNVERIFIED the test run timed out")
            return 3
        bad_lines += [l.strip() for l in text.splitlines() if MARKER.search(l)]
        for line in text.splitlines():
            if line.startswith("CHECK FAIL"):
                print(line)
        for line in bad_lines:
            print(f"FAIL marker: {line}")
        done = re.search(r"RIG_TEST_DONE pass=(\d+) fail=(\d+)", text)
        if not done:
            print(text[-3000:])
            print("rig2d_to_scene selftest: UNVERIFIED no RIG_TEST_DONE sentinel")
            return 3
        good = done.group(2) == "0" and int(done.group(1)) > 0 and not bad_lines
        ok &= good
        print(f"{'ok  ' if good else 'FAIL'} Godot: {done.group(0)}, {len(bad_lines)} marker lines")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print(f"rig2d_to_scene selftest: {'PASS' if ok else 'FAIL'}")
    return 0 if ok else 1


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] in ("selftest", "--selftest"):
        p = Parser(prog="rig2d_to_scene.py selftest")
        p.add_argument("--godot", help="the Godot binary (else GODOT_BIN)")
        return selftest(p.parse_args(argv[1:]).godot)
    p = Parser(prog="rig2d_to_scene.py", description=__doc__.split("\n")[0])
    p.add_argument("rig", help="rig2d.json (the layer PNGs beside it)")
    p.add_argument("--out", help="the .tscn to write (default: <name>_rig.tscn beside rig2d.json)")
    p.add_argument("--name", default="Courier", help="the root node's name (default Courier)")
    p.add_argument("--mode", choices=("mesh", "cutout"), default="mesh",
                   help="mesh: skinned Polygon2D parts (default); cutout: a Sprite2D per part on its bone")
    p.add_argument("--origin", default="ground", help="ground (default), root, or X,Y in canvas pixels")
    p.add_argument("--check-only", action="store_true", help="run the checks, write nothing")
    a = p.parse_args(argv)
    try:
        return run(a)
    except Refused as e:
        print(f"rig2d_to_scene: REFUSED {e}", file=sys.stderr)
        return 1
    except IOFail as e:
        print(f"rig2d_to_scene: IO ERROR {e}", file=sys.stderr)
        return 3


if __name__ == "__main__":
    sys.exit(main())
