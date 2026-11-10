#!/usr/bin/env python3
"""game_mesh.py — S5 route B as one gated run: retopology, UVs and a rebake from the showcase.

The showcase stays the source of detail. A copy is voxel-remeshed into one closed surface (which also
swallows an image-to-3D generator's back-to-back inner shell), retopologised to the budget, unwrapped,
and the showcase's base colour, normal and occlusion are baked onto it in Cycles (Selected to Active).
The result is written beside the gates that say whether it still is the showcase. Runs before the rig:
the ship track rigs once, on this mesh.

usage:
    python3 game_mesh.py SHOWCASE.glb|SHOWCASE.blend --out DIR --target-tris N [--tex-px 2048]
            [--name NAME] [--object NAME] [--body human|skirt|chibi] [--symmetry]
            [--autoremesher PATH] [--timeout S] [--voxel 0.005] [--tips 0.005] [--cage 0.02] [--ray 0.10]
            [--margin-px 4] [--ao-samples 32] [--seed 0] [--hand-density 4] [--hair-density 2] [--strip]
            [--blender PATH]
    blender -b --factory-startup -P game_mesh.py -- SHOWCASE ... (the same, inside Blender)
    python3 game_mesh.py --selftest                                  (the gate maths, numpy only)
    blender -b --factory-startup -P game_mesh.py -- --selftest-blender  (the whole route on a synthetic figure)

Run with python3 it starts Blender itself (--blender, $BLENDER, `blender` on PATH, the usual install).

input      a .glb (every mesh in it, joined) or a .blend (--object, else its only mesh object, appended
           into an empty scene; the file is never opened for writing). The game mesh is made in the
           showcase's own frame (world transforms applied), so both line up; S6 normalises as usual.
route      0 with --strip (a .glb): shell_strip.py --manifold on it first (the host's python3, or
             $GAME_MESH_PYTHON), and steps 1-2 run on the stripped mesh; the bake still reads the showcase;
           1 voxel remesh of a copy at --voxel x H (H the height; default 0.005), pieces under
             MIN_PIECE of its vertices dropped (specks); then the cavity filled (fill_cavity: an
             inward-facing inner shell joined to the skin at the hems survives the remesh as the inside
             of a thin hollow wall; openings up to about 2 x FILL_CLOSE voxels are closed) and remeshed
             again: a solid. When that leaves pieces apart (legs that go up a hem without touching it),
             the fill closes wider, FILL_CLOSE + 1 up to FILL_CLOSE_MAX, and keeps the first reach that
             gives one piece and a solid (voxel.close, voxel.close_tries); if none does, the first fill
             stays and the legs stay their own pieces (game.one_surface says so);
           2 retopology to --target-tris, with a region budget: the surface is grown round each hand
             (HAND_R x H round the farthest point sideways on each side) and the hair (the top HAIR_FRAC of
             the height; landmarks) by the square
             root of --hand-density / --hair-density (faces per area there, times the rest; 1 off), the
             growth fading out one to one past them (warp), the retopology runs on the grown surface, and each
             of its vertices goes back to the same point of the same voxel triangle (unwarp): one surface, the
             hands and hair at a finer edge, the budget unchanged (regions: the faces in each); with --autoremesher PATH (the binary or its macOS .app),
             AutoRemesher on an OBJ of that surface, --target-quads target/2, under --timeout seconds
             (default 600) with QT_QPA_PLATFORM=offscreen; a timeout, a crash, no output or a result
             over the budget falls back to QuadriFlow and the reason is recorded (retopo.fallback).
             QuadriFlow (Blender): the surface collapse-decimated to PRE_DECIMATE x target first (it
             cancels, with a "needs to be manifold" warning, on a closed manifold surface more than
             about 6 x the target triangles), then target_faces = target/2, --symmetry for a
             symmetric character, --seed; up to QF_ATTEMPTS runs, the face target rescaled toward
             QF_AIM x target after each, the input decimated by 0.6 more after a cancel;
             then the thin features it rounded off pulled back (--tips, default 0.005 = EXTENT_MAX / 2:
             a loss under it on each side cannot fail game.extent alone; 0 off): restore_tips moves the
             game vertex nearest the farthest point of each spot the retopology lost onto it, its
             neighbours following, no vertex added; recorded under tips;
           3 Smart UV Project (UV_ANGLE), then each of its islands unwrapped angle-based from seams
             at the island borders (a projected island can fold onto itself); faces that still
             overlap (a band-shaped island flattens onto itself) projected again, up to 3 times;
             island scales averaged, packed; island margin --margin-px / --tex-px;
           4 Cycles bake from the showcase at --tex-px: base colour (Diffuse colour pass, sRGB),
             tangent normal and occlusion (--ao-samples), cage_extrusion --cage x H, max_ray_distance
             --ray x H (Blender takes the first front-facing hit along the ray and drops it past the
             distance, so a longer ray changes only texels that would otherwise miss: those under a
             closed hem). The base colour is baked with the showcase's metallic held at 0 (Cycles' Diffuse
             colour is base colour x (1 - metallic)); it is baked once more with no margin to find the
             missed texels. Roughness and metallic are baked too when the showcase reads them from a map
             (ROUGHNESS, and metallic as an EMIT bake: MetalEmit), else the game material reads 0.7, 0. That is
             pass 1. When it misses texels, pass 2 bakes again, on a
             copy holding only the UV islands with such a texel (part_copy; bake.pass2.faces of faces_all),
             through a cage (aim_plan, aimed_cage): a face
             whose centre lies more than CAGE_AIM x H off the showcase (a floor the fill closed across a hem,
             whose normal rays run up the leg opening) is aimed, aimed faces sharing edges form a patch, and the
             patch aims one way: out from its centre through each face at the outer wall the floor closes (the
             garment), where that ray meets a front face within --ray; else at the nearest showcase point
             (aimed_outer, aimed_nearest). The other faces keep pass 1's rays. Pass 2 fills only the texels
             pass 1 missed, every map from its bake but the normal, which is flat (its ray meets a wall at an
             angle, whose normal would shade the floor as that wall); a recovered floor texel then moves
             toward the colour of the hem ring beside its patch (the patch's outer neighbours, pass 1's colour,
             inverse-distance weighted) by its delta E to it over RING_DE, at most all the way: a leg's colour
             goes, the garment's own shading mostly stays (pass2.recovered_ring_de_pass2 and recovered_ring_de,
             before and after); the margin nearer a texel it wrote than a pass-1 hit grows from the written texels
             (fill_margin; pass 1's grew from black or the leg there, a seam); every texel pass 1 hit keeps
             its bytes, a floor texel whose pass-1 ray ran up the opening and met a leg included
             (bake.first_pass_hit_changed counts, per map over every pass-1 hit, any that did not: 0).
             bake.miss_causes says why each texel neither pass reached
             stayed empty, by the ray Blender cast for it (miss_causes).
gates      game.tris            the triangle count in [TRIS_FLOOR x target, target]
           game.one_surface     loose pieces of the game mesh, <= 1 (the retopology's specks, pieces under
                                MIN_PIECE of the vertices and under SPECK_SIZE x H across, are deleted
                                first: game.specks_dropped; a detached finger or ear stays and fails)
           game.solid           enclosed volume / the volume of a SOLID_VOXEL x H voxel remesh of the
                                game mesh (which fills a thin hollow wall), >= SOLID_MIN: a hollow
                                shell (the inner shell kept as the inside of the wall) reads its
                                wall's share
           game.extent          max over x, y, z of |game extent - showcase extent| / H, <= EXTENT_MAX
           game.silhouette_iou_min  the smallest of 8 silhouette IoUs (azimuth every 45 deg, orthographic,
                                one frame, VIEW_PX px), >= IOU_MIN (assemble_parts' silhouette limit)
           game.uv_bounds       UV corners outside 0..1, <= 0
           game.uv_overlap      texels covered by two or more UV triangles / texels covered at all,
                                rasterised at --tex-px (a texel counts when its centre lies strictly
                                inside the triangle, so a shared edge never counts twice), <= UV_OVERLAP_MAX
           game.uv_stretch      per triangle, the singular values s1 >= s2 of the 3D -> UV map, scaled by
                                k = sqrt(UV area / 3D area) of the whole mesh: max(s1/k, k/s2) is how far
                                a texel is stretched or squashed in its worst direction against the mean
                                density; the 95th percentile weighted by 3D area, <= UV_STRETCH_MAX
           game.bake_miss       texels inside the UV islands (1 px in) that neither bake pass reached,
                                as a share, from the no-margin base colour bakes (alpha 0), <= BAKE_MISS_MAX;
                                pass 1 alone is reported under bake.first_pass_miss
           game.bake_delta      mean CIE76 delta E between flat-lit, unshaded texture renders of the
                                showcase and the game mesh, same 8 cameras, over the pixels both cover
                                (2 px in from either edge), <= BAKE_DELTA_MAX
           game.mesh_check      character-autorig mesh_check.py --body on the written GLB passes
           Report only: game.outer_share (the share of the area whose outward ray meets no face within
           OUTER_PROBE x H: the budget spent on the outside), close_up_iou (head, each hand).
           Joints stay a picture: the deformation test of reference/game-mesh.md, after this run.
outputs    DIR/<name>_game.glb (uncompressed), DIR/<name>_game.blend (the game mesh alone, maps linked),
           DIR/textures/<name>_{BaseColor,Normal,Occlusion}.png, DIR/<name>_game_vs_showcase.png
           (rows: showcase textured, game textured, showcase clay, game clay; columns front, three
           quarter, side, back), DIR/<name>_bake_miss.png (UV space: grey where pass 1 hit, blue where only
           pass 2 did, red where neither),
           DIR/views/{front,three_quarter,side,back}.png (one view each: showcase | game, rows textured,
           clay, wire: a black Wireframe-modifier copy over the clay), DIR/detail/{head,hands,wire_joints}.png
           (close-ups from the front, showcase | game: the head textured, clay and wire; each hand textured
           and wire; an elbow and a knee in wire), DIR/prereview.spec.json (codex-visual prereview.py's S5
           spec: sheet views, the four views; sheet detail, the close-ups and bake_miss; paths relative to DIR,
           with stage, subject and require), DIR/textures/<name>_{Roughness,Metallic}.png when baked,
           DIR/<name>_stripped.glb and <name>.strip.json with --strip,
           DIR/mesh_check.json, DIR/game_mesh.json.

Report: gate/1 (schemas/gate-1.json), every numeric gate with its margin. Exit codes: 0 every gate
passed (or a selftest passed); 2 a gate failed (or a selftest failed); 1 usage error or refused input
(no mesh, an unknown --object, no Blender). Arguments are parsed before bpy or numpy is imported.
"""
from __future__ import annotations

import argparse
import glob
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
MESH_CHECK = os.path.normpath(os.path.join(HERE, "..", "..", "character-autorig", "scripts", "mesh_check.py"))

TRIS_FLOOR = 0.5          # game.tris: at least half the target (a retopology that collapsed reads under it)
EXTENT_MAX = 0.01         # game.extent: reference/game-mesh.md's "extents within 1%"
IOU_MIN = 0.95            # game.silhouette_iou_min: assemble_parts' assembly.silhouette limit
UV_OVERLAP_MAX = 0.001
UV_STRETCH_MAX = 2.0
BAKE_MISS_MAX = 0.005
BAKE_DELTA_MAX = 6.0      # delta E; assemble_parts' seam.colour limit
VIEW_PX = 512
AZIMUTHS = (0, 45, 90, 135, 180, 225, 270, 315)
VIEW_LABELS = ((0, "front"), (45, "three_quarter"), (90, "side"), (180, "back"))   # azimuth, picture name
SHEET_AZ = tuple(az for az, _ in VIEW_LABELS)
FILL_CLOSE = 1            # cavity fill: openings up to about 2 x this many voxels are closed
FILL_CLOSE_MAX = 4        # when the first fill leaves pieces apart (legs up a hem), close wider, up to this
SOLID_MIN = 0.9           # game.solid: enclosed volume / the volume of a coarse remesh of the same mesh
SOLID_VOXEL = 0.02        # that coarse remesh's voxel, fraction of the height: it fills any thin hollow wall
MIN_PIECE = 0.01          # voxel pieces under this share of the vertices are specks, dropped
SPECK_SIZE = 0.03         # ... on the game mesh only when their box diagonal is also under this (x H): a
                          # finger or an ear is wider, a QuadriFlow speck a handful of faces
UV_ANGLE = 45             # Smart UV Project's angle limit, degrees
PRE_DECIMATE = 4          # QuadriFlow input: this many times the target triangles (it cancels past ~6)
QF_ATTEMPTS = 3
QF_AIM = 0.95             # aim the triangle count at this share of the target
TIP_FLOOR = 0.003         # thin features: a voxel-surface vertex this far (x H) outside the retopology is lost
TIP_ROUNDS = 8            # pull rounds (a pull can uncover the next lost spot of the same feature)
TIP_REACH = 2.0           # vertices within this many pull lengths follow the pull, projected back onto the surface
TIP_TURN = 0.2            # a pull that turns a face's normal past acos(this), or lifts a face off the surface,
                          # is halved, twice, then refused
TIP_MAX_EDGE = 3.0        # a pull longer than this many local edge lengths is refused: a spike, not a tip
CAGE_AIM = 0.002          # bake pass 2: a face whose centre lies farther than this (x H) from the showcase aims
                          # its rays at the nearest showcase point (a hem floor the fill closes sits several
                          # times this off; a texel the normal rays hit typically well under it)
HAND_DENSITY = 4.0        # region budget defaults: faces per area at the hands, the head, times the rest
HAIR_DENSITY = 2.0
RING_DE = 15.0            # a recovered hem-floor texel moves toward the hem ring's colour beside it by its delta E
                          # to it over this, at most all the way: a garment's own shading (well under it) stays,
                          # a leg's colour (skin against cloth: well over it) goes
HEAD_FRAC = 0.15          # landmarks: the head is the top this share of the height (chibi: CHIBI_HEAD_FRAC)
HAIR_FRAC = 0.15          # the hair region: the top this share of the height, every body
CHIBI_HEAD_FRAC = 0.4
KNEE_FRAC = 0.28          # the knee's height over the height (chibi: CHIBI_KNEE_FRAC)
CHIBI_KNEE_FRAC = 0.12
HAND_R = 0.08             # a hand: the surface within this (x H) of the farthest point sideways
WARP_TAIL = 2.0           # region budget: the growth fades over this many (scale - 1) region radii
OUTER_PROBE = 0.02        # game.outer_share probe: an outward ray meeting the mesh within this (x H) is inside
CROP_PX = 384             # close-up pictures
WIRE_EDGE = 0.06          # wire picture: line thickness over the mesh's mean edge length
BODIES = ("human", "skirt", "chibi")


class Refused(Exception):
    pass


class UsageParser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        self.exit(1, f"{self.prog}: error: {message}\n")


def parser():
    p = UsageParser(prog="game_mesh.py", description=__doc__.split("\n")[0],
                    epilog="Exit codes: 0 pass, 2 a gate failed, 1 usage error or refused input.")
    p.add_argument("--selftest", action="store_true", help="the gate maths on synthetic data (numpy)")
    p.add_argument("--selftest-blender", action="store_true", help="the whole route on a synthetic figure (bpy)")
    p.add_argument("showcase", nargs="?", help="the showcase .glb or .blend")
    p.add_argument("--out", help="the output folder")
    p.add_argument("--target-tris", type=int, help="the budget row's target_tris")
    p.add_argument("--tex-px", type=int, default=2048, help="the side of each baked map (default 2048)")
    p.add_argument("--name", help="default: the showcase file's stem")
    p.add_argument("--object", help="the showcase object in a .blend (default: its only mesh)")
    p.add_argument("--body", choices=BODIES, default="human", help="passed to mesh_check.py --body")
    p.add_argument("--symmetry", action="store_true", help="QuadriFlow mirror symmetry (X)")
    p.add_argument("--autoremesher", help="the AutoRemesher binary or .app: retopology by it, QuadriFlow on failure")
    p.add_argument("--timeout", type=float, default=600.0, help="seconds AutoRemesher may run (default 600)")
    p.add_argument("--voxel", type=float, default=0.005, help="voxel size, fraction of the height")
    p.add_argument("--tips", type=float, default=EXTENT_MAX / 2,
                   help="pull back a thin feature the retopology lost by more than this fraction of the height "
                        f"(a fingertip, a hair tip); 0 turns it off (default {EXTENT_MAX / 2:g})")
    p.add_argument("--cage", type=float, default=0.02, help="bake cage_extrusion, fraction of the height")
    p.add_argument("--ray", type=float, default=0.10, help="bake max_ray_distance, fraction of the height")
    p.add_argument("--margin-px", type=int, default=4, help="UV island and bake margin in texels")
    p.add_argument("--ao-samples", type=int, default=32)
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--hand-density", type=float, default=HAND_DENSITY,
                   help=f"region budget: faces per area at each hand, times the rest (default {HAND_DENSITY:g}; 1 off)")
    p.add_argument("--hair-density", type=float, default=HAIR_DENSITY,
                   help=f"region budget: faces per area at the head and hair, times the rest (default {HAIR_DENSITY:g}; 1 off)")
    p.add_argument("--strip", action="store_true",
                   help="strip the inner shell first (shell_strip.py, a .glb showcase), then the route on the "
                        "stripped mesh; the bake still reads the showcase")
    p.add_argument("--blender", help="the Blender executable, when run with python3")
    return p


def check_args(a):
    if a.selftest or a.selftest_blender:
        return None
    if not a.showcase or not a.out or not a.target_tris:
        return "SHOWCASE, --out and --target-tris are required"
    if a.target_tris < 100:
        return "--target-tris must be at least 100"
    if a.tex_px < 64 or a.tex_px & (a.tex_px - 1):
        return "--tex-px must be a power of two, 64 or more"
    for k in ("voxel", "cage", "ray"):
        if not 0 < getattr(a, k) < 0.5:
            return f"--{k} must be a fraction of the height in (0, 0.5)"
    if not 0 <= a.tips < 0.5:
        return "--tips must be 0 (off) or a fraction of the height in (0, 0.5)"
    if a.timeout <= 0:
        return "--timeout must be positive"
    if not 1 <= a.hand_density <= 6.25 or not 1 <= a.hair_density <= 6.25:
        return "--hand-density and --hair-density must be in [1, 6.25] (1 off)"
    if a.strip and os.path.splitext(a.showcase)[1].lower() != ".glb":
        return "--strip reads a .glb showcase"
    if a.margin_px < 0 or a.ao_samples < 1:
        return "--margin-px must be 0 or more and --ao-samples 1 or more"
    if not os.path.isfile(a.showcase):
        return f"no such file: {a.showcase}"
    return None


def _np():
    import numpy as np
    return np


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


def r4(x):
    return None if x is None else round(float(x), 4)


def gate(name, value, limit, op, **extra):
    """One gate/1 gate: limit a number with op "<=" / ">=", or [lo, hi] with op "range"."""
    if value is None:
        passed = False
    elif op == "range":
        passed = limit[0] <= value <= limit[1]
    elif op == "<=":
        passed = value <= limit
    else:
        passed = value >= limit
    g = {"name": name, "value": value, "limit": limit if op == "range" else f"{op} {limit}", "pass": bool(passed)}
    m = gate_margin(value, limit, op)
    if m is not None:
        g["margin"] = m
    g.update(extra)
    return g


def report_doc(gates, **extra):
    ok = bool(gates) and all(g["pass"] for g in gates) and "refused" not in extra and "error" not in extra
    verdict = "green" if ok else ("harness" if "error" in extra and not gates else "failed")
    return {"schema": "gate/1", "tool": "game_mesh", "pass": ok, "verdict": verdict, "gates": gates, **extra}


# ------------------------------------------------------------------------------- the gate maths (numpy)
def raster_count(T, w, h, strict=True):
    """How many triangles cover each texel centre: T (n, 3, 2) in pixel units (x right, y the row),
    counts (h, w). strict: a centre counts only strictly inside a triangle, so two triangles sharing an
    edge never both claim a centre on it (the overlap count); else a centre on an edge counts too (the
    cover). Degenerate triangles cover nothing."""
    np = _np()
    T = np.asarray(T, float)
    cnt = np.zeros((h, w), np.int32)
    if not len(T):
        return cnt
    area2 = ((T[:, 1, 0] - T[:, 0, 0]) * (T[:, 2, 1] - T[:, 0, 1]) -
             (T[:, 1, 1] - T[:, 0, 1]) * (T[:, 2, 0] - T[:, 0, 0]))
    keep = np.abs(area2) > 1e-12
    T, sgn = T[keep], np.sign(area2[keep])
    lo = np.clip(np.floor(T.min(1) - 0.5).astype(np.int64) + 1, 0, [w, h])
    hi = np.clip(np.floor(T.max(1) - 0.5).astype(np.int64), -1, [w - 1, h - 1])
    span = np.maximum(hi - lo + 1, 0).max(1)
    todo = (hi[:, 0] >= lo[:, 0]) & (hi[:, 1] >= lo[:, 1])
    for k in (1, 2, 4, 8, 16, 32, 64, 128, 256, 512, 1 << 20):
        sel = np.nonzero(todo & (span <= k))[0]
        todo[sel] = False
        if not len(sel):
            continue
        kk = min(k, max(w, h))
        gx, gy = np.meshgrid(np.arange(kk), np.arange(kk))
        gx, gy = gx.reshape(-1), gy.reshape(-1)
        step = max(1, int(2e6 // (kk * kk)))
        for c0 in range(0, len(sel), step):
            s = sel[c0:c0 + step]
            px = lo[s, 0][:, None] + gx[None]
            py = lo[s, 1][:, None] + gy[None]
            fx, fy = px + 0.5, py + 0.5
            a, b, c = T[s, 0], T[s, 1], T[s, 2]

            def edge(p, q):
                return ((q[:, 0, None] - p[:, 0, None]) * (fy - p[:, 1, None]) -
                        (q[:, 1, None] - p[:, 1, None]) * (fx - p[:, 0, None])) * sgn[s, None]

            e0, e1, e2 = edge(a, b), edge(b, c), edge(c, a)
            inside = ((e0 > 0) & (e1 > 0) & (e2 > 0)) if strict else ((e0 >= 0) & (e1 >= 0) & (e2 >= 0))
            inside &= (px <= hi[s, 0][:, None]) & (py <= hi[s, 1][:, None])
            np.add.at(cnt, (py[inside], px[inside]), 1)
    return cnt


def uv_pixels(UV, F, px):
    """UV triangles (n, 3, 2) in texel units of a px x px map, row 0 at v = 0 (Blender's pixel order)."""
    np = _np()
    return np.asarray(UV, float)[np.asarray(F)] * px


def uv_overlap(UV, F, px):
    """(overlapped share, covered texels): texels covered by >= 2 triangles / texels covered at all."""
    T = uv_pixels(UV, F, px)
    over = int((raster_count(T, px, px) >= 2).sum())
    covered = int((raster_count(T, px, px, strict=False) >= 1).sum())
    return (over / covered if covered else 0.0), covered


def uv_bounds(UV, tol=1e-6):
    """UV corners outside 0..1 (a tol of slack)."""
    np = _np()
    UV = np.asarray(UV, float)
    return int(((UV < -tol) | (UV > 1 + tol)).any(1).sum())


def weighted_quantile(x, w, q):
    np = _np()
    x, w = np.asarray(x, float), np.asarray(w, float)
    if not len(x) or w.sum() <= 0:
        return None
    o = np.argsort(x)
    c = np.cumsum(w[o]) / w.sum()
    return float(x[o][min(int(np.searchsorted(c, q)), len(x) - 1)])


def uv_stretch(V, UV, F, q=0.95):
    """(p95 of max(s1/k, k/s2) weighted by 3D area, p95 of s1/s2): see game.uv_stretch. V (n, 3) per
    vertex, UV (n, 2) per corner-vertex (same indexing as V), F (m, 3)."""
    np = _np()
    P = np.asarray(V, float)[F]
    Q = np.asarray(UV, float)[F]
    e1, e2 = P[:, 1] - P[:, 0], P[:, 2] - P[:, 0]
    n = np.cross(e1, e2)
    a3 = np.linalg.norm(n, axis=1) / 2
    d1, d2 = Q[:, 1] - Q[:, 0], Q[:, 2] - Q[:, 0]
    auv = np.abs(d1[:, 0] * d2[:, 1] - d1[:, 1] * d2[:, 0]) / 2
    good = a3 > 1e-14
    if not good.any() or auv.sum() <= 0:
        return None, None
    k = math.sqrt(auv[good].sum() / a3[good].sum())
    e1, e2, n, d1, d2, a3 = e1[good], e2[good], n[good], d1[good], d2[good], a3[good]
    l1 = np.linalg.norm(e1, axis=1)
    x = e1 / l1[:, None]
    y = np.cross(n / np.linalg.norm(n, axis=1)[:, None], x)
    Pm = np.stack([np.stack([l1, np.zeros_like(l1)], 1), np.stack([(e2 * x).sum(1), (e2 * y).sum(1)], 1)], 2)
    Qm = np.stack([d1, d2], 2)                       # columns: the two edges
    J = Qm @ np.linalg.inv(Pm)
    s = np.linalg.svd(J, compute_uv=False)
    s1, s2 = s[:, 0], s[:, 1]
    with np.errstate(divide="ignore", invalid="ignore"):
        worst = np.where(s2 > 1e-12, np.maximum(s1 / k, k / np.maximum(s2, 1e-300)), 1e6)
        aniso = np.where(s2 > 1e-12, s1 / np.maximum(s2, 1e-300), 1e6)
    return weighted_quantile(worst, a3, q), weighted_quantile(aniso, a3, q)


def erode(mask, r):
    """4-neighbour erosion, r steps; the border counts as outside."""
    np = _np()
    m = mask.copy()
    for _ in range(r):
        p = np.pad(m, 1, constant_values=False)
        m = m & p[:-2, 1:-1] & p[2:, 1:-1] & p[1:-1, :-2] & p[1:-1, 2:]
    return m


def bake_miss(UV, F, alpha, px):
    """(share, texels, missed mask): texels inside the UV islands (1 texel in) whose no-margin bake alpha
    stayed 0 (no ray hit), over the texels inside."""
    np = _np()
    inside = erode(raster_count(uv_pixels(UV, F, px), px, px, strict=False) >= 1, 1)
    n = int(inside.sum())
    missed = inside & (np.asarray(alpha) < 0.5)
    return (float(missed.sum()) / n if n else None), n, missed


def fill_missed(first, second, hit1, hit2):
    """Bake pass 2 into pass 1: texels pass 1 missed and pass 2 hit take pass 2's value; every texel pass 1 hit
    keeps pass 1's bytes. (merged pixels, the texels taken)."""
    take = ~hit1 & hit2
    merged = first.copy()
    merged[take] = second[take]
    return merged, take


def fill_margin(pix, real, take, keep, steps):
    """The margin round the texels pass 2 filled. Pass 1's margin next to them grew from its misses (black), and
    a filtered texture bleeds it into the island's edge as a dark seam. Grow the texels holding a baked value
    (real) outward steps 4-neighbour steps, each texel taking the value it grew from, and write only the texels
    grown from take, never a real or a keep texel: the margin pass 1 grew from its hits keeps its bytes.
    (pixels, texels written)."""
    np = _np()
    val, src, own = pix.copy(), real.copy(), take & real
    for _ in range(steps):
        ps, po, pv = np.pad(src, 1), np.pad(own, 1), np.pad(val, ((1, 1), (1, 1), (0, 0)))
        new = np.zeros_like(src)
        for sl in ((slice(0, -2), slice(1, -1)), (slice(2, None), slice(1, -1)),
                   (slice(1, -1), slice(0, -2)), (slice(1, -1), slice(2, None))):
            m = ~src & ~new & ps[sl]
            val[m], own[m] = pv[sl][m], po[sl][m]
            new |= m
        src |= new
    write = own & ~real & ~keep
    out = pix.copy()
    out[write] = val[write]
    return out, write


def raster_ids(T, w, h):
    """Which triangle covers each texel centre, and where: T (n, 3, 2) in pixel units. (ids (h, w), -1 where
    none; barycentric weights (h, w, 3)). A centre on an edge counts; where triangles overlap, the last wins."""
    np = _np()
    T = np.asarray(T, float)
    ids = np.full((h, w), -1, np.int64)
    bary = np.zeros((h, w, 3))
    if not len(T):
        return ids, bary
    a, b, c = T[:, 0], T[:, 1], T[:, 2]
    area2 = (b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (b[:, 1] - a[:, 1]) * (c[:, 0] - a[:, 0])
    keep = np.nonzero(np.abs(area2) > 1e-12)[0]
    lo = np.clip(np.floor(T.min(1) - 0.5).astype(np.int64) + 1, 0, [w, h])
    hi = np.clip(np.floor(T.max(1) - 0.5).astype(np.int64), -1, [w - 1, h - 1])
    span = np.maximum(hi - lo + 1, 0).max(1)
    todo = np.zeros(len(T), bool)
    todo[keep] = (hi[keep, 0] >= lo[keep, 0]) & (hi[keep, 1] >= lo[keep, 1])
    for k in (1, 2, 4, 8, 16, 32, 64, 128, 256, 512, 1 << 20):
        sel = np.nonzero(todo & (span <= k))[0]
        todo[sel] = False
        if not len(sel):
            continue
        kk = min(k, max(w, h))
        gx, gy = np.meshgrid(np.arange(kk), np.arange(kk))
        gx, gy = gx.reshape(-1), gy.reshape(-1)
        step = max(1, int(2e6 // (kk * kk)))
        for c0 in range(0, len(sel), step):
            s = sel[c0:c0 + step]
            px, py = lo[s, 0][:, None] + gx[None], lo[s, 1][:, None] + gy[None]
            fx, fy = px + 0.5, py + 0.5
            ia = 1.0 / area2[s][:, None]
            w0 = ((b[s, 0, None] - fx) * (c[s, 1, None] - fy) - (b[s, 1, None] - fy) * (c[s, 0, None] - fx)) * ia
            w1 = ((c[s, 0, None] - fx) * (a[s, 1, None] - fy) - (c[s, 1, None] - fy) * (a[s, 0, None] - fx)) * ia
            w2 = 1 - w0 - w1
            ins = (w0 >= -1e-9) & (w1 >= -1e-9) & (w2 >= -1e-9) & (px <= hi[s, 0][:, None]) & (py <= hi[s, 1][:, None])
            ti, si = np.nonzero(ins)
            ids[py[ti, si], px[ti, si]] = s[ti]
            bary[py[ti, si], px[ti, si]] = np.stack([w0[ti, si], w1[ti, si], w2[ti, si]], 1)
    return ids, bary


def uv_islands(F, UVc, tol=1e-6):
    """UV island of each triangle: triangles sharing an edge (the same two vertices of F) whose two corners
    carry the same UVs on both sides belong to one island. F (n, 3) vertex indices, UVc (n, 3, 2)."""
    np = _np()
    F, UVc = np.asarray(F, np.int64), np.asarray(UVc, float)
    n = len(F)
    parent = np.arange(n)

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    first = {}
    q = np.round(UVc / tol).astype(np.int64)
    for t in range(n):
        for k in range(3):
            i, j = F[t, k], F[t, (k + 1) % 3]
            ui, uj = tuple(q[t, k]), tuple(q[t, (k + 1) % 3])
            key, uv = ((i, j), (ui, uj)) if i < j else ((j, i), (uj, ui))
            other = first.get(key)
            if other is None:
                first[key] = (t, uv)
            elif other[1] == uv:
                ra, rb = find(t), find(other[0])
                if ra != rb:
                    parent[ra] = rb
    roots = np.array([find(t) for t in range(n)])
    return np.unique(roots, return_inverse=True)[1].reshape(-1)


def face_patches(n, pairs):
    """Connected patches of n faces joined by `pairs` (m, 2): a label per face."""
    np = _np()
    parent = np.arange(n)

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    for a, b in np.asarray(pairs, np.int64).reshape(-1, 2):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[ra] = rb
    return np.unique([find(i) for i in range(n)], return_inverse=True)[1].reshape(-1)


def outward_dirs(C, N, members):
    """The way each face of one hem-floor patch aims (the outer wall the floor closes): from the patch's
    area centre out through the face centre, flattened onto the face. C (n, 3) face centres, N (n, 3) unit
    face normals, members the patch's face indices. (dirs (k, 3) unit or nan where the face sits on the
    centre)."""
    np = _np()
    c0 = C[members].mean(0)
    r = C[members] - c0
    r -= N[members] * (r * N[members]).sum(1, keepdims=True)
    ln = np.linalg.norm(r, axis=1, keepdims=True)
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.where(ln > 1e-9, r / ln, np.nan)


def idw(P, Q, colours, k=6):
    """Inverse-distance-squared mean of the colours at the k points of Q nearest each point of P (numpy
    only: Blender's Python has no scipy)."""
    np = _np()
    P, Q, colours = np.asarray(P, float), np.asarray(Q, float), np.asarray(colours, float)
    k = min(k, len(Q))
    out = np.empty((len(P), colours.shape[1]))
    step = max(1, int(4e6 // max(1, len(Q))))
    for c0 in range(0, len(P), step):
        d = np.linalg.norm(P[c0:c0 + step, None] - Q[None], axis=2)
        i = np.argpartition(d, k - 1, axis=1)[:, :k] if k < len(Q) else np.broadcast_to(np.arange(len(Q)), d.shape)
        dk = np.take_along_axis(d, i, 1)
        wt = 1.0 / np.maximum(dk, 1e-9) ** 2
        out[c0:c0 + step] = (colours[i] * wt[..., None]).sum(1) / wt.sum(1, keepdims=True)
    return out


def ring_blend(pass2, ring, limit=None):
    """Recovered hem-floor texels mixed toward the hem ring's colour next to each: by w = delta E / limit
    (RING_DE), at most 1: (1 - w) pass 2 + w ring. A texel near the ring's colour keeps most of its own."""
    np = _np()
    w = np.clip(delta_e(pass2, ring) / (RING_DE if limit is None else limit), 0, 1)[..., None]
    return (1 - w) * pass2 + w * ring


def delta_e(a, b):
    """CIE76 delta E of sRGB arrays (..., 3) in 0..1."""
    np = _np()
    return np.linalg.norm(srgb_to_lab(a) - srgb_to_lab(b), axis=-1)


def landmarks(V, H, body="human"):
    """Rough spots for the close-up pictures and the region budget, from a figure standing on z, facing -y,
    arms out: the head (top HEAD_FRAC of the height, chibi CHIBI_HEAD_FRAC), each hand (the farthest point
    sideways on each side, when it sits between 0.25 and 0.85 H: an arm, not a skirt or a cape), an elbow
    (the surface point nearest 60% of the way from that fingertip to the shoulder) and a knee (the leg's slab at
    KNEE_FRAC of the height, chibi CHIBI_KNEE_FRAC). Every value is a point; a missing one is None."""
    np = _np()
    V = np.asarray(V, float)
    z0, top = float(V[:, 2].min()), float(V[:, 2].max())
    cx = float((V[:, 0].min() + V[:, 0].max()) / 2)
    hf = CHIBI_HEAD_FRAC if body == "chibi" else HEAD_FRAC
    head = V[V[:, 2] > top - hf * H]
    hc = head.mean(0)
    hair = V[V[:, 2] > top - HAIR_FRAC * H]
    rc = hair.mean(0)
    out = {"head": [float(hc[0]), float(hc[1]), float(top - 0.5 * hf * H)], "head_size": hf * H,
           "hair": rc.tolist(), "hair_radius": float(np.linalg.norm(hair - rc, axis=1).max()) if len(hair) else None,
           "hands": [], "elbows": [], "knees": []}
    kz = z0 + (CHIBI_KNEE_FRAC if body == "chibi" else KNEE_FRAC) * H
    for s in (1, -1):
        side = V[s * (V[:, 0] - cx) > 0]
        hand = elbow = knee = None
        if len(side):
            tip = side[np.argmax(s * (side[:, 0] - cx))]
            if z0 + 0.25 * H < tip[2] < z0 + 0.85 * H:
                near = side[np.linalg.norm(side - tip, axis=1) < HAND_R * H]
                hand = near.mean(0).tolist()
                shoulder = np.array([cx + s * 0.1 * H, hc[1], top - (0.5 * hf + 0.12) * H])
                aim = tip + 0.6 * (shoulder - tip)
                elbow = side[np.argmin(np.linalg.norm(side - aim, axis=1))].tolist()
            slab = side[np.abs(side[:, 2] - kz) < 0.02 * H]
            if len(slab):
                knee = slab.mean(0).tolist()
        out["hands"].append(hand)
        out["elbows"].append(elbow)
        out["knees"].append(knee)
    return out


def warp_radial(rho, r, s):
    """The region budget's radial map: distances up to r grow s times; past r the shift (s - 1) r fades out
    over WARP_TAIL x (s - 1) r with a smoothstep, its slope never under 1 - 1.5 / WARP_TAIL, so the map
    stays one to one."""
    np = _np()
    rho = np.asarray(rho, float)
    L = max(WARP_TAIL * (s - 1) * r, 1e-12)
    u = np.clip((rho - r) / L, 0, 1)
    q = 1 - 3 * u ** 2 + 2 * u ** 3
    return np.where(rho <= r, s * rho, rho + (s - 1) * r * q)


def warp(V, regions):
    """Grow each region (centre, radius, scale[, kind]) of the surface in place, one after the other: QuadriFlow on
    the grown surface spends about scale^2 times the faces per area there."""
    np = _np()
    W = np.asarray(V, float).copy()
    for c, r, s, *_ in regions:
        d = W - np.asarray(c, float)
        rho = np.linalg.norm(d, axis=1)
        with np.errstate(invalid="ignore", divide="ignore"):
            f = np.where(rho > 0, warp_radial(rho, r, s) / np.maximum(rho, 1e-30), s)
        W = np.asarray(c, float) + d * f[:, None]
    return W


def lost_tips(d, E, floor, least):
    """The thin features a retopology lost. d (n,) is how far each vertex of the reference surface sits
    outside the retopology (0 inside), E (m, 2) the surface's edges. Vertices with d > floor are grouped
    into connected spots; each spot whose farthest vertex lies more than `least` out gives a tip:
    (distance, vertex index, spot size), farthest first."""
    np = _np()
    d, E = np.asarray(d, float), np.asarray(E, np.int64).reshape(-1, 2)
    lost = d > floor
    parent = np.arange(len(d))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    for a, b in E[lost[E[:, 0]] & lost[E[:, 1]]]:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[ra] = rb
    idx = np.nonzero(lost)[0]
    if not len(idx):
        return []
    roots = np.array([find(i) for i in idx])
    tips = []
    for r in np.unique(roots):
        members = idx[roots == r]
        k = members[np.argmax(d[members])]
        if d[k] > least:
            tips.append((float(d[k]), int(k), int(len(members))))
    return sorted(tips, key=lambda t: (-t[0], t[1]))


def iou(a, b):
    np = _np()
    u = np.logical_or(a, b).sum()
    return float(np.logical_and(a, b).sum() / u) if u else 1.0


def srgb_to_lab(rgb):
    """CIELAB (D65) of sRGB values in 0..1, shape (..., 3)."""
    np = _np()
    c = np.clip(np.asarray(rgb, float), 0, 1)
    lin = np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
    M = np.array([[0.4124, 0.3576, 0.1805], [0.2126, 0.7152, 0.0722], [0.0193, 0.1192, 0.9505]])
    xyz = lin @ M.T / np.array([0.95047, 1.0, 1.08883])
    f = np.where(xyz > (6 / 29) ** 3, np.cbrt(xyz), xyz / (3 * (6 / 29) ** 2) + 4 / 29)
    return np.stack([116 * f[..., 1] - 16, 500 * (f[..., 0] - f[..., 1]), 200 * (f[..., 1] - f[..., 2])], -1)


def view_compare(a, b, edge_px=2):
    """Two RGBA frames (h, w, 4), 0..1, same camera: (silhouette IoU, sum of delta E, pixels compared)."""
    np = _np()
    ma, mb = a[..., 3] > 0.5, b[..., 3] > 0.5
    both = erode(ma, edge_px) & erode(mb, edge_px)
    n = int(both.sum())
    if not n:
        return iou(ma, mb), 0.0, 0
    de = np.linalg.norm(srgb_to_lab(a[..., :3][both]) - srgb_to_lab(b[..., :3][both]), axis=1)
    return iou(ma, mb), float(de.sum()), n


# ------------------------------------------------------------------------------------------- Blender
def find_blender(explicit=None):
    for c in (explicit, os.environ.get("BLENDER"), shutil.which("blender"),
              "/Applications/Blender.app/Contents/MacOS/Blender"):
        if c and (os.path.isfile(c) or shutil.which(c)):
            return c
    for c in sorted(glob.glob(r"C:\Program Files\Blender Foundation\Blender*\blender.exe"), reverse=True):
        return c
    return None


def only(*objs, active):
    import bpy
    bpy.ops.object.select_all(action="DESELECT")
    for o in objs:
        o.select_set(True)
    bpy.context.view_layer.objects.active = active


def bake_world(obj):
    """Apply the world matrix to the mesh and drop the parent: vertex coordinates are world coordinates."""
    mw = obj.matrix_world.copy()
    obj.parent = None
    obj.data.transform(mw)
    obj.matrix_world.identity()


def load_showcase(path, object_name):
    import bpy
    bpy.ops.wm.read_factory_settings(use_empty=True)
    ext = os.path.splitext(path)[1].lower()
    if ext in (".glb", ".gltf"):
        bpy.ops.import_scene.gltf(filepath=path)
        meshes = [o for o in bpy.data.objects if o.type == 'MESH']
    elif ext == ".blend":
        with bpy.data.libraries.load(path, link=False) as (src, dst):
            names = list(src.objects)
        with bpy.data.libraries.load(path, link=False) as (src, dst):
            dst.objects = [object_name] if object_name in names else names
        meshes = [o for o in dst.objects if o is not None and o.type == 'MESH']
        if object_name:
            meshes = [o for o in meshes if o.name == object_name]
            if not meshes:
                raise Refused(f"no mesh object {object_name!r} in {path}")
        elif len(meshes) != 1:
            raise Refused(f"{path} has {len(meshes)} mesh objects: name one with --object")
        for o in meshes:
            bpy.context.scene.collection.objects.link(o)
    else:
        raise Refused(f"{path}: a .glb or .blend is wanted")
    if not meshes:
        raise Refused(f"no mesh in {path}")
    for o in meshes:
        if o.data.users > 1:
            o.data = o.data.copy()
        bake_world(o)
    for o in [o for o in bpy.data.objects if o not in meshes]:
        bpy.data.objects.remove(o, do_unlink=True)
    if len(meshes) > 1:
        only(*meshes, active=meshes[0])
        bpy.ops.object.join()
    show = meshes[0]
    show.name = "Showcase"
    if not len(show.data.polygons):
        raise Refused(f"no faces in {path}")
    return show


def tri_count(me):
    return sum(len(p.vertices) - 2 for p in me.polygons)


def pieces(me):
    """Vertex count of each connected piece, largest first, and each vertex's piece label."""
    np = _np()
    n = len(me.vertices)
    E = np.empty(len(me.edges) * 2, np.int64)
    me.edges.foreach_get("vertices", E)
    parent = np.arange(n)

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    for a, b in E.reshape(-1, 2):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[ra] = rb
    lab = np.array([find(i) for i in range(n)])
    roots, inv, cnt = np.unique(lab, return_inverse=True, return_counts=True)
    return cnt, inv


def drop_specks(obj, max_size=None, info=None):
    """Delete the pieces under MIN_PIECE of the vertices (the voxel remesh's specks). max_size: only a
    piece whose box diagonal is under it is a speck (a detached finger or ear is kept, so
    game.one_surface fails on it); info (a dict) gets size_max, the largest dropped piece's diagonal,
    and kept_small, the pieces under MIN_PIECE kept for their size. Returns (pieces dropped, vertices
    dropped, vertex counts of the pieces kept)."""
    import bmesh
    np = _np()
    cnt, inv = pieces(obj.data)
    keep = cnt >= MIN_PIECE * cnt.sum()
    if max_size is not None or info is not None:
        V = np.empty(len(obj.data.vertices) * 3)
        obj.data.vertices.foreach_get("co", V)
        V = V.reshape(-1, 3)
        lo = np.full((len(cnt), 3), np.inf)
        hi = np.full((len(cnt), 3), -np.inf)
        np.minimum.at(lo, inv, V)
        np.maximum.at(hi, inv, V)
        diag = np.linalg.norm(hi - lo, axis=1)
        small = ~keep
        if max_size is not None:
            keep |= diag >= max_size
        if info is not None:
            info["size_max"] = float(diag[~keep].max()) if (~keep).any() else 0.0
            info["kept_small"] = int((small & keep).sum())
    if keep.all():
        return 0, 0, sorted(cnt.tolist(), reverse=True)
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    bm.verts.ensure_lookup_table()
    bmesh.ops.delete(bm, geom=[v for v in bm.verts if not keep[inv[v.index]]], context='VERTS')
    bm.to_mesh(obj.data)
    bm.free()
    obj.data.update()
    return int((~keep).sum()), int(cnt[~keep].sum()), sorted(cnt[keep].tolist(), reverse=True)


def _dilate(m):
    o = m.copy()
    o[1:] |= m[:-1]
    o[:-1] |= m[1:]
    o[:, 1:] |= m[:, :-1]
    o[:, :-1] |= m[:, 1:]
    o[:, :, 1:] |= m[:, :, :-1]
    o[:, :, :-1] |= m[:, :, 1:]
    return o


def fill_cavity(obj, vs, k=FILL_CLOSE):
    """Fill what the surface encloses. An inward-facing inner shell joined to the skin at the hems survives
    a voxel remesh as the inside of a thin hollow wall. The surface is rasterised on a grid of cell vs,
    thickened by k cells, the outside flood-filled from the grid's border, and the rest, k + 1 cells in
    from the outside, is added as blocks: the next voxel remesh of surface plus blocks is a solid.
    Returns the number of cells filled."""
    import bpy
    np = _np()
    V, F, _ = mesh_arrays(obj)
    lo = V.min(0) - (k + 3) * vs
    n = np.ceil((V.max(0) + (k + 3) * vs - lo) / vs).astype(int) + 1
    wall = np.zeros(n, bool)
    T = V[F]
    steps = np.ceil(2 * np.linalg.norm(T - np.roll(T, 1, axis=1), axis=2).max(1) / vs).astype(int).clip(1)
    for m in np.unique(steps):          # barycentric points at most half a cell apart on every triangle
        i, j = np.mgrid[0:m + 1, 0:m + 1]
        keep = i + j <= m
        w = np.stack([i[keep], j[keep], m - i[keep] - j[keep]], 1) / m
        P = np.einsum("bk,nkd->nbd", w, T[steps == m]).reshape(-1, 3)
        idx = np.floor((P - lo) / vs).astype(int)
        wall[idx[:, 0], idx[:, 1], idx[:, 2]] = True
    for _ in range(k):
        wall = _dilate(wall)
    ext = np.zeros(n, bool)
    ext[0] = ext[-1] = True
    ext[:, 0] = ext[:, -1] = True
    ext[:, :, 0] = ext[:, :, -1] = True
    ext &= ~wall
    while True:
        grown = _dilate(ext) & ~wall
        if (grown == ext).all():
            break
        ext = grown
    for _ in range(k + 1):
        ext = _dilate(ext)
    fill = ~ext
    if not fill.any():
        return 0
    pad = np.pad(fill, 1)
    eye = np.eye(3, dtype=int)
    quads = []
    for ax in range(3):
        a1, a2 = [i for i in range(3) if i != ax]
        for sgn in (-1, 1):
            sl = [slice(1, -1)] * 3
            sl[ax] = slice(1 + sgn, pad.shape[ax] - 1 + sgn)
            cells = np.argwhere(fill & ~pad[tuple(sl)])
            o = cells + (eye[ax] if sgn > 0 else 0)
            q = np.stack([o, o + eye[a1], o + eye[a1] + eye[a2], o + eye[a2]], 1)
            quads.append(q[:, ::-1] if sgn < 0 else q)
    Q = np.concatenate(quads).reshape(-1, 3)
    corners, inv = np.unique(Q, axis=0, return_inverse=True)
    me = bpy.data.meshes.new("cavity_fill")
    me.from_pydata((lo + corners * vs).tolist(), [], inv.reshape(-1, 4).tolist())
    me.update()
    blocks = bpy.data.objects.new("cavity_fill", me)
    bpy.context.scene.collection.objects.link(blocks)
    only(obj, blocks, active=obj)
    bpy.ops.object.join()
    return int(fill.sum())


def close_surface(surf, vs, H):
    """Fill the cavity of a voxel surface (fill_cavity, reach FILL_CLOSE) and remesh it. When that leaves
    pieces apart (legs that go up a hem without touching it), close wider, reach FILL_CLOSE + 1 up to
    FILL_CLOSE_MAX, and keep the first reach that gives one piece and a solid (solid_ratio >= SOLID_MIN): the
    hem's opening closes round the legs and the space inside fills. If no reach does, the first fill stays.
    Returns (cells filled, reach kept, vertex counts of the pieces kept, specks dropped, their vertices,
    the wider tries)."""
    import bpy
    first = surf.data.copy()
    tries, firstfill = [], None
    for k in range(FILL_CLOSE, FILL_CLOSE_MAX + 1):
        if k > FILL_CLOSE:
            surf.data = first.copy()
        filled = fill_cavity(surf, vs, k)
        d2, v2 = 0, 0
        cnt, _ = pieces(surf.data)
        kept = sorted(cnt.tolist(), reverse=True)
        if filled:
            only(surf, active=surf)
            bpy.ops.object.voxel_remesh()
            d2, v2, kept = drop_specks(surf)
        if k == FILL_CLOSE:
            firstfill = (filled, k, kept, d2, v2, surf.data.copy())
            if len(kept) == 1:
                break
            tries.append({"close": k, "cells_filled": filled, "pieces_kept": kept, "solid": r4(solid_ratio(surf, H))})
            continue
        sr = solid_ratio(surf, H)
        tries.append({"close": k, "cells_filled": filled, "pieces_kept": kept, "solid": r4(sr)})
        if len(kept) == 1 and sr is not None and sr >= SOLID_MIN:
            return filled, k, kept, d2, v2, tries          # the specks of the fill kept, not the first one
    else:
        surf.data = firstfill[5]
    return firstfill[0], firstfill[1], firstfill[2], firstfill[3], firstfill[4], tries


def volume(me):
    import bmesh
    bm = bmesh.new()
    bm.from_mesh(me)
    v = bm.calc_volume(signed=True)
    bm.free()
    return v


def solid_ratio(obj, H):
    """game.solid: the enclosed volume over that of a SOLID_VOXEL x H remesh of the same mesh (which fills
    a thin hollow wall): about 1 for a solid, the wall's share of the volume for a hollow shell."""
    import bpy
    c = duplicate(obj, "solid_probe")
    c.data.remesh_voxel_size = SOLID_VOXEL * H
    only(c, active=c)
    bpy.ops.object.voxel_remesh()
    ref = volume(c.data)
    bpy.data.objects.remove(c, do_unlink=True)
    return volume(obj.data) / ref if ref > 0 else None


def _selected_faces(obj):
    import bmesh
    bm = bmesh.from_edit_mesh(obj.data)
    return sum(1 for f in bm.faces if f.select)


def non_manifold_edges(me):
    import bmesh
    bm = bmesh.new()
    bm.from_mesh(me)
    n = sum(1 for e in bm.edges if not e.is_manifold)
    bm.free()
    return n


def duplicate(obj, name):
    import bpy
    c = obj.copy()
    c.data = obj.data.copy()
    c.name = c.data.name = name
    bpy.context.scene.collection.objects.link(c)
    return c


def quadriflow(obj, target, symmetry, seed):
    """QuadriFlow to `target` triangles (quads count twice). Returns (ok, record)."""
    import bpy

    def decimate(o, ratio):
        only(o, active=o)
        m = o.modifiers.new("pre", "DECIMATE")
        m.ratio = ratio
        m.use_collapse_triangulate = True
        bpy.ops.object.modifier_apply(modifier=m.name)

    pre_ratio = min(1.0, PRE_DECIMATE * target / max(1, tri_count(obj.data)))
    if pre_ratio < 1.0:
        decimate(obj, pre_ratio)
    base = obj.data.copy()
    rec = {"tool": "quadriflow", "pre_tris": tri_count(base), "attempts": []}
    faces, best = max(1, target // 2), None
    for _ in range(QF_ATTEMPTS):
        obj.data = base.copy()
        only(obj, active=obj)
        res = bpy.ops.object.quadriflow_remesh(target_faces=int(faces), use_mesh_symmetry=symmetry,
                                               use_preserve_sharp=False, use_preserve_boundary=False,
                                               mode="FACES", seed=seed, smooth_normals=False)
        tris = tri_count(obj.data)
        done = res == {'FINISHED'} and tris < tri_count(base)
        rec["attempts"].append({"target_faces": int(faces), "input_tris": tri_count(base),
                                "result": sorted(res)[0], "tris": tris if done else None})
        if done and TRIS_FLOOR * target <= tris <= target:
            score = abs(tris - QF_AIM * target)
            if best is None or score < best[0]:
                best = (score, obj.data.copy(), tris)
            if tris >= 0.85 * target:
                break
        if not done:                    # cancelled: a coarser input surface
            obj.data = base
            decimate(obj, 0.6)
            base = obj.data.copy()
        else:
            faces = max(1, int(faces * QF_AIM * target / tris))
    if best is None:
        return False, rec
    obj.data = best[1]
    rec["tris"] = best[2]
    return True, rec


def autoremesher_exe(path):
    if path.endswith(".app") and os.path.isdir(path):
        found = glob.glob(os.path.join(path, "Contents", "MacOS", "*"))
        if found:
            return found[0]
    return path


def autoremesher(exe, obj, target, timeout, work):
    """AutoRemesher on an OBJ of obj. Returns (imported object or None, record)."""
    import bpy
    exe = autoremesher_exe(exe)
    src, dst, rpt = (os.path.join(work, n) for n in ("ar_in.obj", "ar_out.obj", "ar_report.txt"))
    only(obj, active=obj)
    bpy.ops.wm.obj_export(filepath=src, export_selected_objects=True, export_uv=False, export_normals=False,
                          export_materials=False, apply_modifiers=True)
    cmd = [exe, "--input", src, "--output", dst, "--report", rpt, "--target-quads", str(max(1, target // 2))]
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen")
    rec = {"tool": "autoremesher", "command": cmd}
    t0 = time.time()
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, env=env)
    except subprocess.TimeoutExpired:
        rec.update(seconds=round(time.time() - t0, 1), fallback=f"timeout after {timeout:g} s")
        return None, rec
    except OSError as exc:
        rec.update(seconds=0.0, fallback=f"could not start: {exc}")
        return None, rec
    rec["seconds"] = round(time.time() - t0, 1)
    if res.returncode != 0:
        tail = (res.stderr or res.stdout or "").strip().splitlines()[-1:] or [""]
        rec["fallback"] = f"exit {res.returncode}: {tail[0][:200]}"
        return None, rec
    if not os.path.isfile(dst) or os.path.getsize(dst) == 0:
        rec["fallback"] = "no output file"
        return None, rec
    if os.path.isfile(rpt):
        with open(rpt, encoding="utf-8", errors="replace") as handle:
            rec["report"] = handle.read()[:2000]
    before = set(bpy.data.objects)
    bpy.ops.wm.obj_import(filepath=dst)
    new = [o for o in bpy.data.objects if o not in before and o.type == 'MESH']
    if not new or not len(new[0].data.polygons):
        for o in new:
            bpy.data.objects.remove(o, do_unlink=True)
        rec["fallback"] = "an empty mesh"
        return None, rec
    out = new[0]
    for o in new[1:]:
        bpy.data.objects.remove(o, do_unlink=True)
    bake_world(out)
    rec["tris"] = tri_count(out.data)
    if rec["tris"] > target:
        rec["fallback"] = f"over the budget: {rec['tris']} triangles"
        bpy.data.objects.remove(out, do_unlink=True)
        return None, rec
    return out, rec


def outside_distance(Vr, game):
    """How far each point of Vr sits outside the game mesh's surface (0 where it is inside or on it)."""
    import bmesh
    from mathutils import Vector
    from mathutils.bvhtree import BVHTree
    np = _np()
    bm = bmesh.new()
    bm.from_mesh(game.data)
    bm.normal_update()
    bvh = BVHTree.FromBMesh(bm)
    d = np.zeros(len(Vr))
    for i, p in enumerate(Vr):
        p = Vector(p)
        loc, nor, _, dist = bvh.find_nearest(p)
        if loc is not None and (p - loc).dot(nor) > 0:
            d[i] = dist
    bm.free()
    return d


def restore_tips(game, surf, H, least):
    """Pull back the thin features the retopology rounded off. QuadriFlow spreads its vertices evenly, so a
    fingertip or a hair tip thinner than its edge length comes out short (the voxel surface still has it).
    Each spot of the voxel surface more than TIP_FLOOR x H outside the game mesh whose farthest vertex lies
    more than least x H out is a tip: the game vertex nearest that farthest vertex moves onto it, and the
    game vertices within TIP_REACH x the pull follow with a smooth falloff, then are projected back onto the
    voxel surface. A pull that turns a face past TIP_TURN, or leaves a face's centre further off the voxel
    surface than it was and than least x H (a face across the air between two strands, where no ray would
    find the showcase), is halved, twice, then refused; one longer than
    TIP_MAX_EDGE x the vertex's mean edge length is refused (a spike, not a tip: the budget cannot carry
    it). No vertex or face is added. Up to TIP_ROUNDS rounds; a vertex moves once per round."""
    import bmesh
    from mathutils import Vector
    from mathutils.bvhtree import BVHTree
    from mathutils.kdtree import KDTree
    np = _np()
    t0 = time.time()
    Vr = np.empty(len(surf.data.vertices) * 3)
    surf.data.vertices.foreach_get("co", Vr)
    Vr = Vr.reshape(-1, 3)
    E = np.empty(len(surf.data.edges) * 2, np.int64)
    surf.data.edges.foreach_get("vertices", E)
    bs = bmesh.new()
    bs.from_mesh(surf.data)
    bvh_s = BVHTree.FromBMesh(bs)

    def off_surface(f):
        loc = bvh_s.find_nearest(f.calc_center_median())[0]
        return 0.0 if loc is None else (loc - f.calc_center_median()).length

    rec = {"limit": r4(least), "floor": TIP_FLOOR, "rounds": 0, "pulled": 0, "halved": 0, "refused_turn": 0,
           "refused_spike": 0, "pull_edges_max": None}
    d = outside_distance(Vr, game)
    rec["outside_before"] = {f"{q:g}": int((d > q * H).sum()) for q in (TIP_FLOOR, least, 2 * least)}
    rec["farthest_before"] = r4(d.max() / H)
    ratios, refused = [], {}
    for _ in range(TIP_ROUNDS):
        tips = [t for t in lost_tips(d, E, TIP_FLOOR * H, least * H) if t[1] not in refused]
        if not tips:
            break
        rec["rounds"] += 1
        bm = bmesh.new()
        bm.from_mesh(game.data)
        bm.verts.ensure_lookup_table()
        bm.normal_update()
        kd = KDTree(len(bm.verts))
        for v in bm.verts:
            kd.insert(v.co, v.index)
        kd.balance()
        moved = set()
        for _dist, k, _size in tips:
            t = Vector(Vr[k])
            _, vi, _ = kd.find(t)
            if vi in moved:
                continue                        # its neighbourhood moved this round: measured again next round
            v = bm.verts[vi]
            pull = t - v.co
            edge = sum(e.calc_length() for e in v.link_edges) / max(1, len(v.link_edges))
            if edge <= 0 or pull.length > TIP_MAX_EDGE * edge:
                refused[k] = "spike"
                rec["refused_spike"] += 1
                continue
            reach = TIP_REACH * pull.length
            near = kd.find_range(v.co, reach)
            old = {j: bm.verts[j].co.copy() for _, j, _ in near}
            faces = {f for j in old for f in bm.verts[j].link_faces}
            n0 = {f: f.normal.copy() for f in faces}
            off0 = max(off_surface(f) for f in faces)
            for scale in (1.0, 0.5, 0.25):
                for _, j, dist in near:
                    w = 1.0 if j == vi else (1 - dist / reach) ** 2
                    p = old[j] + pull * (scale * w)
                    if j != vi:
                        loc = bvh_s.find_nearest(p)[0]
                        if loc is not None:
                            p = loc
                    bm.verts[j].co = p
                for f in faces:
                    f.normal_update()
                if all(f.normal.dot(n0[f]) > TIP_TURN for f in faces) and \
                        max(off_surface(f) for f in faces) <= max(off0, least * H):
                    rec["pulled"] += 1
                    rec["halved"] += scale < 1
                    ratios.append(scale * pull.length / edge)
                    moved.update(old)
                    break
                for j, c in old.items():
                    bm.verts[j].co = c
                for f in faces:
                    f.normal_update()
            else:
                refused[k] = "turn"
                rec["refused_turn"] += 1
        bm.to_mesh(game.data)
        bm.free()
        game.data.update()
        d = outside_distance(Vr, game)
    bs.free()
    rec["outside_after"] = {f"{q:g}": int((d > q * H).sum()) for q in (TIP_FLOOR, least, 2 * least)}
    rec["farthest_after"] = r4(d.max() / H)
    rec["pull_edges_max"] = r4(max(ratios)) if ratios else None
    rec["seconds"] = round(time.time() - t0, 1)
    return rec


def mesh_arrays(obj):
    """Vertices (world = local), triangles and per-corner UVs of a triangulated copy: (V, F, UVc, Fc)."""
    import bmesh
    np = _np()
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    bmesh.ops.triangulate(bm, faces=bm.faces[:])
    V = np.array([v.co[:] for v in bm.verts], float)
    F = np.array([[v.index for v in f.verts] for f in bm.faces], np.int64)
    uvl = bm.loops.layers.uv.active
    UVc = None
    if uvl is not None:
        UVc = np.array([[lp[uvl].uv[:] for lp in f.loops] for f in bm.faces], float)
    bm.free()
    return V, F, UVc


def image_pixels(img):
    np = _np()
    a = np.empty(img.size[0] * img.size[1] * 4, np.float32)
    img.pixels.foreach_get(a)
    return a.reshape(img.size[1], img.size[0], 4)


def bake(show, game, kind, img, margin, samples, **extra):
    import bpy
    scene = bpy.context.scene
    scene.cycles.samples = samples
    scene.render.bake.margin = margin
    nt = game.data.materials[0].node_tree
    node = nt.nodes.new("ShaderNodeTexImage")
    node.image = img
    nt.nodes.active = node
    only(show, game, active=game)
    t0 = time.time()
    res = bpy.ops.object.bake(type=kind, **extra)
    nt.nodes.remove(node)
    if res != {'FINISHED'}:
        raise RuntimeError(f"bake {kind} returned {res}")
    return time.time() - t0


def drop_object(obj):
    """Remove a mesh object and its mesh."""
    import bpy
    me = obj.data
    bpy.data.objects.remove(obj, do_unlink=True)
    bpy.data.meshes.remove(me)


def loop_tris(obj):
    """Blender's own triangulation (the one a bake uses): vertices, triangles, per-corner UVs and each
    triangle's polygon. (V, F, UVc, P)"""
    np = _np()
    me = obj.data
    me.calc_loop_triangles()
    n = len(me.loop_triangles)
    V = np.empty(len(me.vertices) * 3)
    me.vertices.foreach_get("co", V)
    F = np.empty(n * 3, np.int64)
    me.loop_triangles.foreach_get("vertices", F)
    L = np.empty(n * 3, np.int64)
    me.loop_triangles.foreach_get("loops", L)
    P = np.empty(n, np.int64)
    me.loop_triangles.foreach_get("polygon_index", P)
    UVc = None
    if me.uv_layers.active is not None:
        uv = np.empty(len(me.loops) * 2)
        me.uv_layers.active.data.foreach_get("uv", uv)
        UVc = uv.reshape(-1, 2)[L].reshape(-1, 3, 2)
    return V.reshape(-1, 3), F.reshape(-1, 3), UVc, P


def poly_arrays(me):
    """Polygon centres, unit normals and areas, and the pairs of polygons sharing an edge."""
    np = _np()
    n = len(me.polygons)
    C, N, A = np.empty(n * 3), np.empty(n * 3), np.empty(n)
    me.polygons.foreach_get("center", C)
    me.polygons.foreach_get("normal", N)
    me.polygons.foreach_get("area", A)
    owner = {}
    pairs = []
    for p in me.polygons:
        for ek in p.edge_keys:
            o = owner.setdefault(ek, p.index)
            if o != p.index:
                pairs.append((o, p.index))
    return C.reshape(-1, 3), N.reshape(-1, 3), A, np.array(pairs, np.int64).reshape(-1, 2)


def aim_plan(show, game, extrude, aim, reach):
    """Bake pass 2's rays, per polygon of the game mesh. A polygon whose centre lies farther than aim from
    the showcase (a floor the fill closed across a hem, whose normal rays run up the leg opening) is aimed;
    aimed polygons sharing edges form a patch, and the whole patch aims one way: out from its centre through
    each face, flattened onto it, at the outer wall the floor closes (the garment), when that ray meets a
    front face of the showcase within reach; else at the nearest showcase point (per face, as before). The
    cage backs off half the centre's distance to the showcase at most, so the first hit is never behind it.
    The hem ring of a patch: the polygons not aimed that share an edge with it, on its outer side. Returns
    a dict of per-polygon arrays (aimed, dir, back, patch) and the ring polygons of each patch."""
    import bpy
    from mathutils import Vector
    from mathutils.bvhtree import BVHTree
    np = _np()
    bvh = BVHTree.FromObject(show, bpy.context.evaluated_depsgraph_get())
    C, N, _, pairs = poly_arrays(game.data)
    n = len(C)
    dist, near = np.full(n, np.inf), np.zeros((n, 3))
    for i in range(n):
        q, _, _, d = bvh.find_nearest(Vector(C[i]))
        if q is not None:
            dist[i], near[i] = d, q[:]
    aimed = np.isfinite(dist) & (dist > aim)
    dirs, back = np.zeros((n, 3)), np.zeros(n)
    patch = np.full(n, -1, np.int64)
    outer = np.zeros(n, bool)
    rings = []
    idx = np.nonzero(aimed)[0]
    if len(idx):
        local = {int(p): k for k, p in enumerate(idx)}
        sub = [(local[a], local[b]) for a, b in pairs if a in local and b in local]
        lab = face_patches(len(idx), sub)
        patch[idx] = lab
        for k in range(int(lab.max()) + 1):
            members = idx[lab == k]
            od = outward_dirs(C, N, members)
            for f, d in zip(members, od):
                if np.isfinite(d).all():
                    hit = bvh.ray_cast(Vector(C[f]), Vector(d), reach)
                    if hit[0] is not None and hit[1].dot(Vector(d)) < 0:
                        dirs[f], outer[f] = d, True
                        continue
                dirs[f] = (near[f] - C[f]) / dist[f]
            c0 = C[members].mean(0)
            nb = np.unique(np.r_[pairs[np.isin(pairs[:, 0], members) & ~aimed[pairs[:, 1]], 1],
                                 pairs[np.isin(pairs[:, 1], members) & ~aimed[pairs[:, 0]], 0]])
            if len(nb):
                rad = np.linalg.norm(C[nb] - c0, axis=1)
                nb = nb[rad >= np.linalg.norm(C[members] - c0, axis=1).mean()]
            rings.append(nb)
        back[idx] = np.minimum(extrude, dist[idx] / 2)
    return {"aimed": aimed, "dir": dirs, "back": back, "patch": patch, "outer": outer, "rings": rings,
            "centre": C, "normal": N}


def aimed_cage(part, plan, normals, extrude):
    """Bake pass 2's cage for `part` (a copy of the game mesh holding some of its polygons, with the
    attributes gm_pid and gm_vid naming the game mesh's polygon and vertex): each face on its own corners,
    moved extrude out along the game mesh's vertex normals (pass 1's rays), or, for an aimed polygon, moved
    back along its planned ray, so all its rays run parallel (per vertex, two corners aiming at opposite
    walls would leave the rays between them running up the opening again). (cage, faces aimed)."""
    import bpy
    np = _np()
    me = part.data
    V = np.empty(len(me.vertices) * 3)
    me.vertices.foreach_get("co", V)
    V = V.reshape(-1, 3)
    pid = np.empty(len(me.polygons), np.int64)
    me.attributes["gm_pid"].data.foreach_get("value", pid)
    vid = np.empty(len(me.vertices), np.int64)
    me.attributes["gm_vid"].data.foreach_get("value", vid)
    verts, faces, aimed = [], [], 0
    for p in me.polygons:
        idx = list(p.vertices)
        g = pid[p.index]
        if plan["aimed"][g]:
            pts = V[idx] - plan["dir"][g] * plan["back"][g]
            aimed += 1
        else:
            pts = V[idx] + normals[vid[idx]] * extrude
        faces.append(list(range(len(verts), len(verts) + len(idx))))
        verts.extend(pts.tolist())
    cm = bpy.data.meshes.new(f"{part.name}_cage")
    cm.from_pydata(verts, [], faces)
    cage = bpy.data.objects.new(f"{part.name}_cage", cm)
    bpy.context.scene.collection.objects.link(cage)
    return cage, aimed


def part_copy(game, keep_polys, name):
    """A copy of the game mesh holding only keep_polys, each polygon and vertex naming its original
    (attributes gm_pid, gm_vid): bake pass 2 runs on the UV islands that missed only."""
    import bmesh
    np = _np()
    c = duplicate(game, name)
    me = c.data
    for key, dom, n in (("gm_pid", 'FACE', len(me.polygons)), ("gm_vid", 'POINT', len(me.vertices))):
        if key in me.attributes:
            me.attributes.remove(me.attributes[key])
        me.attributes.new(key, 'INT', dom).data.foreach_set("value", np.arange(n))
    keep = np.zeros(len(me.polygons), bool)
    keep[np.asarray(keep_polys, np.int64)] = True
    bm = bmesh.new()
    bm.from_mesh(me)
    bm.faces.ensure_lookup_table()
    bmesh.ops.delete(bm, geom=[f for f in bm.faces if not keep[f.index]], context='FACES')
    bm.to_mesh(me)
    bm.free()
    me.update()
    return c


def miss_causes(show, plan, polymap, points, missed, edge, extrude, reach, normals=None):
    """Why each texel neither bake pass reached stayed empty, by the ray Blender cast for it (the planned
    one for an aimed polygon, else along minus the interpolated vertex normal, `normals` (h, w, 3), from
    extrude out; the face normal without it): `edge` (within 2 texels of an island's
    border, where Blender's and this raster's coverage differ), `no_face`, `no_hit`, `beyond` (the first hit
    past reach from the ray's start), `back_face` (the first hit faces away), `hit` (a front face within
    reach: not explained by the ray)."""
    import bpy
    from mathutils import Vector
    from mathutils.bvhtree import BVHTree
    np = _np()
    bvh = BVHTree.FromObject(show, bpy.context.evaluated_depsgraph_get())
    out = {k: 0 for k in ("edge", "no_face", "no_hit", "beyond", "back_face", "hit")}
    ys, xs = np.nonzero(missed)
    for y, x in zip(ys, xs):
        if edge[y, x]:
            out["edge"] += 1
            continue
        f = polymap[y, x]
        if f < 0:
            out["no_face"] += 1
            continue
        p = points[y, x]
        if plan is not None and plan["aimed"][f]:
            d = plan["dir"][f]
            o = p - d * plan["back"][f]
        else:
            d = -(normals[y, x] if normals is not None else plan["normal"][f])
            o = p - d * extrude
        hit = bvh.ray_cast(Vector(o), Vector(d))
        if hit[0] is None:
            out["no_hit"] += 1
        elif hit[3] > reach:
            out["beyond"] += 1
        elif hit[1].dot(Vector(d)) > 0:
            out["back_face"] += 1
        else:
            out["hit"] += 1
    return out


def outer_share(game, H):
    """game.outer_share (report only): the share of the game mesh's surface area whose outward ray (from
    just off each face's centre, along its normal) meets the mesh again within OUTER_PROBE x H: what the
    budget spends where nobody sees it is 1 minus this."""
    import bmesh
    from mathutils import Vector
    from mathutils.bvhtree import BVHTree
    np = _np()
    bm = bmesh.new()
    bm.from_mesh(game.data)
    bvh = BVHTree.FromBMesh(bm)
    bm.free()
    C, N, A, _ = poly_arrays(game.data)
    out = np.ones(len(C), bool)
    for i in range(len(C)):
        o, d, left = Vector(C[i]), Vector(N[i]), OUTER_PROBE * H
        for _ in range(4):                  # a quad that is not flat can stand over its own centre: go on past it
            hit = bvh.ray_cast(o + d * 1e-6 * H, d, left)
            if hit[0] is None:
                break
            if hit[2] != i:
                out[i] = False
                break
            left -= (hit[0] - o).length
            o = hit[0]
    return float(A[out].sum() / A.sum()) if A.sum() > 0 else None


class NoMetal:
    """Cycles' Diffuse colour pass is base colour x (1 - metallic): a metal button bakes black. Inside this
    block every Principled BSDF of obj reads metallic 0 (links cut, values kept and put back)."""

    def __init__(self, obj):
        self.obj, self.saved = obj, []

    def __enter__(self):
        for mat in {m for m in self.obj.data.materials if m is not None and m.use_nodes}:
            nt = mat.node_tree
            for n in nt.nodes:
                if n.type == 'BSDF_PRINCIPLED':
                    sock = n.inputs["Metallic"]
                    links = [(lk.from_socket, sock) for lk in sock.links]
                    for lk in list(sock.links):
                        nt.links.remove(lk)
                    self.saved.append((nt, sock, sock.default_value, links))
                    sock.default_value = 0.0
        return self

    def __exit__(self, *exc):
        for nt, sock, value, links in self.saved:
            sock.default_value = value
            for a, b in links:
                nt.links.new(a, b)
        return False


class MetalEmit:
    """Cycles has no metallic bake: inside this block every material of obj with a Principled BSDF emits
    its metallic value (the link into Metallic, else its value) and an EMIT bake reads it."""

    def __init__(self, obj):
        self.obj, self.saved = obj, []

    def __enter__(self):
        for mat in {m for m in self.obj.data.materials if m is not None and m.use_nodes}:
            nt = mat.node_tree
            bsdf = next((n for n in nt.nodes if n.type == 'BSDF_PRINCIPLED'), None)
            outp = next((n for n in nt.nodes if n.type == 'OUTPUT_MATERIAL' and n.is_active_output), None) or \
                next((n for n in nt.nodes if n.type == 'OUTPUT_MATERIAL'), None)
            if bsdf is None or outp is None:
                continue
            em = nt.nodes.new("ShaderNodeEmission")
            em.inputs["Strength"].default_value = 1.0
            sock = bsdf.inputs["Metallic"]
            if sock.links:
                nt.links.new(sock.links[0].from_socket, em.inputs["Color"])
            else:
                v = float(sock.default_value)
                em.inputs["Color"].default_value = (v, v, v, 1.0)
            surf = outp.inputs["Surface"]
            old = surf.links[0].from_socket if surf.links else None
            nt.links.new(em.outputs["Emission"], surf)
            self.saved.append((nt, em, surf, old))
        return self

    def __exit__(self, *exc):
        for nt, em, surf, old in self.saved:
            nt.nodes.remove(em)
            if old is not None:
                nt.links.new(old, surf)
        return False


def rough_metal_linked(obj):
    """Whether the showcase's roughness or metallic comes from a map (then both are baked)."""
    for mat in obj.data.materials:
        if mat is None or not mat.use_nodes:
            continue
        for n in mat.node_tree.nodes:
            if n.type == 'BSDF_PRINCIPLED' and (n.inputs["Roughness"].links or n.inputs["Metallic"].links):
                return True
    return False


def base_colour_node(obj):
    """The image node feeding the Principled BSDF's Base Color, else the first image node."""
    for mat in obj.data.materials:
        if mat is None or not mat.use_nodes:
            continue
        nt = mat.node_tree
        for n in nt.nodes:
            if n.type == 'BSDF_PRINCIPLED' and n.inputs["Base Color"].links:
                src = n.inputs["Base Color"].links[0].from_node
                if src.type == 'TEX_IMAGE':
                    return mat, src
        for n in nt.nodes:
            if n.type == 'TEX_IMAGE':
                return mat, n
    return None, None


def game_material(name, bc, nm, ao, rough=None, metal=None):
    import bpy
    import ship_merge
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf = next(n for n in nt.nodes if n.type == 'BSDF_PRINCIPLED')
    t = nt.nodes.new("ShaderNodeTexImage")
    t.image = bc
    nt.links.new(t.outputs["Color"], bsdf.inputs["Base Color"])
    t2 = nt.nodes.new("ShaderNodeTexImage")
    t2.image = nm
    nmap = nt.nodes.new("ShaderNodeNormalMap")
    nt.links.new(t2.outputs["Color"], nmap.inputs["Color"])
    nt.links.new(nmap.outputs["Normal"], bsdf.inputs["Normal"])
    t3 = nt.nodes.new("ShaderNodeTexImage")
    t3.image = ao
    sep = nt.nodes.new("ShaderNodeSeparateColor")
    nt.links.new(t3.outputs["Color"], sep.inputs["Color"])
    grp = nt.nodes.new("ShaderNodeGroup")
    grp.node_tree = ship_merge.gltf_output_group()
    nt.links.new(sep.outputs["Red"], grp.inputs["Occlusion"])
    bsdf.inputs["Roughness"].default_value = 0.7
    for img, sock, ch in ((rough, "Roughness", "Green"), (metal, "Metallic", "Blue")):
        if img is None:
            continue
        tn = nt.nodes.new("ShaderNodeTexImage")       # one channel each: the glTF exporter packs them
        tn.image = img
        sp = nt.nodes.new("ShaderNodeSeparateColor")
        nt.links.new(tn.outputs["Color"], sp.inputs["Color"])
        nt.links.new(sp.outputs[ch], bsdf.inputs[sock])
    nt.nodes.active = t
    return mat


class Views:
    """Orthographic cameras round the showcase: azimuth 0 is the front (the character faces -Y)."""

    def __init__(self, show, px):
        import bpy
        from mathutils import Vector
        np = _np()
        V, _, _ = mesh_arrays(show)
        lo, hi = V.min(0), V.max(0)
        self.centre = Vector(((lo + hi) / 2).tolist())
        self.height = float(hi[2] - lo[2])
        reach = float(np.sqrt(((V[:, :2] - (lo[:2] + hi[:2]) / 2) ** 2).sum(1)).max())
        self.scale = 1.08 * max(self.height, 2 * reach)
        self.px, self.shot = px, 0
        scene = bpy.context.scene
        scene.render.engine = 'BLENDER_WORKBENCH'
        scene.render.resolution_x = scene.render.resolution_y = px
        scene.render.resolution_percentage = 100
        scene.render.film_transparent = True
        scene.render.image_settings.file_format = 'PNG'
        scene.render.image_settings.color_mode = 'RGBA'
        scene.view_settings.view_transform = 'Standard'
        scene.display.shading.show_backface_culling = False
        cd = bpy.data.cameras.new("GameMeshCam")
        cd.type = 'ORTHO'
        cd.ortho_scale = self.scale
        cd.clip_end = 20 * self.scale
        self.cam = bpy.data.objects.new("GameMeshCam", cd)
        scene.collection.objects.link(self.cam)
        scene.camera = self.cam
        self.tmp = tempfile.mkdtemp(prefix="game_mesh_")

    def shoot(self, objs, az, mode, focus=None):
        """RGBA frame (h, w, 4), top row first, of objs alone: mode 'texture' (flat, unshaded), 'clay', or
        'wire' (each object's own colour, lit: a black wire copy over the clay). focus (centre, ortho side)
        frames a close-up at CROP_PX."""
        import bpy
        from mathutils import Matrix, Vector
        scene = bpy.context.scene
        objs = list(objs)
        for o in scene.objects:
            if o.type == 'MESH':
                o.hide_render = o not in objs
        sh = scene.display.shading
        if mode == "texture":
            sh.light, sh.color_type = 'FLAT', 'TEXTURE'
        elif mode == "wire":
            sh.light, sh.color_type = 'STUDIO', 'OBJECT'
        else:
            sh.light, sh.color_type = 'STUDIO', 'SINGLE'
            sh.single_color = (0.8, 0.8, 0.78)
        centre, side, px = (self.centre, self.scale, self.px) if focus is None else \
            (Vector(focus[0]), focus[1], CROP_PX)
        self.cam.data.ortho_scale = side
        scene.render.resolution_x = scene.render.resolution_y = px
        a = math.radians(az)
        d = Vector((math.sin(a), math.cos(a), 0.0))      # the way the camera looks
        z = -d
        x = Vector((0, 0, 1)).cross(z).normalized()
        y = z.cross(x)
        self.cam.matrix_world = Matrix(((x[0], y[0], z[0], 0), (x[1], y[1], z[1], 0), (x[2], y[2], z[2], 0),
                                        (0, 0, 0, 1)))
        self.cam.location = centre - d * 5 * self.scale
        self.shot += 1
        path = os.path.join(self.tmp, f"v{self.shot}.png")
        scene.render.filepath = path
        bpy.ops.render.render(write_still=True)
        img = bpy.data.images.load(path)
        out = image_pixels(img)[::-1].copy()
        bpy.data.images.remove(img)
        return out

    def close(self):
        import bpy
        bpy.data.objects.remove(self.cam, do_unlink=True)
        shutil.rmtree(self.tmp, ignore_errors=True)


def wire_copy(obj, name):
    """A black wireframe copy of obj (a Wireframe modifier, lines WIRE_EDGE x its mean edge length, offset
    outward) for the wire pictures; obj itself turns clay grey for them (Workbench, colour by object)."""
    np = _np()
    V, F, _ = mesh_arrays(obj)
    T = V[F]
    edge = float(np.linalg.norm(T - np.roll(T, 1, axis=1), axis=2).mean())
    c = obj.copy()
    c.data = obj.data
    c.name = name
    import bpy
    bpy.context.scene.collection.objects.link(c)
    m = c.modifiers.new("wire", "WIREFRAME")
    m.thickness = WIRE_EDGE * edge
    m.offset = 1.0
    m.use_even_offset = True
    m.use_replace = True
    c.color = (0.02, 0.02, 0.02, 1.0)
    obj.color = (0.8, 0.8, 0.78, 1.0)
    return c


def save_sheet(rows, path):
    import bpy
    np = _np()
    h, w = rows[0][0].shape[:2]
    gap = 6
    H = len(rows) * h + (len(rows) - 1) * gap
    W = len(rows[0]) * w + (len(rows[0]) - 1) * gap
    sheet = np.ones((H, W, 4), np.float32)
    for r, line in enumerate(rows):
        for k, a in enumerate(line):
            al = a[..., 3:4]
            sheet[r * (h + gap): r * (h + gap) + h, k * (w + gap): k * (w + gap) + w, :3] = a[..., :3] * al + (1 - al)
    img = bpy.data.images.new(os.path.basename(path), W, H, alpha=False)
    img.pixels.foreach_set(sheet[::-1].reshape(-1))
    img.filepath_raw = path
    img.file_format = 'PNG'
    img.save()
    bpy.data.images.remove(img)


DETAIL = (("head", "showcase | game"), ("hands", "showcase | game"), ("wire_joints", "showcase | game"),
          ("bake_miss", "grey 1st, blue 2nd pass, red miss"))


def prereview_spec(name, details=None):
    """The S5 pre-review spec written beside the outputs (contact_sheet's sheets spec, paths relative to the
    output folder, no schema stamp) with the stage, subject and report prereview.py reads: sheet `views`
    (front, three_quarter, side, back: rows textured, clay, wire; showcase | game) and sheet `detail` (the
    close-ups this run could frame, and bake_miss)."""
    views = [{"image": f"views/{label}.png", "label": label, "note": "showcase | game"} for _, label in VIEW_LABELS]
    have = set(details) if details is not None else {k for k, _ in DETAIL}
    detail = [{"image": f"{name}_bake_miss.png" if k == "bake_miss" else f"detail/{k}.png", "label": k, "note": note}
              for k, note in DETAIL if k in have or k == "bake_miss"]
    return {"title": f"{name} S5: showcase | game", "stage": "S5", "subject": f"{name}_game.glb",
            "require": ["game_mesh.json"],
            "sheets": [{"name": "views", "cols": 4, "cell": [512, 768], "items": views},
                       {"name": "detail", "cols": 4, "cell": [512, 768], "items": detail}]}


def run_mesh_check(glb, body, out_json):
    if not os.path.isfile(MESH_CHECK):
        return None, f"mesh_check.py not found at {MESH_CHECK} (install character-autorig beside this skill)"
    if os.path.exists(out_json):           # a report left by an earlier run must never be read as this one
        os.remove(out_json)
    cmd = [sys.executable, "-I", MESH_CHECK, glb, "--body", body, "--out", out_json]
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=1800)
    except subprocess.TimeoutExpired:
        return None, "mesh_check.py timed out after 1800 s"
    why = f"mesh_check.py exit {res.returncode}: {(res.stderr or '').strip()[-300:]}"
    if res.returncode not in (0, 2):       # 1 is usage or refused input: nothing was measured
        return None, why
    try:
        with open(out_json, encoding="utf-8") as handle:
            doc = json.load(handle)
    except (OSError, ValueError):
        try:
            doc = json.loads(res.stdout)
        except ValueError:
            return None, why
    if not isinstance(doc, dict) or bool(doc.get("pass")) != (res.returncode == 0):
        return None, f"mesh_check.py's report and its exit code disagree ({why})"
    return doc, None


def ring_colours(first, sel, hit1, polymap, points, plan):
    """The colour of the hem ring beside each texel of sel (an aimed polygon's): the pass-1 colour of each
    ring polygon of its patch, inverse-distance weighted from the polygon's centre to the texel's point.
    ((k, 3) in the order of np.nonzero(sel), nan where the patch has no ring pass 1 hit)."""
    np = _np()
    out = np.full((int(sel.sum()), 3), np.nan)
    if not len(out):
        return out
    sp = plan["patch"][np.maximum(polymap, 0)][sel]
    P = points(sel)
    for k, ring in enumerate(plan["rings"]):
        m = sp == k
        if not m.any() or not len(ring):
            continue
        rm = hit1 & np.isin(polymap, ring)
        if not rm.any():
            continue
        u, inv = np.unique(polymap[rm], return_inverse=True)
        cnt = np.bincount(inv)
        col = np.stack([np.bincount(inv, first[rm][:, c]) / cnt for c in range(3)], 1)
        out[m] = idw(P[m], plan["centre"][u], col)
    return out


def blend_ring(merged, first, take, hit1, polymap, points, plan):
    """Texels pass 2 wrote on a hem floor mixed toward the colour of the hem ring beside their patch
    (ring_colours, ring_blend), so a floor reads as the garment it closes and its faces do not change colour
    at their edges. (pixels, record: recovered_ring_de before (_pass2) and after the blend, the texels
    blended)."""
    np = _np()
    out = merged.copy()
    sel = take & (polymap >= 0) & plan["aimed"][np.maximum(polymap, 0)]
    rec = {"ring_de_limit": RING_DE, "ring_texels": 0, "recovered_ring_de_pass2": None, "recovered_ring_de": None}
    if not sel.any():
        return out, rec
    ring = ring_colours(first, sel, hit1, polymap, points, plan)
    okr = np.isfinite(ring).all(1)
    rows = out[sel]
    before = rows[:, :3].copy()
    after = before.copy()
    after[okr] = ring_blend(before[okr], ring[okr])
    rows[:, :3] = after
    out[sel] = rows
    if okr.any():
        rec["ring_texels"] = int(okr.sum())
        rec["recovered_ring_de_pass2"] = r4(delta_e(before[okr], ring[okr]).mean())
        rec["recovered_ring_de"] = r4(delta_e(after[okr], ring[okr]).mean())
    return out, rec


def hand_frame(V, hand, H):
    """A hand close-up's centre: the middle of the front-view box (x, z) of the showcase points within the
    crop's half side (1.3 x HAND_R x H) of the hand landmark, at their mean depth. The landmark leans to the
    fingertips (it is the mean round the farthest point sideways), so a crop round it leaves the wrist out and
    empty space past the tips."""
    np = _np()
    V, h = np.asarray(V, float), np.asarray(hand, float)
    near = V[np.linalg.norm(V - h, axis=1) < 1.3 * HAND_R * H]
    if not len(near):
        return h.tolist()
    lo, hi = near.min(0), near.max(0)
    return [float((lo[0] + hi[0]) / 2), float(near[:, 1].mean()), float((lo[2] + hi[2]) / 2)]


def close_ups(views, show, game, sw, gw, lm, H, folder, V=None):
    """The detail pictures for the pre-review, each showcase | game from the front: head (textured, clay,
    wire), hands (each hand textured and wire), wire_joints (an elbow and a knee). Returns ({label: path},
    {head, hands: silhouette IoU of each crop})."""
    np = _np()
    os.makedirs(folder, exist_ok=True)
    pngs, ious = {}, {}

    def pair(mode, focus):
        objs = ([show], [game]) if mode != "wire" else ([show, sw], [game, gw])
        return [views.shoot(objs[0], 0, mode, focus), views.shoot(objs[1], 0, mode, focus)]

    def crop_iou(frames):
        return r4(iou(frames[0][..., 3] > 0.5, frames[1][..., 3] > 0.5))

    head = (lm["head"], 1.35 * lm["head_size"])
    rows = [pair("texture", head), pair("clay", head), pair("wire", head)]
    ious["head"] = crop_iou(rows[0])
    pngs["head"] = os.path.join(folder, "head.png")
    save_sheet(rows, pngs["head"])
    hands = [h for h in lm["hands"] if h is not None]
    if hands:
        rows, ious["hands"] = [], []
        for h in hands:
            focus = (hand_frame(V, h, H) if V is not None else h, 2.6 * HAND_R * H)
            t = pair("texture", focus)
            ious["hands"].append(crop_iou(t))
            rows += [t, pair("wire", focus)]
        pngs["hands"] = os.path.join(folder, "hands.png")
        save_sheet(rows, pngs["hands"])
    joints = [p for p in (next((e for e in lm["elbows"] if e is not None), None),
                          next((k for k in lm["knees"] if k is not None), None)) if p is not None]
    if joints:
        pngs["wire_joints"] = os.path.join(folder, "wire_joints.png")
        save_sheet([pair("wire", (p, 0.2 * H)) for p in joints], pngs["wire_joints"])
    return pngs, ious


SHELL_STRIP = os.path.join(HERE, "shell_strip.py")


def run_strip(showcase, out, name):
    """--strip: shell_strip.py --manifold on the showcase GLB, run by the host's python3 (it needs Pillow and
    scipy, which Blender's Python lacks). (stripped GLB or None, its report)."""
    py = os.environ.get("GAME_MESH_PYTHON") or shutil.which("python3") or shutil.which("python")
    dst, rpt = os.path.join(out, f"{name}_stripped.glb"), os.path.join(out, f"{name}.strip.json")
    for p_ in (dst, rpt):
        if os.path.exists(p_):
            os.remove(p_)
    if not py:
        return None, {"error": "no python3 on PATH for shell_strip.py (set GAME_MESH_PYTHON)"}
    res = subprocess.run([py, SHELL_STRIP, showcase, "--out", dst, "--report", rpt, "--manifold"],
                         capture_output=True, text=True, timeout=3600)
    try:
        with open(rpt, encoding="utf-8") as handle:
            doc = json.load(handle)
    except (OSError, ValueError):
        return None, {"error": f"shell_strip.py exit {res.returncode}: {(res.stderr or '').strip()[-300:]}"}
    rec = {"exit": res.returncode, "pass": doc.get("pass"), "report": rpt,
           "gates": {g["name"]: g.get("value") for g in doc.get("gates", [])},
           "manifold": doc.get("manifold")}
    return (dst if os.path.isfile(dst) else None), rec


def load_extra(path):
    """A GLB's meshes joined into one object in the open scene, world transforms applied."""
    import bpy
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=path)
    new = [o for o in bpy.data.objects if o not in before]
    meshes = [o for o in new if o.type == 'MESH']
    for o in meshes:
        if o.data.users > 1:
            o.data = o.data.copy()
        bake_world(o)
    for o in new:
        if o not in meshes:
            bpy.data.objects.remove(o, do_unlink=True)
    if len(meshes) > 1:
        only(*meshes, active=meshes[0])
        bpy.ops.object.join()
    return meshes[0]


def region_list(lm, H, hand_density, hair_density):
    """The region budget: (centre, radius, scale, kind) for each hand found (HAND_R x H round it) and the
    hair (the top HAIR_FRAC of the height, round its centre), scale the square root of the area density."""
    regions = []
    if hand_density > 1:
        regions += [(h, HAND_R * H, math.sqrt(hand_density), "hand") for h in lm["hands"] if h is not None]
    if hair_density > 1 and lm.get("hair_radius"):
        regions.append((lm["hair"], lm["hair_radius"], math.sqrt(hair_density), "hair"))
    return regions


def unwarp(game, Vw, V, F):
    """Carry each retopology vertex from the grown surface back: its nearest point there, as a point of a
    triangle (barycentric), is the same point of the same triangle of the surface."""
    from mathutils import Vector
    from mathutils.bvhtree import BVHTree
    np = _np()
    bvh = BVHTree.FromPolygons(Vw.tolist(), F.tolist())
    me = game.data
    G = np.empty(len(me.vertices) * 3)
    me.vertices.foreach_get("co", G)
    G = G.reshape(-1, 3)
    out = G.copy()
    for i, p in enumerate(G):
        loc, _, fi, _ = bvh.find_nearest(Vector(p))
        if loc is None:
            continue
        a, b, c = Vw[F[fi]]
        v0, v1, v2 = b - a, c - a, np.array(loc[:]) - a
        d00, d01, d11, d20, d21 = v0 @ v0, v0 @ v1, v1 @ v1, v2 @ v0, v2 @ v1
        den = d00 * d11 - d01 * d01
        if abs(den) < 1e-30:
            out[i] = V[F[fi]].mean(0)
            continue
        w1 = (d11 * d20 - d01 * d21) / den
        w2 = (d00 * d21 - d01 * d20) / den
        out[i] = (1 - w1 - w2) * V[F[fi][0]] + w1 * V[F[fi][1]] + w2 * V[F[fi][2]]
    me.vertices.foreach_set("co", out.reshape(-1))
    me.update()


def region_record(lm, game, H, hand_density, hair_density):
    """Each region (grown or not) and the game faces whose centres lie in it."""
    np = _np()
    rec = {"hand_density": hand_density, "hair_density": hair_density, "regions": []}
    C = None
    if game is not None:
        C, _, _, _ = poly_arrays(game.data)
    for c, r, sc, kind in region_list(lm, H, max(hand_density, 1.01), max(hair_density, 1.01)):
        sc = math.sqrt(hand_density if kind == "hand" else hair_density)
        e = {"kind": kind, "centre": [r4(x) for x in c], "radius": r4(r / H), "scale": r4(sc)}
        if C is not None:
            e["faces"] = int((np.linalg.norm(C - np.asarray(c), axis=1) < r).sum())
        rec["regions"].append(e)
    return rec


def run(a, stop_after_retopo=False):
    """The route. Returns (exit code, gate/1 report)."""
    import bpy
    np = _np()
    t_all = time.time()
    secs = {}
    name = a.name or os.path.splitext(os.path.basename(a.showcase))[0]
    out = os.path.abspath(a.out)
    os.makedirs(os.path.join(out, "textures"), exist_ok=True)
    T = int(a.target_tris)

    t0 = time.time()
    show = load_showcase(os.path.abspath(a.showcase), a.object)
    Vs, Fs, _ = mesh_arrays(show)
    H = float(Vs[:, 2].max() - Vs[:, 2].min())
    ext_show = Vs.max(0) - Vs.min(0)
    secs["load"] = round(time.time() - t0, 1)
    info = {"name": name, "showcase": os.path.abspath(a.showcase), "height": r4(H), "target_tris": T,
            "tex_px": a.tex_px, "showcase_tris": int(len(Fs)), "blender": bpy.app.version_string}

    # 1 one closed surface (of the stripped mesh, with --strip)
    t0 = time.time()
    source = show
    if a.strip:
        stripped, info["strip"] = run_strip(os.path.abspath(a.showcase), out, name)
        if stripped is None:
            return 2, report_doc([gate("game.tris", None, [int(TRIS_FLOOR * T), T], "range",
                                       why="--strip: shell_strip.py wrote no mesh (strip)")], **info, seconds=secs)
        source = load_extra(stripped)
    surf = duplicate(source, f"{name}_surface")
    if source is not show:
        drop_object(source)
    surf.data.materials.clear()
    surf.data.remesh_voxel_size = a.voxel * H
    only(surf, active=surf)
    bpy.ops.object.voxel_remesh()
    dropped, dropped_v, kept = drop_specks(surf)
    filled, k, kept, d2, v2, closes = close_surface(surf, a.voxel * H, H)
    dropped, dropped_v = dropped + d2, dropped_v + v2
    info["voxel"] = {"cells_filled": filled, "size": r4(a.voxel * H), "tris": tri_count(surf.data),
                     "close": k, "pieces_dropped": dropped,
                     "vertices_dropped": dropped_v, "pieces_kept": kept,
                     "non_manifold_edges": non_manifold_edges(surf.data)}
    if closes:
        info["voxel"]["close_tries"] = closes
    secs["voxel"] = round(time.time() - t0, 1)

    # 2 retopology (on the surface grown at the hands and the head: the region budget)
    t0 = time.time()
    Vsf, Fsf, _ = mesh_arrays(surf)
    lm = landmarks(Vsf, H, a.body)
    regions = region_list(lm, H, a.hand_density, a.hair_density)
    src = surf
    if regions:
        src = duplicate(surf, f"{name}_grown")
        Vw = warp(Vsf, regions)
        src.data.vertices.foreach_set("co", Vw.reshape(-1))
        src.data.update()
    game, retopo = None, {}
    if a.autoremesher:
        work = tempfile.mkdtemp(prefix="game_mesh_ar_")
        try:
            game, retopo = autoremesher(a.autoremesher, src, T, a.timeout, work)
        finally:
            shutil.rmtree(work, ignore_errors=True)
    if game is None:
        game = duplicate(src, f"{name}_game")
        ok, rec = quadriflow(game, T, a.symmetry, a.seed)
        if retopo:
            rec["autoremesher"] = retopo
            rec["fallback"] = retopo.get("fallback")
        retopo = rec
        if not ok:
            bpy.data.objects.remove(game, do_unlink=True)
            game = None
    else:
        game.name = game.data.name = f"{name}_game"
    if regions:
        if game is not None:
            unwarp(game, Vw, Vsf, Fsf)
        bpy.data.objects.remove(src, do_unlink=True)
    info["regions"] = region_record(lm, game, H, a.hand_density, a.hair_density)
    secs["retopo"] = round(time.time() - t0, 1)
    info["retopo"] = retopo
    gates = []
    if game is None:
        bpy.data.objects.remove(surf, do_unlink=True)
        gates.append(gate("game.tris", None, [int(TRIS_FLOOR * T), T], "range",
                          why="the retopology gave no mesh inside the budget (retopo.attempts)"))
        return 2, report_doc(gates, **info, seconds=secs)
    if a.tips > 0 and not stop_after_retopo:
        info["tips"] = restore_tips(game, surf, H, a.tips)
        secs["tips"] = info["tips"]["seconds"]
    bpy.data.objects.remove(surf, do_unlink=True)
    if stop_after_retopo:
        return 0, report_doc([gate("game.tris", tri_count(game.data), [int(TRIS_FLOOR * T), T], "range")],
                             **info, seconds=secs)

    # loose bits QuadriFlow or AutoRemesher left: wire edges, lone vertices, and pieces under MIN_PIECE of the
    # vertices (specks)
    import bmesh
    bm = bmesh.new()
    bm.from_mesh(game.data)
    bmesh.ops.delete(bm, geom=[v for v in bm.verts if not v.link_faces], context='VERTS')
    bm.to_mesh(game.data)
    bm.free()
    sinfo = {}                              # a few faces QuadriFlow left apart (collapsed onto themselves);
    specks = drop_specks(game, SPECK_SIZE * H, sinfo)[:2]   # a detached finger or ear is not one
    game.data.materials.clear()
    for p in game.data.polygons:
        p.use_smooth = True
    tris = tri_count(game.data)
    cnt, _ = pieces(game.data)
    info["game"] = {"tris": tris, "faces": len(game.data.polygons), "pieces": int(len(cnt)),
                    "specks_dropped": {"pieces": specks[0], "vertices": specks[1],
                                       "size_max": r4(sinfo["size_max"] / H), "kept_small": sinfo["kept_small"]},
                    "non_manifold_edges": non_manifold_edges(game.data)}
    gates.append(gate("game.tris", tris, [int(TRIS_FLOOR * T), T], "range"))
    gates.append(gate("game.one_surface", int(len(cnt)), 1, "<="))
    sr = solid_ratio(game, H)
    gates.append(gate("game.solid", r4(sr), SOLID_MIN, ">="))
    Vg, Fg, _ = mesh_arrays(game)
    ext = float(np.abs((Vg.max(0) - Vg.min(0)) - ext_show).max() / H)
    gates.append(gate("game.extent", r4(ext), EXTENT_MAX, "<="))

    # 3 UVs
    t0 = time.time()
    scene_tool = bpy.context.scene.tool_settings
    only(game, active=game)
    bpy.ops.object.mode_set(mode='EDIT')
    bpy.ops.mesh.select_all(action='SELECT')
    bpy.ops.uv.smart_project(angle_limit=math.radians(UV_ANGLE), island_margin=a.margin_px / a.tex_px,
                             area_weight=0.0, correct_aspect=True, scale_to_bounds=False)
    bpy.ops.mesh.mark_seam(clear=True)
    bpy.ops.uv.seams_from_islands()                    # each projected island unwrapped flat: no folds
    bpy.ops.uv.unwrap(method='ANGLE_BASED', margin=a.margin_px / a.tex_px)
    sync = scene_tool.use_uv_select_sync
    scene_tool.use_uv_select_sync = True
    reprojected = []

    def pack():
        bpy.ops.mesh.select_all(action='SELECT')
        bpy.ops.uv.average_islands_scale()
        bpy.ops.uv.pack_islands(margin=a.margin_px / a.tex_px, rotate=True)
    pack()
    for _ in range(3):              # an island shaped like a band flattens onto itself: project it again
        bpy.ops.mesh.select_all(action='DESELECT')
        bpy.ops.uv.select_overlap()
        n = _selected_faces(game)
        if not n:
            break
        reprojected.append(n)
        bpy.ops.uv.smart_project(angle_limit=math.radians(UV_ANGLE), island_margin=a.margin_px / a.tex_px,
                                 area_weight=0.0, correct_aspect=True, scale_to_bounds=False)
        pack()
    scene_tool.use_uv_select_sync = sync
    bpy.ops.object.mode_set(mode='OBJECT')
    Vg, Fg, UVc = mesh_arrays(game)
    # per-corner UVs: index them as their own vertices
    Fc = np.arange(len(Fg) * 3).reshape(-1, 3)
    UVflat, Vflat = UVc.reshape(-1, 2), Vg[Fg].reshape(-1, 3)
    out_n = uv_bounds(UVflat)
    ov, covered = uv_overlap(UVflat, Fc, a.tex_px)
    st, aniso = uv_stretch(Vflat, UVflat, Fc)
    info["uv"] = {"islands_margin_px": a.margin_px, "covered_share": r4(covered / a.tex_px ** 2),
                  "faces_reprojected": reprojected,
                  "stretch_p95": r4(st), "anisotropy_p95": r4(aniso)}
    gates.append(gate("game.uv_bounds", out_n, 0, "<="))
    gates.append(gate("game.uv_overlap", r4(ov), UV_OVERLAP_MAX, "<="))
    gates.append(gate("game.uv_stretch", r4(st), UV_STRETCH_MAX, "<="))
    secs["uv"] = round(time.time() - t0, 1)

    # 4 bake
    t0 = time.time()
    scene = bpy.context.scene
    scene.render.engine = 'CYCLES'
    scene.cycles.device = 'CPU'
    scene.cycles.use_denoising = False
    scene.render.bake.use_selected_to_active = True
    scene.render.bake.use_cage = False
    scene.render.bake.cage_extrusion = a.cage * H
    scene.render.bake.max_ray_distance = a.ray * H
    scene.render.bake.target = 'IMAGE_TEXTURES'
    px = a.tex_px
    tmp_mat = bpy.data.materials.new(f"{name}_bake")
    tmp_mat.use_nodes = True
    game.data.materials.append(tmp_mat)

    def bake_into(kind, img, margin, samples, target=None, **extra):
        target = game if target is None else target
        if kind == 'DIFFUSE':
            with NoMetal(show):
                return bake(show, target, kind, img, margin, samples, **extra)
        if kind == 'EMIT':
            with MetalEmit(show):
                return bake(show, target, kind, img, margin, samples, **extra)
        return bake(show, target, kind, img, margin, samples, **extra)

    def probe_alpha(key, target=None):
        img = bpy.data.images.new(f"{name}_{key}", px, px, alpha=True)
        bake_secs[key] = bake_into('DIFFUSE', img, 0, 1, target=target, pass_filter={'COLOR'})
        alpha = image_pixels(img)[..., 3].copy()
        bpy.data.images.remove(img)
        return alpha

    def cage_on(cage):
        scene.render.bake.use_cage = cage is not None
        scene.render.bake.cage_object = cage

    # pass 1 along the normals, every map, as if there were no pass 2 (the cage does not exist yet: an AO ray
    # would meet it); pass 2 (the aimed cage, hidden from the render) only on the UV islands where pass 1
    # missed, and only when some face there is off the showcase
    rm = rough_metal_linked(show)
    kinds = [("BaseColor", 'DIFFUSE', 'sRGB', 4, {"pass_filter": {'COLOR'}}),
             ("Normal", 'NORMAL', 'Non-Color', 4, {"normal_space": 'TANGENT'}),
             ("Occlusion", 'AO', 'Non-Color', a.ao_samples, {})]
    if rm:
        kinds += [("Roughness", 'ROUGHNESS', 'Non-Color', 4, {}), ("Metallic", 'EMIT', 'Non-Color', 4, {})]
    bake_secs, maps, changed = {}, {}, {}

    def save(img, path):
        img.filepath_raw = path
        img.file_format = 'PNG'
        img.save()

    alpha1 = probe_alpha("miss")
    first_miss, inside, missed1 = bake_miss(UVflat, Fc, alpha1, px)
    for key, kind, space, samples, extra in kinds:
        maps[key] = bpy.data.images.new(f"{name}_{key}", px, px, alpha=False)
        maps[key].colorspace_settings.name = space
        bake_secs[key] = bake_into(kind, maps[key], a.margin_px, samples, **extra)
        save(maps[key], os.path.join(out, "textures", f"{name}_{key}.png"))
        changed[key] = 0            # pass 2 below writes only texels pass 1 missed
    Vt, Ft, UVt, Pt = loop_tris(game)
    tid, bary = raster_ids(UVt * px, px, px)
    polymap = np.where(tid >= 0, Pt[np.maximum(tid, 0)], -1)

    def points(mask):
        t = tid[mask]
        return (bary[mask][:, :, None] * Vt[Ft[t]]).sum(1)

    VN = np.array([v.normal[:] for v in game.data.vertices])

    def normals(mask):          # the interpolated vertex normal Blender casts pass 1's ray along
        nn = (bary[mask][:, :, None] * VN[Ft[tid[mask]]]).sum(1)
        return nn / np.maximum(np.linalg.norm(nn, axis=1, keepdims=True), 1e-12)

    aimed, alpha2, ring = 0, np.zeros_like(alpha1), np.zeros(alpha1.shape, bool)
    hit1 = alpha1 >= 0.5
    plan = aim_plan(show, game, a.cage * H, CAGE_AIM * H, a.ray * H)
    p2 = {}
    if missed1.any():
        isl = uv_islands(Ft, UVt)
        hit_isl = np.unique(isl[tid[missed1 & (tid >= 0)]])
        keep = np.unique(Pt[np.isin(isl, hit_isl)])
        p2.update({"islands": int(len(hit_isl)), "islands_all": int(isl.max() + 1) if len(isl) else 0,
                   "faces": int(len(keep)), "faces_all": len(game.data.polygons),
                   "floor_patches": len(plan["rings"]), "aimed_outer": int((plan["outer"] & plan["aimed"]).sum()),
                   "aimed_nearest": int((~plan["outer"] & plan["aimed"]).sum())})
        if plan["aimed"][keep].any():
            part = part_copy(game, keep, f"{name}_pass2")
            cage, aimed = aimed_cage(part, plan, VN, a.cage * H)
            cage.hide_render = True
            cage_on(cage)
            alpha2 = probe_alpha("miss_2", target=part)
            hit2 = alpha2 >= 0.5
            for key, kind, space, samples, extra in kinds:
                first = image_pixels(maps[key])
                if kind == 'NORMAL':        # an aimed ray meets its wall at an angle: that wall's normal would
                    second = np.broadcast_to(np.float32([0.5, 0.5, 1, 1]), first.shape)   # shade the floor
                else:                       # as the wall; the floor reads flat, the game surface's own normal
                    two = bpy.data.images.new(f"{name}_{key}_2", px, px, alpha=False)
                    two.colorspace_settings.name = space
                    bake_secs[f"{key}_2"] = bake_into(kind, two, 0, samples, target=part, **extra)
                    second = image_pixels(two)
                    bpy.data.images.remove(two)
                merged, take = fill_missed(first, second, hit1, hit2)
                if key == "BaseColor":
                    merged, rb = blend_ring(merged, first, take & (polymap >= 0), hit1, polymap, points, plan)
                    p2.update(rb)
                merged, ring = fill_margin(merged, hit1 | take, take, missed1 & ~hit2, a.margin_px)
                maps[key].pixels.foreach_set(merged.reshape(-1))
                diff = (image_pixels(maps[key]) != first).any(-1)
                changed[key] = int(diff[hit1].sum())        # every texel pass 1 hit: 0
                maps[key].save()
            cage_on(None)
            drop_object(cage)
            drop_object(part)
    miss, _, missed = bake_miss(UVflat, Fc, np.maximum(alpha1, alpha2), px)
    causes = None
    if missed.any():
        pts, nrm = np.zeros(missed.shape + (3,)), np.zeros(missed.shape + (3,))
        ok_m = missed & (tid >= 0)
        pts[ok_m] = points(ok_m)
        nrm[ok_m] = normals(ok_m)
        causes = miss_causes(show, plan, polymap, pts, missed, ~erode(tid >= 0, 2), a.cage * H, a.ray * H, nrm)
    pic = np.ones((px, px, 4), np.float32)     # white outside, grey hit, blue hit by pass 2 only, red: neither
    pic[alpha1 >= 0.5, :3] = 0.7
    pic[(alpha1 < 0.5) & (alpha2 >= 0.5), :3] = (0.2, 0.5, 1.0)
    pic[missed, :3] = (1.0, 0.0, 0.0)
    probe = bpy.data.images.new(f"{name}_miss", px, px, alpha=True)
    probe.pixels.foreach_set(pic.reshape(-1))
    miss_png = os.path.join(out, f"{name}_bake_miss.png")
    save(probe, miss_png)
    bpy.data.images.remove(probe)
    gates.append(gate("game.bake_miss", r4(miss), BAKE_MISS_MAX, "<=", texels=inside))
    game.data.materials.clear()
    bpy.data.materials.remove(tmp_mat)
    game.data.materials.append(game_material(f"{name}_game", maps["BaseColor"], maps["Normal"], maps["Occlusion"],
                                             maps.get("Roughness"), maps.get("Metallic")))
    info["bake"] = {"cage_extrusion": r4(a.cage * H), "max_ray_distance": r4(a.ray * H), "margin_px": a.margin_px,
                    "ao_samples": a.ao_samples, "first_pass_miss": r4(first_miss), "cage_aim": CAGE_AIM,
                    "aimed_faces": aimed, "recovered_texels": int((missed1 & ~missed).sum()),
                    "recovered_margin_texels": int(ring.sum()), "first_pass_hit_changed": changed,
                    "pass2": p2, "miss_causes": causes, "rough_metal": rm,
                    "seconds": {k: round(v, 1) for k, v in bake_secs.items()}}
    secs["bake"] = round(time.time() - t0, 1)
    del tid, bary, polymap

    # 5 the same cameras: silhouettes, colour, the approval sheet, the close-ups
    t0 = time.time()
    mat_s, node_s = base_colour_node(show)
    if node_s is not None:
        mat_s.node_tree.nodes.active = node_s
    views = Views(show, VIEW_PX)
    per_view, de_sum, de_n, tex, clay, wire = {}, 0.0, 0, {}, {}, {}
    view_pngs, detail_pngs = {}, {}
    sw, gw = wire_copy(show, "showcase_wire"), wire_copy(game, "game_wire")
    try:
        for az in AZIMUTHS:
            fs = views.shoot([show], az, "texture")
            fg = views.shoot([game], az, "texture")
            i, s, n = view_compare(fs, fg)
            per_view[str(az)] = {"iou": r4(i), "delta_e": r4(s / n) if n else None}
            de_sum, de_n = de_sum + s, de_n + n
            if az in SHEET_AZ:
                tex[az] = (fs, fg)
                clay[az] = (views.shoot([show], az, "clay"), views.shoot([game], az, "clay"))
                wire[az] = (views.shoot([show, sw], az, "wire"), views.shoot([game, gw], az, "wire"))
        rows = [[tex[az][0] for az in SHEET_AZ], [tex[az][1] for az in SHEET_AZ],
                [clay[az][0] for az in SHEET_AZ], [clay[az][1] for az in SHEET_AZ]]
        sheet = os.path.join(out, f"{name}_game_vs_showcase.png")
        save_sheet(rows, sheet)
        os.makedirs(os.path.join(out, "views"), exist_ok=True)
        for az, label in VIEW_LABELS:               # one view each for the pre-review: showcase | game
            view_pngs[label] = os.path.join(out, "views", f"{label}.png")
            save_sheet([list(tex[az]), list(clay[az]), list(wire[az])], view_pngs[label])
        detail_pngs, crop_iou = close_ups(views, show, game, sw, gw, landmarks(Vs, H, a.body), H,
                                          os.path.join(out, "detail"), V=Vs)
    finally:
        views.close()
        for o in (sw, gw):
            bpy.data.objects.remove(o, do_unlink=True)
    worst = min(per_view, key=lambda k: per_view[k]["iou"])
    gates.append(gate("game.silhouette_iou_min", per_view[worst]["iou"], IOU_MIN, ">=", view=int(worst)))
    gates.append(gate("game.bake_delta", r4(de_sum / de_n) if de_n else None, BAKE_DELTA_MAX, "<="))
    info["views"] = per_view
    info["close_up_iou"] = crop_iou
    info["game"]["outer_share"] = r4(outer_share(game, H))
    secs["views"] = round(time.time() - t0, 1)

    # 6 write, then mesh_check on the written GLB
    t0 = time.time()
    bpy.data.objects.remove(show, do_unlink=True)
    bpy.data.orphans_purge(do_local_ids=True, do_linked_ids=True, do_recursive=True)   # the showcase's maps
    game.data.name = game.name
    glb = os.path.join(out, f"{name}_game.glb")
    only(game, active=game)
    bpy.ops.export_scene.gltf(filepath=glb, export_format='GLB', use_selection=True, export_apply=True,
                              export_yup=True)
    blend = os.path.join(out, f"{name}_game.blend")
    map_paths = {k: img.filepath_raw for k, img in maps.items()}
    for img in maps.values():
        img.filepath = img.filepath_raw
    bpy.ops.wm.save_as_mainfile(filepath=blend, relative_remap=True, compress=True)
    mc_path = os.path.join(out, "mesh_check.json")
    mc, why = run_mesh_check(glb, a.body, mc_path)
    if mc is None:
        gates.append({"name": "game.mesh_check", "value": None, "limit": "mesh_check.py passes", "pass": False,
                      "why": why})
    else:
        failed = [g.get("name") for g in mc.get("gates", []) if not g.get("pass")]
        gates.append({"name": "game.mesh_check", "value": failed or "pass", "limit": "mesh_check.py passes",
                      "pass": bool(mc.get("pass")), "body": a.body,
                      "gates": {g.get("name"): {"value": g.get("value"), "pass": g.get("pass")}
                                for g in mc.get("gates", [])},
                      "inner_shell": (mc.get("double_shell") or {}).get("inner_shell")})
    secs["write_check"] = round(time.time() - t0, 1)
    secs["total"] = round(time.time() - t_all, 1)
    spec_path = os.path.join(out, "prereview.spec.json")
    with open(spec_path, "w", encoding="utf-8") as handle:
        json.dump(prereview_spec(name, detail_pngs), handle, indent=1)
    info["outputs"] = {"glb": glb, "blend": blend, "sheet": sheet, "mesh_check": mc_path, "bake_miss": miss_png,
                       "maps": map_paths, "views": view_pngs, "detail": detail_pngs, "prereview_spec": spec_path}
    doc = report_doc(gates, **info, seconds=secs)
    return (0 if doc["pass"] else 2), doc


def write_report(out, doc):
    os.makedirs(out, exist_ok=True)
    path = os.path.join(out, "game_mesh.json")
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(doc, handle, indent=1, default=str)
    return path


# ---------------------------------------------------------------------------------------- selftests
def contract_sample(script, case, doc):
    """One selftest report for tools/check-contracts.py, named on stdout as `selftest-output: <path>`."""
    out = os.environ.get("UNITY_DEV_CONTRACT_OUT") or os.path.join(tempfile.gettempdir(), "unity-dev-contract-out")
    os.makedirs(out, exist_ok=True)
    path = os.path.join(out, f"{script}__{case}.gate.json")
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(doc, handle, indent=1, default=str)
    print(f"selftest-output: {path}")


def selftest():
    """The gate maths on synthetic data: no Blender."""
    np = _np()
    failed = []

    def ok(name, cond, value=None):
        print(("PASS " if cond else "FAIL ") + name + ("" if value is None else f"  {value}"))
        if not cond:
            failed.append(name)

    # a 4 x 4 grid of quads in the unit square, two triangles each
    g = np.linspace(0, 1, 5)
    X, Y = np.meshgrid(g, g)
    V2 = np.c_[X.ravel(), Y.ravel()]
    F = []
    for r in range(4):
        for c in range(4):
            i = r * 5 + c
            F += [[i, i + 1, i + 6], [i, i + 6, i + 5]]
    F = np.array(F)
    V3 = np.c_[V2, np.zeros(len(V2))]
    uv = 0.05 + 0.9 * V2
    ov, cov = uv_overlap(uv, F, 256)
    ok("uv_overlap: a grid sharing every edge reads 0", ov == 0.0 and cov > 0, (ov, cov))
    F2 = np.r_[F, F[:4]]                               # four triangles laid twice
    ov2, _ = uv_overlap(uv, F2, 256)
    ok("uv_overlap: four triangles laid twice read their share (2/16 of the cover)", abs(ov2 - 4 / 32) < 0.01, r4(ov2))
    mirrored = uv.copy()
    mirrored[:, 0] = 1 - mirrored[:, 0]
    ok("uv_overlap: a mirrored (clockwise) layout reads 0 too", uv_overlap(mirrored, F, 256)[0] == 0.0)
    ok("uv_bounds: inside reads 0, two corners pushed out read 2",
       uv_bounds(uv) == 0 and uv_bounds(np.r_[uv, [[1.2, 0.5], [-0.1, 0.5]]]) == 2)

    s, an = uv_stretch(V3, uv, F)
    ok("uv_stretch: a uniform scale reads 1", abs(s - 1) < 1e-6 and abs(an - 1) < 1e-6, (r4(s), r4(an)))
    squash = uv.copy()
    squash[:, 0] *= 1 / 3
    s, an = uv_stretch(V3, squash, F)
    ok("uv_stretch: x squashed 3x reads sqrt(3) (density-normalised) and anisotropy 3",
       abs(s - math.sqrt(3)) < 1e-6 and abs(an - 3) < 1e-6, (r4(s), r4(an)))
    bent = uv.copy()
    bent[12, 0] += 0.2                                  # one interior vertex dragged: local shear
    s_b, _ = uv_stretch(V3, bent, F)
    ok("uv_stretch: a dragged vertex raises the p95 above 1.2", s_b > 1.2, r4(s_b))
    flat = uv.copy()
    flat[:, 1] = 0.5                                   # every triangle collapsed to a line
    s_f, _ = uv_stretch(V3, flat, F)
    ok("uv_stretch: a collapsed UV layout is refused (None)", s_f is None)

    a = np.zeros((40, 40), bool)
    a[10:30, 10:30] = True
    b = np.zeros_like(a)
    b[10:30, 15:35] = True
    ok("iou: two 20 px squares offset 5 px read 300/500", abs(iou(a, b) - 0.6) < 1e-9, r4(iou(a, b)))

    fa = np.zeros((40, 40, 4))
    fa[10:30, 10:30] = [0.5, 0.5, 0.5, 1]
    fb = fa.copy()
    i, s, n = view_compare(fa, fb)
    ok("view_compare: the same frame reads IoU 1 and delta E 0", i == 1.0 and s == 0.0 and n > 0)
    fb[..., :3] = np.where(fb[..., 3:] > 0, [0.6, 0.5, 0.5], 0)
    i, s, n = view_compare(fa, fb)
    de = float(np.linalg.norm(srgb_to_lab([0.5, 0.5, 0.5]) - srgb_to_lab([0.6, 0.5, 0.5])))
    ok("view_compare: a red shift reads its CIE76 delta E, compared 2 px in", abs(s / n - de) < 1e-6 and n == 16 * 16,
       (r4(s / n), n))

    alpha = np.ones((256, 256))
    m, inside, _ = bake_miss(uv, F, alpha, 256)
    ok("bake_miss: every texel hit reads 0", m == 0.0 and inside > 0)
    alpha[100:120, 100:120] = 0
    m, inside, missed = bake_miss(uv, F, alpha, 256)
    ok("bake_miss: a 20 x 20 hole reads its share", abs(m - 400 / inside) < 1e-9 and missed.sum() == 400, r4(m))
    alpha2 = np.zeros_like(alpha)
    alpha2[100:120, 100:110] = 1                        # pass 2 reaches half the hole, and texels pass 1 hit
    alpha2[50:60, 50:60] = 1
    m2, _, missed2 = bake_miss(uv, F, np.maximum(alpha, alpha2), 256)
    ok("bake_miss over both passes: only the half neither pass reached counts",
       abs(m2 - 200 / inside) < 1e-9 and missed2.sum() == 200 and not missed2[100:120, 100:110].any(), r4(m2))
    p1 = np.random.default_rng(0).random((256, 256, 4)).astype(np.float32)
    p2 = np.random.default_rng(1).random((256, 256, 4)).astype(np.float32)
    merged, take = fill_missed(p1, p2, alpha >= 0.5, alpha2 >= 0.5)
    hit = np.zeros((20, 20), bool)
    hit[:, 2:8] = hit[:, 14:16] = True                  # pass 1 hit; columns 10-12 pass 2 filled, 13 neither
    tk = np.zeros_like(hit)
    tk[:, 10:13] = True
    kp = np.zeros_like(hit)
    kp[:, 13] = True
    pm = np.zeros((20, 20, 4), np.float32)
    pm[hit], pm[tk] = 0.3, 0.6
    fm, wr = fill_margin(pm, hit | tk, tk, kp, 2)
    ok("fill_margin: only margin nearer a filled texel than a hit one takes its value; hit, neither and pass 1's "
       "margin keep theirs", wr.sum() == 20 and wr[:, 9].all() and (fm[:, 9] == 0.6).all()
       and (fm[~wr] == pm[~wr]).all(), int(wr.sum()))
    ok("fill_missed: pass 2 only where pass 1 missed and pass 2 hit; every texel pass 1 hit keeps its value",
       take.sum() == 200 and (merged[take] == p2[take]).all() and (merged[~take] == p1[~take]).all()
       and (merged[alpha >= 0.5] == p1[alpha >= 0.5]).all(), int(take.sum()))

    # lost_tips: a path 0-1-2-3 and a pair 5-6; vertex 4 alone
    d = np.array([0.02, 0.05, 0.03, 0.001, 0.009, 0.004, 0.008])
    E = np.array([[0, 1], [1, 2], [2, 3], [3, 4], [5, 6]])
    tips = lost_tips(d, E, 0.003, 0.006)
    ok("lost_tips: connected spots, each by its farthest vertex, farthest first, shallow spots left",
       tips == [(0.05, 1, 3), (0.009, 4, 1), (0.008, 6, 2)], tips)
    ok("lost_tips: nothing past the limit reads no tip", lost_tips(d, E, 0.003, 0.06) == [] and
       lost_tips(np.zeros(7), E, 0.003, 0.006) == [])
    sp = prereview_spec("Runner")
    sh = {x["name"]: x for x in sp.get("sheets", [])}
    labels = [i["label"] for x in sp.get("sheets", []) for i in x["items"]]
    ok("prereview spec: S5, sheet views (the four views, rows textured, clay, wire, showcase | game) and sheet "
       "detail (head, hands, wire_joints, bake_miss), labels unique, paths relative, the report required",
       list(sh) == ["views", "detail"]
       and [i["label"] for i in sh["views"]["items"]] == ["front", "three_quarter", "side", "back"]
       and [i["label"] for i in sh["detail"]["items"]] == ["head", "hands", "wire_joints", "bake_miss"]
       and [i["image"] for i in sh["views"]["items"]] == ["views/front.png", "views/three_quarter.png",
                                                          "views/side.png", "views/back.png"]
       and sh["detail"]["items"][-1]["image"] == "Runner_bake_miss.png"
       and all(i.get("note") for x in sp["sheets"] for i in x["items"]) and len(set(labels)) == len(labels)
       and not any(os.path.isabs(i["image"]) for x in sp["sheets"] for i in x["items"])
       and sp["stage"] == "S5" and sp["subject"] == "Runner_game.glb" and sp["require"] == ["game_mesh.json"]
       and "schema" not in sp and "items" not in sp
       and all(isinstance(x["cols"], int) and len(x["cell"]) == 2 for x in sp["sheets"]))
    sp2 = prereview_spec("Runner", {"head": "x", "wire_joints": "y"})
    ok("prereview spec: a close-up the run could not frame (no hand found) is left out, bake_miss always kept",
       [i["label"] for i in sp2["sheets"][1]["items"]] == ["head", "wire_joints", "bake_miss"])

    # raster_ids: every covered centre maps back to itself through its barycentrics
    Tq = np.array([[[1, 1], [30, 2], [5, 40]], [[30, 2], [35, 35], [5, 40]]], float)
    ids, bw = raster_ids(Tq, 64, 64)
    yy, xx = np.nonzero(ids >= 0)
    back = (bw[ids >= 0][:, :, None] * Tq[ids[ids >= 0]]).sum(1)
    ok("raster_ids: the cover equals raster_count's, and barycentrics give each texel centre back",
       (ids >= 0).sum() == (raster_count(Tq, 64, 64, strict=False) >= 1).sum()
       and np.abs(back - np.c_[xx + 0.5, yy + 0.5]).max() < 1e-9, int((ids >= 0).sum()))
    Fi = np.array([[0, 1, 2], [0, 2, 3], [4, 5, 6]])
    UVi = np.array([[[0, 0], [1, 0], [1, 1]], [[0, 0], [1, 1], [0, 1]], [[0, 0], [1, 0], [0, 1]]], float)
    UVs = UVi.copy()
    UVs[1, 0] = [0.5, 0.5]
    ok("uv_islands: an edge with the same UVs on both sides joins, a seam (or no shared edge) splits",
       uv_islands(Fi, UVi).tolist() == [0, 0, 1] and len(set(uv_islands(Fi, UVs).tolist())) == 3)
    ok("face_patches: pairs join faces into patches", face_patches(5, [(0, 1), (3, 4)]).tolist() == [0, 0, 1, 2, 2])
    # a hem floor: a ring of faces round the z axis, normals down; every face aims out through itself
    ang = np.linspace(0, 2 * np.pi, 12, endpoint=False)
    Cr = np.c_[0.1 * np.cos(ang), 0.1 * np.sin(ang), np.zeros(12)]
    Nr = np.tile([0, 0, -1.0], (12, 1))
    od = outward_dirs(Cr, Nr, np.arange(12))
    ok("outward_dirs: a floor ring round a leg aims every face out, away from the leg, flat on the floor",
       np.allclose(od, np.c_[np.cos(ang), np.sin(ang), np.zeros(12)]))
    Q = np.array([[0, 0, 0], [1, 0, 0.0]])
    cq = np.array([[1, 0, 0], [0, 0, 1.0]])
    ok("idw: a point on a sample takes its colour; halfway between two, their mean",
       np.allclose(idw(np.array([[0, 0, 0.0], [0.5, 0, 0]]), Q, cq, k=2), [[1, 0, 0], [0.5, 0, 0.5]], atol=1e-6))
    skin, cloth, shade = np.array([0.85, 0.62, 0.5]), np.array([0.1, 0.1, 0.12]), np.array([0.13, 0.12, 0.14])
    ok("ring_blend: a leg-coloured texel takes the ring's colour, a texel of the garment's own shading moves "
       "by its delta E / RING_DE only, an equal one stays",
       np.allclose(ring_blend(skin, cloth), cloth)
       and 0 < float(delta_e(ring_blend(shade, cloth), shade)) < float(delta_e(shade, cloth))
       and float(delta_e(ring_blend(shade, cloth), cloth)) > 0.5 * float(delta_e(shade, cloth))
       and np.allclose(ring_blend(cloth, cloth), cloth))
    rho = np.linspace(0, 6, 6001)
    mono = all(np.diff(warp_radial(rho, 1.0, sc)).min() > 0 for sc in (1.5, 2.0, 2.5))
    ok("warp: the radial growth is s x inside the region, one to one, and the identity past its tail",
       mono and abs(warp_radial(np.array([0.5]), 1.0, 2.0)[0] - 1.0) < 1e-12
       and abs(warp_radial(np.array([5.0]), 1.0, 2.0)[0] - 5.0) < 1e-12)
    Wp = warp(np.array([[0, 0, 0.0], [0.05, 0, 0], [3, 0, 0]]), [((0, 0, 0), 0.1, 2.0, "hand")])
    ok("warp: a point in the region moves s x out from its centre, a far point stays",
       np.allclose(Wp, [[0, 0, 0], [0.1, 0, 0], [3, 0, 0]]))
    # landmarks on a stick figure: torso, head, arms out and down, legs
    rng = np.random.default_rng(0)

    def rod(a, b, n=400):
        t = rng.random(n)[:, None]
        return np.asarray(a, float) + t * (np.asarray(b, float) - np.asarray(a, float)) + rng.normal(0, 0.01, (n, 3))
    fig = np.vstack([rod((0, 0, 0.5), (0, 0, 1.3)), rod((0, 0, 1.35), (0, 0, 1.6)), rod((0.1, 0, 0), (0.1, 0, 0.5)),
                     rod((-0.1, 0, 0), (-0.1, 0, 0.5)), rod((0.15, 0, 1.25), (0.6, 0, 0.85)),
                     rod((-0.15, 0, 1.25), (-0.6, 0, 0.85))])
    lmk = landmarks(fig, 1.6)
    ok("landmarks: a hand at each arm's end, the head on top, a knee on each leg",
       all(h is not None and abs(abs(h[0]) - 0.55) < 0.08 and 0.8 < h[2] < 0.95 for h in lmk["hands"])
       and lmk["head"][2] > 1.4 and all(k is not None and abs(abs(k[0]) - 0.1) < 0.03 for k in lmk["knees"]),
       (lmk["hands"], lmk["head"]))
    wide = np.vstack([fig, rod((0.9, 0, 0.05), (0.9, 0, 0.15))])
    ok("landmarks: the farthest point sideways down at the feet is no hand", landmarks(wide, 1.6)["hands"][0] is None)
    hb = np.vstack([fig, rng.normal(0, 0.03, (300, 3)) + (0.62, 0, 0.82)])     # a mitten at the right arm's end
    hl = landmarks(hb, 1.6)["hands"][0]
    hf = hand_frame(hb, hl, 1.6)
    near = hb[np.linalg.norm(hb - np.asarray(hl), axis=1) < 1.3 * HAND_R * 1.6]
    mid = (near.min(0) + near.max(0)) / 2
    ok("hand_frame: the close-up centres on the hand's front-view box (the landmark leans to the tips)",
       abs(hf[0] - mid[0]) < 1e-9 and abs(hf[2] - mid[2]) < 1e-9 and hf[0] < hl[0], (hl, hf))
    ok("gate: a range reads its margin", gate("game.tris", 7600, [4000, 8000], "range")["margin"] == 0.2)
    gs = [gate("game.tris", 7600, [4000, 8000], "range"), gate("game.uv_overlap", 0.0, UV_OVERLAP_MAX, "<="),
          gate("game.silhouette_iou_min", 0.97, IOU_MIN, ">=")]
    doc = report_doc(gs, name="synthetic")
    ok("report: gate/1, pass, green, no ok key, margins numeric",
       doc["schema"] == "gate/1" and doc["pass"] and doc["verdict"] == "green" and "ok" not in doc
       and all(isinstance(g.get("margin"), float) for g in gs))
    contract_sample("game_mesh", "maths", doc)
    bad = report_doc([gate("game.bake_delta", 9.0, BAKE_DELTA_MAX, "<=")])
    ok("report: a failing gate fails the report, margin negative",
       not bad["pass"] and bad["verdict"] == "failed" and bad["gates"][0]["margin"] < 0)
    if os.path.isfile(MESH_CHECK):
        with tempfile.TemporaryDirectory() as td:
            junk, stale = os.path.join(td, "junk.glb"), os.path.join(td, "mesh_check.json")
            with open(junk, "wb") as handle:
                handle.write(b"not a mesh")
            with open(stale, "w", encoding="utf-8") as handle:
                json.dump({"schema": "gate/1", "pass": True, "gates": []}, handle)
            mc, why = run_mesh_check(junk, "human", stale)
            ok("mesh_check: a refused mesh is no pass, a stale passing report beside it is not read",
               mc is None and why is not None and not os.path.exists(stale), why)
    else:
        print("SKIP mesh_check: character-autorig is not installed beside this skill")
    print(json.dumps({"selftest": "pass" if not failed else "fail", "failed": failed}))
    return 0 if not failed else 2


def _figure(path, inner_shell=True, spike=None, skirt=None):
    """A synthetic showcase: a stick figure in an A-pose (torso, head, legs, arms) with an image texture,
    and an inward-facing inner shell 1.5 mm inside it, as an image-to-3D generator writes one. spike
    (radius, length): a thin rod on from the right hand along the arm, a finger the budget rounds off.
    skirt (hem radius): a skirt flaring from the waist, open at the hem; the legs stop short of the torso
    inside it and never touch it."""
    import bpy
    import bmesh
    bpy.ops.wm.read_factory_settings(use_empty=True)
    parts = []

    def cyl(r, a, b):
        from mathutils import Vector
        a, b = Vector(a), Vector(b)
        bpy.ops.mesh.primitive_cylinder_add(vertices=24, radius=r, depth=(b - a).length, location=(a + b) / 2)
        o = bpy.context.object
        o.rotation_mode = 'QUATERNION'
        o.rotation_quaternion = Vector((0, 0, 1)).rotation_difference((b - a).normalized())
        parts.append(o)

    cyl(0.16, (0, 0, 0.78), (0, 0, 1.32))                         # torso
    for s in (-1, 1):
        cyl(0.07, (0.1 * s, 0, 0.0), (0.1 * s, 0, 0.7 if skirt else 0.84))   # legs
        cyl(0.05, (0.2 * s, 0, 1.26), (0.2 * s + 0.36 * s, 0, 0.84))  # arms, about 40 deg out
    if spike:
        from mathutils import Vector
        a, b = Vector((0.56, 0, 0.84)), Vector((0.2, 0, 1.26))
        d = (a - b).normalized()
        cyl(spike[0], a - d * 0.03, a + d * spike[1])
    if skirt:                                                     # flares from the waist, open at the hem
        bpy.ops.mesh.primitive_cone_add(vertices=32, radius1=skirt, radius2=0.15, depth=0.3, location=(0, 0, 0.72),
                                        end_fill_type='NOTHING')
        o = bpy.context.object
        o.modifiers.new("wall", "SOLIDIFY").thickness = 0.02
        bpy.context.view_layer.objects.active = o
        bpy.ops.object.modifier_apply(modifier="wall")
        parts.append(o)
    bpy.ops.mesh.primitive_uv_sphere_add(radius=0.14, location=(0, 0, 1.46), segments=24, ring_count=12)
    parts.append(bpy.context.object)
    only(*parts, active=parts[0])
    bpy.ops.object.join()
    fig = bpy.context.object
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    fig.data.remesh_voxel_size = 0.012
    bpy.ops.object.voxel_remesh()
    fig.name = "Figure"
    _texture(fig)
    if inner_shell:
        bm = bmesh.new()
        bm.from_mesh(fig.data)
        bm.normal_update()
        dup = bmesh.ops.duplicate(bm, geom=bm.verts[:] + bm.edges[:] + bm.faces[:])
        verts = [g for g in dup["geom"] if isinstance(g, bmesh.types.BMVert)]
        faces = [g for g in dup["geom"] if isinstance(g, bmesh.types.BMFace)]
        for v in verts:
            v.co -= v.normal * 0.0015
        bmesh.ops.reverse_faces(bm, faces=faces)
        bm.to_mesh(fig.data)
        bm.free()
    bpy.ops.export_scene.gltf(filepath=path, export_format='GLB', use_selection=False)


def _texture(obj):
    """Smart UV Project and a striped image texture on the Base Color."""
    import bpy
    np = _np()
    only(obj, active=obj)
    bpy.ops.object.mode_set(mode='EDIT')
    bpy.ops.mesh.select_all(action='SELECT')
    bpy.ops.uv.smart_project(angle_limit=math.radians(66), island_margin=0.01)
    bpy.ops.object.mode_set(mode='OBJECT')
    side = 256
    yy, xx = np.mgrid[0:side, 0:side] / side
    rgb = np.stack([0.25 + 0.6 * (np.sin(xx * 25) > 0), 0.3 + 0.5 * yy, 0.5 + 0.4 * (np.cos(yy * 19) > 0)], -1)
    pix = np.concatenate([rgb, np.ones((side, side, 1))], -1).astype(np.float32)
    img = bpy.data.images.new("FigureTex", side, side, alpha=False)
    img.pixels.foreach_set(pix.reshape(-1))
    img.pack()
    mat = bpy.data.materials.new("Figure")
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf = next(n for n in nt.nodes if n.type == 'BSDF_PRINCIPLED')
    t = nt.nodes.new("ShaderNodeTexImage")
    t.image = img
    nt.links.new(t.outputs["Color"], bsdf.inputs["Base Color"])
    obj.data.materials.append(mat)


def _hem(path, gap, lining=False):
    """A leg inside a trouser leg closed at the top, gap off the leg and open at the hem, the leg stopping
    inside: the wider close floors the gap at the hem, and that floor's normal rays run up the trouser leg
    past max_ray_distance (a closed hem floor). lining: the underside of the trouser leg's top takes the leg's
    colour, so with a --ray long enough to reach it pass 1 meets the leg's colour through the floor."""
    import bpy
    import bmesh
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.mesh.primitive_cylinder_add(vertices=32, radius=0.07, depth=0.7, location=(0, 0, 0.35))
    leg = bpy.context.object
    bpy.ops.mesh.primitive_cylinder_add(vertices=32, radius=0.09 + gap, depth=0.5, location=(0, 0, 0.55),
                                        end_fill_type='NGON')
    tube = bpy.context.object
    bm = bmesh.new()
    bm.from_mesh(tube.data)
    bmesh.ops.delete(bm, geom=[min(bm.faces, key=lambda f: f.calc_center_median().z)], context='FACES_ONLY')
    bm.to_mesh(tube.data)
    bm.free()
    tube.modifiers.new("wall", "SOLIDIFY").thickness = 0.02
    only(tube, active=tube)
    bpy.ops.object.modifier_apply(modifier="wall")
    only(leg, tube, active=leg)
    bpy.ops.object.join()
    leg.data.remesh_voxel_size = 0.006
    bpy.ops.object.voxel_remesh()
    only(leg, active=leg)
    bpy.ops.object.mode_set(mode='EDIT')
    bpy.ops.mesh.select_all(action='SELECT')
    bpy.ops.uv.smart_project(angle_limit=math.radians(66), island_margin=0.01)
    bpy.ops.object.mode_set(mode='OBJECT')
    rgh = bpy.data.images.new("HemRM", 8, 8, alpha=False)          # roughness in G, metallic in B
    rgh.colorspace_settings.name = 'Non-Color'      # before the pixels: a generated image is made anew on a change
    rgh.pixels.foreach_set([0.0, HEM_ROUGH, 0.0, 1.0] * 64)
    rgh.pack()
    for nm, colour in (("leg", HEM_LEG), ("cloth", HEM_CLOTH)):
        mat = bpy.data.materials.new(nm)
        mat.use_nodes = True
        nt = mat.node_tree
        bsdf = next(n for n in nt.nodes if n.type == 'BSDF_PRINCIPLED')
        bsdf.inputs["Base Color"].default_value = (*[c ** 2.2 for c in colour], 1.0)
        t = nt.nodes.new("ShaderNodeTexImage")
        t.image = rgh
        sp = nt.nodes.new("ShaderNodeSeparateColor")
        nt.links.new(t.outputs["Color"], sp.inputs["Color"])
        nt.links.new(sp.outputs["Green"], bsdf.inputs["Roughness"])
        nt.links.new(sp.outputs["Blue"], bsdf.inputs["Metallic"])
        leg.data.materials.append(mat)
    for poly in leg.data.polygons:            # the leg inside, the trouser leg (its wall and its top) round it
        c = poly.center
        under_top = lining and poly.normal.z < -0.5 and c.z > 0.72
        poly.material_index = 0 if ((c.x ** 2 + c.y ** 2) ** 0.5 < 0.08 and c.z < 0.79) or under_top else 1
    bpy.ops.export_scene.gltf(filepath=path, export_format='GLB', use_selection=False)


HEM_LEG, HEM_CLOTH, HEM_ROUGH = (0.85, 0.25, 0.2), (0.2, 0.3, 0.8), 0.6


def _stub(path, body):
    with open(path, "w") as handle:
        handle.write("#!/bin/sh\n" + body + "\n")
    os.chmod(path, 0o755)
    return path


def selftest_blender():
    """The whole route on a synthetic figure, a finger the budget rounds off and the pull back, legs apart
    inside a skirt and the wider close, a planted bake fault, a closed hem floor bake pass 2 recovers, and
    AutoRemesher's failures."""
    import bpy
    import bmesh
    np = _np()
    failed = []

    def ok(name, cond, value=None):
        print(("PASS " if cond else "FAIL ") + name + ("" if value is None else f"  {value}"))
        if not cond:
            failed.append(name)

    tmp = tempfile.mkdtemp(prefix="game_mesh_selftest_")
    try:
        src = os.path.join(tmp, "figure.glb")
        _figure(src)

        def args(out, *extra):
            return parser().parse_args([src, "--out", os.path.join(tmp, out), "--target-tris", "3000",
                                        "--tex-px", "256", "--ao-samples", "4", "--voxel", "0.006", *extra])

        code, doc = run(args("base"))
        write_report(os.path.join(tmp, "base"), doc)
        g = {x["name"]: x for x in doc["gates"]}
        ok("figure: every gate passes, exit 0", code == 0 and doc["pass"],
           {k: (v.get("value"), v["pass"]) for k, v in g.items()})
        ok("figure: QuadriFlow, inside the budget", doc["retopo"].get("tool") == "quadriflow"
           and g["game.tris"]["pass"], doc["game"]["tris"] if "game" in doc else None)
        ok("figure: the inner shell is gone (one piece, mesh_check inner_shell < 0.05)",
           g["game.one_surface"]["value"] == 1 and (g["game.mesh_check"].get("inner_shell") or 0) < 0.05,
           g["game.mesh_check"].get("inner_shell"))
        outs = doc.get("outputs", {})
        ok("figure: GLB, blend, three maps and the sheet written",
           all(os.path.isfile(p) for p in [outs.get("glb", ""), outs.get("blend", ""), outs.get("sheet", "")]
               + list(outs.get("maps", {}).values())) and len(outs.get("maps", {})) == 3)
        base = os.path.join(tmp, "base")
        try:
            with open(os.path.join(base, "prereview.spec.json"), encoding="utf-8") as handle:
                spec = json.load(handle)
        except (OSError, ValueError):
            spec = {}
        items = [i for sh in spec.get("sheets", []) for i in sh.get("items", [])]
        imgs = [i.get("image", "") for i in items]
        ok("figure: the view pictures, the close-ups and the S5 pre-review spec (sheets views and detail), its paths "
           "relative and on disk",
           [i.get("label") for i in items] == ["front", "three_quarter", "side", "back", "head", "hands",
                                                "wire_joints", "bake_miss"]
           and all(i and not os.path.isabs(i) and os.path.isfile(os.path.join(base, i)) for i in imgs)
           and spec.get("stage") == "S5" and spec.get("subject") == "figure_game.glb"
           and spec.get("require") == ["game_mesh.json"] and os.path.isfile(os.path.join(base, "game_mesh.json")), imgs)
        im = bpy.data.images.load(os.path.join(base, "views", "front.png"))
        ok("figure: a view picture holds three rows (textured, clay, wire) of showcase | game",
           im.size[1] > 2.9 * im.size[0] / 2, tuple(im.size))
        bpy.data.images.remove(im)
        reg = doc.get("regions", {}).get("regions", [])
        ok("figure: the region budget found both hands and the head, and the hands hold faces",
           sorted(r["kind"] for r in reg) == ["hair", "hand", "hand"] and all(r.get("faces", 0) > 0 for r in reg),
           [(r["kind"], r.get("faces")) for r in reg])
        ok("figure: the close-up IoUs and outer_share are recorded (the voxel route keeps nearly all faces outside)",
           doc.get("close_up_iou", {}).get("head") is not None and (doc["game"].get("outer_share") or 0) > 0.9,
           (doc.get("close_up_iou"), doc["game"].get("outer_share")))
        ok("figure: every numeric gate carries a margin",
           all("margin" in x for x in doc["gates"] if isinstance(x.get("value"), (int, float))))
        contract_sample("game_mesh", "figure", doc)

        _, flat = run(args("flat", "--hand-density", "1", "--hair-density", "1"), stop_after_retopo=True)
        _, grown = run(args("grown"), stop_after_retopo=True)

        def hand_faces(d):
            return sum(r.get("faces", 0) for r in d.get("regions", {}).get("regions", []) if r["kind"] == "hand")
        ok("region budget: --hand-density 4 puts about twice the faces or more on the hands at the same budget",
           hand_faces(grown) >= 2 * hand_faces(flat) > 0
           and abs(grown["gates"][0]["value"] - flat["gates"][0]["value"]) < 0.2 * 3000,
           (hand_faces(flat), hand_faces(grown), flat["gates"][0]["value"], grown["gates"][0]["value"]))

        code, doc = run(args("strip", "--strip"))
        st = doc.get("strip", {})
        ok("--strip: shell_strip.py runs first (the inner shell off, made manifold) and the route passes on it",
           code == 0 and st.get("exit") == 0 and (st.get("manifold") or {}).get("after", {}).get("edges_over_two") == 0
           and os.path.isfile(os.path.join(tmp, "strip", "figure_stripped.glb")),
           (code, st.get("exit"), (st.get("manifold") or {}).get("after"), st.get("error")))

        import bpy
        bpy.ops.wm.read_factory_settings(use_empty=True)
        bpy.ops.mesh.primitive_uv_sphere_add(radius=0.5, segments=48, ring_count=24)
        shell = bpy.context.object
        bpy.ops.mesh.primitive_uv_sphere_add(radius=0.49, segments=48, ring_count=24)
        inner = bpy.context.object
        bpy.ops.object.mode_set(mode='EDIT')
        bpy.ops.mesh.select_all(action='SELECT')
        bpy.ops.mesh.flip_normals()
        bpy.ops.object.mode_set(mode='OBJECT')
        only(shell, inner, active=shell)
        bpy.ops.object.join()
        hollow = solid_ratio(shell, 1.0)
        cells = fill_cavity(shell, 0.005)
        shell.data.remesh_voxel_size = 0.005
        only(shell, active=shell)
        bpy.ops.object.voxel_remesh()
        filled = solid_ratio(shell, 1.0)
        ok("game.solid: a 1 cm hollow ball reads its wall's share; fill_cavity makes it solid",
           hollow is not None and hollow < 0.2 and cells > 0 and filled > SOLID_MIN, (r4(hollow), r4(filled)))

        def surface(path, voxel=0.006):
            show = load_showcase(path, None)
            V, _, _ = mesh_arrays(show)
            H = float(V[:, 2].max() - V[:, 2].min())
            surf = duplicate(show, "surf")
            surf.data.materials.clear()
            surf.data.remesh_voxel_size = voxel * H
            only(surf, active=surf)
            bpy.ops.object.voxel_remesh()
            drop_specks(surf)
            return show, surf, H, V.max(0) - V.min(0)

        def extent(obj, ext_show, H):
            V, _, _ = mesh_arrays(obj)
            return float(abs((V.max(0) - V.min(0)) - ext_show).max() / H)

        finger = os.path.join(tmp, "finger.glb")
        _figure(finger, spike=(0.02, 0.1))
        show, surf, H, ext_show = surface(finger)
        close_surface(surf, 0.006 * H, H)
        game = duplicate(surf, "game")
        done, _ = quadriflow(game, 3000, False, 0)
        before, nv, nf = extent(game, ext_show, H), len(game.data.vertices), len(game.data.polygons)
        rec = restore_tips(game, surf, H, 0.005)
        after = extent(game, ext_show, H)
        ok("tips: a finger 2 voxels thick, rounded off by QuadriFlow at 3000 (extent over 0.01), is pulled back "
           "(extent under 0.01), no vertex or face added", done and before > EXTENT_MAX and after <= EXTENT_MAX
           and rec["pulled"] > 0 and rec["outside_after"]["0.005"] < rec["outside_before"]["0.005"]
           and (len(game.data.vertices), len(game.data.polygons)) == (nv, nf),
           (r4(before), r4(after), rec["pulled"], rec["outside_before"], rec["outside_after"]))

        skirt = os.path.join(tmp, "skirt.glb")
        _figure(skirt, skirt=0.3)
        show, surf, H, _ = surface(skirt)
        filled, k, kept, _, _, tries = close_surface(surf, 0.006 * H, H)
        sr = solid_ratio(surf, H)
        ok("close: legs that stop inside a skirt are joined by a wider close, one solid piece, the tries recorded",
           k > FILL_CLOSE and len(kept) == 1 and sr >= SOLID_MIN and len(tries[0]["pieces_kept"]) == 3,
           (k, kept[:3], r4(sr), [(t["close"], len(t["pieces_kept"])) for t in tries]))

        bpy.ops.wm.read_factory_settings(use_empty=True)
        for x in (-0.6, 0.6):
            bpy.ops.mesh.primitive_uv_sphere_add(radius=0.3, location=(x, 0, 0), segments=32, ring_count=16)
        balls = bpy.context.scene.objects[:]
        for o in balls:
            bake_world(o)                   # the route works in world coordinates (load_showcase)
        only(*balls, active=balls[0])
        bpy.ops.object.join()
        surf = balls[0]
        surf.data.remesh_voxel_size = 0.01
        bpy.ops.object.voxel_remesh()
        filled, k, kept, _, _, tries = close_surface(surf, 0.01, 1.0)
        ok("close: two balls 0.6 apart are never joined: the first fill stays, every reach tried",
           k == FILL_CLOSE and len(kept) == 2 and [t["close"] for t in tries] == list(range(FILL_CLOSE, FILL_CLOSE_MAX + 1))
           and len(pieces(surf.data)[0]) == 2, (k, kept, [(t["close"], len(t["pieces_kept"])) for t in tries]))

        code, doc = run(args("missed", "--cage", "0.0001", "--ray", "0.0002"))
        g = {x["name"]: x for x in doc["gates"]}
        ok("planted: a cage and ray too short to reach the showcase fail bake_miss and bake_delta, exit 2",
           code == 2 and not g["game.bake_miss"]["pass"] and not g["game.bake_delta"]["pass"],
           (g["game.bake_miss"]["value"], g["game.bake_delta"]["value"]))

        hem = os.path.join(tmp, "hem.glb")
        _hem(hem, 0.03)
        code, doc = run(parser().parse_args([hem, "--out", os.path.join(tmp, "hem"), "--target-tris", "3000",
                                             "--tex-px", "512", "--ao-samples", "4", "--voxel", "0.006"]))
        g = {x["name"]: x for x in doc["gates"]}
        b, outs = doc.get("bake", {}), doc.get("outputs", {})
        first, miss, texels = b.get("first_pass_miss"), g["game.bake_miss"]["value"], g["game.bake_miss"]["texels"]
        ok("hem floor: pass 1 misses it (over the bake_miss limit), pass 2 reaches most of it (under the limit), "
           "every texel pass 1 hit unchanged in every map, the margin round the recovered texels "
           "refilled",
           first is not None and first > BAKE_MISS_MAX >= miss and b.get("recovered_texels", 0) >= 0.5 * first * texels
           and set(b.get("first_pass_hit_changed", {})) >= {"BaseColor", "Normal", "Occlusion"}
           and not any(b.get("first_pass_hit_changed", {"x": 1}).values())
           and b.get("recovered_margin_texels", 0) > 0,
           (first, miss, b.get("recovered_texels"), b.get("recovered_margin_texels"), b.get("first_pass_hit_changed")))
        p2 = b.get("pass2") or {}
        ok("hem floor: pass 2 bakes only the islands that missed, its floor aims at the outer wall (the trouser), "
           "the recovered texels blend toward the hem ring (recovered_ring_de down), roughness and metallic baked",
           0 < p2.get("faces", 0) < p2.get("faces_all", 0) and p2.get("aimed_outer", 0) > p2.get("aimed_nearest", 0)
           and p2.get("recovered_ring_de") is not None
           and p2["recovered_ring_de"] < p2["recovered_ring_de_pass2"]
           and sorted(outs.get("maps", {})) == ["BaseColor", "Metallic", "Normal", "Occlusion", "Roughness"]
           and b.get("first_pass_hit_changed", {}).get("Roughness") == 0, (p2, sorted(outs.get("maps", {}))))
        with open(outs.get("glb"), "rb") as handle:
            raw = handle.read()
        jl = int.from_bytes(raw[12:16], "little")
        mats = json.loads(raw[20:20 + jl]).get("materials", [])
        ok("hem floor: the GLB carries a metallic-roughness map",
           any("metallicRoughnessTexture" in m.get("pbrMetallicRoughness", {}) for m in mats), mats)
        pic = {}
        for key, path in (("miss", outs.get("bake_miss")), ("bc", outs.get("maps", {}).get("BaseColor")),
                          ("nm", outs.get("maps", {}).get("Normal")), ("rough", outs.get("maps", {}).get("Roughness"))):
            im = bpy.data.images.load(path)
            pic[key] = image_pixels(im)[..., :3]
            bpy.data.images.remove(im)
        taken = (pic["miss"][..., 2] > 0.9) & (pic["miss"][..., 0] < 0.3)       # blue: pass 2 only
        col = pic["bc"][taken] if taken.any() else np.zeros((1, 3))
        d_leg, d_cloth = (np.linalg.norm(col - np.array(HEM_LEG), axis=1),
                          np.linalg.norm(col - np.array(HEM_CLOTH), axis=1))
        ok("hem floor: the texels pass 2 reached take the trouser's colour (the wall the floor closes, not the leg "
           "and not the black of a miss) and a flat normal", taken.any() and (d_cloth < d_leg).mean() > 0.9
           and np.abs(pic["nm"][taken] - [0.5, 0.5, 1.0]).max() < 0.01,
           (int(taken.sum()), r4((d_cloth < d_leg).mean()) if taken.any() else None))
        hit_t = (pic["miss"][..., 0] > 0.6) & (pic["miss"][..., 0] < 0.8)
        ok("hem floor: the roughness map reads the showcase's roughness", hit_t.any()
           and abs(float(np.median(pic["rough"][hit_t][:, 1])) - HEM_ROUGH) < 0.05,
           r4(float(np.median(pic["rough"][hit_t][:, 1]))) if hit_t.any() else None)
        legs0 = int(((np.linalg.norm(pic["bc"] - np.array(HEM_LEG), axis=-1) < 0.15) & hit_t).sum())
        ok("hem floor: the report carries no overwrite (no floor_overwritten, no floor_hits)",
           "floor_overwritten" not in b and "floor_hits" not in p2 and "overwritten_patches" not in p2,
           (sorted(b), sorted(p2)))

        kn = os.path.join(tmp, "lined.glb")
        _hem(kn, 0.03, lining=True)
        code, doc = run(parser().parse_args([kn, "--out", os.path.join(tmp, "lined"), "--target-tris", "3000",
                                             "--tex-px", "512", "--ao-samples", "4", "--voxel", "0.006",
                                             "--ray", "0.7"]))
        b, outs = doc.get("bake", {}), doc.get("outputs", {})
        pk = {}
        for key, path in (("miss", outs.get("bake_miss")), ("bc", outs.get("maps", {}).get("BaseColor"))):
            im = bpy.data.images.load(path)
            pk[key] = image_pixels(im)[..., :3]
            bpy.data.images.remove(im)
        hit_k = (pk["miss"][..., 0] > 0.6) & (pk["miss"][..., 0] < 0.8)
        legs1 = int(((np.linalg.norm(pk["bc"] - np.array(HEM_LEG), axis=-1) < 0.15) & hit_k).sum())
        ok("hem floor, a leg-coloured lining up the opening and a ray that reaches it: pass 1 hits it through the "
           "floor and those texels keep pass 1's bytes (more leg-coloured pass-1 hits than without the lining), "
           "no pass-1 hit changes in any map",
           legs1 > legs0 and set(b.get("first_pass_hit_changed", {})) >= {"BaseColor", "Normal", "Occlusion"}
           and not any(b.get("first_pass_hit_changed", {"x": 1}).values()) and "floor_overwritten" not in b,
           (legs0, legs1, b.get("first_pass_hit_changed")))

        sp = bpy.data.meshes.new("specks")
        bm = bmesh.new()
        bmesh.ops.create_uvsphere(bm, u_segments=64, v_segments=32, radius=1.0)
        n_big = len(bm.verts)
        for off, segs in (((5, 0, 0), (3, 3)), ((-5, 0, 0), (8, 5))):   # a speck (under 1%) and a piece over it
            r = bmesh.ops.create_uvsphere(bm, u_segments=segs[0], v_segments=segs[1], radius=0.1)
            bmesh.ops.translate(bm, verts=r["verts"], vec=off)
        bm.to_mesh(sp)
        bm.free()
        spo = bpy.data.objects.new("specks", sp)
        bpy.context.scene.collection.objects.link(spo)
        cnt0 = sorted(pieces(sp)[0].tolist())
        d_p, d_v, kept_p = drop_specks(spo)
        ok("specks: a piece under MIN_PIECE of the vertices is deleted and counted; a piece over it stays (two "
           "pieces: game.one_surface would fail)", d_p == 1 and d_v == cnt0[0] and cnt0[0] < MIN_PIECE * sum(cnt0)
           and cnt0[1] >= MIN_PIECE * sum(cnt0) and len(kept_p) == 2 and kept_p[0] == n_big, (cnt0, d_p, d_v, kept_p))
        bpy.data.objects.remove(spo, do_unlink=True)
        # a detached finger: under MIN_PIECE of the vertices but SPECK_SIZE x H long or more, so it is kept
        # (game.one_surface fails on it); a collapsed speck beside it still goes
        sp = bpy.data.meshes.new("finger")
        bm = bmesh.new()
        bmesh.ops.create_uvsphere(bm, u_segments=64, v_segments=32, radius=1.0)   # height 2
        r = bmesh.ops.create_cone(bm, cap_ends=True, segments=4, radius1=0.012, radius2=0.008, depth=0.09)
        bmesh.ops.translate(bm, verts=r["verts"], vec=(1.3, 0, 0))
        r = bmesh.ops.create_uvsphere(bm, u_segments=3, v_segments=3, radius=0.002)
        bmesh.ops.translate(bm, verts=r["verts"], vec=(-1.3, 0, 0))
        bm.to_mesh(sp)
        bm.free()
        spo = bpy.data.objects.new("finger", sp)
        bpy.context.scene.collection.objects.link(spo)
        cnt1 = sorted(pieces(sp)[0].tolist())
        sinfo = {}
        d_p, d_v, kept_p = drop_specks(spo, SPECK_SIZE * 2.0, sinfo)
        ok("specks: a detached finger (under MIN_PIECE of the vertices, longer than SPECK_SIZE x H) is kept, "
           "so game.one_surface fails; the collapsed speck beside it is dropped",
           len(cnt1) == 3 and cnt1[1] < MIN_PIECE * sum(cnt1) and d_p == 1 and len(kept_p) == 2
           and sinfo["kept_small"] == 1 and sinfo["size_max"] < SPECK_SIZE * 2.0, (cnt1, d_p, d_v, kept_p, sinfo))
        bpy.data.objects.remove(spo, do_unlink=True)

        if os.name == "posix":
            for case, body, want in (
                    ("hang", "sleep 30", "timeout"),
                    ("crash", "echo 'segfault at load' >&2; exit 3", "exit 3"),
                    ("silent", "exit 0", "no output"),
                    ("dense", 'while [ $# -gt 0 ]; do case "$1" in --input) i=$2;; --output) o=$2;; esac; shift; done; '
                              'cp "$i" "$o"', "over the budget")):
                exe = _stub(os.path.join(tmp, f"stub_{case}"), body)
                code, doc = run(args(f"ar_{case}", "--autoremesher", exe, "--timeout", "3"), stop_after_retopo=True)
                rt = doc.get("retopo", {})
                ok(f"AutoRemesher {case}: falls back to QuadriFlow and says why ({want})",
                   code == 0 and rt.get("tool") == "quadriflow" and want in (rt.get("fallback") or ""),
                   rt.get("fallback"))
        else:
            print("SKIP AutoRemesher stubs: POSIX shell scripts")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print(json.dumps({"selftest": "pass" if not failed else "fail", "failed": failed}))
    return 0 if not failed else 2


# ---------------------------------------------------------------------------------------------- main
def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    a = parser().parse_args(argv)
    problem = check_args(a)
    if problem:
        parser().error(problem)
    if a.selftest:
        sys.exit(selftest())
    try:
        import bpy  # noqa: F401
    except ImportError:
        blender = find_blender(a.blender)
        if not blender:
            print(json.dumps(report_doc([], refused="no Blender: pass --blender PATH or set BLENDER")))
            sys.exit(1)
        cmd = [blender, "-b", "--factory-startup", "--python-exit-code", "1", "-P", os.path.abspath(__file__),
               "--", *argv]
        sys.exit(subprocess.run(cmd).returncode)
    if a.selftest_blender:
        sys.exit(selftest_blender())
    try:
        code, doc = run(a)
    except Refused as exc:
        code, doc = 1, report_doc([], refused=str(exc))
    except Exception as exc:              # Blender -b exits 0 on an uncaught error: make it a failure
        import traceback
        traceback.print_exc()
        code, doc = 1, report_doc([], error=f"{type(exc).__name__}: {exc}")
    path = write_report(os.path.abspath(a.out), doc)
    print(json.dumps({k: doc[k] for k in ("schema", "tool", "pass", "verdict", "gates") if k in doc}, indent=1,
                     default=str))
    print(f"report: {path}")
    sys.stdout.flush()
    sys.exit(code)


if __name__ == "__main__":
    main()
