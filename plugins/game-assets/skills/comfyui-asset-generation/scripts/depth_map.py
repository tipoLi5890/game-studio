#!/usr/bin/env python3
"""depth_map.py — a relative depth map (and, on request, a normal map) of a keyed 2D character,
estimated by Marigold v2 on a ComfyUI server, normalised inside the head box and gated. The 2D
layer split reads it to turn a head by depth; a depth that fails its gates is not used.

  depth_map.py run IMAGE.png --out DIR [--fills FILLS_DIR/fills.json | --head-box x0,y0,x1,y1]
                   [--view front|side] [--normals] [--bg grey|white] [--max-pixels N]
                   [--server URL] [--keep-loaded]
  depth_map.py gate DIR/depth.npy [--fills fills.json | --head-box x0,y0,x1,y1] [--view front|side]
  depth_map.py --selftest            offline: synthetic depth, the three gates passing and failing,
                                     the normalisation, the file readers, the templates

IMAGE is the keyed character (RGBA) on its canvas; an image without transparency is refused.

`run` (network, one job at a time, an empty queue first): the picture is composited on a flat
background (--bg, grey by default), scaled to at most --max-pixels (1 048 576; each side a multiple
of 16) and sent through templates/marigold_v2_depth_api.json: one Euler step from sigma 0.5 to 0
on the picture's own latent, no noise and no text encoder. MarigoldV2PostProcess gives depth with
near as bright. The result is read from the highest bit depth the server's save node offers: a
32-bit float EXR, else a 16-bit PNG, else an 8-bit PNG with a warning in the report. It is scaled
back to the canvas, so depth.npy lines up with the picture pixel for pixel. With --normals a
second job (templates/marigold_v2_normals_api.json) writes normal.png: camera-space unit normals
packed as (n + 1) / 2 (red to the right, green up, blue towards the viewer), flat (128, 128, 255)
outside the character.

The head box is fills.json's `head_box` (and its `view`), --head-box, or, with neither, a square
found on the silhouette the way layer_split.py finds it (hair top to the neck's narrowest row).
The head is the character inside the box above the neck. --view front is assumed when neither
--view nor fills.json says.

Normalisation: lo and hi are the 2nd and 98th percentiles of the raw depth on the head;
depth = clip((raw - lo) / (hi - lo), 0, 1), so 1 is near and 0 is far and the head spans the whole
range. The same scale is applied to the whole character (a body behind the head reads 0); outside
the character the value is NaN.

Writes DIR/depth.npy (float32, canvas H x W), DIR/depth.png (grey with the character's alpha, for
viewing only), DIR/depth.gate.json (gate/1) and DIR/raw/ (what the server returned). The report
also carries view, head_box, norm, source (the format read), models, licence_source and licence
(art-asset-registry reference/licences.md), and the job's record.

Gates (each on the normalised depth, whose range is 1):
  depth.face_forward  median depth of the face centre (the middle 30 % of the head's width, 45 % to
                      80 % of its height: eyes to mouth) minus the median on the silhouette rim
                      (4 % of the head's width)                                      >= 0.15
  depth.symmetry      front view only: correlation of the head's depth with its mirror image
                      about the head's centre line                                   >= 0.8
                      (a side view has no such gate)
  depth.smooth        99th percentile of the depth step between neighbouring pixels inside the
                      head, away from the rim: line art and cast shadows read as relief show up
                      as steps                                                       <= 0.1
No landmarks are read: the regions are fractions of the head's box, and the report says so.

A single picture's depth is relative, not an angle; flat anime shading can read as relief; depth
is not the draw order.

Exit: 0 every gate passed; 2 a gate failed (the files are written; layer_split.py then keeps the
grouped parallax); 3 the server, a job or a file could not be read; 1 a usage error, a refused
input, or a failed selftest.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import struct
import sys
import tempfile
import time
import zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILL = HERE.parent
TEMPLATES = {"depth": SKILL / "templates" / "marigold_v2_depth_api.json",
             "normals": SKILL / "templates" / "marigold_v2_normals_api.json"}
TEMPLATE_IMAGE = "REPLACE_WITH_INPUT.png"
UNET = "qwen_image_edit_2509_int8_convrot.safetensors"
MODELS = {
    "depth": {"unet": UNET, "lora": "marigold_v2_depth_log_stage2.safetensors",
              "vae": "marigold_v2_depth_log_stage2_vae.safetensors",
              "conditioning": "marigold_v2_depth_conditioning.safetensors"},
    "normals": {"unet": UNET, "lora": "marigold_v2_normals.safetensors",
                "vae": "marigold_v2_normals_vae.safetensors",
                "conditioning": "marigold_v2_normals_conditioning.safetensors"},
}
LICENCE = {"source": "marigold-v2", "territory": "worldwide"}
FACE_FORWARD_MIN, SYMMETRY_MIN, SMOOTH_MAX = 0.15, 0.8, 0.1
PERCENTILES = (2.0, 98.0)
MAX_PIXELS = 1024 * 1024
BG = {"grey": (128, 128, 128), "white": (255, 255, 255)}
RAW_NAMES = {"exr": ".exr", "png16": "_16bit.png", "png8": "_8bit.png", "plain": "_8bit.png"}
REGIONS = {"face_centre": "head box fractions: middle 30 % of the width, 45-80 % of the height",
           "rim": "the head within 4 % of its width of the silhouette",
           "interior": "the head further than that from the silhouette"}


class Refused(Exception):
    """The input cannot be measured as given (exit 1)."""


class Harness(Exception):
    """Nothing was verified: the server, a job or a file (exit 3)."""


def _np():
    import numpy
    return numpy


# Between the shared:gate_margin markers: a copy of tools/shared-blocks/gate_margin.py;
# tools/check-consistency.py keeps the copies equal. Edit the canonical file, then paste.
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


def gate(name, value, limit, op, **extra):
    """One gate/1 gate: `limit` as ">= L" / "<= L"; a value that could not be measured (None)
    fails and carries no margin."""
    ok = value is not None and (value >= limit if op == ">=" else value <= limit)
    g = {"name": name, "value": value, "limit": f"{op} {limit}", "pass": bool(ok), **extra}
    m = gate_margin(value, limit, op)
    if m is not None:
        g["margin"] = m
    return g


# ------------------------------------------------------------------------------------- graphs
def graph(image: str, prediction: str = "depth", prefix: str = "depth_map/depth",
          saves=("exr", "png16"), models=None) -> dict:
    """Marigold v2 on Qwen-Image-Edit-2509: the picture's latent, one Euler step 0.5 -> 0 without
    noise, the task's LoRA, VAE and stored conditioning. `saves` picks the save nodes: "exr"
    (32-bit float, written through), "png16", "png8" (SaveImageAdvanced), "plain" (SaveImage)."""
    m = models or MODELS[prediction]
    g = {
        "1": {"class_type": "UNETLoader", "inputs": {"unet_name": m["unet"], "weight_dtype": "default"}},
        "2": {"class_type": "LoraLoaderModelOnly",
              "inputs": {"model": ["1", 0], "lora_name": m["lora"], "strength_model": 1.0}},
        "3": {"class_type": "ModelSamplingAuraFlow",
              "inputs": {"model": ["2", 0], "shift": 1.73, "sampling": "img_to_img_velocity"}},
        "4": {"class_type": "ConditioningLoader", "inputs": {"conditioning_name": m["conditioning"]}},
        "5": {"class_type": "VAELoader", "inputs": {"vae_name": m["vae"]}},
        "6": {"class_type": "LoadImage", "inputs": {"image": image}},
        "7": {"class_type": "VAEEncode", "inputs": {"pixels": ["6", 0], "vae": ["5", 0]}},
        "8": {"class_type": "DisableNoise", "inputs": {}},
        "9": {"class_type": "KSamplerSelect", "inputs": {"sampler_name": "euler"}},
        "10": {"class_type": "BasicGuider", "inputs": {"model": ["3", 0], "conditioning": ["4", 0]}},
        "11": {"class_type": "ManualSigmas", "inputs": {"sigmas": "0.5, 0"}},
        "12": {"class_type": "SamplerCustomAdvanced",
               "inputs": {"noise": ["8", 0], "guider": ["10", 0], "sampler": ["9", 0],
                          "sigmas": ["11", 0], "latent_image": ["7", 0]}},
        "13": {"class_type": "VAEDecode", "inputs": {"samples": ["12", 0], "vae": ["5", 0]}},
        "14": {"class_type": "MarigoldV2PostProcess", "inputs": {"image": ["13", 0], "prediction": prediction}},
    }
    adv = {"exr": ("15", "exr", "32-bit float", "linear"), "png16": ("16", "png", "16-bit", "sRGB"),
           "png8": ("17", "png", "8-bit", "sRGB")}
    for s in saves:
        if s == "plain":
            g["18"] = {"class_type": "SaveImage", "inputs": {"images": ["14", 0], "filename_prefix": f"{prefix}_plain"}}
            continue
        nid, fmt, depth, space = adv[s]
        g[nid] = {"class_type": "SaveImageAdvanced",
                  "inputs": {"images": ["14", 0], "filename_prefix": f"{prefix}_{s}", "format": fmt,
                             "format.bit_depth": depth, "format.input_color_space": space}}
    return g


def template(prediction: str) -> dict:
    return {"client_id": "depth-map",
            "prompt": graph(TEMPLATE_IMAGE, prediction, f"depth_map/{prediction}",
                            ("exr", "png16") if prediction == "depth" else ("png16",))}


# ------------------------------------------------------------------------------- file readers
def read_exr(path: Path):
    """A single-part scanline OpenEXR file, uncompressed or ZIP/ZIPS, HALF or FLOAT channels ->
    float32 H x W x C with the channels in R, G, B(, A) order (or as stored). Anything else
    raises ValueError: the caller then reads the PNG."""
    np = _np()
    b = path.read_bytes()
    if len(b) < 8 or struct.unpack_from("<I", b, 0)[0] != 20000630:
        raise ValueError("not an OpenEXR file")
    version = struct.unpack_from("<I", b, 4)[0]
    if version & 0x1A00:                      # tiled, deep or multi-part
        raise ValueError("tiled, deep or multi-part EXR")
    pos, attrs = 8, {}
    while b[pos] != 0:
        e = b.index(b"\0", pos)
        name = b[pos:e].decode("latin-1")
        e2 = b.index(b"\0", e + 1)
        size = struct.unpack_from("<i", b, e2 + 1)[0]
        attrs[name] = b[e2 + 5:e2 + 5 + size]
        pos = e2 + 5 + size
    pos += 1
    chans, c = [], attrs["channels"]
    p = 0
    while c[p] != 0:
        e = c.index(b"\0", p)
        ptype, _lin, xs, ys = struct.unpack_from("<iB3xii", c, e + 1)
        if (xs, ys) != (1, 1) or ptype not in (1, 2):
            raise ValueError("subsampled or integer EXR channel")
        chans.append((c[p:e].decode("latin-1"), ptype))
        p = e + 17
    comp = attrs["compression"][0]
    if comp not in (0, 2, 3):
        raise ValueError(f"EXR compression {comp} is not read here")
    x0, y0, x1, y1 = struct.unpack("<4i", attrs["dataWindow"][:16])
    w, h = x1 - x0 + 1, y1 - y0 + 1
    per = 16 if comp == 3 else 1
    nblocks = (h + per - 1) // per
    offsets = struct.unpack_from(f"<{nblocks}Q", b, pos)
    line = sum(w * (2 if t == 1 else 4) for _, t in chans)
    out = np.zeros((h, w, len(chans)), np.float32)
    for off in offsets:
        y, size = struct.unpack_from("<ii", b, off)
        rows = min(per, y0 + h - y)
        data = b[off + 8:off + 8 + size]
        if comp and size < line * rows:
            t = np.frombuffer(zlib.decompress(data), np.uint8).astype(np.int64)
            t[1:] -= 128
            t = (np.cumsum(t) & 0xFF).astype(np.uint8)
            half = (len(t) + 1) // 2
            raw = np.empty(len(t), np.uint8)
            raw[0::2], raw[1::2] = t[:half], t[half:]
            data = raw.tobytes()
        if len(data) != line * rows:
            raise ValueError("EXR block of an unexpected size")
        p = 0
        for r in range(rows):
            for ci, (_, t) in enumerate(chans):
                n = w * (2 if t == 1 else 4)
                out[y - y0 + r, :, ci] = np.frombuffer(data, "<f2" if t == 1 else "<f4", w, p)
                p += n
    names = [n for n, _ in chans]
    order = [names.index(n) for n in ("R", "G", "B", "A") if n in names] or list(range(len(names)))
    return out[..., order]


def write_exr(path: Path, img, zipped=True) -> None:
    """A float32 scanline EXR (ZIP or uncompressed) of an H x W x 3 array: the selftest's fixture."""
    np = _np()
    h, w, _ = img.shape
    names = ["B", "G", "R"]
    ch = b"".join(n.encode() + b"\0" + struct.pack("<iB3xii", 2, 0, 1, 1) for n in names) + b"\0"
    win = struct.pack("<4i", 0, 0, w - 1, h - 1)

    def attr(name, typ, val):
        return name.encode() + b"\0" + typ.encode() + b"\0" + struct.pack("<i", len(val)) + val
    head = struct.pack("<II", 20000630, 2) + attr("channels", "chlist", ch) + \
        attr("compression", "compression", bytes([3 if zipped else 0])) + attr("dataWindow", "box2i", win) + \
        attr("displayWindow", "box2i", win) + attr("lineOrder", "lineOrder", b"\0") + \
        attr("pixelAspectRatio", "float", struct.pack("<f", 1)) + \
        attr("screenWindowCenter", "v2f", struct.pack("<2f", 0, 0)) + \
        attr("screenWindowWidth", "float", struct.pack("<f", 1)) + b"\0"
    per = 16 if zipped else 1
    blocks = []
    for y in range(0, h, per):
        raw = b"".join(img[r, :, 2 - i].astype("<f4").tobytes() for r in range(y, min(y + per, h)) for i in range(3))
        if zipped:
            a = np.frombuffer(raw, np.uint8)
            half = (len(a) + 1) // 2
            t = np.concatenate([a[0::2], a[1::2]]).astype(np.int64)
            assert len(t[:half]) == half
            d = t.copy()
            d[1:] = (t[1:] - t[:-1] + 128) & 0xFF
            z = zlib.compress(d.astype(np.uint8).tobytes())
            raw = z if len(z) < len(raw) else raw
        blocks.append(struct.pack("<ii", y, len(raw)) + raw)
    table, off = b"", len(head) + 8 * len(blocks)
    for blk in blocks:
        table += struct.pack("<Q", off)
        off += len(blk)
    path.write_bytes(head + table + b"".join(blocks))


def read_png16(path: Path):
    """A 16-bit PNG, every sample kept (an image library hands back 8 bits for a 16-bit colour
    PNG) -> float32 H x W x C in 0..1. ValueError for another bit depth or an interlaced file."""
    np = _np()
    b = path.read_bytes()
    if b[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("not a PNG")
    pos, idat, ihdr = 8, [], None
    while pos < len(b):
        n, kind = struct.unpack_from(">I4s", b, pos)
        body = b[pos + 8:pos + 8 + n]
        if kind == b"IHDR":
            ihdr = struct.unpack(">IIBBBBB", body)
        elif kind == b"IDAT":
            idat.append(body)
        pos += 12 + n
    if ihdr is None:
        raise ValueError("PNG without a header")
    w, h, bits, ctype, _, _, interlace = ihdr
    nch = {0: 1, 2: 3, 4: 2, 6: 4}.get(ctype)
    if bits != 16 or nch is None or interlace:
        raise ValueError(f"not a plain 16-bit PNG (bit depth {bits})")
    bpp, stride = 2 * nch, 2 * nch * w
    data = zlib.decompress(b"".join(idat))
    out = np.zeros((h, stride), np.uint8)
    prev = np.zeros(stride, np.int64)
    for y in range(h):
        f = data[y * (stride + 1)]
        row = np.frombuffer(data, np.uint8, stride, y * (stride + 1) + 1).astype(np.int64)
        if f == 1:                            # sub: a running sum per byte lane
            row = np.cumsum(row.reshape(w, bpp), 0).reshape(-1)
        elif f == 2:
            row = row + prev
        elif f in (3, 4):                     # average, Paeth: each byte needs the one before it
            r, up, cur = row.tolist(), prev.tolist(), [0] * stride
            for i in range(stride):
                a = cur[i - bpp] if i >= bpp else 0
                if f == 3:
                    v = (a + up[i]) >> 1
                else:
                    c = up[i - bpp] if i >= bpp else 0
                    pa, pb, pc = abs(up[i] - c), abs(a - c), abs(a + up[i] - 2 * c)
                    v = a if pa <= pb and pa <= pc else (up[i] if pb <= pc else c)
                cur[i] = (r[i] + v) & 0xFF
            row = np.array(cur, np.int64)
        elif f != 0:
            raise ValueError("PNG filter type unknown")
        prev = row & 0xFF
        out[y] = prev
    return (out.view(">u2").reshape(h, w, nch) / 65535.0).astype(np.float32)


def write_png16(path: Path, img) -> None:
    """A 16-bit RGB PNG that uses all five row filters in turn: the selftest's fixture."""
    np = _np()
    h, w, nch = img.shape
    v = (img.clip(0, 1) * 65535 + 0.5).astype(">u2").view(np.uint8).reshape(h, -1).astype(np.int64)
    bpp, rows = 2 * nch, []
    z = np.zeros(bpp, np.int64)
    for y in range(h):
        cur, up = v[y], v[y - 1] if y else np.zeros_like(v[0])
        a, c = np.concatenate([z, cur[:-bpp]]), np.concatenate([z, up[:-bpp]])
        f = y % 5
        if f == 4:
            pa, pb, pc = abs(up - c), abs(a - c), abs(a + up - 2 * c)
            pred = np.where((pa <= pb) & (pa <= pc), a, np.where(pb <= pc, up, c))
        else:
            pred = [0, a, up, (a + up) >> 1][f]
        rows.append(bytes([f]) + ((cur - pred) & 0xFF).astype(np.uint8).tobytes())

    def chunk(kind, body):
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 16, {1: 0, 3: 2, 4: 6}[nch], 0, 0, 0))
                     + chunk(b"IDAT", zlib.compress(b"".join(rows))) + chunk(b"IEND", b""))


def read_result(files):
    """The best of what a job returned -> (float32 H x W x C in 0..1, source name, warnings)."""
    np = _np()
    files = [Path(f) for f in files]
    warn = []
    for f in (f for f in files if f.suffix.lower() == ".exr"):
        try:
            return read_exr(f), "exr-float32", warn
        except (ValueError, KeyError, struct.error, zlib.error, IndexError) as e:
            warn.append(f"{f.name}: {e}; reading the PNG")
    pngs = [f for f in files if f.suffix.lower() == ".png"]
    for f in pngs:
        try:
            return read_png16(f), "png-16", warn
        except (ValueError, struct.error, zlib.error, IndexError):
            continue
    for f in pngs:
        from PIL import Image
        warn.append("the server returned 8-bit values only: the depth has at most 256 levels")
        return np.asarray(Image.open(f).convert("RGB"), np.float32) / 255.0, "png-8", warn
    raise Harness("the job returned no EXR or PNG")


# ----------------------------------------------------------------------- picture and geometry
def load_rgba(path: Path):
    np = _np()
    from PIL import Image
    try:
        im = Image.open(path)
        im.load()
    except (OSError, ValueError) as e:
        raise Harness(f"cannot read {path}: {e}")
    a = np.asarray(im.convert("RGBA"), np.float32)
    if "A" not in im.getbands() and "transparency" not in im.info or (a[..., 3] > 127).all():
        raise Refused(f"{path.name} has no transparency: pass the keyed character (RGBA)")
    if not (a[..., 3] > 127).any():
        raise Refused(f"{path.name} is fully transparent")
    return a


def send_size(W: int, H: int, max_pixels: int = MAX_PIXELS):
    """The size sent to the model: at most max_pixels, never enlarged, each side a multiple of 16."""
    s = min(1.0, (max_pixels / (W * H)) ** 0.5)
    w, h = max(16, int(W * s) // 16 * 16), max(16, int(H * s) // 16 * 16)
    return w, h


def compose(rgba, bg, size):
    np = _np()
    from PIL import Image
    al = rgba[..., 3:4] / 255
    rgb = rgba[..., :3] * al + np.array(bg, np.float32) * (1 - al)
    return Image.fromarray(rgb.clip(0, 255).astype(np.uint8)).resize(size, Image.LANCZOS)


def to_canvas(img, W, H):
    """Float H x W x C -> the canvas size, bilinear, channel by channel."""
    np = _np()
    from PIL import Image
    if img.shape[:2] == (H, W):
        return img
    return np.stack([np.asarray(Image.fromarray(img[..., c].astype(np.float32), "F").resize((W, H), Image.BILINEAR))
                     for c in range(img.shape[2])], -1)


def find_head_box(A):
    """A square around the head, as layer_split.py's: hair top to the neck (the narrowest row in
    the top 8-30 % of the figure), 1.2 times that, plus 16 px."""
    np = _np()
    rows = np.nonzero(A.any(1))[0]
    y_top, h = int(rows[0]), int(rows[-1] - rows[0])
    width = A.sum(1)
    lo, hi = y_top + int(0.08 * h), max(y_top + int(0.30 * h), y_top + int(0.08 * h) + 1)
    y_neck = int(lo + np.argmin(width[lo:hi]))
    cols = np.nonzero(A[y_top:max(y_neck, y_top + 1)].any(0))[0]
    x0, x1 = int(cols[0]), int(cols[-1])
    side = int(max(y_neck - y_top, x1 - x0) * 1.2) + 16
    cx, top = (x0 + x1) / 2, y_top - int(0.06 * side)
    return [int(cx - side / 2), top, int(cx - side / 2) + side, top + side]


def parse_box(text: str):
    try:
        b = [int(round(float(v))) for v in text.split(",")]
    except ValueError:
        b = []
    if len(b) != 4 or b[2] <= b[0] or b[3] <= b[1]:
        raise Refused(f"--head-box takes x0,y0,x1,y1 with x1 > x0 and y1 > y0, not {text!r}")
    return b


def head_region(A, box):
    """(the character inside the box, the head: that above the neck, y_top, y_neck). The neck is
    the narrowest row in the lower 55 % of what the box holds."""
    np = _np()
    H, W = A.shape
    x0, y0, x1, y1 = max(box[0], 0), max(box[1], 0), min(box[2], W), min(box[3], H)
    inbox = np.zeros_like(A)
    inbox[y0:y1, x0:x1] = A[y0:y1, x0:x1]
    rows = np.nonzero(inbox.any(1))[0]
    if rows.size < 8 or inbox.sum() < 200:
        raise Refused(f"the head box {box} holds too little of the character to measure")
    y_top, y_bot = int(rows[0]), int(rows[-1]) + 1
    width = inbox.sum(1)
    lo = y_top + int(0.45 * (y_bot - y_top))
    y_neck = int(lo + np.argmin(width[lo:y_bot]))
    if width[y_neck] >= 0.85 * width[y_top:y_bot].max():   # no neck in the box: the box is the head
        y_neck = y_bot
    head = inbox.copy()
    head[y_neck:] = False
    return inbox, head, y_top, y_neck


def normalise(raw, A, box):
    """Raw depth (near bright) -> (depth 1 near .. 0 far, NaN outside the character; norm facts)."""
    np = _np()
    head = head_region(A, box)[1]
    lo, hi = (float(v) for v in np.percentile(raw[head], PERCENTILES))
    span = hi - lo
    d = np.clip((raw - lo) / span, 0, 1) if span > 1e-6 else np.zeros_like(raw)
    d = np.where(A, d, np.nan).astype(np.float32)
    whole = float(raw[A].max() - raw[A].min())
    norm = {"percentiles": list(PERCENTILES), "lo": round(lo, 6), "hi": round(hi, 6),
            "levels": int(np.unique(raw[head]).size),
            "head_share_of_range": round(span / whole, 4) if whole > 0 else 0.0,
            "region": "the character inside the head box above the neck"}
    return d, norm


def measure(depth, A, box, view: str):
    """The gates on a normalised depth map (NaN outside the character)."""
    np = _np()
    import scipy.ndimage as ndi
    _, head, y_top, y_neck = head_region(A, box)
    d = np.nan_to_num(depth, nan=0.0)
    cols = np.nonzero(head.any(0))[0]
    hx0, hx1 = int(cols[0]), int(cols[-1]) + 1
    hw, hh = hx1 - hx0, y_neck - y_top
    ys, xs = np.nonzero(head)
    cx = float(xs.mean())
    r = max(2, int(round(0.04 * hw)))
    inner = ndi.binary_erosion(A, iterations=r) & head
    rim = head & ~inner
    yy, xx = np.mgrid[:A.shape[0], :A.shape[1]]
    centre = head & (np.abs(xx - cx) <= 0.15 * hw) & (yy >= y_top + 0.45 * hh) & (yy <= y_top + 0.80 * hh)
    gates = []
    ff = round(float(np.median(d[centre]) - np.median(d[rim])), 4) if centre.any() and rim.any() else None
    gates.append(gate("depth.face_forward", ff, FACE_FORWARD_MIN, ">=", centre_px=int(centre.sum()), rim_px=int(rim.sum())))
    if view == "front":
        half = int(min(cx - hx0, hx1 - 1 - cx))
        c0 = int(round(cx))
        sl = (slice(y_top, y_neck), slice(c0 - half, c0 + half + 1))
        a, m = d[sl], head[sl]
        both = m & m[:, ::-1]
        sym = None
        if both.sum() > 50:
            u, v = a[both], a[:, ::-1][both]
            if u.std() > 1e-6 and v.std() > 1e-6:
                sym = round(float(np.corrcoef(u, v)[0, 1]), 4)
        gates.append(gate("depth.symmetry", sym, SYMMETRY_MIN, ">=", axis_x=round(cx, 1)))
    sx = np.abs(d[:, 1:] - d[:, :-1])[inner[:, 1:] & inner[:, :-1]]
    sy = np.abs(d[1:] - d[:-1])[inner[1:] & inner[:-1]]
    steps = np.concatenate([sx, sy])
    sm = round(float(np.percentile(steps, 99)), 4) if steps.size > 50 else None
    gates.append(gate("depth.smooth", sm, SMOOTH_MAX, "<=", pairs=int(steps.size)))
    return gates


def report_of(gates, view, box, extra=None):
    ok = bool(gates) and all(g["pass"] for g in gates)
    rep = {"schema": "gate/1", "tool": "depth_map", "pass": ok, "verdict": "green" if ok else "failed",
           "gates": gates, "view": view, "head_box": [int(v) for v in box], "regions": REGIONS,
           "licence_source": LICENCE["source"], "licence": dict(LICENCE)}
    rep.update(extra or {})
    return rep


def write_outputs(out: Path, rgba, raw, box, view, extra=None, warnings=None):
    """Normalise, gate and write depth.npy, depth.png and depth.gate.json; returns the report."""
    np = _np()
    from PIL import Image
    A = rgba[..., 3] > 127
    depth, norm = normalise(raw, A, box)
    gates = measure(depth, A, box, view)
    out.mkdir(parents=True, exist_ok=True)
    np.save(out / "depth.npy", depth)
    grey = (np.nan_to_num(depth, nan=0.0) * 255 + 0.5).astype(np.uint8)
    Image.fromarray(np.dstack([grey, (A * 255).astype(np.uint8)]), "LA").save(out / "depth.png")
    rep = report_of(gates, view, box, dict(extra or {}, canvas=[int(A.shape[1]), int(A.shape[0])], norm=norm))
    if warnings:
        rep["warnings"] = list(warnings)
    (out / "depth.gate.json").write_text(json.dumps(rep, indent=1), encoding="utf-8")
    return rep


def write_normals(out: Path, rgba, img) -> None:
    """normal.png: the packed normals re-unitised after the resize, flat outside the character."""
    np = _np()
    from PIL import Image
    A = rgba[..., 3] > 127
    n = img[..., :3] * 2 - 1
    n /= np.maximum(np.linalg.norm(n, axis=-1, keepdims=True), 1e-6)
    px = ((n + 1) * 127.5 + 0.5).clip(0, 255).astype(np.uint8)
    px[~A] = (128, 128, 255)
    Image.fromarray(px, "RGB").save(out / "normal.png")


def box_and_view(a, A):
    """(head box, view, where each came from) from --fills, --head-box, --view or the silhouette."""
    doc = {}
    if a.fills:
        try:
            doc = json.loads(a.fills.read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            raise Harness(f"cannot read {a.fills}: {e}")
        if not isinstance(doc, dict) or not isinstance(doc.get("head_box"), list) or len(doc["head_box"]) != 4:
            raise Refused(f"{a.fills} has no head_box")
        if doc.get("canvas") and list(doc["canvas"]) != [A.shape[1], A.shape[0]]:
            raise Refused(f"{a.fills} is for a {doc['canvas']} canvas, the picture is {[A.shape[1], A.shape[0]]}")
        box, src = [int(v) for v in doc["head_box"]], "fills"
    elif a.head_box:
        box, src = parse_box(a.head_box), "flag"
    else:
        box, src = find_head_box(A), "silhouette"
    view = a.view or (doc.get("view") if doc.get("view") in ("front", "side") else None) or "front"
    return box, view, src


# ---------------------------------------------------------------------------------------- run
def client_mod():
    sys.path.insert(0, str(HERE))
    import comfy_asset_client as cac
    return cac


def stage_licence() -> dict:
    """The depth stage's backend (backend_config.py) and the licence its map carries; Refused for an invalid
    .game-assets configuration, before any job."""
    sys.path.insert(0, str(HERE))
    import backend_config as bc
    try:
        res = bc.require("depth", warn_to=sys.stderr)
    except bc.BackendError as e:
        raise Refused(str(e)) from None
    return bc.licence_of("depth", res["backend"])


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def server_saves(cac, base, prediction):
    """Check the graph's nodes and files against /object_info; pick the save nodes the server has."""
    def info(cls):
        return cac.request_json(base, f"/object_info/{cls}").get(cls)
    g = graph("x.png", prediction)
    for node in g.values():
        cls = node["class_type"]
        if cls != "SaveImageAdvanced" and not info(cls):
            raise Harness(f"the server has no {cls} node: update ComfyUI (Marigold v2 needs MarigoldV2PostProcess)")

    def options(cls, key):
        spec = info(cls)["input"]["required"][key]
        return spec[0] if isinstance(spec[0], list) else (spec[1] or {}).get("options", [])
    m = MODELS[prediction]
    for cls, key, name in (("UNETLoader", "unet_name", m["unet"]), ("LoraLoaderModelOnly", "lora_name", m["lora"]),
                           ("VAELoader", "vae_name", m["vae"]), ("ConditioningLoader", "conditioning_name", m["conditioning"])):
        if name not in options(cls, key):
            raise Harness(f"{name} is not installed on the server ({cls}.{key}); see reference/server-inventory.md")
    adv = info("SaveImageAdvanced")
    if not adv:
        return ("plain",)
    fmts = {}
    for o in (adv["input"]["required"].get("format") or [None, {}])[1].get("options", []):
        try:
            fmts[o["key"]] = o["inputs"]["required"]["bit_depth"][1]["options"], \
                o["inputs"]["required"]["input_color_space"][1]["options"]
        except (KeyError, IndexError, TypeError):
            continue
    saves = []
    if prediction == "depth" and "32-bit float" in fmts.get("exr", ([], []))[0] and "linear" in fmts["exr"][1]:
        saves.append("exr")
    if "png" in fmts:
        saves.append("png16" if "16-bit" in fmts["png"][0] else "png8")
    return tuple(saves) or ("plain",)


def run_job(cac, base, a, picture, prediction, tag, raw_dir: Path):
    """Upload, submit, wait, download -> (decoded array, source, warnings, record)."""
    saves = server_saves(cac, base, prediction)
    with tempfile.TemporaryDirectory() as td:
        t = Path(td)
        local = t / "in.png"
        picture.save(local)
        up = t / f"depth_map_{tag}_{sha256(local)[:10]}.png"
        shutil.copyfile(local, up)
        stored = cac.upload_asset(base, up, overwrite=True).get("name") or up.name
        g = graph(stored, prediction, f"depth_map/{tag}_{prediction}", saves)
        end = time.monotonic() + a.wait_idle
        while not cac.queue_empty(base):
            if time.monotonic() > end:
                raise Harness("the ComfyUI queue stayed busy; nothing submitted")
            time.sleep(15)
        sub = cac.request_json(base, "/prompt", {"client_id": "depth-map", "prompt": g})
        if sub.get("node_errors") or "prompt_id" not in sub:
            raise Harness(f"the server refused the graph: {json.dumps(sub)[:600]}")
        result, _ = cac.wait_for_result(base, sub["prompt_id"], poll_seconds=2, timeout_seconds=a.timeout)
        status = result.get("status", {})
        if status.get("status_str") != "success":
            raise Harness(f"the {prediction} job failed: {json.dumps(status)[:600]}")
        got = cac.download_outputs(base, result.get("outputs", {}), t / "o")
        raw_dir.mkdir(parents=True, exist_ok=True)
        kept = []
        for f in got:
            kind = next((k for k in ("exr", "png16", "png8", "plain") if f"_{k}_" in Path(f).name), "plain")
            dst = raw_dir / f"{prediction}{RAW_NAMES[kind]}"
            shutil.copyfile(f, dst)
            kept.append(dst)
        img, source, warn = read_result(kept)
        if saves[0] not in ("exr", "png16"):
            warn.append("this server's save node offers no 16-bit or float output")
        record = {"tool": {"skill": "comfyui-asset-generation", "script": "depth_map.py"},
                  "params": {"prompt_id": sub["prompt_id"], "prediction": prediction,
                             "workflow_sha256": hashlib.sha256(json.dumps(g, sort_keys=True).encode()).hexdigest(),
                             "models": dict(MODELS[prediction]), "sent_size": list(picture.size)},
                  "inputs": [{"path": stored, "sha256": sha256(up)}],
                  "files": [{"path": f"raw/{k.name}", "sha256": sha256(k), "bytes": k.stat().st_size} for k in kept]}
    return img, source, warn, record


def cmd_run(a) -> int:
    np = _np()
    rgba = load_rgba(a.image)
    H, W = rgba.shape[:2]
    A = rgba[..., 3] > 127
    box, view, box_from = box_and_view(a, A)
    head_region(A, box)                       # refuse an empty box before any job
    licence = stage_licence()
    cac = client_mod()
    try:
        base = cac.resolve_server(a.server, cac.load_config(cac.DEFAULT_CONFIG))
        picture = compose(rgba, BG[a.bg], send_size(W, H, a.max_pixels))
        tag = hashlib.sha256(a.image.read_bytes()).hexdigest()[:8]
        img, source, warn, record = run_job(cac, base, a, picture, "depth", tag, a.out / "raw")
        raw = to_canvas(img[..., :3].mean(-1, keepdims=True), W, H)[..., 0]
        extra = {"source": source, "bg": a.bg, "head_box_from": box_from, "models": dict(MODELS["depth"]),
                 "licence_source": licence["source"], "licence": licence}
        if a.normals:
            nimg, nsrc, nwarn, nrec = run_job(cac, base, a, picture, "normals", tag, a.out / "raw")
            write_normals(a.out, rgba, to_canvas(nimg[..., :3], W, H))
            warn += nwarn
            extra["normals"] = {"file": "normal.png", "source": nsrc, "models": dict(MODELS["normals"]), "record": nrec}
        if not a.keep_loaded and cac.queue_empty(base):
            cac.request(base, "/free", {"unload_models": True, "free_memory": True})
    except cac.ComfyError as e:
        raise Harness(str(e))
    rep = write_outputs(a.out, rgba, raw, box, view, extra, warn)
    record["verdict"] = rep["verdict"]
    rep["record"] = record
    (a.out / "depth.gate.json").write_text(json.dumps(rep, indent=1), encoding="utf-8")
    print(json.dumps({"depth": str(a.out / "depth.npy"), "report": str(a.out / "depth.gate.json"), "pass": rep["pass"],
                      "source": source, "gates": {g["name"]: g["value"] for g in rep["gates"]},
                      "warnings": rep.get("warnings", [])}))
    return 0 if rep["pass"] else 2


def cmd_gate(a) -> int:
    np = _np()
    try:
        depth = np.load(a.depth)
    except (OSError, ValueError) as e:
        raise Harness(f"cannot read {a.depth}: {e}")
    if depth.ndim != 2:
        raise Refused(f"{a.depth} is not an H x W array")
    path = a.depth.with_name("depth.gate.json")
    try:
        old = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    except ValueError:
        old = {}
    A = np.isfinite(depth)
    if not A.any():
        raise Refused(f"{a.depth} holds no depth")
    if a.fills or a.head_box:
        box, view, _ = box_and_view(a, A)
    else:
        box = old.get("head_box") or find_head_box(A)
        view = a.view or old.get("view") or "front"
    gates = measure(depth, A, box, view)
    keep = {k: v for k, v in old.items() if k not in ("schema", "tool", "pass", "verdict", "gates", "view",
                                                       "head_box", "regions", "refused", "error")}
    rep = report_of(gates, view, box, keep)
    if isinstance(rep.get("record"), dict):
        rep["record"]["verdict"] = rep["verdict"]
    path.write_text(json.dumps(rep, indent=1), encoding="utf-8")
    print(json.dumps({"report": str(path), "pass": rep["pass"], "gates": {g["name"]: g["value"] for g in gates}}))
    return 0 if rep["pass"] else 2


# ----------------------------------------------------------------------------------- selftest
def synth(kind="dome", W=320, H=480):
    """A keyed figure (a round head on a neck and a body) and a raw depth, near bright."""
    np = _np()
    yy, xx = np.mgrid[:H, :W].astype(np.float32)
    cx, cy, R = W / 2, 96.0, 64.0
    rr = np.hypot(xx - cx, yy - cy) / R
    head = rr <= 1
    neck = (np.abs(xx - cx) <= 16) & (yy >= cy) & (yy < cy + R + 24)
    body = (np.abs(xx - cx) <= 70) & (yy >= cy + R + 22) & (yy < H - 30)
    A = head | neck | body
    rgba = np.zeros((H, W, 4), np.float32)
    rgba[A] = (220, 180, 150, 255)
    dome = np.sqrt(np.clip(1 - rr ** 2, 0, 1))
    if kind == "flat":
        d = np.full((H, W), 0.5, np.float32)
    elif kind == "lopsided":
        d = 0.3 * dome + 0.7 * (xx - (cx - R)) / (2 * R)
    elif kind == "stairs":
        d = np.floor(dome * 4) / 4
    else:
        d = dome
    raw = np.where(head, 0.35 + 0.3 * d, 0.30).astype(np.float32)   # the body behind the face
    raw[~A] = 0.05
    return rgba, raw


def selftest() -> int:
    np = _np()
    checks = {}
    with tempfile.TemporaryDirectory() as td:
        t = Path(td)
        named = lambda rep: {g["name"]: g for g in rep["gates"]}

        # the gates, passing and failing one by one
        rgba, raw = synth("dome")
        A = rgba[..., 3] > 127
        box = find_head_box(A)
        rep = write_outputs(t / "dome", rgba, raw, box, "front", {"source": "exr-float32"})
        g = named(rep)
        checks["dome_passes"] = rep["pass"] and rep["verdict"] == "green" and set(g) == {
            "depth.face_forward", "depth.symmetry", "depth.smooth"} and all("margin" in x for x in g.values())
        checks["report_keys"] = rep["schema"] == "gate/1" and rep["licence_source"] == "marigold-v2" \
            and rep["licence"] == {"source": "marigold-v2", "territory": "worldwide"} and rep["head_box"] == box
        flat = named(write_outputs(t / "flat", *synth("flat"), box, "front"))
        checks["flat_fails_face_forward"] = not flat["depth.face_forward"]["pass"] and flat["depth.face_forward"]["margin"] < 0
        lop = named(write_outputs(t / "lop", *synth("lopsided"), box, "front"))
        checks["lopsided_fails_symmetry"] = not lop["depth.symmetry"]["pass"] and lop["depth.symmetry"]["value"] < SYMMETRY_MIN
        st = named(write_outputs(t / "stairs", *synth("stairs"), box, "front"))
        checks["stairs_fail_smooth"] = not st["depth.smooth"]["pass"] and st["depth.smooth"]["value"] > SMOOTH_MAX \
            and st["depth.symmetry"]["pass"]
        side = write_outputs(t / "side", *synth("lopsided"), box, "side")
        checks["side_has_no_symmetry"] = "depth.symmetry" not in named(side) and len(side["gates"]) == 2

        # the normalisation: 1 near, 0 far, NaN outside, the file on the canvas
        d = np.load(t / "dome" / "depth.npy")
        checks["npy_shape"] = d.dtype == np.float32 and d.shape == A.shape
        checks["nan_outside"] = bool(np.isnan(d[~A]).all() and np.isfinite(d[A]).all())
        checks["one_is_near"] = bool(d[96, 160] == 1.0 and np.nanmin(d) == 0.0 and d[96, 160] > d[96, 100] > d[300, 160])
        checks["raw_scale_free"] = bool(np.allclose(
            d[A], normalise(raw * 0.2 + 0.6, A, box)[0][A], atol=1e-4))
        from PIL import Image
        png = Image.open(t / "dome" / "depth.png")
        checks["depth_png"] = png.mode == "LA" and png.size == (A.shape[1], A.shape[0])

        # gate: the same verdicts from the files, and the exit codes
        checks["gate_exit_0"] = main(["gate", str(t / "dome" / "depth.npy")]) == 0
        checks["gate_exit_2"] = main(["gate", str(t / "stairs" / "depth.npy")]) == 2
        again = json.loads((t / "dome" / "depth.gate.json").read_text())
        checks["gate_keeps_report"] = again["source"] == "exr-float32" and again["norm"] == rep["norm"] and again["pass"]
        checks["gate_missing_is_3"] = main(["gate", str(t / "none.npy")]) == 3
        (t / "fills.json").write_text(json.dumps({"view": "side", "head_box": box, "canvas": [320, 480]}))
        checks["gate_reads_fills"] = main(["gate", str(t / "dome" / "depth.npy"), "--fills", str(t / "fills.json")]) == 0 \
            and json.loads((t / "dome" / "depth.gate.json").read_text())["view"] == "side"
        checks["bad_box_is_1"] = main(["gate", str(t / "dome" / "depth.npy"), "--head-box", "5,5,1"]) == 1
        checks["empty_box_is_1"] = main(["gate", str(t / "dome" / "depth.npy"), "--head-box", "0,0,20,20"]) == 1
        try:
            main(["run", "--no-such-flag"])
            checks["usage_is_1"] = False
        except SystemExit as e:
            checks["usage_is_1"] = e.code == 1
        Image.new("RGB", (64, 96), (255, 0, 255)).save(t / "opaque.png")
        checks["opaque_refused"] = main(["run", str(t / "opaque.png"), "--out", str(t / "o")]) == 1

        # the readers: every sample back, and the order they are tried in
        rng = np.random.default_rng(3)
        img = rng.random((37, 29, 3)).astype(np.float32)
        img[5:20] = np.linspace(0, 1, 29, dtype=np.float32)[None, :, None]
        for name, zipped in (("zip", True), ("none", False)):
            write_exr(t / f"{name}.exr", img, zipped)
            checks[f"exr_{name}"] = bool(np.array_equal(read_exr(t / f"{name}.exr"), img))
        write_png16(t / "x_png16.png", img)
        back = read_png16(t / "x_png16.png")
        checks["png16"] = bool(np.abs(back - img).max() <= 0.5 / 65535 + 1e-7) and np.unique(back).size > 1000
        Image.fromarray((img * 255).astype(np.uint8)).save(t / "x_png8.png")
        checks["prefers_exr"] = read_result([t / "x_png16.png", t / "zip.exr"])[1] == "exr-float32"
        (t / "bad.exr").write_bytes(b"not an exr")
        got = read_result([t / "bad.exr", t / "x_png16.png"])
        checks["falls_to_png16"] = got[1] == "png-16" and len(got[2]) == 1
        got = read_result([t / "x_png8.png"])
        checks["png8_warns"] = got[1] == "png-8" and "8-bit" in got[2][0]

        # what is sent, and the way back to the canvas
        w, h = send_size(1024, 1536)
        checks["send_size"] = (w % 16, h % 16) == (0, 0) and w * h <= MAX_PIXELS and send_size(320, 480) == (320, 480)
        checks["compose_bg"] = compose(rgba, BG["grey"], (160, 240)).getpixel((2, 2)) == (128, 128, 128)
        small = np.asarray(Image.fromarray(raw, "F").resize((160, 240), Image.BILINEAR))[..., None]
        up = named(write_outputs(t / "up", rgba, to_canvas(small, 320, 480)[..., 0], box, "front"))
        checks["resized_still_passes"] = all(x["pass"] for x in up.values())
        write_normals(t / "dome", rgba, np.dstack([np.full(A.shape, 0.5), np.full(A.shape, 0.5), np.ones(A.shape)]).astype(np.float32))
        checks["normal_png"] = Image.open(t / "dome" / "normal.png").getpixel((0, 0)) == (128, 128, 255)

        # the shipped templates are this script's graphs
        for p in ("depth", "normals"):
            checks[f"template_{p}"] = json.loads(TEMPLATES[p].read_text(encoding="utf-8")) == template(p)
        gd, gn = graph("a.png"), graph("a.png", "normals", saves=("png16",))
        checks["graph_wiring"] = gd["14"]["inputs"]["prediction"] == "depth" and gn["14"]["inputs"]["prediction"] == "normals" \
            and gn["2"]["inputs"]["lora_name"] == MODELS["normals"]["lora"] and gd["15"]["inputs"]["format"] == "exr" \
            and "15" not in gn and gd["12"]["inputs"]["latent_image"] == ["7", 0]

        contract_out("pass.gate.json", rep)
        contract_out("fail.gate.json", json.loads((t / "stairs" / "depth.gate.json").read_text()))
    ok = all(checks.values())
    print(json.dumps({"checks": checks, "pass": ok}))
    return 0 if ok else 1


def contract_out(name: str, doc: dict) -> None:
    """Hand a sample to tools/check-contracts.py when it asks (UNITY_DEV_CONTRACT_OUT)."""
    d = os.environ.get("UNITY_DEV_CONTRACT_OUT")
    if not d:
        return
    p = Path(d) / f"depth_map__{name}"
    p.write_text(json.dumps(doc), encoding="utf-8")
    print(f"selftest-output: {p}")


class UsageParser(argparse.ArgumentParser):
    """Usage errors exit 1, never 2."""

    def error(self, message):
        self.print_usage(sys.stderr)
        self.exit(1, f"{self.prog}: error: {message}\n")


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv in (["--selftest"], ["selftest"]):
        return selftest()
    ap = UsageParser(prog="depth_map.py", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--selftest", action="store_true")
    sub = ap.add_subparsers(dest="cmd", parser_class=UsageParser)
    r = sub.add_parser("run")
    r.add_argument("image", type=Path, help="the keyed character (RGBA) on its canvas")
    r.add_argument("--out", type=Path, required=True)
    r.add_argument("--normals", action="store_true", help="also OUT/normal.png (a second job)")
    r.add_argument("--bg", choices=sorted(BG), default="grey", help="the flat colour behind the character")
    r.add_argument("--max-pixels", type=int, default=MAX_PIXELS, help="the largest picture sent to the model")
    r.add_argument("--server", default=None, help="ComfyUI URL (else COMFYUI_SERVER_URL, .game-assets/local.toml, "
                                                  "the client config)")
    r.add_argument("--wait-idle", type=float, default=900)
    r.add_argument("--timeout", type=float, default=900)
    r.add_argument("--keep-loaded", action="store_true", help="skip the /free after the last job")
    g = sub.add_parser("gate")
    g.add_argument("depth", type=Path, help="an existing depth.npy; its sibling depth.gate.json is rewritten")
    for p in (r, g):
        where = p.add_mutually_exclusive_group()
        where.add_argument("--fills", type=Path, help="layer_split.py's fills.json: its head_box and view")
        where.add_argument("--head-box", help="x0,y0,x1,y1 in canvas pixels")
        p.add_argument("--view", choices=["front", "side"], help="front (the default) gates the symmetry")
    a = ap.parse_args(argv)
    if a.selftest:
        return selftest()
    if not a.cmd:
        ap.error("choose run or gate")
    try:
        if a.cmd == "run":
            if not a.image.is_file():
                raise Harness(f"not found: {a.image}")
            if a.max_pixels < 256 * 256:
                raise Refused("--max-pixels is below 65536")
            return cmd_run(a)
        return cmd_gate(a)
    except Refused as e:
        print(f"depth_map.py: refused: {e}", file=sys.stderr)
        return 1
    except (Harness, OSError) as e:
        print(f"depth_map.py: {e}", file=sys.stderr)
        return 3


if __name__ == "__main__":
    raise SystemExit(main())
