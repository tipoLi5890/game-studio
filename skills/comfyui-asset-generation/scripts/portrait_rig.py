#!/usr/bin/env python3
"""A character picture kept in the pose it was drawn in, made to breathe, sway, blink and talk:
the standing portrait of a versus screen, a dialogue bust, a title card. Nothing is cut apart and
nothing is redrawn but the eyes and the mouth, so a three-quarter view, a raised arm or a held
racket are all fine. For a figure that walks or waves, use layer_split.py.

  portrait_rig.py fills CONCEPT.png --head-box X0,Y0,X1,Y1 --out DIR [--seeds 1,2,3]
                        [--no-half] [--no-mouth] [--server URL] [--keep-loaded]
  portrait_rig.py rig DIR/source_keyed.png --fills DIR/fills.json --out LAYERS
                        [--psb NAME.psb] [--depth DEPTH_DIR/depth.npy] [--neck X,Y] [--hips X,Y]
                        [--shift 0.025]
  portrait_rig.py --selftest          offline: a synthetic figure, a pass and a fail per gate

fills   the head crop (--head-box: a square round the head, hair and chin, image pixels) edited
        by Qwen-Image-Edit-2511 through layer_split.py's own jobs: eyes_closed, mouth_open and,
        unless --no-half, eyes_half and mouth_half. Gates as there: fill.aligned, fill.iou,
        fill.inside, fill.changed; a half state is `usable` by fill.between. A failed eyes_closed
        fails the run (exit 2); a failed mouth or half state only drops that state.
rig     layers, top first: eyes_open, eyes_half, eyes_closed, mouth_closed, mouth_half,
        mouth_open (each a patch: where the eyes_closed and mouth_open fills differ from each
        other, so a crop the model redrew in its own line still gives two clean patches; a
        fill's patch fades in at its edge), body (the whole
        picture, painted skin under the patches). Bones: hips at the figure's foot, chest, head
        (pivot: --neck, else under the head box), face (the patches) and, with a depth map that
        passed its gate, head_fwd: the head's vertices lean on it by their depth, so a head turn
        moves the face more than its outline. The body is one mesh weighted smoothly up its
        axis: the breath and the sway bend it, they do not hinge it. rig2d.json (rig2d/1) carries
        `face` {head_w, max_shift, parallax, gaze: []}; AutoRig2D and FaceDriver2D read it as
        they read layer_split.py's.
gates   portrait.composite (the shown layers put back differ from the source by more than 40 on
        <= 0.005 of it), portrait.swap_visible (every hidden state changes >= 0.03 of its patch
        by more than 40: a fill that changed nothing is no state), portrait.face_under (a patch shifted by max_shift uncovers old feature on
        <= 0.02 of it), portrait.mesh_cover (0 solid pixels outside the meshes).

Exit: 0 every gate passed; 2 a gate failed (the files are written); 3 an unreadable input or a
failed job; 1 a usage error or a failed selftest. Needs numpy, scipy, Pillow; fills needs the
ComfyUI server of comfy_asset_client.py.
"""
import argparse
import json
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
COMPOSITE_MAX = 0.005
SWAP_MIN = 0.03
UNDER_MAX = 0.02
STATES = (("eyes", "open", "eyes_open", None), ("eyes", "half", "eyes_half", "eyes_half"),
          ("eyes", "closed", "eyes_closed", "eyes_closed"), ("mouth", "closed", "mouth_closed", None),
          ("mouth", "half", "mouth_half", "mouth_half"), ("mouth", "open", "mouth_open", "mouth_open"))
HALF_OF = {"eyes_half": "eyes_closed", "mouth_half": "mouth_open"}


def ls():
    sys.path.insert(0, str(HERE))
    import layer_split
    return layer_split


def parse_xy(text, n):
    v = [float(x) for x in text.split(",")]
    if len(v) != n:
        raise ValueError(f"{text!r}: {n} numbers wanted")
    return v


# ------------------------------------------------------------------------------------- fills
def cmd_fills(a) -> int:
    L = ls()
    np = L._np()
    from PIL import Image
    fsm = L.fs()
    out = a.out
    (out / "raw").mkdir(parents=True, exist_ok=True)
    rgb = np.asarray(Image.open(a.concept).convert("RGB")).astype(np.float32)
    H, W = rgb.shape[:2]
    key = L.key_colour(rgb)
    src = L.key_rgba(a.concept, out / "source_keyed.png", key)
    S = L.load(src)
    A = S[..., 3] > 127
    box = [int(round(v)) for v in parse_xy(a.head_box, 4)]
    side = max(box[2] - box[0], box[3] - box[1])
    box = [box[0], box[1], box[0] + side, box[1] + side]
    cac = L.client_mod()
    base = cac.resolve_server(a.server, cac.load_config(cac.DEFAULT_CONFIG))
    names = ["eyes_closed"] + ([] if a.no_mouth else ["mouth_open"]) + \
        ([] if a.no_half else ["eyes_half"] + ([] if a.no_mouth else ["mouth_half"]))
    doc = {"tool": "portrait_rig", "canvas": [W, H], "key": [round(float(v), 1) for v in key], "head_box": box,
           "edit_size": L.EDIT_SIZE, "source": src.name, "fills": {}}
    inbox = np.zeros_like(A)
    inbox[max(box[1], 0):box[3], max(box[0], 0):box[2]] = True
    seeds = [int(s) for s in a.seeds.split(",")]
    sq, square = L.pad_square(rgb, box, key)
    for name in names:
        full = HALF_OF.get(name)
        if full and not doc["fills"].get(full, {}).get("pass"):
            print(json.dumps({"fill": name, "skipped": f"no {full} fill that passed"}), flush=True)
            continue
        rec = None
        for seed in seeds:
            raw, job = L.submit_fill(name, sq, L.PROMPTS[name] + L.KEEP, seed, base, a, out)
            placed = L.place(L.load(L.key_rgba(raw, out / "raw" / f"{name}_s{seed}_keyed.png", key)), square, W, H)
            gs = L.fill_gates(name, placed, S, A, box)
            usable = None
            if full:
                bg, usable = fsm.between(placed, L.load(out / f"{full}.png"), S, A & inbox, L.HALF_CHANGED_MIN,
                                         L.HALF_BETWEEN_MIN, max(2, int(round(0.012 * side))))
                gs += bg
            passed = all(g["pass"] for g in gs)
            rec = {"png": f"{name}.png", "raw": f"raw/{name}_s{seed}.png", "seed": seed, "box": box, "pass": passed,
                   "gates": gs, "record": L.fill_verdict(job, passed)}
            if full:
                rec["usable"] = bool(passed and usable)
            print(json.dumps({"fill": name, "seed": seed, "pass": passed, "usable": rec.get("usable"),
                              "gates": {g["name"]: g["value"] for g in gs}}), flush=True)
            if passed and usable is not False:
                break
        L.save(placed, out / f"{name}.png")
        doc["fills"][name] = rec
        (out / "fills.json").write_text(json.dumps(doc, indent=1), encoding="utf-8")
    if not a.keep_loaded:
        try:
            cac.free_models(base)
        except Exception:
            pass
    ok = bool(doc["fills"].get("eyes_closed", {}).get("pass"))
    dropped = [n for n in names if n != "eyes_closed" and not (doc["fills"].get(n, {}).get("pass")
                                                             and doc["fills"][n].get("usable", True))]
    print(json.dumps({"fills": str(out / "fills.json"), "pass": ok, "dropped": dropped}))
    return 0 if ok else 2


# --------------------------------------------------------------------------------------- rig
def patches(S, F, box, A, grow):
    """The eye patch and the mouth patch. An edit model redraws the whole crop in its own line,
    so a fill is not compared with the source: the eyes_closed and mouth_open fills are compared
    with each other, where the redrawn line cancels and the eyes and the mouth are what differs.
    Of the pieces (opened 2 px, closed, at least 0.15 of the largest) those above the widest gap
    down the face are the eyes, the largest below it the mouth; a half state adds what it changes
    near its own patch, and the mouth takes the rest of the picture's own mouth. With no mouth
    fill the eyes are what eyes_closed changes against the source. -> {eyes, mouth?}, grown."""
    L = ls()
    np, ndi = L._np(), L._ndi()
    x0, y0, x1, y1 = box
    inb = np.zeros(A.shape, bool)
    inb[max(y0, 0):y1, max(x0, 0):x1] = True

    def diff(a, b, it=2):
        d = (np.abs(a[..., :3] - b[..., :3]).max(-1) > 40) & (a[..., 3] > 127) & (b[..., 3] > 127) & inb & A
        return ndi.binary_closing(ndi.binary_opening(d, iterations=it), iterations=3)
    out = {}
    if "mouth_open" in F:
        d = diff(F["eyes_closed"], F["mouth_open"])
        lab, n = ndi.label(d)
        if n < 2:
            raise L.Refused("the eyes_closed and mouth_open fills do not differ in two places: the eyes and the "
                            "mouth cannot be told apart (look at the fills; --no-mouth rigs the eyes alone)")
        size = ndi.sum(d, lab, range(1, n + 1))
        keep = [k + 1 for k in range(n) if size[k] >= 0.15 * size.max()]
        if len(keep) < 2:
            raise L.Refused("the eyes_closed and mouth_open fills differ in one place only: look at the fills")
        cy = {k: ndi.center_of_mass(lab == k)[0] for k in keep}
        by_y = sorted(keep, key=lambda k: cy[k])
        cut = max(range(1, len(by_y)), key=lambda i: cy[by_y[i]] - cy[by_y[i - 1]])     # the widest gap down the face
        low = max(by_y[cut:], key=lambda k: size[k - 1])       # an open jaw moves the chin line too: the mouth is the largest
        out["mouth"] = lab == low
        out["eyes"] = np.isin(lab, by_y[:cut])
        for half, other, c in (("eyes_half", "mouth_open", "eyes"), ("mouth_half", "eyes_closed", "mouth")):
            if half in F:
                out[c] |= diff(F[half], F[other]) & ndi.binary_dilation(out[c], iterations=2 * grow)
        # the picture's own mouth can reach past what the fills change (a wide smile under a
        # small redrawn mouth): the rest of it, off the skin's colour and joined to the patch,
        # belongs to the patch, or its end stays on the body under an open mouth
        # a spur off the mouth (the nostril's redrawn line) is not mouth: only its body is kept
        body = ndi.binary_opening(out["mouth"], iterations=max(2, grow // 2))
        m = ndi.binary_dilation(L.largest(body, keep_frac=0.2), iterations=max(2, grow // 2)) & out["mouth"] \
            if body.any() else out["mouth"]
        out["mouth"] = m
        xs = np.nonzero(m.any(0))[0]
        near = ndi.binary_dilation(m, iterations=max(grow, (xs[-1] - xs[0] + 1) // 2)) & A & inb
        ring = near & ~ndi.binary_dilation(m, iterations=grow)
        if ring.any():
            skin = np.median(S[ring][:, :3], axis=0)
            own = near & (np.abs(S[..., :3] - skin).max(-1) > 30) \
                & (np.abs(S[..., :3] - F["mouth_open"][..., :3]).max(-1) > 40)
            lab, _ = ndi.label(own | ndi.binary_dilation(m, iterations=2), structure=np.ones((3, 3)))
            out["mouth"] = m | (own & np.isin(lab, np.unique(lab[m])))
    else:
        d = diff(F["eyes_closed"], S, 3)
        out["eyes"] = L.largest(d, keep_frac=0.2) if d.any() else d
    if not out["eyes"].any():
        raise L.Refused("the eyes_closed fill changes nothing that reads as eyes")
    out = {c: ndi.binary_dilation(m, iterations=grow) & A for c, m in out.items()}
    if "mouth" in out:
        out["mouth"] &= ~ndi.binary_dilation(out["eyes"], iterations=2)
    return out


def rig(src_path, fills_path, out, psb=None, depth=None, neck=None, hips=None, shift=0.025, fault=None):
    L = ls()
    np, ndi = L._np(), L._ndi()
    fsm = L.fs()
    doc = json.loads(Path(fills_path).read_text(encoding="utf-8"))
    fd = Path(fills_path).parent
    S = L.load(src_path)
    H, W = S.shape[:2]
    if [W, H] != doc["canvas"]:
        raise L.Refused(f"the picture is {W}x{H}; the fills were made for {doc['canvas']}")
    A = S[..., 3] > 127
    box = doc["head_box"]
    side = box[2] - box[0]
    yy, xx = np.mgrid[:H, :W]
    notes = []

    def usable(k):
        r = doc["fills"].get(k)
        return bool(r and r.get("pass") and r.get("usable", True) and (fd / r["png"]).is_file())
    F = {k: L.load(fd / doc["fills"][k]["png"]) for k in doc["fills"] if usable(k)}
    if "eyes_closed" not in F:
        raise L.Refused("no eyes_closed fill that passed: run fills first")
    states = [st for st in STATES if st[3] is None or st[3] in F]
    if not any(st[0] == "mouth" and st[3] for st in states):
        states = [st for st in states if st[0] != "mouth"]
        notes.append("no mouth fill: the mouth stays as drawn")
    for half in HALF_OF:
        if half not in F and HALF_OF[half] in F:
            notes.append(f"no usable {half}: that swap has two states")
    grow = max(4, int(round(0.012 * side)))
    cat = patches(S, {k: v for k, v in F.items() if any(st[3] == k for st in states)}, box, A, grow)
    U = np.zeros_like(A)
    for m in cat.values():
        U |= m
    # ---- bones: hips at the figure's foot, chest, head; the axis they share
    rows = np.nonzero(A.any(1))[0]
    y_bot = int(rows[-1])
    if hips is None:
        band = A[max(y_bot - int(0.08 * (y_bot - rows[0])), 0):y_bot + 1]
        hips = (float(np.nonzero(band.any(0))[0].mean()), float(y_bot))
    if neck is None:
        neck = ((box[0] + box[2]) / 2, box[3] - 0.1 * side)
    hips, neck = np.array(hips, float), np.array(neck, float)
    chest = hips + 0.55 * (neck - hips)
    top = np.array([neck[0], float(box[1]) + 0.06 * side])
    bones = [{"name": "hips", "parent": "", "hx": hips[0], "hy": hips[1], "tx": chest[0], "ty": chest[1]},
             {"name": "chest", "parent": "hips", "hx": chest[0], "hy": chest[1], "tx": neck[0], "ty": neck[1]},
             {"name": "head", "parent": "chest", "hx": neck[0], "hy": neck[1], "tx": top[0], "ty": top[1]}]
    ey = np.nonzero(cat["eyes"].any(1))[0]
    fy = float(ey.mean()) if len(ey) else float(box[1] + 0.5 * side)
    bones.append({"name": "face", "parent": "head", "hx": neck[0], "hy": fy, "tx": neck[0], "ty": fy - 0.15 * side})
    dfield, why = L.depth_field(depth, (H, W))
    if depth is not None and dfield is None:
        notes.append(f"--depth not used ({why}): the head turns as one piece")
    head_w = float(side) / 1.2
    max_shift = max(1, int(round(shift * head_w)))
    par = []
    if dfield is not None:
        bones.append({"name": "head_fwd", "parent": "head", "hx": neck[0], "hy": (neck[1] + top[1]) / 2,
                      "tx": top[0], "ty": top[1]})
        par.append({"bone": "head_fwd", "k": 1.0})
    k_face = round(float(np.median(dfield[cat["eyes"]])), 3) if dfield is not None and cat["eyes"].any() else 1.0
    par.append({"bone": "face", "k": k_face})
    bidx = {b["name"]: i for i, b in enumerate(bones)}
    # ---- the body: the whole picture, skin under the patches
    ring = ndi.binary_dilation(U, iterations=max(6, grow * 2)) & ~ndi.binary_dilation(U, iterations=2) & A
    skin = None
    if ring.sum() >= 20:
        ref = np.median(S[ring][:, :3], 0)
        skin = A & (np.abs(S[..., :3] - ref).max(-1) <= 40)
    body_img, up = (S.copy(), {"method": "none"}) if fault == "underpaint" else fsm.underpaint(S, U, None, skin)
    parts = {"body": {"mask": A, "img": body_img}}
    for c, label, lay, fill in states:
        parts[lay] = {"mask": cat[c], "img": S if fill is None else F[fill], "hidden": fill is not None,
                      "bones": ["face"]}
    order = [st[2] for st in states] + ["body"]
    out.mkdir(parents=True, exist_ok=True)
    layers, rig_parts, man = {}, [], []
    for name in order:
        p = parts[name]
        a_ = np.zeros((H, W, 4), np.float32)
        m = p["mask"] & (p["img"][..., 3] > 127)
        a_[m] = p["img"][m]
        if p.get("hidden"):               # a fill's skin is a shade off the picture's: the patch fades in
            a_[..., 3] = np.where(m, 255 * np.clip(ndi.distance_transform_edt(m) / max(2.0, grow / 2), 0, 1), 0)
        layers[name] = a_
        L.save(a_, out / f"{name}.png")
        man.append({"name": name, "png": f"{name}.png", "hidden": bool(p.get("hidden", False))})
        if name != "body":
            rig_parts.append(L.mesh_for(name, a_[..., 3] > 8, p, bones, bidx))
            continue
        # one mesh, three influences up the axis (hips, chest, head), the two largest kept; the
        # head's own vertices lean on head_fwd by their depth instead
        g = L.mesh_for(name, a_[..., 3] > 8, {"bones": ["hips"]}, bones, bidx, step=30)
        V = np.array(g["verts"], float).reshape(-1, 2)
        ax = neck - hips
        ln = float(np.linalg.norm(ax))
        t = ((V - hips) @ (ax / max(ln, 1e-6))) / max(ln, 1e-6)          # 0 at the hips, 1 at the neck
        sm = lambda f: np.clip(f, 0, 1) ** 2 * (3 - 2 * np.clip(f, 0, 1))
        fc = sm((t - 0.2) / 0.5)                                         # hips -> chest over the trunk
        band = 0.12 * side / max(ln, 1e-6)
        fh = sm((t - (1 - band)) / (2 * band))                           # chest -> head across the neck
        names = ["hips", "chest", "head"] + (["head_fwd"] if dfield is not None else [])
        bw = []
        for i in range(len(V)):
            w3 = [(0, (1 - fc[i])), (1, fc[i] * (1 - fh[i])), (2, fc[i] * fh[i])]
            if dfield is not None and fh[i] > 0.98:
                d = float(dfield[min(H - 1, max(0, int(round(V[i, 1])))), min(W - 1, max(0, int(round(V[i, 0]))))])
                e = float(np.clip((V[i, 0] - box[0]) / (0.12 * side), 0, 1) * np.clip((box[2] - V[i, 0]) / (0.12 * side), 0, 1))
                d *= e                                                   # nothing outside the head box leans
                bw += [2, round(1 - d, 4), 3, round(d, 4)]
                continue
            w3.sort(key=lambda q: -q[1])
            tot = w3[0][1] + w3[1][1]
            bw += [w3[0][0], round(float(w3[0][1] / tot), 4), w3[1][0], round(float(1 - w3[0][1] / tot), 4)]
        rig_parts.append({"name": name, "bones": names, "verts": g["verts"], "indices": g["indices"], "bw": bw})
    # ---- gates
    gates = []
    shown = [n for n in order if not parts[n].get("hidden")]
    comp = L.over([layers[n] for n in reversed(shown)])
    both = (comp[..., 3] > 127) & A
    px40 = float(((np.abs(comp[..., :3] - S[..., :3]).max(-1) > 40) & both).sum() + ((comp[..., 3] > 127) != A).sum()) / max(A.sum(), 1)
    gates.append(L.gate("portrait.composite", round(px40, 4), COMPOSITE_MAX, px40 <= COMPOSITE_MAX))
    worst = 1.0                           # the least share of its patch a hidden state changes
    for c, label, lay, fill in states:
        if fill is None:
            continue
        seen_ = (layers[lay][..., 3] > 127) & (np.abs(layers[lay][..., :3] - S[..., :3]).max(-1) > 40)
        worst = min(worst, float(seen_.sum() / max(cat[c].sum(), 1)))
    gates.append(L.gate("portrait.swap_visible", round(worst, 4), SWAP_MIN, worst >= SWAP_MIN))
    # a patch shifted by max_shift: the old feature it uncovers on the body
    drawn = np.zeros_like(A)
    for c, label, lay, fill in states:
        if fill:
            drawn |= cat[c] & (np.abs(F[fill][..., :3] - S[..., :3]).max(-1) > 40)
    old = drawn & (np.abs(body_img[..., :3] - S[..., :3]).max(-1) <= 40) & (np.abs(S[..., :3] - (ref if skin is not None else 0)).max(-1) > 40)
    seen = np.zeros_like(A)
    for dx, dy in ((max_shift, 0), (-max_shift, 0), (0, max_shift), (0, -max_shift)):
        seen |= old & ~fsm.shifted(U, dx, dy)
    under = float(seen.sum() / max(U.sum(), 1))
    gates.append(L.gate("portrait.face_under", round(under, 4), UNDER_MAX, under <= UNDER_MAX, underpaint=up))
    miss = 0
    for g in rig_parts:
        pts = np.array(g["verts"], float).reshape(-1, 2)
        tris = np.array(g["indices"]).reshape(-1, 3)
        miss += int(((layers[g["name"]][..., 3] > 127) & ~L.tri_cover(pts, tris, (H, W))).sum())
    gates.append(L.gate("portrait.mesh_cover", miss, 0, miss == 0))
    ok = all(g["pass"] for g in gates)
    rig_doc = {"schema": "rig2d/1", "tool": "portrait_rig", "view": "front", "facing": "front", "width": W, "height": H,
               "y_down": True, "sides": [], "layers": order,
               "bones": [{k: (round(float(v), 2) if k not in ("name", "parent") else v) for k, v in b.items()} for b in bones],
               "parts": rig_parts,
               "swaps": [{"category": c, "labels": [st[1] for st in states if st[0] == c],
                          "layers": [st[2] for st in states if st[0] == c]} for c in ("eyes", "mouth") if c in cat],
               "joints": [], "props": [],
               "face": {"head_w": round(head_w, 1), "max_shift": max_shift, "parallax": par, "gaze": []}}
    (out / "rig2d.json").write_text(json.dumps(rig_doc), encoding="utf-8")
    (out / "manifest.json").write_text(json.dumps({"width": W, "height": H, "ids": "ids.json", "layers": man}, indent=1),
                                       encoding="utf-8")
    rep = {"schema": "gate/1", "tool": "portrait_rig", "pass": ok, "gates": gates, "notes": notes}
    (out / "portrait.gate.json").write_text(json.dumps(rep, indent=1), encoding="utf-8")
    L.save(comp, out / "composite.png")
    if psb:
        import psd_write
        psd_write.write_manifest(out / "manifest.json", out / psb)
    return rep


# ---------------------------------------------------------------------------------- selftest
def selftest() -> int:
    L = ls()
    np = L._np()
    checks = {}
    src, fills = L.synth("front", face=True)
    H, W = src.shape[:2]
    A = src[..., 3] > 127
    box = L.head_box(A, W, H)
    with tempfile.TemporaryDirectory() as td:
        t = Path(td)

        def case(tag, keep, **kw):
            d = t / tag
            d.mkdir()
            L.save(src, d / "source_keyed.png")
            doc = {"tool": "portrait_rig", "canvas": [W, H], "head_box": box, "fills": {}}
            for k in keep:
                L.save(fills[k], d / f"{k}.png")
                doc["fills"][k] = {"png": f"{k}.png", "pass": True, **({"usable": True} if k in HALF_OF else {})}
            (d / "fills.json").write_text(json.dumps(doc), encoding="utf-8")
            rep = rig(d / "source_keyed.png", d / "fills.json", d / "out", **kw)
            return rep, {g["name"]: g for g in rep["gates"]}, json.loads((d / "out" / "rig2d.json").read_text(encoding="utf-8"))
        rep, g, r = case("full", ["eyes_closed", "mouth_open", "eyes_half", "mouth_half"])
        checks["gates"] = bool(rep["pass"] and all("margin" in x for x in g.values()))
        checks["layers"] = r["layers"] == ["eyes_open", "eyes_half", "eyes_closed", "mouth_closed", "mouth_half", "mouth_open", "body"]
        checks["swaps"] = [s["labels"] for s in r["swaps"]] == [["open", "half", "closed"], ["closed", "half", "open"]]
        checks["bones"] = [b["name"] for b in r["bones"]] == ["hips", "chest", "head", "face"] and \
            r["bones"][0]["hy"] > r["bones"][1]["hy"] > r["bones"][2]["hy"]
        body = next(p for p in r["parts"] if p["name"] == "body")
        bw = np.array(body["bw"]).reshape(-1, 4)
        V = np.array(body["verts"]).reshape(-1, 2)
        low, high = V[:, 1] > r["bones"][0]["hy"] - 20, V[:, 1] < r["bones"][2]["ty"] + 20
        w_of = lambda rows, b: np.where(bw[rows, 0] == b, bw[rows, 1], 0) + np.where(bw[rows, 2] == b, bw[rows, 3], 0)
        checks["weights"] = bool(np.abs(bw[:, 1] + bw[:, 3] - 1).max() < 1e-3 and w_of(low, 0).min() > 0.95
                                 and w_of(high, 2).min() > 0.95 and len(np.unique(np.round(w_of(slice(None), 1), 1))) > 4)
        checks["face_key"] = r["face"]["max_shift"] >= 1 and r["face"]["parallax"] == [{"bone": "face", "k": 1.0}] \
            and r["face"]["gaze"] == [] and r["schema"] == "rig2d/1"
        man = json.loads((t / "full" / "out" / "manifest.json").read_text(encoding="utf-8"))["layers"]
        checks["hidden"] = {m["name"] for m in man if m["hidden"]} == {"eyes_half", "eyes_closed", "mouth_half", "mouth_open"}
        rep2, g2, r2 = case("eyes_only", ["eyes_closed"])
        checks["eyes_only"] = bool(rep2["pass"] and r2["layers"] == ["eyes_open", "eyes_closed", "body"]
                                   and any("no mouth fill" in n for n in rep2["notes"]))
        rep3, g3, _ = case("under", ["eyes_closed", "mouth_open"], fault="underpaint", shift=0.08)
        checks["face_under_fails"] = bool(not g3["portrait.face_under"]["pass"] and g3["portrait.face_under"]["margin"] < 0)
        try:
            case("none", [])
            checks["needs_eyes"] = False
        except L.Refused:
            checks["needs_eyes"] = True
    print(json.dumps({"checks": checks, "pass": all(checks.values())}))
    return 0 if all(checks.values()) else 1


class UsageParser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        print(f"{self.prog}: error: {message}", file=sys.stderr)
        raise SystemExit(1)


def main(argv=None) -> int:
    ap = UsageParser(description=__doc__.split("\n\n")[0], formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--selftest", action="store_true")
    sub = ap.add_subparsers(dest="cmd", parser_class=UsageParser)
    f = sub.add_parser("fills")
    f.add_argument("concept", type=Path, help="the picture on its flat key field")
    f.add_argument("--head-box", required=True, help="X0,Y0,X1,Y1 round the head, hair and chin")
    f.add_argument("--out", type=Path, required=True)
    f.add_argument("--seeds", default="1,2,3")
    f.add_argument("--no-half", action="store_true")
    f.add_argument("--no-mouth", action="store_true")
    f.add_argument("--server")
    f.add_argument("--timeout", type=int, default=900)
    f.add_argument("--wait-idle", type=float, default=600)
    f.add_argument("--keep-loaded", action="store_true")
    r = sub.add_parser("rig")
    r.add_argument("keyed", type=Path)
    r.add_argument("--fills", type=Path, required=True)
    r.add_argument("--out", type=Path, required=True)
    r.add_argument("--psb")
    r.add_argument("--depth", type=Path)
    r.add_argument("--neck", help="X,Y: where the head pivots")
    r.add_argument("--hips", help="X,Y: where the figure pivots")
    r.add_argument("--shift", type=float, default=0.025, help="the head turn's largest shift, in head widths")
    a = ap.parse_args(argv)
    if a.selftest:
        return selftest()
    if not a.cmd:
        ap.error("a command is required: fills, rig or --selftest")
    L = ls()
    try:
        if a.cmd == "fills":
            return cmd_fills(a)
        rep = rig(a.keyed, a.fills, a.out, a.psb, a.depth, parse_xy(a.neck, 2) if a.neck else None,
                  parse_xy(a.hips, 2) if a.hips else None, a.shift)
    except L.Refused as e:
        print(f"portrait_rig.py: {e}", file=sys.stderr)
        return 1
    except (OSError, ValueError, L.JobFailed) as e:
        print(f"portrait_rig.py: {e}", file=sys.stderr)
        return 3
    print(json.dumps({"pass": rep["pass"], "out": str(a.out), "gates": {g["name"]: g["value"] for g in rep["gates"]},
                      "notes": rep["notes"]}))
    return 0 if rep["pass"] else 2


if __name__ == "__main__":
    sys.exit(main())
