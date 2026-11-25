#!/usr/bin/env python3
"""solve.py — fit the rig to the joints read from both views: one pose per frame, smooth, inside the joint limits.

Ported from patch-gg/anymove (https://github.com/patch-gg/anymove), mocap/solve.py, commit
7a82a0a8fadffddd5c24fabf0697d9b6c814ce6e, Apache License 2.0. The fit (forward kinematics in torch, the
sigmoid-bounded Euler angles, the analytic IK start, the Kabsch root, the annealed Cauchy loss, the time warp,
the swap fix, the agreement and sync scores) is upstream's, with its constants and its order of operations.
Changes from upstream:
- The layout comes from rig_info.json's "layout" block, not from module constants or MOCAP_CREATURE.
- Feet, ground joints and limb pairs come from rig_info's "twocam" block, which skeleton.py and
  blender/prepare_rig.py write from the humanoid contract (Foot / Toes / ToesTip, sides from the .L/.R suffix),
  instead of the wolf and dragon names (LEGS, fpaw/ftoe/hpaw/htoe). The ground term takes each foot joint's
  rest height as its floor clearance (a heel or a ball does not sink below where it stands at rest).
- A bone may carry a limit_frame (its anatomical frame): its Euler angles and limits are then read in that
  frame, so the limits mean the same whatever the bone's roll. Upstream rigs carry none and fit as before.
- --compat-anymove CREATURE.json reads an upstream rig_info.json with upstream's names (feet from the
  creature.json, ground on fpaw/ftoe/hpaw/htoe, LEGS for --fix-swaps): the same fit as upstream.
- The joint-acceleration weight is 0.005 for the humanoid (--acc-weight; upstream's 0.02 with --compat-anymove):
  upstream's weight trades a fast arm swing for a smoother, different arm pose.
- The joint-acceleration term is robust per joint and frame: quadratic up to --acc-delta-px (10 px/frame^2), then
  Cauchy (delta^2 log(1 + a^2 / delta^2)), so a strike's hand (100-200 px/frame^2) is no longer pulled back onto
  a smooth path against the bounded reprojection loss; reading jitter (a few px/frame^2) is smoothed as before.
  --acc-delta-px 0 is upstream's quadratic term (the default with --compat-anymove).
- --device cpu|cuda|auto (upstream picked CUDA when present, as auto does). The fit runs in float64, which MPS does not have, so a
  Mac fits on the CPU.
- The two-view agreement and the reprojection error per frame become gates (the same names and defaults as
  <skills>/blender-retarget/scripts/motion_metrics.py), and --samples-out writes motion-samples/1 for
  motion_metrics with the two_view block. One JSON report replaces upstream's prints; motion.json keeps
  upstream's keys and adds local_quat (per-bone pose rotation, for rigs with limit frames), the per-frame errors,
  gates and a record carrying the source video as an input. The samples carry sole_offsets (each foot joint's
  rest height, so motion_metrics finds plants on a sole, not an ankle) and reading_joints (the joints triangulated
  straight from the readings, so motion_metrics tells a pop the video has from one the fit added).
- --despike (on by default; --no-despike): after the fit, a single- or two-frame pop on a bone's segment that the
  readings do not show (motion_metrics' pop test, the readings' speed as the reference, 3 cm move floor) is
  replaced by the slerp of the bone's local rotation between the frames around it, inside the limits, and the
  joints and errors are recomputed; the report lists {"despiked": [{"bone", "frames"}]}.
- --prop-track FILE (off by default): two orthographic views do not see rotation about a limb, so a rigid prop on the
  hand can point the wrong way in a strike while the arm is right. prop_track.py reads the prop's direction from the
  video; this flag fits the hand to it, and the prop stays a bone-parented child of the hand.

usage:
    solve.py DET.npz RIG_INFO.json OUT_MOTION.json [--samples-out SAMPLES.json] [--no-align] [--fix-swaps]
             [--iters 1500] [--acc-weight 0.005] [--acc-delta-px 10] [--device cpu|cuda|auto] [--agreement-min 0.8]
             [--reproj-p95-px 8] [--limb-px 32] [--no-despike] [--compat-anymove CREATURE.json] [--video CLIP.mp4]
             [--prop-track TRACK.json [--prop-weight 150] [--prop-wrist-px 24] [--prop-iters 400]] [--verbose]
    solve.py --selftest
Before fitting, the side view's left and right limbs can be checked against the front view (--fix-swaps): a joint
has the same height in both halves, so if swapping a pair in the side view makes the heights agree better, the
side reader mixed up the near and far limb. Painted limbs make the labels trustworthy, so this is off by default.
The same height test gives the sync score and the best lag; when re-timing cuts the height gap by more than 15 %,
the front view is time-warped onto the side view's timeline (--no-align skips it).

Gates (exit 2 when one fails):
  two_view_agreement            mean correlation of the feet's heights between the views over the clip
                                (rig_info twocam.agreement_joints), >= --agreement-min (0.8), on the frames where
                                the joint reads with confidence >= 0.3 in both views (detect's --min-conf default;
                                a foot hidden in one view reads low there, somewhere else); paw_agreement.frames_used
                                says how many. A foot with fewer than 8 such frames or a quarter of the clip gives
                                no correlation, and neither does a planted foot: it counts when its height spread
                                (the std clipped to the 5th-95th percentiles, so one misread frame does not count)
                                is at least 4.5 px x H / 768 in either view. When a foot lacked confident frames
                                and none counts the gate fails (value null, `unread` names the feet; --agreement-min
                                -1 turns it off). When every foot was read and stayed planted the score comes from
                                the other joints that move: an arm or leg joint's height relative to its own limb's
                                root, any other joint's relative to the root, spread at least 6.5 px x H / 768 in
                                either view, as read and relative to that base (a planted ankle under a bobbing root
                                moves only relative to it), at least 3 such joints. The score is then the worst
                                limb's mean correlation (paw_agreement.agreement_source "moving_joints",
                                paw_agreement.limb_scores and worst_limb, moving_joints the correlations; otherwise
                                "feet"). When nothing moves the gate is left out and the clip is judged by
                                reprojection (a warning says which case).
  two_view_reprojection_p95_px  per frame, the median over joints of the distance between the fitted joints'
                                projections and the readings, on the axes the fit trusts (front: left-right; side:
                                both), averaged over the two views; p95 over frames <= --reproj-p95-px x H / 768
                                (8 px at 768). The per-view means are reported beside it (reproj_px).
  two_view_limb_reprojection_px per frame, the worst of the hands and feet, each on the trusted axes averaged over
                                the views that read it with confidence >= 0.3; the median of each 3-frame run, worst
                                run <= --limb-px x H / 768 (32 px at 768); `frame` names the run's centre and
                                limb_worst the five worst frames. A rig without Hand/Foot keypoints has no such gate.
  prop.axis_error_p95_deg       with --prop-track: the angle between the prop axis (the hand bone's rotation times
                                twocam.prop.axis_local) and the tracked direction, p95 over all frames <= 15.
  prop.axis_error_worst3_deg    with --prop-track: the worst mean of that angle over 3 consecutive frames <= 30.
With --prop-track the normal fit runs first. A search inside the limits then seeds the forearm's and the hand's Euler
angles: forearm Y turns the bend plane and swings the wrist whenever the elbow is bent, so each candidate is scored on
the prop angle and on how far it takes the wrist from the fit, and one path through the candidates over time keeps the
twist from flipping between frames. A refit of that arm (upper arm, forearm, hand) follows, with a robust,
confidence-weighted term on the prop angle (--prop-weight) and a hinge past --prop-wrist-px (x H / 768) on the wrist's
distance from the unconstrained fit; the upper arm is free so it can carry the wrist back. The despike covers that arm
too, but the readings do not show the turn, so a repair stands only while the prop angle on the repaired frames rises
by at most 8 deg and both prop gates still pass over the clip. When one bone's repair fails that test the upper arm,
forearm and hand are slerped together over the same frames and judged again; a pop neither repair may touch stays,
listed under the "prop" block's despike_kept. That block also gives the search's reachable floor, the seed and final errors, the per-frame
errors, the hand's shift from the unconstrained fit and the largest twist step.
Exit codes: 0 every gate passed (or the selftest passed), 2 a gate failed, 1 refused input or an error.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import tempfile
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from layout import MIN_CONF, Layout  # noqa: E402
from skeleton import mat_to_quat, mirror_name, side_of, stem  # noqa: E402

torch = None  # imported by need_torch(), so --help and py_compile work without it

AGREEMENT_MIN, REPROJ_P95_PX, REPROJ_REF_HEIGHT = 0.8, 8.0, 768
AGREE_MIN_FRAMES = 8   # confident frames a foot needs before its correlation counts
# height spread (std, px at H 768) under which a joint is read as not moving. Two reads of one signal under noise n
# correlate at 1 - n^2 / spread^2, so 2 px of reader noise leaves a foot at 4.5 px just above the 0.8 limit; a joint
# read relative to the root carries the root's noise too (n * sqrt(2)), hence 6.5
AGREE_FOOT_SPREAD_PX, AGREE_JOINT_SPREAD_PX = 4.5, 6.5
AGREE_MIN_JOINTS = 3   # moving joints the fallback needs before its mean counts
# weight of the joint-acceleration term: upstream's 0.02 smooths a fast hand away (a strike's hand accelerates at
# tens of m/s^2); the humanoid default keeps it. Raise it for jittery readings, lower it for fast strikes.
ACC_UPSTREAM, ACC_HUMANOID = 0.02, 0.005
# px/frame^2 at which the acceleration term turns from quadratic to Cauchy, per joint and frame: reading jitter sits
# well under it, a strike's hand far over it (100-200), so a strike costs log(1 + a^2/delta^2), not a^2
ACC_DELTA_PX = 10.0
# the hands and feet, scored on their own: a one-arm miss is a few joints of 37 and hides under the all-joint median,
# and a strike is a few frames of a clip, which hide under any p95 over frames; so the gate takes the worst run of
# LIMB_RUN frames (its median: a one-frame reader slip passes, a miss over two frames of three does not)
LIMB_JOINTS = ("Hand.L", "Hand.R", "Foot.L", "Foot.R")
LIMB_PX, LIMB_RUN = 32.0, 3
# upstream's wolf/dragon names, used only with --compat-anymove
LEGACY_LEGS = {"F": ["scap", "shoulder", "elbow", "wrist", "fpaw", "ftoe"], "H": ["hip", "knee", "hock", "hpaw", "htoe"]}
LEGACY_GROUND = ("fpaw", "ftoe", "hpaw", "htoe")
LEGACY_FEET = ["fpaw_L", "fpaw_R", "hpaw_L", "hpaw_R"]
DESPIKE_MIN_MOVE = 0.03  # m: the pop floor capture gates with (motion_metrics --pops-min-move)
METRICS_DIR = Path(__file__).resolve().parents[3] / "blender-retarget" / "scripts"
PROP_P95_DEG, PROP_WORST3_DEG = 15.0, 30.0   # the prop-axis gates: over all frames, and the worst 3-frame mean
# the term on the prop angle: Cauchy scale PROP_DELTA_DEG, so a frame the track got wrong stops pulling; the weight
# outruns the reading of the hand's tip, which a fist round a handle hides anyway
PROP_WEIGHT, PROP_DELTA_DEG, PROP_ITERS = 150.0, 20.0, 400
# px at H 768 the wrist may leave the unconstrained fit before a hinge holds it: under the limb gate's 32 px, with
# room for the reader's own error
PROP_WRIST_PX = 24.0
PROP_WRIST_WEIGHT = 2.0  # per px^2 past the budget
PROP_MIN_WEIGHT = 0.01   # a frame's weight is its confidence squared, as the readings'; a hidden prop still pulls a little
PROP_REPAIR_RISE_DEG = 8.0   # how far a despike repair may raise the prop angle on the frames it replaces


def need_torch():
    global torch
    if torch is None:
        import torch as _t
        torch = _t
    return torch


class Spec:
    """What the fit needs besides the rig: the layout, feet, ground clearances and limb pairs."""

    def __init__(self, info: dict, compat: dict | None = None):
        self.layout = Layout.from_rig_info(info)
        names = [k["name"] for k in info["keypoints"]]
        tc = info.get("twocam") or {}
        if compat is not None:
            self.feet = compat.get("feet", LEGACY_FEET)
            self.ground = {n: 0.0 for n in names if any(n.startswith(p) for p in LEGACY_GROUND)}
            self.pairs = {}
            for k, stems in LEGACY_LEGS.items():
                self.pairs[k] = [(f"{s}_L", f"{s}_R") for s in stems if f"{s}_L" in names]
        else:
            self.feet = tc.get("agreement_joints", [])
            self.ground = {n: float(h) for n, h in (tc.get("ground") or {}).items() if n in names}
            self.pairs = {k: [tuple(p) for p in v] for k, v in (tc.get("limb_pairs") or {}).items()}


def leg_pairs(names, spec):
    """Index pairs (left, right) of every limb joint, grouped per limb pair."""
    return {k: [(names.index(a), names.index(b)) for a, b in v if a in names and b in names]
            for k, v in spec.pairs.items()}


def fix_swaps(d, names, spec, margin=4.0):
    """Swap near/far limbs in the side view where the heights say the reader mixed them up."""
    fv, sv = d["front_uv"][..., 1], d["side_uv"][..., 1]
    c = np.minimum(d["front_conf"], d["side_conf"]).clip(0, 1)
    swapped = {}
    for k, pairs in leg_pairs(names, spec).items():
        if not pairs:
            continue
        L, R = np.array(pairs).T
        same = (c[:, L] * np.abs(sv[:, L] - fv[:, L]) + c[:, R] * np.abs(sv[:, R] - fv[:, R])).sum(1)
        swap = (c[:, L] * np.abs(sv[:, R] - fv[:, L]) + c[:, R] * np.abs(sv[:, L] - fv[:, R])).sum(1)
        gain = (same - swap) / len(pairs)
        gain = np.array([np.median(gain[max(0, t - 2):t + 3]) for t in range(len(gain))])
        do = gain > margin
        for t in np.where(do)[0]:
            d["side_uv"][t, L], d["side_uv"][t, R] = d["side_uv"][t, R].copy(), d["side_uv"][t, L].copy()
            d["side_conf"][t, L], d["side_conf"][t, R] = d["side_conf"][t, R].copy(), d["side_conf"][t, L].copy()
        swapped[k] = int(do.sum())
    return swapped


def height_features(uv, conf, names):
    """Per-frame heights that do not care about left/right labels: middle joints as they are, each limb pair as its
    mean height and its height difference. Returns (T, K) features and (T, K) weights."""
    v = uv[..., 1]
    feats, w = [], []
    for i, n in enumerate(names):
        s = side_of(n)
        if not s:
            feats.append(v[:, i]); w.append(conf[:, i])
        elif s == "L":
            a, b = i, names.index(mirror_name(n))
            c = np.minimum(conf[:, a], conf[:, b])
            feats += [(v[:, a] + v[:, b]) / 2, np.abs(v[:, a] - v[:, b])]
            w += [c, c]
    return np.stack(feats, 1), np.stack(w, 1).clip(0, 1)


def align_views(d, names, band=48, step_penalty=1.0):
    """Video models often play the two halves out of step (one view runs ahead). Match the halves frame to frame
    with dynamic time warping on joint heights, which both views share, and resample the front view onto the side
    view's timeline. Returns how far each side frame's match was moved, in frames."""
    F, Fw = height_features(d["front_uv"], d["front_conf"], names)
    S, Sw = height_features(d["side_uv"], d["side_conf"], names)
    T = len(F)
    C = np.full((T, T), np.inf)
    for i in range(T):
        lo, hi = max(0, i - band), min(T, i + band + 1)
        w = np.minimum(Fw[i][None], Sw[lo:hi])
        C[i, lo:hi] = (w * np.abs(F[i][None] - S[lo:hi])).sum(1) / w.sum(1).clip(1e-6)
    D = np.full((T, T), np.inf)
    D[0, 0] = C[0, 0]
    for i in range(T):
        for j in range(max(0, i - band), min(T, i + band + 1)):
            if i == j == 0:
                continue
            best = min(D[i - 1, j - 1] if i and j else np.inf, D[i - 1, j] + step_penalty if i else np.inf,
                       D[i, j - 1] + step_penalty if j else np.inf)
            D[i, j] = C[i, j] + best
    i, j, path = T - 1, T - 1, [(T - 1, T - 1)]
    while i or j:
        cands = [(D[i - 1, j - 1], i - 1, j - 1) if i and j else (np.inf, 0, 0),
                 (D[i - 1, j], i - 1, j) if i else (np.inf, 0, 0), (D[i, j - 1], i, j - 1) if j else (np.inf, 0, 0)]
        _, i, j = min(cands)
        path.append((i, j))
    path = np.array(path[::-1])
    match = np.array([path[path[:, 1] == j, 0].mean() for j in range(T)])  # front frame for each side frame
    match = np.convolve(np.pad(match, 3, mode="edge"), np.ones(7) / 7, mode="valid")  # no stair steps
    t = np.arange(T)
    for k in ("front_uv", "front_conf"):
        a = d[k].reshape(T, -1)
        d[k] = np.stack([np.interp(match, t, a[:, c]) for c in range(a.shape[1])], 1).reshape(d[k].shape)
    return match - t


def robust_spread(x) -> float:
    """Std of x clipped to its 5th-95th percentiles: a footfall keeps its spread, one misread frame does not."""
    lo, hi = np.percentile(x, [5, 95])
    return float(np.clip(x, lo, hi).std())


def height_corr(a, b) -> float:
    """Correlation of two height tracks; 0 when one of them is flat (one view moves, the other does not)."""
    return float(np.corrcoef(a, b)[0, 1]) if min(a.std(), b.std()) > 1e-6 else 0.0


def limb_groups(info: dict) -> dict:
    """{joint: (limb, the limb's root joint)} from rig_info's solved bones and twocam.paint: an arm is read from its
    shoulder ball joint, a leg from its hip joint. Joints that belong to no limb are not listed."""
    bones = {b["name"]: b for b in info.get("bones", [])}
    out = {}
    for limb, p in ((info.get("twocam") or {}).get("paint") or {}).items():
        chain = [bones[n] for n in p.get("bones", []) if n in bones]
        if chain:
            base = chain[0]["head_joint"]
            out.update({j: (limb, base) for b in chain for j in (b["head_joint"], b["tail_joint"]) if j != base})
    return out


def paw_agreement(d, names, feet, min_conf=MIN_CONF, H=REPROJ_REF_HEIGHT, foot_joints=(), root=None, limbs=None):
    """Correlation of each foot's height between the two views over the clip: +1 when both halves show the same
    footfalls, near 0 or negative when the video model animated the views differently. Only the frames where the
    joint is read with confidence >= min_conf in both views count (a foot hidden behind the other leg in the side
    view reads at low confidence, somewhere else); a joint needs AGREE_MIN_FRAMES of them and a quarter of the
    clip, else it is left out. frames_used says how many frames each joint's correlation read.

    A planted foot's height is reader noise, so a foot counts only when its robust_spread clears
    AGREE_FOOT_SPREAD_PX (x H / 768) in either view: a foot stepping in one view alone is a disagreement, and one
    misread frame does not reach the floor. When every foot was read and none counts, the score comes from the
    other joints that move (not foot_joints, not the root). limbs (limb_groups) reads each arm or leg joint
    relative to its own limb's root and every other joint relative to the root, so a bow both views share cannot
    vouch for a limb. A joint qualifies when its robust spread reaches AGREE_JOINT_SPREAD_PX in either view, both
    as read and relative to its base (a planted ankle under a bobbing root moves only relative to it). With at
    least AGREE_MIN_JOINTS of them the score is the worst limb's mean correlation. agreement_source says which
    ("feet", "moving_joints", or None with no score), joints_used lists them, moving_joints holds the fallback's
    correlations, limb_scores each limb's mean and worst_limb the one that sets the score."""
    out, used = {}, {}
    T = len(d["front_uv"])
    need = max(AGREE_MIN_FRAMES, -(-T // 4))
    scale = H / REPROJ_REF_HEIGHT
    conf = np.minimum(d["front_conf"], d["side_conf"])
    fv, sv = d["front_uv"][..., 1], d["side_uv"][..., 1]
    floor = AGREE_FOOT_SPREAD_PX * scale
    for k in feet:
        if k in names:
            j = names.index(k)
            m = conf[:, j] >= min_conf
            used[k] = int(m.sum())
            a, b = fv[m, j], sv[m, j]
            out[k] = None
            if used[k] >= need and max(robust_spread(a), robust_spread(b)) >= floor:
                out[k] = height_corr(a, b)
    vals = {k: out[k] for k in used if out[k] is not None}
    source = "feet" if vals else None
    score = float(np.mean(list(vals.values()))) if vals else None
    if not vals and used and all(n >= need for n in used.values()):
        skip = set(feet) | set(foot_joints) | {root}
        floor = AGREE_JOINT_SPREAD_PX * scale
        moving, groups = {}, {}
        for j, k in enumerate(names):
            if k in skip:
                continue
            limb, base = (limbs or {}).get(k, ("trunk", root))
            r = names.index(base) if base in names else None
            m = conf[:, j] >= min_conf if r is None else np.minimum(conf[:, j], conf[:, r]) >= min_conf
            if m.sum() < need:
                continue
            a, b = fv[m, j] - (0 if r is None else fv[m, r]), sv[m, j] - (0 if r is None else sv[m, r])
            if max(robust_spread(fv[m, j]), robust_spread(sv[m, j])) >= floor \
                    and max(robust_spread(a), robust_spread(b)) >= floor:
                moving[k] = height_corr(a, b)
                groups.setdefault(limb, []).append(moving[k])
        if len(moving) >= AGREE_MIN_JOINTS:
            vals, source = moving, "moving_joints"
            limb_scores = {g: float(np.mean(v)) for g, v in groups.items()}
            out["worst_limb"] = min(limb_scores, key=limb_scores.get)
            score = limb_scores[out["worst_limb"]]
            out["limb_scores"] = {g: round(v, 4) for g, v in limb_scores.items()}
            out["moving_joints"] = {k: round(v, 4) for k, v in moving.items()}
    out["score"] = score
    out["agreement_source"] = source
    out["joints_used"] = list(vals)
    out["frames_used"] = used
    out["frames_needed"] = need
    out["min_conf"] = min_conf
    return out


def sync_report(d):
    """Mean height disagreement between the halves (layout px) and the lag (frames) that minimises it."""
    fv, sv = d["front_uv"][..., 1], d["side_uv"][..., 1]
    c = np.minimum(d["front_conf"], d["side_conf"]).clip(0, 1)
    err = (c * np.abs(fv - sv)).sum(1) / c.sum(1).clip(1e-6)
    best = None
    T = len(fv)
    for lag in range(-12, 13):
        a = fv[max(0, lag):T + min(0, lag)]
        b = sv[max(0, -lag):T + min(0, -lag)]
        e = np.abs(a - b).mean()
        if best is None or e < best[1]:
            best = (lag, e)
    return {"mean_height_gap_px": float(err.mean()), "worst_frame_gap_px": float(err.max()),
            "per_frame_gap_px": err.round(2).tolist(), "best_lag_frames": best[0], "gap_at_best_lag_px": float(best[1])}


def euler_xyz(a):
    """Blender Euler XYZ (applied X, then Y, then Z) to rotation matrices: Rz @ Ry @ Rx."""
    x, y, z = a.unbind(-1)
    cx, sx, cy, sy, cz, sz = x.cos(), x.sin(), y.cos(), y.sin(), z.cos(), z.sin()
    o, l = torch.zeros_like(x), torch.ones_like(x)
    Rx = torch.stack([l, o, o, o, cx, -sx, o, sx, cx], -1).view(*x.shape, 3, 3)
    Ry = torch.stack([cy, o, sy, o, l, o, -sy, o, cy], -1).view(*x.shape, 3, 3)
    Rz = torch.stack([cz, -sz, o, sz, cz, o, o, o, l], -1).view(*x.shape, 3, 3)
    return Rz @ Ry @ Rx


def axis_angle(v):
    th = v.norm(dim=-1, keepdim=True).clamp(min=1e-8)
    k = v / th
    K = torch.zeros(*v.shape[:-1], 3, 3, dtype=v.dtype, device=v.device)
    K[..., 0, 1], K[..., 0, 2], K[..., 1, 0] = -k[..., 2], k[..., 1], k[..., 2]
    K[..., 1, 2], K[..., 2, 0], K[..., 2, 1] = -k[..., 0], -k[..., 1], k[..., 0]
    th = th[..., None]
    return torch.eye(3, dtype=v.dtype, device=v.device) + th.sin() * K + (1 - th.cos()) * K @ K


class Rig:
    def __init__(self, info, dev="cpu"):
        need_torch()
        self.names = [b["name"] for b in info["bones"]]
        self.parent = [b["parent"] for b in info["bones"]]
        B = torch.tensor([b["matrix_local"] for b in info["bones"]], dtype=torch.float64, device=dev)
        self.B = B
        self.L = torch.tensor([b["length"] for b in info["bones"]], dtype=torch.float64, device=dev)
        # rest offset of each bone in its parent's frame
        self.off = torch.stack([B[i] if p < 0 else torch.linalg.inv(B[p]) @ B[i] for i, p in enumerate(self.parent)])
        lim = np.radians(np.array([b["limits_deg"] for b in info["bones"]], float))
        self.lo = torch.tensor(lim[..., 0], device=dev)
        self.hi = torch.tensor(lim[..., 1], device=dev)
        # limit frames (anatomical -> local); None for upstream rigs, whose Euler angles are local
        if any("limit_frame" in b for b in info["bones"]):
            self.C = torch.tensor([b.get("limit_frame", np.eye(3).tolist()) for b in info["bones"]],
                                  dtype=torch.float64, device=dev)
        else:
            self.C = None
        self.kp = [(k["bone"], k["end"]) for k in info["keypoints"]]
        self.kp_names = [k["name"] for k in info["keypoints"]]
        self.rest_kp = torch.tensor([k["rest"] for k in info["keypoints"]], dtype=torch.float64, device=dev)

    def local(self, R):
        """Rotations read in each bone's limit frame to its local frame: C R C^T."""
        return R if self.C is None else self.C @ R @ self.C.transpose(-1, -2)

    def forward(self, trans, root_rot, eul):
        """trans (T,3) world offset, root_rot (T,3,3) root basis, eul (T,nb,3) Euler for every bone (root ignored)."""
        T, nb = eul.shape[:2]
        R = self.local(euler_xyz(eul))
        P = [None] * nb
        for i, p in enumerate(self.parent):
            basis = torch.zeros(T, 4, 4, dtype=eul.dtype, device=eul.device)
            basis[:, :3, :3] = root_rot if p < 0 else R[:, i]
            basis[:, 3, 3] = 1
            if p < 0:
                M = self.off[i].expand(T, 4, 4) @ basis
                M = M.clone()
                M[:, :3, 3] += trans
            else:
                M = P[p] @ self.off[i] @ basis
            P[i] = M
        P = torch.stack(P, 1)
        joints = []
        for b, end in self.kp:
            if end == "head":
                joints.append(P[:, b, :3, 3])
            else:
                joints.append(P[:, b, :3, 1] * self.L[b] + P[:, b, :3, 3])
        return torch.stack(joints, 1), P


def project(J, L: Layout):
    v = L.H / 2 - (J[..., 2] - L.Z_CENTER) / L.M_PER_PX
    f = torch.stack([L.W_FRONT / 2 + J[..., 0] / L.M_PER_PX, v], -1)
    s = torch.stack([L.W_SIDE / 2 - J[..., 1] / L.M_PER_PX, v], -1)
    return f, s


def triangulate(d, L: Layout, front_height_weight=0.25):
    """Joints in metres: x from the front view, y from the side view, height mostly from the side view."""
    fx = (d["front_uv"][..., 0] - L.W_FRONT / 2) * L.M_PER_PX
    sy = -(d["side_uv"][..., 0] - L.W_SIDE / 2) * L.M_PER_PX
    fz = L.Z_CENTER + (L.H / 2 - d["front_uv"][..., 1]) * L.M_PER_PX
    sz = L.Z_CENTER + (L.H / 2 - d["side_uv"][..., 1]) * L.M_PER_PX
    w1, w2 = front_height_weight * d["front_conf"].clip(1e-3), d["side_conf"].clip(1e-3)
    return np.stack([fx, sy, (fz * w1 + sz * w2) / (w1 + w2)], -1)


def root_from_triangulation(tri, conf, rig, names, info):
    """Per-frame root rotation (as the basis of the root bone, axis-angle) from the points that ride rigidly on it
    (its two ends and the heads of the bones hung straight off it), by weighted Kabsch against the rest pose;
    smoothed over time."""
    bones = info["bones"]
    ride = {bones[0]["head_joint"], bones[0]["tail_joint"]} | {b["head_joint"] for b in bones if b["parent"] == 0}
    body = sorted(names.index(n) for n in ride if n in names)
    h = names.index(bones[0]["head_joint"])
    rest = rig.rest_kp.cpu().numpy()
    a = rest[body] - rest[h]
    Brot = rig.B[0, :3, :3].cpu().numpy()
    out = []
    for t in range(len(tri)):
        b = tri[t, body] - tri[t, h]
        w = conf[t, body]
        U, _, Vt = np.linalg.svd((a * w[:, None]).T @ b)
        D = np.diag([1, 1, np.sign(np.linalg.det(Vt.T @ U.T))])
        W = Vt.T @ D @ U.T
        R = Brot.T @ W @ Brot
        ang = np.arccos(np.clip((np.trace(R) - 1) / 2, -1, 1))
        axis = np.array([R[2, 1] - R[1, 2], R[0, 2] - R[2, 0], R[1, 0] - R[0, 1]])
        out.append(axis / max(np.linalg.norm(axis), 1e-8) * ang if ang > 1e-6 else np.zeros(3))
    out = np.array(out)
    k = np.ones(5) / 5
    return np.stack([np.convolve(np.pad(out[:, i], 2, mode="edge"), k, mode="valid") for i in range(3)], 1)


def euler_from_matrix(R):
    """Inverse of euler_xyz for one 3x3 matrix (Blender XYZ: R = Rz Ry Rx)."""
    b = -np.arcsin(np.clip(R[2, 0], -1, 1))
    return np.array([np.arctan2(R[2, 1], R[2, 2]), b, np.arctan2(R[1, 0], R[0, 0])])


def rot_between(a, b):
    """Smallest rotation taking unit vector a to unit vector b."""
    v, c = np.cross(a, b), float(np.dot(a, b))
    if np.linalg.norm(v) < 1e-9:
        return np.eye(3) if c > 0 else np.diag([1.0, -1.0, -1.0])
    K = np.array([[0, -v[2], v[1]], [v[2], 0, -v[0]], [-v[1], v[0], 0]])
    return np.eye(3) + K + K @ K / (1 + c)


def ik_init(tri, root_aa, info, rig):
    """Point every bone at its triangulated child joint, down the hierarchy, with no twist and inside its limits:
    a starting pose close to the answer, so the fit does not have to find a crouch or a leap from a standing pose."""
    names = rig.kp_names
    bones = info["bones"]
    off = rig.off.cpu().numpy()
    Brot = rig.B[0, :3, :3].cpu().numpy()
    lo, hi = rig.lo.cpu().numpy(), rig.hi.cpu().numpy()
    C = None if rig.C is None else rig.C.cpu().numpy()
    T, nb = len(tri), len(bones)
    eul = np.zeros((T, nb, 3))
    y = np.array([0.0, 1.0, 0.0])
    for t in range(T):
        aa = root_aa[t]
        ang = np.linalg.norm(aa)
        k = aa / ang if ang > 1e-9 else np.array([1.0, 0, 0])
        K = np.array([[0, -k[2], k[1]], [k[2], 0, -k[0]], [-k[1], k[0], 0]])
        W = [None] * nb
        W[0] = Brot @ (np.eye(3) + np.sin(ang) * K + (1 - np.cos(ang)) * K @ K)
        for i in range(1, nb):
            p = bones[i]["parent"]
            base = W[p] @ off[i][:3, :3]
            if bones[i]["head_joint"] not in names or bones[i]["tail_joint"] not in names:
                W[i] = base  # a bone whose ends are not tracked: start at rest
                continue
            d = tri[t, names.index(bones[i]["tail_joint"])] - tri[t, names.index(bones[i]["head_joint"])]
            if np.linalg.norm(d) < 1e-6:
                W[i] = base
                continue
            R = rot_between(y, base.T @ (d / np.linalg.norm(d)))
            if C is None:
                e = np.clip(euler_from_matrix(R), lo[i], hi[i])
                eul[t, i] = e
                W[i] = base @ euler_xyz(torch.tensor(e)).numpy()
            else:
                e = np.clip(euler_from_matrix(C[i].T @ R @ C[i]), lo[i], hi[i])
                eul[t, i] = e
                W[i] = base @ (C[i] @ euler_xyz(torch.tensor(e)).numpy() @ C[i].T)
    return eul


def fit(d, info, spec: Spec, iters=1500, dev="cpu", log=False, front_height_weight=0.25, lr=(0.01, 0.03, 0.05),
        sigma0=40.0, acc_weight=0.02, acc_delta_px=0.0, prop=None):
    need_torch()
    L = spec.layout
    rig = Rig(info, dev)
    names = rig.kp_names
    T = len(d["front_uv"])
    f_obs = torch.tensor(d["front_uv"], dtype=torch.float64, device=dev)
    s_obs = torch.tensor(d["side_uv"], dtype=torch.float64, device=dev)
    f_c = torch.tensor(d["front_conf"], dtype=torch.float64, device=dev).clamp(0, 1) ** 2
    s_c = torch.tensor(d["side_conf"], dtype=torch.float64, device=dev).clamp(0, 1) ** 2
    tri_np = triangulate(d, L, front_height_weight)
    tri = torch.tensor(tri_np, dtype=torch.float64, device=dev)
    hips = names.index(info["bones"][0]["head_joint"])
    trans = (tri[:, hips] - rig.rest_kp[hips]).clone().requires_grad_(True)
    conf = np.minimum(d["front_conf"], d["side_conf"]).clip(1e-3, 1)
    root0 = root_from_triangulation(tri_np, conf, rig, names, info) + 1e-4
    root = torch.tensor(root0, dtype=torch.float64, device=dev).requires_grad_(True)
    # Euler = lo + (hi - lo) * sigmoid(phi), starting from the analytic IK pose
    e0 = torch.tensor(ik_init(tri_np, root0, info, rig), dtype=torch.float64, device=dev)
    z = ((e0 - rig.lo) / (rig.hi - rig.lo)).clamp(1e-3, 1 - 1e-3)
    phi = torch.logit(z).clone().requires_grad_(True)
    paws = [names.index(n) for n in names if n in spec.ground]
    clear = [spec.ground[names[j]] for j in paws]
    h0 = None if not any(clear) else torch.tensor(clear, dtype=torch.float64, device=dev)
    sigma = 6.0  # px, robust scale (annealed down from 40 px so far-off joints still pull early on)
    # The side view sees limbs swing and the hips clearly; the front view foreshortens forward moves, and video
    # models animate it less faithfully. So heights come mostly from the side view and the front view mainly
    # supplies left-right position.
    f_axis = torch.tensor([1.0, front_height_weight], dtype=torch.float64, device=dev)
    pose = {}

    def loss_fn(stage):
        nonlocal sigma
        eul = rig.lo + (rig.hi - rig.lo) * torch.sigmoid(phi)
        J, pose["P"] = rig.forward(trans, axis_angle(root), eul)
        pf, ps = project(J, L)
        rf = ((pf - f_obs) ** 2 * f_axis).sum(-1)
        rs = ((ps - s_obs) ** 2).sum(-1)
        data = (f_c * torch.log1p(rf / sigma ** 2)).sum() + (s_c * torch.log1p(rs / sigma ** 2)).sum()
        a2 = ((J[2:] - 2 * J[1:-1] + J[:-2]) ** 2).sum(-1) / L.M_PER_PX ** 2   # per frame and joint, px^2/frame^4
        if acc_delta_px > 0:   # the same as a2 below delta, log beyond it
            a2 = acc_delta_px ** 2 * torch.log1p(a2 / acc_delta_px ** 2)
        acc = a2.sum() * acc_weight
        vel = ((eul[1:] - eul[:-1]) ** 2).sum() * 2.0 + ((root[1:] - root[:-1]) ** 2).sum() * 2.0
        prior = (eul ** 2).sum() * 0.05
        if h0 is None:
            ground = (torch.relu(-J[:, paws, 2]) ** 2).sum() / L.M_PER_PX ** 2 * 0.5
        else:
            ground = (torch.relu(h0 - J[:, paws, 2]) ** 2).sum() / L.M_PER_PX ** 2 * 0.5
        total = data + acc + vel + prior + ground
        return total, {"data": data.item(), "acc": acc.item(), "vel": vel.item(), "prior": prior.item(),
                       "ground": ground.item()}, J, pf, ps, eul

    opt = torch.optim.Adam([{"params": [trans], "lr": lr[0]}, {"params": [root], "lr": lr[1]}, {"params": [phi], "lr": lr[2]}])
    for it in range(iters):
        sigma = 6.0 + (sigma0 - 6.0) * max(0.0, 1 - it / (0.6 * iters))
        if it == int(iters * 0.7):
            for g in opt.param_groups:
                g["lr"] *= 0.3
        total, parts, J, pf, ps, eul = loss_fn(it)
        opt.zero_grad()
        total.backward()
        opt.step()
        if log and it % 250 == 0:
            print(f"  iter {it} loss {total.item():.1f}", {k: round(v, 1) for k, v in parts.items()},
                  file=sys.stderr, flush=True)
    sigma = 6.0
    prop_fit = None
    if prop is not None:
        prop_fit = refit_prop(prop, rig, phi, trans, root, lambda: loss_fn(iters), pose, L, dev, log)
    with torch.no_grad():
        total, parts, J, pf, ps, eul = loss_fn(iters)
        err_f = (pf - f_obs).norm(dim=-1)
        err_fx = (pf - f_obs)[..., 0].abs()
        err_s = (ps - s_obs).norm(dim=-1)
        local = rig.local(euler_xyz(eul))
    out = {"trans": trans.detach().cpu().numpy(), "root_rotmat": axis_angle(root).detach().cpu().numpy(),
           "euler": eul.detach().cpu().numpy(), "joints": J.cpu().numpy(),
           "local_rotmat": None if rig.C is None else local.cpu().numpy(),
           "reproj_px": {"front": float(err_f.mean()), "front_x_only": float(err_fx.mean()), "side": float(err_s.mean())},
           "err": {"front": err_f.cpu().numpy(), "front_x": err_fx.cpu().numpy(), "side": err_s.cpu().numpy()},
           "bones": rig.names, "joint_names": names}
    if prop_fit is not None:
        out["prop_fit"] = prop_fit
    return out


# --- the prop constraint --------------------------------------------------------------------------------------
def load_prop_track(path, T: int) -> dict:
    """prop-track/1 (prop_track.py) for a clip of T frames; anything else is refused (ValueError, exit 1)."""
    doc = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(doc, dict) or doc.get("schema") != "prop-track/1":
        raise ValueError(f"{path}: not a prop-track/1 file")
    d = np.asarray(doc.get("direction"), float)
    c = np.asarray(doc.get("confidence"), float)
    n = doc.get("frames")
    n = len(n) if isinstance(n, list) else n
    if d.ndim != 2 or d.shape[1] != 3 or c.ndim != 1:
        raise ValueError(f"{path}: direction must be (T, 3) and confidence (T,)")
    if n != T or len(d) != T or len(c) != T:
        raise ValueError(f"{path}: the track has {n} frames ({len(d)} directions, {len(c)} confidences), the clip {T}")
    size = np.linalg.norm(d, axis=1)
    if not np.isfinite(d).all() or not np.isfinite(c).all() or (size < 1e-6).any():
        raise ValueError(f"{path}: a direction is not a finite non-zero vector, or a confidence is not finite")
    return {"direction": d / size[:, None], "confidence": c,
            "low_confidence_frames": [int(x) for x in doc.get("low_confidence_frames", [])]}


def prop_spec(info: dict, track: dict, a) -> dict:
    """What the refit needs: the hand bone, its forearm and upper arm, the axis in the hand's frame, the track."""
    p = (info.get("twocam") or {}).get("prop")
    if not p:
        raise ValueError("rig_info has no twocam.prop: run prepare with --prop OBJECT")
    names = [b["name"] for b in info["bones"]]
    if p.get("bone") not in names:
        raise ValueError(f"twocam.prop.bone {p.get('bone')!r} is not a solved bone")
    H = names.index(p["bone"])
    if stem(info["bones"][H].get("contract", p["bone"])) != "Hand":
        raise ValueError(f"twocam.prop.bone {p['bone']!r} is not a hand: the constraint turns a hand and its forearm")
    F = info["bones"][H]["parent"]
    U = info["bones"][F]["parent"]
    axis = np.asarray(p["axis_local"], float)
    if axis.shape != (3,) or not np.isfinite(axis).all() or np.linalg.norm(axis) < 1e-6:
        raise ValueError("twocam.prop.axis_local is not a 3-vector")
    return {"H": H, "F": F, "U": U, "axis": axis / np.linalg.norm(axis), "bone": p["bone"],
            "hand_joint": info["bones"][H]["head_joint"], "elbow_joint": info["bones"][F]["head_joint"],
            "direction": track["direction"], "confidence": np.clip(np.clip(track["confidence"], 0, 1) ** 2, PROP_MIN_WEIGHT, 1.0),
            "weight": a.prop_weight, "wrist_px": a.prop_wrist_px, "iters": a.prop_iters}


def prop_search(prop, rig, P, eul, wrist0, L, dev) -> tuple:
    """Per frame, candidate Euler angles of the forearm and hand inside the limits, scored on the prop angle and on how
    far the wrist leaves the fit; one path through them over time. Returns (T x 6 radians: forearm XYZ, hand XYZ;
    the reachable floor per frame in degrees, the wrist budget aside)."""
    F, H = prop["F"], prop["H"]
    T = len(eul)
    dg = np.pi / 180
    lo, hi = rig.lo.cpu().numpy(), rig.hi.cpu().numpy()
    I = torch.eye(3, dtype=torch.float64, device=dev)
    CF, CH = (I, I) if rig.C is None else (rig.C[F], rig.C[H])
    offF, offH = rig.off[F][:3, :3], rig.off[H][:3, :3]
    wrist_off = rig.off[H][:3, 3]
    a = torch.tensor(prop["axis"], dtype=torch.float64, device=dev)
    target = torch.tensor(prop["direction"], dtype=torch.float64, device=dev)
    grid = lambda b, k, step: np.r_[np.arange(lo[b, k], hi[b, k], step * dg), hi[b, k]]
    hand = torch.cartesian_prod(*[torch.tensor(grid(H, k, s), dtype=torch.float64, device=dev)
                                  for k, s in enumerate((10.0, 5.0, 7.0))])
    v = offH @ (CH @ euler_xyz(hand) @ CH.T) @ a           # the axis in the forearm's frame, per hand candidate
    fy = grid(F, 1, 5.0)
    budget = prop["wrist_px"] * L.H / REPROJ_REF_HEIGHT
    A = P[:, rig.parent[F], :3, :3] @ offF
    head = P[:, F, :3, 3]
    conf = torch.tensor(prop["confidence"], dtype=torch.float64, device=dev)
    states, costs, floors = [], [], []
    for t in range(T):
        x0, z0 = eul[t, F, 0], eul[t, F, 2]
        fx = np.unique(np.clip(x0 + np.array([-24.0, -16, -8, 0, 8, 16, 24]) * dg, lo[F, 0], hi[F, 0]))
        fz = np.unique(np.clip(z0 + np.array([-12.0, -6, 0, 6, 12]) * dg, lo[F, 2], hi[F, 2]))
        fore = torch.tensor(np.array(np.meshgrid(fx, fy, fz, indexing="ij")).reshape(3, -1).T, device=dev)
        RF = A[t] @ (CF @ euler_xyz(fore) @ CF.T)
        wrist_px = (head[t] + RF @ wrist_off - wrist0[t]).norm(dim=-1) / L.M_PER_PX
        cosang = ((RF[:, None] @ v[None, ..., None])[..., 0] * target[t]).sum(-1).clamp(-1, 1)
        every = torch.rad2deg(torch.arccos(cosang))
        floors.append(float(every.min()))
        # a direction leaves one turn free, about the prop's own axis: of the hands that reach it, the nearest to the
        # fitted hand, so that turn does not jump from frame to frame
        near = 0.02 * torch.rad2deg((hand - torch.tensor(eul[t, H], device=dev)).norm(dim=-1))
        ang, hi_idx = (every + near).min(1)
        over = (wrist_px - budget).clamp(min=0)
        c = conf[t] * ang + 0.3 * wrist_px + 3.0 * over
        keep = [int(torch.nonzero(fore[:, 1] == float(y)).flatten()[c[fore[:, 1] == float(y)].argmin()]) for y in fy]
        keep = sorted(set(keep))
        s = torch.cat([fore[keep], hand[hi_idx[keep]]], 1).cpu().numpy()
        fitted = np.r_[eul[t, F], eul[t, H]][None]        # staying where the fit is is always a candidate
        Rf = A[t] @ (CF @ euler_xyz(torch.tensor(fitted[0, :3], device=dev)) @ CF.T)
        Rh = CH @ euler_xyz(torch.tensor(fitted[0, 3:], device=dev)) @ CH.T
        d = Rf @ offH @ Rh @ a
        fit_ang = float(torch.rad2deg(torch.arccos((d * target[t]).sum().clamp(-1, 1))))
        states.append(np.r_[s, fitted])
        costs.append(np.r_[c[keep].cpu().numpy(), float(conf[t]) * fit_ang])
    best = costs[0].copy()
    back = []
    for t in range(1, T):
        step = np.degrees(np.linalg.norm(states[t][:, None] - states[t - 1][None], axis=-1))
        trans_cost = best[None, :] + (step / 20.0) ** 2
        back.append(trans_cost.argmin(1))
        best = costs[t] + trans_cost.min(1)
    path = [int(best.argmin())]
    for b in reversed(back):
        path.append(int(b[path[-1]]))
    path.reverse()
    return np.array([states[t][i] for t, i in enumerate(path)]), np.array(floors)


def prop_angle(R, axis, target):
    """Angle (radians) between R @ axis and the target, by atan2: its gradient stays finite at zero error."""
    v = (R @ axis[..., None])[..., 0]
    c = torch.linalg.cross(v, target, dim=-1)
    return torch.atan2(torch.sqrt((c * c).sum(-1) + 1e-12), (v * target).sum(-1))


def refit_prop(prop, rig, phi, trans, root, loss, pose, L, dev, log=False) -> dict:
    """Seed the forearm and hand from prop_search, then fit that arm with the prop term and the wrist hinge."""
    F, H, U = prop["F"], prop["H"], prop["U"]
    hand_kp = rig.kp_names.index(prop["hand_joint"])
    elbow_kp = rig.kp_names.index(prop["elbow_joint"])
    with torch.no_grad():
        eul = rig.lo + (rig.hi - rig.lo) * torch.sigmoid(phi)
        J0, P0 = rig.forward(trans, axis_angle(root), eul)
        wrist0 = J0[:, hand_kp].clone()
        seed, floor = prop_search(prop, rig, P0, eul.cpu().numpy(), wrist0, L, dev)
        s = torch.tensor(seed, dtype=torch.float64, device=dev)
        for b, part in ((F, s[:, :3]), (H, s[:, 3:])):
            z = ((part - rig.lo[b]) / (rig.hi[b] - rig.lo[b])).clamp(0.02, 0.98)
            phi[:, b] = torch.logit(z)
    axis = torch.tensor(prop["axis"], dtype=torch.float64, device=dev)
    target = torch.tensor(prop["direction"], dtype=torch.float64, device=dev)
    conf = torch.tensor(prop["confidence"], dtype=torch.float64, device=dev)
    delta = np.radians(PROP_DELTA_DEG)
    budget = prop["wrist_px"] * L.H / REPROJ_REF_HEIGHT
    mask = torch.zeros_like(phi)
    mask[:, [U, F, H]] = 1.0
    trans.requires_grad_(False)
    root.requires_grad_(False)
    opt = torch.optim.Adam([phi], lr=0.02)
    seed_err = None
    for it in range(prop["iters"]):
        if it == int(prop["iters"] * 0.7):
            opt.param_groups[0]["lr"] *= 0.3
        total, _, J, *_ = loss()
        th = prop_angle(pose["P"][:, H, :3, :3], axis, target)
        if seed_err is None:
            seed_err = np.degrees(th.detach().cpu().numpy())
        term = prop["weight"] * (conf * delta ** 2 * torch.log1p(th ** 2 / delta ** 2)).sum()
        over = torch.relu((J[:, hand_kp] - wrist0).norm(dim=-1) / L.M_PER_PX - budget)
        hinge = PROP_WRIST_WEIGHT * (over ** 2).sum()
        opt.zero_grad()
        (total + term + hinge).backward()
        phi.grad *= mask
        opt.step()
        if log and it % 100 == 0:
            print(f"  prop iter {it} axis mean {float(th.mean()) * 180 / np.pi:.1f} deg", file=sys.stderr, flush=True)
    if seed_err is None:   # --prop-iters 0: the seed alone
        with torch.no_grad():
            loss()
            seed_err = np.degrees(prop_angle(pose["P"][:, H, :3, :3], axis, target).cpu().numpy())
    return {"floor_deg": floor, "seed_error_deg": seed_err, "hand_before": wrist0.cpu().numpy(),
            "elbow_before": J0[:, elbow_kp].cpu().numpy()}


def worst_run_mean(x, n=3) -> float:
    """The largest mean over n consecutive values (the whole mean for a shorter clip)."""
    x = np.asarray(x, float)
    return float(np.convolve(x, np.ones(n) / n, mode="valid").max()) if len(x) >= n else float(x.mean())


def prop_repair_guard(res: dict, prop: dict, info: dict, dev="cpu"):
    """despike's test of a repair: (root_R, eul, frames) -> True while the prop angle, through FK, rises by at most
    PROP_REPAIR_RISE_DEG on those frames and both prop gates still pass over the clip."""
    rig = Rig(info, dev)
    t = lambda x: torch.tensor(np.asarray(x), dtype=torch.float64, device=dev)  # noqa: E731
    axis, target = t(prop["axis"]), t(prop["direction"])

    def angles(root_R, eul):
        with torch.no_grad():
            _, P = rig.forward(t(res["trans"]), t(root_R), t(eul))
            return np.degrees(prop_angle(P[:, prop["H"], :3, :3], axis, target).cpu().numpy())

    before = angles(res["root_rotmat"], res["euler"])

    def ok(root_R, eul, frames) -> bool:
        err = angles(root_R, eul)
        return bool((err[frames] <= before[frames] + PROP_REPAIR_RISE_DEG).all()
                    and np.percentile(err, 95) <= PROP_P95_DEG and worst_run_mean(err) <= PROP_WORST3_DEG)
    return ok


def prop_result(res: dict, prop: dict, info: dict, L: Layout, dev="cpu") -> tuple:
    """The gates and the report block, read off the final pose (after the despike)."""
    rig = Rig(info, dev)
    t = lambda x: torch.tensor(np.asarray(x), dtype=torch.float64, device=dev)  # noqa: E731
    with torch.no_grad():
        _, P = rig.forward(t(res["trans"]), t(res["root_rotmat"]), t(res["euler"]))
        err = np.degrees(prop_angle(P[:, prop["H"], :3, :3], t(prop["axis"]), t(prop["direction"])).cpu().numpy())
    p95, worst = float(np.percentile(err, 95)), worst_run_mean(err)
    pf = res["prop_fit"]
    names = res["joint_names"]
    hand = np.linalg.norm(res["joints"][:, names.index(prop["hand_joint"])] - pf["hand_before"], axis=1) / L.M_PER_PX
    elbow = np.linalg.norm(res["joints"][:, names.index(prop["elbow_joint"])] - pf["elbow_before"], axis=1) / L.M_PER_PX
    e = np.degrees(np.asarray(res["euler"]))
    steps = np.abs(np.diff(e[:, [prop["F"], prop["H"]]], axis=0))
    gates = [{"name": "prop.axis_error_p95_deg", "value": round(p95, 3), "limit": f"<= {PROP_P95_DEG}",
              "pass": bool(p95 <= PROP_P95_DEG)},
             {"name": "prop.axis_error_worst3_deg", "value": round(worst, 3), "limit": f"<= {PROP_WORST3_DEG}",
              "pass": bool(worst <= PROP_WORST3_DEG)}]
    block = {"bone": prop["bone"], "weight": prop["weight"], "wrist_px": prop["wrist_px"], "iters": prop["iters"],
             "axis_error_p95_deg": round(p95, 3), "axis_error_worst3_deg": round(worst, 3),
             "axis_error_max_deg": round(float(err.max()), 3), "worst_frame": int(err.argmax()),
             "floor_p95_deg": round(float(np.percentile(pf["floor_deg"], 95)), 3),
             "floor_worst3_deg": round(worst_run_mean(pf["floor_deg"]), 3),
             "seed_error_p95_deg": round(float(np.percentile(pf["seed_error_deg"], 95)), 3),
             "hand_shift_px": {"p95": round(float(np.percentile(hand, 95)), 2), "worst3": round(worst_run_mean(hand), 2),
                               "max": round(float(hand.max()), 2)},
             "elbow_shift_px": {"p95": round(float(np.percentile(elbow, 95)), 2), "max": round(float(elbow.max()), 2)},
             "twist_step_max_deg": {"forearm_y": round(float(steps[:, 0, 1].max()), 2) if len(steps) else 0.0,
                                    "hand_y": round(float(steps[:, 1, 1].max()), 2) if len(steps) else 0.0},
             "euler_step_max_deg": {"forearm": round(float(steps[:, 0].max()), 2) if len(steps) else 0.0,
                                    "hand": round(float(steps[:, 1].max()), 2) if len(steps) else 0.0},
             "axis_error_deg": err.round(2).tolist()}
    return gates, block


def to_quat(Rm):
    q = []
    for R in Rm:
        w = np.sqrt(max(0, 1 + R[0, 0] + R[1, 1] + R[2, 2])) / 2
        x = np.copysign(np.sqrt(max(0, 1 + R[0, 0] - R[1, 1] - R[2, 2])) / 2, R[2, 1] - R[1, 2])
        y = np.copysign(np.sqrt(max(0, 1 - R[0, 0] + R[1, 1] - R[2, 2])) / 2, R[0, 2] - R[2, 0])
        z = np.copysign(np.sqrt(max(0, 1 - R[0, 0] - R[1, 1] + R[2, 2])) / 2, R[1, 0] - R[0, 1])
        q.append([w, x, y, z])
    return np.array(q)


def quat_to_mat(q):
    w, x, y, z = np.moveaxis(q / np.linalg.norm(q, axis=-1, keepdims=True), -1, 0)
    return np.stack([1 - 2 * (y * y + z * z), 2 * (x * y - w * z), 2 * (x * z + w * y),
                     2 * (x * y + w * z), 1 - 2 * (x * x + z * z), 2 * (y * z - w * x),
                     2 * (x * z - w * y), 2 * (y * z + w * x), 1 - 2 * (x * x + y * y)], -1).reshape(q.shape[:-1] + (3, 3))


def slerp(q0, q1, t):
    q1 = q1 if np.dot(q0, q1) >= 0 else -q1
    c = float(np.clip(np.dot(q0, q1), -1, 1))
    if c > 0.9995:
        q = q0 + t * (q1 - q0)
    else:
        th = np.arccos(c)
        q = (np.sin((1 - t) * th) * q0 + np.sin(t * th) * q1) / np.sin(th)
    return q / np.linalg.norm(q)


def evaluate(rig, d, L, trans, root_rotmat, eul, dev="cpu"):
    """The fit's outputs for given parameters: joints, per-view errors, local rotations (as fit() returns them)."""
    t = lambda x: torch.tensor(np.asarray(x), dtype=torch.float64, device=dev)  # noqa: E731
    with torch.no_grad():
        e = t(eul)
        J, _ = rig.forward(t(trans), t(root_rotmat), e)
        pf, ps = project(J, L)
        f_obs, s_obs = t(d["front_uv"]), t(d["side_uv"])
        err_f = (pf - f_obs).norm(dim=-1)
        err_fx = (pf - f_obs)[..., 0].abs()
        err_s = (ps - s_obs).norm(dim=-1)
        local = rig.local(euler_xyz(e))
    return {"joints": J.cpu().numpy(), "euler": np.asarray(eul, float),
            "local_rotmat": None if rig.C is None else local.cpu().numpy(),
            "reproj_px": {"front": float(err_f.mean()), "front_x_only": float(err_fx.mean()), "side": float(err_s.mean())},
            "err": {"front": err_f.cpu().numpy(), "front_x": err_fx.cpu().numpy(), "side": err_s.cpu().numpy()}}


def metrics_module():
    """<skills>/blender-retarget/scripts/motion_metrics.py (the pop test), or None when it is not beside us."""
    if str(METRICS_DIR) not in sys.path:
        sys.path.insert(0, str(METRICS_DIR))
    try:
        import motion_metrics
    except ImportError:
        return None
    return motion_metrics


def despike(res, d, info, spec, tri, fps, dev="cpu", min_move=DESPIKE_MIN_MOVE, passes=3, guard=None, kept=None,
            chain=()):
    """Replace the fit's own pops (spikes the readings `tri` do not show) by the slerp of the bone's local rotation
    between the frames around them. On a bone of `chain` (the prop's arm), guard(root_R, eul, frames) judges the
    repair; when it refuses, the whole chain is slerped over the same frames and judged again, and `kept` (a dict)
    collects {bone name: frames} of a pop that stays. Returns (res, [{"bone", "frames"}], warnings)."""
    mm = metrics_module()
    if mm is None:
        return res, [], [f"despike skipped: motion_metrics.py not found in {METRICS_DIR}"]
    rig = Rig(info, dev)
    names, bones = rig.kp_names, info["bones"]
    lo, hi = rig.lo.cpu().numpy(), rig.hi.cpu().numpy()
    C = None if rig.C is None else rig.C.cpu().numpy()
    trans, root_R, eul = res["trans"], res["root_rotmat"].copy(), np.array(res["euler"], float)
    J = res["joints"]
    T = len(J)

    def local_of(e, bi):
        R = euler_xyz(torch.tensor(e)).numpy()
        return R if C is None else C[bi] @ R @ C[bi].T

    def bone_pops(J, bi):
        h, t = names.index(bones[bi]["head_joint"]), names.index(bones[bi]["tail_joint"])
        seg = float(np.median(np.linalg.norm(J[:, t] - J[:, h], axis=1)))
        floor = float(np.degrees(min_move / max(seg, 1e-6)))
        w = mm.segment_speed_deg(J[:, h], J[:, t], fps)
        return mm.pops(w, fps, clip=mm.segment_speed_deg(tri[:, h], tri[:, t], fps), min_excess_deg=floor)

    def replaced(bi, frames, root_R, eul):
        a, b = frames[0] - 1, frames[-1] + 1
        root_R, eul = root_R.copy(), eul.copy()
        if bi == 0:
            q0, q1 = to_quat(root_R[[a, b]])
            for f in frames:
                root_R[f] = quat_to_mat(slerp(q0, q1, (f - a) / (b - a)))
        else:
            q0, q1 = to_quat(local_of(eul[[a, b], bi], bi))
            for f in frames:
                R = quat_to_mat(slerp(q0, q1, (f - a) / (b - a)))
                eul[f, bi] = np.clip(euler_from_matrix(R if C is None else C[bi].T @ R @ C[bi]), lo[bi], hi[bi])
        return root_R, eul

    fixed = {}
    tracked = [i for i, b in enumerate(bones) if b["head_joint"] in names and b["tail_joint"] in names
               and b["head_joint"] != b["tail_joint"]]
    for _ in range(passes):
        changed = False
        for bi in tracked:
            for f, kind in bone_pops(J, bi):
                n_before = len(bone_pops(J, bi))
                # the speed spike at f (and f+1) is the step into those frames: the pose frame off the path is f
                # (two-frame: f, or f-1 and f for a jump that came back late); keep the one that clears the most
                best, vetoed = None, False
                for frames in ([f], [f - 1, f], [f, f + 1]) if kind == "wide" else ([f], [f - 1]):
                    if frames[0] < 1 or frames[-1] > T - 2:
                        continue
                    r2, e2 = replaced(bi, frames, root_R, eul)
                    J2 = evaluate(rig, d, spec.layout, trans, r2, e2, dev)["joints"]
                    n_after = len(bone_pops(J2, bi))
                    score = (n_after, float(np.abs(J2 - tri).sum()))
                    touched = [bi]
                    if guard is not None and bi in chain and n_after < n_before and not guard(r2, e2, frames):
                        for other in chain:     # the arm compensated inside the pop: repair it as one
                            if other != bi:
                                r2, e2 = replaced(other, frames, r2, e2)
                        J2 = evaluate(rig, d, spec.layout, trans, r2, e2, dev)["joints"]
                        n_after = len(bone_pops(J2, bi))
                        score = (n_after, float(np.abs(J2 - tri).sum()))
                        touched = list(chain)
                        if n_after >= n_before or not guard(r2, e2, frames):
                            vetoed = True
                            continue
                    if n_after < n_before and (best is None or score < best[0]):
                        best = (score, frames, r2, e2, J2, touched)
                if best is None and vetoed and kept is not None:
                    kept.setdefault(bones[bi]["name"], set()).add(int(f))
                if best is not None:
                    _, frames, root_R, eul, J, touched = best
                    for other in touched:
                        fixed.setdefault(bones[other]["name"], set()).update(frames)
                    changed = True
                    break  # this bone's pops are listed again on the new joints next pass
        if not changed:
            break
    if fixed:
        res = dict(res, root_rotmat=root_R, **evaluate(rig, d, spec.layout, trans, root_R, eul, dev))
    return res, [{"bone": b, "frames": sorted(int(f) for f in fr)} for b, fr in fixed.items()], []


# --- gates and the motion_metrics hand-over -------------------------------------------------------------------
def frame_reprojection(err) -> np.ndarray:
    """Per frame: the median over joints of the front left-right error and of the side error, averaged over the two
    views. The median, because the robust loss is meant to ignore a stray reading (a joint the reader lost for a
    frame); a limb that is wrong throughout shows in the agreement and in the overlay instead."""
    return 0.5 * (np.median(err["front_x"], 1) + np.median(err["side"], 1))


def frame_limb_reprojection(err, d, names):
    """Per frame: the worst of the hands and feet (LIMB_JOINTS), each joint's error on the axes the fit trusts
    (front: left-right; side: both) averaged over the views that read it with confidence >= MIN_CONF; NaN on a
    frame where no hand or foot is read confidently. Returns (per-frame px, per-frame joint name) or None."""
    idx = [names.index(n) for n in LIMB_JOINTS if n in names]
    if not idx:
        return None
    fm = (d["front_conf"][:, idx] >= MIN_CONF).astype(float)
    sm = (d["side_conf"][:, idx] >= MIN_CONF).astype(float)
    n = fm + sm
    e = np.where(n > 0, (err["front_x"][:, idx] * fm + err["side"][:, idx] * sm) / np.maximum(n, 1), -1.0)
    worst = e.max(1)
    who = [names[idx[k]] for k in e.argmax(1)]
    return np.where(worst >= 0, worst, np.nan), who


def gates_for(agreement, reproj, H, a, unread=None, limb=None, source=None) -> list:
    """unread: the feet read confidently on too few frames when no agreement could be scored. The gate then
    fails (value None): a clip whose feet the readers lost is not a clip the agreement passed. --agreement-min
    -1 or lower turns it off. limb: frame_limb_reprojection's per-frame values (NaN frames are left out).
    source: what the agreement read ("feet" or "moving_joints")."""
    out = []
    if agreement is not None:
        out.append({"name": "two_view_agreement", "value": round(agreement, 4), "limit": f">= {a.agreement_min}",
                    "pass": bool(agreement >= a.agreement_min), "source": source})
    elif unread:
        out.append({"name": "two_view_agreement", "value": None, "limit": f">= {a.agreement_min}",
                    "pass": bool(a.agreement_min <= -1), "unread": unread})
    p95 = float(np.percentile(reproj, 95))
    lim = a.reproj_p95_px * H / REPROJ_REF_HEIGHT
    out.append({"name": "two_view_reprojection_p95_px", "value": round(p95, 3), "limit": f"<= {round(lim, 3)}",
                "pass": bool(p95 <= lim)})
    if limb is not None and np.isfinite(limb).any():
        run = limb_runs(limb)
        t = int(np.nanargmax(run))
        lim = a.limb_px * H / REPROJ_REF_HEIGHT
        out.append({"name": "two_view_limb_reprojection_px", "value": round(float(run[t]), 3),
                    "limit": f"<= {round(lim, 3)}", "pass": bool(run[t] <= lim), "frame": t})
    return out


def limb_runs(limb, n=LIMB_RUN) -> np.ndarray:
    """The median of each run of n frames centred on a frame (NaN frames left out; NaN where all are)."""
    h = n // 2
    out = np.full(len(limb), np.nan)
    for t in range(len(limb)):
        w = limb[max(0, t - h):t + h + 1]
        if np.isfinite(w).any():
            out[t] = float(np.nanmedian(w))
    return out


def samples_doc(motion, info, clip, readings=None) -> dict:
    """motion-samples/1 for <skills>/blender-retarget/scripts/motion_metrics.py, two_view block inline; the feet's
    sole_offsets from twocam.ground, and the joints triangulated from the readings (`readings`, T x J x 3)."""
    names = motion["joint_names"]
    J = np.asarray(motion["joints"])
    tc = info.get("twocam") or {}
    doc = {"schema": "motion-samples/1", "clip": clip, "fps": motion["fps"],
           "joints": {n: J[:, i].round(5).tolist() for i, n in enumerate(names)},
           "root": info["bones"][0]["head_joint"], "two_view": motion["two_view"]}
    if all(n in names for n in ("Foot.L", "Toes.L", "Foot.R", "Toes.R")):
        doc["feet"] = {"l": ["Foot.L", "Toes.L"], "r": ["Foot.R", "Toes.R"]}
        ground = tc.get("ground") or {}
        offs = {n: round(float(ground[n]), 6) for s in ("l", "r") for n in doc["feet"][s] if n in ground}
        if offs:
            doc["sole_offsets"] = offs
    if readings is not None:
        doc["reading_names"] = list(names)
        doc["reading_joints"] = np.asarray(readings).round(4).tolist()
    segs = [[b["head_joint"], b["tail_joint"]] for b in info["bones"]
            if b["head_joint"] in names and b["tail_joint"] in names and b["head_joint"] != b["tail_joint"]]
    doc["segments"] = segs
    if tc.get("schema"):
        doc["limits"] = [{"name": f"knee.{s}", "chain": [f"UpperLeg.{s}", f"LowerLeg.{s}", f"Foot.{s}"],
                          "min_deg": 0, "max_deg": 155} for s in ("L", "R")] + \
                        [{"name": f"elbow.{s}", "chain": [f"UpperArm.{s}", f"LowerArm.{s}", f"Hand.{s}"],
                          "min_deg": 0, "max_deg": 155} for s in ("L", "R")]
        doc["limits"] = [l for l in doc["limits"] if all(c in names for c in l["chain"])]
    return doc


def solve(det: dict, info: dict, a, compat=None) -> dict:
    """The whole stage on loaded inputs. Returns {motion, report}."""
    spec = Spec(info, compat)
    names = [k["name"] for k in info["keypoints"]]
    det_names = [str(n) for n in det.get("names", names)]
    if list(det_names) != names:
        raise ValueError(f"det.npz joints {det_names[:4]}... are not rig_info's keypoints {names[:4]}...")
    d = {k: np.array(det[k], dtype=np.float64 if k.endswith("uv") else np.float32).copy()
         for k in ("front_uv", "side_uv", "front_conf", "side_conf")}
    for k in ("front_uv", "side_uv"):
        if d[k].ndim != 3 or d[k].shape[1:] != (len(names), 2):
            raise ValueError(f"{k} has shape {d[k].shape}, expected (T, {len(names)}, 2)")
    warnings = []
    before = sync_report(d)
    paws = paw_agreement(d, names, spec.feet, H=spec.layout.H, foot_joints=spec.ground,
                         root=info["bones"][0]["head_joint"], limbs=limb_groups(info))
    shift = None
    align = {"applied": False}
    if not a.no_align:
        trial = {k: v.copy() for k, v in d.items()}
        s = align_views(trial, names)
        gain = 1 - sync_report(trial)["mean_height_gap_px"] / max(before["mean_height_gap_px"], 1e-6)
        align["height_gap_cut"] = round(float(gain), 4)
        if gain > 0.15:  # only re-time when the halves really were out of step
            d.update(trial)
            shift = s
            align.update({"applied": True, "mean_shift_frames": float(np.abs(shift).mean()),
                          "max_shift_frames": float(np.abs(shift).max())})
    swapped = fix_swaps(d, names, spec) if a.fix_swaps else {}
    sync = sync_report(d)
    sync["before"] = {k: v for k, v in before.items() if k != "per_frame_gap_px"}
    sync["paw_agreement"] = paws
    sync["front_shift_frames"] = None if shift is None else shift.round(2).tolist()
    acc, delta = acc_params(a, compat is not None)
    prop = None
    if getattr(a, "prop_track", None):
        prop = prop_spec(info, load_prop_track(a.prop_track, len(d["front_uv"])), a)
    res = fit(d, info, spec, iters=a.iters, dev=a.device, log=a.verbose, acc_weight=acc, acc_delta_px=delta,
              **({} if prop is None else {"prop": prop}))
    fps = float(det["fps"])
    readings = triangulate(d, spec.layout)  # the joints the readings alone give, for the pop reference
    despiked, despike_kept = [], {}
    if getattr(a, "despike", True):
        res, despiked, w = despike(res, d, info, spec, readings, fps, a.device, kept=despike_kept,
                                   guard=None if prop is None else prop_repair_guard(res, prop, info, a.device),
                                   chain=() if prop is None else (prop["U"], prop["F"], prop["H"]))
        warnings += w
        despike_kept = {b: fr for b, fr in despike_kept.items()
                        if not any(x["bone"] == b and set(fr) <= set(x["frames"]) for x in despiked)}
        for b, fr in despike_kept.items():
            warnings.append(f"a pop on {b} at frames {sorted(fr)} stays: repairing it would turn the prop off its direction")
    reproj = frame_reprojection(res["err"])
    limb = frame_limb_reprojection(res["err"], d, names)
    agreement = paws["score"]
    unread = None
    if agreement is None:
        few = [k for k, n in paws["frames_used"].items() if n < paws["frames_needed"]]
        if few:
            unread = few
            warnings.append(f"{', '.join(few)} not read with confidence >= {paws['min_conf']} in both views on "
                            f"{paws['frames_needed']} frames: two_view_agreement fails (no score); look at the "
                            "overlay, and reshoot or pass --agreement-min -1 to accept the clip without it")
        else:
            floor = AGREE_FOOT_SPREAD_PX * spec.layout.H / REPROJ_REF_HEIGHT
            warnings.append(f"no foot's height spread reached {floor:.2f} px in either view and fewer than "
                            f"{AGREE_MIN_JOINTS} other joints moved: the agreement "
                            "gate is left out; judge the clip by reprojection and look at the overlay")
    elif paws["agreement_source"] == "moving_joints":
        warnings.append(f"the feet stayed planted: two_view_agreement reads {len(paws['joints_used'])} other moving "
                        f"joints, the worst limb {paws['worst_limb']} (paw_agreement.limb_scores)")
    two_view = {"reprojection_px": reproj.round(3).tolist(), "frame_height_px": spec.layout.H,
                "reprojection_basis": "per frame, median over joints of the front left-right and the side error, "
                                      "averaged over the views"}
    if agreement is not None:
        two_view["agreement"] = round(agreement, 4)
    limb_worst = []
    if limb is not None:
        two_view["limb_reprojection_px"] = [None if not np.isfinite(v) else round(float(v), 3) for v in limb[0]]
        top = [t for t in np.argsort(-np.nan_to_num(limb[0], nan=-1.0))[:5] if np.isfinite(limb[0][t])]
        limb_worst = [{"frame": int(t), "joint": limb[1][t], "px": round(float(limb[0][t]), 1)} for t in top]
        if not np.isfinite(limb[0]).any():
            warnings.append("no hand or foot read with confidence >= 0.3 in either view: "
                            "two_view_limb_reprojection_px is left out")
    gates = gates_for(agreement, reproj, spec.layout.H, a, unread, None if limb is None else limb[0],
                      paws["agreement_source"])
    prop_block = None
    if prop is not None:
        prop_gates, prop_block = prop_result(res, prop, info, spec.layout, a.device)
        prop_block["despike_kept"] = [{"bone": b, "frames": sorted(fr)} for b, fr in despike_kept.items()]
        gates += prop_gates
    motion = {"fps": fps, "bones": res["bones"], "trans": res["trans"].round(5).tolist(),
              "root_quat": to_quat(res["root_rotmat"]).round(6).tolist(), "euler": res["euler"].round(5).tolist(),
              "joints": res["joints"].round(4).tolist(), "joint_names": res["joint_names"],
              "reproj_px": res["reproj_px"], "sync": sync, "swaps": swapped}
    if res["local_rotmat"] is not None:
        lr = res["local_rotmat"]
        motion["local_quat"] = mat_to_quat(lr).round(7).tolist()
    motion["two_view"] = two_view
    if prop_block is not None:
        motion["prop"] = prop_block
    motion["gates"] = gates
    ok = all(g["pass"] is True for g in gates)
    report = {"schema": "gate/1", "tool": "solve.py", "frames": len(reproj), "fps": fps, "joints": len(names), "bones": len(res["bones"]),
              "paw_agreement": paws, "sync_before": sync["before"],
              "sync_after": {k: v for k, v in sync.items() if k in ("mean_height_gap_px", "worst_frame_gap_px")},
              "align": align, "swaps": swapped, "reproj_px": {k: round(v, 3) for k, v in res["reproj_px"].items()},
              "reproj_frame_p95_px": round(float(np.percentile(reproj, 95)), 3), "limb_worst": limb_worst,
              "despiked": despiked,
              "gates": gates, "pass": ok, "warnings": warnings}
    if prop_block is not None:
        report["prop"] = prop_block
    return {"motion": motion, "report": report, "readings": readings}


def acc_params(a, compat: bool) -> tuple:
    """(acc_weight, acc_delta_px): the flags, else the humanoid defaults, else upstream's with --compat-anymove."""
    w = a.acc_weight if a.acc_weight is not None else (ACC_UPSTREAM if compat else ACC_HUMANOID)
    dl = getattr(a, "acc_delta_px", None)
    return w, dl if dl is not None else (0.0 if compat else ACC_DELTA_PX)


def sha256(path) -> str | None:
    try:
        return hashlib.sha256(Path(path).read_bytes()).hexdigest()
    except OSError:
        return None


class UsageParser(argparse.ArgumentParser):
    """Usage errors exit 1 (refused), never 2: here 2 is a verdict."""

    def error(self, message):
        self.print_usage(sys.stderr)
        self.exit(1, f"{self.prog}: error: {message}\n")


def parser() -> argparse.ArgumentParser:
    p = UsageParser(prog="solve.py", description=__doc__.split("\n")[0])
    p.add_argument("det"); p.add_argument("rig_info"); p.add_argument("out")
    p.add_argument("--samples-out"); p.add_argument("--no-align", action="store_true")
    p.add_argument("--fix-swaps", action="store_true"); p.add_argument("--iters", type=int, default=1500)
    p.add_argument("--acc-weight", type=float, help=f"acceleration term weight (default {ACC_HUMANOID}; "
                   f"{ACC_UPSTREAM} with --compat-anymove)")
    p.add_argument("--acc-delta-px", type=float, help=f"px/frame^2 where the acceleration term turns robust (default "
                   f"{ACC_DELTA_PX}; 0: quadratic everywhere, as with --compat-anymove)")
    p.add_argument("--device", choices=["auto", "cpu", "cuda"], default="cpu",
                   help="auto: CUDA when present, else the CPU")
    p.add_argument("--agreement-min", type=float, default=AGREEMENT_MIN)
    p.add_argument("--reproj-p95-px", type=float, default=REPROJ_P95_PX)
    p.add_argument("--limb-px", type=float, default=LIMB_PX, help="hands and feet, worst 3-frame run, x H / 768")
    p.add_argument("--compat-anymove", metavar="CREATURE.json")
    p.add_argument("--video", help="the clip the readings came from: pinned as the record's input")
    p.add_argument("--clip", help="clip name for the samples file (default: the output's folder)")
    p.add_argument("--despike", action=argparse.BooleanOptionalAction, default=True,
                   help="replace pops the fit added (not in the readings) by a slerp (default on)")
    p.add_argument("--prop-track", metavar="TRACK.json", help="prop_track.py's prop-track/1: fit the hand to the prop")
    p.add_argument("--prop-weight", type=float, default=PROP_WEIGHT, help="weight of the prop-angle term")
    p.add_argument("--prop-wrist-px", type=float, default=PROP_WRIST_PX,
                   help="px x H / 768 the wrist may leave the unconstrained fit before a hinge holds it")
    p.add_argument("--prop-iters", type=int, default=PROP_ITERS, help="iterations of the arm's refit")
    p.add_argument("--verbose", action="store_true")
    return p


def run(argv) -> int:
    a = parser().parse_args(argv)
    try:
        need_torch()
    except ImportError:
        print(json.dumps({"schema": "gate/1", "tool": "solve.py", "pass": False, "gates": [],
                          "refused": "torch is not installed", "error": "refused: torch is not installed (see "
                          "reference/two-camera.md for the venv)"})); return 1
    if a.device == "auto":
        a.device = "cuda" if torch.cuda.is_available() else "cpu"
    if a.device == "cuda" and not torch.cuda.is_available():
        print(json.dumps({"schema": "gate/1", "tool": "solve.py", "pass": False, "gates": [],
                          "refused": "--device cuda but CUDA is not available",
                          "error": "refused: --device cuda but CUDA is not available"}))
        return 1
    try:
        with np.load(a.det) as raw:
            det = {k: raw[k] for k in raw.files}
        info = json.loads(Path(a.rig_info).read_text(encoding="utf-8"))
        compat = None
        if a.compat_anymove:
            compat = json.loads(Path(a.compat_anymove).read_text(encoding="utf-8"))
            compat = {"feet": compat.get("feet", LEGACY_FEET)}
        out = solve(det, info, a, compat)
    except (OSError, ValueError, KeyError, json.JSONDecodeError) as exc:
        print(json.dumps({"schema": "gate/1", "tool": "solve.py", "pass": False, "gates": [],
                          "refused": f"{type(exc).__name__}: {exc}", "error": f"refused: {type(exc).__name__}: {exc}"}))
        return 1
    motion, report = out["motion"], out["report"]
    inputs = [{"path": str(Path(a.det).resolve()), "sha256": sha256(a.det)},
              {"path": str(Path(a.rig_info).resolve()), "sha256": sha256(a.rig_info)}]
    if a.video:
        inputs.insert(0, {"path": str(Path(a.video).resolve()), "sha256": sha256(a.video)})
    if a.prop_track:
        inputs.append({"path": str(Path(a.prop_track).resolve()), "sha256": sha256(a.prop_track)})
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(motion), encoding="utf-8")
    files = [{"path": str(Path(a.out).resolve()), "sha256": sha256(a.out)}]
    if a.samples_out:
        clip = a.clip or Path(a.out).resolve().parent.name
        Path(a.samples_out).write_text(json.dumps(samples_doc(motion, info, clip, out["readings"])), encoding="utf-8")
        files.append({"path": str(Path(a.samples_out).resolve()), "sha256": sha256(a.samples_out)})
        report["samples_out"] = a.samples_out
    report["out"] = a.out
    # the solved clip inherits the video's licence through a parent / depends-on link when it is recorded
    report["record"] = {"tool": {"skill": "humanoid-motion", "script": "twocam/solve.py"},
                        "params": {"iters": a.iters, "align": not a.no_align, "fix_swaps": a.fix_swaps,
                                   "acc_weight": acc_params(a, bool(a.compat_anymove))[0],
                                   "acc_delta_px": acc_params(a, bool(a.compat_anymove))[1],
                                   "compat_anymove": bool(a.compat_anymove), "despike": a.despike,
                                   **({"prop_track": str(a.prop_track), "prop_weight": a.prop_weight,
                                       "prop_wrist_px": a.prop_wrist_px, "prop_iters": a.prop_iters}
                                      if a.prop_track else {})},
                        "inputs": inputs, "files": files,
                        "gates": [{"name": g["name"], "value": g["value"], "limit": g["limit"], "pass": g["pass"]}
                                  for g in report["gates"]],
                        "verdict": "green" if report["pass"] else "failed"}
    print(json.dumps(report))
    return 0 if report["pass"] is True else 2


def contract_sample(script: str, case: str, doc: dict, suffix: str = ".gate.json") -> None:
    """Hand one selftest sample to tools/check-contracts.py: written to $UNITY_DEV_CONTRACT_OUT (else a fixed
    folder in the temp dir) as <script>__<case><suffix> (.gate.json, .skeleton.json, .motion-samples.json),
    and named on stdout as `selftest-output: <path>`."""
    out = os.environ.get("UNITY_DEV_CONTRACT_OUT") or os.path.join(tempfile.gettempdir(), "unity-dev-contract-out")
    os.makedirs(out, exist_ok=True)
    path = os.path.join(out, f"{script}__{case}{suffix}")
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(doc, handle, indent=1)
    print(f"selftest-output: {path}")


# --- selftest -------------------------------------------------------------------------------------------------
def selftest() -> int:
    try:
        need_torch()
    except ImportError:
        print(json.dumps({"tool": "solve.py", "selftest": "fail", "error": "torch is not installed"})); return 1
    import contextlib
    import io
    import exam
    from skeleton import build_rig_info, demo_skeleton, read_skeleton
    checks = []
    quiet = lambda argv: (lambda buf: (lambda code: code)(_quiet_run(argv, buf)))(io.StringIO())

    buf_last = []

    def _quiet_run(argv, buf):
        with contextlib.redirect_stdout(buf):
            code = run(argv)
        buf_last[:] = [buf.getvalue()]
        return code

    def check(name, cond, **extra):
        checks.append({"name": name, "pass": bool(cond), **extra})

    info, _ = build_rig_info(read_skeleton(demo_skeleton()))
    info["layout"] = Layout.humanoid(1.7).as_dict()
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        ri = td / "rig_info.json"; ri.write_text(json.dumps(info))
        truth = exam.make_motion(info, seed=3, T=48, fps=24)
        tj = exam.fk_joints(info, truth)
        # FK in numpy (exam) and torch (solve) agree
        rig = Rig(info)
        eul = torch.tensor(np.asarray(truth["euler"]))
        rq = torch.tensor(np.asarray(exam.quat_to_mat(np.asarray(truth["root_quat"]))))
        Jt, _ = rig.forward(torch.tensor(np.asarray(truth["trans"])), rq, eul)
        check("numpy and torch FK agree", np.abs(Jt.numpy() - tj).max() < 1e-9)
        det = exam.perfect_det(info, tj, fps=24, noise_px=0.3, seed=1)
        np.savez(td / "det.npz", **det)
        code = quiet([str(td / "det.npz"), str(ri), str(td / "motion.json"), "--samples-out", str(td / "s.json"),
                    "--iters", "600"])
        m = json.loads((td / "motion.json").read_text()) if (td / "motion.json").exists() else None
        check("clean readings pass, exit 0", code == 0, code=code)
        if m:
            err = np.linalg.norm(np.asarray(m["joints"]) - tj, axis=-1)
            check("joints within 2 cm (mean) of the truth", err.mean() < 0.02, mean_cm=round(float(err.mean() * 100), 3))
            check("local_quat written for limit frames", np.asarray(m["local_quat"]).shape == (48, 22, 4))
            s = json.loads((td / "s.json").read_text())
            contract_sample("solve", "clean", s, ".motion-samples.json")
            check("samples file for motion_metrics", s["schema"] == "motion-samples/1" and "two_view" in s
                  and s["feet"]["l"] == ["Foot.L", "Toes.L"] and len(s["two_view"]["reprojection_px"]) == 48)
            ground = info["twocam"]["ground"]
            check("samples carry the feet's sole_offsets from twocam.ground",
                  s.get("sole_offsets") == {n: round(ground[n], 6) for n in ("Foot.L", "Toes.L", "Foot.R", "Toes.R")},
                  sole_offsets=s.get("sole_offsets"))
            rj = np.asarray(s.get("reading_joints", []))
            check("samples carry reading_joints (T x J x 3) within 1 cm of the truth",
                  s.get("reading_names") == [k["name"] for k in info["keypoints"]] and rj.shape == tj.shape
                  and np.linalg.norm(rj - tj, axis=-1).mean() < 0.01, shape=list(rj.shape))
            rep0 = json.loads(buf_last[0]) if buf_last else {}
            check("clean readings: nothing despiked", rep0.get("despiked") == [], despiked=rep0.get("despiked"))
            check("clean readings: a passing gate/1 report, its record's gates the same",
                  rep0.get("schema") == "gate/1" and rep0.get("pass") is True and "ok" not in rep0
                  and rep0.get("record", {}).get("gates") == [{k: g.get(k) for k in ("name", "value", "limit", "pass")}
                                                             for g in rep0.get("gates", [])])
            contract_sample("solve", "clean", rep0)
        # a pop the fit adds (the elbow thrown 0.5 rad for one frame) that the readings do not have
        real_fit = globals()["fit"]
        bone = "LowerArm.L"
        bi = [b["name"] for b in info["bones"]].index(bone)
        lim = np.radians(np.array(info["bones"][bi]["limits_deg"], float))
        ax = 0  # the elbow's bend (Y is the twist, which a segment's direction does not see)

        def spiked_fit(d, info_, spec, **kw):
            res = real_fit(d, info_, spec, **kw)
            e = np.array(res["euler"])
            e[20, bi, ax] += 0.5 if e[20, bi, ax] + 0.5 <= lim[ax, 1] else -0.5
            return dict(res, **evaluate(Rig(info_), d, spec.layout, res["trans"], res["root_rotmat"], e))

        mm = metrics_module()
        globals()["fit"] = spiked_fit
        try:
            runs = {}
            for flag in ("--despike", "--no-despike"):
                code = quiet([str(td / "det.npz"), str(ri), str(td / f"sp{flag}.json"), "--samples-out",
                               str(td / f"ss{flag}.json"), "--iters", "600", flag])
                mo = json.loads((td / f"sp{flag}.json").read_text())
                rp = json.loads(buf_last[0])
                _, mrep, _ = mm.run([str(td / f"ss{flag}.json"), "--pops-min-move", "0.03"])
                runs[flag] = (code, np.linalg.norm(np.asarray(mo["joints"]) - tj, axis=-1), rp, mrep)
        finally:
            globals()["fit"] = real_fit
        code, err, rp, mrep = runs["--despike"]
        hand = [k["name"] for k in info["keypoints"]].index("Hand.L")
        check("a pop the fit added is despiked: the bone and frame listed",
              code == 0 and any(x["bone"] == bone and 20 in x["frames"] for x in rp.get("despiked", [])),
              despiked=rp.get("despiked"))
        n_code, n_err, n_rp, n_mrep = runs["--no-despike"]
        check("despiked joints are no further from the truth than the clean fit's",
              m is not None and err.mean() <= np.linalg.norm(np.asarray(m["joints"]) - tj, axis=-1).mean() + 0.002
              and err[20, hand] < 0.25 * n_err[20, hand],
              mean_cm=round(float(err.mean() * 100), 3), hand_cm=round(float(err[20, hand] * 100), 2),
              kept_hand_cm=round(float(n_err[20, hand] * 100), 2))
        check("despiked samples: motion_metrics gates no pop",
              mrep.get("pops", {}).get("count") == 0, pops=mrep.get("pops"))
        check("--no-despike keeps the pop: nothing listed, motion_metrics gates it",
              n_rp.get("despiked") == [] and n_mrep["pops"]["count"] >= 1
              and any(g["name"] == "pops" and not g["pass"] for g in n_mrep["gates"]),
              pops=n_mrep.get("pops", {}).get("count"))
        # a hand whip (200 px/frame^2, up and back in five frames): the robust acceleration term follows it; the
        # quadratic term (--acc-delta-px 0) smooths it away, which only the limb gate sees
        st = exam.plant_strike(info, exam.make_motion(info, seed=7, T=48, fps=24), 24)
        sj = exam.fk_joints(info, st)
        np.savez(td / "strike.npz", **exam.perfect_det(info, sj, fps=24, noise_px=0.3, seed=1))
        strike = {}
        for dl in ("10", "0"):
            code = quiet([str(td / "strike.npz"), str(ri), str(td / f"st{dl}.json"), "--iters", "600", "--acc-delta-px", dl])
            rp = json.loads(buf_last[0])
            err = np.linalg.norm(np.asarray(json.loads((td / f"st{dl}.json").read_text())["joints"]) - sj, axis=-1)
            strike[dl] = (code, float(err.max()), {g["name"]: g for g in rp["gates"]}, rp)
        code, worst, g, rp = strike["10"]
        check("a 200 px/frame^2 hand whip: followed (worst joint < 3 cm), the limb gate passes, exit 0",
              code == 0 and worst < 0.03 and g["two_view_limb_reprojection_px"]["pass"]
              and abs(st["strike"]["peak_hand_acc_px"] - exam.STRIKE_PX) < 2,
              worst_cm=round(worst * 100, 2), limb_px=g["two_view_limb_reprojection_px"]["value"])
        if code == 0:
            contract_sample("solve", "strike", rp)
        code, worst, g, rp = strike["0"]
        check("the same whip on the quadratic term (--acc-delta-px 0): smoothed away, the median gate passes, "
              "two_view_limb_reprojection_px fails at the whip, exit 2",
              code == 2 and worst > 0.2 and g["two_view_reprojection_p95_px"]["pass"]
              and not g["two_view_limb_reprojection_px"]["pass"] and 22 <= g["two_view_limb_reprojection_px"]["frame"] <= 26,
              worst_cm=round(worst * 100, 1), limb_px=g["two_view_limb_reprojection_px"]["value"])
        check("--compat-anymove keeps upstream's quadratic term; the humanoid default is robust",
              acc_params(parser().parse_args(["d", "r", "o"]), True) == (ACC_UPSTREAM, 0.0)
              and acc_params(parser().parse_args(["d", "r", "o"]), False) == (ACC_HUMANOID, ACC_DELTA_PX))
        # a desynced pair of views: the side view plays a different motion -> agreement fails
        other = exam.fk_joints(info, exam.make_motion(info, seed=11, T=48, fps=24))
        bad = exam.perfect_det(info, tj, fps=24, noise_px=0.3, seed=2, side_joints=other)
        np.savez(td / "bad.npz", **bad)
        code = quiet([str(td / "bad.npz"), str(ri), str(td / "m2.json"), "--iters", "300", "--no-align"])
        rep = json.loads((td / "m2.json").read_text())
        g = {x["name"]: x for x in rep["gates"]}
        check("views that disagree fail two_view_agreement, exit 2",
              code == 2 and not g.get("two_view_agreement", {"pass": True})["pass"], code=code,
              agreement=g.get("two_view_agreement", {}).get("value"))
        # a left foot hidden in the side view for 20 frames: read at confidence 0.04, on the hand. Masked by
        # confidence the agreement passes; the same points read confidently are a real mismatch and fail
        kn = [k["name"] for k in info["keypoints"]]
        hid = np.arange(4, 24)
        occ = {k: np.array(v).copy() for k, v in det.items()}
        for jn in ("Foot.L", "Toes.L"):
            j = kn.index(jn)
            occ["side_uv"][hid, j] = occ["side_uv"][hid[::-1], kn.index("Hand.L")]
            occ["side_conf"][hid, j] = 0.04
        feet = Spec(info).feet
        unmasked = paw_agreement(occ, kn, feet, min_conf=0.0)["score"]
        masked = paw_agreement(occ, kn, feet)
        np.savez(td / "occ.npz", **occ)
        code = quiet([str(td / "occ.npz"), str(ri), str(td / "m6.json"), "--iters", "300", "--no-align"])
        g = {x["name"]: x for x in json.loads((td / "m6.json").read_text())["gates"]}
        check("a foot hidden at low confidence: masked out (frames_used 28), agreement passes",
              unmasked < AGREEMENT_MIN <= masked["score"] and masked["frames_used"]["Toes.L"] == 28
              and g["two_view_agreement"]["pass"], unmasked=round(unmasked, 3), masked=round(masked["score"], 3),
              code=code)
        for jn in ("Foot.L", "Toes.L"):
            occ["side_conf"][hid, kn.index(jn)] = 0.9
        np.savez(td / "occ2.npz", **occ)
        code = quiet([str(td / "occ2.npz"), str(ri), str(td / "m7.json"), "--iters", "300", "--no-align"])
        g = {x["name"]: x for x in json.loads((td / "m7.json").read_text())["gates"]}
        check("the same wrong points read confidently fail two_view_agreement, exit 2",
              code == 2 and not g["two_view_agreement"]["pass"], agreement=g["two_view_agreement"]["value"])
        low = {k: np.array(v).copy() for k, v in det.items()}
        for jn in feet:
            low["side_conf"][:, kn.index(jn)] = 0.1
        pl = paw_agreement(low, kn, feet)
        np.savez(td / "low.npz", **low)
        code = quiet([str(td / "low.npz"), str(ri), str(td / "m8.json"), "--iters", "300", "--no-align"])
        g = {x["name"]: x for x in json.loads((td / "m8.json").read_text())["gates"]}
        ga = g.get("two_view_agreement", {"pass": True})
        check("no foot read confidently: no score, two_view_agreement fails (not left out), exit 2",
              pl["score"] is None and all(n == 0 for n in pl["frames_used"].values()) and code == 2
              and not ga["pass"] and ga.get("value") is None and sorted(ga.get("unread", [])) == sorted(feet),
              code=code, gate=ga)
        code = quiet([str(td / "low.npz"), str(ri), str(td / "m9.json"), "--iters", "300", "--no-align",
                      "--agreement-min", "-1"])
        g = {x["name"]: x for x in json.loads((td / "m9.json").read_text())["gates"]}
        check("no foot read confidently with --agreement-min -1: the gate is off, exit 0",
              code == 0 and g["two_view_agreement"]["pass"], code=code)
        # planted feet: the agreement reads the joints that move
        rest = np.array([k["rest"] for k in info["keypoints"]])
        tt = np.arange(72) / 24.0
        sway = lambda f, amp, ph=0.0: amp * np.sin(2 * np.pi * f * tt + ph)
        arm_share = {"UpperArm": .3, "UpperArmTip": .5, "LowerArm": .6, "LowerArmTip": .8, "Hand": .9, "HandTip": 1.0}
        body_share = {"UpperLeg": .9, "UpperLegTip": .9, "LowerLeg": .45, "LowerLegTip": .05, "Foot": 0, "Toes": 0,
                      "ToesTip": 0}

        def planted(bob, arm_l, arm_r):
            J = np.repeat(rest[None], len(tt), 0)
            for i, n in enumerate(kn):
                base = n.rsplit(".", 1)[0]
                J[:, i, 2] += body_share.get(base, 1.0) * bob
                if base in arm_share:
                    J[:, i, 2] += arm_share[base] * (arm_l if n.endswith(".L") else arm_r)
            return J

        def agree(front, side=None, noise=1.5, seed=5, H=None, edit=None):
            dd = exam.perfect_det(info, front, fps=24, noise_px=noise, seed=seed, side_joints=side)
            if edit:
                edit(dd)
            return paw_agreement(dd, kn, feet, H=H or Layout.from_rig_info(info).H, foot_joints=Spec(info).ground,
                                 root="Hips", limbs=limb_groups(info))

        lg = limb_groups(info)
        check("limb_groups: an arm is read from its shoulder joint, a leg from its hip joint, the trunk is not listed",
              lg["Hand.R"] == ("ArmR", "UpperArm.R") and lg["LowerLeg.L"] == ("LegL", "UpperLeg.L")
              and "UpperArm.R" not in lg and "Chest" not in lg)
        spread = np.array([robust_spread(x) for x in np.random.default_rng(0).normal(0, 2.0, (4000, AGREE_MIN_FRAMES))])
        phase = np.arange(124) / 124 * 4 % 1
        step = np.where(phase < .2, 30 * np.sin(np.pi * phase / .2), 0.0)
        check("the foot floor sits over 2 px of reader noise on the fewest frames, under a 30 px footfall",
              np.percentile(spread, 99.9) < AGREE_FOOT_SPREAD_PX <= robust_spread(step),
              noise_p999=round(float(np.percentile(spread, 99.9)), 2), footfall=round(robust_spread(step), 2))
        misread = np.random.default_rng(1).normal(0, 1.0, 96)
        misread[40] += 60
        check("one misread frame stays under the foot floor", misread.std() > AGREE_FOOT_SPREAD_PX > robust_spread(misread),
              raw=round(float(misread.std()), 2), robust=round(robust_spread(misread), 2))
        bob = sway(1.1, .03)
        arms = planted(bob, sway(.7, .12), sway(.9, .25))
        for noise in (1.0, 2.0):
            pa = agree(arms, noise=noise)
            check(f"planted feet at {noise} px noise, arms in step: passes on moving_joints",
                  pa["agreement_source"] == "moving_joints" and pa["score"] >= AGREEMENT_MIN
                  and all(pa[k] is None for k in feet) and not set(pa["joints_used"]) & set(info["twocam"]["ground"])
                  and "Hips" not in pa["joints_used"] and len(pa["joints_used"]) >= AGREE_MIN_JOINTS,
                  score=round(pa["score"], 3), joints=len(pa["joints_used"]))
        still_torso = planted(0 * tt, sway(.7, .12), sway(.9, .25))
        other_l, other_r = sway(1.3, .12, 1), sway(1.7, .25, 2)
        for name, f, sd in (("both arms differ, torso still", still_torso, planted(0 * tt, other_l, other_r)),
                            ("both arms differ, torso bobbing in step", arms, planted(bob, other_l, other_r)),
                            ("one arm differs, torso bobbing in step", arms, planted(bob, sway(.7, .12), other_r))):
            pa = agree(f, sd)
            check(f"planted feet, {name}: fails on moving_joints",
                  pa["agreement_source"] == "moving_joints" and pa["score"] < AGREEMENT_MIN, score=round(pa["score"], 3))
        for name, sd in (("the right arm moves in the front view alone", planted(bob, sway(.7, .12), 0 * tt)),
                         ("both arms move in the front view alone", planted(bob, 0 * tt, 0 * tt))):
            for sn in (5, 6, 7):
                pa = agree(arms, sd, noise=1.0, seed=sn)
                check(f"planted feet, {name}: scored and fails (seed {sn})",
                      pa["agreement_source"] == "moving_joints" and pa["score"] < AGREEMENT_MIN,
                      score=round(pa["score"], 3), worst=pa["worst_limb"])
        fall = np.where(phase[:72] < .35, .1 * np.sin(np.pi * phase[:72] / .35), 0.0)
        stepping = arms.copy()
        for i, n in enumerate(kn):
            if n.rsplit(".", 1)[0] in ("Foot", "Toes", "ToesTip"):
                stepping[:, i, 2] += fall if n.endswith(".L") else np.roll(fall, 18)
        pa = agree(stepping, arms, noise=1.0)
        check("feet stepping in the front view alone count and fail, the arms do not vouch for them",
              pa["agreement_source"] == "feet" and pa["score"] < AGREEMENT_MIN, score=round(pa["score"], 3))

        def rx(p, c, deg):
            th = np.radians(deg)[..., None]
            q = np.broadcast_to(p - c, np.broadcast_shapes(np.shape(p - c), th.shape[:-1] + (3,)))
            return c + np.concatenate([q[..., :1], q[..., 1:2] * np.cos(th) - q[..., 2:] * np.sin(th),
                                       q[..., 1:2] * np.sin(th) + q[..., 2:] * np.cos(th)], -1)

        upper = [i for i, n in enumerate(kn) if n.rsplit(".", 1)[0] in ("Spine", "Chest", "UpperChest", "Neck", "Head",
                                                                        "HeadTop", "Shoulder", "UpperArm", "LowerArm",
                                                                        "Hand", "HandTip")]

        def bowed(arm_l, arm_r, elbow_r=None):
            """Rigid: each arm swings about its shoulder, the right forearm about the elbow, the body bows at the hips."""
            J = np.repeat(rest[None], len(tt), 0).astype(float)
            for sd_, ang in (("L", arm_l), ("R", arm_r)):
                c = rest[kn.index(f"UpperArm.{sd_}")]
                for b_ in ("LowerArm", "Hand", "HandTip"):
                    J[:, kn.index(f"{b_}.{sd_}")] = rx(rest[kn.index(f"{b_}.{sd_}")], c, ang)
            if elbow_r is not None:
                c = J[:, kn.index("LowerArm.R")].copy()
                for b_ in ("Hand", "HandTip"):
                    J[:, kn.index(f"{b_}.R")] = rx(J[:, kn.index(f"{b_}.R")], c, elbow_r)
            hip = rest[kn.index("Hips")]
            J[:, upper] = rx(J[:, upper], hip, (32 + sway(.5, 16))[:, None])
            return J

        in_step = bowed(sway(.7, 30), sway(.9, 40, .5))
        for noise in (1.0, 2.0):
            pa = agree(in_step, noise=noise)
            check(f"a shared bow with the arms in step passes at {noise} px",
                  pa["agreement_source"] == "moving_joints" and pa["score"] >= AGREEMENT_MIN, score=round(pa["score"], 3))
            pa = agree(bowed(sway(.7, 30), sway(.9, 40, .5), sway(.8, 50, .3)),
                       bowed(sway(.7, 30), sway(.9, 40, .5), sway(1.9, 50, 2)), noise=noise)
            check(f"a shared bow does not hide a right forearm that differs between the views at {noise} px",
                  pa["score"] < AGREEMENT_MIN and pa["worst_limb"] == "ArmR", score=round(pa["score"], 3))
            pa = agree(bowed(sway(.7, 30), sway(.9, 15, .5)), bowed(sway(.7, 30), sway(1.7, 15, 2)), noise=noise)
            check(f"a shared bow does not hide a small right arm swing that differs at {noise} px",
                  pa["score"] < AGREEMENT_MIN and pa["worst_limb"] == "ArmR", score=round(pa["score"], 3))
        pa = paw_agreement(det, kn, feet, H=Layout.from_rig_info(info).H, foot_joints=Spec(info).ground, root="Hips")
        old = [float(np.corrcoef(det["front_uv"][:, kn.index(k), 1], det["side_uv"][:, kn.index(k), 1])[0, 1]) for k in feet]
        check("a walk reads its feet, the score the plain mean of their correlations",
              pa["agreement_source"] == "feet" and sorted(pa["joints_used"]) == sorted(feet)
              and "moving_joints" not in pa and abs(pa["score"] - np.mean(old)) < 1e-9, score=round(pa["score"], 4))
        pa = paw_agreement(bad, kn, feet, H=Layout.from_rig_info(info).H, foot_joints=Spec(info).ground, root="Hips")
        check("a side view playing another motion is judged on the feet and fails",
              pa["agreement_source"] == "feet" and pa["score"] < AGREEMENT_MIN, score=round(pa["score"], 3))
        def slip(joints, px):
            def edit(dd):
                for jn in joints:
                    dd["side_uv"][30, kn.index(jn), 1] += px
            return edit

        pa = agree(arms, edit=slip(["Foot.L", "Toes.L"], 60))
        check("one misread frame on a planted foot, in one view: the foot does not count, the arms still pass",
              pa["agreement_source"] == "moving_joints" and pa["score"] >= AGREEMENT_MIN and pa["Foot.L"] is None,
              score=round(pa["score"], 3))
        left_arm = [n for n in kn if n.endswith(".L") and n.rsplit(".", 1)[0] in arm_share]
        pa = agree(np.repeat(rest[None], len(tt), 0), edit=slip(left_arm, 60))
        check("one misread frame on a still arm, in one view: nothing counts as moving",
              pa["score"] is None and pa["agreement_source"] is None)
        def hide_feet(dd):
            for jn in feet:
                dd["side_conf"][:, kn.index(jn)] = 0.1
        pa = agree(arms, edit=hide_feet)
        check("unread feet do not fall back on the arms", pa["score"] is None and pa["agreement_source"] is None
              and "moving_joints" not in pa)
        still = np.repeat(rest[None], len(tt), 0)
        pa = agree(still)
        check("a still clip has no score", pa["score"] is None and pa["agreement_source"] is None
              and pa["joints_used"] == [])
        small = planted(0 * tt, sway(.7, .025), sway(.9, .025))
        lo_h, hi_h = agree(small, noise=0.2, H=192), agree(small, noise=0.2, H=768)
        check("the moving-joint floor scales with the frame height",
              lo_h["agreement_source"] == "moving_joints" and hi_h["agreement_source"] is None,
              at_192=lo_h["agreement_source"], at_768=hi_h["agreement_source"])
        np.savez(td / "planted.npz", **exam.perfect_det(info, arms, fps=24, noise_px=1.5, seed=5))
        code = quiet([str(td / "planted.npz"), str(ri), str(td / "m10.json"), "--iters", "200", "--no-align"])
        rp = json.loads(buf_last[0])
        ga = next((x for x in rp["gates"] if x["name"] == "two_view_agreement"), {})
        check("the gate and report carry the moving-joint source",
              ga.get("pass") is True and ga.get("source") == "moving_joints"
              and rp["paw_agreement"]["agreement_source"] == "moving_joints"
              and any("moving joints" in w for w in rp["warnings"]), gate=ga)
        np.savez(td / "apart.npz", **exam.perfect_det(info, arms, fps=24, noise_px=1.5, seed=5,
                                                      side_joints=planted(bob, other_l, other_r)))
        code = quiet([str(td / "apart.npz"), str(ri), str(td / "m12.json"), "--iters", "200", "--no-align"])
        rp = json.loads(buf_last[0])
        ga = next((x for x in rp["gates"] if x["name"] == "two_view_agreement"), {})
        check("planted feet with the arms animated differently: the gate fails on moving_joints, exit 2",
              code == 2 and ga.get("pass") is False and ga.get("source") == "moving_joints", code=code, gate=ga)
        np.savez(td / "one_view.npz", **exam.perfect_det(info, arms, fps=24, noise_px=1.0, seed=5,
                                                         side_joints=planted(bob, sway(.7, .12), 0 * tt)))
        code = quiet([str(td / "one_view.npz"), str(ri), str(td / "m13.json"), "--iters", "200", "--no-align"])
        ga = next((x for x in json.loads(buf_last[0])["gates"] if x["name"] == "two_view_agreement"), {})
        check("the right arm moving in one view alone: the gate fails on moving_joints, exit 2",
              code == 2 and ga.get("pass") is False and ga.get("source") == "moving_joints", code=code, gate=ga)
        np.savez(td / "still.npz", **exam.perfect_det(info, still, fps=24, noise_px=1.5, seed=5))
        code = quiet([str(td / "still.npz"), str(ri), str(td / "m11.json"), "--iters", "100", "--no-align"])
        rp = json.loads(buf_last[0])
        check("a still clip leaves the gate out with a warning",
              not any(x["name"] == "two_view_agreement" for x in rp["gates"])
              and any("left out" in w for w in rp["warnings"]), warnings=rp["warnings"])
        # readings 20 px off at random: reprojection fails
        noisy = exam.perfect_det(info, tj, fps=24, noise_px=20.0, seed=4)
        np.savez(td / "noisy.npz", **noisy)
        code = quiet([str(td / "noisy.npz"), str(ri), str(td / "m3.json"), "--iters", "300", "--agreement-min", "-1"])
        rep = json.loads((td / "m3.json").read_text())
        g = {x["name"]: x for x in rep["gates"]}
        check("20 px noise fails reprojection, exit 2", code == 2 and not g["two_view_reprojection_p95_px"]["pass"],
              code=code)
        # a prop on the right hand: the elbow bent, the hand turning, the hand's tip unread (a fist round a handle), so
        # the readings do not show where the prop points
        pinfo = json.loads(json.dumps(info))
        names_b = [b["name"] for b in pinfo["bones"]]
        ph, pf = names_b.index("Hand.R"), names_b.index("LowerArm.R")
        pax = np.array([0.85, 0.2, 0.5]) / np.linalg.norm([0.85, 0.2, 0.5])
        pinfo["twocam"]["prop"] = {"object": "Mallet", "bone": "Hand.R", "grip_local": [0.0, 0.04, 0.0],
                                   "axis_local": pax.tolist(), "length": 0.8}
        pri = td / "prop_rig.json"; pri.write_text(json.dumps(pinfo))
        pm = exam.make_motion(info, seed=5, T=60, fps=24)
        pe = np.asarray(pm["euler"], float)
        tp = np.arange(60) / 24.0
        pe[:, pf, 0] = np.radians(-38 + 6 * np.sin(2 * np.pi * 0.7 * tp))
        pe[:, ph, 0] = np.radians(48 * np.sin(2 * np.pi * 0.8 * tp))
        pe[:, ph, 1] = np.radians(14 * np.sin(2 * np.pi * 0.5 * tp + 1))
        pe[:, ph, 2] = np.radians(24 * np.sin(2 * np.pi * 0.6 * tp + 2))
        pm = dict(pm, euler=pe.tolist())
        pj = exam.fk_joints(info, pm)
        pdet = exam.perfect_det(info, pj, fps=24, noise_px=0.3, seed=3)
        tip = kn.index("HandTip.R")
        pdet["front_conf"][:, tip] = pdet["side_conf"][:, tip] = 0.04
        np.savez(td / "prop.npz", **pdet)
        prig = Rig(pinfo)
        _, pP = prig.forward(torch.tensor(np.asarray(pm["trans"], float)),
                             torch.tensor(exam.quat_to_mat(np.asarray(pm["root_quat"]))), torch.tensor(pe))
        pdir = (pP[:, ph, :3, :3].numpy() @ pax[..., None])[..., 0]
        track = lambda dirs, conf=None: {"schema": "prop-track/1", "frames": len(dirs), "direction": np.asarray(dirs).tolist(),
                                         "confidence": (np.ones(len(dirs)) if conf is None else conf).tolist(),
                                         "low_confidence_frames": []}
        (td / "track.json").write_text(json.dumps(track(pdir)))
        code = quiet([str(td / "prop.npz"), str(pri), str(td / "free.json"), "--iters", "400", "--no-align"])
        fm = json.loads((td / "free.json").read_text())
        _, fP = prig.forward(torch.tensor(np.asarray(fm["trans"], float)),
                             torch.tensor(quat_to_mat(np.asarray(fm["root_quat"]))), torch.tensor(np.asarray(fm["euler"])))
        free_err = np.degrees(np.arccos(np.clip(((fP[:, ph, :3, :3].numpy() @ pax[..., None])[..., 0] * pdir).sum(1), -1, 1)))
        check("the hand's turn is unobservable: the fit without the track leaves the prop far off (p95 > 25 deg)",
              code == 0 and "prop" not in fm and np.percentile(free_err, 95) > 25,
              code=code, p95=round(float(np.percentile(free_err, 95)), 1))
        code = quiet([str(td / "prop.npz"), str(pri), str(td / "pm.json"), "--samples-out", str(td / "ps.json"),
                      "--iters", "400", "--no-align", "--prop-track", str(td / "track.json")])
        pr = json.loads(buf_last[0])
        pg = {x["name"]: x for x in pr["gates"]}
        check("the track recovers the prop's direction on a bent elbow: both prop gates pass, exit 0",
              code == 0 and pg["prop.axis_error_p95_deg"]["pass"] and pg["prop.axis_error_worst3_deg"]["pass"]
              and pr["prop"]["axis_error_p95_deg"] < 8, code=code, prop={k: v for k, v in pr.get("prop", {}).items()
                                                                         if k != "axis_error_deg"})
        check("with the track the two-view gates stay inside their limits",
              pg["two_view_reprojection_p95_px"]["pass"] and pg["two_view_limb_reprojection_px"]["pass"]
              and pg["two_view_agreement"]["pass"], limb=pg["two_view_limb_reprojection_px"]["value"])
        check("no flip: no Euler angle of the solved forearm or hand moves more than 25 deg between frames",
              pr["prop"]["euler_step_max_deg"]["forearm"] <= 25 and pr["prop"]["euler_step_max_deg"]["hand"] <= 25,
              steps=pr["prop"]["euler_step_max_deg"])
        check("the prop's frames report: one error per frame, the hand's shift inside the wrist budget",
              len(pr["prop"]["axis_error_deg"]) == 60 and pr["prop"]["hand_shift_px"]["max"] <= PROP_WRIST_PX + 6,
              shift=pr["prop"]["hand_shift_px"])
        if code == 0:
            contract_sample("solve", "prop", pr)
        def popped_fit(follow):
            """The fit, then a 0.5 rad pop on the prop arm's elbow at frame 20; follow: the track turns with it."""
            def inner(d_, info_, spec_, **kw):
                res_ = real_fit(d_, info_, spec_, **kw)
                e_ = np.array(res_["euler"])
                lim_ = np.radians(np.array(info_["bones"][pf]["limits_deg"], float))
                e_[20, pf, 0] += 0.5 if e_[20, pf, 0] + 0.5 <= lim_[0, 1] else -0.5
                rig_ = Rig(info_)
                out_ = dict(res_, **evaluate(rig_, d_, spec_.layout, res_["trans"], res_["root_rotmat"], e_))
                if follow:
                    _, P_ = rig_.forward(torch.tensor(res_["trans"]), torch.tensor(res_["root_rotmat"]), torch.tensor(e_))
                    kw["prop"]["direction"][20] = P_[20, ph, :3, :3].numpy() @ kw["prop"]["axis"]
                return out_
            return inner

        pops_on = {}
        for follow in (False, True):
            globals()["fit"] = popped_fit(follow)
            try:
                code = quiet([str(td / "prop.npz"), str(pri), str(td / "pp.json"), "--samples-out", str(td / "pps.json"),
                              "--iters", "400", "--no-align", "--prop-track", str(td / "track.json")])
            finally:
                globals()["fit"] = real_fit
            rp_ = json.loads(buf_last[0])
            _, mr_, _ = mm.run([str(td / "pps.json"), "--pops-min-move", "0.03"])
            pops_on[follow] = (code, rp_, mr_["pops"]["count"])
        code, rp_, count = pops_on[False]
        check("a pop on the prop arm is repaired when the prop angle holds: listed, no pop left, the prop gates pass",
              code == 0 and any(x["bone"] == "LowerArm.R" and 20 in x["frames"] for x in rp_["despiked"]) and count == 0
              and rp_["prop"]["despike_kept"] == [], code=code, despiked=rp_["despiked"], pops=count)
        code, rp_, count = pops_on[True]
        check("a turn the track demands is kept and reported, not slerped away",
              any(x["bone"] == "LowerArm.R" and 20 in x["frames"] for x in rp_["prop"]["despike_kept"])
              and not any(x["bone"] == "LowerArm.R" and 20 in x["frames"] for x in rp_["despiked"])
              and count >= 1 and any("stays" in w for w in rp_["warnings"]),
              code=code, kept=rp_["prop"]["despike_kept"], despiked=rp_["despiked"], pops=count)
        real_refit = globals()["refit_prop"]

        def refit_popped(prop_, rig_, phi_, *rest, **kw_):
            """The pop is already in the free fit when the refit starts, so the wrist budget anchors to it."""
            ua = names_b.index("UpperArm.R")
            with torch.no_grad():
                e_ = rig_.lo + (rig_.hi - rig_.lo) * torch.sigmoid(phi_)
                e_[20, ua, 0] += 0.5 if float(e_[20, ua, 0]) + 0.5 <= float(rig_.hi[ua, 0]) else -0.5
                phi_[20, ua] = torch.logit(((e_[20, ua] - rig_.lo[ua]) / (rig_.hi[ua] - rig_.lo[ua])).clamp(1e-3, 1 - 1e-3))
            return real_refit(prop_, rig_, phi_, *rest, **kw_)

        globals()["refit_prop"] = refit_popped
        try:
            code = quiet([str(td / "prop.npz"), str(pri), str(td / "ppf.json"), "--samples-out", str(td / "ppfs.json"),
                          "--iters", "400", "--no-align", "--prop-track", str(td / "track.json")])
        finally:
            globals()["refit_prop"] = real_refit
        rp_ = json.loads(buf_last[0])
        _, mr_, _ = mm.run([str(td / "ppfs.json"), "--pops-min-move", "0.03"])
        check("a pop already in the free fit, the arm compensating: the arm is repaired together, no pop left, gates pass",
              code == 0 and mr_["pops"]["count"] == 0 and rp_["prop"]["despike_kept"] == []
              and {"UpperArm.R", "LowerArm.R", "Hand.R"} <= {x["bone"] for x in rp_["despiked"]},
              code=code, despiked=rp_["despiked"], pops=mr_["pops"]["count"])
        swung = pe.copy()                                # a target only a swing of the bent forearm reaches
        swung[:, pf, 1] = np.radians(80)
        swung[:, ph, 0], swung[:, ph, 2] = np.radians(66), np.radians(33)
        _, sP = prig.forward(torch.tensor(np.asarray(pm["trans"], float)),
                             torch.tensor(exam.quat_to_mat(np.asarray(pm["root_quat"]))), torch.tensor(swung))
        (td / "track_swing.json").write_text(json.dumps(track((sP[:, ph, :3, :3].numpy() @ pax[..., None])[..., 0])))
        shift = {}
        for bud in ("5", "60"):
            quiet([str(td / "prop.npz"), str(pri), str(td / f"pw{bud}.json"), "--iters", "400", "--no-align",
                   "--prop-track", str(td / "track_swing.json"), "--prop-wrist-px", bud])
            shift[bud] = json.loads(buf_last[0])["prop"]["hand_shift_px"]["max"]
        check("--prop-wrist-px holds the wrist: a target that wants the forearm swung moves it far less under a 5 px "
              "budget than under 60", shift["5"] <= 9 and shift["5"] < shift["60"], shift=shift)
        code = quiet([str(td / "prop.npz"), str(pri), str(td / "pw.json"), "--iters", "400", "--no-align",
                      "--prop-track", str(td / "track_swing.json")])
        ps_ = json.loads(buf_last[0])
        sg = {x["name"]: x for x in ps_["gates"]}
        check("the same target at the default budget: the wrist stays inside it and the two-view gates still pass",
              sg["two_view_reprojection_p95_px"]["pass"] and sg["two_view_limb_reprojection_px"]["pass"]
              and ps_["prop"]["hand_shift_px"]["max"] <= PROP_WRIST_PX + 6, code=code,
              limb=sg["two_view_limb_reprojection_px"]["value"], axis_p95=ps_["prop"]["axis_error_p95_deg"],
              hand=ps_["prop"]["hand_shift_px"], elbow=ps_["prop"]["elbow_shift_px"])
        hidden = pdir.copy()
        conf = np.ones(60)
        hidden[28:32] = -pdir[28:32]                     # a misread stretch the track flagged as low confidence
        conf[28:32] = 0.05
        (td / "track_low.json").write_text(json.dumps(track(hidden, conf)))
        code = quiet([str(td / "prop.npz"), str(pri), str(td / "pl.json"), "--iters", "400", "--no-align", "--prop-track",
                      str(td / "track_low.json")])
        pl = json.loads(buf_last[0])["prop"]["axis_error_deg"]
        clean = np.degrees(np.arccos(np.clip(np.sum((lambda m: (prig.forward(
            torch.tensor(np.asarray(m["trans"], float)), torch.tensor(quat_to_mat(np.asarray(m["root_quat"]))),
            torch.tensor(np.asarray(m["euler"])))[1][:, ph, :3, :3].numpy() @ pax[..., None])[..., 0])(
                json.loads((td / "pl.json").read_text())) * pdir, axis=1), -1, 1)))
        check("low-confidence frames that point elsewhere do not drag the hand: it stays near the true direction there",
              float(np.max(clean[28:32])) < 30 and len(pl) == 60, off_true=round(float(np.max(clean[28:32])), 1))
        far = np.array([-pdir[:, 0], -pdir[:, 1], -pdir[:, 2]]).T
        (td / "track_far.json").write_text(json.dumps(track(far)))
        code = quiet([str(td / "prop.npz"), str(pri), str(td / "pf.json"), "--iters", "400", "--no-align", "--prop-track",
                      str(td / "track_far.json")])
        pr = json.loads(buf_last[0])
        pg = {x["name"]: x for x in pr["gates"]}
        ef = np.asarray(json.loads((td / "pf.json").read_text())["euler"])
        check("a direction outside the reachable range fails the prop gate, exit 2, every angle still inside its limits",
              code == 2 and not (pg["prop.axis_error_p95_deg"]["pass"] and pg["prop.axis_error_worst3_deg"]["pass"])
              and (ef >= prig.lo.numpy() - 1e-6).all() and (ef <= prig.hi.numpy() + 1e-6).all()
              and [b["limits_deg"] for b in pinfo["bones"]] == [b["limits_deg"] for b in info["bones"]],
              code=code, p95=pg["prop.axis_error_p95_deg"]["value"], floor=pr["prop"]["floor_p95_deg"])
        bad_n = track(pdir[:-1])
        (td / "track_short.json").write_text(json.dumps(bad_n))
        check("a track of another length is refused, exit 1", quiet([str(td / "prop.npz"), str(pri), str(td / "px.json"),
                                                                     "--prop-track", str(td / "track_short.json")]) == 1)
        check("a rig without twocam.prop is refused, exit 1", quiet([str(td / "prop.npz"), str(ri), str(td / "px.json"),
                                                                     "--prop-track", str(td / "track.json")]) == 1)
        (td / "not_track.json").write_text(json.dumps({"schema": "motion-samples/1"}))
        check("a file that is not prop-track/1 is refused, exit 1", quiet([str(td / "prop.npz"), str(pri), str(td / "px.json"),
                                                                            "--prop-track", str(td / "not_track.json")]) == 1)
        # refused inputs
        np.savez(td / "wrong.npz", **{**det, "front_uv": det["front_uv"][:, :5]})
        check("wrong joint count refused, exit 1", quiet([str(td / "wrong.npz"), str(ri), str(td / "m4.json")]) == 1)
        check("missing file refused, exit 1", quiet([str(td / "nope.npz"), str(ri), str(td / "m5.json")]) == 1)
    ok = all(c["pass"] for c in checks)
    print(json.dumps({"tool": "solve.py", "selftest": "pass" if ok else "fail", "checks": len(checks),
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
