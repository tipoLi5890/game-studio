#!/usr/bin/env python3
"""Repaint the base colour of an image-to-3D mesh view by view, guided by concept art.

Each step renders the mesh from one camera and has the edit model paint that view (picture 1
the render, then the reference: --backend p-h3, the default, P-H3-Image with one or two references;
--backend qwen, Qwen-Image-Edit-2511 with exactly one). The first view is a plain clay render with the
turnaround sheet. Every later view is a context render: what is painted so far in colour,
unpainted surface shown flat grey (--context flat, the p-h3 default) or showing a prior (--context
fill, the qwen default: by default the GLB's own texture, brightness-matched to the painted
texels), which the model repaints to match the reference. The output is registered to
the render silhouette, gated (silhouette IoU, outline distance, painted share, brightness drift,
dark-to-light share, background deviation; the largest off-palette region over the newly painted
pixels, --max-off-blob; after the first view, the share of the pixels showing the prior (a detail
pass: the figure, --max-unchanged-detail) handed back unchanged from the guide, --max-unchanged; the off-palette share when --max-off-palette is set, else only reported; on a
grey guide, a clay return: colour on under a quarter of the concept's coloured share, all views together or
the view nearest the camera, whichever is lower) and
its painted pixels are projected into the UV texture (the off-palette share and blob read those pixels: a
clay pixel the model left grey is neither projected nor counted). Anchor cameras go first, then the camera that sees the most unpainted surface
(zoomed onto it unless the mesh is thin or, for objects, the view is steep; never within 35
degrees of a next-best camera whose paint was rejected), until coverage, the view budget, three
next-best views rejected in a row (a rejected anchor does not count; under the --min-coverage floor,
for a part with no floor under --target, only the view budget or three views in a row with no output
from the server stop it) or three
next-best views in a row with nothing unpainted stop the loop; optional detail passes follow.
Up to --tries seeds per camera: the sheet (composed from the concept views when --sheet is not
given) first and again after a try that failed other gates, the nearest concept view, fitted onto
the guide's silhouette (box fit, then an IoU search over x and y scale and shift), after a try that
failed IoU or the outline (p-h3: the fitted view with the sheet as picture 3); an unzoomed camera
within 45 degrees of the back and 15 of level starts with the back view and falls back to the sheet
(p-h3: the back view, then the back view with the sheet); a back anchor also repaints the texels
only oblique cameras painted. --detail head,feet adds zoomed passes; --detail-tries seeds per pass,
alternating between the front concept view and that view cut to the pass's region (p-h3: the cut,
then the cut with the front view as picture 3; a --detail-ref is used as given). report.json lists every try with its gate values and the gates it
failed, and `unpainted`: the seeable texels left unpainted by cause (never seen by a used or rejected
camera, seen only by rejected ones, outside the drawn figure, inside the 6 px outline band, on a zero
edge ramp; report only). --coverage-plane adds `coverage_plane`, the same numbers on one side of a
plane (a hand without its forearm stub). Seeable leaves out what a viewer never really sees (mvtex
narrow_seeable: the inner shell behind a seen sheet, texels under 3 orbit directions see), filled
with the colour of the sheet behind them; coverage_seeable_all keeps the old count. In the finished
texture only, an unpainted seeable crevice takes its prior colour's painted counterpart where one is
clear (mvtex learn_recolour).

Writes <out>/basecolor.png, <out>/<glb-stem>_painted.glb (the input GLB with only the base
colour image replaced), <out>/coverage.png, <out>/turntable.png, <out>/report.json,
<out>/gates.json, <out>/views/ (guides, outputs, aligned) and <out>/state.npz (continue with
--resume); --write-texture PATH also copies basecolor.png to PATH (a game mesh's texture file).
report.json and gates.json name the backend, its model files and its licence source: P-H3 runs
under the MiniMax H3 Community License, which excludes the US, the EU, the UK and South Korea
(outputs included); --backend qwen (Apache-2.0) is the worldwide route. --backend fal-qwen (the same
Qwen model on fal) and fal-h3-image (opt-in, not the P-H3 equivalent) paint through comfyui-asset-generation's
cloud adapter with the prompts of qwen and p-h3; the key comes from FAL_KEY (backend_config.py), and their
terms are unconfirmed (the record names their licence source with a null territory).

gates.json is a gate/1 report (schemas/gate-1.json) that `art-asset-registry` ingests: gates
paint.coverage (coverage_seeable >= --min-coverage, with its margin; the default floor follows
--coverage-for: character 0.85, prop 0.75, part none, so a part's coverage is only reported),
paint.seam_delta and paint.views_refused (reported only). A reported-only gate has limit null,
pass true and "report_only": true. Its `path` is the painted GLB and its `record` names the tool,
the painted files, the inputs (the GLB, the sheet, the concept views), the params (the seed of
every used view, the backend, the models) and the licence (source and territory). A failed gate shows in gates.json and on one stderr line; the exit
code stays the run's. --min-coverage takes a share in (0, 1]. A run removes an earlier gates.json
from --out first, so a run that paints nothing (exit 3) leaves none.

  python3 paint_loop.py runner.glb --concept concept/ --sheet turnaround.png --out paint/
  python3 paint_loop.py --selftest      the whole loop offline on a cube with a fake painter

Exit codes: 0 done or selftest passed, 1 usage error (also a GLB whose base colour cannot be
written, caught before any paint job), 2 selftest failed, 3 no view painted (stderr says when every try
failed a gate) or the paint server unreachable / not configured (the run stops at the first such error; views painted before it are
written out and --resume continues).
"""
from __future__ import annotations

import argparse
import json
import os
import struct
import sys
import tempfile
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage

import mvtex as M
import ph3_paint as P
import qwen_paint as Q

CONCEPT_YAW = {"front": 0, "left": 90, "back": 180, "right": 270}
# client errors no retry can fix: the run stops at the first one (exit 3)
FATAL = ("Cannot reach the configured ComfyUI server", "No ComfyUI server URL", "Invalid .game-assets configuration",
         "Cloud backend unusable")

P_FIRST = ("Picture 1 is a grey clay 3D render of a {subject} on a pure green background, seen from the {label}. "
           "Picture 2 is {refdesc}. Paint the clay {subject} in Picture 1 as this {subject}: the same {details} as "
           "in Picture 2. Keep the exact pose, silhouette, size and position of Picture 1, pixel for pixel; only add "
           "colour and surface detail. Flat even lighting with no cast shadows and no highlights. Keep the pure green "
           "background. Draw only this one {subject}, no other views or copies.")
P_DETAIL = ("Picture 1 is a close-up 3D render of part of a coloured {subject} on a pure green background, seen "
            "from the {label}. Picture 2 is {refdesc}. Repaint Picture 1 with clean, sharp detail so it matches the "
            "{subject} in Picture 2: the same {details}. Keep the colours already there, and the exact silhouette, size "
            "and position of Picture 1, pixel for pixel. Flat even lighting with no cast shadows and no highlights. Keep "
            "the pure green background.")
P_CONTEXT = ("Picture 1 is a partly coloured 3D render of a {subject} on a pure green background, seen from the "
             "{label}. The {grey} areas are not painted yet. Picture 2 is {refdesc}. Paint the {grey} areas so they "
             "match the {subject} in Picture 2 and continue the existing colours smoothly. Keep the already coloured "
             "areas, the pose, silhouette, size and position of Picture 1 exactly. Flat even lighting with no cast "
             "shadows and no highlights. Keep the pure green background. Draw only this one {subject}, no other views or "
             "copies.")
P_FILL = ("Picture 1 is a 3D render of a {subject} on a pure green background, seen from the {label}. Parts of it "
          "are only rough colour blocks without the right details. Picture 2 is {refdesc}. Repaint the {subject} in "
          "Picture 1 so it matches Picture 2 everywhere: the same {details}, in the right places for this view. Keep "
          "the well-painted areas, and the exact pose, silhouette, size and position of Picture 1, pixel for pixel. "
          "Flat even lighting with no cast shadows and no highlights. Keep the pure green background. Draw only this "
          "one {subject}, no other views or copies.")
DETAILS = {"character": "face, hair, outfit, colours, materials and details",
           "object": "colours, materials, markings and details"}

# P-H3 prompts: one sentence, the pictures tagged <Picture N>. A long "Picture 1 is ..." prompt with two
# references drifts toward the front on a back view; this one does not
PH3_PROMPT = ("Edit Picture 1: paint {what} of a {subject}, seen from the {label}, as the {subject} in Picture 2"
              "{extra}, keeping its exact silhouette, pose, size and position and the pure green background.")
PH3_WHAT = {"first": "this grey clay 3D render", "fill": "this roughly coloured 3D render",
            "context": "this partly coloured 3D render", "detail": "this close-up 3D render"}
PH3_EXTRA = {"main": ", using Picture 3 for the colours of its other sides",
             "detail": ", using Picture 3 for the whole {subject}"}

# the edit backends: the module that paints, its licence source (art-asset-registry reference/licences.md)
# and the territory that source carries into the ledger
BACKENDS = {
    "p-h3": {"model": "P-H3-Image", "licence_source": "p-h3-image-local",
             "territory": {"excludes": ["US", "EU", "UK", "KR"]}},
    "qwen": {"model": "Qwen-Image-Edit-2511", "licence_source": "qwen-image-edit-2511", "territory": "worldwide"},
}


DEFAULT_BACKEND = "p-h3"      # stage texture_repaint with no flag and no project configuration
STAGE = "texture_repaint"
CONFIG_DIR = Path(__file__).resolve().parents[2] / "comfyui-asset-generation" / "scripts"


def backend_config():
    """comfyui-asset-generation's backend_config.py (the project's .game-assets layers); None when that skill
    is not installed beside this one: --backend and the p-h3 default as before."""
    if not (CONFIG_DIR / "backend_config.py").is_file():
        return None
    if str(CONFIG_DIR) not in sys.path:
        sys.path.append(str(CONFIG_DIR))
    import backend_config as bc
    return bc


def backend_choices():
    bc = backend_config()
    return list(bc.backend_names(STAGE)) if bc else list(BACKENDS)


def resolve_backend(flag):
    """(backend, source) for stage texture_repaint: --backend, else the project's configuration, else p-h3.
    ValueError for an invalid configuration or a cloud backend whose adapter is not installed."""
    bc = backend_config()
    if bc is None:
        return (flag or DEFAULT_BACKEND), ("flag" if flag else "default")
    try:
        res = bc.require(STAGE, flag, warn_to=sys.stderr)
    except bc.BackendError as e:
        raise ValueError(str(e)) from None
    return res["backend"], res["source"]


def licence_for(backend):
    """The record's licence {source, territory}: the stage table's entry for the resolved backend, else BACKENDS."""
    bc = backend_config()
    if bc is not None and backend in bc.backend_names(STAGE):
        return bc.licence_of(STAGE, backend)
    return {"source": BACKENDS[backend]["licence_source"], "territory": BACKENDS[backend]["territory"]}


def backend_module(backend):
    """The paint module of a backend (looked up per call, so a test can swap its paint): ph3_paint or
    qwen_paint for the local backends, else the cloud adapter backend_config hands out (the same paint,
    MODELS and load_models), which refuses until one is installed."""
    if backend == "p-h3":
        return P
    if backend == "qwen":
        return Q
    bc = backend_config()
    if bc is None:
        raise ValueError(f"--backend {backend}: not a local backend ({', '.join(BACKENDS)})")
    try:
        return bc.adapter(bc.resolve(STAGE, backend))
    except bc.BackendError as e:
        raise ValueError(str(e)) from None


def family(backend):
    """The local backend whose prompts, references and context a backend takes: p-h3 or qwen itself, a cloud
    edit backend its adapter's FAMILY (fal-qwen: qwen; fal-h3-image: p-h3)."""
    if backend in BACKENDS:
        return backend
    fam = getattr(backend_module(backend), "FAMILY", None)
    if fam not in BACKENDS:
        raise ValueError(f"--backend {backend}: not an image-edit backend")
    return fam


def foreign_models(backend, models):
    """The model files in models that are the other backend's defaults: a --models file written for the
    other edit model (a qwen file from before backends, run under the p-h3 default) loads into a graph
    that cannot use them, and every job then fails on the server."""
    if backend not in BACKENDS:
        return []
    other = Q if backend == "p-h3" else P
    return sorted(set(models.values()) & set(other.MODELS.values()))


def ph3_prompt(mode, n_refs, subject, label):
    """The P-H3 prompt for mode first / fill / context / detail with 1 or 2 references (picture 3 named
    only when there is one), every picture tagged <Picture N>."""
    extra = PH3_EXTRA["detail" if mode == "detail" else "main"].format(subject=subject) if n_refs > 1 else ""
    p = PH3_PROMPT.format(what=PH3_WHAT[mode], subject=subject, label=label, extra=extra)
    for n in (3, 2, 1):
        p = p.replace(f"Picture {n}", f"<Picture {n}>")
    return p


def paint_view(backend, guide, refs, prompt, out_png, server=None, seed=42, models=None, upsample=False):
    """One paint call: qwen takes exactly one reference (picture 2), p-h3 one or more (pictures 2, 3); a cloud
    backend as its family does, through its adapter."""
    models = models or backend_module(backend).MODELS
    if family(backend) == "qwen" and len(refs) != 1:
        raise ValueError(f"{backend} paints with exactly one reference, got {len(refs)}")
    if backend == "qwen":
        return Q.paint(guide, refs[0], prompt, out_png, server, seed=seed, models=models)
    if backend == "p-h3":
        return P.paint(guide, refs, prompt, out_png, server, seed=seed, models=models, upsample=upsample)
    return backend_module(backend).paint(guide, refs, prompt, out_png, server, seed=seed, models=models)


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


def view_label(yaw, pitch, zoomed):
    y = yaw % 360
    d = min(y, 360 - y)
    lab = ("front" if d < 22.5 else "front three-quarter" if d < 67.5 else "side" if d < 112.5
           else "back three-quarter" if d < 157.5 else "back")
    if pitch > 30:
        lab += ", looking down from above"
    elif pitch < -30:
        lab += ", looking up from below"
    return ("close-up of part of it, " + lab) if zoomed else lab


def nearest_concept(yaw):
    return min(CONCEPT_YAW, key=lambda k: min(abs(yaw - CONCEPT_YAW[k]) % 360, 360 - abs(yaw - CONCEPT_YAW[k]) % 360))


def figure_on_black(path, tol=12):
    """(RGB on black, figure mask) of a concept view: an RGBA cut-out over black, else everything but
    the background, the pixels within tol of the border's median colour that connect to the border
    (a white shirt on a white page stays figure)."""
    im = Image.open(path)
    if im.mode in ("RGBA", "LA", "PA") or "transparency" in im.info:
        rgba = np.asarray(im.convert("RGBA")).astype(np.float64)
        rgb = rgba[..., :3] * rgba[..., 3:] / 255.0
        return rgb.astype(np.uint8), rgba[..., 3] > 127
    a = np.asarray(im.convert("RGB")).astype(np.float64)
    bg = np.median(np.concatenate([a[0], a[-1], a[:, 0], a[:, -1]]), 0)
    near = np.abs(a - bg).max(2) <= tol
    lab, _ = ndimage.label(near)
    edge = np.unique(np.concatenate([lab[0], lab[-1], lab[:, 0], lab[:, -1]]))
    m = ndimage.binary_opening(~np.isin(lab, edge[edge > 0]), iterations=1)
    return np.where(m[..., None], a, 0).astype(np.uint8), m


def compose_sheet(paths, dst, height=512, pad=24):
    """A turnaround sheet from the concept views (front, left, back, right in that order): each
    figure cut to its own width and to the views' common top and bottom, all at one scale, side by
    side on black with a gap. For a run without --sheet: a single concept view as picture 2 makes
    the edit model redraw that drawing (its framing and scale) instead of painting the guide in
    place, so the sheet stays the first reference. Returns dst, or None with fewer than two views."""
    paths = [p for p in paths if Path(p).is_file()]
    size = Image.open(paths[0]).size if paths else None
    figs = []
    for p in paths:   # one pixel grid for all views, so the common top and bottom mean the same rows
        rgb, m = figure_on_black(p)
        if rgb.shape[1::-1] != size:
            rgb = np.asarray(Image.fromarray(rgb).resize(size, Image.LANCZOS))
            m = np.asarray(Image.fromarray(m.astype(np.uint8) * 255).resize(size, Image.NEAREST)) > 127
        figs.append((rgb, m))
    figs = [(rgb, m) for rgb, m in figs if m.any()]
    if len(figs) < 2:
        return None
    top = min(int(np.nonzero(m.any(1))[0][0]) for _, m in figs)
    bot = max(int(np.nonzero(m.any(1))[0][-1]) + 1 for _, m in figs)
    s = (height - 2 * pad) / max(1, bot - top)
    cells = []
    for rgb, m in figs:
        xs = np.nonzero(m.any(0))[0]
        crop = Image.fromarray(rgb[top:bot, xs[0]:xs[-1] + 1])
        cells.append(crop.resize((max(1, round(crop.width * s)), max(1, round(crop.height * s))), Image.LANCZOS))
    sheet = Image.new("RGB", (sum(c.width for c in cells) + pad * (len(cells) + 1), height))
    x = pad
    for c in cells:
        sheet.paste(c, (x, pad))
        x += c.width + pad
    Path(dst).parent.mkdir(parents=True, exist_ok=True)
    sheet.save(dst)
    return Path(dst)


FIT_SCALE = (0.85, 1.15, 7)   # fit_reference: x and y scale factors searched around the box fit
FIT_SHIFT = 32                 # ... and shifts, px at the guide's size


def _place(mask, s, cc, gc, shape):
    """mask scaled by s = (sx, sy) about its point cc, put at gc on a canvas of shape (nearest)."""
    sx, sy = s
    coef = (1 / sx, 0, cc[0] - gc[0] / sx, 0, 1 / sy, cc[1] - gc[1] / sy)
    im = Image.fromarray(mask.astype(np.uint8) * 255)
    return np.asarray(im.transform((shape[1], shape[0]), Image.AFFINE, coef, Image.NEAREST)) > 127


def fit_reference(concept, guide_mask, dst, info=None):
    """The concept view scaled and placed onto the guide's silhouette, on black at the guide's size:
    the box fit (one scale from the box's longer side, box centres matched), then a search over a
    separate x and y scale (FIT_SCALE x the box fit) and a shift (+-FIT_SHIFT px) for the best
    silhouette IoU, coarse at a quarter of the size and refined at half (align_painted's kind of
    search). A drawing whose arms or skirt spread wider than the mesh's no longer shrinks the whole
    figure to fit the box. A single view as picture 2 makes the model redraw that drawing at the
    drawing's own framing; framed like the guide, the redraw lands on the render instead of beside
    it. For unzoomed views. info (a dict) gets the fit's iou, scale and shift. Returns dst, or None
    when either image holds no figure."""
    rgb, m = figure_on_black(concept)
    if not m.any() or not guide_mask.any():
        return None
    ys, xs = np.nonzero(m)
    gy, gx = np.nonzero(guide_mask)
    ch, cw = ys.max() - ys.min() + 1, xs.max() - xs.min() + 1
    gh, gw = gy.max() - gy.min() + 1, gx.max() - gx.min() + 1
    s0 = gh / ch if ch >= cw else gw / cw
    cc = ((xs.min() + xs.max() + 1) / 2, (ys.min() + ys.max() + 1) / 2)
    gc = ((gx.min() + gx.max() + 1) / 2, (gy.min() + gy.max() + 1) / 2)

    def score(k, sx, sy, dx, dy, cm, gm):
        w = _place(cm, (sx, sy), (cc[0] / k, cc[1] / k), ((gc[0] + dx) / k, (gc[1] + dy) / k), gm.shape)
        return M.iou(w, gm)

    box_fit = (score(1, s0, s0, 0, 0, m, guide_mask), s0, s0, 0, 0)
    best = box_fit
    for k, facs, shifts in ((4, np.linspace(*FIT_SCALE), range(-FIT_SHIFT, FIT_SHIFT + 1, 4)), (2, None, None)):
        cm = np.asarray(Image.fromarray(m.astype(np.uint8) * 255).resize(
            (max(1, m.shape[1] // k), max(1, m.shape[0] // k)), Image.BILINEAR)) > 127
        gm = np.asarray(Image.fromarray(guide_mask.astype(np.uint8) * 255).resize(
            (max(1, guide_mask.shape[1] // k), max(1, guide_mask.shape[0] // k)), Image.BILINEAR)) > 127
        if facs is None:   # refine around the coarse winner
            _, bx, by, bdx, bdy = best
            step = (FIT_SCALE[1] - FIT_SCALE[0]) / (FIT_SCALE[2] - 1) / 2
            cands = [(bx * (1 + i * step / 2), by * (1 + j * step / 2), bdx + u, bdy + v)
                     for i in (-1, 0, 1) for j in (-1, 0, 1) for u in (-2, 0, 2) for v in (-2, 0, 2)]
        else:
            cands = [(s0 * fx, s0 * fy, dx, dy) for fx in facs for fy in facs for dx in shifts for dy in shifts]
        top = None
        for sx, sy, dx, dy in cands:
            v = score(k, sx, sy, dx, dy, cm, gm)
            if top is None or v > top[0] + 1e-9:
                top = (v, sx, sy, dx, dy)
        best = top
    # the winner against the box fit at full size: the coarse grids must not make the fit worse
    best = max((score(1, *best[1:], m, guide_mask), *best[1:]), box_fit)
    _, sx, sy, dx, dy = best
    canvas = np.zeros((*guide_mask.shape, 3), np.uint8)
    for ch_i in range(3):
        im = Image.fromarray(rgb[..., ch_i])
        coef = (1 / sx, 0, cc[0] - (gc[0] + dx) / sx, 0, 1 / sy, cc[1] - (gc[1] + dy) / sy)
        canvas[..., ch_i] = np.asarray(im.transform((guide_mask.shape[1], guide_mask.shape[0]), Image.AFFINE,
                                                    coef, Image.BICUBIC))
    Image.fromarray(canvas).save(dst)
    if info is not None:
        placed = _place(m, (sx, sy), cc, (gc[0] + dx, gc[1] + dy), guide_mask.shape)
        info.update({"iou": round(M.iou(placed, guide_mask), 4), "scale": [round(float(sx / s0), 3), round(float(sy / s0), 3)],
                     "shift": [int(dx), int(dy)]})
    return Path(dst)


HEAD_TOP, HEAD_DROP, HEAD_MARGIN = 0.16, 0.02, 1.3   # the head detail camera, on the mesh and on the drawing
# the detail regions: (top, bottom) of the band as shares of the height from the top, the frame's centre
# moved down by drop x the height, the frame margin x the band's half-extent, the passes' (yaw, pitch)
DETAIL = {"head": {"band": (0.0, HEAD_TOP), "drop": HEAD_DROP, "margin": HEAD_MARGIN,
                   "cams": ((0.0, 5.0), (40.0, 5.0), (320.0, 5.0))},
          "feet": {"band": (0.88, 1.0), "drop": 0.0, "margin": 1.2,
                   "cams": ((0.0, 15.0), (40.0, 15.0), (320.0, 15.0))}}


def detail_arg(text):
    """--detail: a comma list of detail regions (head, feet), or '' for none."""
    parts = [p.strip() for p in text.split(",") if p.strip()]
    bad = [p for p in parts if p not in DETAIL]
    if bad:
        raise argparse.ArgumentTypeError(f"unknown detail region {', '.join(bad)} (choose from {', '.join(DETAIL)})")
    return list(dict.fromkeys(parts))


def detail_plans(mesh, region):
    """The detail cameras of one region on the mesh: aimed at the centre of the box of the vertices in
    the region's height band (moved down by its drop), at margin x that box's largest half-extent."""
    d = DETAIL[region]
    lo_y, hi_y = mesh.v[:, 1].min(), mesh.v[:, 1].max()
    h = hi_y - lo_y
    top, bot = d["band"]
    sel = mesh.v[(mesh.v[:, 1] <= hi_y - top * h + 1e-9) & (mesh.v[:, 1] >= hi_y - bot * h - 1e-9)]
    tgt = (sel.max(0) + sel.min(0)) / 2
    tgt[1] -= d["drop"] * h
    r = float((sel.max(0) - sel.min(0)).max() / 2) * d["margin"]
    return [{"yaw": yw, "pitch": pt, "radius": r, "target": tgt.tolist(), "source": "detail", "region": region}
            for yw, pt in d["cams"]]


def band_reference(concept, dst, region="head", size=1024, fill=0.92):
    """The concept view cut to the frame a detail camera sees (DETAIL[region]): the figure's rows in the
    region's height band, the frame centred on their box (moved down by drop x the height), margin x
    its half-extent over fill. Picture 2 for every other detail try: a whole-body view makes the model
    redraw the head larger and higher, a head framed like the guide often lands on it; the feet cut
    carries the shoes' and socks' colours at the scale the close-up shows them. Returns dst, or None
    without a figure."""
    d = DETAIL[region]
    rgb, m = figure_on_black(concept)
    if not m.any():
        return None
    rows = np.nonzero(m.any(1))[0]
    y0, h = int(rows[0]), int(rows[-1] + 1 - rows[0])
    a = y0 + int(round(d["band"][0] * h))
    b = max(a + 1, y0 + int(round(d["band"][1] * h)))
    sy, sx = np.nonzero(m[a:b])
    if not sy.size:
        return None
    cy = a + (sy.min() + sy.max() + 1) / 2 + d["drop"] * h
    cx = (sx.min() + sx.max() + 1) / 2
    half = max(sy.max() - sy.min() + 1, sx.max() - sx.min() + 1) / 2 * d["margin"] / fill
    box = tuple(int(round(v)) for v in (cx - half, cy - half, cx + half, cy + half))
    Image.fromarray(rgb).crop(box).resize((size, size), Image.LANCZOS).save(dst)
    return Path(dst)


def head_reference(concept, dst, size=1024, fill=0.92):
    """band_reference for the head."""
    return band_reference(concept, dst, "head", size, fill)


OUTLINE_GATES = {"iou", "edge"}   # failed by a collage or a figure the model moved
BACK_SECTOR = 45.0                # degrees from the back within which an unzoomed camera starts with the back view
BACK_PITCH = 15.0                 # ... when it looks within this many degrees of level


def back_camera(yaw, zoomed, pitch=0.0):
    """An unzoomed, near-level camera within BACK_SECTOR of the back: its first reference is the back
    concept view framed like the guide, not the sheet. Given the sheet, the edit model often paints the
    front (face, buttons, emblem) onto a render seen from behind; the colours match, so no gate catches
    it. A steep camera keeps the sheet first: the level back drawing does not fit its silhouette (IoU
    about 0.6), so every try of it is refused."""
    d = abs(yaw % 360 - 180)
    return not zoomed and d < BACK_SECTOR and abs(pitch) <= BACK_PITCH


def next_reference(order, t, tries):
    """The reference for try t of a main view, as its report label (one reference, or several joined by
    "+", picture 2 first: "nearest+sheet"): the first again after a try of it that failed only other
    gates (a washed-out key, drift, silver: another seed fixes those); the other after a try of the
    first that failed IoU or the outline (a collage, a moved figure), and the first again after that.
    tries: this camera's earlier tries (report.json tries)."""
    if t == 0 or len(order) < 2:
        return order[0]
    last = tries[-1] if tries else None
    return order[1] if last and last["ref"] == order[0] and OUTLINE_GATES & set(last["fails"]) else order[0]


def reference_order(backend, ref, back, options):
    """The reference labels a main view tries, first and fallback (next_reference picks between them).
    qwen, one picture: --ref first, the other as fallback, a back camera the back view first. p-h3: the
    sheet, then the fitted nearest view with the sheet as picture 3; a back camera (or --ref nearest) the
    fitted back view, then it with the sheet. A label whose pictures are not all in options drops out."""
    if backend == "qwen":
        order = [ref, "nearest" if ref == "sheet" else "sheet"] if ref in options else ["nearest"]
        if back:
            order = ["nearest", "sheet"]
    else:
        order = ["nearest" if back or ref == "nearest" else "sheet", "nearest+sheet"]
    order = [o for o in order if all(k in options for k in o.split("+"))]
    return list(dict.fromkeys(order)) or ["nearest"]


def unchanged_share(out, guide, region, tol=None):
    """Share of region's pixels whose every channel is within tol of the guide: a try handed back as
    the guide. Projected, it would write the prior (or the old paint) back as if painted."""
    if not region.any():
        return 0.0
    tol = UNCHANGED_TOL if tol is None else tol
    d = np.abs(out.astype(np.int16) - guide.astype(np.int16)).max(2)
    return float((d[region] <= tol).mean())


def prior_pixels(mesh, cam, acc, unp):
    """The pixels of unp that show the prior: unp less the texels a back anchor shows as unpainted
    although they are painted (its repaint), which show old paint, not prior."""
    tri, _, bar = M.render_buffers(mesh, cam)
    m = tri >= 0
    uv = (mesh.uv[mesh.f[tri[m]]] * bar[m][..., None]).sum(1)
    res = acc.painted_texmask()
    pw = M.sample_bilinear(res[..., None], uv[:, 0] * res.shape[1], uv[:, 1] * res.shape[0])[:, 0]
    out = np.zeros_like(m)
    out[m] = pw < 0.5
    return out & unp


def coloured_share(img, mask, chroma_min=20):
    """Share of mask's pixels with colour (max - min channel over chroma_min)."""
    if not mask.any():
        return 0.0
    c = (img.max(2).astype(np.int16) - img.min(2)) > chroma_min
    return float((c & mask).sum() / mask.sum())


def concept_coloured(paths):
    """coloured_share over the figure pixels of every concept view (figure_on_black), or None."""
    col = tot = 0
    for p in paths:
        if Path(p).is_file():
            rgb, m = figure_on_black(p)
            col += coloured_share(rgb, m) * m.sum()
            tot += m.sum()
    return col / tot if tot else None


def clay_reference(refs):
    """The clay gate's reference per concept view: the lower of the views' coloured share together and
    that view's own (a camera reads the view nearest its yaw), so a view whose drawing is mostly black
    or grey (a dark coat's back) is held to its own drawing, never to the colourful front. {view: share}
    or None."""
    avg = concept_coloured(list(refs.values()))
    if not avg:
        return None
    out = {}
    for k, p in refs.items():
        own = concept_coloured([p])
        out[k] = min(avg, own) if own is not None else avg
    return out


def make_cam(mesh, plan, size, fill):
    return M.Camera.orbit(mesh.center, plan["radius"], plan["yaw"], plan["pitch"], size=size, fill=fill,
                          target=plan.get("target"))


def turntable(mesh, radius, fill, texs, labels, path, tile=320):
    yaws = [0, 45, 90, 135, 180, 225, 270, 315]
    sheet = Image.new("RGB", (len(yaws) * tile, len(texs) * (tile + 20)), (24, 24, 24))
    d = ImageDraw.Draw(sheet)
    for j, (t, lab) in enumerate(zip(texs, labels)):
        d.text((6, j * (tile + 20) + 4), lab, fill=(255, 255, 255))
        for i, yw in enumerate(yaws):
            c = M.Camera.orbit(mesh.center, radius, yw, 10, size=640, fill=fill)
            img, _ = M.render_texture(mesh, c, t, bg=np.array([40, 40, 40], np.uint8))
            sheet.paste(Image.fromarray(img).resize((tile, tile), Image.LANCZOS), (i * tile, j * (tile + 20) + 20))
    sheet.save(path)


class UsageParser(argparse.ArgumentParser):
    """Usage errors exit 1, never 2."""

    def error(self, message):
        self.print_usage(sys.stderr)
        self.exit(1, f"{self.prog}: error: {message}\n")


OFFPAL_PICTURE = 0.015   # a try flagging more than this leaves views/<name>_s<seed>_offpal.png
OFF_BLOB = 0.03          # --max-off-blob: the largest off-palette region over the newly painted pixels
CLAY_RETURN = 0.25       # a try on a grey guide with colour on under this share of what the concept colours
                         # (clay_reference: the lower of all views' share and the nearest view's own)
BACK_REPAINT_BEST = 0.5  # a back anchor repaints texels whose best weight is under this (painted only obliquely)
UNCHANGED_TOL = 10       # unchanged_share: a pixel within this many levels of the guide on every channel
MAX_UNCHANGED = 0.65     # --max-unchanged: refuse a try (after the first view) with more of its pixels showing
                         # the prior unchanged
MAX_UNCHANGED_DETAIL = 0.75   # --max-unchanged-detail: the same over a detail pass's figure; a close-up repaint
                              # keeps most of the coat and cap colours by design, a handed-back one keeps nearly all
CONTEXT_DEFAULT = {"p-h3": "flat", "qwen": "fill"}   # --context when not given: P-H3 shown the prior (fill)
                                                     # often hands the guide back as it was
# report.json views[].tries[]: every paint try of a camera with its gate values and the gates it failed
TRY_KEYS = ("seed", "ref", "iou_after", "edge_p90", "scale", "shift", "filled", "drift", "lighten", "bg_dev",
            "off_palette", "off_blob", "coloured", "unchanged", "fails")
COVERAGE_FLOOR = {"character": 0.85, "prop": 0.75, "part": None}   # gates.json paint.coverage; None: reported


def coverage_floor(text):
    """--min-coverage: a share in (0, 1]; a floor of 0 or below could never fail."""
    import math
    try:
        v = float(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"{text!r} is not a number") from None
    if not (math.isfinite(v) and 0.0 < v <= 1.0):
        raise argparse.ArgumentTypeError(f"{text} is not a share in (0, 1]")
    return v


def count_arg(text):
    """argparse type: a whole number of tries, at least 1."""
    try:
        n = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"{text!r} is not a whole number") from None
    if n < 1:
        raise argparse.ArgumentTypeError(f"{n} is under 1")
    return n


def build_parser() -> argparse.ArgumentParser:
    ap = UsageParser(prog="paint_loop.py", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("glb", type=Path, help="image-to-3D mesh with UVs (TEXCOORD_0) and a base-colour texture")
    ap.add_argument("--concept", type=Path, required=True, help="folder with front/left/back/right.png")
    ap.add_argument("--sheet", type=Path, help="turnaround sheet (one image with all four views)")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--kind", choices=list(DETAILS), default="character")
    ap.add_argument("--subject", default=None, help="noun used in prompts (default: the kind)")
    ap.add_argument("--backend", choices=backend_choices(), default=None,
                    help="the edit model: p-h3 (P-H3-Image, the default; the guide and up to two references; "
                         "MiniMax H3 Community License, not for the US, EU, UK or KR, outputs included) or qwen "
                         "(Qwen-Image-Edit-2511, exactly one reference; Apache-2.0, worldwide). Not given: stage "
                         "texture_repaint of the project's .game-assets config (backend_config.py), else p-h3")
    ap.add_argument("--upsample", action="store_true",
                    help="p-h3 only: run the prompt upsampler before each call (slower; it can redraw a steep "
                         "view as a front pose)")
    ap.add_argument("--ref", choices=["sheet", "nearest"], default="sheet",
                    help="picture 2: the whole turnaround sheet or the concept view nearest in yaw")
    ap.add_argument("--context", choices=["fill", "flat", "clay", "magenta"], default=None,
                    help="how unpainted surface is shown: fill = the --prior texture (default the GLB's own, "
                         "brightness-matched; nearest painted colour without one); flat/clay grey reads as grey "
                         "material, magenta bleeds into purple. Default: flat for p-h3 (shown the prior, it "
                         "often hands the guide back unchanged), fill for qwen")
    ap.add_argument("--anchors", default="0:0,45:0,315:0,90:0,270:0,135:0,225:0,180:0",
                    help="yaw:pitch cameras painted first, in order")
    ap.add_argument("--max-views", type=int, default=None,
                    help="cameras tried, rejections included (default: 20 for a character, 16 for an object)")
    ap.add_argument("--pitch-range", type=float, nargs=2, default=(-40.0, 50.0),
                    help="cameras stay in this pitch band: steeper views come back as eye-level drawings")
    ap.add_argument("--target", type=float, default=0.97, help="stop at this share of the seeable surface")
    ap.add_argument("--min-gain", type=float, default=0.003, help="skip a camera that adds less than this")
    ap.add_argument("--no-zoom", action="store_true")
    ap.add_argument("--zoom-max-pitch", type=float, default=None,
                    help="no zoom on cameras steeper than this (default: 30 for an object, none for a character)")
    ap.add_argument("--no-nbv", action="store_true", help="paint the anchors only")
    ap.add_argument("--min-iou", type=float, default=0.90)
    ap.add_argument("--max-edge", type=float, default=24.0, help="outline distance p90 (px at 1024) to accept a view")
    ap.add_argument("--min-share", type=float, default=0.3, help="share of the unpainted pixels the painted view covers (fill) or repaints "
                                                                   "(grey/magenta markers) to accept a view")
    ap.add_argument("--tries", type=count_arg, default=3, help="seeds per camera before giving up on it")
    ap.add_argument("--refine", type=float, default=1.5, help="0 blends every view")
    ap.add_argument("--detail", type=detail_arg, default="",
                    help="zoomed repaint passes after the main loop, a comma list: 'head' (three on the head), "
                         "'feet' (three on the feet: shoes and socks), e.g. head,feet")
    ap.add_argument("--detail-ref", type=Path, help="picture 2 for every detail pass (default: the front concept "
                                                    "view, alternating with its cut to the pass's region)")
    ap.add_argument("--detail-tries", type=count_arg, default=6,
                    help="seeds per detail pass; picture 2 alternates between the front concept view and that "
                         "view cut to the region as the detail camera frames it (a --detail-ref is used as given)")
    ap.add_argument("--no-match", action="store_true")
    ap.add_argument("--prior", default="self",
                    help="texture shown on unpainted surface (fill context) and kept where no view paints: 'self' = the GLB's own base colour "
                         "(an image-to-3D bake: right layout, dull colours), a GLB or image path, or '' for "
                         "the nearest painted colour")
    ap.add_argument("--max-lighten", type=float, default=0.06,
                    help="reject a view that turns this share of dark guide pixels light (silver hair)")
    ap.add_argument("--max-bg-dev", type=float, default=40.0,
                    help="reject a view whose background drifted this far from the key (washed-out output)")
    ap.add_argument("--max-drift", type=float, default=0.08,
                    help="reject a view that changes the brightness of this share of already-painted pixels")
    ap.add_argument("--max-off-palette", type=float, default=1.0,
                    help="reject a view whose painted pixels (what it projects; clay it left grey is not) have "
                         "this share of colours that are in none of the concept views (a navy palm on a black "
                         "glove, a silver hand). Default 1: measured and reported, "
                         "not gated (hair sheen and small tints on whole characters and objects read off the "
                         "flat concept); the parts route (hand_views.py) sets 0.03. The blob gate "
                         "(--max-off-blob) is on for every kind")
    ap.add_argument("--max-off-blob", type=float, default=OFF_BLOB,
                    help="reject a view whose largest connected off-palette region covers this share of the "
                         "pixels it paints for the first time (a pink braid on a blue coat); sheen and tints "
                         "scatter into small regions")
    ap.add_argument("--max-unchanged", type=coverage_floor, default=MAX_UNCHANGED,
                    help="reject a try, after the first view, that hands back more than this share of the "
                         f"pixels showing the prior as they were (every channel within {UNCHANGED_TOL} levels of "
                         "the guide): projected, it would write the prior back as paint. 1 turns it off")
    ap.add_argument("--max-unchanged-detail", type=coverage_floor, default=MAX_UNCHANGED_DETAIL,
                    help="the same for a detail pass, over its whole figure: a close-up repaint keeps most of the "
                         "colours by design, so its limit is higher. 1 turns it off")
    ap.add_argument("--coverage-for", choices=list(COVERAGE_FLOOR), default=None,
                    help="what is painted, for the coverage gate in gates.json: character (floor 0.85), prop "
                         "(0.75) or part (reported only; a hand or a head painted alone). Default: character "
                         "for --kind character, prop for --kind object")
    ap.add_argument("--min-coverage", type=coverage_floor, default=None,
                    help="the paint.coverage floor in gates.json (coverage_seeable, a share in (0, 1]); default "
                         "from --coverage-for")
    ap.add_argument("--coverage-plane", type=float, nargs=6, default=None, metavar=("X", "Y", "Z", "NX", "NY", "NZ"),
                    help="a point and normal in the GLB's own frame: report.json coverage_plane counts only the "
                         "seeable texels on the side away from the normal (a hand past its wrist plane; the "
                         "forearm stub inside the sleeve left out). Reported only")
    ap.add_argument("--seed", type=int, default=42, help="first seed: try t of view i paints with seed + 1000 t + i")
    ap.add_argument("--res", type=int, default=2048)
    ap.add_argument("--size", type=int, default=1024)
    ap.add_argument("--fill", type=float, default=0.92)
    ap.add_argument("--server", default=os.environ.get("COMFYUI_SERVER_URL"),
                    help="ComfyUI URL (default: the COMFYUI_SERVER_URL environment variable, else the client's: "
                         ".game-assets/local.toml, then its config file)")
    ap.add_argument("--models", help="JSON file or inline JSON mapping the backend's model roles to the server's "
                                     "file names: p-h3 unet/lora/clip/vae/upsampler (ph3_paint.py), qwen "
                                     "unet/clip/vae/lora (qwen_paint.py)")
    ap.add_argument("--write-texture", type=Path, default=None,
                    help="also copy the finished basecolor.png here (a game mesh's textures/<name>_BaseColor.png)")
    ap.add_argument("--compare", type=Path, help="GLB whose texture goes in the turntable's first row")
    ap.add_argument("--resume", action="store_true", help="continue from <out>/state.npz and report.json")
    ap.add_argument("--selftest", action="store_true", help="run the loop offline on a cube; no network")
    return ap


def kind_defaults(a):
    """Defaults that depend on --kind: a character has more surface worth a camera (20 views);
    a steep zoomed crop of an object comes back as an eye-level drawing (no zoom past 30 degrees)."""
    if a.backend is None:
        a.backend = resolve_backend(None)[0]
    if a.max_views is None:
        a.max_views = 20 if a.kind == "character" else 16
    if a.context is None:
        a.context = CONTEXT_DEFAULT[family(a.backend)]
    if a.zoom_max_pitch is None and a.kind == "object":
        a.zoom_max_pitch = 30.0
    if a.coverage_for is None:
        a.coverage_for = "character" if a.kind == "character" else "prop"
    if a.min_coverage is None:
        a.min_coverage = COVERAGE_FLOOR[a.coverage_for]
    return a


def plane_side(pos, plane):
    """Points on the side of plane (x, y, z, nx, ny, nz) away from its normal."""
    p, n = np.asarray(plane[:3], float), np.asarray(plane[3:], float)
    return ((pos - p) @ n) < 0


def report_gate(name, value):
    """A gate that is measured and written, never failed."""
    return {"name": name, "value": value, "limit": None, "pass": True, "report_only": True}


def gates_doc(rep, a, out, log, models):
    """gates.json: the run as gate/1, with a partial ledger record for art-asset-registry."""
    cov = rep["coverage_seeable"]
    if a.min_coverage is None:
        gates = [report_gate("paint.coverage", cov)]
    else:
        g = {"name": "paint.coverage", "value": cov, "limit": f">= {a.min_coverage:g}",
             "pass": bool(cov >= a.min_coverage)}
        m = gate_margin(cov, a.min_coverage, ">=")
        if m is not None:
            g["margin"] = m
        gates = [g]
    gates += [report_gate("paint.seam_delta", rep["seam_delta"]), report_gate("paint.views_refused", rep["rejected"])]
    if rep.get("stop") == "fatal":   # a paint server error cut the run short: its coverage is not a verdict
        gates.append({"name": "paint.run_complete", "value": "fatal", "limit": "not fatal", "pass": False})
    painted = (out / f"{a.glb.stem}_painted.glb").resolve()
    inputs = [{"path": str(a.glb.resolve())}]
    if a.sheet:
        inputs.append({"path": str(a.sheet.resolve())})
    inputs += [{"path": str((a.concept / f"{k}.png").resolve())} for k in CONCEPT_YAW if (a.concept / f"{k}.png").is_file()]
    record = {"tool": {"skill": "mesh-texture-paint", "script": "paint_loop.py"}, "kind": "mesh", "source": "generated",
              "files": [{"path": str(painted), "role": "shipped"},
                        {"path": str((out / "basecolor.png").resolve()), "role": "derived"},
                        {"path": str((out / "report.json").resolve()), "role": "derived"}],
              "inputs": inputs,
              "params": {"kind": a.kind, "coverage_for": a.coverage_for, "backend": a.backend, "models": models,
                         "seeds": [v["seed"] for v in log if v.get("status") == "used" and "seed" in v]},
              "licence": licence_for(a.backend)}
    ok = all(g["pass"] is True for g in gates)
    return {"schema": "gate/1", "tool": "paint_loop", "pass": ok, "path": str(painted), "gates": gates,
            "record": dict(record, verdict="green" if ok else "failed")}


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else list(argv)
    if argv in (["--selftest"], ["selftest"]):
        return selftest()
    ap = build_parser()
    a = ap.parse_args(argv)
    if a.selftest:
        return selftest()
    try:
        a.backend, backend_source = resolve_backend(a.backend)
        mod = backend_module(a.backend)
        family(a.backend)
        if hasattr(mod, "ready"):      # a cloud backend: its key is set, before any job
            mod.ready()
    except (ValueError, RuntimeError) as e:
        ap.error(str(e))
    kind_defaults(a)
    if not a.glb.is_file():
        ap.error(f"GLB not found: {a.glb}")
    if not a.concept.is_dir():
        ap.error(f"concept folder not found: {a.concept}")
    if a.sheet and not a.sheet.is_file():
        ap.error(f"turnaround sheet not found: {a.sheet}")
    if a.resume and (a.out / "state.npz").exists() and not (a.out / "report.json").exists():
        ap.error(f"--resume: {a.out / 'state.npz'} has no report.json beside it")
    if a.resume and (a.out / "report.json").exists():
        try:
            prev = json.loads((a.out / "report.json").read_text())
        except (OSError, json.JSONDecodeError):
            prev = {}
        # a report from before backends were recorded was painted with qwen
        prev_backend = prev.get("backend", "qwen") if prev.get("views") else None
        if prev_backend and prev_backend != a.backend:
            ap.error(f"--resume: {a.out} was painted with --backend {prev_backend}; resume it with that backend "
                     "(one texture, one edit model and licence) or paint into a new --out")
    if a.upsample and a.backend != "p-h3":
        ap.error("--upsample is a p-h3 option (the prompt upsampler); qwen has none")
    try:
        models = backend_module(a.backend).load_models(a.models)
    except (ValueError, OSError) as e:
        ap.error(str(e))
    foreign = foreign_models(a.backend, models)
    if foreign:
        other = next(b for b in BACKENDS if b != a.backend)
        implicit = "" if backend_source == "flag" else \
            " (the default)" if backend_source == "default" else f" (set by {backend_source})"
        ap.error(f"--models names {other}'s model files ({', '.join(foreign)}) but the backend is {a.backend}"
                 f"{implicit}: pass --backend {other}, or name the {a.backend} files")

    try:
        mesh = M.load_glb(str(a.glb))
        with tempfile.TemporaryDirectory() as td:  # fail before any paint job, not at the final write
            M.write_glb_basecolor(str(a.glb), str(Path(td) / "probe.glb"), Image.new("RGB", (4, 4)))
    except (KeyError, IndexError, TypeError, ValueError, OSError, struct.error) as e:
        ap.error(f"cannot read the GLB or write its base colour: {type(e).__name__}: {e}")
    subject = a.subject or a.kind
    out = a.out
    (out / "views").mkdir(parents=True, exist_ok=True)
    (out / "gates.json").unlink(missing_ok=True)   # rewritten at the end; never an earlier run's verdict
    radius = float((mesh.v.max(0) - mesh.v.min(0)).max() / 2)
    acc = M.Accumulator(mesh, a.res)
    lo_p, hi_p = a.pitch_range
    log, used = [], []
    if a.resume and (out / "state.npz").exists():
        acc.load(out / "state.npz")
        st = json.loads((out / "report.json").read_text())
        log = st["views"]
        used = [(v["yaw"], v["pitch"]) for v in log]
    # seeable: what the orbit cameras inside the pitch band see, less what a viewer never really sees
    # (mvtex narrow_seeable: the inner shell behind a seen sheet, texels fewer than MIN_DIRS cameras see)
    acc.seeable[:] = False
    seeable, sphere = [], []
    for d in M.fibonacci_dirs(128):
        yw, pt = M.dir_to_yaw_pitch(d)
        cam = M.Camera.orbit(mesh.center, radius, yw, pt, size=256, fill=a.fill)
        sphere.append(cam)
        if lo_p <= pt <= hi_p:
            seeable.append(cam)
    acc.mark_seeable(seeable)
    seeable_info = acc.narrow_seeable(sphere, size=max(128, a.size // 2))
    anchors = [tuple(float(x) for x in s.split(":")) for s in a.anchors.split(",") if s]
    refs = {k: a.concept / f"{k}.png" for k in CONCEPT_YAW}
    sheet, sheet_src = a.sheet, "given" if a.sheet else None
    if sheet is None:   # no --sheet: one composed from the concept views, so picture 2 is never only one view
        sheet = compose_sheet([refs[k] for k in CONCEPT_YAW], out / "views" / "sheet_composed.png")
        sheet_src = "composed" if sheet else None
    stale = 0
    prior = None
    if a.prior:
        src = a.glb if a.prior == "self" else Path(a.prior)
        try:
            pimg = M.glb_image(str(src)) if src.suffix.lower() == ".glb" else Image.open(src).convert("RGB")
            prior = acc.prior_colors(np.asarray(pimg))
        except (KeyError, TypeError, IndexError, OSError):
            print("no prior texture found; unpainted surface shows the nearest painted colour", file=sys.stderr)
    concept_imgs = [Image.open(p) for p in refs.values() if p.exists()]
    use_despill = not M.palette_has_key_hue(concept_imgs)
    palette = M.concept_palette(concept_imgs)
    concept_col = clay_reference(refs)
    details = [p for region in a.detail for p in detail_plans(mesh, region)]
    detail_full = a.detail_ref or refs["front"]
    # every other detail try: the front view cut to the region as the detail camera frames it (a
    # --detail-ref is used as given: it may be a close-up already)
    detail_cut = {region: band_reference(detail_full, out / "views" / f"detail_ref_{region}.png", region,
                                         size=a.size, fill=a.fill)
                  for region in a.detail if not a.detail_ref and Path(detail_full).is_file()}
    dead = 0   # views in a row with no output from the server: these stop the loop under the floor too
    if log:  # --resume: detail passes already run are not repeated; a trailing run of rejections still counts
        done = {(v["yaw"], v["pitch"], v.get("region", "head")) for v in log if v.get("source") == "detail"}
        details = [d for d in details if (d["yaw"], d["pitch"], d["region"]) not in done]
        for v in reversed(log):
            if v.get("status") == "rejected" and v.get("source") != "nbv":
                continue    # a rejected anchor or detail pass neither counts nor ends the run
            if v.get("status") not in ("rejected", "failed: no output"):
                break
            stale += 1
        for v in reversed(log):
            if v.get("status") != "failed: no output":
                break
            dead += 1
    t_start = time.time()
    main_done = False
    stop = None
    skips = 0  # views in a row skipped with nothing unpainted
    fatal = None
    while True:
        plan = None
        if not main_done:
            # rejections in a row end the loop only once coverage is at its floor: under it, a run of
            # refused cameras (three steep views from above the model redraws as level ones) says nothing
            # about the next camera, and the view budget still bounds the run; a server that returns
            # nothing stops it either way. A part (no floor, coverage only reported) takes its --target
            # as that threshold, for this stop only
            floor_met = acc.coverage() >= (a.target if a.min_coverage is None else a.min_coverage)
            stop = ("target" if acc.coverage() >= a.target else "max_views" if acc.views >= a.max_views
                    else "rejections" if stale >= 3 and (floor_met or dead >= 3)
                    else "nothing_unpainted" if skips >= 3 else None)
            main_done = stop is not None
        while not main_done and plan is None and anchors:
            yw, pt = anchors.pop(0)
            if (yw, pt) not in used:
                plan = {"yaw": yw, "pitch": pt, "radius": radius, "target": None, "source": "anchor"}
        if not main_done and plan is None and a.no_nbv:
            main_done, stop = True, "anchors_done"
        if not main_done and plan is None:
            nb = M.next_best_view(acc, radius, a.fill, used, pitch=(lo_p, hi_p), zoom=not a.no_zoom,
                                  zoom_max_pitch=a.zoom_max_pitch, render_size=a.size,
                                  avoid=[(v["yaw"], v["pitch"]) for v in log
                                         if v.get("status") == "rejected" and v.get("source") == "nbv"])
            if nb is None or nb["gain"] < a.min_gain:
                main_done, stop = True, "no_view" if nb is None else "min_gain"
            else:
                plan = {**nb, "source": "nbv"}
        if plan is None:
            if not details:
                break
            plan = details.pop(0)
        used.append((plan["yaw"], plan["pitch"]))
        cam = make_cam(mesh, plan, a.size, a.fill)
        tex = acc.texture(fill=a.context == "fill", gutter=True, prior=prior if a.context == "fill" else None)
        first = not (acc.wsum > 0).any()
        detail = plan["source"] == "detail"
        zoomed = bool(plan.get("target"))
        unpaint = None
        if plan["source"] == "anchor" and not first and back_camera(plan["yaw"], zoomed, plan["pitch"]):
            # a back anchor repaints what only oblique cameras painted (the three-quarter views paint most
            # of the back at a low weight, often with the front's colours from the sheet): those texels
            # show as unpainted, count for the skip test and the painted share, stay out of drift, and
            # take this view's paint instead of blending with the old
            vis, cos, _, _ = acc.visibility(cam)
            unpaint = (vis & (acc.wsum > 0) & (acc.best < BACK_REPAINT_BEST)
                       & (np.clip(cos, 0, 1) ** 4 > max(a.refine, 1.0) * acc.best))
            unpaint = unpaint if unpaint.any() else None
        img, rmask, unp, base, tri, dep = M.render_context(mesh, cam, tex, acc.painted_texmask(unpaint),
                                                           "clay" if first else a.context)
        share_unp = float(unp.sum() / max(1, rmask.sum()))
        # the pixels showing the prior, which a try handed back unchanged would project as paint
        prior_px = unp if unpaint is None else prior_pixels(mesh, cam, acc, unp)
        name = f"v{len(log):02d}_y{int(plan['yaw']) % 360:03d}_p{int(round(plan['pitch'])):+03d}" + ("z" if plan.get("target") else "")
        rec = {"name": name, **{k: plan[k] for k in ("yaw", "pitch", "source")}, "zoom": bool(plan.get("target")),
               "unpainted_share": round(share_unp, 3)}
        if detail:
            rec["region"] = plan["region"]
        if unpaint is not None:
            rec["repaint_texels"] = int(unpaint.sum())
        if share_unp < M.SKIP_SHARE and not detail:
            rec["status"] = "skipped: nothing unpainted in view"
            log.append(rec)
            skips += plan["source"] == "nbv"   # an anchor seen already painted is not a re-pick
            continue
        skips = 0
        guide = out / "views" / f"{name}_guide.png"
        Image.fromarray(img).save(guide)
        k = nearest_concept(plan["yaw"])
        options = {"sheet": (sheet, f"a turnaround sheet of that {subject} (front, left, back and right views)"),
                   "nearest": (refs[k], f"the concept art of that {subject} seen from the "
                                        f"{k if k in ('front', 'back') else 'side'}")}
        if not sheet:
            options.pop("sheet")
        # the other reference is the fallback: a whole sheet can make the model paint a collage of
        # several figures, a single view can make it copy that view's facing; with the sheet the model
        # paints the front onto a back render, so a back camera starts with the back view
        order = reference_order(family(a.backend), a.ref, back_camera(plan["yaw"], zoomed, plan["pitch"]), options)
        fmt = {"subject": subject, "label": view_label(plan["yaw"], plan["pitch"], zoomed),
               "details": DETAILS[a.kind], "grey": {"clay": "plain grey clay", "flat": "flat grey", "magenta": "magenta", "fill": ""}[a.context]}
        rec["prompt_mode"] = "detail" if detail else "first" if first else "context"
        best = None
        fitted = None
        for t in range(a.detail_tries if detail else a.tries):
            if detail and family(a.backend) == "qwen":
                cut = detail_cut.get(plan["region"]) if t % 2 == 1 else None
                ref, refdesc, rname = (cut or detail_full), f"concept art of that {subject}", \
                    (f"front_{plan['region']}" if cut else "front")
                ref_paths = [ref]
            elif detail:   # p-h3: the region cut, then the cut with the whole front drawing as picture 3
                cut = detail_cut.get(plan["region"])
                if not cut:     # a --detail-ref, used as given
                    ref_paths, rname = [detail_full], "front"
                elif t % 2 == 0:
                    ref_paths, rname = [cut], f"front_{plan['region']}"
                else:
                    ref_paths, rname = [cut, detail_full], f"front_{plan['region']}+front"
            else:
                rname = next_reference(order, t, rec.get("tries"))
                ref_paths = []
                for key in rname.split("+"):
                    ref, refdesc = options[key]
                    if key == "nearest" and not zoomed:   # framed like the guide (a zoomed crop has no figure box)
                        fit_info = {}
                        fitted = fitted or fit_reference(ref, rmask, out / "views" / f"{name}_ref_nearest.png", fit_info)
                        if fit_info:
                            rec["ref_fit"] = fit_info
                        ref = fitted or ref
                    ref_paths.append(ref)
            mode = "detail" if detail else "first" if first else a.context if a.context == "fill" else "context"
            if family(a.backend) == "qwen":
                ctx_prompt = P_FILL if a.context == "fill" else P_CONTEXT
                prompt = (P_DETAIL if detail else P_FIRST if first else ctx_prompt).format(refdesc=refdesc, **fmt)
            else:
                prompt = ph3_prompt(mode, len(ref_paths), subject, fmt["label"])
            seed = a.seed + 1000 * t + len(log)
            raw = out / "views" / f"{name}_s{seed}.png"
            t0 = time.time()
            try:
                paint_view(a.backend, guide, ref_paths, prompt, raw, a.server, seed=seed, models=models,
                           upsample=a.upsample)
            except RuntimeError as e:
                rec.setdefault("errors", []).append(str(e)[-200:])
                if any(f in str(e) for f in FATAL):
                    fatal = str(e)[-400:]
                    break
                continue
            pim = Image.open(raw).convert("RGB")
            if pim.size != (cam.width, cam.height):
                pim = pim.resize((cam.width, cam.height), Image.LANCZOS)
            bg_dev = M.background_deviation(np.asarray(pim), rmask)
            warped, wm, al = M.align_painted(np.asarray(pim), rmask)
            # stay clear of places where the drawn outline disagrees with the render (a strap moved)
            near_miss = ndimage.binary_dilation(rmask ^ wm, iterations=6)
            # a try handed back as its guide (read before despill), every view after the first: over the
            # pixels showing the prior (a detail pass: the figure; a main view showing none: not read)
            fig = rmask & wm & ~near_miss
            unchanged = (None if first or not (detail or (prior_px & fig).any())
                         else unchanged_share(warped, img, fig if detail else prior_px & fig))
            if use_despill:
                warped = M.despill(warped, rmask)
            changed = np.ones_like(rmask) if (a.context == "fill" and not first) else M.painted_pixels(warped, base)
            pm = rmask & wm & (~unp | changed) & ~near_miss
            drift = 0.0 if first or detail else M.drift_share(warped, img, rmask & wm & ~unp & ~near_miss)
            filled = 1.0 if detail else float((unp & wm & changed).sum() / max(1, unp.sum()))
            cand = {"seed": seed, "ref": rname, "paint_s": round(time.time() - t0, 1), **al, "filled": round(filled, 3)}
            light = 0.0 if first else M.lighten_share(warped, img, rmask & wm & ~unp & ~near_miss)
            # over the pixels this view projects: clay the model left grey on a clay guide is neither
            # projected nor a colour it painted (it stays unpainted for the next view)
            offpal, offm = M.off_palette(warped, pm, palette)
            # the pixels this view paints for the first time (a detail pass: every pixel it repaints)
            new = pm if detail else pm & unp
            blob, _ = M.off_palette_blob(offm, new)
            cand.update({"drift": round(drift, 3), "lighten": round(light, 3), "bg_dev": round(bg_dev, 1),
                         "off_palette": round(offpal, 4), "off_blob": round(blob, 4)})
            if unchanged is not None:
                cand["unchanged"] = round(unchanged, 3)
            # a clay return: on a grey guide the model hands back grey (re-shaded, so painted_pixels counts
            # a brightness move as paint) where the concept is mostly coloured
            grey_guide = not detail and (first or a.context in ("flat", "clay"))
            clay_ret = False
            if grey_guide and concept_col:
                cand["coloured"] = round(coloured_share(warped, rmask & wm), 3)
                clay_ret = cand["coloured"] < CLAY_RETURN * concept_col.get(k, 0.0)
            fails = [g for g, bad in (("iou", al["iou_after"] < a.min_iou), ("edge", al["edge_p90"] > a.max_edge),
                                      ("filled", filled < a.min_share), ("drift", drift > a.max_drift),
                                      ("lighten", light > a.max_lighten), ("bg_dev", bg_dev > a.max_bg_dev),
                                      ("off_palette", offpal > a.max_off_palette),
                                      ("off_blob", blob > a.max_off_blob), ("clay", clay_ret),
                                      ("unchanged", unchanged is not None
                                       and unchanged > (a.max_unchanged_detail if detail else a.max_unchanged))) if bad]
            cand["fails"] = fails
            cand["ok"] = not fails
            rec.setdefault("tries", []).append({k: cand[k] for k in TRY_KEYS if k in cand})
            if offpal > OFFPAL_PICTURE:   # the colours it flagged, magenta on the view (gated or not)
                Image.fromarray(np.where(offm[..., None], M.MARK, warped)).save(raw.with_name(raw.stem + "_offpal.png"))
            key = (cand["ok"], al["iou_after"] * filled * (1.0 - offpal))
            if best is None or key > best[0]:
                best = (key, cand, warped, pm, {"band": rmask & near_miss, "outside": rmask & ~wm})
            if cand["ok"]:
                break
        if best is None:
            ok = False
            rec["status"] = "failed: no output"
        else:
            _, cand, warped, pm, why = best
            ok = cand.pop("ok")
            if not cand["fails"]:
                cand.pop("fails")
            rec.update(cand)
            Image.fromarray(warped).save(out / "views" / f"{name}_aligned.png")
        if fatal:
            log.append(rec)
            stop = "fatal"
            (out / "report.json").write_text(json.dumps({"backend": a.backend, "views": log}, indent=1))
            break
        dead = dead + 1 if best is None else 0
        if best is None:
            acc.views += 1  # a view that produced nothing counts as a rejection
            stale += 1      # whatever the camera: a server that returns nothing fails every camera
        elif ok:
            cov0 = acc.coverage()
            # closer cameras put more pixels on each texel: weight them up so they win the refine test
            vw = min(3.0, radius / plan["radius"])
            rec.update(acc.add_view(cam, warped, pm, vw, tri, dep, refine=a.refine if a.refine > 0 else None,
                                    match=not a.no_match, why=why, replace=unpaint))
            rec["status"] = "used"
            rec["coverage"] = round(acc.coverage(), 4)
            rec["gain"] = round(rec["coverage"] - cov0, 4)
            stale = 0
        else:
            rec["status"] = "rejected"
            acc.note_rejected(cam, tri, dep)
            acc.views += 1  # counts against the budget
            # only next-best views end the loop by rejections: the anchors are a fixed list, and a
            # rejected anchor leaves the next anchor and the next-best views their turn
            stale += plan["source"] == "nbv"
        log.append(rec)
        print(json.dumps(rec), flush=True)
        acc.save(out / "state.npz")
        (out / "report.json").write_text(json.dumps({"backend": a.backend, "views": log}, indent=1))

    painted_any = any(v.get("status") == "used" for v in log)
    if fatal or not painted_any:
        gated = any(v.get("status") == "rejected" for v in log)
        print(f"paint server error, run stopped: {fatal}" if fatal else
              "no view was painted: every try failed a gate (report.json, views/)" if gated else
              "no view was painted; check --server / COMFYUI_SERVER_URL and --models", file=sys.stderr)
        if not painted_any:
            return 3
    # surface no camera reached keeps the (brightness-matched) prior, else the nearest painted colour; a
    # seeable crevice no view painted takes its prior colour's painted counterpart where one is clear
    # (learn_recolour), never in a context render
    recolour = acc.learn_recolour(prior) if prior is not None else None
    tex = acc.texture(prior=prior, recolour=recolour)
    Image.fromarray(tex).save(out / "basecolor.png")
    if a.write_texture:   # the game mesh's texture file (its .blend links it): the same image
        a.write_texture.parent.mkdir(parents=True, exist_ok=True)
        Image.fromarray(tex).save(a.write_texture)
    Image.fromarray(acc.painted_mask_image()).save(out / "coverage.png")
    M.write_glb_basecolor(str(a.glb), str(out / f"{a.glb.stem}_painted.glb"), Image.fromarray(tex))
    rows, labels = [tex], [f"painted  coverage {acc.coverage():.3f}"]
    if a.compare:
        rows.insert(0, np.asarray(M.glb_image(str(a.compare))))
        labels.insert(0, "comparison texture")
    turntable(mesh, radius, a.fill, rows, labels, out / "turntable.png")
    rep = {"coverage_seeable": round(acc.coverage(), 4),
           "coverage_seeable_all": round(acc.coverage_all(), 4),
           "seeable": seeable_info,
           "coverage_screen": round(acc.screen_coverage(radius, a.fill), 4),
           "seam_delta": round(acc.seam_delta(), 2),
           "views_used": sum(v.get("status") == "used" for v in log),
           "rejected": sum(v.get("status") in ("rejected", "failed: no output") for v in log),
           "unpainted": acc.unpainted_causes(),
           "recolour": None if recolour is None else
           {"pairs": len(recolour["pairs"]),
            "texels": int(M.recolour_hits(prior[acc.seeable & (acc.wsum <= 0)], recolour).sum())},
           "stop": stop, "minutes": round((time.time() - t_start) / 60, 1), "sheet": sheet_src,
           "backend": a.backend, "edit_model": BACKENDS.get(a.backend, {}).get("model") or models.get("endpoint", a.backend), "model_files": models,
           "licence_source": licence_for(a.backend)["source"],
           "texture_written": str(a.write_texture) if a.write_texture else None,
           "settings": {k: (str(v) if isinstance(v, Path) else v) for k, v in vars(a).items()}, "views": log}
    if a.coverage_plane:   # a part: the texels on the kept side of the plane (a hand past its wrist)
        side = plane_side(acc.pos, a.coverage_plane)
        u = acc.unpainted_causes(side)
        s_all = acc.seeable_all & side
        rep["coverage_plane"] = {"plane": a.coverage_plane, "coverage_seeable": round(1.0 - u["unpainted"], 4)
                                 if u["seeable_texels"] else None,
                                 "coverage_seeable_all": round(float((s_all & (acc.wsum > 0)).sum() / s_all.sum()), 4)
                                 if s_all.any() else None, "unpainted": u}
    (out / "report.json").write_text(json.dumps(rep, indent=1))
    gdoc = gates_doc(rep, a, out, log, models)
    (out / "gates.json").write_text(json.dumps(gdoc, indent=1))
    print(json.dumps({**{k: rep[k] for k in ("coverage_seeable", "coverage_seeable_all", "coverage_screen",
                                             "seam_delta", "views_used",
                                             "rejected", "stop", "minutes")}, "gates_pass": gdoc["pass"]}))
    if not gdoc["pass"]:
        print("gates.json: paint.coverage is under its floor (" + gdoc["gates"][0]["limit"] + "); "
              "paint more views (--resume --max-views) or check the turntable", file=sys.stderr)
    return 3 if fatal else 0



def contract_sample(case: str, doc: dict) -> None:
    """Hand one selftest gates.json to tools/check-contracts.py: written to $UNITY_DEV_CONTRACT_OUT
    (else a fixed folder in the temp dir) as paint_loop__<case>.gate.json, and named on stdout as
    `selftest-output: <path>`."""
    folder = Path(os.environ.get("UNITY_DEV_CONTRACT_OUT") or Path(tempfile.gettempdir()) / "unity-dev-contract-out")
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"paint_loop__{case}.gate.json"
    path.write_text(json.dumps(doc, indent=1))
    print(f"selftest-output: {path}")


def selftest() -> int:
    """The loop offline (_selftest) with no project configuration in reach, then the backend's resolution
    through backend_config when comfyui-asset-generation is installed beside this skill."""
    saved = {k: os.environ.pop(k) for k in list(os.environ) if k.startswith("GAME_ASSETS_")}
    with tempfile.TemporaryDirectory() as td:
        os.environ["GAME_ASSETS_ROOT"] = td                  # a root without .game-assets/: zero configuration
        try:
            code = _selftest()
            extra = selftest_config(Path(td))
        finally:
            os.environ.pop("GAME_ASSETS_ROOT", None)
            os.environ.update(saved)
    print(json.dumps({"config_checks": extra, "pass": all(extra.values())}))
    return code if code else (0 if all(extra.values()) else 2)


def selftest_config(td: Path) -> dict:
    """--backend from the project's layers, a cloud backend refused before any job, the licence stamps equal
    to the stage table's, and the p-h3 default without backend_config."""
    import contextlib
    import io
    global CONFIG_DIR
    real_dir, CONFIG_DIR = CONFIG_DIR, td / "no-comfyui-asset-generation"
    try:        # comfyui-asset-generation not installed beside this skill: today's defaults and stamps
        checks = {"without_config_module": backend_config() is None and backend_choices() == ["p-h3", "qwen"]
                  and resolve_backend(None) == ("p-h3", "default") and resolve_backend("qwen") == ("qwen", "flag")
                  and licence_for("p-h3") == {"source": "p-h3-image-local",
                                              "territory": {"excludes": ["US", "EU", "UK", "KR"]}}}
    finally:
        CONFIG_DIR = real_dir
    checks.update({"default_p_h3": resolve_backend(None) == ("p-h3", "default"),
                   "flag_wins": resolve_backend("qwen") == ("qwen", "flag")})
    bc = backend_config()
    if bc is None:
        return checks
    checks["licence_parity"] = all(licence_for(b) == {"source": BACKENDS[b]["licence_source"],
                                                      "territory": BACKENDS[b]["territory"]} for b in BACKENDS) \
        and bc.local_backends(STAGE) == tuple(BACKENDS) and DEFAULT_BACKEND == bc.STAGES[STAGE]["default"]
    proj = td / "proj"
    (proj / bc.DIR).mkdir(parents=True)
    (proj / bc.DIR / "config.toml").write_text('[stages]\ntexture_repaint = "qwen"\n', encoding="utf-8")
    os.environ["GAME_ASSETS_ROOT"] = str(proj)
    try:
        checks["config_layer"] = resolve_backend(None) == ("qwen", "config.toml") \
            and resolve_backend("p-h3") == ("p-h3", "flag")
        (proj / bc.DIR / "config.toml").write_text('[pipeline]\nmode = "cloud"\n', encoding="utf-8")
        cc = bc.cloud_client()
        refused = None
        try:
            got = resolve_backend(None)
        except ValueError as e:
            got, refused = None, str(e)
        if cc is None:      # no adapter installed: a cloud backend is refused before any job
            checks["cloud_refused"] = refused is not None and "fal-qwen" in refused and "not available" in refused
        else:
            checks["cloud_mode_fal_qwen"] = got == ("fal-qwen", "mode cloud") \
                and family("fal-qwen") == "qwen" and family("fal-h3-image") == "p-h3" \
                and kind_defaults(argparse.Namespace(backend="fal-qwen", max_views=None, context=None, kind="character",
                                                     zoom_max_pitch=None, coverage_for=None, min_coverage=None)).context \
                == CONTEXT_DEFAULT["qwen"] and licence_for("fal-qwen") == {"source": "fal-qwen-image-edit-2511", "territory": None} \
                and "Cloud backend unusable" in FATAL
        key = os.environ.pop("FAL_KEY", None)
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            try:
                code = main(["x.glb", "--concept", "c", "--out", str(td / "o")])
            except SystemExit as e:
                code = e.code
        if key is not None:
            os.environ["FAL_KEY"] = key
        checks["cloud_usage_exit_1"] = code == 1 and (
            "not available" in err.getvalue() if cc is None else "FAL_KEY" in err.getvalue()) \
            and not (td / "o").exists()
        if cc is not None:  # one view painted through the adapter, on a fake fal queue
            guide, ref, out = td / "g.png", td / "r.png", td / "views" / "v_s42.png"
            guide.write_bytes(cc.tiny_png(96, 80, (128, 128, 128, 255)))
            ref.write_bytes(cc.tiny_png(40, 40))
            with cc.FakeFal() as fake:
                rep = paint_view("fal-qwen", guide, [ref], "Picture 1 is a grey clay render", out, None, seed=42,
                                 models=backend_module("fal-qwen").load_models(None))
                body = [r for r in fake.requests if r["method"] == "POST"][-1]["body"]
                try:
                    paint_view("fal-qwen", guide, [ref, ref], "p", td / "x.png")
                    two = False
                except ValueError:
                    two = True
            checks["cloud_paint_view"] = out.is_file() and Image.open(out).size == (96, 80) and two \
                and body["seed"] == 42 and body["image_size"] == {"width": 96, "height": 80} \
                and rep["record"]["params"]["endpoint"] == "fal-ai/qwen-image-edit-2511"
        (proj / bc.DIR / "config.toml").write_text('[stages]\ntexture_repaint = "sora"\n', encoding="utf-8")
        try:
            resolve_backend(None)
            checks["invalid_refused"] = False
        except ValueError as e:
            checks["invalid_refused"] = "texture_repaint" in str(e)
    finally:
        os.environ["GAME_ASSETS_ROOT"] = str(td)
    return checks


def selftest_cloud_run(td, glb, concept, sheet, fake_paint, calls) -> dict:
    """The cube painted with --backend fal-qwen on a fake fal queue whose edit is the fake painter: qwen's prompts
    and one reference, the record's endpoint, its licence source and null territory, gates.json handed to check-contracts."""
    import contextlib
    import io
    bc = backend_config()
    cc = bc.cloud_client() if bc else None
    if cc is None:
        return {}

    def edit(body, put):
        with tempfile.TemporaryDirectory() as hd:
            names = []
            for i, uri in enumerate(body["image_urls"]):
                names.append(Path(hd) / f"in{i}.png")
                names[-1].write_bytes(cc.FakeFal.decode(uri))
            fake_paint(names[0], names[1:], body["prompt"], Path(hd) / "o.png", _backend="fal-qwen")
            return {"images": [{"url": put(f"e{len(calls)}.png", (Path(hd) / "o.png").read_bytes())}],
                    "seed": body["seed"]}
    n0, out = len(calls), td / "out_fal"
    with cc.FakeFal() as fake:
        fake.custom = {"fal-ai/qwen-image-edit-2511": edit}
        with contextlib.redirect_stdout(io.StringIO()):
            code = main([str(glb), "--backend", "fal-qwen", "--concept", str(concept), "--sheet", str(sheet),
                         "--out", str(out), "--kind", "object", "--subject", "parcel bag", "--anchors", "0:0",
                         "--max-views", "1", "--no-zoom", "--size", "128", "--res", "128"])
        posts = [r for r in fake.requests if r["method"] == "POST"]
    fal = calls[n0:]
    rep = json.loads((out / "report.json").read_text()) if (out / "report.json").is_file() else {}
    gd = json.loads((out / "gates.json").read_text()) if (out / "gates.json").is_file() else {}
    if gd:
        contract_sample("cube_fal_qwen", gd)
    return {
        "cloud_fal_qwen_run": code in (0, 2) and len(fal) == len(posts) > 0 and all(len(c["refs"]) == 1 for c in fal)
        and all("<Picture" not in c["prompt"] and c["prompt"].startswith("Picture 1") for c in fal)
        and all(p["path"] == "/fal-ai/qwen-image-edit-2511" and p["body"]["image_size"] == {"width": 128, "height": 128}
                for p in posts),
        "cloud_fal_qwen_record": rep.get("backend") == "fal-qwen" and rep.get("licence_source") == "fal-qwen-image-edit-2511"
        and rep.get("edit_model") == "fal-ai/qwen-image-edit-2511" and rep.get("settings", {}).get("context") == "fill"
        and gd.get("record", {}).get("licence") == {"source": "fal-qwen-image-edit-2511", "territory": None}
        and gd["record"]["params"]["models"] == {"endpoint": "fal-ai/qwen-image-edit-2511"}
        and "127.0.0.1" not in json.dumps([rep, gd]) and "data:" not in json.dumps([rep, gd]),
    }


def _selftest() -> int:
    """Run the whole loop on a textured cube with a fake painter that colours the guide."""
    import tempfile
    t0 = time.time()
    real_paint, real_ph3 = Q.paint, P.paint
    calls = []

    tint = [np.array([180.0, 90.0, 40.0])]   # the parcel's orange; a navy painter is off the palette
    schedule = []                             # per-call tints that override tint[0] while they last

    def fake_paint(guide, ref, prompt, out_png, server=None, seed=42, models=None, _backend="qwen", **kw):
        # a model that paints the view in one colour shaded by the guide, background stays key
        g = np.asarray(Image.open(guide).convert("RGB")).astype(np.float64)
        fg = M.key_mask(g.astype(np.uint8))
        o = g.copy()
        col = schedule.pop(0) if schedule else tint[0]
        patch, clay = None, False
        refs = list(ref) if isinstance(ref, (list, tuple)) else [ref]
        calls.append({"ref": "+".join(Path(r).name for r in refs), "refs": [Path(r).name for r in refs],
                      "prompt": prompt, "models": models, "backend": _backend, "upsample": kw.get("upsample", False)})
        if isinstance(col, str):    # "noop": the guide handed back as it came
            Path(out_png).parent.mkdir(parents=True, exist_ok=True)
            Image.open(guide).convert("RGB").save(out_png)
            return {}
        if isinstance(col, dict) and "keep" in col:   # {"keep": f}: the figure's top share f handed back,
            ys_ = np.nonzero(fg)[0]                   # the rest repainted darker (a close-up repaint)
            sel = fg & (np.arange(g.shape[0])[:, None] > np.quantile(ys_, col["keep"]))
            o[sel] = g[sel] * 0.6
            Path(out_png).parent.mkdir(parents=True, exist_ok=True)
            Image.fromarray(o.astype(np.uint8)).save(out_png)
            return {}
        if isinstance(col, dict):   # {"tint", "patch": "blob" | "specks"}: navy drawn on part of the figure;
            col, patch, clay = col["tint"], col.get("patch"), col.get("clay", False)   # "clay": left half as given
        col, cut = col if isinstance(col, tuple) else (col, 0)   # (tint, px): the figure drawn px narrower
        o[fg] = np.clip(col * np.clip(g[fg].mean(1, keepdims=True) / 150.0, 0.7, 1.2), 0, 255)
        if clay == "shade":   # a clay return: the guide handed back grey, darkened
            o[fg] = g[fg] * 0.6
        elif clay:
            xs_ = np.nonzero(fg.any(0))[0]
            half = np.zeros_like(fg)
            half[:, :(xs_.min() + xs_.max()) // 2] = True
            o[fg & half] = g[fg & half]
        if patch:
            ys, xs = np.nonzero(fg)
            y0, x0, hh, ww = ys.min(), xs.min(), ys.max() - ys.min(), xs.max() - xs.min()
            pm_ = np.zeros_like(fg)
            if patch == "blob":    # one navy block, a fifth of the figure's box
                pm_[y0 + hh // 4:y0 + hh // 4 + hh * 4 // 10, x0 + ww // 4:x0 + ww // 4 + ww // 2] = True
            elif patch == "band":  # one navy band across, a tenth of the figure's height
                pm_[y0 + hh // 2:y0 + hh // 2 + hh // 10, x0:x0 + ww + 1] = True
            else:                  # navy specks 5 px square, 12 px apart
                for yy_ in range(y0 + 4, y0 + hh - 4, 12):
                    for xx_ in range(x0 + 4, x0 + ww - 4, 12):
                        pm_[yy_:yy_ + 5, xx_:xx_ + 5] = True
            o[pm_ & fg] = (30, 34, 90)
        o[:, :cut] = M.KEY
        Path(out_png).parent.mkdir(parents=True, exist_ok=True)
        Image.fromarray(o.astype(np.uint8)).save(out_png)
        return {}

    def fake_ph3(guide, refs, prompt, out_png, server=None, seed=42, models=None, **kw):
        assert isinstance(refs, list) and 1 <= len(refs) <= 2, refs
        return fake_paint(guide, refs, prompt, out_png, server, seed, models, _backend="p-h3", **kw)

    checks = {}
    try:
        Q.paint, P.paint = fake_paint, fake_ph3
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            mesh = M.cube_mesh()
            yy, xx = np.mgrid[0:256, 0:256]
            dull = np.stack([90 + (xx % 64), 80 + (yy % 48), np.full_like(xx, 70)], -1).astype(np.uint8)
            glb = td / "parcel.glb"
            M.write_glb(mesh, Image.fromarray(dull), glb)
            concept = td / "concept"
            concept.mkdir()
            for k in CONCEPT_YAW:
                im = np.zeros((128, 128, 3), np.uint8)
                im[24:104, 32:96] = (np.array([180, 90, 40]) * np.linspace(0.6, 1.25, 80)[:, None, None]).clip(0, 255)
                Image.fromarray(im).save(concept / f"{k}.png")
            sheet = td / "sheet.png"
            Image.fromarray(np.concatenate([np.asarray(Image.open(concept / f"{k}.png"))
                                            for k in ("front", "left", "back", "right")], 1)).save(sheet)
            out = td / "out"
            code = main([str(glb), "--backend", "qwen", "--concept", str(concept), "--sheet", str(sheet), "--out", str(out),
                         "--kind", "object", "--subject", "parcel bag", "--anchors", "0:0,90:0",
                         "--max-views", "5", "--size", "256", "--res", "256", "--detail", "head",
                         "--models", '{"unet": "custom_unet.safetensors"}'])
            checks["exit_0"] = code == 0
            rep = json.loads((out / "report.json").read_text())
            used = [v for v in rep["views"] if v.get("status") == "used"]
            covs = [v["coverage"] for v in used if "coverage" in v]
            checks["report_keys"] = all(k in rep for k in ("coverage_seeable", "coverage_screen", "seam_delta",
                                                           "views_used", "rejected", "stop", "views"))
            checks["coverage_screen"] = 0.0 < rep["coverage_screen"] <= 1.0
            ch = kind_defaults(build_parser().parse_args(["x.glb", "--concept", "c", "--out", "o"]))
            ob = kind_defaults(build_parser().parse_args(["x.glb", "--concept", "c", "--out", "o", "--kind", "object"]))
            pt = kind_defaults(build_parser().parse_args(["x.glb", "--concept", "c", "--out", "o",
                                                          "--coverage-for", "part"]))
            checks["kind_defaults"] = (ch.max_views == 20 and ch.zoom_max_pitch is None
                                       and ob.max_views == 16 and ob.zoom_max_pitch == 30.0
                                       and (ch.coverage_for, ch.min_coverage) == ("character", 0.85)
                                       and (ob.coverage_for, ob.min_coverage) == ("prop", 0.75)
                                       and (pt.coverage_for, pt.min_coverage) == ("part", None))
            # gates.json: gate/1 beside report.json, the coverage floor with its margin, the rest reported
            gd = json.loads((out / "gates.json").read_text())
            gg = {g["name"]: g for g in gd["gates"]}
            cg = gg["paint.coverage"]
            checks["gates_json"] = (gd["schema"] == "gate/1" and "ok" not in gd and isinstance(gd["pass"], bool)
                                    and list(gg) == ["paint.coverage", "paint.seam_delta", "paint.views_refused"]
                                    and all("ok" not in g and isinstance(g["pass"], bool) for g in gd["gates"])
                                    and cg["value"] == rep["coverage_seeable"] and cg["limit"] == ">= 0.75"
                                    and cg["pass"] == (rep["coverage_seeable"] >= 0.75)
                                    and isinstance(cg.get("margin"), float) and (cg["margin"] >= 0) == cg["pass"]
                                    and gd["pass"] == cg["pass"]
                                    and all(gg[n]["report_only"] is True and gg[n]["pass"] is True
                                            and gg[n]["limit"] is None and "margin" not in gg[n]
                                            for n in ("paint.seam_delta", "paint.views_refused"))
                                    and gg["paint.seam_delta"]["value"] == rep["seam_delta"]
                                    and gg["paint.views_refused"]["value"] == rep["rejected"])
            gr = gd["record"]
            checks["gates_record"] = (gd["path"] == str((out / "parcel_painted.glb").resolve())
                                      and gr["files"][0]["path"] == gd["path"]
                                      and gr["tool"] == {"skill": "mesh-texture-paint", "script": "paint_loop.py"}
                                      and gr["inputs"][0]["path"] == str(glb.resolve())
                                      and len(gr["inputs"]) == 6 and gr["params"]["coverage_for"] == "prop"
                                      and gr["params"]["models"]["unet"] == "custom_unet.safetensors"
                                      and gr["params"]["seeds"] == [v["seed"] for v in used]
                                      and gr["verdict"] == ("green" if gd["pass"] else "failed"))
            contract_sample("cube_prop", gd)
            checks["coverage_rises"] = (len(covs) >= 3 and covs[-1] > covs[0]
                                        and all(b >= a - 1e-9 for a, b in zip(covs, covs[1:])))
            checks["nbv_and_detail_ran"] = ({"anchor", "nbv", "detail"}
                                            <= {v["source"] for v in rep["views"]})
            checks["no_ok_key"] = all("ok" not in v for v in rep["views"])
            painted = out / "parcel_painted.glb"
            pm = M.load_glb(painted)
            new = np.asarray(M.glb_image(painted))
            checks["painted_glb"] = (np.allclose(pm.v, mesh.v) and (pm.f == mesh.f).all()
                                     and float(np.abs(new.astype(int) - dull.astype(int)).mean()) > 5)
            checks["outputs"] = all((out / n).exists() for n in ("basecolor.png", "coverage.png",
                                                                 "turntable.png", "state.npz"))
            checks["prompts"] = (len(calls) > 0 and all(c["models"]["unet"] == "custom_unet.safetensors" for c in calls)
                                 and all("Draw only this one parcel bag" in c["prompt"]
                                         for c in calls if "close-up" not in c["prompt"]))
            import contextlib
            import io
            # every case from here to the P-H3 block runs --backend qwen, its context fill: the 0.51 path with
            # the unchanged gate added (--max-unchanged 1 and --max-unchanged-detail 1 turn it off)
            base = [str(glb), "--backend", "qwen", "--concept", str(concept), "--sheet", str(sheet), "--kind", "object",
                    "--subject", "parcel bag", "--size", "256", "--res", "256"]
            # --resume with a larger budget does not repeat the detail passes
            n0 = len(calls)
            main(base + ["--out", str(out), "--anchors", "0:0,90:0", "--max-views", "7", "--detail", "head",
                         "--resume"])
            rep2 = json.loads((out / "report.json").read_text())
            checks["resume_no_repeat_detail"] = (sum(v["source"] == "detail" for v in rep2["views"]) == 3
                                                 and len(rep2["views"]) >= len(rep["views"])
                                                 and not any("close-up" in c["prompt"] and "front" == c["ref"][:5]
                                                             for c in calls[n0:]))
            # an unzoomed next-best-view camera is not labelled or named as a close-up
            n0 = len(calls)
            main(base + ["--out", str(td / "nz"), "--anchors", "0:0", "--max-views", "3", "--no-zoom",
                         "--coverage-for", "part", "--coverage-plane", "0", "0", "0", "0", "1", "0"])
            nz = [v for v in json.loads((td / "nz" / "report.json").read_text())["views"] if v["source"] == "nbv"]
            checks["no_zoom_label"] = (len(nz) > 0 and not any(v["zoom"] or v["name"].endswith("z") for v in nz)
                                       and not any("close-up" in c["prompt"] for c in calls[n0:]))
            # a part's coverage is reported, never failed
            pg = json.loads((td / "nz" / "gates.json").read_text())
            checks["part_coverage_reported"] = (pg["pass"] is True and pg["gates"][0]["report_only"] is True
                                                and pg["gates"][0]["limit"] is None and "margin" not in pg["gates"][0])
            contract_sample("part_reported", pg)
            # the unpainted texels by cause add up to 1 - coverage; a plane keeps the lower half only
            nzr = json.loads((td / "nz" / "report.json").read_text())
            up, cp = nzr["unpainted"], nzr.get("coverage_plane") or {}
            checks["unpainted_causes"] = (
                set(up["causes"]) == set(M.CAUSES) and abs(sum(up["causes"].values()) - up["unpainted"]) < 2e-3
                and abs(up["unpainted"] - (1 - nzr["coverage_seeable"])) < 2e-3
                and abs(sum(rep["unpainted"]["causes"].values()) - rep["unpainted"]["unpainted"]) < 2e-3
                and cp.get("plane") == [0, 0, 0, 0, 1, 0]
                and 0 < cp["unpainted"]["seeable_texels"] < up["seeable_texels"]
                and cp["coverage_seeable"] == round(1 - cp["unpainted"]["unpainted"], 4))
            # a painter that paints the parcel navy: every view is off the palette and rejected
            tint[0] = np.array([30.0, 34.0, 90.0])
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                code = main(base + ["--out", str(td / "navy"), "--anchors", "0:0", "--no-nbv", "--tries", "2",
                                    "--seed", "7", "--max-off-palette", "0.03"])
            nv = json.loads((td / "navy" / "report.json").read_text())["views"]
            checks["off_palette_rejects"] = (code == 3 and "every try failed a gate" in err.getvalue()
                                             and len(nv) == 1 and nv[0]["status"] == "rejected"
                                             and nv[0]["off_palette"] > 0.5 and nv[0]["seed"] in (7, 1007)
                                             and any((td / "navy" / "views").glob("*_offpal.png")))
            # without --max-off-palette the share is measured and reported, never a rejection (the blob
            # gate off here); by default a navy figure is one off-palette blob and is refused
            with contextlib.redirect_stderr(io.StringIO()):
                code_d = main(base + ["--out", str(td / "navy_d"), "--anchors", "0:0", "--no-nbv", "--tries", "1",
                                      "--max-off-blob", "1"])
                code_b = main(base + ["--out", str(td / "navy_b"), "--anchors", "0:0", "--no-nbv", "--tries", "1",
                                      "--size", "128", "--res", "128"])
            nd = json.loads((td / "navy_d" / "report.json").read_text())["views"]
            nb_ = json.loads((td / "navy_b" / "report.json").read_text())["views"]
            checks["off_palette_default_reports_only"] = (code_d == 0 and len(nd) == 1 and nd[0]["status"] == "used"
                                                          and nd[0]["off_palette"] > 0.5
                                                          and any((td / "navy_d" / "views").glob("*_offpal.png")))
            checks["off_blob_default_refuses"] = (code_b == 3 and nb_[0]["status"] == "rejected"
                                                  and nb_[0]["fails"] == ["off_blob"] and nb_[0]["off_blob"] > 0.5)
            tint[0] = np.array([180.0, 90.0, 40.0])
            # three anchors in a row rejected (navy, gated) no longer end the run: the next-best views
            # still paint; each rejected anchor names its failed gate in its tries
            orange, navy = np.array([180.0, 90.0, 40.0]), np.array([30.0, 34.0, 90.0])
            schedule[:] = [orange, navy, navy, navy]
            with contextlib.redirect_stderr(io.StringIO()):
                code_a = main(base + ["--out", str(td / "anch"), "--anchors", "0:0,90:0,180:0,270:0", "--tries", "1",
                                      "--max-views", "6", "--no-zoom", "--max-off-palette", "0.03"])
            schedule.clear()
            ra = json.loads((td / "anch" / "report.json").read_text())
            rej = [v for v in ra["views"] if v.get("status") == "rejected" and v["source"] == "anchor"]
            checks["anchor_rejections_do_not_stop"] = (
                code_a == 0 and ra["stop"] != "rejections" and len(rej) == 3
                and all(v["source"] == "anchor" and v["fails"] == ["off_palette", "off_blob"] and len(v["tries"]) == 1
                        and v["tries"][0]["fails"] == ["off_palette", "off_blob"] for v in rej)
                and any(v["source"] == "nbv" and v.get("status") == "used" for v in ra["views"])
                and all("fails" not in v and v["tries"][-1]["fails"] == [] for v in ra["views"] if v.get("status") == "used"))
            # under the coverage floor three next-best views refused in a row do not end the run (the view
            # budget does); with the floor met they do; a part (no floor) under its --target is under it
            schedule[:] = [orange]
            tint[0] = navy
            with contextlib.redirect_stderr(io.StringIO()):
                code_u = main(base + ["--out", str(td / "under"), "--anchors", "0:0", "--tries", "1", "--no-zoom",
                                      "--max-views", "5", "--max-off-palette", "0.03"])
                schedule[:] = [orange]
                code_m = main(base + ["--out", str(td / "met"), "--anchors", "0:0", "--tries", "1", "--no-zoom",
                                      "--max-views", "5", "--max-off-palette", "0.03", "--min-coverage", "0.01"])
                schedule[:] = [orange]
                code_p = main(base + ["--out", str(td / "part"), "--anchors", "0:0", "--tries", "1", "--no-zoom",
                                      "--max-views", "5", "--max-off-palette", "0.03", "--coverage-for", "part"])
            schedule.clear()
            tint[0] = orange
            ru = json.loads((td / "under" / "report.json").read_text())
            rm_ = json.loads((td / "met" / "report.json").read_text())
            rp = json.loads((td / "part" / "report.json").read_text())
            nrej = lambda r: sum(v.get("status") == "rejected" and v["source"] == "nbv" for v in r["views"])
            checks["rejections_stop_only_at_floor"] = (
                code_u == 0 and ru["stop"] != "rejections" and nrej(ru) > 3
                and code_m == 0 and rm_["stop"] == "rejections" and nrej(rm_) == 3
                and code_p == 0 and rp["stop"] != "rejections" and nrej(rp) > 3,
                {"under": [ru["stop"], nrej(ru)], "met": [rm_["stop"], nrej(rm_)], "part": [rp["stop"], nrej(rp)]})
            # a clay first view the model paints only in part: the grey it left is neither projected nor
            # off the palette (the concept has no grey), so the view is used; the painted half lands
            schedule[:] = [{"tint": orange, "clay": True}]
            with contextlib.redirect_stderr(io.StringIO()):
                code_g = main(base + ["--out", str(td / "clay"), "--anchors", "0:0", "--no-nbv", "--tries", "1",
                                      "--max-off-palette", "0.03", "--size", "128", "--res", "128"])
            schedule.clear()
            vg = json.loads((td / "clay" / "report.json").read_text())["views"][0]
            # the guide handed back as darker grey (counted as painted by its brightness) is a clay return
            schedule[:] = [{"tint": orange, "clay": "shade"}]
            with contextlib.redirect_stderr(io.StringIO()):
                code_cr = main(base + ["--out", str(td / "clayret"), "--anchors", "0:0", "--no-nbv", "--tries", "1",
                                       "--max-off-blob", "1", "--size", "128", "--res", "128"])
            schedule.clear()
            vr = json.loads((td / "clayret" / "report.json").read_text())["views"][0]
            checks["clay_left_grey_not_off_palette"] = (code_g == 0 and vg["status"] == "used"
                                                        and vg["off_palette"] <= 0.03 and vg["off_blob"] <= 0.03
                                                        and 0.3 <= vg["filled"] < 0.9 and vg["coloured"] >= 0.25
                                                        and code_cr == 3 and vr["status"] == "rejected"
                                                        and vr["fails"] == ["clay"] and vr["coloured"] < 0.05,
                                                        {**{k: vg.get(k) for k in ("off_palette", "off_blob", "filled",
                                                                                  "coloured")},
                                                         "returned": [vr.get("coloured"), vr.get("fails")]})
            # a character with a dark back under --context flat: every view is a grey guide, and the back
            # view painted as its dark drawing (one navy band) has little colour; it is no clay return, held
            # to the back drawing's own share; the same view handed back grey still is one (the grey is off the
            # palette too, so off_blob refuses it beside clay)
            dark = td / "dark"
            dark.mkdir()
            for k in CONCEPT_YAW:
                im = np.asarray(Image.open(concept / f"{k}.png")).copy()
                if k == "back":
                    im[24:104, 32:96] = (np.array([46, 44, 50]) * np.linspace(0.8, 1.2, 80)[:, None, None]).clip(0, 255)
                    im[64:72, 32:96] = (30, 34, 90)
                Image.fromarray(im).save(dark / f"{k}.png")
            dk = np.array([46.0, 44.0, 50.0])
            vds = {}
            for tag, back in (("darkback", {"tint": dk, "patch": "band"}), ("darkgrey", {"tint": dk, "clay": "shade"})):
                schedule[:] = [orange, back]
                with contextlib.redirect_stderr(io.StringIO()):
                    code_d = main([str(glb), "--backend", "qwen", "--concept", str(dark), "--kind", "object", "--subject", "parcel bag",
                                   "--size", "256", "--res", "256", "--out", str(td / tag), "--anchors",
                                   "0:0,180:0", "--no-nbv", "--tries", "1", "--context", "flat"])
                schedule.clear()
                vds[tag] = (code_d, {v["yaw"]: v for v in json.loads((td / tag / "report.json").read_text())["views"]})
            bk = {t: (c, v.get(180, {})) for t, (c, v) in vds.items()}
            checks["clay_dark_back_used"] = (
                bk["darkback"][0] == 0 and bk["darkback"][1].get("status") == "used"
                and 0.05 < bk["darkback"][1]["tries"][0]["coloured"] < CLAY_RETURN * 0.7
                and bk["darkgrey"][1].get("status") == "rejected" and "clay" in bk["darkgrey"][1]["tries"][0]["fails"],
                {t: [c, v.get("status"), v.get("tries", [{}])[0].get("coloured"), v.get("tries", [{}])[0].get("fails")]
                 for t, (c, v) in bk.items()})
            # a sheet try that failed another gate retries with the sheet; one that failed the outline (the
            # figure drawn 60 px narrower) retries with the nearest view framed like the guide; a failed head
            # detail try retries with the front drawing cut to the head
            n0 = len(calls)
            schedule[:] = [orange, navy, (orange, 60), orange, navy, orange]
            with contextlib.redirect_stderr(io.StringIO()):
                code_f = main(base + ["--out", str(td / "fit"), "--anchors", "0:0,90:0", "--no-nbv", "--tries", "3",
                                      "--detail", "head", "--detail-tries", "2", "--max-off-palette", "0.03"])
            schedule.clear()
            rf = {v["name"]: v for v in json.loads((td / "fit" / "report.json").read_text())["views"]}
            seq = [(c["ref"], "close-up" in c["prompt"]) for c in calls[n0:n0 + 6]]
            v1 = rf["v01_y090_p+00"]
            checks["fallback_references"] = (
                code_f == 0 and seq == [("sheet.png", False), ("sheet.png", False), ("sheet.png", False),
                                        ("v01_y090_p+00_ref_nearest.png", False), ("front.png", True),
                                        ("detail_ref_head.png", True)]
                and [t["ref"] for t in v1["tries"]] == ["sheet", "sheet", "nearest"]
                and v1["tries"][0]["fails"] == ["off_palette", "off_blob"] and "iou" in v1["tries"][1]["fails"]
                and v1["ref"] == "nearest" and v1["status"] == "used"
                and [t["ref"] for t in rf["v02_y000_p+05z"]["tries"]] == ["front", "front_head"]
                and rf["v02_y000_p+05z"]["status"] == "used" and rf["v02_y000_p+05z"]["ref"] == "front_head"
                and next_reference(["nearest", "sheet"], 1, [{"ref": "nearest", "fails": ["drift"]}]) == "nearest"
                and next_reference(["nearest", "sheet"], 1, [{"ref": "nearest", "fails": ["iou"]}]) == "sheet"
                and back_camera(180, False) and back_camera(144, False) and back_camera(-160, False)
                and not back_camera(135, False) and not back_camera(225, False) and not back_camera(180, True)
                and back_camera(170, False, -10) and not back_camera(144, False, -37)
                and not back_camera(198, False, 48)
                and next_reference(["nearest"], 2, None) == "nearest")
            # no --sheet: a sheet composed from the concept views is picture 2 first, never one view alone
            n0 = len(calls)
            with contextlib.redirect_stderr(io.StringIO()):
                code_c = main([b for i, b in enumerate(base) if b != "--sheet" and base[i - 1] != "--sheet"]
                              + ["--out", str(td / "comp"), "--anchors", "0:0", "--no-nbv", "--tries", "1"])
            rc = json.loads((td / "comp" / "report.json").read_text())
            comp = td / "comp" / "views" / "sheet_composed.png"
            cw, ch = Image.open(comp).size if comp.exists() else (0, 0)
            checks["composed_sheet"] = (code_c == 0 and rc["sheet"] == "composed" and rep["sheet"] == "given"
                                        and rc["views"][0]["ref"] == "sheet" and cw > 3 * ch
                                        and calls[n0]["ref"] == "sheet_composed.png"
                                        and "turnaround sheet" in calls[n0]["prompt"])
            # a camera seen from behind starts with the back view framed like the guide, not the sheet
            n0 = len(calls)
            with contextlib.redirect_stderr(io.StringIO()):
                code_b = main(base + ["--out", str(td / "back"), "--anchors", "180:0", "--no-nbv", "--tries", "1"])
            rb = json.loads((td / "back" / "report.json").read_text())
            checks["back_view_first"] = (code_b == 0 and rb["views"][0]["ref"] == "nearest"
                                         and calls[n0]["ref"] == "v00_y180_p+00_ref_nearest.png"
                                         and "seen from the back" in calls[n0]["prompt"])
            # one navy block on an orange parcel is refused by the blob gate (the share gate off); the same
            # colour in specks scattered over the figure is reported and used
            schedule[:] = [{"tint": orange, "patch": "blob"}, {"tint": orange, "patch": "blob"}]
            with contextlib.redirect_stderr(io.StringIO()):
                code_k = main(base + ["--out", str(td / "blob"), "--anchors", "0:0", "--no-nbv", "--tries", "2",
                                      "--size", "128", "--res", "128"])
            schedule[:] = [{"tint": orange, "patch": "specks"}]
            with contextlib.redirect_stderr(io.StringIO()):
                code_s = main(base + ["--out", str(td / "specks"), "--anchors", "0:0", "--no-nbv", "--tries", "1",
                                      "--size", "128", "--res", "128"])
            schedule.clear()
            vk = json.loads((td / "blob" / "report.json").read_text())["views"][0]
            vs = json.loads((td / "specks" / "report.json").read_text())["views"][0]
            checks["off_blob_gate"] = (code_k == 3 and vk["status"] == "rejected"
                                       and all(t["fails"] == ["off_blob"] and t["off_blob"] > 0.1 for t in vk["tries"])
                                       and code_s == 0 and vs["status"] == "used" and vs["off_palette"] > 0.03
                                       and vs["off_blob"] < 0.01, {"blob": vk["tries"][0]["off_blob"],
                                                                   "specks": [vs["off_palette"], vs["off_blob"]]})
            # a back anchor after the back three-quarters: what they painted obliquely shows as unpainted,
            # so the back is painted (not skipped) and replaces that paint
            with contextlib.redirect_stderr(io.StringIO()):
                code_r = main(base + ["--out", str(td / "rb"), "--anchors", "0:0,135:0,225:0,180:0", "--no-nbv",
                                      "--tries", "1", "--size", "128", "--res", "128"])
            rr = json.loads((td / "rb" / "report.json").read_text())
            vb = [v for v in rr["views"] if v["yaw"] == 180.0][0]
            checks["back_anchor_repaints"] = (code_r == 0 and vb["status"] == "used" and vb["repaint_texels"] > 0
                                              and vb["unpainted_share"] >= M.SKIP_SHARE and vb["replaced"] > 0
                                              and all("repaint_texels" not in v for v in rr["views"] if v["yaw"] != 180.0),
                                              {k: vb.get(k) for k in ("unpainted_share", "repaint_texels", "replaced")})
            # head and feet detail passes: three each, the feet with the front cut to its bottom band;
            # the report carries both coverage counts and the seeable rule's numbers
            n0 = len(calls)
            with contextlib.redirect_stderr(io.StringIO()):
                code_h = main(base + ["--out", str(td / "feet"), "--anchors", "0:0,90:0,270:0,180:0", "--no-nbv",
                                      "--tries", "1", "--detail", "head,feet", "--detail-tries", "2",
                                      "--size", "128", "--res", "128"])
            rh = json.loads((td / "feet" / "report.json").read_text())
            det = [v for v in rh["views"] if v["source"] == "detail"]
            feet_refs = {c["ref"] for c in calls[n0:] if "close-up" in c["prompt"]}
            checks["detail_feet"] = (code_h == 0 and [v["region"] for v in det] == ["head"] * 3 + ["feet"] * 3
                                     and [v["pitch"] for v in det] == [5.0] * 3 + [15.0] * 3
                                     and (td / "feet" / "views" / "detail_ref_feet.png").is_file()
                                     and "front.png" in feet_refs
                                     and detail_arg("head, feet") == ["head", "feet"] and detail_arg("") == [])
            sx = rh.get("seeable") or {}
            checks["report_seeable"] = (isinstance(rh.get("coverage_seeable_all"), float)
                                        and set(sx.get("left_out", {})) == {"inner_shell", "few_dirs"}
                                        and sx["seeable_texels"] <= sx["seeable_texels_all"]
                                        and set(rh.get("recolour") or {}) == {"pairs", "texels"})
            # a GLB without a base-colour texture paints and gets one; a GLB that cannot be written is exit 1
            bare = td / "bare.glb"
            M.edit_glb_json(glb, lambda js: js["materials"][0]["pbrMetallicRoughness"].pop("baseColorTexture"), bare)
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                code = main([str(bare)] + base[1:] + ["--out", str(td / "bare"), "--anchors", "0:0,90:0",
                                                      "--no-nbv", "--min-coverage", "0.999"])
            checks["textureless_glb"] = bool(code == 0 and np.asarray(M.glb_image(td / "bare" / "bare_painted.glb")).std() > 0)
            # two anchors cannot reach a 0.999 floor: gates.json fails with a negative margin, the exit stays 0
            bg = json.loads((td / "bare" / "gates.json").read_text())
            checks["coverage_floor_fails"] = (code == 0 and bg["pass"] is False and bg["gates"][0]["pass"] is False
                                              and bg["gates"][0]["limit"] == ">= 0.999" and bg["gates"][0]["margin"] < 0
                                              and bg["record"]["verdict"] == "failed"
                                              and "paint.coverage is under its floor" in err.getvalue())
            contract_sample("coverage_under_floor", bg)
            checks["stop_reason"] = (rep["stop"] == "max_views"
                                     and json.loads((td / "bare" / "report.json").read_text())["stop"] == "anchors_done")
            junk = td / "junk.glb"
            junk.write_bytes(b"glTF" + b"\0" * 40)
            try:
                with contextlib.redirect_stderr(io.StringIO()):
                    main([str(junk)] + base[1:] + ["--out", str(td / "junk")])
                checks["bad_glb_exit_1"] = False
            except SystemExit as e:
                checks["bad_glb_exit_1"] = e.code == 1 and not (td / "junk").exists()
            try:   # --upsample is P-H3's: with qwen a usage error before any paint job
                with contextlib.redirect_stderr(io.StringIO()):
                    main(base + ["--out", str(td / "upq"), "--upsample"])
                checks["upsample_qwen_exit_1"] = False
            except SystemExit as e:
                checks["upsample_qwen_exit_1"] = e.code == 1 and not (td / "upq" / "views").exists()
            # a painter that never returns: the loop stops after 3 failed views (exit 3); a connection error stops at once
            for tag, msg, limit in (("fail_stops", "paint job failed (exit 1): model missing", 9),
                                    ("unreachable_stops", "Cannot reach the configured ComfyUI server: refused", 1)):
                def broken(*_a, _m=msg, **_k):
                    calls.append({"ref": "", "refs": [], "prompt": "", "models": None, "backend": "", "upsample": False})
                    raise RuntimeError(_m)
                Q.paint = P.paint = broken
                n0 = len(calls)
                (td / tag).mkdir()          # an earlier run's green gates.json must not outlive this one
                (td / tag / "gates.json").write_text(json.dumps({"schema": "gate/1", "pass": True, "gates": []}))
                with contextlib.redirect_stderr(io.StringIO()):
                    code = main(base + ["--out", str(td / tag), "--max-views", "16"])
                checks[tag] = (code == 3 and 0 < len(calls) - n0 <= limit
                               and not (td / tag / "parcel_painted.glb").exists()
                               and not (td / tag / "gates.json").exists())
            Q.paint, P.paint = fake_paint, fake_ph3
            # the qwen runs above: one reference per call, the long "Picture 1 is" prompts, Qwen's files and
            # licence source in report.json and gates.json
            qc = [c for c in calls if c["backend"] == "qwen" and c["prompt"]]
            checks["qwen_path"] = (len(qc) > 20 and all(len(c["refs"]) == 1 for c in qc)
                                   and all(c["prompt"].startswith("Picture 1 is ") and "<Picture" not in c["prompt"]
                                           for c in qc)
                                   and not any(c["backend"] == "p-h3" for c in calls)
                                   and (rep["backend"], rep["edit_model"], rep["licence_source"])
                                   == ("qwen", "Qwen-Image-Edit-2511", "qwen-image-edit-2511")
                                   and rep["model_files"] == {**Q.MODELS, "unet": "custom_unet.safetensors"}
                                   and gd["record"]["licence"] == {"source": "qwen-image-edit-2511", "territory": "worldwide"}
                                   and gd["record"]["params"]["backend"] == "qwen")
            # P-H3, the default backend: short tagged prompts, the sheet first, the fitted nearest view with
            # the sheet as picture 3 after a failed outline; detail passes the cut, then the cut with the
            # front; its files, licence source and territory in report.json and gates.json
            ph3_base = [b for i, b in enumerate(base) if b != "--backend" and base[i - 1] != "--backend"]
            n0 = len(calls)
            schedule[:] = [orange, navy, (orange, 60), orange, navy, orange]
            with contextlib.redirect_stderr(io.StringIO()):
                code_p3 = main(ph3_base + ["--out", str(td / "p3"), "--anchors", "0:0,90:0", "--no-nbv", "--tries", "3",
                                           "--context", "fill",
                                           "--detail", "head", "--detail-tries", "2", "--max-off-palette", "0.03",
                                           "--write-texture", str(td / "game" / "textures" / "parcel_BaseColor.png")])
            schedule.clear()
            r3 = json.loads((td / "p3" / "report.json").read_text())
            g3 = json.loads((td / "p3" / "gates.json").read_text())
            v3 = {v["name"]: v for v in r3["views"]}
            pc = calls[n0:n0 + 6]
            checks["ph3_references"] = (
                code_p3 == 0 and all(c["backend"] == "p-h3" for c in calls[n0:])
                and [c["refs"] for c in pc] == [["sheet.png"], ["sheet.png"], ["sheet.png"],
                                                ["v01_y090_p+00_ref_nearest.png", "sheet.png"],
                                                ["detail_ref_head.png"], ["detail_ref_head.png", "front.png"]]
                and [t["ref"] for t in v3["v01_y090_p+00"]["tries"]] == ["sheet", "sheet", "nearest+sheet"]
                and v3["v01_y090_p+00"]["status"] == "used" and v3["v01_y090_p+00"]["ref"] == "nearest+sheet"
                and [t["ref"] for t in v3["v02_y000_p+05z"]["tries"]] == ["front_head", "front_head+front"]
                and v3["v02_y000_p+05z"]["ref"] == "front_head+front",
                {"refs": [c["ref"] for c in pc]})
            checks["ph3_prompts"] = (
                all(c["prompt"].startswith("Edit <Picture 1>: paint ") and "Picture 1 is" not in c["prompt"]
                    and c["prompt"].replace("<Picture", "").count("Picture") == 0 for c in pc)
                and "this grey clay 3D render of a parcel bag, seen from the front, as the parcel bag in <Picture 2>,"
                in pc[0]["prompt"]
                and all(("<Picture 3>" in c["prompt"]) == (len(c["refs"]) == 2) for c in pc)
                and "this roughly coloured 3D render" in pc[1]["prompt"] and "seen from the side" in pc[1]["prompt"]
                and "<Picture 3> for the colours of its other sides" in pc[3]["prompt"]
                and "this close-up 3D render" in pc[4]["prompt"] and "<Picture 3> for the whole parcel bag" in pc[5]["prompt"]
                and not any(c["upsample"] for c in pc))
            checks["ph3_report"] = (
                (r3["backend"], r3["edit_model"], r3["licence_source"]) == ("p-h3", "P-H3-Image", "p-h3-image-local")
                and r3["model_files"] == P.MODELS and r3["settings"]["backend"] == "p-h3"
                and g3["record"]["licence"] == {"source": "p-h3-image-local",
                                                "territory": {"excludes": ["US", "EU", "UK", "KR"]}}
                and g3["record"]["params"]["backend"] == "p-h3" and g3["record"]["params"]["models"] == P.MODELS)
            try:   # a P-H3 run resumed with qwen is refused: one texture, one edit model and licence
                with contextlib.redirect_stderr(io.StringIO()):
                    main(base + ["--out", str(td / "p3"), "--resume"])
                checks["resume_other_backend_exit_1"] = False
            except SystemExit as e:
                checks["resume_other_backend_exit_1"] = e.code == 1
            wt = td / "game" / "textures" / "parcel_BaseColor.png"
            checks["write_texture"] = (wt.is_file() and r3["texture_written"] == str(wt)
                                       and np.array_equal(np.asarray(Image.open(wt)),
                                                          np.asarray(Image.open(td / "p3" / "basecolor.png")))
                                       and rep["texture_written"] is None)
            # a P-H3 back camera: the fitted back view alone, then with the sheet; --upsample reaches the call
            n0 = len(calls)
            schedule[:] = [orange, (orange, 60), orange]
            with contextlib.redirect_stderr(io.StringIO()):
                code_pb = main(ph3_base + ["--out", str(td / "p3back"), "--anchors", "0:0,180:0", "--no-nbv",
                                           "--tries", "2", "--upsample"])
            schedule.clear()
            rb3 = {v["yaw"]: v for v in json.loads((td / "p3back" / "report.json").read_text())["views"]}
            checks["ph3_back_camera"] = (
                code_pb == 0 and [c["refs"] for c in calls[n0 + 1:n0 + 3]]
                == [["v01_y180_p+00_ref_nearest.png"], ["v01_y180_p+00_ref_nearest.png", "sheet.png"]]
                and [t["ref"] for t in rb3[180.0]["tries"]] == ["nearest", "nearest+sheet"]
                and "seen from the back" in calls[n0 + 1]["prompt"] and all(c["upsample"] for c in calls[n0:]))
            # --context left out: flat for p-h3 (shown the prior it often hands the guide back), fill for qwen
            sb3 = json.loads((td / "p3back" / "report.json").read_text())["settings"]
            checks["context_default"] = (
                sb3["context"] == "flat" and "this partly coloured 3D render" in calls[n0 + 1]["prompt"]
                and rep["settings"]["context"] == "fill" and r3["settings"]["context"] == "fill"
                and CONTEXT_DEFAULT == {"p-h3": "flat", "qwen": "fill"})
            checks["reference_order"] = (
                reference_order("qwen", "sheet", False, {"sheet": 1, "nearest": 1}) == ["sheet", "nearest"]
                and reference_order("qwen", "nearest", False, {"sheet": 1, "nearest": 1}) == ["nearest", "sheet"]
                and reference_order("qwen", "sheet", True, {"sheet": 1, "nearest": 1}) == ["nearest", "sheet"]
                and reference_order("qwen", "sheet", False, {"nearest": 1}) == ["nearest"]
                and reference_order("p-h3", "sheet", False, {"sheet": 1, "nearest": 1}) == ["sheet", "nearest+sheet"]
                and reference_order("p-h3", "sheet", True, {"sheet": 1, "nearest": 1}) == ["nearest", "nearest+sheet"]
                and reference_order("p-h3", "nearest", False, {"sheet": 1, "nearest": 1}) == ["nearest", "nearest+sheet"]
                and reference_order("p-h3", "sheet", False, {"nearest": 1}) == ["nearest"]
                and next_reference(["sheet", "nearest+sheet"], 1, [{"ref": "sheet", "fails": ["edge"]}]) == "nearest+sheet"
                and next_reference(["sheet", "nearest+sheet"], 2, [{"ref": "nearest+sheet", "fails": ["iou"]}]) == "sheet"
                and ph3_prompt("fill", 1, "parcel bag", "side").count("<Picture") == 2)
            # the unchanged gate, every backend: a view after the first handed back as its guide is refused
            # (the next seed paints it); the first view handed back is the clay gate's, not this one's
            for bk in ("qwen", "p-h3"):
                schedule[:] = [orange, "noop", orange]
                with contextlib.redirect_stderr(io.StringIO()):
                    code_n = main(ph3_base + ["--backend", bk, "--out", str(td / f"noop_{bk}"), "--anchors", "0:0,90:0",
                                              "--no-nbv", "--tries", "2"])
                schedule.clear()
                vn = json.loads((td / f"noop_{bk}" / "report.json").read_text())["views"]
                checks[f"unchanged_gate_{bk}"] = (
                    code_n == 0 and vn[1]["status"] == "used" and "unchanged" in vn[1]["tries"][0]["fails"]
                    and vn[1]["tries"][0]["unchanged"] > 0.95 and vn[1]["tries"][1]["fails"] == []
                    and vn[1]["tries"][1]["unchanged"] <= MAX_UNCHANGED and "unchanged" not in vn[0]["tries"][0],
                    {"tries": [{k: t.get(k) for k in ("unchanged", "fails")} for t in vn[1]["tries"]]})
            schedule[:] = [orange, "noop"]
            with contextlib.redirect_stderr(io.StringIO()):
                code_n = main(ph3_base + ["--out", str(td / "noop_off"), "--anchors", "0:0,90:0", "--no-nbv",
                                          "--tries", "1", "--max-unchanged", "1", "--max-off-blob", "1",
                                          "--context", "fill"])
            schedule.clear()
            vo = json.loads((td / "noop_off" / "report.json").read_text())["views"]
            g_ = np.zeros((8, 8, 3), np.uint8)
            o_ = g_.copy()
            o_[:4] = 40
            checks["unchanged_off_and_share"] = (
                code_n == 0 and vo[1]["status"] == "used" and vo[1]["unchanged"] > 0.95
                and abs(unchanged_share(o_, g_, np.ones((8, 8), bool)) - 0.5) < 1e-9
                and unchanged_share(g_ + UNCHANGED_TOL, g_, np.ones((8, 8), bool)) == 1.0
                and unchanged_share(g_, g_, np.zeros((8, 8), bool)) == 0.0)
            # a detail pass reads unchanged over its whole figure at --max-unchanged-detail: a close-up that
            # repaints a third of the figure is kept (over the main limit, under the detail one); one handed
            # back is refused
            schedule[:] = [orange, orange, "noop", {"keep": 0.7}]
            with contextlib.redirect_stderr(io.StringIO()):
                code_dt = main(ph3_base + ["--out", str(td / "noop_detail"), "--anchors", "0:0,90:0", "--no-nbv",
                                           "--tries", "1", "--detail", "head", "--detail-tries", "2"])
            schedule.clear()
            vd_ = [v for v in json.loads((td / "noop_detail" / "report.json").read_text())["views"]
                   if v["source"] == "detail"][0]
            checks["unchanged_detail_limit"] = (
                code_dt == 0 and vd_["status"] == "used" and len(vd_["tries"]) == 2
                and "unchanged" in vd_["tries"][0]["fails"] and vd_["tries"][0]["unchanged"] > 0.95
                and vd_["tries"][1]["fails"] == []
                and MAX_UNCHANGED < vd_["tries"][1]["unchanged"] <= MAX_UNCHANGED_DETAIL,
                {"tries": [{k: t.get(k) for k in ("unchanged", "fails")} for t in vd_["tries"]]})
            # --models naming the other backend's files: a usage error (exit 1), the implicit p-h3 default named
            for args_, want in ((ph3_base + ["--models", json.dumps(Q.MODELS)], "(the default): pass --backend qwen"),
                                (base + ["--models", json.dumps({"unet": P.MODELS["unet"]})], "pass --backend p-h3")):
                err = io.StringIO()
                try:
                    with contextlib.redirect_stderr(err):
                        main(args_ + ["--out", str(td / "foreign")])
                    checks[f"models_foreign_{want[-4:]}"] = False
                except SystemExit as e:
                    checks[f"models_foreign_{want[-4:]}"] = e.code == 1 and want in err.getvalue() \
                        and not (td / "foreign" / "views").exists()
            checks["models_foreign_own_custom"] = (foreign_models("p-h3", {**P.MODELS, "unet": "my_h3.safetensors"}) == []
                                                   and foreign_models("qwen", Q.MODELS) == [])
            # fit_reference: a small figure off in a corner of its drawing lands on the guide's silhouette box
            fig = np.zeros((256, 256, 3), np.uint8)
            fig[30:90, 20:40] = (200, 120, 60)
            Image.fromarray(fig).save(td / "small.png")
            gm = np.zeros((256, 256), bool)
            gm[53:203, 103:153] = True
            fr = fit_reference(td / "small.png", gm, td / "small_fit.png")
            fy, fx = np.nonzero(np.asarray(Image.open(fr).convert("L")) > 40)
            checks["fit_reference"] = (fr is not None and abs(int(fy.min()) - 53) <= 2 and abs(int(fy.max()) - 202) <= 2
                                       and abs(int(fx.min()) - 103) <= 2 and abs(int(fx.max()) - 152) <= 2)
            # a figure drawn 20 % wider than the mesh: the box fit (one scale, from the height) leaves it
            # too wide; the search narrows x alone and lifts the IoU
            gt = np.zeros((256, 256), bool)
            gt[40:220, 103:153] = True          # 50 x 180
            dr = np.zeros((256, 256, 3), np.uint8)
            dr[40:220, 98:158] = (200, 120, 60)  # 60 x 180
            Image.fromarray(dr).save(td / "wide.png")
            fi = {}
            fit_reference(td / "wide.png", gt, td / "wide_fit.png", fi)
            box = M.iou(_place(figure_on_black(td / "wide.png")[1], (1.0, 1.0), (128, 130), (128, 130), gt.shape), gt)
            checks["fit_reference_search"] = (fi["iou"] > box + 0.1 and fi["scale"][0] < 0.9
                                              and abs(fi["scale"][1] - 1) <= 0.03, {"box": round(box, 3), **fi})
            # head_reference: the crop is the head (red) over little of the body (blue)
            fig = np.zeros((400, 200, 3), np.uint8)
            yy2, xx2 = np.mgrid[0:400, 0:200]
            fig[(yy2 - 60) ** 2 + (xx2 - 100) ** 2 < 32 ** 2] = (220, 40, 40)
            fig[92:380, 60:140] = (40, 40, 220)
            Image.fromarray(fig).save(td / "body.png")
            hc = np.asarray(Image.open(head_reference(td / "body.png", td / "body_head.png", size=128)).convert("RGB")).astype(int)
            red = ((hc[..., 0] > 150) & (hc[..., 2] < 90)).mean()
            blue = ((hc[..., 2] > 150) & (hc[..., 0] < 90)).mean()
            checks["head_reference"] = bool(red > 0.3 and blue < red / 2)
            # a concept without alpha on a white page: a white shirt inside the figure stays figure
            page = np.full((300, 200, 3), 255, np.uint8)
            page[40:260, 60:140] = (30, 60, 160)
            page[80:160, 70:130] = 255
            Image.fromarray(page).save(td / "white_page.png")
            _, wm = figure_on_black(td / "white_page.png")
            # concept views of two sizes compose onto one baseline at one scale
            big = np.zeros((600, 400, 3), np.uint8)
            big[80:520, 120:280] = 200
            Image.fromarray(big).save(td / "big.png")
            Image.fromarray(big[::2, ::2].copy()).save(td / "half.png")
            sh = np.asarray(Image.open(compose_sheet([td / "half.png", td / "big.png"], td / "mixed.png")).convert("L"))
            rows = [np.nonzero(sh[:, x] > 40)[0] for x in (60, sh.shape[1] - 60)]
            checks["figure_mask_and_mixed_sizes"] = bool(
                wm[120, 100] and not wm[5, 5] and all(len(r) for r in rows)
                and abs(int(rows[0][0]) - int(rows[1][0])) <= 1 and abs(int(rows[0][-1]) - int(rows[1][-1])) <= 1)
            # usage errors exit 1
            checks["usage_exit_1"] = True
            for bad in (["x.glb"], ["x.glb", "--concept", "c", "--out", "o", "--tries", "0"],
                        ["x.glb", "--concept", "c", "--out", "o", "--detail-tries", "0"], ["x.glb", "--concept", "c", "--out", "o", "--coverage-for", "hand"],
                        ["x.glb", "--concept", "c", "--out", "o", "--min-coverage", "most"],
                        ["x.glb", "--concept", "c", "--out", "o", "--min-coverage", "0"],
                        ["x.glb", "--concept", "c", "--out", "o", "--min-coverage", "1.5"],
                        ["x.glb", "--concept", "c", "--out", "o", "--min-coverage", "nan"],
                        ["x.glb", "--concept", "c", "--out", "o", "--detail", "head,hands"],
                        ["x.glb", "--concept", "c", "--out", "o", "--max-unchanged", "0"],
                        ["x.glb", "--concept", "c", "--out", "o", "--max-unchanged-detail", "0"],
                        ["x.glb", "--concept", "c", "--out", "o", "--backend", "flux"]):
                try:
                    with contextlib.redirect_stderr(io.StringIO()):
                        build_parser().parse_args(bad)
                    checks["usage_exit_1"] = False
                except SystemExit as e:
                    checks["usage_exit_1"] &= e.code == 1
            checks.update(selftest_cloud_run(td, glb, concept, sheet, fake_paint, calls))
            summary = {k: rep[k] for k in ("coverage_seeable", "views_used")}
    finally:
        Q.paint, P.paint = real_paint, real_ph3
    checks = {k: ({"pass": bool(v[0]), **v[1]} if isinstance(v, tuple) else bool(v)) for k, v in checks.items()}
    ok = all(v["pass"] if isinstance(v, dict) else v for v in checks.values())
    print(json.dumps({"checks": checks, **summary, "paint_calls": len(calls),
                      "seconds": round(time.time() - t0, 1), "pass": ok}))
    return 0 if ok else 2

if __name__ == "__main__":
    sys.exit(main())
