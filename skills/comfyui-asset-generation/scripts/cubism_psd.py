#!/usr/bin/env python3
"""cubism_psd.py — a Cubism-ready layered PSD from layer_split.py's layers.

  cubism_psd.py LAYERS_DIR --fills FILLS_DIR/fills.json --out OUT_DIR [--name Runner2D]
  cubism_psd.py --selftest          offline: a synthetic figure split, grouped, the PSD read back

Live2D Cubism builds blinks, gaze and lip motion by deforming separate drawings, so the face goes
in the way its manual asks: one part per layer, the hidden parts drawn. The face is not cut here:
the layers are the split's own (face_split.py cuts them once, for the Unity route and this one),
grouped and named for Cubism. The split must have its eye layers, so its fills need a face_blank
that passed (a default fill of layer_split.py fills):
  face_skin     the split's head layer: skin painted under the eyes, brows and mouth
  eye_white_*   drawn whole under the iris, so the iris can move
  iris_*        the iris, completed under the lids
  eyelash_*     the split's eyes_open, one per eye: the lids and lashes, the opening cut out
  brow_*        from the bald fill: complete where the fringe hid it
  mouth_line    the split's mouth_closed
  Mouth (hidden)  mouth_inside (the split's mouth_open) and mouth_half when the split has it
  Lids (hidden)   eyes_closed, and eyes_half when the split has it: the drawn states to deform toward
  hair_front, hair_back, and the split's arms, hands, torso, pelvis, legs, feet and props, unchanged
Sides are _R/_L (front, the character's own) or _near (side view). Folders follow the depth
order (Arms, Body with torso and pelvis, Head with Hair, Lids, Mouth and Face, Hair back, Legs,
Props; a side view's far limbs go last as "<folder> back").

Writes OUT/<name>_cubism.psd (8-bit RGB, PSD version 1: Cubism documents PSD, not PSB), the
layer PNGs, manifest.json and cubism.gate.json (gate/1): cubism.composite_iou >= 0.99 and
cubism.composite_px40 <= 0.005 against the source; cubism.layers <= 100 (the FREE edition's
ArtMesh cap); cubism.names unique; cubism.format (read back: version 1, 8 bit, RGB);
cubism.mouth_hidden; cubism.face_parts (eye white, iris, eyelash, brow, mouth line, a drawn mouth
inside). Never rename a layer after the model is built: Cubism re-imports by name.

Exit codes: 0 written, gates passed; 1 usage error, missing inputs or a split without eye
layers; 2 a gate failed.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
FACE = ("eyes_open", "eyes_half", "eyes_closed", "mouth_closed", "mouth_half", "mouth_open", "head")


def _np():
    import numpy as np
    return np


def ls():
    if str(HERE) not in sys.path:
        sys.path.insert(0, str(HERE))
    import layer_split
    return layer_split


def cat(n):
    """The folder a body layer goes in."""
    if n.startswith(("arm_", "hand_")):
        return "Arms"
    if n in ("torso", "pelvis"):
        return "Body"
    if n.startswith(("leg_", "foot_")):
        return "Legs"
    if n.startswith("prop_"):
        return "Props"
    return "Hair back" if n == "hair_back" else "Body"


def build(layers_dir: Path, fills_path: Path, out: Path, name="Runner2D") -> dict:
    np = _np()
    L = ls()
    rig = json.loads((layers_dir / "rig2d.json").read_text(encoding="utf-8"))
    fills = json.loads(fills_path.read_text(encoding="utf-8"))
    fd = fills_path.parent
    W, H, view = rig["width"], rig["height"], rig["view"]
    sides = [n[len("iris_"):] for n in rig["layers"] if n.startswith("iris_")]
    if not sides or any(f"eye_white_{k}" not in rig["layers"] for k in sides):
        raise L.Refused("the split has no iris and eye white layers: its fills need a face_blank that passed "
                        "(layer_split.py fills --only face_blank redoes it), then split again")
    S = L.load(fd / fills.get("source", "source_keyed.png"))
    lay = {n: L.load(layers_dir / f"{n}.png") for n in rig["layers"]}
    out.mkdir(parents=True, exist_ok=True)
    layers = {n: a for n, a in lay.items() if n not in FACE and not n.startswith("lid_")}
    # the lids: the split's eyes_open with its lid layer, one layer per eye (the nearer iris names the side)
    cx = {k: float(np.nonzero(lay[f"iris_{k}"][..., 3] > 8)[1].mean()) for k in sides}
    xx = np.arange(W)[None, :]
    for k in sides:
        near = np.ones((1, W), bool)
        for o in sides:
            if o != k:
                near &= np.abs(xx - cx[k]) <= np.abs(xx - cx[o])
        lash = np.where(near[..., None], lay["eyes_open"], 0).astype(np.float32)
        if f"lid_{k}" in lay:                   # the split's lid layer (the upper lash) goes back on its eye
            lash = L.over([lash, lay[f"lid_{k}"]])
        layers[f"eyelash_{k}"] = lash
    layers["mouth_line"], layers["mouth_inside"], layers["face_skin"] = lay["mouth_closed"], lay["mouth_open"], lay["head"]
    hidden_lids = [n for n in ("eyes_half", "eyes_closed") if n in lay]
    for n in hidden_lids + (["mouth_half"] if "mouth_half" in lay else []):
        layers[n] = lay[n]
    for n, a in layers.items():
        L.save(a, out / f"{n}.png")
    item = lambda n: {"name": n, "png": f"{n}.png"}
    face_order = [f"brow_{k}" for k in sides] + [f"eyelash_{k}" for k in sides] + [f"iris_{k}" for k in sides] + \
        [f"eye_white_{k}" for k in sides] + ["mouth_line", "face_skin"]
    head = {"name": "Head", "group": [
        {"name": "Hair", "group": [item("hair_front")]},
        {"name": "Lids", "hidden": True, "group": [item(n) for n in hidden_lids]},
        {"name": "Mouth", "hidden": True, "group": [item(n) for n in ("mouth_half", "mouth_inside") if n in layers]},
        {"name": "Face", "group": [item(n) for n in face_order if n in layers]}]}
    head["group"] = [g for g in head["group"] if g["group"]]
    in_head = set(FACE) | {"hair_front"} | {n for n in rig["layers"] if n.startswith(("iris_", "eye_white_", "brow_", "lid_"))}
    tree, used, cur = [], set(), None
    for n in rig["layers"]:
        if n in in_head:
            if "Head" not in used:
                tree.append(head)
                used.add("Head")
            cur = None
            continue
        c = cat(n)
        if cur is None or cur["cat"] != c:
            fname = c if c not in used else f"{c} back"
            used.add(fname)
            cur = {"name": fname, "group": [], "cat": c}
            tree.append(cur)
        cur["group"].append(item(n))
    for t in tree:
        t.pop("cat", None)
    man = {"width": W, "height": H, "ids": "ids.json", "layers": tree}
    (out / "manifest.json").write_text(json.dumps(man, indent=1), encoding="utf-8")
    if str(HERE) not in sys.path:
        sys.path.insert(0, str(HERE))
    import psd_write
    psd = out / f"{name}_cubism.psd"
    psd_write.write_manifest(out / "manifest.json", psd)
    doc = psd_write.read(psd)
    pix = [r for r in doc["records"] if not r["section"]]
    names = [r["name"] for r in pix]
    hidden = {r["name"] for r in doc["records"] if r["hidden"]}
    comp = doc["merged"].astype(np.float32)
    A = S[..., 3] > 127
    cA = comp[..., 3] > 127
    iou = float((A & cA).sum() / max((A | cA).sum(), 1))
    d = np.abs(comp[..., :3] * (comp[..., 3:4] / 255) - S[..., :3] * (S[..., 3:4] / 255)).max(-1)
    px40 = float(((d > 40) & (A | cA)).sum() / max((A | cA).sum(), 1))
    G = L.gate
    drawn = lambda n: n in layers and bool((layers[n][..., 3] > 8).any())
    gates = [G("cubism.composite_iou", round(iou, 4), 0.99, iou >= 0.99),
             G("cubism.composite_px40", round(px40, 4), 0.005, px40 <= 0.005),
             G("cubism.layers", len(pix), 100, len(pix) <= 100),
             G("cubism.names", len(set(names)), len(names), len(set(names)) == len(names)),
             G("cubism.format", f"v{doc['version']} {doc['depth']}bit mode{doc['mode']}", "v1 8bit mode3",
               (doc["version"], doc["depth"], doc["mode"]) == (1, 8, 3)),
             G("cubism.mouth_hidden", "Mouth" in hidden, True, "Mouth" in hidden),
             G("cubism.face_parts", sorted(n for n in layers if n in face_order or n == "mouth_inside"),
               "eyes, brows, mouth",
               all(any(n.startswith(p) and drawn(n) for n in layers) for p in ("eye_white", "iris", "eyelash", "brow", "mouth_line"))
               and drawn("mouth_inside"))]
    ok = all(g["pass"] for g in gates)
    rep = {"schema": "gate/1", "tool": "cubism_psd", "pass": ok, "gates": gates, "psd": psd.name}
    (out / "cubism.gate.json").write_text(json.dumps(rep, indent=1), encoding="utf-8")
    return rep


def selftest() -> int:
    """A synthetic front figure with a face to move through layer_split's split, then grouped."""
    np = _np()
    L = ls()
    checks = {}
    with tempfile.TemporaryDirectory() as td:
        t = Path(td)
        src, fills = L.synth("front", face=True)
        keyed, fj = L.write_case(t / "in", src, fills)
        rep_s = L.split(keyed, fj, t / "layers", overlap=10)
        checks["split_ok"] = rep_s["pass"]
        rep = build(t / "layers", fj, t / "cub", "Synth")
        g = {x["name"]: x for x in rep["gates"]}
        failing = {k: v for k, v in g.items() if not v["pass"]}
        if failing:
            print(json.dumps(failing, default=str), file=sys.stderr)
        checks["gates"] = rep["pass"]
        checks["gates_carry_margin"] = all("margin" in g[n] for n in ("cubism.composite_iou", "cubism.composite_px40", "cubism.layers"))
        import psd_write
        tr = psd_write.tree(psd_write.read(t / "cub" / "Synth_cubism.psd"))
        top = [n["name"] for n in tr]
        grp = lambda items, name: {n["name"] for n in next(x for x in items if x["name"] == name)["group"]}
        checks["folders"] = top[:2] == ["Arms", "Body"] and "Head" in top and "Legs" in top and "Hair back" in top
        checks["pelvis_in_body"] = "pelvis" in grp(tr, "Body") | grp(tr, "Body back") if "Body back" in top else "pelvis" in grp(tr, "Body")
        checks["legs_hold_only_legs"] = all(n.startswith(("leg_", "foot_")) for n in grp(tr, "Legs"))
        head = next(n for n in tr if n["name"] == "Head")["group"]
        fn = grp(head, "Face")
        checks["eyes_split"] = {"eye_white_R", "eye_white_L", "iris_R", "iris_L", "eyelash_R", "eyelash_L", "brow_R", "brow_L",
                                "mouth_line", "face_skin"} <= fn and "face" not in fn
        checks["hidden_states"] = grp(head, "Mouth") == {"mouth_half", "mouth_inside"} and grp(head, "Lids") == {"eyes_half", "eyes_closed"}
        # the same layers as the Unity route, not a second cut
        same = lambda a, b: bool(np.array_equal(np.asarray(L.load(t / "cub" / a)), np.asarray(L.load(t / "layers" / b))))
        lash = L.load(t / "cub" / "eyelash_R.png")[..., 3] + L.load(t / "cub" / "eyelash_L.png")[..., 3]
        checks["shares_the_split_layers"] = same("iris_R.png", "iris_R.png") and same("eye_white_L.png", "eye_white_L.png") \
            and same("face_skin.png", "head.png") and same("mouth_inside.png", "mouth_open.png") \
            and bool(np.abs(lash - np.maximum.reduce([L.load(t / "layers" / f"{n}.png")[..., 3]
                                                      for n in ("eyes_open", "lid_R", "lid_L")])).max() < 1.5)
        # a split without eye layers (no blank face that passed) is refused, exit 1
        plain = {k: v for k, v in fills.items() if k != "face_blank"}
        keyed2, fj2 = L.write_case(t / "in2", src, plain)
        L.split(keyed2, fj2, t / "layers2", overlap=10)
        import contextlib
        import io
        with contextlib.redirect_stderr(io.StringIO()):
            checks["no_eye_layers_refused"] = main([str(t / "layers2"), "--fills", str(fj2), "--out", str(t / "cub2")]) == 1
        contract_out("selftest.gate.json", rep)
    ok = all(checks.values())
    print(json.dumps({"checks": checks, "pass": ok}))
    return 0 if ok else 2


def contract_out(name: str, doc: dict) -> None:
    """Hand a sample to tools/check-contracts.py when it asks (UNITY_DEV_CONTRACT_OUT)."""
    d = os.environ.get("UNITY_DEV_CONTRACT_OUT")
    if not d:
        return
    p = Path(d) / f"cubism_psd__{name}"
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
    ap = UsageParser(prog="cubism_psd.py", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("layers", type=Path, help="layer_split.py split's output folder (rig2d.json and the PNGs)")
    ap.add_argument("--fills", type=Path, required=True, help="the fills.json the layers were split from (names the keyed source)")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--name", default="Character")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args(argv)
    if a.selftest:
        return selftest()
    for p in (a.layers / "rig2d.json", a.fills):
        if not p.is_file():
            ap.error(f"not found: {p}")
    try:
        rep = build(a.layers, a.fills, a.out, a.name)
    except ls().Refused as e:
        print(f"cubism_psd.py: refused: {e}", file=sys.stderr)
        return 1
    print(json.dumps({"pass": rep["pass"], "psd": str(a.out / rep["psd"]),
                      "gates": {g["name"]: g["value"] for g in rep["gates"]}}))
    return 0 if rep["pass"] else 2


if __name__ == "__main__":
    sys.exit(main())
