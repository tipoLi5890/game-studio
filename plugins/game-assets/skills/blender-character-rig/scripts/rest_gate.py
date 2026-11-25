#!/usr/bin/env python3
"""rest_gate.py — is the baked rest mesh still the modelled shape at the shoulders?

The fit route bakes a mesh modelled in one pose (an A-pose) into the rest pose of the clip pack's
skeleton (a T-pose). A bake that blends the clavicle and the upper arm linearly leaves the outer
deltoid on the clavicle: the shoulder top sinks into a notch between the trapezius and the upper arm.
The notch is then in the bind pose itself, so no later weight fixes it, and a deform gate that compares
the skin with its own bind pose reads it as zero. This compares the baked rest mesh with the MODELLED
mesh instead: the modelled arm carried rigidly onto the rest skeleton's upper arm is what an undamaged
bake looks like.

usage (inside Blender):
    blender -b --factory-startup --python rest_gate.py -- \\
        --modelled A.blend [--modelled-object NAME] --rest T.blend [--rest-object NAME] \\
        (--joints J.json | --modelled-rig A.(blend|json) --rest-rig T.(blend|json) \\
         [--modelled-armature N] [--rest-armature N]) \\
        [--map MAP.json] [--weights [W.blend]] [--out REPORT.json]
    blender -b --factory-startup --python rest_gate.py -- --selftest

Inputs:
  meshes     the modelled mesh and the baked rest mesh, one object each (default: the mesh with the most
             vertices in the file); world coordinates of the mesh data (modifiers are not applied). Both
             must have the same vertices and faces in the same order.
  joints     joint positions in both poses, by bone name: JSON {"modelled": {bone: [x, y, z]}, "rest":
             {...}} (a value may also be {"head": [x, y, z]}), or two skeletons with the same bone names
             (--modelled-rig / --rest-rig: a .blend armature, each bone's head in its rest layout, or the
             JSON skeleton bcr_rest_bake reads, {"bones": {name: {"head", "rotation" | "matrix"}}}; world
             space).
  --map      role map: {"bones": {contract: name | [candidates]}} or a contract_map report
             (retarget_map); without it the contract names are the bone names. Roles read, per side:
             UpperArm (its head is the shoulder joint), LowerArm (the elbow), Hand (the wrist); Shoulder
             (the clavicle) is optional and only reported.
  --weights  vertex groups that hold the rest mesh (no value: the rest object's own groups; a value: the
             largest mesh in that .blend, same vertex order); enables the rigid deviation report.
Frame: Z up, facing -Y, the character's left on +X (bcr_import_prep's output). Every length is a share
of H, the modelled mesh's Z extent. Both sides are measured (the right one mirrored in X); each gate
takes the worse side.

How it reads (both meshes are densified: vertices, edge midpoints, face centroids):
  carry      R turns the modelled upper arm (shoulder -> elbow) onto the rest one by the shortest arc
             about the shoulder joint; the modelled mesh moved by R onto the rest joint is the reference.
  profile    the front silhouette's top in the plane of the rest upper arm: points relative to the rest
             shoulder joint, turned about Y so the upper arm lies on +X, highest z per X bin of PROFILE_DX.
  notch      how far the profile drops under its own upper convex hull between NOTCH_IN inside the joint
             and NOTCH_OUT of the upper arm's length outside it; points more than HEAD_CAP over the joint
             (the head, hair beside it) are left out.
  deltoid    in the rest upper arm's frame, at stations STATIONS from the joint (slabs of +-SLAB), the
             outline radius in the outer quarter (the direction lateral to the modelled upper arm, carried
             by R; within RADIUS_MAX of the axis): reference minus rest. A rigid carry reads 0.

Gates (gate/1, stdout and --out):
  fit.vertex_order          same vertex count and the same face corners; true. When false, the gates that
                            pair vertices are not measured.
  fit.rest_notch            the rest mesh's notch; <= 0.009 (x H)
  fit.rest_deltoid_drop     the deltoid outline's largest shortfall against the reference; <= 0.003 (x H)
Report only:
  fit.modelled_notch        the notch of the reference's arm alone (points from ARM_IN inside the joint):
                            the modelled muscle line, what an undamaged bake keeps
  fit.rest_notch_excess     rest_notch - modelled_notch
  fit.bake_edge_ratio_p01 / _p99   rest / modelled length of the edges within EDGE_NEAR of the shoulder joint
  fit.rigid_dev_forearm / _hand    with --weights: vertices one group holds alone (> 0.999), the largest
                            distance from their best rigid fit (Kabsch) modelled -> rest, x H
Extras per side: angles, notch location, the deltoid shortfall per station.

Exit codes: 0 every gate passed; 2 a gate failed; 3 a file or object could not be read (nothing was
verified); 1 a usage error, a refused input (a role with no bone) or a failed selftest.
The measuring functions are numpy only; bpy is imported where files are read.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
import tempfile

import numpy as np

TOOL = "rest_gate"

# Shares of H. The window and station lengths follow an adult figure; they scale with height.
PROFILE_DX = 0.0021        # silhouette bin width
NOTCH_IN = 0.047           # the notch window starts this far inside the shoulder joint (the trapezius side)
NOTCH_OUT = 0.6            # ... and ends at this share of the upper arm's length
HEAD_CAP = 0.08            # profile points higher than this over the joint are the head or hair, not the shoulder
ARM_IN = 0.0104            # the reference's arm alone: points from this far inside the joint
STATIONS = (0.0118, 0.0235, 0.0353, 0.0471, 0.0588, 0.0706)
SLAB = 0.0035              # half-thickness of a deltoid station
RADIUS_MAX = 0.05          # outline points farther from the upper arm's axis are another part
SECTOR_COS = math.sqrt(0.5)  # the outer quarter: within 45 degrees of the outer direction
EDGE_NEAR = 0.062          # edge-ratio neighbourhood around the modelled shoulder joint
RIGID_ONLY = 0.999         # a vertex this group holds alone

NOTCH_MAX = 0.009
DELTOID_MAX = 0.003

SIDES = (("L", 1.0), ("R", -1.0))
ROLES = ("Shoulder", "UpperArm", "LowerArm", "Hand")
REQUIRED = ("UpperArm", "LowerArm", "Hand")


class Refused(Exception):
    """An input this cannot measure (exit 1)."""


class Harness(Exception):
    """A file or object that could not be read (exit 3)."""


# ----------------------------------------------------------------------------- geometry (numpy)

def fan_triangles(loop_start, loop_total, loop_verts) -> np.ndarray:
    """Triangles of each polygon as a fan from its first corner (independent of vertex positions)."""
    tris = []
    ls = np.asarray(loop_start, dtype=np.int64)
    lt = np.asarray(loop_total, dtype=np.int64)
    lv = np.asarray(loop_verts, dtype=np.int64)
    for k in range(3, int(lt.max()) + 1 if len(lt) else 3):
        sel = ls[lt == k]
        for j in range(1, k - 1):
            tris.append(np.stack([lv[sel], lv[sel + j], lv[sel + j + 1]], axis=1))
    return np.concatenate(tris) if tris else np.zeros((0, 3), dtype=np.int64)


def densify(co: np.ndarray, tris: np.ndarray) -> np.ndarray:
    """Vertices plus edge midpoints and face centroids: a silhouette read from points needs them."""
    a, b, c = co[tris[:, 0]], co[tris[:, 1]], co[tris[:, 2]]
    return np.vstack([co, (a + b) / 2, (b + c) / 2, (c + a) / 2, (a + b + c) / 3,
                      (4 * a + b + c) / 6, (a + 4 * b + c) / 6, (a + b + 4 * c) / 6])


def rot_to(a, b) -> np.ndarray:
    """Shortest-arc rotation matrix taking direction a to direction b."""
    a = np.asarray(a, float) / np.linalg.norm(a)
    b = np.asarray(b, float) / np.linalg.norm(b)
    v = np.cross(a, b)
    c = float(a @ b)
    if np.linalg.norm(v) < 1e-12:
        if c > 0:
            return np.eye(3)
        p = np.cross(a, [1.0, 0, 0] if abs(a[0]) < 0.9 else [0, 1.0, 0])
        p /= np.linalg.norm(p)
        return 2 * np.outer(p, p) - np.eye(3)
    vx = np.array([[0, -v[2], v[1]], [v[2], 0, -v[0]], [-v[1], v[0], 0]])
    return np.eye(3) + vx + vx @ vx / (1 + c)


def kabsch(p: np.ndarray, q: np.ndarray):
    """Best rigid (R, t) with q ~ p @ R.T + t."""
    cp, cq = p.mean(axis=0), q.mean(axis=0)
    u, _, vt = np.linalg.svd((p - cp).T @ (q - cq))
    d = np.sign(np.linalg.det(vt.T @ u.T))
    R = vt.T @ np.diag([1.0, 1.0, d]) @ u.T
    return R, cq - cp @ R.T


def top_profile(q: np.ndarray, x0: float, x1: float, dx: float):
    """(bin centres, highest z per bin); empty bins are NaN. q is already in the profile frame."""
    n = max(1, int(round((x1 - x0) / dx)))
    idx = np.floor((q[:, 0] - x0) / dx).astype(np.int64)
    ok = (idx >= 0) & (idx < n)
    z = np.full(n, -np.inf)
    np.maximum.at(z, idx[ok], q[ok, 2])
    z[np.isinf(z)] = np.nan
    return x0 + (np.arange(n) + 0.5) * dx, z


def upper_hull(x: np.ndarray, z: np.ndarray) -> np.ndarray:
    """The upper convex hull of the profile, sampled at x (NaN bins skipped)."""
    ok = ~np.isnan(z)
    hull = []
    for p in zip(x[ok], z[ok]):
        while len(hull) >= 2:
            (x1, z1), (x2, z2) = hull[-2], hull[-1]
            if (x2 - x1) * (p[1] - z1) - (z2 - z1) * (p[0] - x1) >= 0:
                hull.pop()
            else:
                break
        hull.append(p)
    hx, hz = np.array(hull).T
    return np.interp(x, hx, hz)


def notch(x: np.ndarray, z: np.ndarray, xa: float, xb: float) -> dict | None:
    """Deepest drop of the profile under its own upper hull inside [xa, xb]."""
    m = (x >= xa) & (x <= xb) & ~np.isnan(z)
    if m.sum() < 3:
        return None
    xs, zs = x[m], z[m]
    d = upper_hull(xs, zs) - zs
    i = int(np.argmax(d))
    return {"depth": float(d[i]), "at": float(xs[i])}


def profile_frame(pts: np.ndarray, joint: np.ndarray, elbow: np.ndarray, sign: float) -> np.ndarray:
    """Points relative to the joint, X mirrored for the right side, turned about Y so the upper arm's
    projection on the front plane lies on +X."""
    q = pts - joint
    q[:, 0] *= sign
    ax = (elbow - joint) * np.array([sign, 1.0, 1.0])
    ang = math.atan2(ax[2], ax[0])
    c, s = math.cos(-ang), math.sin(-ang)
    return np.stack([q[:, 0] * c - q[:, 2] * s, q[:, 1], q[:, 0] * s + q[:, 2] * c], axis=1)


def outline(pts: np.ndarray, joint: np.ndarray, axis: np.ndarray, outer: np.ndarray, H: float) -> np.ndarray:
    """Outline radius in the outer quarter at each station (NaN where the slab is empty)."""
    u = axis / np.linalg.norm(axis)
    d = pts - joint
    t = d @ u
    perp = d - np.outer(t, u)
    r = np.linalg.norm(perp, axis=1)
    with np.errstate(invalid="ignore", divide="ignore"):
        cos = (perp @ outer) / r
    out = []
    for s in STATIONS:
        m = (np.abs(t - s * H) < SLAB * H) & (cos > SECTOR_COS) & (r < RADIUS_MAX * H)
        out.append(float(r[m].max()) if m.any() else float("nan"))
    return np.array(out)


def _pct(a, q):
    return float(np.percentile(a, q)) if len(a) else None


def measure(A, T, tris_a, tris_t, edges, joints_m, joints_r, H, same_order, weights=None) -> dict:
    """Every reading, per side. joints_*: {side: {role: xyz}}; weights: {role+side: per-vertex array}."""
    pa, pt = densify(A, tris_a), densify(T, tris_t)
    out = {}
    for side, sign in SIDES:
        jm, jr = joints_m[side], joints_r[side]
        ja, ea = np.asarray(jm["UpperArm"], float), np.asarray(jm["LowerArm"], float)
        jt, et = np.asarray(jr["UpperArm"], float), np.asarray(jr["LowerArm"], float)
        R = rot_to(ea - ja, et - jt)
        ref = (pa - ja) @ R.T + jt
        L = float(np.linalg.norm(et - jt))
        res = {"upper_arm_length": L / H}
        for name, (j0, j1) in (("modelled", (ja, ea)), ("rest", (jt, et))):
            d = j1 - j0
            res[f"{name}_upper_arm_below_horizontal_deg"] = math.degrees(math.atan2(-d[2], math.hypot(d[0], d[1])))
        res["carry_deg"] = math.degrees(math.acos(max(-1.0, min(1.0, (np.trace(R) - 1) / 2))))
        if "Shoulder" in jm and "Shoulder" in jr:
            cm, cr = np.asarray(jm["Shoulder"], float), np.asarray(jr["Shoulder"], float)
            res["clavicle_turn_deg"] = math.degrees(math.acos(max(-1.0, min(1.0, float(
                (ja - cm) @ (jt - cr) / (np.linalg.norm(ja - cm) * np.linalg.norm(jt - cr)))))))
        res["shoulder_joint_moved"] = float(np.linalg.norm(jt - ja)) / H

        # notch: the rest mesh, and the reference's arm alone
        qt = profile_frame(pt, jt, et, sign)
        qt = qt[qt[:, 2] <= HEAD_CAP * H]
        x, z = top_profile(qt, -NOTCH_IN * H, NOTCH_OUT * L, PROFILE_DX * H)
        n = notch(x, z, -NOTCH_IN * H, NOTCH_OUT * L)
        qr = profile_frame(ref, jt, et, sign)
        qr = qr[qr[:, 0] > -ARM_IN * H]
        x2, z2 = top_profile(qr, -ARM_IN * H, NOTCH_OUT * L, PROFILE_DX * H)
        n2 = notch(x2, z2, -ARM_IN * H, NOTCH_OUT * L)
        res["notch"] = n["depth"] / H if n else None
        res["notch_at"] = n["at"] / H if n else None
        res["modelled_notch"] = n2["depth"] / H if n2 else None

        # deltoid: outer quarter, reference minus rest
        ua = (ea - ja) / np.linalg.norm(ea - ja)
        lat = np.array([sign, 0.0, 0.0])
        e = lat - (lat @ ua) * ua
        if np.linalg.norm(e) < 1e-6:                 # a modelled arm along X: its top is the outer side
            e = np.array([0.0, 0.0, 1.0]) - ua[2] * ua
        outer = R @ (e / np.linalg.norm(e))
        o_ref = outline(ref, jt, et - jt, outer, H)
        o_rest = outline(pt, jt, et - jt, outer, H)
        short = (o_ref - o_rest) / H
        res["deltoid_shortfall"] = [None if not math.isfinite(v) else v for v in short.tolist()]
        res["deltoid_drop"] = float(np.nanmax(short)) if np.isfinite(short).any() else None

        if same_order:
            la = np.linalg.norm(A[edges[:, 0]] - A[edges[:, 1]], axis=1)
            lt_ = np.linalg.norm(T[edges[:, 0]] - T[edges[:, 1]], axis=1)
            mid = (A[edges[:, 0]] + A[edges[:, 1]]) / 2
            near = (np.linalg.norm(mid - ja, axis=1) < EDGE_NEAR * H) & (la > 1e-9 * H)
            ratio = lt_[near] / la[near]
            res["edge_ratio_p01"], res["edge_ratio_p99"] = _pct(ratio, 1), _pct(ratio, 99)
            res["edges_near"] = int(near.sum())
            for role in ("LowerArm", "Hand"):
                w = (weights or {}).get(role + side)
                if w is None:
                    continue
                sel = w > RIGID_ONLY
                if sel.sum() < 3:
                    res[f"rigid_{role}"] = None
                    continue
                Rk, tk = kabsch(A[sel], T[sel])
                d = np.linalg.norm(A[sel] @ Rk.T + tk - T[sel], axis=1) / H
                res[f"rigid_{role}"] = {"max": float(d.max()), "p95": _pct(d, 95), "median": _pct(d, 50),
                                        "vertices": int(sel.sum())}
        out[side] = res
    return out


# ----------------------------------------------------------------------------- gates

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


def _r(v, digits=6):
    return None if v is None else round(float(v), digits)


def _rr(v):
    if isinstance(v, float):
        return _r(v) + 0.0                     # + 0.0: no -0.0 in the report
    if isinstance(v, dict):
        return {k: _rr(x) for k, x in v.items()}
    if isinstance(v, list):
        return [_rr(x) for x in v]
    return v


def _worst(sides: dict, key: str, pick=max):
    vals = [(s[key], name) for name, s in sides.items() if s.get(key) is not None]
    if not vals:
        return None, None
    return pick(vals)


def gates_of(sides: dict, same_order: bool, weights: bool) -> tuple[list, list]:
    gates, not_measured = [], []

    def ceiling(name, key, limit):
        v, side = _worst(sides, key)
        g = {"name": name, "value": _r(v), "limit": limit, "pass": v is not None and v <= limit}
        if v is not None:
            g["margin"] = gate_margin(v, limit, "<=")
            g["side"] = side
        else:
            not_measured.append({"name": name, "why": "nothing to read in the window"})
        gates.append(g)

    def report(name, v, side=None, why=None, **extra):
        g = {"name": name, "value": _r(v), "limit": None, "pass": True, "report_only": True}
        if side:
            g["side"] = side
        g.update(extra)
        if v is None:
            not_measured.append({"name": name, "why": why or "nothing to read"})
        gates.append(g)

    gates.append({"name": "fit.vertex_order", "value": same_order, "limit": True, "pass": bool(same_order)})
    ceiling("fit.rest_notch", "notch", NOTCH_MAX)
    ceiling("fit.rest_deltoid_drop", "deltoid_drop", DELTOID_MAX)
    v, side = _worst(sides, "modelled_notch")
    report("fit.modelled_notch", v, side)
    ex = [(s["notch"] - s["modelled_notch"], n) for n, s in sides.items()
          if s.get("notch") is not None and s.get("modelled_notch") is not None]
    report("fit.rest_notch_excess", max(ex)[0] if ex else None, max(ex)[1] if ex else None)
    why = None if same_order else "vertex order differs"
    v, side = _worst(sides, "edge_ratio_p01", min)
    report("fit.bake_edge_ratio_p01", v, side, why)
    v, side = _worst(sides, "edge_ratio_p99", max)
    report("fit.bake_edge_ratio_p99", v, side, why)
    if weights:
        for role, name in (("LowerArm", "fit.rigid_dev_forearm"), ("Hand", "fit.rigid_dev_hand")):
            vals = [(s[f"rigid_{role}"]["max"], n) for n, s in sides.items() if s.get(f"rigid_{role}")]
            report(name, max(vals)[0] if vals else None, max(vals)[1] if vals else None,
                   why or f"no vertex held by {role} alone")
    return gates, not_measured


def build_report(sides, same_order, weights, H, meta) -> dict:
    gates, not_measured = gates_of(sides, same_order, weights)
    ok = all(g["pass"] is True for g in gates)
    rep = {"schema": "gate/1", "tool": TOOL, "pass": ok, "verdict": "green" if ok else "failed",
           "height": _r(H), "units": "share of height H", **meta,
           "sides": {k: {kk: _rr(vv) for kk, vv in v.items()} for k, v in sides.items()},
           "gates": gates}
    if not_measured:
        rep["not_measured"] = not_measured
    return rep


def harness_report(why: str) -> dict:
    return {"schema": "gate/1", "tool": TOOL, "pass": False, "verdict": "harness", "error": why, "gates": []}


def refused_report(why: str) -> dict:
    return {"schema": "gate/1", "tool": TOOL, "pass": False, "verdict": "failed", "refused": why, "gates": []}


# ----------------------------------------------------------------------------- inputs

def read_map(path: str | None) -> dict:
    """Role map: {"bones": {contract: name | [names]}} or a contract_map report (retarget_map)."""
    if not path:
        return {}
    with open(path, encoding="utf-8") as handle:
        data = json.load(handle)
    if isinstance(data.get("retarget_map"), dict):
        return {k: [v] for k, v in data["retarget_map"].items()}
    bones = data.get("bones")
    if not isinstance(bones, dict):
        raise Refused(f"{path}: neither a contract_map report (retarget_map) nor a role map (bones)")
    return {k: (v if isinstance(v, list) else [v]) for k, v in bones.items()}


def resolve_roles(names: dict, role_map: dict, label: str) -> dict:
    """{side: {role: xyz}} from {bone name: xyz}."""
    out = {}
    for side, _ in SIDES:
        out[side] = {}
        for role in ROLES:
            key = f"{role}.{side}"
            hit = next((c for c in role_map.get(key, [key]) if c in names), None)
            if hit is None:
                if role in REQUIRED:
                    raise Refused(f"{label}: no bone for {key} (tried {role_map.get(key, [key])})")
                continue
            out[side][role] = np.asarray(names[hit], float)
    return out


def joints_from_json(path: str) -> tuple[dict, dict]:
    with open(path, encoding="utf-8") as handle:
        data = json.load(handle)
    out = []
    for pose in ("modelled", "rest"):
        d = data.get(pose)
        if not isinstance(d, dict):
            raise Refused(f"{path}: no '{pose}' object")
        pos = {}
        for b, v in d.items():
            v = v.get("head") if isinstance(v, dict) else v
            if not (isinstance(v, list) and len(v) == 3):
                raise Refused(f"{path}: {pose}.{b} is not [x, y, z]")
            pos[b] = v
        out.append(pos)
    return out[0], out[1]


def _open(path: str):
    import bpy
    if not os.path.isfile(path):
        raise Harness(f"no such file: {path}")
    try:
        bpy.ops.wm.open_mainfile(filepath=path)
    except RuntimeError as e:
        raise Harness(f"cannot open {path}: {e}") from None
    return bpy


def _pick(bpy, path, kind, name):
    objs = [o for o in bpy.data.objects if o.type == kind]
    if name:
        o = bpy.data.objects.get(name)
        if o is None or o.type != kind:
            raise Harness(f"{path}: no {kind.lower()} object named {name}")
        return o
    if not objs:
        raise Harness(f"{path}: no {kind.lower()} object")
    if kind == "MESH":
        return max(objs, key=lambda o: len(o.data.vertices))
    if len(objs) > 1:
        raise Harness(f"{path}: {len(objs)} armatures; name one")
    return objs[0]


def load_mesh(path: str, name: str | None) -> dict:
    """World coordinates of the mesh data, polygon corners and edges, vertex groups."""
    bpy = _open(path)
    o = _pick(bpy, path, "MESH", name)
    me = o.data
    n = len(me.vertices)
    co = np.empty(n * 3)
    me.vertices.foreach_get("co", co)
    m = np.array(o.matrix_world)
    co = co.reshape(-1, 3) @ m[:3, :3].T + m[:3, 3]
    ls = np.empty(len(me.polygons), dtype=np.int64)
    lt = np.empty(len(me.polygons), dtype=np.int64)
    me.polygons.foreach_get("loop_start", ls)
    me.polygons.foreach_get("loop_total", lt)
    lv = np.empty(len(me.loops), dtype=np.int64)
    me.loops.foreach_get("vertex_index", lv)
    ed = np.empty(len(me.edges) * 2, dtype=np.int64)
    me.edges.foreach_get("vertices", ed)
    groups = {g.index: g.name for g in o.vertex_groups}
    w = {name: np.zeros(n) for name in groups.values()}
    for v in me.vertices:
        for ge in v.groups:
            if ge.group in groups:
                w[groups[ge.group]][v.index] = ge.weight
    return {"object": o.name, "co": co, "ls": ls, "lt": lt, "lv": lv, "edges": ed.reshape(-1, 2), "weights": w}


def rig_heads_from_json(path: str) -> dict:
    """{bone: head} from bcr_rest_bake's JSON skeleton: {"bones": {name: {"head": [x, y, z], "rotation":
    3x3 | "matrix": 4x4, ...}}}, world space; the same checks as there (the rotation is read there, not here)."""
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
        out[b] = [float(x) for x in head]
    return out


def load_rig(path: str, name: str | None) -> dict:
    """{bone: head} in world space: a .blend armature (each bone's head in its rest layout), or a .json
    skeleton as bcr_rest_bake reads it."""
    if path.lower().endswith(".json"):
        return rig_heads_from_json(path)
    bpy = _open(path)
    rig = _pick(bpy, path, "ARMATURE", name)
    mw = rig.matrix_world
    return {b.name: list(mw @ b.head_local) for b in rig.data.bones}


def same_topology(a: dict, b: dict) -> bool:
    return (len(a["co"]) == len(b["co"]) and np.array_equal(a["ls"], b["ls"]) and np.array_equal(a["lt"], b["lt"])
            and np.array_equal(a["lv"], b["lv"]))


def run(args) -> tuple[int, dict]:
    try:
        role_map = read_map(args.map)
        if args.joints:
            jm_names, jr_names = joints_from_json(args.joints)
    except Refused as e:
        return 1, refused_report(str(e))
    except (OSError, ValueError) as e:
        return 3, harness_report(f"cannot read an input: {e}")
    try:
        if not args.joints:
            jm_names = load_rig(args.modelled_rig, args.modelled_armature)
            jr_names = load_rig(args.rest_rig, args.rest_armature)
        mod = load_mesh(args.modelled, args.modelled_object)
        rest = load_mesh(args.rest, args.rest_object)
        wsrc = None
        if args.weights is not None:
            wsrc = rest if args.weights == "" else load_mesh(args.weights, None)
    except Harness as e:
        return 3, harness_report(str(e))
    except Refused as e:
        return 1, refused_report(str(e))
    try:
        jm_ = resolve_roles(jm_names, role_map, "modelled joints")
        jr_ = resolve_roles(jr_names, role_map, "rest joints")
    except Refused as e:
        return 1, refused_report(str(e))
    same = same_topology(mod, rest)
    weights = None
    if wsrc is not None:
        if len(wsrc["co"]) != len(rest["co"]):
            return 1, refused_report(f"--weights mesh has {len(wsrc['co'])} vertices, the rest mesh {len(rest['co'])}")
        weights = {}
        for side, _ in SIDES:
            for role in ("LowerArm", "Hand"):
                key = f"{role}.{side}"
                hit = next((c for c in role_map.get(key, [key]) if c in wsrc["weights"]), None)
                if hit is not None:
                    weights[role + side] = wsrc["weights"][hit]
    A = mod["co"]
    H = float(A[:, 2].max() - A[:, 2].min())
    if H <= 0:
        return 1, refused_report("the modelled mesh has no height")
    tris_a = fan_triangles(mod["ls"], mod["lt"], mod["lv"])
    tris_t = fan_triangles(rest["ls"], rest["lt"], rest["lv"])
    sides = measure(A, rest["co"], tris_a, tris_t, mod["edges"], jm_, jr_, H, same, weights)
    meta = {"modelled": {"object": mod["object"], "vertices": len(A)},
            "rest": {"object": rest["object"], "vertices": len(rest["co"])},
            "joints": "json" if args.joints else "armatures"}
    rep = build_report(sides, same, weights is not None, H, meta)
    return (0 if rep["pass"] else 2), rep


# ----------------------------------------------------------------------------- synthetic figure (numpy)
# A test mannequin in an A-pose, shared with the rest bake's selftest: a torso with a flat shoulder line,
# neck, head, legs, and two straight arms whose upper ends are spheres about the shoulder joints with a
# deltoid bulge on the outer side. Separate closed shells, so an arm carried rigidly leaves no seam.

FIG_H = 1.7
FIG_ARM_DEG = 55.0                         # modelled upper arm below horizontal
FIG_JOINT = (0.17, 0.0, 1.40)              # left shoulder joint
FIG_CLAVICLE = (0.03, 0.0, 1.43)           # left clavicle head
FIG_LEN = (0.28, 0.25, 0.08)               # upper arm, forearm, hand
FIG_SEG = 24


def _loft(rings, cap0=None, cap1=None):
    """Quads between consecutive rings (each (n, 3)), optional pole vertices closing either end."""
    n = len(rings[0])
    verts = [p for r in rings for p in r]
    faces = []
    for i in range(len(rings) - 1):
        for j in range(n):
            a, b = i * n + j, i * n + (j + 1) % n
            faces.append((a, b, b + n, a + n))
    if cap0 is not None:
        verts.append(cap0)
        c = len(verts) - 1
        faces += [((j + 1) % n, j, c) for j in range(n)]
    if cap1 is not None:
        verts.append(cap1)
        c, o = len(verts) - 1, (len(rings) - 1) * n
        faces += [(o + j, o + (j + 1) % n, c) for j in range(n)]
    return np.array(verts, float), faces


def _ring(centre, e1, e2, rx, ry, n=FIG_SEG, bulge=None):
    th = np.linspace(0, 2 * np.pi, n, endpoint=False)
    rad = np.ones(n) if bulge is None else 1 + bulge(th)
    return np.asarray(centre) + np.outer(rx * rad * np.cos(th), e1) + np.outer(ry * rad * np.sin(th), e2)


def _torso():
    rings = []
    for z in np.concatenate([np.linspace(0.90, 1.40, 21), np.linspace(1.40, 1.45, 7)[1:]]):
        if z <= 1.40:
            hw = 0.16
        else:                                          # rounded shoulder edge, flat top at 1.45 to x = 0.15
            hw = 0.15 + 0.01 * math.sqrt(max(0.0, 1 - ((z - 1.40) / 0.05) ** 2))
        rings.append(_ring((0, 0, z), (1, 0, 0), (0, 1, 0), hw, 0.10, n=48))
    for k in np.linspace(1, 0, 8)[1:-1]:               # the flat top in concentric rings, not one fan
        rings.append(_ring((0, 0, 1.45), (1, 0, 0), (0, 1, 0), 0.15 * k, 0.10 * k, n=48))
    return _loft(rings, cap0=(0, 0, 0.90), cap1=(0, 0, 1.45))


def _tube_z(cx, z0, z1, r, n=12):
    rings = [_ring((cx, 0, z), (1, 0, 0), (0, 1, 0), r, r) for z in np.linspace(z0, z1, n)]
    return _loft(rings, cap0=(cx, 0, z0), cap1=(cx, 0, z1))


def _sphere(c, r, n=12):
    rings = [_ring((c[0], c[1], c[2] + r * math.cos(a)), (1, 0, 0), (0, 1, 0), r * math.sin(a), r * math.sin(a))
             for a in np.linspace(0, np.pi, n + 2)[1:-1]]
    return _loft(rings, cap0=(c[0], c[1], c[2] + r), cap1=(c[0], c[1], c[2] - r))


def _arm_left(joint, deg):
    """Rings along the modelled arm, t from the top of the shoulder sphere to the hand's tip."""
    j = np.asarray(joint, float)
    u = np.array([math.cos(math.radians(-deg)), 0.0, math.sin(math.radians(-deg))])
    e_out = np.array([0.0, 0.0, 1.0]) - u[2] * u       # lateral-up, perpendicular to the arm
    e_out /= np.linalg.norm(e_out)
    e_y = np.cross(u, e_out)
    ua, fa, hd = FIG_LEN
    r0 = 0.05
    ts = np.concatenate([np.linspace(-r0, 0, 8)[1:], np.linspace(0.01, ua + fa + hd - 0.03, 60),
                         np.linspace(ua + fa + hd - 0.03, ua + fa + hd, 5)[1:-1]])
    rings, tags = [], []
    for t in ts:
        if t <= 0:
            r = math.sqrt(max(r0 * r0 - t * t, 1e-8))
        elif t <= ua:
            r = r0 - 0.01 * t / ua
        elif t <= ua + fa:
            r = 0.04 - 0.01 * (t - ua) / fa
        else:
            end = ua + fa + hd - 0.03
            r = 0.03 if t <= end else 0.03 * math.sqrt(max(1 - ((t - end) / 0.03) ** 2, 1e-4))
        amp = 0.15 * math.exp(-((t - 0.04) / 0.035) ** 2) if t > -0.02 else 0.0

        def bulge(th, amp=amp):
            return amp * np.maximum(0.0, np.cos(th)) ** 2

        rings.append(_ring(j + t * u, e_out, e_y, r, r, bulge=bulge))
        tags.append(t)
    v, f = _loft(rings, cap0=j + (-r0) * u, cap1=j + (ua + fa + hd) * u)
    t_of = np.concatenate([np.repeat(tags, FIG_SEG), [-r0, ua + fa + hd]])
    return v, f, t_of


def figure(height: float = FIG_H, arm_deg: float = FIG_ARM_DEG) -> dict:
    """The mannequin: co (n, 3), faces (lists of indices), part per vertex ('body' or 'arm'), t (distance along
    the arm from the shoulder joint, NaN off the arms), side (+1 left, -1 right, 0 body), joints in the modelled
    pose and in a T rest {contract bone: {"head", "tail"}}, and positional weights {contract bone: array}."""
    parts = [(_torso(), "body", 0), (_tube_z(0, 1.44, 1.52, 0.05), "body", 0),
             (_sphere((0, 0, 1.61), 0.09), "body", 0),
             (_tube_z(0.09, 0.0, 0.92, 0.07), "body", 0), (_tube_z(-0.09, 0.0, 0.92, 0.07), "body", 0)]
    va, fa, ta = _arm_left(FIG_JOINT, arm_deg)
    parts.append(((va, fa), "arm", 1))
    mirror = va * np.array([-1.0, 1.0, 1.0])
    parts.append(((mirror, [tuple(reversed(f)) for f in fa]), "arm", -1))
    co, faces, part, side, t = [], [], [], [], []
    base = 0
    for (v, f), kind, sd in parts:
        co.append(v)
        faces += [tuple(i + base for i in face) for face in f]
        part += [kind] * len(v)
        side += [sd] * len(v)
        t.append(ta if kind == "arm" else np.full(len(v), np.nan))
        base += len(v)
    co = np.vstack(co) * (height / FIG_H)
    t = np.concatenate(t) * (height / FIG_H)
    side = np.array(side, float)
    s = height / FIG_H
    j = np.array(FIG_JOINT) * s
    u = np.array([math.cos(math.radians(-arm_deg)), 0.0, math.sin(math.radians(-arm_deg))])
    ua, fa_, hd = (x * s for x in FIG_LEN)
    joints_m, joints_r, R = {}, {}, {}
    for sd, sign in (("L", 1.0), ("R", -1.0)):
        flip = np.array([sign, 1.0, 1.0])
        J, U = j * flip, u * flip
        Rs = rot_to(U, np.array([sign, 0.0, 0.0]))
        R[sd] = Rs
        chain = {f"Shoulder.{sd}": (np.array(FIG_CLAVICLE) * s * flip, J),
                 f"UpperArm.{sd}": (J, J + ua * U), f"LowerArm.{sd}": (J + ua * U, J + (ua + fa_) * U),
                 f"Hand.{sd}": (J + (ua + fa_) * U, J + (ua + fa_ + hd) * U)}
        for b, (h, tl) in chain.items():
            joints_m[b] = {"head": h, "tail": tl}
            if b.startswith("Shoulder"):
                joints_r[b] = {"head": h, "tail": tl}
            else:
                joints_r[b] = {"head": J + Rs @ (h - J), "tail": J + Rs @ (tl - J)}
    for b, (h, tl) in {"Hips": ((0, 0, 0.95), (0, 0, 1.10)), "Chest": ((0, 0, 1.10), (0, 0, 1.40)),
                       "Head": ((0, 0, 1.50), (0, 0, 1.70))}.items():
        joints_m[b] = joints_r[b] = {"head": np.array(h) * s, "tail": np.array(tl) * s}
    weights = {b: np.zeros(len(co)) for b in joints_m}
    body = side == 0
    weights["Hips"][body & (co[:, 2] < 1.0 * s)] = 1
    weights["Head"][body & (co[:, 2] >= 1.47 * s)] = 1
    weights["Chest"][body & (co[:, 2] >= 1.0 * s) & (co[:, 2] < 1.47 * s)] = 1
    for sd, sign in (("L", 1.0), ("R", -1.0)):
        arm = side == sign
        weights[f"UpperArm.{sd}"][arm & (t <= ua)] = 1
        weights[f"LowerArm.{sd}"][arm & (t > ua) & (t <= ua + fa_)] = 1
        weights[f"Hand.{sd}"][arm & (t > ua + fa_)] = 1
    return {"co": co, "faces": faces, "part": np.array(part), "side": side, "t": t, "height": height,
            "joints_modelled": joints_m, "joints_rest": joints_r, "carry": R, "weights": weights}


def bone_transforms(fig: dict) -> dict:
    """4x4 world transform modelled -> rest per bone: the arm bones turn about the shoulder joint."""
    out = {}
    for b, jm in fig["joints_modelled"].items():
        M = np.eye(4)
        side = b[-1]
        if b.split(".")[0] in ("UpperArm", "LowerArm", "Hand"):
            J = fig["joints_modelled"][f"UpperArm.{side}"]["head"]
            R = fig["carry"][side]
            M[:3, :3], M[:3, 3] = R, J - R @ J
        out[b] = M
    return out


def bake_lbs(co: np.ndarray, weights: dict, transforms: dict) -> np.ndarray:
    """Linear blend skinning of co by normalised weights; a vertex with no weight stays."""
    acc = np.zeros_like(co)
    tot = np.zeros(len(co))
    h = np.hstack([co, np.ones((len(co), 1))])
    for b, w in weights.items():
        if not w.any():
            continue
        acc += w[:, None] * (h @ transforms[b].T)[:, :3]
        tot += w
    out = co.copy()
    m = tot > 0
    out[m] = acc[m] / tot[m, None]
    return out


def bad_weights(fig: dict, share: float = 0.5, plateau: float = 0.08, ramp: float = 0.16) -> dict:
    """Positional weights as a careless bake reads the shoulder: clavicle and upper arm half each up to
    `plateau` (x the figure's scale) along the arm, the upper arm taking over by `ramp`."""
    s = fig["height"] / FIG_H
    w = {b: v.copy() for b, v in fig["weights"].items()}
    for sd, sign in (("L", 1.0), ("R", -1.0)):
        arm = (fig["side"] == sign) & (fig["t"] <= ramp * s)
        t = fig["t"][arm]
        ua = np.clip(share + (1 - share) * (t - plateau * s) / ((ramp - plateau) * s), share, 1.0)
        w[f"UpperArm.{sd}"][arm] = ua
        w[f"Shoulder.{sd}"][arm] = 1 - ua
    return w


def bake_rigid(fig: dict) -> np.ndarray:
    return bake_lbs(fig["co"], fig["weights"], bone_transforms(fig))


def bake_bad(fig: dict) -> np.ndarray:
    return bake_lbs(fig["co"], bad_weights(fig), bone_transforms(fig))


# ----------------------------------------------------------------------------- writing (bpy)

def write_blend(path: str, co, faces, name: str = "Body", joints: dict | None = None, weights: dict | None = None,
                rig_name: str = "Rig", rename: dict | None = None) -> None:
    """A fresh .blend with the mesh (and vertex groups) and, given joints, an armature whose bones run
    head -> tail with Z toward -Y. rename maps a contract name to the name written."""
    import bpy
    bpy.ops.wm.read_factory_settings(use_empty=True)
    rename = rename or {}
    me = bpy.data.meshes.new(name)
    me.from_pydata([tuple(map(float, p)) for p in co], [], [tuple(int(i) for i in f) for f in faces])
    me.update()
    obj = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(obj)
    for b, w in (weights or {}).items():
        idx = np.nonzero(w > 0)[0]
        if not len(idx):
            continue
        g = obj.vertex_groups.new(name=rename.get(b, b))
        for i in idx:
            g.add([int(i)], float(w[i]), 'REPLACE')
    if joints:
        arm = bpy.data.armatures.new(rig_name)
        rig = bpy.data.objects.new(rig_name, arm)
        bpy.context.scene.collection.objects.link(rig)
        bpy.context.view_layer.objects.active = rig
        bpy.ops.object.mode_set(mode='EDIT')
        for b, j in joints.items():
            eb = arm.edit_bones.new(rename.get(b, b))
            eb.head, eb.tail = tuple(map(float, j["head"])), tuple(map(float, j["tail"]))
            eb.align_roll((0.0, -1.0, 0.0))         # every bone's Z to the front: modelled and rest frames
                                                    # differ by the carry alone (the figure's bones lie
                                                    # in the XZ plane)
        bpy.ops.object.mode_set(mode='OBJECT')
    bpy.ops.wm.save_as_mainfile(filepath=path, relative_remap=False)


# ----------------------------------------------------------------------------- selftest

def contract_sample(script: str, case: str, doc: dict) -> None:
    """Hand one selftest report to tools/check-contracts.py: written to $UNITY_DEV_CONTRACT_OUT (else a fixed
    folder in the temp dir) as <script>__<case>.gate.json, and named on stdout as `selftest-output: <path>`."""
    out = os.environ.get("UNITY_DEV_CONTRACT_OUT") or os.path.join(tempfile.gettempdir(), "unity-dev-contract-out")
    os.makedirs(out, exist_ok=True)
    path = os.path.join(out, f"{script}__{case}.gate.json")
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(doc, handle, indent=1)
    print(f"selftest-output: {path}")


def _gate(rep, name):
    return next((g for g in rep["gates"] if g["name"] == name), {})


def _val(rep, name, missing=float("inf")):
    v = _gate(rep, name).get("value")
    return missing if v is None else v


def selftest() -> int:
    checks, failed, notes = 0, [], {}

    def ok(name, cond):
        nonlocal checks
        checks += 1
        if not cond:
            failed.append(name)

    tmp = tempfile.mkdtemp(prefix="rest_gate_")
    fig = figure()
    rename = {"Shoulder.L": "clavicle_l", "UpperArm.L": "upperarm_l", "LowerArm.L": "lowerarm_l", "Hand.L": "hand_l",
              "Shoulder.R": "clavicle_r", "UpperArm.R": "upperarm_r", "LowerArm.R": "lowerarm_r", "Hand.R": "hand_r"}
    mapfile = os.path.join(tmp, "map.json")
    with open(mapfile, "w", encoding="utf-8") as fh:
        json.dump({"bones": {k: [f"missing_{v}", v] for k, v in rename.items()}}, fh)
    jfile = os.path.join(tmp, "joints.json")
    with open(jfile, "w", encoding="utf-8") as fh:
        json.dump({"modelled": {b: list(map(float, j["head"])) for b, j in fig["joints_modelled"].items()},
                   "rest": {b: {"head": list(map(float, j["head"]))} for b, j in fig["joints_rest"].items()}}, fh)
    A = os.path.join(tmp, "modelled.blend")
    write_blend(A, fig["co"], fig["faces"], joints=fig["joints_modelled"], rename=rename)
    rigid = os.path.join(tmp, "rigid.blend")
    write_blend(rigid, bake_rigid(fig), fig["faces"], joints=fig["joints_rest"], weights=fig["weights"], rename=rename)
    bad = os.path.join(tmp, "bad.blend")
    write_blend(bad, bake_bad(fig), fig["faces"])
    perm = np.random.default_rng(7).permutation(len(fig["co"]))
    inv = np.argsort(perm)
    shuffled = os.path.join(tmp, "shuffled.blend")
    write_blend(shuffled, bake_rigid(fig)[perm], [tuple(int(inv[i]) for i in f) for f in fig["faces"]])

    p = parser()

    def go(*argv):
        return run(p.parse_args(list(argv)))

    # 1. the arm carried rigidly: armature joints through a role map, weights on the rest mesh
    code, rep = go("--modelled", A, "--rest", rigid, "--modelled-rig", A, "--rest-rig", rigid, "--map", mapfile,
                   "--weights")
    notes["rigid"] = {g["name"]: g["value"] for g in rep["gates"]}
    ok("rigid: exit 0", code == 0)
    ok("rigid: deltoid drop ~ 0", abs(_val(rep, "fit.rest_deltoid_drop")) < 1e-5)
    ok("rigid: notch passes", _gate(rep, "fit.rest_notch").get("pass") is True)
    ok("rigid: notch within half its limit, little over the modelled arm's",
       _val(rep, "fit.rest_notch") < NOTCH_MAX / 2
       and abs(_val(rep, "fit.rest_notch_excess")) < NOTCH_MAX / 4)
    ok("rigid: edges keep their length", abs(_val(rep, "fit.bake_edge_ratio_p01") - 1) < 1e-4
       and abs(_val(rep, "fit.bake_edge_ratio_p99") - 1) < 1e-4)
    ok("rigid: forearm and hand rigid", _val(rep, "fit.rigid_dev_forearm") < 1e-5
       and _val(rep, "fit.rigid_dev_hand") < 1e-5)
    contract_sample(TOOL, "rigid", rep)
    code_j, rep_j = go("--modelled", A, "--rest", rigid, "--joints", jfile)
    ok("rigid: JSON joints read as the armatures do",
       code_j == 0 and abs(_gate(rep_j, "fit.rest_notch")["value"] - _gate(rep, "fit.rest_notch")["value"]) < 1e-6)
    skel = {}
    for path, key in ((A, "modelled"), (rigid, "rest")):
        skel[key] = os.path.join(tmp, f"{key}_skeleton.json")
        heads = load_rig(path, None)
        with open(skel[key], "w", encoding="utf-8") as fh:       # bcr_rest_bake's JSON skeleton format
            json.dump({"bones": {n: {"head": h, "rotation": np.eye(3).tolist()} for n, h in heads.items()}}, fh)
    code_s, rep_s = go("--modelled", A, "--rest", rigid, "--modelled-rig", skel["modelled"], "--rest-rig", skel["rest"],
                       "--map", mapfile)
    ok("rigid: JSON skeletons read as the armatures do",
       code_s == 0 and abs(_gate(rep_s, "fit.rest_notch")["value"] - _gate(rep, "fit.rest_notch")["value"]) < 1e-6
       and abs(_gate(rep_s, "fit.rest_deltoid_drop")["value"] - _gate(rep, "fit.rest_deltoid_drop")["value"]) < 1e-6)
    bad_skel = os.path.join(tmp, "bad_skeleton.json")
    with open(bad_skel, "w", encoding="utf-8") as fh:
        json.dump({"bones": {"upperarm_l": {"head": [0, 0, 1]}}}, fh)
    code_b, rep_b = go("--modelled", A, "--rest", rigid, "--modelled-rig", bad_skel, "--rest-rig", skel["rest"])
    ok("JSON skeleton without a rotation: exit 1, refused", code_b == 1 and "refused" in rep_b)

    # 2. a careless bake: clavicle and upper arm half each near the shoulder, blended linearly
    code, rep = go("--modelled", A, "--rest", bad, "--joints", jfile)
    notes["bad_bake"] = {g["name"]: g["value"] for g in rep["gates"]}
    ok("bad bake: exit 2", code == 2)
    ok("bad bake: notch fails", _gate(rep, "fit.rest_notch").get("pass") is False)
    ok("bad bake: deltoid drop fails", _gate(rep, "fit.rest_deltoid_drop").get("pass") is False)
    ok("bad bake: modelled notch is the rigid one",
       abs(_val(rep, "fit.modelled_notch") - notes["rigid"]["fit.modelled_notch"]) < 1e-6)
    contract_sample(TOOL, "bad_bake", rep)

    # 3. vertices in another order
    code, rep = go("--modelled", A, "--rest", shuffled, "--joints", jfile)
    notes["vertex_order"] = {g["name"]: g["value"] for g in rep["gates"]}
    ok("vertex order: exit 2", code == 2)
    ok("vertex order: gate fails", _gate(rep, "fit.vertex_order").get("pass") is False)
    ok("vertex order: pairwise readings not measured",
       _gate(rep, "fit.bake_edge_ratio_p01").get("value") is None and
       any(n["name"] == "fit.bake_edge_ratio_p01" for n in rep.get("not_measured", [])))
    contract_sample(TOOL, "vertex_order", rep)

    # harness and refusals
    code, rep = go("--modelled", os.path.join(tmp, "nope.blend"), "--rest", rigid, "--joints", jfile)
    ok("missing file: exit 3, harness", code == 3 and rep["verdict"] == "harness" and rep["pass"] is False)
    code, rep = go("--modelled", A, "--rest", rigid, "--modelled-rig", A, "--rest-rig", rigid)
    ok("no map for renamed bones: exit 1, refused", code == 1 and "refused" in rep)
    import contextlib
    import io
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
    p = UsageParser(prog="rest_gate.py", description=__doc__.split("\n")[0],
                    formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--modelled", help="the .blend holding the mesh as modelled")
    p.add_argument("--modelled-object", help="its mesh object (default: the one with the most vertices)")
    p.add_argument("--rest", help="the .blend holding the baked rest mesh")
    p.add_argument("--rest-object", help="its mesh object (default: the one with the most vertices)")
    p.add_argument("--joints", help='JSON {"modelled": {bone: [x, y, z]}, "rest": {...}}')
    p.add_argument("--modelled-rig", help="the skeleton laid out in the modelled pose: a .blend armature or a .json skeleton")
    p.add_argument("--modelled-armature", help="its armature object (default: the only one)")
    p.add_argument("--rest-rig", help="the skeleton laid out in the rest pose: a .blend armature or a .json skeleton")
    p.add_argument("--rest-armature", help="its armature object (default: the only one)")
    p.add_argument("--map", help="role map JSON (contract bone -> name or candidates)")
    p.add_argument("--weights", nargs="?", const="", default=None, metavar="BLEND",
                   help="vertex groups for the rigid report: the rest mesh's own, or the largest mesh in BLEND")
    p.add_argument("--out", help="write the gate/1 report here too")
    p.add_argument("--selftest", action="store_true")
    return p


def main(argv=None) -> int:
    if argv is None:
        argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    if argv[:1] == ["selftest"]:                        # `selftest` and `--selftest` are one command
        argv = ["--selftest", *argv[1:]]
    p = parser()
    a = p.parse_args(argv)
    if not a.selftest:
        if not a.modelled or not a.rest:
            p.error("--modelled and --rest are required")
        if bool(a.joints) == bool(a.modelled_rig or a.rest_rig):
            p.error("give either --joints or both --modelled-rig and --rest-rig")
        if not a.joints and not (a.modelled_rig and a.rest_rig):
            p.error("--modelled-rig and --rest-rig go together")
    try:
        import bpy  # noqa: F401
    except ImportError:
        print(json.dumps(harness_report("run inside Blender: blender -b --python rest_gate.py -- ...")))
        return 1 if a.selftest else 3
    if a.selftest:
        return selftest()
    code, rep = run(a)
    text = json.dumps(rep, indent=1)
    if a.out:
        with open(a.out, "w", encoding="utf-8") as fh:
            fh.write(text + "\n")
    print(text)
    return code


if __name__ == "__main__":
    code = main()
    sys.stdout.flush()
    sys.exit(code)
