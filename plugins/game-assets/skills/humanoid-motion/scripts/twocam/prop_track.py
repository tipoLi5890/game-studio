#!/usr/bin/env python3
"""prop_track.py — track a rigid prop's 3D direction from a two-view clip, so solve.py can turn the hand to it.

Two orthographic views do not see rotation about a limb: the arm of a strike fits, the hand's twist does not, and a
prop parented to the hand (the courier's Mallet) points the wrong way. The prop itself is in both pictures. Its grip is
known per frame from FK on the solved motion, so one direction from that grip explains a thin line in both views.

usage:
    prop_track.py VIDEO DET.npz MOTION.json RIG_INFO.json OUT.json [--overlay OUT.mp4] [--device auto|cuda|cpu]
                  [--polarity dark|light]
    prop_track.py --selftest

Per frame and view a ridge map of the thin dark (--polarity dark, black-hat) or light (white top-hat) lines, darker or
lighter than the view's median grey. A Fibonacci sphere of directions from the grip is scored along the projected
shaft (the first fifth, inside the hand, is left out) in both views, each with small perpendicular shifts for a grip
that sits a little off the line; a direction must cover the line in both views (the geometric mean). The best separated
candidates, plus the direction the hand as fitted gives the prop, enter a Viterbi path that charges the angle between
frames. The path starts wherever the picture says (the fitted hand is what this stage corrects; it only breaks a tie on
the first frame), with a small handicap on candidates along the forearm, whose outline also runs from the grip. Frames
below LOW_CONF of the clip's median best score are low confidence and take the direction interpolated
between the confident frames around them, and the path gets a light 1-2-1 smoothing. When the solve re-timed the front
view (motion.sync.front_shift_frames), the front picture of frame t is the matched moment.
The pixel constants are for a 768 px frame and scale with the layout's height.

OUT.json is "prop-track/1": frames (the count), direction (T x 3 unit vectors in world space), confidence (per frame,
1 = the clip's median best score), low_confidence_frames.

Gates (exit 2 when one fails):
  prop.track_low_share   share of low-confidence frames <= 0.25. Low frames carry an interpolated direction, not a
                         reading: at one in four, a window of the solve's 3-frame gate still holds read frames on
                         average, and past it the path says more about the interpolation than about the picture.
  prop.track_vs_hand     the tracked line covers the ridge at least as well as the hand-fixed line (the prop where the
                         fitted hand holds it), unless the hand-fixed line is already on it (it reaches 0.85 of each
                         frame's best score on average): a track that loses to the fit has followed something else.
  prop.track_evidence    share of frames where the tracked line holds evidence >= 0.5: its score reaches 0.15 and beats
                         by 0.03 the directions more than 25 deg from it and from the forearm, once the strongest of
                         those is set aside (a leg or a second edge is a line of its own). Grain, texture and a prop
                         seen on one frame in three have no such peak, however well they score against their own
                         median.
  prop.track_off_forearm share of frames with the tracked line within 25 deg of the wrist-to-elbow direction <= 0.5: a
                         line that runs back up the arm is a sleeve or the arm's outline, not a held prop.
What the gates cannot see: a real line in the picture that is not the prop, away from the forearm. A stray line followed
for up to three frames passes them. A line as strong as the prop through the grip can take the track from the first
frame and hold it for the whole clip with all four gates passing, even when the prop starts on the hand-fixed line, so
the overlay is read across the clip and not only at the swing. It pairs the pictures the track read: on a re-timed clip
the front half of overlay frame t is video frame front_index[t]. The report lists short out-and-back runs as
excursion_frames, to look at in the overlay.
Prints one JSON report (gate/1). Exit codes: 0 every gate passed (or the selftest passed), 2 a gate failed, 1 refused
input or an error.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
import tempfile
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from layout import Layout, contract_sample  # noqa: E402
import solve as S  # noqa: E402

REF_H = 768
KERNEL_PX, SHIFT_PX, SHIFT_STEP_PX, BLUR_PX, EDGE_PX, GROUND_PX = 13, 12, 3, 1.2, 5, 6   # at REF_H
GREY_MARGIN = 5.0          # grey levels past the view's median that a ridge pixel must reach
N_DIRECTIONS, N_SAMPLES, SHAFT_START = 14000, 44, 0.20
N_CANDIDATES, CANDIDATE_POOL, CANDIDATE_APART_DEG = 30, 500, 6.0
STEP_DEG, STEP_WEIGHT, JUMP_DEG, JUMP_COST = 30.0, 0.25, 65.0, 10.0
START_DEG, START_TIE = 20.0, 0.1     # of the median best score: between lines that tie, the first frame takes the one
                                     # near the fitted hand; a line the picture prefers wins whatever the fit says
LOW_CONF = 0.45
LOW_SHARE_MAX, FIXED_ON_SHARE = 0.25, 0.85
# a frame holds evidence when the tracked line reaches EVIDENCE_SCORE of the ridge and beats by CLEAR_MIN the directions
# more than OFF_LINE_DEG from it and from the forearm (whose outline starts at the grip), once the RIVALS strongest of
# them are set aside too: a leg or a second edge is a line of its own, while grain has a peak wherever one looks
EVIDENCE_SCORE, CLEAR_MIN, EVIDENCE_SHARE_MIN, OFF_LINE_DEG, RIVALS = 0.15, 0.03, 0.5, 25.0, 1
FOREARM_DEG, FOREARM_SHARE_MAX = 25.0, 0.5
FOREARM_BIAS = 0.15        # of the median best score, off a candidate along the forearm: a tie goes to the other line
EXCURSION_FRAMES, EXCURSION_STEP_DEG = 3, 30.0   # a short out-and-back of the path, reported, not gated


class Refused(ValueError):
    pass


class UsageParser(argparse.ArgumentParser):
    """Usage errors exit 1 (refused), never 2: here 2 is a verdict."""

    def error(self, message):
        self.print_usage(sys.stderr)
        self.exit(1, f"{self.prog}: error: {message}\n")


def fibonacci(n: int) -> np.ndarray:
    i = np.arange(n) + 0.5
    z = 1 - 2 * i / n
    r = np.sqrt(1 - z * z)
    phi = np.pi * (3 - np.sqrt(5)) * i
    return np.stack([r * np.cos(phi), r * np.sin(phi), z], 1)


def ridge(view, L: Layout, polarity: str) -> np.ndarray:
    """The view's thin lines of the given polarity, 0..255 (uint8)."""
    import cv2
    k = KERNEL_PX * L.H / REF_H
    size = max(3, int(round(k)) | 1)
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (size, size))
    gray = cv2.cvtColor(view, cv2.COLOR_BGR2GRAY)
    grey = float(np.median(gray))
    if polarity == "dark":
        r = cv2.morphologyEx(gray, cv2.MORPH_BLACKHAT, kernel).astype(np.float32)
        r[gray > grey - GREY_MARGIN] = 0
    else:
        r = cv2.morphologyEx(gray, cv2.MORPH_TOPHAT, kernel).astype(np.float32)
        r[gray < grey + GREY_MARGIN] = 0
    scale = L.H / REF_H
    r[L.GROUND_V + int(round(GROUND_PX * scale)):] = 0
    edge = max(1, int(round(EDGE_PX * scale)))
    r[:, :edge] = 0
    r[:, -edge:] = 0
    r = cv2.GaussianBlur(r, (0, 0), max(0.6, BLUR_PX * scale))
    on = r[r > 1]
    top = max(float(np.percentile(on, 99.5)) if on.size else 1.0, 1.0)
    return (np.clip(r / top, 0, 1) * 255).astype(np.uint8)


def read_ridges(video, calib, L: Layout, polarity: str, want: int) -> tuple:
    """(T x H x W_FRONT, T x H x W_SIDE) ridge maps of the clip warped into the layout, as detect.py warps it."""
    import cv2
    cap = cv2.VideoCapture(str(video))
    front, side, n = [], [], 0
    while True:
        ok, fr = cap.read()
        if not ok:
            break
        n += 1
        if n <= want:
            f, s = L.split(cv2.warpAffine(fr, calib, (L.W, L.H), flags=cv2.INTER_AREA))
            front.append(ridge(f, L, polarity))
            side.append(ridge(s, L, polarity))
    cap.release()
    if n != want:
        raise Refused(f"{video}: {n} frames, the readings and the motion have {want}")
    return np.stack(front), np.stack(side)


def view_score(R, gu, gv, du, dv, T, shifts):
    """Mean ridge along each projected shaft from (gu, gv), the best of the small perpendicular shifts."""
    import torch
    H, W = R.shape
    n = torch.sqrt(du * du + dv * dv) + 1e-6
    nx, ny = (-dv / n)[:, None], (du / n)[:, None]
    u = gu + du[:, None] * T
    v = gv + dv[:, None] * T
    best = None
    for k in shifts:
        ui = (u + k * nx).round().long()
        vi = (v + k * ny).round().long()
        ok = (ui >= 0) & (ui < W) & (vi >= 0) & (vi < H)
        m = (R[vi.clamp(0, H - 1), ui.clamp(0, W - 1)] * ok).mean(1)
        best = m if best is None else torch.maximum(best, m)
    return best


def score_dirs(Rf, Rs, grip, D, L: Layout, T, shifts):
    """How well each direction D (N x 3) from the grip covers the line in both views (geometric mean)."""
    import torch
    pf, ps = L.project(grip)
    M = L.M_PER_PX
    out = []
    for c in D.split(3000):
        dv = -c[:, 2] / M
        f = view_score(Rf, float(pf[0]), float(pf[1]), c[:, 0] / M, dv, T, shifts)
        s = view_score(Rs, float(ps[0]), float(ps[1]), -c[:, 1] / M, dv, T, shifts)
        out.append(torch.sqrt((f + 0.15) * (s + 0.15)) - 0.15)
    return torch.cat(out)


def excursions(d: np.ndarray) -> list:
    """Runs of up to EXCURSION_FRAMES frames the path jumps into and back out of: each of the two steps at least
    EXCURSION_STEP_DEG, and the run that far off the line between the frames either side (a fast swing lies on it). A
    stray line followed for a moment, or a real rebound: the pictures cannot tell them apart, so these are reported and
    not gated."""
    ang = lambda a, b: float(np.degrees(np.arccos(np.clip(a @ b, -1, 1))))  # noqa: E731

    def off_chord(a, b):
        worst = 0.0
        for f in range(a + 1, b):
            w = (f - a) / (b - a)
            v = (1 - w) * d[a] + w * d[b]
            size = np.linalg.norm(v)
            worst = max(worst, ang(d[f], v / size) if size > 1e-6 else 180.0)
        return worst

    found, t, n = [], 1, len(d)
    while t < n - 1:
        hit = None
        for k in range(1, EXCURSION_FRAMES + 1):
            if t + k >= n:
                break
            inn, out = ang(d[t - 1], d[t]), ang(d[t + k - 1], d[t + k])
            if min(inn, out) >= EXCURSION_STEP_DEG and off_chord(t - 1, t + k) >= EXCURSION_STEP_DEG:
                hit = k
                break
        if hit is None:
            t += 1
        else:
            found.append(list(range(t, t + hit)))
            t += hit + 1
    return found


def track(Rf, Rs, grip, fixed, length, L: Layout, device: str, front_index=None, forearm=None) -> dict:
    """The direction per frame from the ridge maps: candidates, a path over time, low frames interpolated.
    forearm: T x 3 unit vectors from the wrist to the elbow, for the evidence measures."""
    import torch
    n = len(grip)
    front_index = np.arange(n) if front_index is None else front_index
    scale = L.H / REF_H
    reach = max(1, int(round(SHIFT_PX * scale)))
    step = max(1, int(round(SHIFT_STEP_PX * scale)))
    shifts = torch.arange(-reach, reach + 1, step, device=device, dtype=torch.float32)
    T = torch.linspace(SHAFT_START, 1.0, N_SAMPLES, device=device, dtype=torch.float32) * float(length)
    dirs = torch.tensor(fibonacci(N_DIRECTIONS), device=device, dtype=torch.float32)
    apart = math.cos(math.radians(CANDIDATE_APART_DEG))
    cands, cand_scores, best_scores, every = [], [], [], []
    with torch.no_grad():
        for t in range(n):
            f = torch.tensor(Rf[int(front_index[t])].astype(np.float32) / 255, device=device)
            s = torch.tensor(Rs[t].astype(np.float32) / 255, device=device)
            sc = score_dirs(f, s, grip[t], dirs, L, T, shifts)
            hand = torch.tensor(fixed[t], device=device, dtype=torch.float32)[None]
            hand_sc = score_dirs(f, s, grip[t], hand, L, T, shifts)
            pool = torch.topk(sc, min(CANDIDATE_POOL, len(sc))).indices
            keep = []
            for i in pool.tolist():
                if all(float(dirs[i] @ dirs[j]) < apart for j in keep):
                    keep.append(i)
                if len(keep) == N_CANDIDATES:
                    break
            c = torch.cat([dirs[keep], hand]).cpu().numpy().astype(np.float64)
            c /= np.linalg.norm(c, axis=1, keepdims=True)
            cands.append(c)
            cand_scores.append(np.r_[sc[keep].cpu().numpy(), float(hand_sc[0])])
            best_scores.append(float(max(float(sc.max()), float(hand_sc[0]))))
            every.append(sc.cpu())
    med = float(np.median(best_scores))
    weight = STEP_WEIGHT * med
    emit = cand_scores
    if forearm is not None:         # the arm's own outline runs from the grip: where a line ties with it, take the other
        emit = [cand_scores[t] - FOREARM_BIAS * med * (np.degrees(np.arccos(np.clip(cands[t] @ forearm[t], -1, 1)))
                                                       < FOREARM_DEG) for t in range(n)]
    best = emit[0] - START_TIE * med * (np.degrees(np.arccos(np.clip(cands[0] @ fixed[0], -1, 1))) > START_DEG)
    back = []
    for t in range(1, n):
        ang = np.degrees(np.arccos(np.clip(cands[t] @ cands[t - 1].T, -1, 1)))
        trans = best[None, :] - weight * (ang / STEP_DEG) ** 2 - JUMP_COST * (ang > JUMP_DEG)
        back.append(trans.argmax(1))
        best = emit[t] + trans.max(1)
    path = [int(best.argmax())]
    for b in reversed(back):
        path.append(int(b[path[-1]]))
    path.reverse()
    d = np.array([cands[t][i] for t, i in enumerate(path)])
    raw = np.array([cand_scores[t][i] for t, i in enumerate(path)])
    conf = raw / med if med > 1e-6 else np.zeros(n)
    low = conf < LOW_CONF
    good = np.where(~low)[0]
    if len(good) >= 2:
        for t in np.where(low)[0]:
            a = good[good < t].max() if (good < t).any() else good[0]
            b = good[good > t].min() if (good > t).any() else good[-1]
            w = 0.0 if a == b else (t - a) / (b - a)
            v = (1 - w) * d[a] + w * d[b]
            size = np.linalg.norm(v)
            d[t] = v / size if size > 1e-6 else d[a]
    sm = d.copy()
    if n >= 3:
        sm[1:-1] = d[:-2] + 2 * d[1:-1] + d[2:]
        size = np.linalg.norm(sm, axis=1, keepdims=True)
        sm = np.where(size > 1e-6, sm / np.maximum(size, 1e-6), d)
    final, hand_final = np.zeros(n), np.zeros(n)
    with torch.no_grad():
        for t in range(n):
            f = torch.tensor(Rf[int(front_index[t])].astype(np.float32) / 255, device=device)
            s = torch.tensor(Rs[t].astype(np.float32) / 255, device=device)
            pair = torch.tensor(np.stack([sm[t], fixed[t]]), device=device, dtype=torch.float32)
            a, b = score_dirs(f, s, grip[t], pair, L, T, shifts).cpu().numpy()
            final[t], hand_final[t] = a, b
    steps = np.degrees(np.arccos(np.clip((sm[1:] * sm[:-1]).sum(1), -1, 1))) if n > 1 else np.zeros(1)
    top = np.maximum(np.array(best_scores), 1e-6)
    # how far the tracked line stands out in its own frame, and whether it only retraces the forearm
    all_dirs = dirs.cpu()
    off_cos = math.cos(math.radians(OFF_LINE_DEG))
    clear = np.zeros(n)
    for t in range(n):
        off = (all_dirs @ torch.tensor(sm[t], dtype=torch.float32)) < off_cos
        if forearm is not None:
            off &= (all_dirs @ torch.tensor(forearm[t], dtype=torch.float32)) < off_cos
        for _ in range(RIVALS):
            if bool(off.any()):
                rival = all_dirs[int(torch.where(off, every[t], torch.tensor(-1.0)).argmax())]
                off &= (all_dirs @ rival) < off_cos
        clear[t] = final[t] - float(every[t][off].max()) if bool(off.any()) else final[t]
    on_arm = np.zeros(n, bool) if forearm is None else \
        np.degrees(np.arccos(np.clip((sm * forearm).sum(1), -1, 1))) < FOREARM_DEG
    return {"direction": sm, "confidence": conf, "low": low, "tracked": final, "hand_fixed": hand_final,
            "hand_cover": float(np.mean(np.clip(hand_final, 0, None) / top)), "median_best": med,
            "max_step_deg": float(steps.max()), "clear": clear,
            "evidence": (final >= EVIDENCE_SCORE) & (clear >= CLEAR_MIN), "on_forearm": on_arm,
            "excursions": excursions(d)}


def read_pairs(video, calib, L: Layout, n: int, front_index=None):
    """Yields, per frame t, the layout picture the track read: the front half of video frame front_index[t] beside the
    side half of frame t. Only the halves still to be shown are held, so the memory follows the re-timing's reach."""
    import cv2
    front_index = np.arange(n) if front_index is None else front_index
    last_use = {int(i): t for t, i in enumerate(front_index)}
    fronts, sides, read = {}, {}, 0
    cap = cv2.VideoCapture(str(video))
    try:
        for t in range(n):
            i = int(front_index[t])
            while read <= max(t, i):
                ok, fr = cap.read()
                if not ok:
                    return
                f, s = L.split(cv2.warpAffine(fr, calib, (L.W, L.H), flags=cv2.INTER_AREA))
                if read in last_use:
                    fronts[read] = f.copy()
                sides[read] = s.copy()
                read += 1
            yield np.concatenate([fronts[i], sides.pop(t)], 1)
            for j in [j for j in fronts if last_use[j] <= t]:
                del fronts[j]
    finally:
        cap.release()


def write_overlay(path, video, calib, grip, direction, low, length, L: Layout, fps: float, front_index=None) -> None:
    import cv2
    w = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), fps, (L.W, L.H))
    off = np.array([L.W_FRONT, 0])
    for t, im in enumerate(read_pairs(video, calib, L, len(grip), front_index)):
        pf, ps = L.project(grip[t])
        ef, es = L.project(grip[t] + direction[t] * length)
        colour = (40, 160, 255) if low[t] else (60, 255, 60)
        pt = lambda p: tuple(int(x) for x in np.round(p))  # noqa: E731
        cv2.line(im, pt(pf), pt(ef), colour, 2, cv2.LINE_AA)
        cv2.line(im, pt(ps + off), pt(es + off), colour, 2, cv2.LINE_AA)
        w.write(im)
    w.release()


def fk_prop(info: dict, motion: dict, prop: dict) -> tuple:
    """(grip T x 3, the direction the fitted hand gives the prop T x 3), from the motion's own pose."""
    torch = S.need_torch()
    names = [b["name"] for b in info["bones"]]
    if prop.get("bone") not in names:
        raise Refused(f"twocam.prop.bone {prop.get('bone')!r} is not a solved bone")
    b = names.index(prop["bone"])
    rig = S.Rig(info, "cpu")
    t = lambda x: torch.tensor(np.asarray(x, float), dtype=torch.float64)  # noqa: E731
    with torch.no_grad():
        _, P = rig.forward(t(motion["trans"]), t(S.quat_to_mat(np.asarray(motion["root_quat"], float))), t(motion["euler"]))
        R = P[:, b, :3, :3]
        grip = (R @ t(prop["grip_local"])[..., None])[..., 0] + P[:, b, :3, 3]
        axis = t(prop["axis_local"])
        fixed = (R @ (axis / axis.norm())[..., None])[..., 0]
    return grip.numpy(), fixed.numpy()


def fk_forearm(info: dict, motion: dict, prop: dict) -> np.ndarray | None:
    """T x 3 unit vectors from the prop bone's head to its parent's head (wrist to elbow); None for a parentless bone."""
    torch = S.need_torch()
    names = [b["name"] for b in info["bones"]]
    b = names.index(prop["bone"])
    parent = info["bones"][b].get("parent")
    if parent is None or parent < 0:
        return None
    rig = S.Rig(info, "cpu")
    t = lambda x: torch.tensor(np.asarray(x, float), dtype=torch.float64)  # noqa: E731
    with torch.no_grad():
        _, P = rig.forward(t(motion["trans"]), t(S.quat_to_mat(np.asarray(motion["root_quat"], float))), t(motion["euler"]))
        v = (P[:, parent, :3, 3] - P[:, b, :3, 3]).numpy()
    size = np.linalg.norm(v, axis=1, keepdims=True)
    return v / np.maximum(size, 1e-9)


def gates_for(res: dict) -> list:
    n = len(res["low"])
    share = float(res["low"].sum()) / max(n, 1)
    tracked, hand = float(res["tracked"].mean()), float(res["hand_fixed"].mean())
    on_it = res["hand_cover"] >= FIXED_ON_SHARE
    evidence = float(res["evidence"].sum()) / max(n, 1)
    arm = float(res["on_forearm"].sum()) / max(n, 1)
    return [{"name": "prop.track_low_share", "value": round(share, 4), "limit": f"<= {LOW_SHARE_MAX}",
             "pass": bool(share <= LOW_SHARE_MAX)},
            {"name": "prop.track_vs_hand", "value": round(tracked - hand, 4),
             "limit": f">= 0, or the hand-fixed line at >= {FIXED_ON_SHARE} of each frame's best",
             "pass": bool(tracked >= hand or on_it), "tracked_mean": round(tracked, 4), "hand_fixed_mean": round(hand, 4),
             "hand_fixed_cover": round(res["hand_cover"], 4)},
            {"name": "prop.track_evidence", "value": round(evidence, 4), "limit": f">= {EVIDENCE_SHARE_MIN}",
             "pass": bool(evidence >= EVIDENCE_SHARE_MIN), "tracked_median": round(float(np.median(res["tracked"])), 4),
             "clear_median": round(float(np.median(res["clear"])), 4)},
            {"name": "prop.track_off_forearm", "value": round(arm, 4), "limit": f"<= {FOREARM_SHARE_MAX}",
             "pass": bool(arm <= FOREARM_SHARE_MAX)}]


def run_track(a) -> tuple:
    """Returns (report, exit code); raises Refused for input that cannot be tracked."""
    try:
        torch = S.need_torch()
        import cv2  # noqa: F401
    except ImportError as exc:
        raise Refused(f"{exc.name} is not installed (see reference/two-camera.md for the venv)") from exc
    device = a.device
    if device == "auto":
        device = "cuda" if torch.cuda.is_available() else "cpu"
    if device == "cuda" and not torch.cuda.is_available():
        raise Refused("--device cuda but CUDA is not available")
    info = json.loads(Path(a.rig_info).read_text(encoding="utf-8"))
    prop = (info.get("twocam") or {}).get("prop")
    if not prop:
        raise Refused("rig_info has no twocam.prop: run prepare with --prop OBJECT")
    L = Layout.from_rig_info(info)
    with np.load(a.det, allow_pickle=False) as raw:
        if "calib" not in raw.files:
            raise Refused(f"{a.det}: no calib (detect.py writes it)")
        calib, n_det = raw["calib"].astype(np.float32), len(raw["front_uv"])
    motion = json.loads(Path(a.motion).read_text(encoding="utf-8"))
    n = len(motion["euler"])
    if n != n_det:
        raise Refused(f"the motion has {n} frames and the readings {n_det}")
    grip, fixed = fk_prop(info, motion, prop)
    Rf, Rs = read_ridges(a.video, calib, L, a.polarity, n)
    shift = (motion.get("sync") or {}).get("front_shift_frames")
    front_index = None
    if shift is not None:
        front_index = np.clip(np.round(np.arange(n) + np.asarray(shift, float)), 0, n - 1).astype(int)
    res = track(Rf, Rs, grip, fixed, float(prop["length"]), L, device, front_index, fk_forearm(info, motion, prop))
    gates = gates_for(res)
    low_frames = np.where(res["low"])[0].tolist()
    doc = {"schema": "prop-track/1", "frames": n, "direction": res["direction"].round(6).tolist(),
           "confidence": res["confidence"].round(3).tolist(), "low_confidence_frames": low_frames}
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(doc), encoding="utf-8")
    if a.overlay:
        Path(a.overlay).parent.mkdir(parents=True, exist_ok=True)
        write_overlay(a.overlay, a.video, calib, grip, res["direction"], res["low"], float(prop["length"]), L,
                      float(motion.get("fps", 24)), front_index)
    ok = all(g["pass"] is True for g in gates)
    report = {"schema": "gate/1", "tool": "prop_track.py", "pass": ok, "gates": gates, "frames": n, "device": device,
              "polarity": a.polarity, "object": prop.get("object"), "bone": prop.get("bone"),
              "front_retimed": front_index is not None, "median_best": round(res["median_best"], 4),
              "tracked_mean": round(float(res["tracked"].mean()), 4),
              "hand_fixed_mean": round(float(res["hand_fixed"].mean()), 4),
              "hand_fixed_cover": round(res["hand_cover"], 4), "low_confidence": len(low_frames),
              "low_confidence_frames": low_frames, "max_step_deg": round(res["max_step_deg"], 2),
              "tracked_p10": round(float(np.percentile(res["tracked"], 10)), 4),
              "clear_p10": round(float(np.percentile(res["clear"], 10)), 4),
              "excursion_frames": res["excursions"], "out": str(a.out),
              "overlay": a.overlay}
    return report, 0 if ok else 2


def parser() -> argparse.ArgumentParser:
    p = UsageParser(prog="prop_track.py", description=__doc__.split("\n")[0])
    p.add_argument("video"); p.add_argument("det"); p.add_argument("motion"); p.add_argument("rig_info"); p.add_argument("out")
    p.add_argument("--overlay", metavar="OUT.mp4")
    p.add_argument("--device", choices=["auto", "cuda", "cpu"], default="auto")
    p.add_argument("--polarity", choices=["dark", "light"], default="dark",
                   help="dark: a prop darker than the backdrop; light: lighter")
    return p


def run(argv) -> int:
    a = parser().parse_args(argv)
    try:
        report, code = run_track(a)
    except (Refused, OSError, ValueError, KeyError, json.JSONDecodeError) as exc:
        print(json.dumps({"schema": "gate/1", "tool": "prop_track.py", "pass": False, "gates": [],
                          "refused": f"{type(exc).__name__}: {exc}", "error": f"refused: {type(exc).__name__}: {exc}"}))
        return 1
    print(json.dumps(report))
    return code


# --- selftest -------------------------------------------------------------------------------------------------
def selftest() -> int:
    try:
        torch = S.need_torch()
        import cv2
    except ImportError as exc:
        print(json.dumps({"tool": "prop_track.py", "selftest": "fail", "error": f"{exc.name} is not installed"}))
        return 1
    import contextlib
    import io
    import exam
    from skeleton import build_rig_info, demo_skeleton, read_skeleton

    checks = []

    def check(name, cond, **extra):
        checks.append({"name": name, "pass": bool(cond), **extra})

    last = []

    def quiet(argv):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = run(argv)
        last[:] = [buf.getvalue()]
        return code

    L = Layout(H=384, W_FRONT=344, W_SIDE=344, M_PER_PX=1.7 * 1.53 / 344, GROUND_V=344)
    info, _ = build_rig_info(read_skeleton(demo_skeleton()))
    info["layout"] = L.as_dict()
    axis = np.array([0.3, 0.2, 0.93]) / np.linalg.norm([0.3, 0.2, 0.93])
    info["twocam"]["prop"] = {"object": "Mallet", "bone": "Hand.R", "grip_local": [0.0, 0.03, 0.0],
                              "axis_local": axis.tolist(), "length": 0.75}
    T = 30
    motion = exam.make_motion(info, seed=4, T=T, fps=24)
    grip, fixed = fk_prop(info, motion, info["twocam"]["prop"])

    def rot(k, deg):
        th = np.radians(deg)
        k = np.asarray(k, float) / np.linalg.norm(k)
        K = np.array([[0, -k[2], k[1]], [k[2], 0, -k[0]], [-k[1], k[0], 0]])
        return np.eye(3) + np.sin(th) * K + (1 - np.cos(th)) * K @ K

    # the truth: off the hand-fixed line by a slow turn, and a swing of 75 degrees over three frames
    turn = np.where(np.arange(T) < 14, 40.0 * np.arange(T) / 14, 40.0 + 75.0 * np.clip((np.arange(T) - 14) / 3, 0, 1))
    truth = np.array([rot([0.3, 1, 0.2], a) @ f for a, f in zip(turn, fixed)])
    truth /= np.linalg.norm(truth, axis=1, keepdims=True)

    grain_rng = np.random.default_rng(7)

    def film(path, dirs, hidden=(), value=30, background=130, n=None, grain=0.0, seam=None):
        """A line along dirs from the grip; grain: a noisy backdrop; seam: a second line (T x 3) drawn on every frame."""
        vw = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), 24.0, (L.W, L.H))
        pt = lambda p, x0=0: (int(round(p[0])) + x0, int(round(p[1])))  # noqa: E731

        def stroke(im, a, b):
            pa, sa = L.project(a)
            pb, sb = L.project(b)
            cv2.line(im, pt(pa), pt(pb), (value, value, value), 3, cv2.LINE_AA)
            cv2.line(im, pt(sa, L.W_FRONT), pt(sb, L.W_FRONT), (value, value, value), 3, cv2.LINE_AA)

        backdrop = None
        if grain:           # one picture for the whole clip: its specks hold still, as a printed backdrop's do
            backdrop = cv2.cvtColor(cv2.GaussianBlur((background + grain_rng.normal(0, grain, (L.H, L.W))).clip(0, 255)
                                                     .astype(np.uint8), (0, 0), 0.7), cv2.COLOR_GRAY2BGR)
        for t in range(T if n is None else n):
            im = np.full((L.H, L.W, 3), background, np.uint8) if backdrop is None else backdrop.copy()
            im[L.GROUND_V:] = background + 22
            if seam is not None:
                stroke(im, grip[t], grip[t] + seam[t] * 0.75)
            if t not in hidden:
                stroke(im, grip[t], grip[t] + dirs[t] * 0.75)
            vw.write(im)
        vw.release()

    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        ri = td / "rig_info.json"; ri.write_text(json.dumps(info))
        mo = td / "motion.json"; mo.write_text(json.dumps(motion))
        det = dict(exam.perfect_det(info, exam.fk_joints(info, motion), fps=24))
        np.savez(td / "det.npz", **det)
        hidden = (21, 22)
        film(td / "dark.mp4", truth, hidden)
        base = [str(td / "det.npz"), str(mo), str(ri)]
        code = quiet([str(td / "dark.mp4")] + base + [str(td / "dark.json"), "--overlay", str(td / "over.mp4"),
                                                       "--device", "cpu"])
        rep = json.loads(last[0])
        doc = json.loads((td / "dark.json").read_text()) if (td / "dark.json").exists() else {}
        d = np.asarray(doc.get("direction", np.zeros((T, 3))))
        err = np.degrees(np.arccos(np.clip((d * truth).sum(1), -1, 1)))
        seen = np.array([t for t in range(T) if t not in hidden])
        check("a dark line on grey: tracked, both gates pass, exit 0", code == 0, code=code, gates=rep.get("gates"))
        check("the direction follows the truth, also through a fast swing (p95 under 12 deg on the frames in view)",
              np.percentile(err[seen], 95) < 12, p95=round(float(np.percentile(err[seen], 95)), 2),
              worst=round(float(err[seen].max()), 2))
        check("the prop-track/1 file", doc.get("schema") == "prop-track/1" and doc.get("frames") == T and d.shape == (T, 3)
              and len(doc.get("confidence", [])) == T and np.allclose(np.linalg.norm(d, axis=1), 1, atol=1e-3))
        check("frames where the prop is hidden are low confidence and carry a direction between their neighbours",
              set(hidden) <= set(doc.get("low_confidence_frames", [])) and all(err[t] < 45 for t in hidden),
              low=doc.get("low_confidence_frames"), hidden_err=[round(float(err[t]), 1) for t in hidden])
        check("the overlay is written", (td / "over.mp4").exists() and (td / "over.mp4").stat().st_size > 0)
        g = {x["name"]: x for x in rep.get("gates", [])}
        check("the tracked line covers the picture better than the hand-fixed line",
              g.get("prop.track_vs_hand", {}).get("pass") and rep["tracked_mean"] > rep["hand_fixed_mean"],
              tracked=rep.get("tracked_mean"), hand=rep.get("hand_fixed_mean"))
        if code == 0:
            contract_sample("prop_track", "dark", rep)
        film(td / "light.mp4", truth, (), value=235)
        code = quiet([str(td / "light.mp4")] + base + [str(td / "light.json"), "--polarity", "light", "--device", "cpu"])
        dl = np.asarray(json.loads((td / "light.json").read_text())["direction"])
        el = np.degrees(np.arccos(np.clip((dl * truth).sum(1), -1, 1)))
        check("--polarity light tracks a light line", code == 0 and np.percentile(el, 95) < 12, code=code,
              p95=round(float(np.percentile(el, 95)), 2))
        film(td / "held.mp4", fixed)
        code = quiet([str(td / "held.mp4")] + base + [str(td / "held.json"), "--device", "cpu"])
        rh = json.loads(last[0])
        gh = {x["name"]: x for x in rh["gates"]}["prop.track_vs_hand"]
        check("a prop where the fitted hand already holds it passes prop.track_vs_hand",
              code == 0 and gh["pass"] and gh["hand_fixed_cover"] >= FIXED_ON_SHARE, code=code, gate=gh)
        film(td / "none.mp4", truth, tuple(range(T)))
        code = quiet([str(td / "none.mp4")] + base + [str(td / "none.json"), "--device", "cpu"])
        rn = json.loads(last[0])
        check("a clip with no prop in it fails prop.track_low_share, exit 2",
              code == 2 and not {x["name"]: x for x in rn["gates"]}["prop.track_low_share"]["pass"], code=code)
        arm = fk_forearm(info, motion, info["twocam"]["prop"])
        film(td / "seam.mp4", arm)
        code = quiet([str(td / "seam.mp4")] + base + [str(td / "seam.json"), "--device", "cpu"])
        gs = {x["name"]: x for x in json.loads(last[0])["gates"]}
        check("no prop, a dark sleeve seam up the forearm: prop.track_off_forearm fails, exit 2",
              code == 2 and not gs["prop.track_off_forearm"]["pass"], code=code, gate=gs["prop.track_off_forearm"])
        film(td / "both.mp4", truth, seam=arm)
        code = quiet([str(td / "both.mp4")] + base + [str(td / "both.json"), "--device", "cpu"])
        eb = np.degrees(np.arccos(np.clip((np.asarray(json.loads((td / "both.json").read_text())["direction"]) * truth).sum(1),
                                          -1, 1)))
        check("the prop in a fast swing and a sleeve seam together: every gate passes and the track follows the prop",
              code == 0 and np.percentile(eb, 95) < 12, code=code, p95=round(float(np.percentile(eb, 95)), 2))
        second = np.array([rot(np.cross(f, [0.2, -0.5, 1]), 70.0) @ f for f in truth])
        film(td / "second.mp4", truth, seam=second)
        code = quiet([str(td / "second.mp4")] + base + [str(td / "second.json"), "--device", "cpu"])
        g2 = {x["name"]: x for x in json.loads(last[0])["gates"]}
        check("a second line through the grip, away from the forearm, does not fail prop.track_evidence",
              code == 0 and g2["prop.track_evidence"]["pass"], code=code, gate=g2["prop.track_evidence"])
        for sigma in (8.0, 16.0):
            film(td / "grain.mp4", truth, tuple(range(T)), grain=sigma)
            code = quiet([str(td / "grain.mp4")] + base + [str(td / "grain.json"), "--device", "cpu"])
            gg = {x["name"]: x for x in json.loads(last[0])["gates"]}
            check(f"no prop on a grainy backdrop (sigma {sigma:.0f}): prop.track_evidence fails, exit 2",
                  code == 2 and not gg["prop.track_evidence"]["pass"], code=code, gate=gg["prop.track_evidence"])
        film(td / "third.mp4", truth, tuple(t for t in range(T) if t % 3), grain=14.0)
        code = quiet([str(td / "third.mp4")] + base + [str(td / "third.json"), "--device", "cpu"])
        gp = {x["name"]: x for x in json.loads(last[0])["gates"]}
        check("the prop on one frame in three over texture: prop.track_evidence fails, exit 2",
              code == 2 and not gp["prop.track_evidence"]["pass"], code=code, gate=gp["prop.track_evidence"])
        far_off = np.array([rot([0.3, 1, 0.2], 120.0) @ f for f in fixed])
        film(td / "far.mp4", far_off)
        code = quiet([str(td / "far.mp4")] + base + [str(td / "far.json"), "--device", "cpu"])
        ef = np.degrees(np.arccos(np.clip((np.asarray(json.loads((td / "far.json").read_text())["direction"]) * far_off).sum(1),
                                          -1, 1)))
        check("a prop 120 deg off the fitted hand from the first frame: the first frames are read, not pulled to the fit",
              code == 0 and float(ef[:5].max()) < 8, code=code, first=[round(float(x), 1) for x in ef[:5]])
        stray = truth.copy()
        for f in (6, 7, 8):
            stray[f] = rot(np.cross(truth[f], [0, 0.3, 1]), 45.0) @ truth[f]
        film(td / "stray.mp4", stray)
        code = quiet([str(td / "stray.mp4")] + base + [str(td / "stray.json"), "--device", "cpu"])
        rs = json.loads(last[0])
        check("a stray line for three frames is listed as an excursion and not gated", code == 0
              and [6, 7, 8] in rs["excursion_frames"], code=code, excursions=rs["excursion_frames"])
        shifted = json.loads(json.dumps(motion))
        shifted["sync"] = {"front_shift_frames": [2.0] * T}
        (td / "shifted.json").write_text(json.dumps(shifted))
        vw = cv2.VideoWriter(str(td / "late.mp4"), cv2.VideoWriter_fourcc(*"mp4v"), 24.0, (L.W, L.H))
        for t in range(T):
            im = np.full((L.H, L.W, 3), 130, np.uint8)
            im[L.GROUND_V:] = 152
            tf = max(0, t - 2)            # the front half plays two frames behind
            pf, _ = L.project(grip[tf]); ef, _ = L.project(grip[tf] + truth[tf] * 0.75)
            _, ps = L.project(grip[t]); _, es = L.project(grip[t] + truth[t] * 0.75)
            pt = lambda p, x0=0: (int(round(p[0])) + x0, int(round(p[1])))  # noqa: E731
            cv2.line(im, pt(pf), pt(ef), (30, 30, 30), 3, cv2.LINE_AA)
            cv2.line(im, pt(ps, L.W_FRONT), pt(es, L.W_FRONT), (30, 30, 30), 3, cv2.LINE_AA)
            vw.write(im)
        vw.release()
        code = quiet([str(td / "late.mp4"), str(td / "det.npz"), str(td / "shifted.json"), str(ri), str(td / "late.json"),
                      "--overlay", str(td / "late_over.mp4"), "--device", "cpu"])
        rl = json.loads(last[0])
        ds = np.asarray(json.loads((td / "late.json").read_text())["direction"])
        es = np.degrees(np.arccos(np.clip((ds * truth).sum(1), -1, 1)))[:T - 2]
        check("a re-timed front view is read at its matched frame", rl.get("front_retimed") is True
              and np.percentile(es, 90) < 15, p90=round(float(np.percentile(es, 90)), 2))

        swing = [t for t in range(15, 19) if es[t] < 3]    # the 1-2-1 smoothing rounds the swing's corners

        def on_line(mp4):
            """The share of the front picture's dark line within 3.5 px of the line drawn on it, over the swing."""
            cap = cv2.VideoCapture(str(mp4))
            shares = []
            for t in range(T):
                ok, im = cap.read()
                if not ok:
                    break
                if t in swing:
                    dark = np.argwhere(cv2.cvtColor(im[:, :L.W_FRONT], cv2.COLOR_BGR2GRAY)[:L.GROUND_V] < 85)[:, ::-1]
                    a, b = L.project(grip[t])[0], L.project(grip[t] + ds[t] * 0.75)[0]
                    w = np.clip((dark - a) @ (b - a) / max(float((b - a) @ (b - a)), 1e-6), 0, 1)
                    shares.append(float(np.mean(np.linalg.norm(dark - (a + w[:, None] * (b - a)), axis=1) <= 3.5)))
            cap.release()
            return float(np.mean(shares)) if shares and len(shares) == len(swing) else 0.0

        write_overlay(td / "late_raw.mp4", td / "late.mp4", det["calib"].astype(np.float32), grip, ds,
                      np.zeros(T, bool), 0.75, L, 24.0)
        matched, raw = on_line(td / "late_over.mp4"), on_line(td / "late_raw.mp4")
        check("the overlay of a re-timed clip draws the front line on the picture it was read from",
              len(swing) >= 2 and matched >= 0.8 and raw <= 0.5, frames=swing, matched=round(matched, 3),
              without_front_index=round(raw, 3))
        film(td / "short.mp4", truth, (), n=T - 3)
        check("a video of another length is refused, exit 1",
              quiet([str(td / "short.mp4")] + base + [str(td / "x.json"), "--device", "cpu"]) == 1)
        plain = json.loads(json.dumps(info))
        del plain["twocam"]["prop"]
        (td / "plain.json").write_text(json.dumps(plain))
        check("a rig without twocam.prop is refused, exit 1",
              quiet([str(td / "dark.mp4"), str(td / "det.npz"), str(mo), str(td / "plain.json"), str(td / "x.json")]) == 1)
        cuda = quiet([str(td / "dark.mp4")] + base + [str(td / "x.json"), "--device", "cuda"])
        check("--device cuda without CUDA is refused, exit 1 (with CUDA it runs)",
              (cuda == 1) != torch.cuda.is_available() and cuda in (0, 1, 2), code=cuda)
    ok = all(c["pass"] for c in checks)
    print(json.dumps({"tool": "prop_track.py", "selftest": "pass" if ok else "fail", "checks": len(checks),
                      "failed": [c for c in checks if not c["pass"]],
                      "notes": {c["name"]: {k: v for k, v in c.items() if k not in ("name", "pass")} for c in checks
                                if len(c) > 2}}))
    return 0 if ok else 1


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if "--selftest" in argv or argv[:1] == ["selftest"]:
        return selftest()
    return run(argv)


if __name__ == "__main__":
    sys.exit(main())
