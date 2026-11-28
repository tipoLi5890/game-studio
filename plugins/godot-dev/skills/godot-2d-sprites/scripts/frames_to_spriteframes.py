#!/usr/bin/env python3
"""frames_to_spriteframes.py — frames/1 folders, or a grid sheet, to a Godot SpriteFrames .tres.

Writes the resource as text, so no Godot run is needed to convert. One animation per frames/1
folder (its `fps_hint`, its `loop`), or one per `--anim` range of a hand-made grid sheet.

  # two frame folders from game-assets into one SpriteFrames, packed into one atlas sheet
  frames_to_spriteframes.py game/art/courier/courier_run=run game/art/courier/courier_land=land \\
      --out game/art/courier/courier.tres --scene game/art/courier/courier.tscn
  # the same frames, each PNG its own texture (one canvas and pivot for every animation)
  frames_to_spriteframes.py game/art/courier/courier_run=run --layout files --out game/art/courier/run.tres
  # a grid sheet drawn by hand: cells read left to right, top to bottom
  frames_to_spriteframes.py --sheet game/art/sentry/sentry.png --cell 32x32 \\
      --anim idle=0-3@6 --anim alert=4-6@10:once --pivot 0.5,0 --out game/art/sentry/sentry.tres

The pivot. frames/1 `pivot_norm` [x, y] is a fraction of the canvas with the origin bottom-left
and y up. Godot 2D is y down from the top-left, so the pivot in texture pixels is
(x * W, (1 - y) * H). The node is seated with `centered = false` and `offset = -pivot`, which puts
the pivot (the feet, for a ground set) on the node's position. Atlas mode packs every frame into
a common box when the animations differ in canvas or pivot, so one offset serves every animation;
files mode refuses that mix. The pivot, the box, `reference_core_height_px` and a pixel set's
`block_px` are written as metadata on the resource (`pivot_px`, `box_px`, `core_height_px`,
`pixel_block_px`).

Paths: every texture is referenced by a path relative to the .tres (Godot resolves it against the
resource's own folder), so the textures must sit inside the same Godot project; the script finds
the project by the nearest project.godot above --out and refuses a texture outside it.

Pixel art (`--pixel-art auto` takes it from a frames/1 `pixel` block): a `.import` beside each
texture that has none (lossless, no mipmaps, detect_3d off), `texture_filter = 1` (nearest) on the
scene's node, and a NOTE naming the project setting for nearest filtering everywhere. An existing
`.import` is never rewritten.

Exit codes: 0 written (or the selftest passed) · 1 usage, refused input, or a failed selftest ·
3 a missing or unreadable file, or (selftest) no Godot binary, a timeout or a missing sentinel.
`frames_to_spriteframes.py selftest` (or --selftest) needs GODOT_BIN or --godot: it builds frame
folders and a grid sheet in a temp project, converts them, imports the project headless and
asserts animation names, frame counts, speeds, loops, regions, the pixel under each pivot, the
seated offset, the one-shot's end, the .import settings and the in-engine builder
(resources/sprite_frames_builder.gd); plus the refusal exit codes.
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

FRAMES1_REQUIRED = ("schema", "tool", "canvas", "pivot_norm", "key_color", "fps_hint", "loop",
                    "register", "verdict", "frames")
UNSTAMPED_NEEDED = ("canvas", "pivot_norm", "fps_hint", "loop", "frames")
PIXEL_IMPORT = ('[remap]\n\nimporter="texture"\ntype="CompressedTexture2D"\n\n[params]\n\n'
                'compress/mode=0\nmipmaps/generate=false\ndetect_3d/compress_to=0\n')


class Refused(Exception):
    """Input the script will not convert: exit 1."""


class IOFail(Exception):
    """A missing or unreadable file: exit 3."""


class Parser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        print(f"frames_to_spriteframes: error: {message}", file=sys.stderr)
        sys.exit(1)


# ---------------------------------------------------------------- PNG, standard library only

def png_size(path):
    try:
        with open(path, "rb") as f:
            head = f.read(33)
    except OSError as e:
        raise IOFail(f"cannot read {path}: {e}")
    if len(head) < 33 or head[:8] != b"\x89PNG\r\n\x1a\n" or head[12:16] != b"IHDR":
        raise IOFail(f"not a PNG: {path}")
    return struct.unpack(">II", head[16:24])


def read_png(path):
    """(w, h, RGBA bytearray) of an 8-bit, non-interlaced PNG of any colour type."""
    try:
        data = open(path, "rb").read()
    except OSError as e:
        raise IOFail(f"cannot read {path}: {e}")
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise IOFail(f"not a PNG: {path}")
    pos, idat, plte, trns, ihdr = 8, [], None, None, None
    while pos + 8 <= len(data):
        n, kind = struct.unpack(">I4s", data[pos:pos + 8])
        body = data[pos + 8:pos + 8 + n]
        pos += 12 + n
        if kind == b"IHDR":
            ihdr = struct.unpack(">IIBBBBB", body)
        elif kind == b"PLTE":
            plte = body
        elif kind == b"tRNS":
            trns = body
        elif kind == b"IDAT":
            idat.append(body)
        elif kind == b"IEND":
            break
    if ihdr is None:
        raise IOFail(f"no IHDR in {path}")
    w, h, depth, ctype, _comp, _filt, interlace = ihdr
    if depth != 8 or interlace != 0:
        raise Refused(f"{path}: bit depth {depth}, interlace {interlace}; write 8-bit, non-interlaced PNGs")
    bpp = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}.get(ctype)
    if bpp is None:
        raise Refused(f"{path}: PNG colour type {ctype} is not supported")
    if trns is not None and ctype in (0, 2):
        raise Refused(f"{path}: a tRNS colour key on colour type {ctype}; write RGBA instead")
    try:
        raw = zlib.decompress(b"".join(idat))
    except zlib.error as e:
        raise IOFail(f"{path}: corrupt image data ({e})")
    stride = w * bpp
    if len(raw) < h * (stride + 1):
        raise IOFail(f"{path}: truncated image data")
    px = _unfilter(raw, w, h, bpp, path)
    if ctype == 6:
        return w, h, px
    out = bytearray(w * h * 4)
    if ctype == 2:
        out[0::4], out[1::4], out[2::4] = px[0::3], px[1::3], px[2::3]
        out[3::4] = b"\xff" * (w * h)
    elif ctype == 0:
        out[0::4] = out[1::4] = out[2::4] = px
        out[3::4] = b"\xff" * (w * h)
    elif ctype == 4:
        out[0::4] = out[1::4] = out[2::4] = px[0::2]
        out[3::4] = px[1::2]
    else:
        if plte is None:
            raise IOFail(f"{path}: palette PNG without PLTE")
        alpha = trns or b""
        for i, idx in enumerate(px):
            out[i * 4:i * 4 + 3] = plte[idx * 3:idx * 3 + 3]
            out[i * 4 + 3] = alpha[idx] if idx < len(alpha) else 255
    return w, h, out


def _unfilter(raw, w, h, bpp, path):
    stride = w * bpp
    out = bytearray(h * stride)
    prev = bytearray(stride)
    pos = 0
    for y in range(h):
        ft = raw[pos]
        line = bytearray(raw[pos + 1:pos + 1 + stride])
        pos += stride + 1
        if ft == 1:
            for i in range(bpp, stride):
                line[i] = (line[i] + line[i - bpp]) & 255
        elif ft == 2:
            line = bytearray((a + b) & 255 for a, b in zip(line, prev))
        elif ft == 3:
            for i in range(stride):
                left = line[i - bpp] if i >= bpp else 0
                line[i] = (line[i] + ((left + prev[i]) >> 1)) & 255
        elif ft == 4:
            for i in range(stride):
                a = line[i - bpp] if i >= bpp else 0
                b = prev[i]
                c = prev[i - bpp] if i >= bpp else 0
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                line[i] = (line[i] + (a if pa <= pb and pa <= pc else (b if pb <= pc else c))) & 255
        elif ft != 0:
            raise IOFail(f"{path}: unknown PNG filter type {ft} on row {y}")
        out[y * stride:(y + 1) * stride] = line
        prev = line
    return out


def _filter_row(kind, line, prev, bpp):
    if kind == 0:
        return bytes(line)
    out = bytearray(len(line))
    for i in range(len(line)):
        a = line[i - bpp] if i >= bpp else 0
        b = prev[i]
        c = prev[i - bpp] if i >= bpp else 0
        if kind == 1:
            pr = a
        elif kind == 2:
            pr = b
        elif kind == 3:
            pr = (a + b) >> 1
        else:
            p = a + b - c
            pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
            pr = a if pa <= pb and pa <= pc else (b if pb <= pc else c)
        out[i] = (line[i] - pr) & 255
    return bytes(out)


def write_png(path, w, h, rgba, filters=(0,)):
    """An 8-bit RGBA PNG; rows cycle through `filters` (0 by default)."""
    stride = w * 4
    rows, prev = [], bytes(stride)
    for y in range(h):
        line = rgba[y * stride:(y + 1) * stride]
        kind = filters[y % len(filters)]
        rows.append(bytes([kind]) + _filter_row(kind, line, prev, 4))
        prev = line

    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    blob = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(b"".join(rows), 6)) + chunk(b"IEND", b""))
    try:
        with open(path, "wb") as f:
            f.write(blob)
    except OSError as e:
        raise IOFail(f"cannot write {path}: {e}")


def blit(dst, dw, src, sw, sh, x0, y0):
    for y in range(sh):
        o = ((y0 + y) * dw + x0) * 4
        dst[o:o + sw * 4] = src[y * sw * 4:(y + 1) * sw * 4]


# ---------------------------------------------------------------- inputs

def warn(msg):
    print(f"WARN {msg}", file=sys.stderr)


def note(msg):
    print(f"NOTE {msg}")


def read_frames_dir(path, name, accept_failed):
    fj = os.path.join(path, "frames.json")
    if not os.path.isfile(fj):
        raise IOFail(f"no frames.json in {path}")
    try:
        d = json.loads(open(fj, encoding="utf-8").read())
    except OSError as e:
        raise IOFail(f"cannot read {fj}: {e}")
    except ValueError as e:
        raise Refused(f"{fj} is not JSON: {e}")
    if not isinstance(d, dict):
        raise Refused(f"{fj}: not a JSON object")
    stamp = d.get("schema")
    if stamp is None:
        warn(f"{fj}: unstamped frames.json, read as frames/1")
        missing = [k for k in UNSTAMPED_NEEDED if k not in d]
    elif stamp == "frames/1":
        missing = [k for k in FRAMES1_REQUIRED if k not in d]
    else:
        raise Refused(f"{fj}: schema {stamp!r}; this reader takes frames/1")
    if missing:
        raise Refused(f"{fj}: stamped {stamp or 'unstamped'} but missing {', '.join(missing)} (a producer bug)")
    canvas, pn = d["canvas"], d["pivot_norm"]
    if not (isinstance(canvas, list) and len(canvas) == 2 and all(isinstance(v, int) and v >= 1 for v in canvas)):
        raise Refused(f"{fj}: canvas must be [W, H] whole pixels")
    if not (isinstance(pn, list) and len(pn) == 2 and all(isinstance(v, (int, float)) and 0 <= v <= 1 for v in pn)):
        raise Refused(f"{fj}: pivot_norm must be [x, y] fractions")
    fps = d["fps_hint"]
    if not isinstance(fps, (int, float)) or fps <= 0:
        raise Refused(f"{fj}: fps_hint must be a positive number")
    if not isinstance(d["loop"], bool):
        raise Refused(f"{fj}: loop must be a bool")
    if d.get("hold_last") is True and d["loop"]:
        raise Refused(f"{fj}: hold_last true with loop true (hold_last is a one-shot)")
    verdict = d.get("verdict")
    if isinstance(verdict, dict) and verdict.get("ok") is False:
        kinds = ", ".join(str(f.get("kind")) for f in verdict.get("faults", []) if isinstance(f, dict))
        if not accept_failed:
            raise Refused(f"{fj}: the producer's verdict failed ({kinds or 'no faults listed'}); "
                          "fix the set, or pass --accept-failed")
        warn(f"{fj}: importing a set whose verdict failed ({kinds})")
    frames = d["frames"]
    if not isinstance(frames, list) or not frames:
        raise Refused(f"{fj}: frames must be a non-empty list")
    files = []
    for f in frames:
        file = f.get("file") if isinstance(f, dict) else None
        if not isinstance(file, str) or "/" in file or "\\" in file or not file.endswith(".png"):
            raise Refused(f"{fj}: a frame without a plain .png file name: {f!r}")
        p = os.path.join(path, file)
        if not os.path.isfile(p):
            raise IOFail(f"{fj}: frame {file} not found")
        w, h = png_size(p)
        if [w, h] != canvas:
            raise Refused(f"{p}: {w}x{h}, the canvas is {canvas[0]}x{canvas[1]}")
        files.append(p)
    reg = d.get("register") if isinstance(d.get("register"), dict) else {}
    pixel = d.get("pixel") if isinstance(d.get("pixel"), dict) else None
    return {"name": name, "dir": path, "canvas": tuple(canvas), "pivot_norm": (float(pn[0]), float(pn[1])),
            "fps": float(fps), "loop": d["loop"], "files": files,
            "core": reg.get("reference_core_height_px"),
            "block": pixel.get("block_px") if pixel else None}


def parse_anim(spec):
    m = re.fullmatch(r"([A-Za-z_][A-Za-z0-9_]*)=(\d+)-(\d+)@(\d+(?:\.\d+)?)(:once)?", spec)
    if not m:
        raise Refused(f"--anim {spec!r}: use NAME=FIRST-LAST@FPS or NAME=FIRST-LAST@FPS:once")
    a, b = int(m.group(2)), int(m.group(3))
    if b < a:
        raise Refused(f"--anim {spec!r}: LAST before FIRST")
    return {"name": m.group(1), "first": a, "last": b, "fps": float(m.group(4)), "loop": not m.group(5)}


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


def num(v):
    v = round(float(v), 4)
    return str(int(v)) if v == int(v) else repr(v)


def vec(x, y):
    return f"Vector2({num(x)}, {num(y)})"


# ---------------------------------------------------------------- conversion

def plan_box(anims):
    """The frame box and each animation's shift into it; exact when every animation agrees."""
    piv = [(a["pivot_norm"][0] * a["canvas"][0], (1 - a["pivot_norm"][1]) * a["canvas"][1]) for a in anims]
    if all(a["canvas"] == anims[0]["canvas"] and p == piv[0] for a, p in zip(anims, piv)):
        return anims[0]["canvas"], piv[0], [(0, 0)] * len(anims)
    ip = [(round(x), round(y)) for x, y in piv]
    err = max(math.hypot(x - ix, y - iy) for (x, y), (ix, iy) in zip(piv, ip))
    if err > 0.01:
        note(f"pivots rounded to whole pixels to pack one box (largest shift {err:.2f} px)")
    left = max(x for x, _ in ip)
    top = max(y for _, y in ip)
    right = max(a["canvas"][0] - x for a, (x, _) in zip(anims, ip))
    bottom = max(a["canvas"][1] - y for a, (_, y) in zip(anims, ip))
    return (left + right, top + bottom), (left, top), [(left - x, top - y) for x, y in ip]


def write_tres(out, ext, subs, anims_text, meta, sources):
    lines = [f"; written by frames_to_spriteframes.py from {sources}", '[gd_resource type="SpriteFrames" format=3]', ""]
    for i, path in enumerate(ext, 1):
        lines += [f'[ext_resource type="Texture2D" path="{path}" id="{i}"]']
    if ext:
        lines.append("")
    for sid, tex, (x, y, w, h), clip in subs:
        lines += [f'[sub_resource type="AtlasTexture" id="{sid}"]', f'atlas = ExtResource("{tex}")',
                  f"region = Rect2({x}, {y}, {w}, {h})"] + (["filter_clip = true"] if clip else []) + [""]
    lines += ["[resource]", "animations = [" + ", ".join(anims_text) + "]"]
    lines += [f"metadata/{k} = {v}" for k, v in meta]
    try:
        os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
        with open(out, "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
    except OSError as e:
        raise IOFail(f"cannot write {out}: {e}")


def anim_text(name, frame_refs, fps, loop):
    frames = ", ".join('{\n"duration": 1.0,\n"texture": ' + r + "\n}" for r in frame_refs)
    return ('{\n"frames": [' + frames + '],\n"loop": ' + ("1" if loop else "0") + ',\n"name": &"' + name
            + '",\n"speed": ' + num(fps) + "\n}")


def write_import(png, pixel, written):
    if not pixel:
        return
    imp = png + ".import"
    if os.path.exists(imp):
        note(f"{imp} exists and was left as it is: check compress/mode=0, mipmaps/generate=false")
        return
    try:
        with open(imp, "w", encoding="utf-8") as f:
            f.write(PIXEL_IMPORT)
    except OSError as e:
        raise IOFail(f"cannot write {imp}: {e}")
    written.append(imp)


def write_scene(path, tres, node, first_anim, pivot, pixel, project):
    lines = ['[gd_scene format=3]', "", f'[ext_resource type="SpriteFrames" path="{rel_res(tres, path, project)}" id="1"]',
             "", f'[node name="{node}" type="AnimatedSprite2D"]']
    if pixel:
        lines.append("texture_filter = 1")
    lines += ['sprite_frames = ExtResource("1")', f'animation = &"{first_anim}"', "centered = false",
              f"offset = {vec(-pivot[0], -pivot[1])}"]
    try:
        with open(path, "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
    except OSError as e:
        raise IOFail(f"cannot write {path}: {e}")


def convert(args):
    out = args.out
    if not out.endswith(".tres"):
        raise Refused("--out must name a .tres file")
    project = find_project(out)
    if project is None:
        warn(f"no project.godot above {out}: texture paths are written relative to it anyway")
    written = []
    if args.sheet:
        if args.inputs:
            raise Refused("give frame folders or --sheet, not both")
        if not args.cell or not args.anim:
            raise Refused("--sheet needs --cell WxH and at least one --anim")
        m = re.fullmatch(r"(\d+)x(\d+)", args.cell)
        if not m or int(m.group(1)) < 1 or int(m.group(2)) < 1:
            raise Refused("--cell takes WxH in whole pixels, e.g. 32x32")
        cw, ch = int(m.group(1)), int(m.group(2))
        sw, sh = png_size(args.sheet)
        if sw % cw or sh % ch:
            raise Refused(f"{args.sheet} is {sw}x{sh}, which {cw}x{ch} cells do not divide")
        cols, cells = sw // cw, (sw // cw) * (sh // ch)
        px, py = (float(v) for v in args.pivot.split(","))
        if not (0 <= px <= 1 and 0 <= py <= 1):
            raise Refused("--pivot takes x,y fractions of the cell (origin bottom-left, y up)")
        pivot = (px * cw, (1 - py) * ch)
        specs = [parse_anim(s) for s in args.anim]
        subs, texts = [], []
        for spec in specs:
            if spec["last"] >= cells:
                raise Refused(f"--anim {spec['name']}: cell {spec['last']} past the sheet's {cells} cells")
            refs = []
            for k, i in enumerate(range(spec["first"], spec["last"] + 1)):
                sid = f"{spec['name']}_{k}"
                subs.append((sid, 1, ((i % cols) * cw, (i // cols) * ch, cw, ch), False))
                refs.append(f'SubResource("{sid}")')
            texts.append(anim_text(spec["name"], refs, spec["fps"], spec["loop"]))
        pixel = args.pixel_art == "on"
        meta = [("pivot_px", vec(*pivot)), ("box_px", vec(cw, ch))] + ([("pixel_block_px", "1")] if pixel else [])
        write_tres(out, [rel_res(args.sheet, out, project)], subs, texts, meta, os.path.basename(args.sheet))
        write_import(args.sheet, pixel, written)
        first, box_pivot = specs[0]["name"], pivot
        names = [s["name"] for s in specs]
    else:
        if not args.inputs:
            raise Refused("give at least one frames/1 folder, or --sheet")
        anims = []
        for item in args.inputs:
            path, _, name = item.partition("=")
            name = name or os.path.basename(os.path.normpath(path))
            if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name):
                raise Refused(f"animation name {name!r}: letters, digits and _ only (DIR=NAME renames)")
            if any(a["name"] == name for a in anims):
                raise Refused(f"two inputs named {name!r}")
            anims.append(read_frames_dir(path, name, args.accept_failed))
        cores = {a["core"] for a in anims if a["core"]}
        if len(cores) > 1:
            warn(f"reference_core_height_px differs between the sets ({sorted(cores)}): one scale will not draw them alike")
        blocks = {a["block"] for a in anims if a["block"]}
        pixel = args.pixel_art == "on" or (args.pixel_art == "auto" and bool(blocks))
        box, pivot, shifts = plan_box(anims)
        subs, texts, ext = [], [], []
        if args.layout == "files":
            if any(s != (0, 0) for s in shifts) or any(a["canvas"] != box for a in anims):
                raise Refused("--layout files needs one canvas and one pivot for every animation; use --layout atlas")
            for a in anims:
                refs = []
                for p in a["files"]:
                    ext.append(rel_res(p, out, project))
                    refs.append(f'ExtResource("{len(ext)}")')
                    write_import(p, pixel, written)
                texts.append(anim_text(a["name"], refs, a["fps"], a["loop"]))
        else:
            sheet = args.sheet_out or out[:-5] + ".png"
            pad = args.padding
            n = sum(len(a["files"]) for a in anims)
            cols = max(1, min(n, (args.max_width + pad) // (box[0] + pad)))
            rows = -(-n // cols)
            sw, sh = cols * (box[0] + pad) - pad, rows * (box[1] + pad) - pad
            canvas = bytearray(sw * sh * 4)
            k = 0
            for a, (dx, dy) in zip(anims, shifts):
                refs = []
                for j, p in enumerate(a["files"]):
                    w, h, px = read_png(p)
                    x0, y0 = (k % cols) * (box[0] + pad), (k // cols) * (box[1] + pad)
                    blit(canvas, sw, px, w, h, x0 + dx, y0 + dy)
                    sid = f"{a['name']}_{j}"
                    subs.append((sid, 1, (x0, y0, box[0], box[1]), not pixel))
                    refs.append(f'SubResource("{sid}")')
                    k += 1
                texts.append(anim_text(a["name"], refs, a["fps"], a["loop"]))
            write_png(sheet, sw, sh, canvas)
            written.append(sheet)
            ext = [rel_res(sheet, out, project)]
            write_import(sheet, pixel, written)
        meta = [("pivot_px", vec(*pivot)), ("box_px", vec(*box))]
        if cores:
            meta.append(("core_height_px", str(max(cores))))
        if pixel:
            meta.append(("pixel_block_px", str(max(blocks) if blocks else 1)))
        write_tres(out, ext, subs, texts, meta, ", ".join(a["name"] for a in anims))
        first, box_pivot = anims[0]["name"], pivot
        names = [a["name"] for a in anims]
    written.insert(0, out)
    if args.scene:
        if not args.scene.endswith(".tscn"):
            raise Refused("--scene must name a .tscn file")
        write_scene(args.scene, out, args.node_name, first, box_pivot, pixel, project)
        written.append(args.scene)
    if pixel:
        note("pixel art: set rendering/textures/canvas_textures/default_texture_filter=0 (Nearest) in "
             "project.godot, or texture_filter = 1 on each sprite")
    for p in written:
        print(f"wrote {p}")
    print(f"frames_to_spriteframes: OK {len(names)} animations ({', '.join(names)}), "
          f"pivot {num(box_pivot[0])},{num(box_pivot[1])} px, offset {num(-box_pivot[0])},{num(-box_pivot[1])}")
    return 0


# ---------------------------------------------------------------- selftest

TEST_GD = r'''extends SceneTree
const Builder = preload("res://tools/sprite_frames_builder.gd")
var fails: PackedStringArray = []
var passes := 0
var spr: AnimatedSprite2D
var finished := 0
var looped := 0
var frame_count := 0

func check(ok: bool, what: String) -> void:
	if ok:
		passes += 1
	else:
		fails.append(what)
		print("CHECK FAIL ", what)

func _initialize() -> void:
	var sf: SpriteFrames = load("res://art/courier/courier.tres")
	check(sf != null, "atlas tres loads")
	check(sf.get_animation_names() == PackedStringArray(["land", "run"]), "names %s" % [sf.get_animation_names()])
	check(sf.get_frame_count(&"run") == 4 and sf.get_frame_count(&"land") == 3, "frame counts")
	check(is_equal_approx(sf.get_animation_speed(&"run"), 12.0) and is_equal_approx(sf.get_animation_speed(&"land"), 8.0), "speeds")
	check(sf.get_animation_loop(&"run") and not sf.get_animation_loop(&"land"), "loops")
	var pivot: Vector2 = sf.get_meta(&"pivot_px")
	var box: Vector2 = sf.get_meta(&"box_px")
	check(pivot == Vector2(@PIVOT@) and box == Vector2(@BOX@), "pivot %s box %s" % [pivot, box])
	check(int(sf.get_meta(&"pixel_block_px", 0)) == 2, "pixel meta")
	var marker := Color8(255, 0, 255, 255)
	for anim: StringName in [&"run", &"land"]:
		for i in sf.get_frame_count(anim):
			var at := sf.get_frame_texture(anim, i) as AtlasTexture
			check(at != null and at.region.size == box, "%s %d region %s" % [anim, i, at.region if at else Rect2()])
			if at == null:
				continue
			var img := at.get_image()
			check(img.get_pixel(int(pivot.x), int(pivot.y) - 1) == marker, "%s %d marker above the pivot" % [anim, i])
			var body := img.get_pixel(int(pivot.x), int(pivot.y) - 4)
			check(body.a > 0.99 and body != marker, "%s %d body colour" % [anim, i])
			check(not at.atlas.get_image().has_mipmaps(), "%s %d sheet has no mipmaps" % [anim, i])
	var run_files: SpriteFrames = load("res://art/courier/run_files.tres")
	check(run_files.get_frame_count(&"run") == 4, "files layout count")
	var t0 := run_files.get_frame_texture(&"run", 0)
	check(t0 is CompressedTexture2D and t0.resource_path == "res://art/courier/courier_run/run_000.png", "files layout texture %s" % t0.resource_path)
	var grid: SpriteFrames = load("res://art/sentry/sentry.tres")
	var want := {&"idle": [Vector2(0, 0), Vector2(16, 0), Vector2(32, 0), Vector2(48, 0)], &"alert": [Vector2(0, 16), Vector2(16, 16), Vector2(32, 16)]}
	for anim: StringName in want:
		for i in (want[anim] as Array).size():
			var r := (grid.get_frame_texture(anim, i) as AtlasTexture).region
			check(r.position == want[anim][i] and r.size == Vector2(16, 16), "grid %s %d %s" % [anim, i, r])
	check(not grid.get_animation_loop(&"alert") and grid.get_animation_loop(&"idle"), "grid loops")
	var built: SpriteFrames = Builder.build({&"run": "res://art/courier/courier_run"})
	check(built != null and built.get_animation_names() == PackedStringArray(["run"]), "builder names")
	if built != null:
		check(built.get_frame_count(&"run") == 4 and is_equal_approx(built.get_animation_speed(&"run"), 12.0), "builder count and speed")
		check(built.get_meta(&"pivot_px") == run_files.get_meta(&"pivot_px"), "builder pivot %s" % built.get_meta(&"pivot_px"))
	check(Builder.build({&"run": "res://art/courier/courier_run", &"land": "res://art/courier/courier_land"}) == null, "builder refuses two canvases")
	var scene: AnimatedSprite2D = (load("res://art/courier/courier.tscn") as PackedScene).instantiate()
	check(scene.offset == -pivot and not scene.centered and scene.texture_filter == CanvasItem.TEXTURE_FILTER_NEAREST, "scene offset %s" % scene.offset)
	var probe := Sprite2D.new()
	probe.texture = sf.get_frame_texture(&"run", 0)
	probe.centered = scene.centered
	probe.offset = scene.offset
	check(probe.get_rect().position == -pivot, "the pivot sits on the node origin")
	probe.free()
	spr = scene
	Builder.seat(spr, sf)
	check(spr.offset == -pivot, "seat offset")
	spr.animation_finished.connect(func() -> void: finished += 1)
	spr.animation_looped.connect(func() -> void: looped += 1)
	root.add_child.call_deferred(spr)
	process_frame.connect(_tick)

func _tick() -> void:
	frame_count += 1
	if frame_count == 2:
		spr.play(&"land")
	elif frame_count == 40:
		check(spr.frame == 2 and not spr.is_playing() and finished == 1, "one-shot ends on its last frame (frame %d playing %s finished %d)" % [spr.frame, spr.is_playing(), finished])
		spr.play(&"run")
	elif frame_count == 60:
		check(looped >= 1 and spr.is_playing(), "loop keeps playing (looped %d)" % looped)
		spr.queue_free()
	elif frame_count == 62:
		print("SPRITES_TEST_DONE pass=%d fail=%d" % [passes, fails.size()])
		quit(0 if fails.is_empty() else 1)
'''

EXPECTED_ERRORS = ("one SpriteFrames holds one canvas and pivot",)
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
    except subprocess.TimeoutExpired:
        return None, ""
    except OSError as e:
        return None, str(e)
    return r.returncode, ANSI.sub("", r.stdout + "\n" + r.stderr)


def markers(text, allowed=()):
    out = []
    for line in text.splitlines():
        if MARKER.search(line) and not any(a in line for a in allowed):
            out.append(line.strip())
    return out


def make_frames(folder, prefix, canvas, pivot_norm, n, fps, loop, colours, block=None, filters=(0,), **extra):
    os.makedirs(folder, exist_ok=True)
    w, h = canvas
    px_, py_ = round(pivot_norm[0] * w), round((1 - pivot_norm[1]) * h)
    frames = []
    for i in range(n):
        img = bytearray(w * h * 4)
        c = colours[i % len(colours)]
        for y in range(max(0, py_ - 12), py_):
            for x in range(max(0, px_ - 3), min(w, px_ + 4)):
                img[(y * w + x) * 4:(y * w + x) * 4 + 4] = bytes(c + (255,))
        o = ((py_ - 1) * w + px_) * 4
        img[o:o + 4] = b"\xff\x00\xff\xff"
        file = f"{prefix}_{i:03d}.png"
        write_png(os.path.join(folder, file), w, h, img, filters)
        frames.append({"file": file, "index": i})
    d = {"schema": "frames/1", "tool": "selftest", "canvas": list(canvas), "pivot": "bottom-center",
         "pivot_norm": list(pivot_norm), "key_color": "#00ff00", "fps_hint": fps, "loop": loop,
         "register": {"mode": "ground", "ref": 0, "reference_core_height_px": 12, "foot_margin_px": 4},
         "verdict": {"ok": True, "faults": []}, "frames": frames}
    if block:
        d["pixel"] = {"block_px": block, "method": "nearest"}
    d.update(extra)
    with open(os.path.join(folder, "frames.json"), "w", encoding="utf-8") as f:
        json.dump(d, f, indent=1)
    return d


def call(argv):
    """main() in-process with its exit code; output goes to this process's stdout."""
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
    builder = os.path.join(here, "..", "resources", "sprite_frames_builder.gd")
    tmp = tempfile.mkdtemp(prefix="g2dsprites_")
    try:
        proj = os.path.join(tmp, "proj")
        art = os.path.join(proj, "art", "courier")
        os.makedirs(os.path.join(proj, "tools"))
        with open(os.path.join(proj, "project.godot"), "w") as f:
            f.write('config_version=5\n\n[application]\n\nconfig/name="g2dsprites_selftest"\n')
        shutil.copy(builder, os.path.join(proj, "tools", "sprite_frames_builder.gd"))
        # the PNG codec against itself, every filter type
        rgba = bytearray((i * 37 + 11) % 256 for i in range(13 * 7 * 4))
        write_png(os.path.join(tmp, "rt.png"), 13, 7, rgba, (0, 1, 2, 3, 4))
        rt = read_png(os.path.join(tmp, "rt.png"))
        good = rt == (13, 7, rgba)
        ok &= good
        print(f"{'ok  ' if good else 'FAIL'} PNG round trip through filters 0-4")
        run = make_frames(os.path.join(art, "courier_run"), "run", (24, 32), (0.25, 0.125), 4, 12, True,
                          [(200, 40, 40), (40, 200, 40), (40, 40, 200), (200, 200, 40)], block=2, filters=(0, 1, 2, 3, 4))
        make_frames(os.path.join(art, "courier_land"), "land", (40, 30), (0.5, 0.0), 3, 8, False,
                    [(90, 90, 160), (160, 90, 90), (90, 160, 90)], block=2, hold_last=True)
        # expected box: run pivot (6, 28) in 24x32, land pivot (20, 30) in 40x30
        exp_pivot, exp_box = (20, 30), (20 + 20, 30 + 4)
        out = os.path.join(art, "courier.tres")
        expect("atlas + scene", call([os.path.join(art, "courier_run") + "=run", os.path.join(art, "courier_land") + "=land",
                                      "--out", out, "--scene", os.path.join(art, "courier.tscn")]), 0)
        expect("files layout", call([os.path.join(art, "courier_run") + "=run", "--layout", "files",
                                     "--out", os.path.join(art, "run_files.tres")]), 0)
        sentry = os.path.join(proj, "art", "sentry")
        os.makedirs(sentry)
        sheet = bytearray(64 * 32 * 4)
        for i in range(len(sheet) // 4):
            sheet[i * 4:i * 4 + 4] = bytes(((i % 64) * 4, (i // 64) * 8, 0, 255))
        write_png(os.path.join(sentry, "sentry.png"), 64, 32, sheet)
        expect("grid sheet", call(["--sheet", os.path.join(sentry, "sentry.png"), "--cell", "16x16", "--anim", "idle=0-3@6",
                                   "--anim", "alert=4-6@10:once", "--out", os.path.join(sentry, "sentry.tres")]), 0)
        # refusals
        bad = os.path.join(tmp, "bad")
        make_frames(os.path.join(bad, "v2"), "a", (8, 8), (0.5, 0), 1, 6, True, [(1, 2, 3)], schema="frames/2")
        expect("frames/2 stamp refused", call([os.path.join(bad, "v2"), "--out", os.path.join(bad, "x.tres")]), 1)
        d = make_frames(os.path.join(bad, "nofps"), "a", (8, 8), (0.5, 0), 1, 6, True, [(1, 2, 3)])
        del d["fps_hint"]
        json.dump(d, open(os.path.join(bad, "nofps", "frames.json"), "w"))
        expect("frames/1 missing fps_hint refused", call([os.path.join(bad, "nofps"), "--out", os.path.join(bad, "x.tres")]), 1)
        make_frames(os.path.join(bad, "failed"), "a", (8, 8), (0.5, 0), 1, 6, True, [(1, 2, 3)],
                    verdict={"ok": False, "faults": [{"kind": "slip"}]})
        expect("failed verdict refused", call([os.path.join(bad, "failed"), "--out", os.path.join(bad, "x.tres")]), 1)
        expect("failed verdict accepted on request", call([os.path.join(bad, "failed"), "--accept-failed",
                                                           "--out", os.path.join(bad, "x.tres")]), 0)
        make_frames(os.path.join(bad, "size"), "a", (8, 8), (0.5, 0), 1, 6, True, [(1, 2, 3)])
        write_png(os.path.join(bad, "size", "a_000.png"), 9, 8, bytearray(9 * 8 * 4))
        expect("frame off the canvas refused", call([os.path.join(bad, "size"), "--out", os.path.join(bad, "x.tres")]), 1)
        make_frames(os.path.join(bad, "gone"), "a", (8, 8), (0.5, 0), 2, 6, True, [(1, 2, 3)])
        os.remove(os.path.join(bad, "gone", "a_001.png"))
        expect("missing frame file", call([os.path.join(bad, "gone"), "--out", os.path.join(bad, "x.tres")]), 3)
        d = make_frames(os.path.join(bad, "unstamped"), "a", (8, 8), (0.5, 0), 1, 6, True, [(1, 2, 3)])
        del d["schema"]
        json.dump(d, open(os.path.join(bad, "unstamped", "frames.json"), "w"))
        expect("unstamped read with a WARN", call([os.path.join(bad, "unstamped"), "--out", os.path.join(bad, "x.tres")]), 0)
        expect("files layout over two canvases refused", call([os.path.join(art, "courier_run") + "=run",
                                                               os.path.join(art, "courier_land") + "=land", "--layout", "files",
                                                               "--out", os.path.join(art, "mixed.tres")]), 1)
        outside = os.path.join(tmp, "outside")
        make_frames(outside, "o", (8, 8), (0.5, 0), 1, 6, True, [(1, 2, 3)])
        expect("texture outside the project refused", call([outside, "--layout", "files", "--out", os.path.join(art, "o.tres")]), 1)
        expect("bad flag", call(["--out", "x.tres", "--no-such-flag"]), 1)
        godot = resolve_godot(godot_arg)
        if not godot:
            print("frames_to_spriteframes selftest: UNVERIFIED no Godot binary (set GODOT_BIN or pass --godot)")
            return 3
        with open(os.path.join(proj, "run_test.gd"), "w") as f:
            f.write(TEST_GD.replace("@PIVOT@", "%d, %d" % exp_pivot).replace("@BOX@", "%d, %d" % exp_box))
        code, text = run_godot(godot, proj, ["--import"], 240)
        if code is None:
            print("frames_to_spriteframes selftest: UNVERIFIED the import timed out or did not start")
            return 3
        bad_lines = markers(text)
        imp = open(os.path.join(art, "courier.png.import")).read()
        for key in ("compress/mode=0", "mipmaps/generate=false", "detect_3d/compress_to=0"):
            good = key in imp
            ok &= good
            print(f"{'ok  ' if good else 'FAIL'} courier.png.import keeps {key} after the import")
        code, text = run_godot(godot, proj, ["--fixed-fps", "60", "--quit-after", "600", "-s", "res://run_test.gd"], 120)
        if code is None:
            print("frames_to_spriteframes selftest: UNVERIFIED the test run timed out")
            return 3
        bad_lines += markers(text, EXPECTED_ERRORS)
        done = re.search(r"SPRITES_TEST_DONE pass=(\d+) fail=(\d+)", text)
        for line in text.splitlines():
            if line.startswith("CHECK FAIL"):
                print(line)
        for line in bad_lines:
            print(f"FAIL marker: {line}")
        if not done:
            print(text[-3000:])
            print("frames_to_spriteframes selftest: UNVERIFIED no SPRITES_TEST_DONE sentinel")
            return 3
        good = done.group(2) == "0" and int(done.group(1)) > 0 and not bad_lines
        ok &= good
        print(f"{'ok  ' if good else 'FAIL'} Godot: {done.group(0)}, {len(bad_lines)} unexpected marker lines")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print(f"frames_to_spriteframes selftest: {'PASS' if ok else 'FAIL'}")
    return 0 if ok else 1


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] in ("selftest", "--selftest"):
        p = Parser(prog="frames_to_spriteframes.py selftest")
        p.add_argument("--godot", help="the Godot binary (else GODOT_BIN)")
        a = p.parse_args(argv[1:])
        return selftest(a.godot)
    p = Parser(prog="frames_to_spriteframes.py", description=__doc__.split("\n")[0])
    p.add_argument("inputs", nargs="*", help="frames/1 folders, DIR or DIR=ANIMATION")
    p.add_argument("--out", required=True, help="the SpriteFrames .tres to write, inside the Godot project")
    p.add_argument("--layout", choices=("atlas", "files"), default="atlas",
                   help="atlas: pack every frame into one sheet (default); files: one texture per frame PNG")
    p.add_argument("--sheet-out", help="the packed sheet (default: --out with .png)")
    p.add_argument("--max-width", type=int, default=2048, help="widest packed sheet in px (default 2048)")
    p.add_argument("--padding", type=int, default=2, help="transparent px between packed cells (default 2)")
    p.add_argument("--sheet", help="a grid sheet to slice instead of frame folders")
    p.add_argument("--cell", help="the grid's cell, WxH px")
    p.add_argument("--anim", action="append", default=[], help="NAME=FIRST-LAST@FPS[:once], cells in reading order")
    p.add_argument("--pivot", default="0.5,0", help="grid pivot x,y as frames/1 pivot_norm (default 0.5,0)")
    p.add_argument("--scene", help="also write an AnimatedSprite2D scene (.tscn) seated on the pivot")
    p.add_argument("--node-name", default="Courier", help="the scene's node name (default Courier)")
    p.add_argument("--pixel-art", choices=("auto", "on", "off"), default="auto",
                   help="pixel-art import and filtering (auto: from frames.json's pixel block)")
    p.add_argument("--accept-failed", action="store_true", help="convert a set whose producer verdict failed")
    a = p.parse_args(argv)
    if a.padding < 0 or a.max_width < 1:
        p.error("--padding must be >= 0 and --max-width >= 1")
    try:
        return convert(a)
    except Refused as e:
        print(f"frames_to_spriteframes: REFUSED {e}", file=sys.stderr)
        return 1
    except IOFail as e:
        print(f"frames_to_spriteframes: IO ERROR {e}", file=sys.stderr)
        return 3


if __name__ == "__main__":
    sys.exit(main())
