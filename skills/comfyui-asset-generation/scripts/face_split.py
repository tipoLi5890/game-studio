#!/usr/bin/env python3
"""face_split.py — the face cut that layer_split.py (the Unity route) and cubism_psd.py (the
Cubism PSD) share: the source check, the eye's opening, white and iris, the head underpaint and
the gates on them. Both scripts import it, so the two routes are cut from the same masks.

  face_split.py check KEYED.png --view front|side [--out DIR]    the source check alone
  face_split.py --selftest          offline: synthetic eyes and heads, a pass and a fail per gate

What it holds:
  source_check   gate source.face, before any fill is queued: the head box side >= 0.22 of the
                 canvas height (an iris needs the pixels), both eyes found on a front view (one on
                 a side view), neither covered by hair. A refusal carries a reason code:
                 head_small, eyes_missing, eyes_covered.
  eye_parts      per eye patch, at canvas resolution: the opening (the white and the iris the lids
                 leave showing), the white drawn whole under the iris, the iris completed under
                 the lids (an ellipse fitted to its edge against the white, the hidden pixels
                 copied from their mirror images), and how far the iris may travel (85 % of it
                 still showing, all of it under the eye patch).
  underpaint     the head layer painted skin under the eye and mouth patches: the blank-face fill
                 where it passed, else the skin round the patches spread in.
  brow_parts     the brows: what the bald fill draws and the blank-face fill does not, above the eyes.
  local_blank    a blank face made from the bald fill, for a head the model redraws when asked for one.
  blank_gate     gate fill.blank: the blank-face fill draws skin where the eyes and mouth were.
  between        gate fill.between: a half state changes what its full state changes, and is neither end.
  face_under     gate split.face_under and the largest safe feature shift.
  iris_gate      gate split.iris.

Exit codes: 0 pass; 1 usage error or a refused input; 2 the check failed (check: a verdict;
layer_split.py fills refuses the same source with exit 1) or the selftest failed; 3 an unreadable
input.
"""
from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path

if __name__ == "__main__":            # one instance, however the module is reached
    sys.modules.setdefault("face_split", sys.modules[__name__])

HERE = Path(__file__).resolve().parent
HEAD_SIDE_MIN = 0.22      # the head box's side as a share of the canvas height
EYE_PAIR_MIN = 0.45       # the smaller eye's white as a share of the larger one's: less is covered
SHIFT_SEARCH = 0.06       # the largest feature shift searched, in head widths
FACE_UNDER_MAX = 0.02     # share of the drawn features the head layer may still show at that shift
FACE_COVER_MAX = 0.02     # share of the patches' area: head-layer drawing (an outline, the nose) a moved patch hides
BLANK_MIN = 0.9           # share of the drawn eyes and mouth the blank-face fill paints skin
FEATURE_INSIDE_MIN = 0.995  # share of each shifted feature that stays on the head layer
GAZE_GAP_MAX = 0.03       # share of that iris: eye white a downward look may uncover between it and the lid
IRIS_INSIDE_MIN = 0.98   # share of the iris showing at rest that lies in its opening
WHITE_COVER_MIN = 0.99    # share of the opening the eye white layer draws
GAZE_SHOWN_MIN = 0.85     # share of the iris showing at rest that still shows at the end of its travel


def _np():
    import numpy as np
    return np


def _ndi():
    from scipy import ndimage as ndi
    return ndi


def ls():
    if str(HERE) not in sys.path:
        sys.path.insert(0, str(HERE))
    import layer_split
    return layer_split


def hull_fill(m):
    """The convex hull of a mask, filled."""
    np = _np()
    from PIL import Image, ImageDraw
    ys, xs = np.nonzero(m)
    if len(xs) < 4:
        return m
    from scipy.spatial import ConvexHull
    pts = np.c_[xs, ys]
    try:
        h = ConvexHull(pts)
    except Exception:
        return m
    im = Image.new("L", (m.shape[1], m.shape[0]), 0)
    ImageDraw.Draw(im).polygon([tuple(map(float, pts[i])) for i in h.vertices], fill=1)
    return np.asarray(im).astype(bool) | m


# ------------------------------------------------------------------------------------ helpers
def shifted(m, dx, dy):
    """A mask or picture moved by whole pixels, empty where nothing moved in."""
    np = _np()
    out = np.zeros_like(m)
    H, W = m.shape[:2]
    dx, dy = int(dx), int(dy)
    if abs(dx) >= W or abs(dy) >= H:
        return out
    out[max(dy, 0):H + min(dy, 0), max(dx, 0):W + min(dx, 0)] = \
        m[max(-dy, 0):H + min(-dy, 0), max(-dx, 0):W + min(-dx, 0)]
    return out


def spread(img, known, todo):
    """The picture with the pixels of `todo` filled from the `known` pixels only (normalised
    convolution, finest scale first), opaque. -> (picture, the pixels nothing reached)."""
    np, ndi = _np(), _ndi()
    out = img.copy()
    if not todo.any() or not known.any():
        return out, todo.copy()
    ty, tx = np.nonzero(todo)
    pad = 200                                   # a window round the pixels to fill
    y0, y1 = max(ty.min() - pad, 0), min(ty.max() + pad + 1, img.shape[0])
    x0, x1 = max(tx.min() - pad, 0), min(tx.max() + pad + 1, img.shape[1])
    sub = out[y0:y1, x0:x1]
    kn, left = known[y0:y1, x0:x1], todo[y0:y1, x0:x1].copy()
    kf = kn.astype(np.float32)
    for sig in (1.5, 3, 6, 12, 24, 48, 96):
        w = ndi.gaussian_filter(kf, sig)
        ok = left & (w > 1e-3)
        if ok.any():
            for c in range(3):
                v = ndi.gaussian_filter(np.where(kn, sub[..., c], 0).astype(np.float32), sig)
                sub[..., c][ok] = (v / np.maximum(w, 1e-6))[ok]
            sub[..., 3][ok] = 255
            left &= ~ok
        if not left.any():
            break
    rest = np.zeros_like(todo)
    rest[y0:y1, x0:x1] = left
    return out, rest


# -------------------------------------------------------------------------------- source check
def find_eyes(S, A, box):
    """The eye whites inside the head box: bright, low-chroma islands inside the silhouette with a
    dark stroke beside them (a lash line, an iris), clustered per eye. -> [{x, y, px, box}], largest
    first. A fringe over an eye leaves its white small or missing."""
    np, ndi = _np(), _ndi()
    L = ls()
    H, W = A.shape
    x0, y0, x1, y1 = (int(v) for v in box)
    side = max(x1 - x0, y1 - y0)
    inb = np.zeros_like(A)
    inb[max(y0, 0):max(y1, 0), max(x0, 0):max(x1, 0)] = True
    head = A & inb
    area = max(int(head.sum()), 1)
    rgb = S[..., :3]
    mx, mn = rgb.max(-1), rgb.min(-1)
    lum = L.luma(rgb)
    inner = ndi.binary_erosion(A, iterations=max(3, int(0.02 * side)))
    white = head & inner & (mn > 175) & (mx - mn < 50)
    dark = ndi.binary_dilation(A & (lum < 100), iterations=max(2, int(0.012 * side)))
    lab, n = ndi.label(white)
    keep = np.zeros_like(A)
    for k, sl in enumerate(ndi.find_objects(lab), 1):
        m = lab[sl] == k
        px = int(m.sum())
        if px < max(4, 0.0003 * area) or px > 0.05 * area:      # a speck, or white hair or a hood
            continue
        if (m & dark[sl]).sum() < 0.15 * px:
            continue
        keep[sl] |= m
    lab, n = ndi.label(ndi.binary_dilation(keep, iterations=max(3, int(0.03 * side))))
    out = []
    for k, sl in enumerate(ndi.find_objects(lab), 1):
        m = (lab[sl] == k) & keep[sl]
        ys, xs = np.nonzero(m)
        if not len(ys):
            continue
        out.append({"x": float(xs.mean() + sl[1].start), "y": float(ys.mean() + sl[0].start), "px": int(m.sum()),
                    "box": [int(xs.min() + sl[1].start), int(ys.min() + sl[0].start),
                            int(xs.max() + sl[1].start) + 1, int(ys.max() + sl[0].start) + 1]})
    return sorted(out, key=lambda e: -e["px"])


REDRAW = {
    "head_small": "draw the character with a larger head in the frame (a closer crop or a taller head): "
                  "an iris needs the pixels",
    "eyes_missing": "draw the eyes fully open with their whites showing, the face turned to the camera",
    "eyes_covered": "draw the fringe clear of both eyes and brows: an eye under hair cannot be cut out",
}


def source_check(S, A, view):
    """gate source.face on the keyed source: the head box side >= HEAD_SIDE_MIN of the canvas
    height, both eyes found on a front view (one on a side view), neither covered. The gate's
    `reason` is the refusal's code, `hint` what to redraw."""
    np = _np()
    L = ls()
    H, W = A.shape
    box = L.head_box(A, W, H)
    side = max(box[2] - box[0], box[3] - box[1])
    share = side / H
    eyes = find_eyes(S, A, box)
    rows = np.nonzero(A.any(1))[0]
    y_top = int(rows[0])
    hh = max(side / 1.2 - 16 / 1.2, 1.0)                  # head_box grows the head by a fifth
    band = [e for e in eyes if y_top + 0.25 * hh <= e["y"] <= y_top + 0.95 * hh]
    reason = None
    want = 2 if view == "front" else 1
    found = band[:want]
    if share < HEAD_SIDE_MIN:
        reason = "head_small"
    elif len(band) < want:
        reason = "eyes_covered" if view == "front" and len(band) == 1 else "eyes_missing"
    elif view == "front":
        cx = (box[0] + box[2]) / 2
        pairs = [(a, b) for i, a in enumerate(band[:4]) for b in band[i + 1:4]
                 if (a["x"] - cx) * (b["x"] - cx) < 0 and abs(a["y"] - b["y"]) <= 0.15 * hh]
        if not pairs:
            reason = "eyes_covered"
        else:
            a, b = max(pairs, key=lambda p: p[0]["px"] + p[1]["px"])
            found = [a, b]
            if min(a["px"], b["px"]) < EYE_PAIR_MIN * max(a["px"], b["px"]):
                reason = "eyes_covered"
    g = ls().gate("source.face", round(share, 4), HEAD_SIDE_MIN, reason is None, head_box=[int(v) for v in box],
                  eyes=[{"x": round(e["x"], 1), "y": round(e["y"], 1), "px": e["px"]} for e in found],
                  eyes_wanted=want, view=view)
    if reason:
        g["reason"], g["hint"] = reason, REDRAW[reason]
        if reason != "head_small":
            g.pop("margin", None)             # the head is large enough: the eyes fail it
    return g


# ---------------------------------------------------------------------------------------- eyes
def iris_dark_top(core, cand, white):
    """An iris shaded dark towards the lid (a gradient from the lash's value down to a lit lower
    half) is found by its lit part only, cut flat above its widest row. The rest is what is drawn
    above that row inside the ellipse the lower half gives, on the rows where the white still
    shows beside it (above them it is lash). -> the iris seen."""
    np, ndi = _np(), _ndi()
    ys, xs = np.nonzero(core)
    if not len(ys):
        return core
    wid = core.sum(1)
    yw = int(np.argmax(wid))
    a, b = wid[yw] / 2.0, float(ys.max() - yw)
    if b < 2 or yw - ys.min() >= 0.6 * b:
        return core
    cx = float(np.nonzero(core[yw])[0].mean())
    yy, xx = np.mgrid[:core.shape[0], :core.shape[1]]
    ell = ((xx - cx) / a) ** 2 + ((yy - yw) / max(a, b)) ** 2 <= 1.0
    up = cand & ell & (yy < yw) & white.any(1)[:, None]
    lab, _ = ndi.label(core | up)
    return ndi.binary_fill_holes(np.isin(lab, np.unique(lab[core])))


def eye_parts(S, blank, em, view, dark_lim=90.0):
    """Per eye patch of `em` (canvas resolution): the opening, the white drawn whole and the iris
    completed. `blank` is the blank-face fill: what differs from it is drawn feature; dark_lim is
    the outline's luminance limit (an iris lighter than that is told from the lash by its colour).
    -> ([{side, comp, opening, white, white_img, iris, iris_seen, iris_img, centre, rx, ry, info}],
    notes). A front view needs two patches (R on screen left, then L), a side view one (near)."""
    np, ndi = _np(), _ndi()
    L = ls()
    notes = []
    lab, n = ndi.label(em)
    comps = sorted([lab == k for k in range(1, n + 1)], key=lambda m: -m.sum())
    comps = [m for m in comps if m.sum() > 0.15 * comps[0].sum()][:2] if comps else []
    comps.sort(key=lambda m: np.nonzero(m)[1].mean())
    if view == "front":
        if len(comps) != 2:
            return [], [f"eye layers: a front view needs two eye patches, found {len(comps)}"]
        names = ["R", "L"]
    else:
        comps = sorted(comps, key=lambda m: -m.sum())[:1]
        names = ["near"] * len(comps)
    rgb = S[..., :3]
    mx, mn = rgb.max(-1), rgb.min(-1)
    d = np.abs(rgb - blank[..., :3]).max(-1)
    drawn = (blank[..., 3] > 127) & (S[..., 3] > 127)
    out = []
    for side, comp in zip(names, comps):
        ys, xs = np.nonzero(comp)
        y0, y1, x0, x1 = max(ys.min() - 4, 0), ys.max() + 5, max(xs.min() - 4, 0), xs.max() + 5
        sl = (slice(y0, y1), slice(x0, x1))
        c = comp[sl]
        ew = int(np.ptp(xs)) + 1
        lum = L.luma(rgb[sl])
        white = c & drawn[sl] & (mn[sl] > 175) & ((mx - mn)[sl] < 50) & (d[sl] > 20)
        cand = c & drawn[sl] & (d[sl] > 40) & ~white
        near_w = ndi.binary_dilation(white, iterations=2)

        def beside_white(m):                    # the largest piece of m that touches the white
            cl, cn = ndi.label(m)
            touching = [k for k in range(1, cn + 1) if (near_w & (cl == k)).any()]
            return (cl == max(touching, key=lambda k: int((cl == k).sum()))) if touching else None
        # the iris is the thickest piece of what is drawn there: a lash or a lid line is a band, and
        # an opening by a disc of 0.45 of the largest inscribed radius drops it
        dt = ndi.distance_transform_edt(cand)
        r = max(1.0, 0.45 * float(dt.max()))
        core = beside_white((ndi.distance_transform_edt(~(dt >= r)) <= r) & cand) if dt.max() >= 2 else None
        if white.sum() < 6 or core is None:
            notes.append(f"eye layers: no white and iris found in the {side} eye patch")
            return [], notes
        # an iris lighter than the outline is also told from the lash that touches it by its colour:
        # the lit pieces, with the pupil they enclose
        lit = beside_white(ndi.binary_opening(cand & (lum >= dark_lim), iterations=1))
        if lit is not None:
            lit = ndi.binary_fill_holes(lit)
            if lit.sum() >= 0.3 * core.sum():
                rr = min(int(round(r)), 2)
                core = ndi.binary_fill_holes((ndi.binary_dilation(lit, iterations=rr) & cand) | lit)
                core = iris_dark_top(core, cand, white)
        seen = ndi.binary_fill_holes(core)
        if seen.sum() < 12:
            notes.append(f"eye layers: the {side} iris is under 12 px")
            return [], notes
        info = {"method": "none", "seen_px": int(seen.sum()), "added_px": 0}
        # the iris edge against the white is its true outline; where a lid cuts it there is none
        rim = seen & ~ndi.binary_erosion(seen) & ndi.binary_dilation(white & ~seen, iterations=1)
        py, px = np.nonzero(rim)
        iy, ix = np.nonzero(seen)
        centre = np.array([ix.mean(), iy.mean()])
        full, img, fit, lid, below = seen.copy(), S[sl].copy(), None, None, None
        yy, xx = np.mgrid[:c.shape[0], :c.shape[1]]
        if len(px) >= 12:
            keep = np.ones(len(px), bool)
            for _ in range(4):                 # trim what is not the outline (a lash end on the white)
                if keep.sum() < 8:
                    fit = None
                    break
                fit = L.fit_ellipse(px[keep].astype(float), py[keep].astype(float))
                if fit is None:
                    break
                fc, a, b, th = fit
                R = np.array([[np.cos(th), -np.sin(th)], [np.sin(th), np.cos(th)]])
                uv = np.c_[px - fc[0], py - fc[1]] @ R
                res = np.abs(np.hypot(uv[:, 0] / a, uv[:, 1] / b) - 1)
                keep = res < max(3 * np.median(res[keep]), 0.02)
        if fit is not None:
            fc, a, b, th = fit
            iw, ih = np.ptp(ix) + 1, np.ptp(iy) + 1
            u = (xx - fc[0]) * np.cos(th) + (yy - fc[1]) * np.sin(th)
            v = -(xx - fc[0]) * np.sin(th) + (yy - fc[1]) * np.cos(th)
            ell = (u / a) ** 2 + (v / b) ** 2 <= 1.0
            sane = ix.min() - 0.3 * iw <= fc[0] <= ix.max() + 0.3 * iw and \
                iy.min() - 0.6 * ih <= fc[1] <= iy.max() + 0.3 * ih and \
                a <= 1.3 * max(iw, ih) and b >= 0.25 * a and \
                (ell & seen).sum() >= 0.75 * seen.sum() and ell.sum() <= 3 * seen.sum()
            if sane:
                lid = lid_line(white, cand, ell, lum, fc)
                below = np.ones_like(c) if lid is None else (yy >= np.polyval(lid, xx) - 0.5)
                shown = ell & c & below & (cand | white | seen)
                # with no lid line read, what is drawn of the ellipse is what shows
                shown = ndi.binary_fill_holes(shown if lid is not None else (ell & seen))
                # the iris's own outline where the fit runs inside it: what is drawn below the lid
                # within a fifth of the short axis of the ellipse, joined to it
                near = cand & below & ndi.binary_dilation(ell, iterations=max(2, int(round(0.2 * b)))) & ~shown
                if near.any() and shown.any():
                    nl, _ = ndi.label(near | shown)
                    shown = ndi.binary_fill_holes(np.isin(nl, np.unique(nl[shown])))
                if shown.sum() >= 0.3 * ell.sum():
                    seen = shown
                    full = (ell | seen) & c
                    todo = full & ~seen
                    if todo.any():
                        t = th if a >= 1.1 * b else 0.0
                        iso, n_m, n_i = L.mirror_fill(S[sl], seen, todo, (fc, a, b, t))
                        img[todo] = iso[todo]
                        info.update(method="mirror", added_px=int(todo.sum()), mirrored_px=n_m, inpainted_px=n_i)
                    else:
                        info["method"] = "whole"
                    info["seen_px"] = int(seen.sum())
                    info["lid"] = lid is not None
                    centre = np.array([float(fc[0]), float(fc[1])])
                    info["fit"] = [round(float(fc[0] + x0), 1), round(float(fc[1] + y0), 1), round(float(a), 1),
                                   round(float(b), 1), round(float(np.degrees(th)), 1)]
        opening = ndi.binary_fill_holes(ndi.binary_closing(np.pad(white | seen, 3), iterations=2)[3:-3, 3:-3])
        opening = opening & hull_fill(white | seen) & c
        seen = seen & opening
        iy, ix = np.nonzero(seen)
        # the travel: as far as the iris goes each way with GAZE_SHOWN_MIN of what shows at rest
        # still in the opening (the rest slides under a lid or the eye's corner), the same both ways
        oy, ox = np.nonzero(opening)
        ow, oh = np.ptp(ox) + 1, np.ptp(oy) + 1
        n_seen = int(seen.sum())

        def reach(dx, dy, most):
            k = 0
            while k < most and (shifted(seen, dx * (k + 1), dy * (k + 1)) & opening).sum() >= GAZE_SHOWN_MIN * n_seen:
                k += 1
            return k
        rx = float(min(reach(-1, 0, int(0.3 * ow)), reach(1, 0, int(0.3 * ow))))
        ry = float(min(reach(0, -1, int(0.12 * oh)), reach(0, 1, int(0.12 * oh))))
        # an iris a lid cuts must keep its cut edge under that lid: looking down, the travel stops
        # where the opening above the iris's middle starts to show white the rest pose does not
        # (the part of the completed iris that lies under the lid is all the cover there is)
        if ry >= 1:
            top = opening & (yy < centre[1])
            gap0 = int((top & ~full).sum())
            k = 0
            while k < int(ry) and int((top & ~shifted(full, 0, k + 1)).sum()) - gap0 <= GAZE_GAP_MAX * n_seen:
                k += 1
            if k < ry:
                info["ry_lid"] = k
                ry = float(k)
        img[..., 3] = np.where(full, 255, 0)
        wm = ndi.binary_dilation(opening, iterations=2) & c
        known = ndi.binary_opening(white & opening & ~ndi.binary_dilation(full, iterations=1), iterations=1)
        if known.sum() < 6:
            known = white & opening & ~seen
        wimg, left = spread(S[sl], known, wm & ~known)
        if left.any():
            wimg[left, :3] = np.median(S[sl][known][:, :3], 0)
        wimg[..., 3] = np.where(wm, 255, 0)

        def fits(dx, dy):                       # the moved iris stays under the eye patch
            return not (shifted(full, dx, dy) & ~c).any() and not (shifted(full, dx, dy).sum() < full.sum())
        while rx >= 1 and not (fits(np.ceil(rx), 0) and fits(-np.ceil(rx), 0)):
            rx -= 1
        while ry >= 1 and not (fits(0, np.ceil(ry)) and fits(0, -np.ceil(ry))):
            ry -= 1

        def canvas(m):
            o = np.zeros(em.shape, bool)
            o[sl] = m
            return o

        def canvas_img(a):
            o = np.zeros(S.shape, np.float32)
            o[sl] = a
            return o
        out.append({"side": side, "comp": comp, "opening": canvas(opening), "white": canvas(wm),
                    "white_img": canvas_img(wimg), "iris": canvas(full), "iris_seen": canvas(seen),
                    "iris_img": canvas_img(img), "centre": (float(centre[0] + x0), float(centre[1] + y0)),
                    "rx": round(max(rx, 0.0), 1), "ry": round(max(ry, 0.0), 1), "info": info})
    return out, notes


def lid_line(white, cand, ell, lum, fc):
    """The upper lid's edge over an iris, as y = polyval(coefficients, x) in the eye's window: the
    top of the white in each column beside the iris, and, where the iris is lighter than the lash,
    the row where the lash ends in the columns through its middle. A quadratic (a line under 8
    points), refitted without the points more than 2 px and 3 median deviations off. None when
    fewer than 4 points lie above the iris's centre."""
    np = _np()
    pts = []
    H, W = white.shape
    for x in np.nonzero(white.any(0))[0]:
        y = int(np.argmax(white[:, x]))
        if y < fc[1]:
            pts.append((x, y))
    lash = cand & ~ell
    low = cand & ell & (np.arange(H)[:, None] > fc[1])
    if lash.sum() >= 10 and low.sum() >= 10:
        l0, l1 = float(np.median(lum[lash])), float(np.percentile(lum[low], 75))
        if l1 - l0 >= 15:
            thr = l0 + 0.35 * (l1 - l0)
            xs = np.nonzero(ell.any(0))[0]
            half = (xs.max() - xs.min()) / 2
            for x in xs[np.abs(xs - fc[0]) < 0.6 * half]:
                col = np.nonzero(cand[:, x] | white[:, x])[0]
                if not len(col):
                    continue
                ys = np.arange(col.min(), int(fc[1]))
                lit = ys[(lum[ys, x] >= thr)] if len(ys) else ys
                if len(lit) and lit[0] > col.min():          # a lash above it, then the iris
                    pts.append((x, int(lit[0])))
    if len(pts) < 4:
        return None
    p = np.array(pts, float)
    keep = np.ones(len(p), bool)
    co = None
    for _ in range(3):
        deg = 2 if keep.sum() >= 8 and np.ptp(p[keep, 0]) >= 8 else 1
        co = np.polyfit(p[keep, 0], p[keep, 1], deg)
        res = np.abs(np.polyval(co, p[:, 0]) - p[:, 1])
        k2 = res <= max(2.0, 3 * float(np.median(res[keep])))
        if k2.sum() < 4 or (k2 == keep).all():
            break
        keep = k2
    return co


def iris_gate(layers, present, parts, eyes):
    """split.iris: of each iris layer's pixels that show at rest (under the shown layers above it),
    >= IRIS_INSIDE_MIN lie in its eye's opening, and its eye white layer draws >= WHITE_COVER_MIN
    of that opening. An iris pushed out of its eye shows on the lid or the cheek."""
    np = _np()
    per, worst, ok = {}, 1.0, True
    for e in eyes:
        n, wn = f"iris_{e['side']}", f"eye_white_{e['side']}"
        if n not in layers or wn not in layers:
            per[n] = {"missing": True}
            worst, ok = 0.0, False
            continue
        above = np.zeros(e["opening"].shape, bool)
        for k in present[:present.index(n)]:
            if not parts[k].get("hidden"):
                above |= layers[k][..., 3] > 127
        vis = (layers[n][..., 3] > 127) & ~above
        inside = float((vis & e["opening"]).sum() / max(vis.sum(), 1))
        cover = float(((layers[wn][..., 3] > 127) & e["opening"]).sum() / max(e["opening"].sum(), 1))
        per[n] = {"inside": round(inside, 4), "visible_px": int(vis.sum()), "white_cover": round(cover, 4),
                  "opening_px": int(e["opening"].sum()), **e["info"]}
        worst = min(worst, inside)
        ok &= inside >= IRIS_INSIDE_MIN and cover >= WHITE_COVER_MIN and vis.any()
    g = ls().gate("split.iris", round(worst, 4), IRIS_INSIDE_MIN, ok, per_iris=per, white_cover_min=WHITE_COVER_MIN)
    if not ok and worst >= IRIS_INSIDE_MIN:
        g.pop("margin", None)
    return g


# ----------------------------------------------------------------------------------- underpaint
def underpaint(head_img, U, blank=None, skin=None):
    """The head layer's picture with the pixels of U (under the eye and mouth patches) painted
    skin: from the blank-face fill where it is drawn, else spread in from `skin` (the face's skin
    outside U). The patches cover U at rest, so the rest pose does not change; a feature that
    moves then uncovers skin, never a second copy of itself. -> (picture, info)."""
    np, ndi = _np(), _ndi()
    out = head_img.copy()
    info = {"method": "none", "px": int(U.sum())}
    todo = U.copy()
    if blank is not None:
        ok = todo & (blank[..., 3] > 127)
        out[ok] = blank[ok]
        todo &= ~ok
        info["method"] = "face_blank"
    if todo.any():
        known = (skin if skin is not None else (head_img[..., 3] > 127)) & ~ndi.binary_dilation(U, iterations=2)
        out, left = spread(out, known, todo)
        info["method"] = "skin" if info["method"] == "none" else "face_blank+skin"
        info["spread_px"] = int(todo.sum())
        if left.any():
            info["unpainted_px"] = int(left.sum())
    return out, info


def head_width(head_alpha, y_neck):
    """The widest row of the head layer above the neck row, px."""
    np = _np()
    rows = head_alpha[:max(int(y_neck), 1)].sum(1)
    return float(rows.max()) if len(rows) else 0.0


def face_under(head, feats, S, drawn, skin_rgb, head_w, patch_px=None):
    """split.face_under and the safe shift. `head` is the head layer, `feats` the face layers shown
    at rest (eyes, mouth, iris, white, brows), `drawn` the feature pixels that move (what any swap
    state changes, the brows), skin_rgb the face's skin colour. A drawn pixel is baked when the
    head layer still draws it: within 40 of the source there, and the source more than 40 from the
    skin. Moved by s px left, right, up and down, the patches uncover some: the gate reads the
    worst share at the searched shift (SHIFT_SEARCH head widths) and passes at <= FACE_UNDER_MAX.
    max_shift is the largest s <= that with the share held, every feature >= FEATURE_INSIDE_MIN on
    the head layer (an eye beside a side view's face edge leaves less) and the patches hiding
    <= FACE_COVER_MAX of their own area of what the head layer draws beside them (the face's
    outline, the nose, a brow that is not a layer). That area is patch_px when given: the whole
    patches' pixel count, for states cut down to what they draw, so the share reads on the same
    scale as for a patch that is opaque skin round its feature."""
    np = _np()
    s_max = max(int(np.floor(SHIFT_SEARCH * head_w)), 1)
    area = drawn.copy()                         # everything is read in a window round the patches
    for a in feats:
        area |= a[..., 3] > 127
    if area.any():
        ys, xs = np.nonzero(area)
        pad = s_max + 4
        win = (slice(max(ys.min() - pad, 0), ys.max() + pad + 1), slice(max(xs.min() - pad, 0), xs.max() + pad + 1))
        head, S, drawn, feats = head[win], S[win], drawn[win], [a[win] for a in feats]
    hA = head[..., 3] > 127
    skin = np.asarray(skin_rgb, np.float32)
    drawn = drawn & (S[..., 3] > 127) & (np.abs(S[..., :3] - skin).max(-1) > 40)
    baked = drawn & hA & (np.abs(head[..., :3] - S[..., :3]).max(-1) <= 40)
    cover = np.zeros_like(hA)
    for a in feats:
        cover |= a[..., 3] > 127
    ink = hA & ~cover & (np.abs(head[..., :3] - skin).max(-1) > 40)
    n_drawn, n_cover = max(int(drawn.sum()), 1), max(int(cover.sum()), int(patch_px or 0), 1)
    masks = [a[..., 3] > 127 for a in feats]
    masks = [m for m in masks if m.any()]
    DIRS = {"left": (-1, 0), "right": (1, 0), "up": (0, -1), "down": (0, 1)}

    def read(s, dirs=DIRS):
        ex, ins, cov = 0.0, 1.0, 0.0
        for dx, dy in dirs.values():
            sh = shifted(cover, dx * s, dy * s)
            ex = max(ex, float((baked & ~sh).sum() / n_drawn))
            cov = max(cov, float((ink & sh).sum() / n_cover))
            for m in masks:
                ins = min(ins, float((shifted(m, dx * s, dy * s) & hA).sum() / m.sum()))
        return ex, ins, cov

    def held(r):
        return r[0] <= FACE_UNDER_MAX and r[1] >= FEATURE_INSIDE_MIN and r[2] <= FACE_COVER_MAX
    top = read(s_max)
    best, lim = 0, None
    for s in range(s_max, 0, -1):
        r = read(s)
        if held(r):
            best = s
            break
        lim = "baked" if r[0] > FACE_UNDER_MAX else "silhouette" if r[1] < FEATURE_INSIDE_MIN else "covers"
    per = {}                                    # each direction's own reach, to read
    for k, d in DIRS.items():
        per[k] = next((s for s in range(s_max, 0, -1) if held(read(s, {k: d}))), 0)
    ok = top[0] <= FACE_UNDER_MAX
    g = ls().gate("split.face_under", round(top[0], 4), FACE_UNDER_MAX, ok, max_shift=best, searched_px=s_max,
                  head_w=round(head_w, 1), inside_at_search=round(top[1], 4), covers_at_search=round(top[2], 4),
                  drawn_px=int(drawn.sum()), baked_px=int(baked.sum()), reach_px=per)
    if lim and best < s_max:
        g["limited_by"] = lim
    return g, best


def skin_near(S, A, feat):
    """The skin colour round a set of features: the median of the lit pixels in a ring round them."""
    np, ndi = _np(), _ndi()
    ring = ndi.binary_dilation(feat, iterations=10) & ~ndi.binary_dilation(feat, iterations=2) & A
    ring &= ls().luma(S[..., :3]) >= 110
    return np.median(S[ring][:, :3], 0) if ring.sum() >= 20 else None


def blank_gate(blank, S, A, feat):
    """fill.blank: of the eye and mouth pixels the source draws (`feat`: what the eyes_closed and
    mouth_open fills change, where the source is more than 40 from the skin round them), the share
    the blank-face fill paints within 40 of that skin, >= BLANK_MIN. An edit asked for a blank face
    can keep the eyes; a head painted from it would show them twice."""
    np = _np()
    skin = skin_near(S, A, feat)
    if skin is None or not feat.any():
        return ls().gate("fill.blank", None, BLANK_MIN, True, note="unmeasured: no eyes_closed or mouth_open fill to read the features from")
    ink = feat & A & (np.abs(S[..., :3] - skin).max(-1) > 40)
    ok = ink & (blank[..., 3] > 127) & (np.abs(blank[..., :3] - skin).max(-1) <= 40)
    v = float(ok.sum() / max(ink.sum(), 1))
    return ls().gate("fill.blank", round(v, 4), BLANK_MIN, v >= BLANK_MIN, feature_px=int(ink.sum()))


def between(half, full, S, head, changed_min, between_min, grow):
    """fill.changed and fill.between for a half state, both report only (nothing fails on them; the
    fill is `usable` as a state when both would pass). changed: the share of the head the half
    state changes by more than 40. between: the share of those pixels that lie where the full
    state changes the picture (grown `grow` px), with >= 0.1 of the full state's change still
    different from it: a half state that redrew the brows, or came back as the full state, is not
    one. -> ([gates], usable)."""
    np, ndi = _np(), _ndi()
    L = ls()
    ch = (np.abs(half[..., :3] - S[..., :3]).max(-1) > 40) & head & (half[..., 3] > 127)
    end = (np.abs(full[..., :3] - S[..., :3]).max(-1) > 40) & head & (full[..., 3] > 127)
    share = float(ch.sum() / max(head.sum(), 1))
    inside = float((ch & ndi.binary_dilation(end, iterations=max(int(grow), 1))).sum() / max(ch.sum(), 1))
    differs = float((end & (np.abs(half[..., :3] - full[..., :3]).max(-1) > 40)).sum() / max(end.sum(), 1))
    ok_c = share >= changed_min
    ok_b = ch.any() and inside >= between_min and differs >= 0.1
    gs = [L.report_only("fill.changed", round(share, 4), would_pass=bool(ok_c), reads_at=changed_min),
          L.report_only("fill.between", round(inside, 4), would_pass=bool(ok_b), reads_at=between_min,
                        differs_from_full=round(differs, 4), differs_min=0.1)]
    return gs, bool(ok_c and ok_b)


def local_blank(bald, eyes, mouth):
    """A blank face without the model: the bald fill with skin spread over the eye and mouth patches
    (grown 3 px) and over what it draws more than 40 from the skin in brow_parts' window above
    each eye (grown 3 px, clear of the head's edge). The skin is the median round the eye patches.
    For a head the edit model redraws whenever it is asked for a blank face. -> the picture, or
    None with no eye patch or no skin round one."""
    np, ndi = _np(), _ndi()
    if not eyes.any():
        return None
    drawn = bald[..., 3] > 127
    rgb = bald[..., :3]
    yy, xx = np.mgrid[:eyes.shape[0], :eyes.shape[1]]
    zone = ndi.binary_dilation(eyes | mouth, iterations=3)
    lab, n = ndi.label(eyes)
    comps = sorted([lab == k for k in range(1, n + 1)], key=lambda m: -m.sum())
    comps = [m for m in comps if m.sum() > 0.15 * comps[0].sum()][:2]
    ew = max(int(np.ptp(np.nonzero(m)[1])) + 1 for m in comps)
    ring = ndi.binary_dilation(eyes, iterations=max(4, int(0.25 * ew))) & ~zone & drawn
    if ring.sum() < 20:
        return None
    skin = np.median(rgb[ring], 0)
    off = np.abs(rgb - skin).max(-1) > 40
    inner = ndi.binary_erosion(drawn, iterations=max(2, int(0.06 * ew)) + 2)
    for comp in comps:
        ys, xs = np.nonzero(comp)
        w, cx = int(np.ptp(xs)) + 1, float(xs.mean())
        win = (yy < (ys.min() + ys.max()) / 2) & (yy > ys.min() - 1.2 * w) & (np.abs(xx - cx) < 0.9 * w)
        zone |= ndi.binary_dilation(over_eye(off & inner & win, xs.min(), xs.max()), iterations=3) & inner
    zone &= drawn
    out, left = spread(bald.astype(np.float32), drawn & ~zone & ~off, zone)
    out[left, :3] = skin
    return out


def over_eye(m, x0, x1):
    """The pieces of m whose centre lies over the eye patch's own columns x0..x1: a lash's tail
    drawn past the eye's outer corner sits beside the patch, a brow above it."""
    np, ndi = _np(), _ndi()
    lab, n = ndi.label(m)
    keep = [k for k in range(1, n + 1) if x0 <= ndi.center_of_mass(lab == k)[1] <= x1]
    return np.isin(lab, keep)


def brow_parts(bald, blank, head, eyes, view, x_mid):
    """The brows: per eye patch, the largest piece where the bald fill and the blank-face fill
    differ by more than 40, above the patch's middle row, within 1.2 patch widths above its top
    and 0.9 beside its centre, its own centre over the patch's columns (a lash's tail past the
    outer corner is no brow) and at least a quarter of the patch wide (less is a scrap of a faint
    brow, which stays on the head), clear of the head's edge and outside the patch (the bald fill draws
    the brows whole, the fringe gone). -> {brow_R, brow_L} (front: R on screen left of x_mid) or
    {brow_near}: masks, grown 2 px."""
    np, ndi = _np(), _ndi()
    L = ls()
    out = {}
    if not eyes.any():
        return out
    yy, xx = np.mgrid[:eyes.shape[0], :eyes.shape[1]]
    lab, n = ndi.label(eyes)
    comps = sorted([lab == k for k in range(1, n + 1)], key=lambda m: -m.sum())
    comps = [m for m in comps if m.sum() > 0.15 * comps[0].sum()][:2 if view == "front" else 1]
    diff = (np.abs(bald[..., :3] - blank[..., :3]).max(-1) > 40) & (bald[..., 3] > 127) & (blank[..., 3] > 127)
    for comp in comps:
        ys, xs = np.nonzero(comp)
        ew, cx = int(np.ptp(xs)) + 1, float(xs.mean())
        inner = ndi.binary_erosion(head, iterations=max(2, int(0.06 * ew)))
        m = diff & inner & (yy < (ys.min() + ys.max()) / 2) & (yy > ys.min() - 1.2 * ew) & (np.abs(xx - cx) < 0.9 * ew)
        m = over_eye(ndi.binary_opening(m & ~ndi.binary_dilation(eyes, iterations=1), iterations=1), xs.min(), xs.max())
        if m.sum() < 12:
            continue
        m = L.largest(m)
        if np.ptp(np.nonzero(m)[1]) + 1 < 0.25 * ew:      # a scrap of a faint brow: the brow stays on the head
            continue
        m = ndi.binary_dilation(m, iterations=2) & head & (bald[..., 3] > 127) & ~eyes
        name = "brow_near" if view != "front" else ("brow_R" if cx < x_mid else "brow_L")
        out[name] = out.get(name, np.zeros_like(eyes)) | m
    return out


# ----------------------------------------------------------------------------------- selftest
def synth_eyes(cut=True):
    """Two anime eyes on a skin field: an almond white, a round iris whose top the upper lid hides
    (when cut), a thick lash line. -> (source, blank, eye patches, [(cx, cy, r)])."""
    np = _np()
    from PIL import Image, ImageDraw
    W, H = 320, 200
    skin = (235, 190, 160, 255)
    im = Image.new("RGBA", (W, H), skin)
    d = ImageDraw.Draw(im)
    truth = []
    for cx in (100, 220):
        cy, r = 100, 17
        d.ellipse([cx - 34, cy - 16, cx + 34, cy + 16], fill=(250, 250, 250, 255))
        iy = cy - (8 if cut else 0)
        r_ = r if cut else 12
        d.ellipse([cx - r_, iy - r_, cx + r_, iy + r_], fill=(70, 110, 190, 255))
        d.ellipse([cx - 6, iy - 6, cx + 6, iy + 6], fill=(20, 20, 30, 255))
        truth.append((cx, iy, r_))
    a = np.asarray(im).astype(np.float32)
    yy, xx = np.mgrid[:H, :W]
    for cx in (100, 220):                       # the lid: skin above the almond, a lash on its edge
        inside = ((xx - cx) / 34.0) ** 2 + ((yy - 100) / 16.0) ** 2 <= 1
        box = (np.abs(xx - cx) < 40) & (np.abs(yy - 100) < 40)
        a[box & ~inside] = skin
        lash = box & (((xx - cx) / 34.0) ** 2 + ((yy - 100) / 16.0) ** 2 > 1) & \
            (((xx - cx) / 37.0) ** 2 + ((yy - 97) / 19.0) ** 2 <= 1) & (yy < 100)
        a[lash] = (20, 20, 25, 255)
    blank = np.zeros_like(a)
    blank[:] = skin
    em = np.zeros((H, W), bool)
    for cx in (100, 220):
        em |= ((xx - cx) / 46.0) ** 2 + ((yy - 98) / 28.0) ** 2 <= 1
    return a, blank, em, truth


def selftest() -> int:
    np, ndi = _np(), _ndi()
    L = ls()
    checks = {}
    m = hull_fill(np.pad(np.ones((5, 5), bool), 3))
    checks["hull"] = bool(m.sum() == 25)
    a = np.zeros((40, 60), bool)
    a[10:20, 10:30] = True
    checks["shifted"] = bool(shifted(a, 5, -3)[7:17, 15:35].all() and shifted(a, 5, -3).sum() == a.sum()
                             and not shifted(a, 100, 0).any())
    src, fills = L.synth("front")
    H, W = src.shape[:2]
    # two eyes whose iris tops the lids hide: the opening, the white whole, the iris completed
    S, blank, em, truth = synth_eyes()
    eyes, notes = eye_parts(S, blank, em, "front")
    dark, _ = eye_parts(S, blank, em, "front", dark_lim=255.0)       # read as a dark iris: by shape alone
    checks["iris_dark_route"] = bool(len(dark) == 2 and dark[0]["iris_seen"].sum() >= eyes[0]["iris_seen"].sum())
    checks["eyes_found"] = [e["side"] for e in eyes] == ["R", "L"] and not notes
    if len(eyes) == 2:
        e = eyes[0]
        cx, cy, r = truth[0]
        top_open = int(np.nonzero(e["opening"].any(1))[0].min())
        top_iris = int(np.nonzero(e["iris"].any(1))[0].min())
        yy, xx = np.mgrid[:S.shape[0], :S.shape[1]]
        disc = (xx - cx) ** 2 + (yy - cy) ** 2 <= r * r
        hidden = e["iris"] & ~e["iris_seen"]
        blue = np.abs(e["iris_img"][hidden][:, :3] - (70, 110, 190)).max(-1) < 60 if hidden.any() else np.array([False])
        checks["iris_completed"] = bool(e["info"]["method"] == "mirror" and top_iris <= top_open - 3
                                        and abs(e["centre"][0] - cx) < 2 and abs(e["centre"][1] - cy) < 3
                                        and (e["iris"] & disc).sum() >= 0.9 * disc.sum()
                                        and e["iris"].sum() <= 1.15 * disc.sum() and blue.mean() > 0.7)
        checks["white_whole"] = bool(((e["white_img"][..., 3] > 127) & e["opening"]).sum() >= 0.99 * e["opening"].sum()
                                     and float(np.abs(e["white_img"][e["iris_seen"]][:, :3] - 250).max()) < 30)
        checks["gaze_travel"] = bool(e["rx"] >= 4 and e["ry"] >= 1 and
                                     not (shifted(e["iris"], int(e["rx"]), 0) & ~e["comp"]).any())
        # a look down keeps the completed iris's cut edge under the lid: no more white above it
        top = e["opening"] & (yy < e["centre"][1])
        gap = lambda k: int((top & ~shifted(e["iris"], 0, k)).sum())
        checks["gaze_lid"] = bool(gap(int(e["ry"])) - gap(0) <= GAZE_GAP_MAX * e["iris_seen"].sum()
                                  and e["info"].get("ry_lid", e["ry"]) == e["ry"])
        # the layers as split stacks them: the lids with the opening cut out, the iris, the white
        lids = np.where((em & ~(eyes[0]["opening"] | eyes[1]["opening"]))[..., None], S, 0).astype(np.float32)
        lay = {"eyes_open": lids}
        for x in eyes:
            lay[f"iris_{x['side']}"], lay[f"eye_white_{x['side']}"] = x["iris_img"], x["white_img"]
        order = ["eyes_open", "iris_R", "iris_L", "eye_white_R", "eye_white_L"]
        pt = {n: {} for n in order}
        comp = L.over([lay[n] for n in reversed(order)])
        checks["eyes_recomposite"] = bool(float((np.abs(comp[..., :3] - S[..., :3]).max(-1)[em] > 40).mean()) < 0.01)
        good = iris_gate(lay, order, pt, eyes)
        moved = dict(lay, iris_R=shifted(lay["iris_R"], 0, 44))      # pushed out below its eye patch
        bad = iris_gate(moved, order, pt, eyes)
        thin = dict(lay, eye_white_L=np.where(ndi.binary_erosion(eyes[1]["opening"], iterations=3)[..., None],
                                              lay["eye_white_L"], 0))
        checks["iris_gate"] = bool(good["pass"] and "margin" in good and not bad["pass"]
                                   and bad["value"] < IRIS_INSIDE_MIN and not iris_gate(thin, order, pt, eyes)["pass"])
    one = em & (np.mgrid[:S.shape[0], :S.shape[1]][1] < 160)
    checks["eyes_front_needs_two"] = eye_parts(S, blank, one, "front")[0] == [] and \
        [e["side"] for e in eye_parts(S, blank, one, "side")[0]] == ["near"]
    whole, _ = eye_parts(*synth_eyes(cut=False)[:3], "front")
    checks["iris_uncut_kept"] = bool(len(whole) == 2 and whole[0]["info"]["method"] in ("whole", "mirror")
                                     and whole[0]["info"]["added_px"] <= 0.1 * whole[0]["info"]["seen_px"])
    # the underpaint and its gate: a head with its eyes baked in, the patches over them
    head = S.copy()
    U = em
    feats = [np.where(em[..., None], S, 0).astype(np.float32)]
    skin_rgb = (235, 190, 160)
    drawn = U & (np.abs(S[..., :3] - blank[..., :3]).max(-1) > 40)
    baked_g, baked_s = face_under(head, feats, S, drawn, skin_rgb, 320)
    up, info = underpaint(head, U, blank)
    clean_g, clean_s = face_under(up, feats, S, drawn, skin_rgb, 320)
    skin_m = np.ones(em.shape, bool)
    up2, info2 = underpaint(head, U, None, skin_m)
    checks["underpaint_blank"] = bool(info["method"] == "face_blank" and np.abs(up[U] - blank[U]).max() < 1
                                      and np.abs(up[~U] - head[~U]).max() < 1)
    checks["underpaint_skin"] = bool(info2["method"] == "skin"
                                     and float(np.abs(up2[U][:, :3] - (235, 190, 160)).max()) < 12)
    checks["face_under"] = bool(clean_g["pass"] and clean_g["value"] == 0 and clean_s == 19 and "margin" in clean_g
                                and not baked_g["pass"] and baked_g["value"] > FACE_UNDER_MAX and baked_s < clean_s)
    small = [np.where((em & (np.mgrid[:200, :320][1] < 60))[..., None], S, 0).astype(np.float32)]
    edge_g, edge_s = face_under(np.where((np.mgrid[:200, :320][1] > 56)[..., None], up, 0).astype(np.float32),
                                small, S, drawn, skin_rgb, 320)
    checks["face_under_silhouette"] = bool(edge_s < 19 and edge_g.get("limited_by") == "silhouette")
    # a patch that moves over what the head layer draws beside it (an outline) is held back
    lined = up.copy()
    lined[60:140, 150:160] = (20, 20, 25, 255)                  # a dark bar between the eyes
    line_g, line_s = face_under(lined, feats, S, drawn, skin_rgb, 320)
    checks["face_under_covers"] = bool(line_g["pass"] and line_s < clean_s and line_g.get("limited_by") == "covers"
                                       and line_g["reach_px"]["right"] < line_g["reach_px"]["up"])
    # the blank face: skin where the eyes were passes; one that kept the eyes does not
    A_ = np.ones(em.shape, bool)
    bg_ok, bg_bad = blank_gate(blank, S, A_, drawn), blank_gate(S, S, A_, drawn)
    checks["blank_gate"] = bool(bg_ok["pass"] and bg_ok["value"] > 0.99 and "margin" in bg_ok
                                and not bg_bad["pass"] and bg_bad["value"] < 0.1)
    # a half state: the lids halfway is one; the closed eyes again, or the open eyes, are not
    yy, xx = np.mgrid[:S.shape[0], :S.shape[1]]
    closed, half = blank.copy(), S.copy()
    for cx in (100, 220):
        closed[(np.abs(yy - 108) < 2) & (np.abs(xx - cx) < 34)] = (20, 20, 25, 255)
        lid = (np.abs(xx - cx) < 40) & (yy > 70) & (yy < 100)
        half[lid] = blank[lid]
        half[(np.abs(yy - 100) < 2) & (np.abs(xx - cx) < 34)] = (20, 20, 25, 255)
    stray = half.copy()
    stray[20:60, 20:300] = (20, 20, 25, 255)                    # it also redrew something far from the eyes
    use = {k: between(v, closed, S, A_, 0.003, 0.9, 4) for k, v in
           (("half", half), ("closed", closed), ("open", S), ("stray", stray))}
    checks["between"] = bool(use["half"][1] and not use["closed"][1] and not use["open"][1] and not use["stray"][1]
                             and all(g["pass"] and g["report_only"] for v in use.values() for g in v[0])
                             and use["stray"][0][1]["would_pass"] is False and use["closed"][0][1]["differs_from_full"] < 0.1)
    # the brows: on the bald fill, not on the blank face, one above each eye
    bald = blank.copy()
    for cx in (100, 220):
        bald[(np.abs(yy - 52) < 4) & (np.abs(xx - cx) < 30)] = (110, 60, 30, 255)
    br = brow_parts(bald, blank, A_, em, "front", 160.0)
    checks["brows"] = bool(sorted(br) == ["brow_L", "brow_R"] and br["brow_R"][52, 100] and br["brow_L"][52, 220]
                           and not br["brow_R"][52, 220] and not (br["brow_R"] & em).any()
                           and sorted(brow_parts(bald, blank, A_, em & (xx < 160), "side", 160.0)) == ["brow_near"]
                           and brow_parts(blank, blank, A_, em, "front", 160.0) == {})
    # a lash's tail beside the outer corner, with no brow drawn: no brow layer comes of it
    tail = blank.copy()
    exs = np.nonzero(em & (xx < 160))[1]
    tail[int(np.nonzero(em)[0].min()) + 2:int(np.nonzero(em)[0].min()) + 8, max(exs.min() - 14, 2):exs.min() - 4, :3] = 20
    checks["lash_tail"] = bool("brow_R" not in brow_parts(tail, blank, A_, em, "front", 160.0))
    # a blank face made from the bald fill: skin over its eyes and brows, the rest as it was
    full = S.copy()
    full[(bald[..., :3] != blank[..., :3]).any(-1)] = bald[(bald[..., :3] != blank[..., :3]).any(-1)]
    lb = local_blank(full, em, np.zeros_like(em))
    br2 = brow_parts(full, lb, A_, em, "front", 160.0) if lb is not None else {}
    checks["local_blank"] = bool(lb is not None and sorted(br2) == ["brow_L", "brow_R"]
                                 and float((np.abs(lb[em][:, :3] - blank[em][:, :3]).max(-1) <= 40).mean()) > 0.97
                                 and len(eye_parts(S, lb, em, "front")[0]) == 2
                                 and local_blank(full, np.zeros_like(em), np.zeros_like(em)) is None)
    # the source check: the synthetic figure passes; a small head, a fringe over one eye and no
    # eyes are refused, each with its reason
    for view in ("front", "side"):
        s_, _ = L.synth(view)
        g = source_check(s_, s_[..., 3] > 127, view)
        checks[f"source_{view}"] = bool(g["pass"] and "reason" not in g and len(g["eyes"]) == (2 if view == "front" else 1))
    tall = np.zeros((H * 2, W, 4), np.float32)
    tall[H:] = src
    g = source_check(tall, tall[..., 3] > 127, "front")
    checks["source_head_small"] = bool(not g["pass"] and g["reason"] == "head_small" and g["margin"] < 0)
    cov = src.copy()
    cov[50:80, 186:216] = (130, 80, 40, 255)                    # the fringe down over the left eye
    g = source_check(cov, cov[..., 3] > 127, "front")
    checks["source_eyes_covered"] = bool(not g["pass"] and g["reason"] == "eyes_covered" and "margin" not in g)
    shut = fills["eyes_closed"]
    g = source_check(shut, shut[..., 3] > 127, "front")
    checks["source_eyes_missing"] = bool(not g["pass"] and g["reason"] == "eyes_missing" and g["hint"])
    with tempfile.TemporaryDirectory() as td:
        t = Path(td)
        L.save(src, t / "ok.png")
        L.save(cov, t / "cov.png")
        import contextlib
        import io
        with contextlib.redirect_stdout(io.StringIO()):
            codes = (main(["check", str(t / "ok.png"), "--view", "front", "--out", str(t / "o")]),
                     main(["check", str(t / "cov.png"), "--view", "front"]))
        checks["check_cli"] = codes == (0, 2) and \
            json.loads((t / "o" / "source.gate.json").read_text(encoding="utf-8"))["schema"] == "gate/1"
        rep = json.loads((t / "o" / "source.gate.json").read_text(encoding="utf-8"))
        contract_out("selftest.gate.json", rep)
    ok = all(checks.values())
    print(json.dumps({"checks": checks, "pass": ok}))
    return 0 if ok else 2


def contract_out(name: str, doc: dict) -> None:
    """Hand a sample to tools/check-contracts.py when it asks (UNITY_DEV_CONTRACT_OUT)."""
    import os
    d = os.environ.get("UNITY_DEV_CONTRACT_OUT")
    if not d:
        return
    p = Path(d) / f"face_split__{name}"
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
    ap = UsageParser(prog="face_split.py", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--selftest", action="store_true")
    sub = ap.add_subparsers(dest="cmd", parser_class=UsageParser)
    c = sub.add_parser("check")
    c.add_argument("keyed", type=Path, help="the keyed source (RGBA)")
    c.add_argument("--view", choices=["front", "side"], required=True)
    c.add_argument("--out", type=Path, help="also write OUT/source.gate.json")
    a = ap.parse_args(argv)
    if a.selftest:
        return selftest()
    if a.cmd != "check":
        ap.error("choose check, or --selftest")
    if not a.keyed.is_file():
        ap.error(f"not found: {a.keyed}")
    try:
        S = ls().load(a.keyed)
    except OSError as e:
        print(f"face_split.py: {e}", file=sys.stderr)
        return 3
    A = S[..., 3] > 127
    if A.all() or A.sum() < 50:
        print("face_split.py: refused: the picture is not keyed (no transparent background)", file=sys.stderr)
        return 1
    g = source_check(S, A, a.view)
    rep = {"schema": "gate/1", "tool": "face_split", "pass": g["pass"], "gates": [g]}
    if a.out:
        a.out.mkdir(parents=True, exist_ok=True)
        (a.out / "source.gate.json").write_text(json.dumps(rep, indent=1), encoding="utf-8")
    print(json.dumps(rep))
    return 0 if g["pass"] else 2


if __name__ == "__main__":
    sys.exit(main())
