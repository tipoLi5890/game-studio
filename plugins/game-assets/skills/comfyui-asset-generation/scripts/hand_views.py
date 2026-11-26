#!/usr/bin/env python3
"""hand_views.py — the hand parts of a character in parts (tier fine): guides, redraws, gates, the
generate-and-register loop and the paint step. part_views.py runs this for every part whose region is
hand.L or hand.R; the commands and flags are part_views.py's.

  part_views.py views    PLAN.parts.json --views CLEAN_DIR --part hand_r
  part_views.py generate PLAN.parts.json --part hand_r [--hand-seeds 3] [--paint]
  hand_views.py --selftest          no network: guide, prior, band gates, mirror, prompts, both backends' calls,
                                    seeds, mirror route, accessories

The plan's hand part comes from blender-character-rig `part_math.py plan --tier fine` (hand_parts.py
there): its `wrist` (forearm axis, wrist plane, bottom plane, forearm and sleeve radii), its crop boxes and
keep masks, and `views.hidden` (the view the body hides and the view it mirrors).

views, per hand:
  guide    the box crop of the clean view where the keep mask holds (the sleeve near the cuff removed by
           geometry); the forearm the sleeve hid painted as a shaded skin cylinder (0.8 x r_fore, Lambert
           0.75-1 of the visible forearm's colour) with a flat end at the bottom plane, from there to
           1.5 x r_fore past the wrist plane, only where the keep mask dropped pixels; Lanczos to 1024.
  redraw   part_views.py's --backend: qwen (default) Qwen 2511 + Lightning at denoise 1.0, the guide as
           both pictures; p-h3 (opt-in) the guide as picture 1, alone (--ph3-ref guide, the default) or with
           the clean view the box was cut from as picture 2 (--ph3-ref view, which can widen the back
           view past part.redraw_inside), one "Edit <Picture 1>: ..." sentence. The prompt asks for black
           gaps between the fingers (cloth between them is background) and a smooth bare forearm cut flat
           at its end, no sleeve. Only the visible views are redrawn: the hidden view is the mirrored
           redraw of its source (asking the model for a palm keeps the back of the hand and can leave a
           ghost hand). The redraw is clipped to an 8 px band around the guide and the stub's corridor.
  gates    part.redraw_inside >= 0.98 (the redraw's silhouette inside a 6 px band of the guide's, the
           forearm stub's corridor, one sleeve radius around the prior, not counted: the assembly cuts the
           stub at its bottom plane and seam.sleeve_clearance gates its width) and
           part.redraw_cover >= 0.85 (the guide's covered by a 6 px band of the redraw's): a thin part over
           clothing loses the cloth between its fingers, which an IoU punishes; part.redraw_colour
           <= 0.06 of the cells inside both silhouettes, the forearm prior left out (a ghost hand, a
           recoloured glove; a cell on a finger's edge mixes in the background the redraw rightly gives
           the gaps, and the prior is a stand-in the redraw repaints); part.sharpness >= --sharpness-factor. A failing
           view retries the next seed.
  clean    the four views through the background-removal template; part.bg_area in [0.95, 1.05];
           views/<hand>/{front,left,back,right}.png, sheet.png, part_views.gate.json, views.colours.skin.

generate, per hand: the Pixal3D multi-view job at the part's preset with its face target set to
--hand-ratio (0.2) x the anchor's triangles (the job decimates before it unwraps and bakes; a collapse in
Blender afterwards must weld first, or it tears the textured mesh open along its UV seams), then
hand_parts.py gate (generation.collapsed, then the registration and finger gates, blender-character-rig); on exit 2 the
job runs again with every sampler seed moved (up to --hand-seeds jobs): a gate is never loosened. Mirror route: when
every seed fails and the opposite hand passes (generated first when this run generates it and has not yet), its GLB
mirrored across x (hand_parts.py mirror) is gated as this hand's candidate; generated.route reads "mirrored" (else
"generated"), with mirror_of and an attempt "mirrored" (gate_mirrored.json). A mirrored hand is never a mirror's source.
generated.accessories (report only) compares the two hands' views (the redraws the jobs took) over the wrist: front with front, back with back,
outer side with outer side, the other hand's flipped and laid on this one by the anchor's frame (box scale, forearm
axis, rim); inside both silhouettes, the forearm prior left out, the largest patch differing by more than CIE76
ACC_DE, and gen/<hand>/mirror_sides.png for a person. The number does not tell a watch from a glove pattern laid a
few pixels off, so flagged stays null and the route always warns: the mesh carries the other wrist's shape (a watch
or band on one side only comes across; paint follows this hand's views). --paint then runs mesh-texture-paint's
paint_loop.py on the passing GLB (--backend as given, --kind object, --prior '': the bake's own texture streaks and tints the
context; --max-off-palette 0.03 for every part, head too) into paint/<hand>/, so the glove keeps the concept's
colour (the multi-view bake darkens it) and a navy palm is refused (the 0.03 gate reads only the pixels a view
projects); a first view handed back as grey clay (a silver arm) is refused by paint_loop's clay gate, not by the
0.03 one, and a grey re-shade on part of a clay view (grey fingertips) passes both; --coverage-plane is the
wrist plane carried into the GLB's frame by the passing gate's registration, so report.json's coverage_plane
reads the hand without the forearm stub the sleeve hides (reported only).
A part whose every paint try failed a gate keeps its generated texture (a warning, not a failure; the plan
records generated.paint {status "unpainted", reason}).

Exit codes are part_views.py's: 0 done; 1 usage or refused plan; 2 a gate failed after every seed; 3 a
server or job failure.
"""
from __future__ import annotations

import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILL = HERE.parent
HAND_PARTS = SKILL.parent / "blender-character-rig" / "scripts" / "hand_parts.py"
PAINT_LOOP = SKILL.parent / "mesh-texture-paint" / "scripts" / "paint_loop.py"
MAX_OFF_PALETTE = 0.03   # paint_loop's palette gate, off by default there, on for the parts

VIEWS = ("front", "left", "back", "right")
TOWARD = {"front": (2, 1.0), "back": (2, -1.0), "left": (0, 1.0), "right": (0, -1.0)}   # axis, sign toward the camera
PRIOR_SCALE, PRIOR_PAST = 0.8, 1.5       # stub radius x r_fore; how far past the wrist plane it is painted
BAND_PX, INSIDE_MIN, COVER_MIN, CLIP_PX = 6, 0.98, 0.85, 8
SAMPLERS = (3, 12, 18, 23)               # the Pixal3D template's KSampler nodes
HAND_RATIO = 0.2                         # each hand's triangles: this x the anchor's (the job decimates to it)
SEED_STEP = 1000
ACC_ZONE, ACC_HALF_WIDTH, ACC_SIGMA, ACC_DE, ACC_MIN_PX = (0.1, 0.55), 0.35, 4.0, 25.0, 3000   # compare_sides
SIDE = {"hand.R": "right", "hand.L": "left"}
LABEL = {"front": "front", "left": "left side", "back": "back", "right": "right side"}
PROMPT = ("Picture 1 is a low-resolution close-up of the {side} hand and bare forearm of a stylized 3D game character"
          "{hint}, on a pure black background, seen from the {label}. Picture 2 is the same image. Redraw it as a "
          "sharp, high-resolution, finely detailed image of the same hand: the same colours, the same finger shapes, "
          "nails and skin tone. Keep the exact view angle, silhouette, finger positions, size and position of "
          "Picture 1, pixel for pixel; only add sharp detail. Show clear gaps of pure black background between the "
          "fingers; any cloth between or around the fingers is background and must be painted pure black. The plain "
          "skin-coloured column is the bare forearm: paint it as a smooth straight forearm with the same skin tone, "
          "cut off flat at its end like a mannequin part, no sleeve, no cloth. Soft even lighting, no cast shadows. "
          "Keep the pure black background. Draw only this one hand with its forearm, no other views or copies.")
# P-H3: the same content as one "Edit <Picture 1>: ..." sentence; {ref} names picture 2 only when it is sent
PH3_PROMPT = ("Edit <Picture 1>: redraw this low-resolution close-up of the {side} hand and bare forearm of a stylized "
              "3D game character{hint}, seen from the {label}, as a sharp, high-resolution, finely detailed image of "
              "the same hand{ref} with the same colours, finger shapes, nails and skin tone, keeping the exact view "
              "angle, silhouette, finger positions, size and position of <Picture 1> and only adding sharp detail, "
              "with clear gaps of pure black background between the fingers (any cloth between or around the "
              "fingers painted pure black), the plain skin-coloured column painted as a smooth straight bare forearm "
              "of the same skin tone cut off flat at its end like a mannequin part with no sleeve and no cloth, with "
              "soft even lighting and no cast shadows, drawing only this one hand with its forearm and keeping the "
              "pure black background.")
PH3_REF = (" as the character's {side} hand in <Picture 2> (its colours and details only, never its sleeve, "
           "clothes or proportions)")


def _np():
    import numpy as np
    return np


def pv():
    sys.path.insert(0, str(HERE))
    import part_views
    return part_views


def prompt_for(part, view, backend="qwen", refs=1):
    """The redraw prompt: qwen PROMPT; p-h3 its one sentence, naming <Picture 2> only when refs > 0."""
    hint = part.get("prompt_hint")
    side = SIDE[part["region"]]
    fmt = {"side": side, "label": LABEL[view], "hint": f" wearing {hint}" if hint else ""}
    if pv().family(backend) == "qwen":         # fal-qwen as qwen
        return PROMPT.format(**fmt)
    return PH3_PROMPT.format(**fmt, ref=PH3_REF.format(side=side) if refs else "")


# ---------------------------------------------------------------------------------------- geometry
def _basis(a):
    np = _np()
    ref = np.array([0.0, 0.0, 1.0]) if abs(a[2]) < 0.9 else np.array([1.0, 0.0, 0.0])
    u = np.cross(a, ref)
    u /= np.linalg.norm(u)
    return u, np.cross(a, u)


def project(plan, part, view, P):
    """Anchor points -> (col, row) in the view's box pixels (the plan's frame fit)."""
    np = _np()
    fr = plan["anchor"]["frame"]
    upp = float(fr["units_per_px"])
    off = fr["offset_px"][view]
    box = part["views"]["boxes"][view]
    u = {"front": P[:, 0], "back": -P[:, 0], "left": -P[:, 2], "right": P[:, 2]}[view]
    return np.c_[off[0] + u / upp - box[0], off[1] - P[:, 1] / upp - box[1]]


def forearm_prior(plan, part, view):
    """The forearm stub as the view sees it: (mask, shade) in box pixels. A cylinder of PRIOR_SCALE x
    r_fore from the bottom plane to PRIOR_PAST x r_fore past the wrist plane, with a flat end disc."""
    np = _np()
    from scipy import ndimage as ndi
    w = part["wrist"]
    a = np.asarray(w["axis"], float)
    rim, bottom = np.asarray(w["rim"], float), np.asarray(w["bottom"], float)
    rf = float(w["r_fore"])
    r = PRIOR_SCALE * rf
    L = int(part["views"]["box_side_px"])
    u, v = _basis(a)
    length = float((bottom - rim) @ a) + PRIOR_PAST * rf
    ts = np.linspace(0, length, 90)
    th = np.linspace(0, 2 * math.pi, 180, endpoint=False)
    T, TH = np.meshgrid(ts, th)
    N = np.cos(TH)[..., None] * u + np.sin(TH)[..., None] * v
    P = bottom - T[..., None] * a + r * N
    rr = np.linspace(0, r, 24)
    TH2, RR = np.meshgrid(th, rr)
    Pc = bottom + RR[..., None] * (np.cos(TH2)[..., None] * u + np.sin(TH2)[..., None] * v)
    P = np.r_[P.reshape(-1, 3), Pc.reshape(-1, 3)]
    N = np.r_[N.reshape(-1, 3), np.broadcast_to(a, Pc.shape).reshape(-1, 3)]
    ax, sg = TOWARD[view]
    cam = np.zeros(3)
    cam[ax] = sg
    lam = N @ cam
    vis = lam > 0
    q = project(plan, part, view, P[vis])
    depth = P[vis] @ cam
    mask = np.zeros((L, L), bool)
    shade = np.zeros((L, L))
    zb = np.full((L, L), -np.inf)
    qi = np.floor(q).astype(int)
    order = np.argsort(depth)              # far first: the nearest sample is written last
    for dx in (0, 1):
        for dy in (0, 1):
            x, y = qi[order, 0] + dx, qi[order, 1] + dy
            ok = (x >= 0) & (y >= 0) & (x < L) & (y < L)
            d = depth[order][ok]
            xx, yy, ll = x[ok], y[ok], lam[vis][order][ok]
            upd = d >= zb[yy, xx]
            zb[yy[upd], xx[upd]] = d[upd]
            shade[yy[upd], xx[upd]] = 0.75 + 0.25 * ll[upd]
            mask[yy[upd], xx[upd]] = True
    mask = ndi.binary_closing(mask, iterations=2)
    shade = ndi.grey_closing(shade, size=3)
    return mask, shade


def forearm_colour(plan, part, view, rgb, keep):
    """Median colour of the kept pixels around the visible forearm (half a forearm radius past the wrist
    plane): the stub is painted in it, so a glove up the wrist gives a glove-coloured stub."""
    np = _np()
    w = part["wrist"]
    p = np.asarray(w["rim"], float) - np.asarray(w["axis"], float) * 0.5 * float(w["r_fore"])
    c = project(plan, part, view, p[None])[0]
    fr = plan["anchor"]["frame"]
    rad = max(3.0, 1.2 * float(w["r_fore"]) / float(fr["units_per_px"]))
    yy, xx = np.mgrid[0:keep.shape[0], 0:keep.shape[1]]
    near = keep & ((xx + 0.5 - c[0]) ** 2 + (yy + 0.5 - c[1]) ** 2 <= rad * rad)
    if near.sum() < 6:
        return None
    return np.median(rgb[near].astype(float), axis=0)


def build_guide(plan, part, view, rgb, keep, colour):
    """(guide, silhouette, prior) in box pixels."""
    np = _np()
    mask, shade = forearm_prior(plan, part, view)
    prior = mask & ~keep
    guide = np.zeros_like(rgb)
    guide[keep] = rgb[keep]
    guide[prior] = np.clip(np.asarray(colour, float)[None] * shade[prior][:, None], 0, 255).astype(np.uint8)
    return guide, keep | prior, prior


# ------------------------------------------------------------------------------------------- gates
def hand_silhouette(rgb, thr=20):
    """max channel > thr, opened once, every piece at least 2 % of the largest (fingers drawn apart stay)."""
    np = _np()
    from scipy import ndimage as ndi
    m = np.asarray(rgb).max(2) > thr
    m = ndi.binary_opening(m, iterations=1)
    lab, n = ndi.label(m)
    if n == 0:
        return m
    sz = ndi.sum(m, lab, range(1, n + 1))
    return np.isin(lab, [i + 1 for i, s in enumerate(sz) if s >= 0.02 * sz.max()])


def corridor(prior1024, reach_px):
    """Pixels within reach_px (the sleeve's radius) of the forearm prior: the stub the assembly cuts at
    its bottom plane and whose width seam.sleeve_clearance checks after the assembly."""
    np = _np()
    from scipy import ndimage as ndi
    if prior1024 is None or not prior1024.any():
        return None
    return ndi.distance_transform_edt(~prior1024) <= reach_px


def band_gates(m, sil, view, px=BAND_PX, stub=None):
    """(inside, cover) of a redraw silhouette m against the guide's sil (1024 px); inside does not count
    the forearm stub's corridor (stub), where the redraw may draw the forearm at its natural width."""
    np = _np()
    from scipy import ndimage as ndi
    disk = np.hypot(*np.mgrid[-px:px + 1, -px:px + 1]) <= px
    allowed = ndi.binary_dilation(sil, disk) if stub is None else ndi.binary_dilation(sil, disk) | stub
    inside = float((m & allowed).sum() / max(m.sum(), 1))
    cover = float((sil & ndi.binary_dilation(m, disk)).sum() / max(sil.sum(), 1))
    P = pv()
    return [P.gate(f"part.redraw_inside.{view}", inside, f">= {INSIDE_MIN} within {px} px of the guide", inside >= INSIDE_MIN),
            P.gate(f"part.redraw_cover.{view}", cover, f">= {COVER_MIN} of the guide within {px} px", cover >= COVER_MIN)]


def colour_moved(redraw, guide, m, sil, cells=32, full=0.9):
    """part_views.colour_moved over the content only: the share of cells (cells x cells), each at least
    `full` inside both silhouettes, whose mean colour over the pixels in both moved more than dE 20. A
    thin part loses the cloth between its fingers, so a cell on a finger's edge mixes background into
    its mean and would count as a colour change; a ghost hand or a recoloured glove still moves the
    cells it covers."""
    np = _np()
    P = pv()
    both = m & sil
    h, w = both.shape
    k = h // cells
    B = both[:k * cells, :k * cells].reshape(cells, k, cells, k)
    cov = B.mean((1, 3))
    use = cov >= full
    if not use.any():
        return 1.0

    def means(img):
        a = img[:k * cells, :k * cells].astype(float).reshape(cells, k, cells, k, 3)
        wsum = B.sum((1, 3))[..., None]
        return (a * B[..., None]).sum((1, 3)) / np.maximum(wsum, 1)
    d = np.linalg.norm(P.srgb_lab(means(redraw)) - P.srgb_lab(means(guide)), axis=2)[use]
    return float((d > P.COLOUR_DE).mean())


def view_gates(redraw, guide1024, sil1024, factor, view, prior1024=None, stub=None):
    """The band, colour and sharpness gates of one redraw; the colour gate leaves out the forearm prior
    (a stand-in the redraw is asked to repaint), the inside gate its corridor (stub)."""
    np = _np()
    from scipy import ndimage as ndi
    P = pv()
    m = hand_silhouette(redraw)
    gates = band_gates(m, sil1024, view, stub=stub)
    own = sil1024 if prior1024 is None else sil1024 & ~ndi.binary_dilation(prior1024, iterations=4)
    moved = colour_moved(redraw, guide1024, m, own)
    gates.append(P.gate(f"part.redraw_colour.{view}", moved, f"<= {P.COLOUR_SHARE}", moved <= P.COLOUR_SHARE))
    both = m & sil1024
    lr, lg = P.lapvar(redraw, both), P.lapvar(guide1024, both)
    ratio = lr / max(lg, 1e-6)
    gates.append(P.gate(f"part.sharpness.{view}", ratio, f">= {factor}", ratio >= factor,
                        redraw_lapvar=round(lr, 2), guide_lapvar=round(lg, 2)))
    return gates, m


def clip_to_band(redraw, sil1024, px=CLIP_PX, stub=None):
    np = _np()
    from scipy import ndimage as ndi
    disk = np.hypot(*np.mgrid[-px:px + 1, -px:px + 1]) <= px
    keep = ndi.binary_dilation(sil1024, disk) if stub is None else ndi.binary_dilation(sil1024, disk) | stub
    out = redraw.copy()
    out[~keep] = 0
    return out


# ------------------------------------------------------------------------------------------- views
def views(a, plan, hands, qp, models, base, clean=None):
    """part_views.py views for the hand parts (qp: the backend's paint module, a.backend its name); returns
    (exit code, gates, work) with work as part_views keeps it ({name: (part, folder, {view: (redraw, mask)},
    guides)})."""
    np = _np()
    from PIL import Image
    P = pv()
    root = a.plan.parent
    backend = P.backend_of(a)
    rec = P.backend_record(a, models)
    if clean is None:
        clean = {v: (P.find_view(a.views, v, "black"), P.find_view(a.views, v, "mask")) for v in VIEWS}
    seeds = [int(s) for s in a.seeds.split(",")]
    all_gates, work = [], {}
    for part in hands:
        if "wrist" not in part or "hidden" not in part["views"]:
            raise P.Refused(f"part {part['name']}: no wrist or views.hidden: run part_math.py plan --tier fine")
        vd = root / "views" / part["name"]
        vd.mkdir(parents=True, exist_ok=True)
        hidden, src = part["views"]["hidden"]["view"], part["views"]["hidden"]["mirror_of"]
        crops, keeps = {}, {}
        for v in VIEWS:
            if v == hidden:
                continue
            rgb = np.asarray(Image.open(clean[v][0]).convert("RGB"))
            crops[v] = P.crop_box(rgb, part["views"]["boxes"][v])
            kp = root / (part["views"].get("keep") or {}).get(v, f"views/{part['name']}/keep_{v}.png")
            if not kp.is_file():
                raise P.Refused(f"keep mask missing: {kp} (part_math.py plan writes it)")
            keeps[v] = np.asarray(Image.open(kp).convert("L")) > 127
            if keeps[v].shape != crops[v].shape[:2]:
                raise P.Refused(f"{kp}: {keeps[v].shape} is not the box")
        cols = [c for c in (forearm_colour(plan, part, v, crops[v], keeps[v]) for v in ("front", src)) if c is not None]
        if not cols:
            raise P.Refused(f"part {part['name']}: no visible forearm pixels to take the skin colour from")
        colour = np.median(np.array(cols), axis=0)
        guides, res, priors, stubs = {}, {}, {}, {}
        for v in crops:
            g, sil, pr = build_guide(plan, part, v, crops[v], keeps[v], colour)
            g1024, s1024 = P.upscale(g), P.upscale(sil, mask=True)
            Image.fromarray(g1024).save(vd / f"guide_{v}.png")
            guides[v] = (g1024, s1024)
            priors[v] = P.upscale(pr, mask=True)
            stubs[v] = corridor(priors[v], float(part["wrist"]["r_sleeve"]) / float(plan["anchor"]["frame"]["units_per_px"])
                                * 1024.0 / float(part["views"]["box_side_px"]))
        for v in crops:
            g1024, s1024 = guides[v]
            refs = P.redraw_refs(backend, getattr(a, "ph3_ref", P.PH3_REF_DEFAULT), vd / f"guide_{v}.png", clean[v][0])
            prompt = prompt_for(part, v, backend, refs=len(refs))
            best = None
            for seed in seeds:
                out = vd / f"redraw_{v}_s{seed}.png"
                P.wait_idle(base, a.wait_idle)
                t0 = time.time()
                P.redraw(qp, backend, vd / f"guide_{v}.png", refs, prompt, out, base, seed, models)
                rd = np.asarray(Image.open(out).convert("RGB")).copy()
                if rd.shape[:2] != (1024, 1024):
                    rd = np.asarray(Image.fromarray(rd).resize((1024, 1024), Image.LANCZOS)).copy()
                gates, m = view_gates(rd, g1024, s1024, a.sharpness_factor, v, priors[v], stubs[v])
                passed = all(x["pass"] for x in gates)
                print(json.dumps({"part": part["name"], "view": v, "seed": seed, "seconds": round(time.time() - t0, 1),
                                  "gates": {x["name"]: x["value"] for x in gates}, "pass": passed}), flush=True)
                score = (passed, sum(x["value"] for x in gates[:2]))
                if best is None or score > best[0]:
                    best = (score, seed, rd, gates, m)
                if passed:
                    break
            _, seed, rd, gates, m = best
            for x in gates:
                x["seed"] = seed
            rd = clip_to_band(rd, s1024, stub=stubs[v])
            Image.fromarray(rd).save(vd / f"redraw_{v}.png")
            res[v] = (rd, hand_silhouette(rd))
            all_gates += gates
            if not best[0][0]:
                P.save_report(vd, P.report(all_gates, part=part["name"], failed_view=v, **rec,
                                           note=f"every seed {seeds} failed"))
                return 2, all_gates, work
        rd = res[src][0][:, ::-1].copy()
        Image.fromarray(rd).save(vd / f"redraw_{hidden}.png")
        Image.fromarray(guides[src][0][:, ::-1].copy()).save(vd / f"guide_{hidden}.png")
        res[hidden] = (rd, res[src][1][:, ::-1].copy())
        guides[hidden] = (guides[src][0][:, ::-1].copy(), guides[src][1][:, ::-1].copy())
        part["views"]["colours"] = {"skin": "#%02x%02x%02x" % tuple(int(round(x)) for x in colour)}
        work[part["name"]] = (part, vd, res, guides)
    return 0, all_gates, work


# ------------------------------------------------------------------------------------- accessories
def wrist_points(plan, part, view, flip=False):
    """The hand in a view's 1024 px picture: rim (the wrist plane's axis point), tip (the hand's outermost
    point), the forearm axis toward the hand as a unit 2D direction, and pixels per anchor unit; flip
    gives them in the picture mirrored left to right."""
    np = _np()
    w = part["wrist"]
    k = 1024.0 / float(part["views"]["box_side_px"])
    rim, tip, ahead = (project(plan, part, view, np.asarray(p, float)[None])[0] * k for p in
                       (w["rim"], w["tip"], np.asarray(w["rim"], float) - np.asarray(w["axis"], float) * float(w["r_fore"])))
    if flip:
        rim, tip, ahead = (np.array([1023.0 - q[0], q[1]]) for q in (rim, tip, ahead))
    d = ahead - rim
    return {"rim": rim, "tip": tip, "dir": d / max(float(np.linalg.norm(d)), 1e-9),
            "px_per_unit": k / float(plan["anchor"]["frame"]["units_per_px"])}


def side_pairs(part, other):
    """The views two hands both show: front with front, back with back, and each hand's outer side
    (the visible side view: the hidden one is already a mirror)."""
    return [("front", "front"), ("back", "back"),
            (part["views"]["hidden"]["mirror_of"], other["views"]["hidden"]["mirror_of"])]


def _masked_blur(img, mask, sigma):
    """Gaussian blur of img over mask only (normalised: no background bleeds in at an edge)."""
    np = _np()
    from scipy import ndimage as ndi
    m = mask.astype(float)
    wsum = ndi.gaussian_filter(m, sigma)
    out = np.stack([ndi.gaussian_filter(img[..., c] * m, sigma) for c in range(3)], -1)
    return out / np.maximum(wsum, 1e-6)[..., None]


def accessory_diff(img_a, fa, img_b, fb, zone=ACC_ZONE, sigma=ACC_SIGMA, de=ACC_DE, skip_a=None, skip_b=None,
                   images=False):
    """How much of hand A's wrist zone differs from hand B's (B already the opposite hand, flipped; fa, fb
    from wrist_points). B is laid on A by the anchor's frame: scale from the two boxes, rotation from
    the projected forearm axes, the rims on each other (the fingertips follow the finger pose and set
    nothing but the zone's length). The zone runs from the rim toward the tip over `zone` of that
    length, within ACC_HALF_WIDTH of it to each side; inside both silhouettes and outside skip_a /
    skip_b (the forearm prior, a stand-in), both pictures blurred over their own silhouettes, a pixel
    differs when the colours differ by more than CIE76 de. A silhouette held by one side only is not
    counted (the keep masks cut each hand where the body covers it). Returns the largest connected
    patch of differing pixels over the compared pixels, its centre and the compared count; share None
    when fewer than ACC_MIN_PX pixels are compared; images adds (B laid on A, the differing pixels)."""
    np = _np()
    from scipy import ndimage as ndi
    P = pv()
    a = np.asarray(img_a, float)
    b = np.asarray(img_b, float)
    h, w = a.shape[:2]
    m = (fb["px_per_unit"] / fa["px_per_unit"]) * complex(*fb["dir"]) / complex(*fa["dir"])   # A pixel -> B pixel
    t = complex(*fb["rim"]) - m * complex(*fa["rim"])
    yy, xx = np.mgrid[0:h, 0:w]
    z = (xx + 1j * yy) * m + t
    coords = [z.imag, z.real]
    b_on_a = np.stack([ndi.map_coordinates(b[..., c], coords, order=1, cval=0.0) for c in range(3)], -1)
    sa = hand_silhouette(np.clip(a, 0, 255).astype(np.uint8))
    sb = hand_silhouette(np.clip(b_on_a, 0, 255).astype(np.uint8))
    if skip_a is not None:
        sa &= ~skip_a
    if skip_b is not None:
        sb &= ~(ndi.map_coordinates(skip_b.astype(float), coords, order=0, cval=0.0) > 0.5)
    r, tip = np.asarray(fa["rim"], float), np.asarray(fa["tip"], float)
    length = float(np.linalg.norm(tip - r))
    ax = np.asarray(fa["dir"], float)
    q = np.stack([xx - r[0], yy - r[1]], -1)
    along = (q @ ax) / max(length, 1e-9)
    across = np.abs(q @ np.array([-ax[1], ax[0]])) / max(length, 1e-9)
    win = (along >= zone[0]) & (along <= zone[1]) & (across <= ACC_HALF_WIDTH)
    la = P.srgb_lab(np.clip(_masked_blur(a, sa, sigma), 0, 255))
    lb = P.srgb_lab(np.clip(_masked_blur(b_on_a, sb, sigma), 0, 255))
    both = ndi.binary_erosion(sa & sb, iterations=2) & win
    diff = ndi.binary_opening(both & (np.linalg.norm(la - lb, axis=-1) > de), iterations=2)
    base = int(both.sum())
    extra = {"images": (b_on_a, diff)} if images else {}
    if base < ACC_MIN_PX:
        return {"share": None, "at": None, "compared_px": base, "reason": "too little of the wrist zone seen by both", **extra}
    lab, n = ndi.label(diff)
    if n == 0:
        return {"share": 0.0, "at": None, "compared_px": base, **extra}
    sz = ndi.sum(diff, lab, range(1, n + 1))
    k = int(np.argmax(sz))
    cy, cx = ndi.center_of_mass(lab == k + 1)
    return {"share": round(float(sz[k]) / base, 4), "at": [round(float(cx)), round(float(cy))], "compared_px": base,
            **extra}


def compare_sides(root, plan, part, other, picture=None):
    """A mirrored hand's wrist against its own views: per shared view pair, accessory_diff of the view this
    hand's job took (views/<hand>/<view>.png, the redraw: what the mesh is built from; the guide when
    it is missing) against the other hand's, flipped and laid on it, and with picture a sheet for a
    person (per pair: this hand, the other laid on it, the differing pixels in magenta).
    The readings do not tell a watch from a glove pattern laid a few pixels off, so nothing is flagged
    by number: flagged stays None and the mirror route asks for the sheet to be looked at."""
    np = _np()
    from PIL import Image
    from scipy import ndimage as ndi
    P = pv()

    def prior(p, view):           # the forearm stand-in the guide painted, 1024 px (all of it without a keep mask)
        mask = forearm_prior(plan, p, view)[0]
        kp = root / ((p["views"].get("keep") or {}).get(view) or f"views/{p['name']}/keep_{view}.png")
        if kp.is_file():
            mask = mask & ~(np.asarray(Image.open(kp).convert("L")) > 127)
        return ndi.binary_dilation(P.upscale(mask, mask=True), iterations=8)

    vd = root / (part["views"].get("dir") or f"views/{part['name']}")
    od = root / (other["views"].get("dir") or f"views/{other['name']}")
    pairs, rows = {}, []
    for va, vb in side_pairs(part, other):
        fa, fb = vd / f"{va}.png", od / f"{vb}.png"
        if not (fa.is_file() and fb.is_file()):
            fa, fb = vd / f"guide_{va}.png", od / f"guide_{vb}.png"
        if not (fa.is_file() and fb.is_file()):
            continue
        ia = np.asarray(Image.open(fa).convert("RGB"))
        ib = np.asarray(Image.open(fb).convert("RGB"))[:, ::-1]
        d = accessory_diff(ia, wrist_points(plan, part, va), ib, wrist_points(plan, other, vb, flip=True),
                           skip_a=prior(part, va), skip_b=prior(other, vb)[:, ::-1], images=True)
        b_on_a, diff = d.pop("images")
        over = (0.5 * ia + 0.5 * b_on_a).astype(np.uint8)
        over[diff] = (255, 0, 255)
        rows.append(np.concatenate([ia, b_on_a.astype(np.uint8), over], 1))
        pairs[f"{va}~{vb}"] = d
    out = {"pairs": pairs, "flagged": None,
           "note": "look at the sheet: the mirrored mesh carries the other wrist's shape (a watch or band on one side only)"}
    if picture is not None and rows:
        Image.fromarray(np.concatenate(rows, 0)).resize((3 * 320, 320 * len(rows)), Image.LANCZOS).save(picture)
        out["picture"] = str(Path(picture).relative_to(root)) if Path(picture).is_relative_to(root) else str(picture)
    return out


# ---------------------------------------------------------------------------------------- generate
def seed_sets(k):
    """--set arguments moving every Pixal3D sampler seed for attempt k (0 = the template's)."""
    return [] if k == 0 else [f"{n}.seed={s}" for n, s in zip(SAMPLERS, (56, 43, 42, 42))
                             for s in [s + SEED_STEP * k]]


def glb_triangles(path):
    """Triangles in a GLB (indexed triangle primitives, else vertex count / 3)."""
    sys.path.insert(0, str(HERE))
    from inspect_glb import parse_glb
    gltf, _ = parse_glb(Path(path))
    acc = gltf.get("accessors", [])
    n = 0
    for mesh in gltf.get("meshes", []):
        for prim in mesh.get("primitives", []):
            if prim.get("mode", 4) != 4:
                continue
            idx = prim.get("indices")
            n += (acc[idx]["count"] if idx is not None else acc[prim["attributes"]["POSITION"]]["count"]) // 3
    return n


def hand_faces(plan_path, plan, ratio):
    """A hand's face target: ratio x the anchor's triangles (all reduction before the rig binds, and in
    the job itself: a collapse in Blender tears a textured mesh open along its UV seams)."""
    return max(2000, int(round(ratio * glb_triangles(Path(plan_path).parent / plan["anchor"]["glb"]))))


def gate_hand(plan_path, name, glb, out_json):
    if not HAND_PARTS.is_file():
        raise RuntimeError("blender-character-rig is not installed beside this skill (its hand_parts.py gates the hands)")
    r = subprocess.run([sys.executable, str(HAND_PARTS), "gate", str(plan_path), "--part", name, "--glb", str(glb),
                        "--json-out", str(out_json)], capture_output=True, text=True)
    return r.returncode, (r.stdout[-2000:] + r.stderr[-500:])


_RESULT = {}          # part name -> generate_part's exit code in this process (the mirror route may run a sibling early)


def sibling(plan, part):
    """The opposite hand part of the plan, or None."""
    want = {"hand.R": "hand.L", "hand.L": "hand.R"}.get(part.get("region"))
    return next((p for p in plan["parts"] if want and p.get("region") == want), None)


def passed_glb(root, part):
    """The hand's own passing generated GLB (never a mirrored one), or None."""
    gen = part.get("generated") or {}
    if gen.get("route") == "mirrored" or not gen.get("glb") or not any(x.get("gate_exit") == 0 for x in gen.get("attempts", [])):
        return None
    path = root / gen["glb"]
    return path if path.is_file() else None


def mirror_part(a, plan, part, attempts, base):
    """The mirror route of a hand whose every seed failed: the opposite hand's passing GLB mirrored across
    x (hand_parts.py mirror), then hand_parts.py gate as for any job. The opposite hand is generated
    first when this run generates it and has not yet. Returns 0 (route mirrored) or 2."""
    P = pv()
    root = a.plan.parent
    name = part["name"]
    other = sibling(plan, part)
    if other is None:
        return 2
    wanted = getattr(a, "part", None)
    if other["name"] not in _RESULT and (not wanted or other["name"] in wanted.split(",")):
        generate_part(a, plan, other, False, base, mirror=False)
    src = passed_glb(root, other)
    if src is None:
        print(f"{name}: every seed failed and {other['name']} has no passing generation to mirror", file=sys.stderr)
        return 2
    gd = root / "gen" / name
    gd.mkdir(parents=True, exist_ok=True)
    out = gd / f"{name}_mirrored.glb"
    r = subprocess.run([sys.executable, str(HAND_PARTS), "mirror", str(src), "--out", str(out)],
                       capture_output=True, text=True)
    if r.returncode != 0:
        raise P.Refused(f"part {name}: hand_parts.py mirror exit {r.returncode}: {(r.stdout + r.stderr)[-300:]}")
    rc, log = gate_hand(a.plan, name, out, gd / "gate_mirrored.json")
    att = {"attempt": "mirrored", "glb": str(out.relative_to(root)), "mirror_of": other["name"],
           "source_glb": str(src.relative_to(root)), "gate_exit": rc}
    try:
        rep = json.loads((gd / "gate_mirrored.json").read_text())
        att["failed"] = [g["name"] for g in rep["gates"] if not g["pass"]]
        att["gates"] = {g["name"]: g["value"] for g in rep["gates"]}
    except (OSError, ValueError, KeyError):
        att["log"] = log
    print(json.dumps({"part": name, **att}), flush=True)
    attempts.append(att)
    if rc != 0:
        if rc != 2:
            raise P.Refused(f"part {name}: hand_parts.py gate exit {rc} on the mirrored hand: {log[-300:]}")
        return 2
    try:
        acc = compare_sides(root, plan, part, other, picture=gd / "mirror_sides.png")
    except (OSError, ValueError) as exc:
        acc = {"flagged": None, "error": str(exc)}
    shutil.copyfile(out, gd / f"{name}.glb")
    part["generated"] = {"glb": f"gen/{name}/{name}.glb", "attempts": attempts, "route": "mirrored",
                         "mirror_of": other["name"], "accessories": acc}
    print(f"{name}: mirrored from {other['name']}: the mesh carries {other['name']}'s wrist (a watch or band on one "
          f"side only comes across; paint follows this hand's views): look at {acc.get('picture', 'both hands views')}",
          file=sys.stderr)
    return 0


def generate_part(a, plan, part, i_last, base, mirror=True):
    """One hand: Pixal3D jobs until hand_parts.py gate passes (at most a.hand_seeds jobs); when every seed
    failed and mirror is on, the mirror route (mirror_part). Returns the exit code (0 pass, 2 every
    attempt failed a gate); a hand already run in this process returns its earlier code."""
    P = pv()
    root = a.plan.parent
    name = part["name"]
    if name in _RESULT:
        return _RESULT[name]
    vd = root / (part["views"].get("dir") or f"views/{name}")
    vs = {v: vd / f"{v}.png" for v in VIEWS}
    missing = [str(p) for p in vs.values() if not p.is_file()]
    if missing:
        raise P.Refused(f"part {name}: run `views` first ({missing[0]} is missing)")
    gd = root / "gen" / name
    up, sets = [], []
    for v, p in vs.items():
        u = P.unique_copy(p, gd / "upload", f"{plan['character']}_{name}_{v}")
        up.append(u)
        sets.append(f"{P.MV_NODES[v]}.image={u.name}")
    if part["preset"] != P.TEMPLATE_PRESET:
        f, res, t = P.PRESETS[part["preset"]]
        sets += [f"241.resolution={res}", f"288.value={t}"]
    faces = hand_faces(a.plan, plan, getattr(a, "hand_ratio", HAND_RATIO))
    sets.append(f"186.target_face_count={faces}")      # the preset's grid and texture, the hand's budget
    attempts = []
    code = 2
    for k in range(max(1, a.hand_seeds)):
        out = gd / f"out_{k}"
        if out.exists():
            shutil.rmtree(out)
        P.wait_idle(base, a.wait_idle)
        t0 = time.time()
        r = P.run_client(P.MV_TEMPLATE, out, up, sets + seed_sets(k) + [f"322.filename_prefix=parts/{plan['character']}_{name}_{k}"],
                         a.server or base, keep_loaded=True, timeout=a.timeout)
        glbs = [Path(p) for p in r.get("outputs", []) if str(p).endswith(".glb")]
        if len(glbs) != 1:
            raise P.JobFailed(f"part {name}: expected one GLB, got {len(glbs)}")
        glb = gd / f"{name}_{k}.glb"
        shutil.copyfile(glbs[0], glb)
        rc, log = gate_hand(a.plan, name, glb, gd / f"gate_{k}.json")
        att = {"attempt": k, "glb": str(glb.relative_to(root)), "faces": faces, "seconds": round(time.time() - t0, 1),
               "server_seconds": r.get("elapsed_seconds"), "gate_exit": rc}
        try:
            rep = json.loads((gd / f"gate_{k}.json").read_text())
            att["failed"] = [g["name"] for g in rep["gates"] if not g["pass"]]
            att["gates"] = {g["name"]: g["value"] for g in rep["gates"]}
        except (OSError, ValueError, KeyError):
            att["log"] = log
        print(json.dumps({"part": name, **att}), flush=True)
        attempts.append(att)
        if rc == 0:
            shutil.copyfile(glb, gd / f"{name}.glb")
            part["generated"] = {"glb": f"gen/{name}/{name}.glb", "attempts": attempts, "route": "generated"}
            code = 0
            break
        if rc != 2:
            raise P.Refused(f"part {name}: hand_parts.py gate exit {rc}: {log[-300:]}")
    if code and mirror:
        code = mirror_part(a, plan, part, attempts, base)
    if code:
        gen = {k: v for k, v in (part.get("generated") or {}).items() if k not in ("route", "mirror_of", "accessories")}
        part["generated"] = {**gen, "attempts": attempts}
    _RESULT[name] = code
    return code


def wrist_plane(root, part):
    """The hand's wrist plane in the generated GLB's own frame, as paint_loop --coverage-plane takes it
    (point, normal; the hand on the side away from the normal), from the passing gate report's
    registration (anchor = s R p + t). None when there is no wrist or no passing gate report."""
    np = _np()
    att = [x for x in (part.get("generated") or {}).get("attempts", []) if x.get("gate_exit") == 0]
    gp = root / "gen" / part["name"] / f"gate_{att[-1]['attempt']}.json" if att else None
    if "wrist" not in part or gp is None or not gp.is_file():
        return None
    try:
        M = np.array(json.loads(gp.read_text())["register"]["matrix"], float)
    except (OSError, ValueError, KeyError):
        return None
    A = M[:3, :3]
    s = float(np.cbrt(abs(np.linalg.det(A))))
    R = A / s
    rim, n = np.array(part["wrist"]["rim"], float), np.array(part["wrist"]["normal"], float)
    p = R.T @ (rim - M[:3, 3]) / s
    q = R.T @ n
    return [round(float(x), 6) for x in (*p, *(q / np.linalg.norm(q)))]


def paint_part(a, plan, part, base):
    """mesh-texture-paint on one generated part (hands: --kind object) into paint/<name>/."""
    P = pv()
    if not PAINT_LOOP.is_file():
        raise P.Refused("mesh-texture-paint is not installed beside this skill (paint_loop.py paints the parts)")
    root = a.plan.parent
    name = part["name"]
    glb = root / part["generated"]["glb"]
    vd = root / (part["views"].get("dir") or f"views/{name}")
    hand = part["region"] in SIDE
    cmd = [sys.executable, str(PAINT_LOOP), str(glb), "--concept", str(vd), "--sheet", str(vd / "sheet.png"),
           "--out", str(root / "paint" / name), "--kind", "object" if hand else "character",
           "--subject", f"{SIDE[part['region']]} hand and forearm" if hand else "character's head",
           "--max-off-palette", str(MAX_OFF_PALETTE), "--coverage-for", "part",
           "--backend", pv().backend_of(a)]
    if hand:     # the hand job's own bake streaks the forearm grey and tints the palm olive; shown as context the
        cmd += ["--prior", ""]       # model continues them and redraws steep views: the nearest painted colour
        plane = wrist_plane(root, part)
        if plane:    # report.json coverage_plane: the hand alone, without the stub the sleeve hides
            cmd += ["--coverage-plane", *map(str, plane)]
    fwd = pv().forwarded_server(a.server, base)
    if fwd:
        cmd += ["--server", fwd]
    P.wait_idle(base, a.wait_idle)
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode == 3 and "every try failed a gate" in r.stderr:
        # the server answered and every paint was refused (clay handed back, a navy palm, a collage): the part keeps its
        # generated texture (assemble_hands takes generated.glb) rather than a wrong one
        print(f"{name}: no painted view passed the gates; the generated texture stays", file=sys.stderr)
        part["generated"].pop("painted", None)
        part["generated"]["paint"] = {"status": "unpainted", "reason": "every paint try failed a gate",
                                      "report": f"paint/{name}/report.json"}
        return 0
    if r.returncode != 0:
        raise P.JobFailed(f"paint_loop exit {r.returncode} on {name}: {r.stderr[-400:]}")
    stem = glb.stem
    part["generated"]["painted"] = f"paint/{name}/{stem}_painted.glb"
    part["generated"].pop("paint", None)
    return 0


# ---------------------------------------------------------------------------------------- selftest
def _synthetic(tmp):
    """A plan with one hand part over a synthetic clean front view: a skin forearm leaving a teal sleeve,
    a palm and four fingers on a grey background stripe (cloth seen between the fingers)."""
    np = _np()
    from PIL import Image, ImageDraw
    upp = 0.001
    off = [512.0, 512.0]
    a = np.array([0.55, 0.83, 0.0])
    a /= np.linalg.norm(a)
    rim = np.array([-0.25, 0.10, 0.0])
    rf = 0.019
    wrist = {"tip": [-0.37, -0.08, 0.0], "axis": a.round(5).tolist(), "rim": rim.tolist(), "normal": a.round(5).tolist(),
             "bottom": (rim + a * 1.8 * rf).round(5).tolist(), "r_fore": rf, "r_sleeve": 0.038, "rim_threshold": 0.0285,
             "plane": "perpendicular", "tilt_deg": 0.0, "sectors": 16}
    px = lambda p: (off[0] + p[0] / upp, off[1] - p[1] / upp)
    im = Image.new("RGB", (1024, 1024))
    d = ImageDraw.Draw(im)
    d.rectangle([60, 640, 420, 700], fill=(110, 110, 110))                        # cloth behind the fingers
    d.line([px(rim + a * 0.12), px(rim)], fill=(40, 170, 190), width=76)            # sleeve
    hand = rim - a * 0.10
    d.line([px(rim), px(hand)], fill=(214, 160, 125), width=36)                    # forearm
    d.ellipse([px(hand)[0] - 40, px(hand)[1] - 40, px(hand)[0] + 40, px(hand)[1] + 40], fill=(230, 120, 40))
    tipdir = -a
    side = np.array([a[1], -a[0], 0.0])
    for k in range(4):
        s = hand + side * (-0.025 + 0.017 * k)
        d.line([px(s), px(s + tipdir * 0.07)], fill=(214, 160, 125), width=11)
    rgb = np.asarray(im)
    L = 200
    c = px(rim - a * 0.06)
    box = [int(c[0] - L / 2), int(c[1] - L / 2), int(c[0] - L / 2) + L, int(c[1] - L / 2) + L]
    keep_full = (np.abs(rgb.astype(int) - [40, 170, 190]).sum(2) > 30) & (rgb.max(2) > 0) & \
        (np.abs(rgb.astype(int) - [110, 110, 110]).sum(2) > 30)
    part = {"name": "hand_r", "source": "generate", "region": "hand.R", "preset": "Template",
            "prompt_hint": "a fingerless orange glove", "wrist": wrist, "seam": {"mode": "overlap"},
            "views": {"source": "clean-views", "box_side_px": L, "boxes": {v: box for v in VIEWS},
                      "hidden": {"view": "left", "mirror_of": "right"}}}
    plan = {"schema": "parts/1", "character": "courier", "tier": "fine",
            "anchor": {"frame": {"units_per_px": upp, "offset_px": {v: off for v in VIEWS}}}, "parts": [part]}
    return plan, part, rgb, keep_full, box


def _hand_picture(watch=False):
    """A 1024 px hand on black (forearm from the rim at the top, palm, four fingers), its (rim, tip)."""
    np = _np()
    from PIL import Image, ImageDraw
    im = Image.new("RGB", (1024, 1024))
    d = ImageDraw.Draw(im)
    d.line([(560, 80), (500, 470)], fill=(214, 160, 125), width=150)                 # forearm
    d.rectangle([420, 430, 590, 560], fill=(30, 30, 34))                              # strap
    d.ellipse([380, 500, 640, 760], fill=(230, 120, 40))                              # glove
    for k in range(4):
        d.line([(420 + 55 * k, 700), (400 + 60 * k, 930)], fill=(214, 160, 125), width=38)
    if watch:
        d.rectangle([450, 440, 560, 550], fill=(120, 140, 150))                       # a watch face
        d.rectangle([470, 465, 540, 525], fill=(20, 200, 120))
    return np.asarray(im).copy(), [np.array([560.0, 80.0]), np.array([470.0, 940.0])]


def selftest_accessories():
    """accessory_diff: the opposite hand drawn as this one's mirror reads near zero (also moved and scaled
    5 %, laid back by the frame), other finger poses lie outside the wrist zone, and a watch on one
    wrist is the largest patch, on the watch."""
    np = _np()
    from PIL import Image
    a, (rim, tip) = _hand_picture()
    d = np.array([500.0 - 560.0, 470.0 - 80.0])
    fa = {"rim": rim, "tip": tip, "dir": d / np.linalg.norm(d), "px_per_unit": 1.0}
    b = a[:, ::-1].copy()                       # the other hand: its picture is this one's mirror
    same = accessory_diff(a, fa, b[:, ::-1], fa)
    moved = np.asarray(Image.fromarray(b).resize((1075, 1075), Image.BILINEAR))[30:1054, 20:1044][:, ::-1]
    mv = lambda q: np.array([1023 - ((1023 - q[0]) * 1.05 - 20), q[1] * 1.05 - 30])
    fm = {"rim": mv(rim), "tip": mv(tip), "dir": fa["dir"], "px_per_unit": 1.05}
    moved_d = accessory_diff(a, fa, moved, fm)
    w, _ = _hand_picture(watch=True)
    watch = accessory_diff(w, fa, b[:, ::-1], fa)
    fingers = a.copy()
    fingers[760:1000] = np.roll(fingers[760:1000], 40, axis=1)          # fingers posed differently
    posed = accessory_diff(fingers, fa, b[:, ::-1], fa)
    on_watch = watch["at"] is not None and 440 <= watch["at"][0] <= 570 and 430 <= watch["at"][1] <= 560
    return {"accessories: a mirror pair reads near zero": same["share"] <= 0.02,
            "accessories: moved and scaled 5 %, laid back by the frame": moved_d["share"] <= 0.04,
            "accessories: other finger poses lie outside the zone": posed["share"] <= 0.02,
            "accessories: a watch on one wrist is the largest patch, on the watch": on_watch
            and watch["share"] > 5 * max(same["share"], moved_d["share"], posed["share"], 0.01)}


def _tiny_glb(path, x0=0.0):
    """A GLB of one tetrahedron (positions, indices): the route test's stand-in for a job's output."""
    import struct
    np = _np()
    V = (np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 1]], np.float32) * 0.9 - 0.45 + [x0, 0, 0]).astype(np.float32)
    F = np.array([[0, 2, 1], [0, 1, 3], [0, 3, 2], [1, 2, 3]], np.uint32)
    body = V.tobytes() + F.tobytes()
    gl = {"asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": [0]}], "nodes": [{"mesh": 0}],
          "meshes": [{"primitives": [{"attributes": {"POSITION": 0}, "indices": 1, "mode": 4}]}],
          "accessors": [{"bufferView": 0, "componentType": 5126, "count": 4, "type": "VEC3",
                         "min": V.min(0).tolist(), "max": V.max(0).tolist()},
                        {"bufferView": 1, "componentType": 5125, "count": 12, "type": "SCALAR"}],
          "bufferViews": [{"buffer": 0, "byteOffset": 0, "byteLength": 48}, {"buffer": 0, "byteOffset": 48, "byteLength": 48}],
          "buffers": [{"byteLength": len(body)}]}
    js = json.dumps(gl).encode()
    js += b" " * (-len(js) % 4)
    Path(path).write_bytes(struct.pack("<III", 0x46546C67, 2, 12 + 8 + len(js) + 8 + len(body)) +
                           struct.pack("<II", len(js), 0x4E4F534A) + js + struct.pack("<II", len(body), 0x004E4942) + body)


def selftest_mirror_route(root):
    """generate_part with the job and the gate stubbed: the right hand fails every seed, the left passes;
    in either order the right hand takes the mirror route (the left mirrored by hand_parts.py mirror, gated,
    recorded route mirrored with an attempt and gate report wrist_plane reads), the left is generated once;
    --part hand_r alone mirrors a left hand that passed before and generates nothing else; with no
    passing left hand the right fails; the left is never mirrored back."""
    import types
    np = _np()
    P = pv()
    checks = {}
    real = (P.run_client, P.wait_idle, P.unique_copy, globals()["gate_hand"], globals()["hand_faces"])
    calls = []
    sys.path.insert(0, str(HAND_PARTS.parent))
    import part_math as pmx

    def fake_client(_tpl, out, _up, sets, *_a, **_k):
        prefix = next(x.split("=", 1)[1] for x in sets if x.startswith("322.filename_prefix="))
        calls.append(prefix)
        Path(out).mkdir(parents=True, exist_ok=True)
        g = Path(out) / (prefix.split("/")[-1] + "_00001.glb")
        _tiny_glb(g, x0=0.02)
        return {"outputs": [str(g)], "elapsed_seconds": 1.0}

    def fake_gate(_plan, name, glb, out_json, left_ok=True):
        glb = Path(glb)
        V = pmx.read_glb(str(glb))["V"]
        mirrored = bool(glb.name.endswith("_mirrored.glb") and V[:, 0].mean() > 0.1)
        ok = (name == "hand_l" and left_ok) or (name == "hand_r" and mirrored)
        gates = [{"name": "generation.collapsed", "value": 0.97 if ok else 0.6, "pass": ok}]
        Path(out_json).write_text(json.dumps({"schema": "gate/1", "pass": ok, "gates": gates,
                                              "register": {"matrix": np.eye(4).tolist()} if ok else None}))
        return (0 if ok else 2), ""

    def plan_at(rt):
        rt.mkdir(parents=True, exist_ok=True)
        parts = []
        for name, region, hid in (("hand_r", "hand.R", ("left", "right")), ("hand_l", "hand.L", ("right", "left"))):
            vd = rt / "views" / name
            vd.mkdir(parents=True, exist_ok=True)
            for v in VIEWS:
                (vd / f"{v}.png").write_bytes(b"png")
            parts.append({"name": name, "source": "generate", "region": region, "preset": "Template",
                          "wrist": {"rim": [0.0, 0.1, 0.0], "normal": [0.0, 1.0, 0.0]},
                          "views": {"dir": f"views/{name}", "hidden": {"view": hid[0], "mirror_of": hid[1]}}})
        return {"schema": "parts/1", "character": "courier", "tier": "fine", "anchor": {"glb": "a.glb"}, "parts": parts}

    def run(rt, order, part=None, plan=None, left_ok=True):
        _RESULT.clear()
        calls.clear()
        plan = plan or plan_at(rt)
        a = types.SimpleNamespace(plan=rt / "c.parts.json", hand_seeds=2, wait_idle=0, server=None, timeout=60,
                                  hand_ratio=0.2, part=part)
        globals()["gate_hand"] = lambda pl, n, g, o: fake_gate(pl, n, g, o, left_ok)
        hands = {p["name"]: p for p in plan["parts"]}
        codes = {n: generate_part(a, plan, hands[n], False, "http://x") for n in order}
        return plan, hands, codes

    try:
        P.run_client, P.wait_idle = fake_client, (lambda *_a, **_k: None)
        P.unique_copy = lambda src, d, stem: Path(src)
        globals()["hand_faces"] = lambda *_a, **_k: 2000
        for order in (("hand_r", "hand_l"), ("hand_l", "hand_r")):
            rt = root / "_".join(order)
            plan, hands, codes = run(rt, order)
            g = hands["hand_r"]["generated"]
            tag = " then ".join(order)
            checks[f"mirror route ({tag}): both hands pass"] = codes == {"hand_r": 0, "hand_l": 0}
            checks[f"mirror route ({tag}): route, source and attempt"] = (
                g.get("route") == "mirrored" and g.get("mirror_of") == "hand_l" and g["glb"] == "gen/hand_r/hand_r.glb"
                and g["attempts"][-1]["attempt"] == "mirrored" and g["attempts"][-1]["gate_exit"] == 0
                and [x["gate_exit"] for x in g["attempts"][:-1]] == [2, 2]
                and hands["hand_l"]["generated"]["route"] == "generated")
            checks[f"mirror route ({tag}): the left hand is generated once"] = sorted(calls) == sorted(
                ["parts/courier_hand_r_0", "parts/courier_hand_r_1", "parts/courier_hand_l_0"])
            checks[f"mirror route ({tag}): wrist_plane reads the mirrored gate"] = wrist_plane(rt, hands["hand_r"]) is not None
            checks[f"mirror route ({tag}): accessories recorded"] = "flagged" in (g.get("accessories") or {})
        rt = root / "hand_r_then_hand_l"
        before = run(rt, ("hand_r", "hand_l"))[0]
        plan, hands, codes = run(rt, ("hand_r",), part="hand_r", plan=json.loads(json.dumps(before)))
        checks["mirror route: --part hand_r mirrors an earlier left hand, no left job"] = (
            codes == {"hand_r": 0} and calls == ["parts/courier_hand_r_0", "parts/courier_hand_r_1"]
            and hands["hand_r"]["generated"]["route"] == "mirrored")
        rt = root / "none"
        plan, hands, codes = run(rt, ("hand_r", "hand_l"), left_ok=False)
        checks["mirror route: no passing hand, both fail, nothing mirrored"] = (
            codes == {"hand_r": 2, "hand_l": 2} and "route" not in hands["hand_r"]["generated"]
            and "route" not in hands["hand_l"]["generated"] and len(calls) == 4)
        rt = root / "solo"
        plan, hands, codes = run(rt, ("hand_r",), part="hand_r")
        checks["mirror route: --part hand_r with no left generation fails"] = codes == {"hand_r": 2} and len(calls) == 2
    finally:
        P.run_client, P.wait_idle, P.unique_copy = real[:3]
        globals()["gate_hand"], globals()["hand_faces"] = real[3], real[4]
        _RESULT.clear()
    return checks


def selftest() -> int:
    """_selftest with no project configuration in reach (GAME_ASSETS_ROOT on an empty folder)."""
    import tempfile
    saved = {k: os.environ.pop(k) for k in list(os.environ) if k.startswith("GAME_ASSETS_")}
    with tempfile.TemporaryDirectory() as empty:
        os.environ["GAME_ASSETS_ROOT"] = empty
        try:
            return _selftest()
        finally:
            os.environ.pop("GAME_ASSETS_ROOT", None)
            os.environ.update(saved)


def _selftest() -> int:
    np = _np()
    from scipy import ndimage as ndi
    P = pv()
    checks = {}
    with tempfile.TemporaryDirectory() as td:
        plan, part, rgb, keep_full, box = _synthetic(Path(td))
        crop = P.crop_box(rgb, box)
        keep = P.crop_box(keep_full, box)
        colour = forearm_colour(plan, part, "front", crop, keep)
        checks["forearm_colour_is_skin"] = colour is not None and np.abs(colour - [214, 160, 125]).max() < 12
        guide, sil, prior = build_guide(plan, part, "front", crop, keep, colour)
        checks["prior_fills_under_the_sleeve"] = prior.sum() > 200
        teal = np.abs(guide.astype(int) - [40, 170, 190]).sum(2) < 30
        checks["no_sleeve_in_guide"] = not teal.any()
        bottom_px = project(plan, part, "front", np.asarray(part["wrist"]["bottom"])[None])[0]
        pr = np.argwhere(prior)
        a2 = np.asarray(project(plan, part, "front", np.asarray(part["wrist"]["bottom"])[None] +
                                np.asarray(part["wrist"]["axis"])[None] * 0.01)[0]) - bottom_px
        a2 /= np.linalg.norm(a2)
        reach = (pr[:, ::-1] + 0.5 - bottom_px) @ a2
        checks["prior_ends_flat_at_the_bottom"] = reach.max() <= 2.5
        g1024, s1024 = P.upscale(guide), P.upscale(sil, mask=True)
        rng = np.random.default_rng(1)
        tex = rng.integers(-50, 50, size=(1024, 1024, 1))
        ideal = np.where(s1024[..., None], np.clip(g1024.astype(int) + tex, 25, 255), 0).astype(np.uint8)
        cloth = np.abs(g1024.astype(int) - [110, 110, 110]).sum(2) < 40
        ideal[cloth] = 0                         # the redraw drops the cloth between the fingers
        gates, _ = view_gates(ideal, g1024, s1024, 5.0, "front")
        checks["ideal_passes_band_gates"] = all(x["pass"] for x in gates)
        grown = ndi.binary_dilation(s1024, iterations=30) & ~s1024
        fat = ideal.copy()
        fat[grown] = (200, 150, 120)
        gates_f, _ = view_gates(fat, g1024, s1024, 5.0, "front")
        checks["a fattened redraw fails inside"] = not gates_f[0]["pass"]
        stub = corridor(P.upscale(prior, mask=True), 40)
        gates_s, _ = view_gates(fat, g1024, s1024, 5.0, "front", P.upscale(prior, mask=True), stub)
        checks["the stub corridor does not excuse a fat hand"] = not gates_s[0]["pass"]
        wide = ideal.copy()
        wide[stub & ~s1024] = (200, 150, 120)
        gates_w, _ = view_gates(wide, g1024, s1024, 5.0, "front", P.upscale(prior, mask=True), stub)
        checks["a forearm wider than the stub passes inside"] = gates_w[0]["pass"]
        half = ideal.copy()
        yy, xx = np.mgrid[0:1024, 0:1024]
        half[xx < 560] = 0
        gates_h, _ = view_gates(half, g1024, s1024, 5.0, "front")
        checks["a cut-off redraw fails cover"] = not gates_h[1]["pass"]
        recol = ideal.copy()
        orange = (np.abs(g1024.astype(int) - [230, 120, 40]).sum(2) < 60) & s1024
        recol[orange] = (120, 70, 40)
        gates_c, _ = view_gates(recol, g1024, s1024, 5.0, "front")
        checks["a recoloured glove fails colour"] = not gates_c[2]["pass"]
        clipped = clip_to_band(fat, s1024)
        disk = np.hypot(*np.mgrid[-CLIP_PX - 1:CLIP_PX + 2, -CLIP_PX - 1:CLIP_PX + 2]) <= CLIP_PX + 1
        checks["clip_to_band"] = not (clipped.max(2) > 0)[~ndi.binary_dilation(s1024, disk)].any() \
            and (clipped.max(2) > 0).sum() > (ideal.max(2) > 0).sum()
        m = hand_silhouette(ideal)
        lab, n = ndi.label(m)
        checks["finger gaps stay open"] = n >= 1 and not m[cloth & ~ndi.binary_dilation(~cloth, iterations=3)].any()
        p = prompt_for(part, "left")
        checks["prompt"] = "right hand" in p and "left side" in p and "orange glove" in p and "{" not in p
        ph, ph0 = prompt_for(part, "left", "p-h3", refs=1), prompt_for(part, "left", "p-h3", refs=0)
        checks["prompt_p_h3"] = all(x.startswith("Edit <Picture 1>: ") and x.endswith(".") and "{" not in x
                                    and "right hand" in x and "left side" in x and "orange glove" in x
                                    and "gaps of pure black" in x and "cut off flat" in x and "no sleeve" in x
                                    for x in (ph, ph0)) \
            and "<Picture 2>" in ph and "<Picture 2>" not in ph0 and ph.count(". ") == 0
        refs = P.redraw_refs("p-h3", "view", Path("guide_left.png"), Path("c_left_black.png"))
        checks["hand_refs_per_backend"] = refs == [Path("c_left_black.png")] \
            and P.redraw_refs("qwen", "view", Path("guide_left.png"), Path("c_left_black.png")) == [Path("guide_left.png")] \
            and P.PH3_REF_DEFAULT == "guide" \
            and P.redraw_refs("p-h3", P.PH3_REF_DEFAULT, Path("guide_left.png"), Path("c_left_black.png")) == []
        if P.backend_config().cloud_client() is not None:    # fal-qwen redraws a hand as qwen does
            checks["hand_fal_qwen_as_qwen"] = prompt_for(part, "left", "fal-qwen") == p \
                and P.redraw_refs("fal-qwen", "view", Path("guide_left.png"), Path("c_left_black.png")) == [Path("guide_left.png")]
        sets = seed_sets(2)
        checks["seed_sets"] = seed_sets(0) == [] and len(sets) == 4 and all(s.split("=")[0].endswith(".seed") for s in sets) \
            and len({s.split("=")[1] for s in sets}) >= 2
        checks["hand_parts_beside"] = HAND_PARTS.is_file()
        import struct
        gl = {"asset": {"version": "2.0"}, "buffers": [{"byteLength": 0}],
              "accessors": [{"count": 30, "componentType": 5126, "type": "VEC3"}, {"count": 3000, "componentType": 5125, "type": "SCALAR"}],
              "meshes": [{"primitives": [{"attributes": {"POSITION": 0}, "indices": 1}]}]}
        js = json.dumps(gl).encode()
        js += b" " * (-len(js) % 4)
        blob = struct.pack("<III", 0x46546C67, 2, 12 + 8 + len(js)) + struct.pack("<II", len(js), 0x4E4F534A) + js
        gp = Path(td) / "a.glb"
        gp.write_bytes(blob)
        checks["glb_triangles"] = glb_triangles(gp) == 1000
        # paint_part: the palette gate is passed; every try refused keeps the generated texture, recorded
        import types
        seen, real_run, real_wait = [], subprocess.run, P.wait_idle
        np = _np()
        th = math.radians(90)          # the registration: s 2, 90 degrees about Y, a shift
        Rm = np.array([[math.cos(th), 0, math.sin(th)], [0, 1, 0], [-math.sin(th), 0, math.cos(th)]])
        Mx = np.eye(4)
        Mx[:3, :3], Mx[:3, 3] = 2.0 * Rm, [0.1, 0.2, 0.3]
        (Path(td) / "gen" / "hand_r").mkdir(parents=True, exist_ok=True)
        (Path(td) / "gen" / "hand_r" / "gate_1.json").write_text(json.dumps({"register": {"matrix": Mx.tolist()}}))
        pp = {"name": "hand_r", "region": next(iter(SIDE)), "views": {"dir": "views/hand_r"},
              "wrist": {"rim": [0.5, 0.4, 0.3], "normal": [0.0, 0.6, 0.8]},
              "generated": {"glb": "gen/hand_r.glb", "painted": "paint/hand_r/old_painted.glb",
                            "attempts": [{"attempt": 0, "gate_exit": 2}, {"attempt": 1, "gate_exit": 0}]}}
        wp = wrist_plane(Path(td), pp)
        back = None if wp is None else (Mx[:3, :3] @ np.array(wp[:3]) + Mx[:3, 3], Rm @ np.array(wp[3:]))
        checks["wrist_plane"] = (back is not None and np.allclose(back[0], [0.5, 0.4, 0.3], atol=1e-5)
                                 and np.allclose(back[1], [0.0, 0.6, 0.8], atol=1e-5)
                                 and wrist_plane(Path(td), {**pp, "generated": {"attempts": [{"attempt": 0, "gate_exit": 2}]}}) is None)
        args = types.SimpleNamespace(plan=Path(td) / "plan.json", server=None, wait_idle=0)
        try:
            P.wait_idle = lambda *_a, **_k: None
            subprocess.run = lambda cmd, **_k: (seen.append(cmd) or types.SimpleNamespace(
                returncode=3, stdout="", stderr="no view was painted: every try failed a gate (report.json, views/)"))
            code = paint_part(args, {}, pp, "http://x") if PAINT_LOOP.is_file() else 0
            pq = json.loads(json.dumps(pp))
            if PAINT_LOOP.is_file():
                paint_part(types.SimpleNamespace(plan=args.plan, server=None, wait_idle=0, backend="p-h3"), {}, pq, "http://x")
                proj = Path(td) / "proj"           # an address from .game-assets/local.toml is not handed on
                (proj / ".game-assets").mkdir(parents=True)
                (proj / ".game-assets" / "local.toml").write_text('[comfyui]\nserver_url = "http://x"\n')
                empty, os.environ["GAME_ASSETS_ROOT"] = os.environ["GAME_ASSETS_ROOT"], str(proj)
                url = os.environ.pop("COMFYUI_SERVER_URL", None)
                try:
                    paint_part(types.SimpleNamespace(plan=args.plan, server=None, wait_idle=0, backend="qwen"), {},
                               json.loads(json.dumps(pp)), "http://x")
                finally:
                    os.environ["GAME_ASSETS_ROOT"] = empty
                    if url is not None:
                        os.environ["COMFYUI_SERVER_URL"] = url
        finally:
            subprocess.run, P.wait_idle = real_run, real_wait
        checks["paint_part_gate_and_unpainted"] = not PAINT_LOOP.is_file() or (
            code == 0 and seen and seen[0][seen[0].index("--max-off-palette") + 1] == str(MAX_OFF_PALETTE)
            and seen[0][seen[0].index("--coverage-plane") + 1:][:6] == [str(x) for x in wp]
            and "painted" not in pp["generated"] and pp["generated"]["paint"]["status"] == "unpainted"
            and seen[0][seen[0].index("--backend") + 1] == P.DEFAULT_BACKEND
            and P.DEFAULT_BACKEND == "qwen" and seen[1][seen[1].index("--backend") + 1] == "p-h3"
            and seen[0][seen[0].index("--server") + 1] == "http://x" and "--server" not in seen[2])
        rep = P.report(gates, part="hand_r", **P.backend_record(types.SimpleNamespace(backend="p-h3")))
        P.contract_out("hand_views__views.gate.json", rep)
        checks.update(selftest_accessories())
        checks.update(selftest_mirror_route(Path(td) / "route"))
    checks = {k: bool(v) for k, v in checks.items()}
    ok = all(checks.values())
    print(json.dumps({"checks": checks, "pass": ok}))
    return 0 if ok else 2


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv in (["--selftest"], ["selftest"]):
        return selftest()
    print(__doc__.split("\n\n")[0] + "\nusage: hand_views.py --selftest  (the commands are part_views.py's)",
          file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
