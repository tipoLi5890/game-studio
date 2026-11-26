#!/usr/bin/env python3
"""A character picture kept in the pose it was drawn in, made to breathe, sway, blink and talk:
the standing portrait of a versus screen, a dialogue bust, a title card. Nothing is redrawn but
the eyes and the mouth, so a three-quarter view or a raised arm are fine; a held prop and the arm
that holds it can be cut out to move on their own. For a figure that walks or waves, use
layer_split.py.

  portrait_rig.py fills CONCEPT.png --head-box X0,Y0,X1,Y1 --out DIR [--seeds 1,2,3]
                        [--no-half] [--no-mouth] [--server URL] [--keep-loaded]
                        [--prop "racket=a blue tennis racket"] [--arm "swing=the bare arm at the left"]
                        [--parts-only]
  portrait_rig.py rig DIR/source_keyed.png --fills DIR/fills.json --out LAYERS
                        [--psb NAME.psb] [--depth DEPTH_DIR/depth.npy] [--neck X,Y] [--hips X,Y]
                        [--shift 0.025] [--prop NAME@GX,GY:TX,TY] [--arm NAME:SX,SY:EX,EY:WX,WY]
                        [--soft NAME:RX,RY:TX,TY | NAME:SX,SY:EX,EY:WX,WY] [--order A,B,C] [--sway 1.0]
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
parts   --prop / --arm (fills): matte_<name> (the prop painted one flat colour: its mask) and
        under_<name> (the picture without the part), each an edit of the one before. rig cuts a
        prop to part_<name> on a bone at its grip, an arm to part_<name> (one mesh bent along
        shoulder, elbow, wrist) and part_<name>_hand; the body takes the fill under them only.
        --soft cuts nothing: the body's vertices lean on a bone (a ponytail on a spring, or an arm
        bent in place when three points are given). A part with no usable fill falls back to
        that. rig2d.json `sway` lists what the idle turns. A state's layer is what it draws that
        the body does not (portrait.patch_skin, report only).
gates   portrait.composite (the shown layers put back differ from the source by more than 40 on
        <= 0.005 of it), portrait.swap_visible (every hidden state changes >= 0.03 of its patch
        by more than 40: a fill that changed nothing is no state), portrait.face_under (a patch shifted by max_shift uncovers old feature on
        <= 0.02 of it), portrait.mesh_cover (0 solid pixels outside the meshes); with parts,
        portrait.part_whole (>= 0.95: a prop's matte along its grip-to-tip line, an arm's line in
        its mask), portrait.part_under (a part swung to its limit uncovers itself, still drawn on
        the body, on <= 0.02 of it), portrait.part_order (the parts put back differ from the
        source by more than 40 on <= 0.02 of where they stand).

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
PART_WHOLE_MIN = 0.95
PART_ORDER_MAX = 0.02
MATTES = {"cyan": (0, 255, 255), "magenta": (255, 0, 255), "yellow": (255, 255, 0)}
RESERVED = ("upperarm", "forearm", "hand", "arm", "prop", "hips", "chest", "head", "face", "body", "eyes", "mouth",
            "hair", "lid", "iris", "brow")
PART_PROMPTS = {
    "matte": "Picture 1 shows a 2D character holding {what}. Redraw the same image with the whole of {what}, every "
             "part of it, painted one flat pure {colour} colour, a solid silhouette with no detail. Everything else "
             "stays exactly as it is. ",
    "noarm": "Picture 1 shows a 2D character. Redraw the same image with {what} completely removed from the shoulder "
             "to the fingertips: the body, the clothing and the hair behind it are drawn complete and closed where it "
             "covered them. Everything else stays. ",
}
SWAY = {"arm_a": (1.2, 3.1, 0.0), "arm_b": (1.6, 3.1, 0.15), "prop": (2.5, 2.3, 0.3), "soft": (1.5, 2.9, 0.1)}


def ls():
    sys.path.insert(0, str(HERE))
    import layer_split
    return layer_split


def parse_xy(text, n):
    v = [float(x) for x in text.split(",")]
    if len(v) != n:
        raise ValueError(f"{text!r}: {n} numbers wanted")
    return v


def part_name(name):
    """A part's name: its own word. The layered character's names carry rules of their own in
    Unity (a wrist that stays rigid, an arm the idle swings), so they are refused here."""
    n = name.strip().lower()
    if not n.isidentifier() or n.split("_")[0] in RESERVED:
        raise ValueError(f"{name!r}: a part is named by one plain word of its own (racket, swing, tail), "
                         f"not one of {', '.join(RESERVED)}")
    return n


def parse_parts(props, arms, softs):
    """--prop NAME@GX,GY:TX,TY (the grip and the far tip), --arm NAME:SX,SY:EX,EY:WX,WY (shoulder,
    elbow, wrist), --soft NAME:RX,RY:TX,TY (root and tip of what swings without being cut) or
    NAME:SX,SY:EX,EY:WX,WY (an arm bent in place: the elbow moves, the hand stays)."""
    out = {"prop": [], "arm": [], "soft": []}
    for t in props or []:
        n, _, pts = t.partition("@")
        g, _, tip = pts.partition(":")
        out["prop"].append({"name": part_name(n), "grip": parse_xy(g, 2), "tip": parse_xy(tip, 2)})
    for t in arms or []:
        f = t.split(":")
        if len(f) != 4:
            raise ValueError(f"{t!r}: NAME:SX,SY:EX,EY:WX,WY wanted")
        out["arm"].append({"name": part_name(f[0]), "pts": [parse_xy(x, 2) for x in f[1:]]})
    for t in softs or []:
        f = t.split(":")
        if len(f) not in (3, 4):
            raise ValueError(f"{t!r}: NAME:RX,RY:TX,TY wanted, or NAME:SX,SY:EX,EY:WX,WY for an arm that keeps its hand in place")
        out["soft"].append({"name": part_name(f[0]), "root": parse_xy(f[1], 2), "tip": parse_xy(f[2], 2),
                            **({"end": parse_xy(f[3], 2)} if len(f) == 4 else {})})
    names = [p["name"] for k in out for p in out[k]]
    if len(set(names)) != len(names):
        raise ValueError("two parts share a name")
    return out


def seg_dist(P, a, b):
    """Distance of each point to the segment a-b, and its place along it (0 at a, 1 at b, unclipped)."""
    import numpy as np
    a, b = np.asarray(a, float), np.asarray(b, float)
    u = b - a
    ln2 = max(float(u @ u), 1e-9)
    t = ((P - a) @ u) / ln2
    q = a + np.clip(t, 0, 1)[..., None] * u
    return np.linalg.norm(P - q, axis=-1), t


def turned(mask, pivot, deg):
    """The mask turned about a point (image pixels), nearest neighbour."""
    import numpy as np
    H, W = mask.shape
    yy, xx = np.mgrid[:H, :W]
    c, s_ = np.cos(np.radians(-deg)), np.sin(np.radians(-deg))
    x = pivot[0] + (xx - pivot[0]) * c - (yy - pivot[1]) * s_
    y = pivot[1] + (xx - pivot[0]) * s_ + (yy - pivot[1]) * c
    xi, yi = np.round(x).astype(int), np.round(y).astype(int)
    ok = (xi >= 0) & (xi < W) & (yi >= 0) & (yi < H)
    out = np.zeros_like(mask)
    out[ok] = mask[yi[ok], xi[ok]]
    return out


# ------------------------------------------------------------------------------------- fills
def part_fills(a, L, doc, rgb, S, A, key, base, out):
    """The fills of the parts a portrait moves on their own, each an edit of the whole picture.
    A prop: matte_<name> (the prop painted one flat colour, which gives its mask where it stands)
    and under_<name> (the picture without it). An arm: under_<name>, the picture so far without
    that arm. Each under_ fill is an edit of the one before it, so the last holds what is behind
    every part. fill.aligned gates each; a part whose fill fails is not cut by rig."""
    np = L._np()
    H, W = rgb.shape[:2]
    whole = [0, 0, W, H]
    seeds = [int(s) for s in a.seeds.split(",")]
    cur, last, parts = rgb, None, []
    far = lambda c: float(((np.abs(rgb - np.array(c, np.float32)).max(-1) < 90) & A).sum())
    colour = min((k for k in MATTES if np.abs(np.array(MATTES[k], float) - np.array(key, float)).max() > 120), key=lambda k: far(MATTES[k]))

    def one(tag, base_rgb, prompt, gate_it):
        sq, square = L.pad_square(base_rgb, whole, key)
        rec = placed = None
        for seed in seeds:
            raw, job = L.submit_fill(tag, sq, prompt + L.KEEP, seed, base, a, out)
            placed = L.place(L.load(L.key_rgba(raw, out / "raw" / f"{tag}_s{seed}_keyed.png", key)), square, W, H)
            gs = gate_it(placed)
            passed = all(g["pass"] for g in gs)
            rec = {"png": f"{tag}.png", "raw": f"raw/{tag}_s{seed}.png", "seed": seed, "pass": passed, "gates": gs,
                   "record": L.fill_verdict(job, passed)}
            print(json.dumps({"fill": tag, "seed": seed, "pass": passed, "gates": {g["name"]: g["value"] for g in gs}}), flush=True)
            if passed:
                break
        L.save(placed, out / f"{tag}.png")
        return rec, placed

    def aligned(placed):
        return [g for g in L.fill_gates("noarms", placed, S, A, whole) if g["name"] == "fill.aligned"]

    def matte_gate(placed):
        m = matte_mask(placed, S, MATTES[colour])
        share = float(m.sum() / max(A.sum(), 1))
        return [L.gate("fill.present", round(share, 4), 0.002, share >= 0.002)]
    for kind, items in (("prop", a.prop or []), ("arm", a.arm or [])):
        for t in items:
            name, _, what = t.partition("=")
            name = part_name(name)
            if not what.strip():
                raise ValueError(f"{t!r}: NAME=what it is, in words")
            rec = {"name": name, "kind": kind, "what": what.strip(), "base": last}
            if kind == "prop":
                rec["colour"] = colour
                rec["matte"], _ = one(f"matte_{name}", rgb, PART_PROMPTS["matte"].format(what=what.strip(), colour=colour), matte_gate)
                prompt = L.PROMPTS["noprops"].format(what=what.strip())
            else:
                prompt = PART_PROMPTS["noarm"].format(what=what.strip())
            rec["under"], placed = one(f"under_{name}", cur, prompt, aligned)
            rec["pass"] = bool(rec["under"]["pass"] and rec.get("matte", {"pass": True})["pass"])
            if rec["pass"]:
                last = rec["under"]["png"]
                cur = np.where(placed[..., 3:4] > 127, placed[..., :3], np.array(key, np.float32)[None, None, :])
            parts.append(rec)
            doc["parts"] = parts
            (out / "fills.json").write_text(json.dumps(doc, indent=1), encoding="utf-8")
    return parts


def matte_mask(matte, S, colour):
    """Where the matte fill is the matte colour and the picture is not."""
    L = ls()
    np, ndi = L._np(), L._ndi()
    c = np.array(colour, np.float32)
    m = (np.abs(matte[..., :3] - c).max(-1) < 110) & (matte[..., 3] > 127) & (np.abs(S[..., :3] - c).max(-1) >= 110) & (S[..., 3] > 127)
    return ndi.binary_closing(m, iterations=1) & (S[..., 3] > 127)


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
    L.require_stage("layer_fill")
    cac = L.client_mod()
    base = cac.resolve_server(a.server, cac.load_config(cac.DEFAULT_CONFIG))
    names = ["eyes_closed"] + ([] if a.no_mouth else ["mouth_open"]) + \
        ([] if a.no_half else ["eyes_half"] + ([] if a.no_mouth else ["mouth_half"]))
    doc = {"tool": "portrait_rig", "canvas": [W, H], "key": [round(float(v), 1) for v in key], "head_box": box,
           "edit_size": L.EDIT_SIZE, "source": src.name, "fills": {}}
    if a.parts_only:                      # the face fills are there: only the parts are made
        doc = json.loads((out / "fills.json").read_text(encoding="utf-8"))
        names = []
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
    parts = part_fills(a, L, doc, rgb, S, A, key, base, out) if (a.prop or a.arm) else []
    if not a.keep_loaded:
        try:
            cac.free_models(base)
        except Exception:
            pass
    ok = bool(doc["fills"].get("eyes_closed", {}).get("pass"))
    dropped = [n for n in names if n != "eyes_closed" and not (doc["fills"].get(n, {}).get("pass")
                                                             and doc["fills"][n].get("usable", True))]
    dropped += [p_["name"] for p_ in parts if not p_["pass"]]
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


def rig(src_path, fills_path, out, psb=None, depth=None, neck=None, hips=None, shift=0.025, fault=None,
        parts=None, order=None, sway=1.0):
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
    # ---- the body: the whole picture, skin under the patches
    ring = ndi.binary_dilation(U, iterations=max(6, grow * 2)) & ~ndi.binary_dilation(U, iterations=2) & A
    skin = None
    if ring.sum() >= 20:
        ref = np.median(S[ring][:, :3], 0)
        skin = A & (np.abs(S[..., :3] - ref).max(-1) <= 40)
    body_img, up = (S.copy(), {"method": "none"}) if fault == "underpaint" else fsm.underpaint(S, U, None, skin)
    # ---- the parts that move on their own: a held prop, the arm that holds it, its hand
    spec = parts or {"prop": [], "arm": [], "soft": []}
    pdoc = {p_["name"]: p_ for p_ in doc.get("parts", [])}
    good = [p_ for p_ in doc.get("parts", []) if p_.get("pass") and (fd / p_["under"]["png"]).is_file()]
    Und, held_back = None, None           # the fill behind every cut part; the first part left on the body
    P = np.stack([xx, yy], -1).astype(float)
    sm = lambda f: np.clip(f, 0, 1) ** 2 * (3 - 2 * np.clip(f, 0, 1))
    solid = lambda im: im[..., 3] > 127
    differs = lambda a_, b_: (np.abs(a_[..., :3] - b_[..., :3]).max(-1) > 40) | (solid(a_) != solid(b_))
    parts = {}
    soft = [dict(x, kind="soft") for x in spec["soft"]]
    cuts, sway_rows, whole_of, prop_all = [], [], {}, np.zeros_like(A)
    deg = lambda k: round(SWAY[k][0] * sway, 3)
    prop_m = {}
    for pr in spec["prop"]:
        rec, ln = pdoc.get(pr["name"]), float(np.linalg.norm(np.array(pr["tip"]) - np.array(pr["grip"])))
        m = None
        if rec in good and rec.get("matte") and (fd / rec["matte"]["png"]).is_file():
            m = matte_mask(L.load(fd / rec["matte"]["png"]), S, MATTES[rec["colour"]])
            lab, n = ndi.label(m, structure=np.ones((3, 3)))
            if n:                         # the pieces along the grip-to-tip line are the prop (a hand may part them); the rest is paint astray
                size = ndi.sum(m, lab, range(1, n + 1))
                g_, tp = np.array(pr["grip"], float), np.array(pr["tip"], float)
                near = seg_dist(P, g_ - 0.3 * (tp - g_), tp)[0] <= 0.3 * ln
                kept = np.isin(lab, [k + 1 for k in range(n) if size[k] >= 12 and (near & (lab == k + 1)).any()])
                whole_of[pr["name"]] = round(float(kept.sum() / max(m.sum(), 1)), 4)
                m = kept if whole_of[pr["name"]] >= PART_WHOLE_MIN else None
            else:
                whole_of[pr["name"]], m = 0.0, None
        if m is not None and held_back:   # each fill is an edit of the one before: this one lacks that part
            notes.append(f"{pr['name']}: its fill was made without {held_back}, which stays on the body; it is not cut")
            m = None
        elif m is None:
            notes.append(f"{pr['name']}: no fill that gives it whole; it is not cut and sways inside the body")
        if m is None:
            held_back = held_back or pr["name"]
            soft.append({"name": pr["name"], "root": pr["grip"], "tip": pr["tip"], "kind": "prop"})
            continue
        Und = L.load(fd / rec["under"]["png"])
        prop_m[pr["name"]] = m
        prop_all |= m
    arm_c = None
    for ar in spec["arm"]:
        name, (Sp, E, Wp) = ar["name"], [np.array(q, float) for q in ar["pts"]]
        rec = pdoc.get(name)
        bent = {"name": name, "root": ar["pts"][0], "tip": ar["pts"][1], "end": ar["pts"][2], "kind": "soft"}
        if rec not in good or held_back:
            notes.append(f"{name}: " + (f"its fill was made without {held_back}, which stays on the body"
                                         if rec in good else "no fill of the picture without it")
                         + "; it is not cut and bends in place")
            held_back = held_back or name
            soft.append(bent)
            continue
        Ua = L.load(fd / rec["under"]["png"])
        Ba = L.load(fd / rec["base"]) if rec.get("base") else S
        fore = float(np.linalg.norm(Wp - E))
        tiph = Wp + 0.6 * (Wp - E)
        d = np.minimum(np.minimum(seg_dist(P, Sp, E)[0], seg_dist(P, E, Wp)[0]), seg_dist(P, Wp, tiph)[0])
        t2 = seg_dist(P, E, Wp)[1]
        near_prop = ndi.binary_dilation(prop_all, iterations=2)
        D = (differs(Ba, Ua) & solid(Ba)) | (differs(S, Ua) & A & ~near_prop & (t2 >= 1))
        D = ndi.binary_closing(ndi.binary_opening(D & (d <= 0.55 * fore), iterations=2), iterations=3)
        lab, _ = ndi.label(D)
        region = ndi.binary_fill_holes(np.isin(lab, np.setdiff1d(np.unique(lab[(d <= 3) & D]), [0])))
        line = (np.minimum(seg_dist(P, Sp, E)[0], seg_dist(P, E, Wp)[0]) <= 0.7)
        whole_of[name] = round(float((line & region).sum() / max(line.sum(), 1)), 4)
        if whole_of[name] < PART_WHOLE_MIN:
            notes.append(f"{name}: the fill does not remove the whole arm along its line; it is not cut and bends in place")
            held_back = held_back or name
            soft.append(bent)
            continue
        Und = Ua
        ov = 8.0 / max(fore, 1.0)
        arm_img = np.where((solid(S) & ~near_prop)[..., None], S, Ba)
        hand = region & (t2 >= 1) & ~prop_all & A & (~near_prop | differs(S, Ua))
        bones += [{"name": f"{name}_a", "parent": "chest", "hx": Sp[0], "hy": Sp[1], "tx": E[0], "ty": E[1]},
                  {"name": f"{name}_b", "parent": f"{name}_a", "hx": E[0], "hy": E[1], "tx": Wp[0], "ty": Wp[1]},
                  {"name": f"{name}_c", "parent": f"{name}_b", "hx": Wp[0], "hy": Wp[1], "tx": tiph[0], "ty": tiph[1]}]
        parts[f"part_{name}"] = {"mask": region & (t2 < 1 + ov) & solid(arm_img), "img": arm_img, "bones": [f"{name}_a"],
                                 "arm": (Sp, E, Wp)}
        parts[f"part_{name}_hand"] = {"mask": hand, "img": S, "bones": [f"{name}_c"]}
        swing = deg("arm_a") + deg("arm_b")
        cuts.append({"name": name, "mask": parts[f"part_{name}"]["mask"] | hand, "pivot": Sp, "deg": swing,
                     "layers": [f"part_{name}_hand", f"part_{name}"]})
        sway_rows += [{"bone": f"{name}_a", "deg": deg("arm_a"), "period": SWAY["arm_a"][1], "phase": SWAY["arm_a"][2]},
                      {"bone": f"{name}_b", "deg": deg("arm_b"), "period": SWAY["arm_b"][1], "phase": SWAY["arm_b"][2]}]
        if arm_c is None:
            arm_c = (f"{name}_c", Sp, swing, cuts[-1])
    for pr in spec["prop"]:
        if pr["name"] not in prop_m:
            continue
        g_, tp = np.array(pr["grip"], float), np.array(pr["tip"], float)
        held = arm_c is not None
        bones.append({"name": pr["name"], "parent": arm_c[0] if held else "chest", "hx": g_[0], "hy": g_[1],
                      "tx": tp[0], "ty": tp[1]})
        parts[f"part_{pr['name']}"] = {"mask": prop_m[pr["name"]], "img": S, "bones": [pr["name"]]}
        cuts.append({"name": pr["name"], "mask": prop_m[pr["name"]], "pivot": g_, "deg": deg("prop"),
                     "layers": [f"part_{pr['name']}"]})
        if held:
            arm_c[3]["mask"] = arm_c[3]["mask"] | prop_m[pr["name"]]
        sway_rows.append({"bone": pr["name"], "deg": deg("prop"), "period": SWAY["prop"][1], "phase": SWAY["prop"][2]})
    # under a part, and 1 px round it, the body is the fill; everywhere else it stays the picture
    # (what shows through a racket's strings is the picture's own, so the figure at rest is the source)
    cut_all = np.zeros_like(A)
    for c_ in cuts:
        cut_all |= c_["mask"]
    behind = ndi.binary_dilation(cut_all, iterations=1)
    if cuts and fault != "behind":
        body_img = body_img.copy()
        body_img[behind] = Und[behind]
        # under a thin piece (a string, a strap) the picture on both sides is closer than the
        # fill's own tone: those pixels are the picture's, blurred across the piece
        thin = behind & ~ndi.binary_dilation(ndi.binary_opening(cut_all, iterations=4), iterations=5)
        if thin.any():
            keep = (~behind).astype(np.float32)
            w_any = ndi.gaussian_filter(keep, 3)
            w_sol = ndi.gaussian_filter(keep * A, 3)
            rgb = np.stack([ndi.gaussian_filter(keep * A * S[..., k], 3) for k in range(3)], -1) / np.maximum(w_sol, 1e-4)[..., None]
            seen_ = thin & (w_any > 0.05)
            on = seen_ & (w_sol > 0.5 * w_any)
            body_img[on, :3] = rgb[on]
            body_img[on, 3] = 255
            body_img[seen_ & ~on, 3] = 0
    for sf in soft:
        r_, tp = np.array(sf["root"], float), np.array(sf["tip"], float)
        in_head = box[0] <= r_[0] <= box[2] and box[1] <= r_[1] <= box[3]
        bones.append({"name": sf["name"], "parent": "head" if in_head else "chest", "hx": r_[0], "hy": r_[1],
                      "tx": tp[0], "ty": tp[1]})
        k_ = sf["kind"]
        row = {"bone": sf["name"], "deg": round(deg(k_) * (0.5 if k_ == "prop" else 1.0), 3), "period": SWAY[k_][1],
               "phase": SWAY[k_][2]}
        if k_ == "soft" and not sf.get("end"):   # what hangs swings on a spring; what stands up has no gravity to fall by
            row.update(spring=True, gravity=0.5 if tp[1] > r_[1] else 0.0)
        sway_rows.append(row)
    bidx = {b["name"]: i for i, b in enumerate(bones)}
    parts["body"] = {"mask": solid(body_img), "img": body_img}
    # a state carries what it draws, not the skin round it: the body under it is skin already, so
    # each state's layer shrinks to the pixels that differ from that body, grown a little for its
    # fade. The mesh of a category stays its whole patch, the same for every state.
    tight_r = max(3, grow // 2)
    patch_skin = {}
    for c, label, lay, fill in states:
        img = S if fill is None else F[fill]
        m_ = cat[c]
        if up.get("method") != "none":
            own = m_ & (np.abs(img[..., :3] - body_img[..., :3]).max(-1) > L.PATCH_OWN)
            lab_o, n_o = ndi.label(own)
            if n_o:
                sz_o = ndi.sum(own, lab_o, range(1, n_o + 1))
                own = np.isin(lab_o, [k + 1 for k in range(n_o) if sz_o[k] >= 8])
            t_ = ndi.binary_fill_holes(ndi.binary_dilation(own, iterations=tight_r)) & m_
            if t_.any():
                patch_skin[lay] = [round(float((m_ & ~own).sum() / max(m_.sum(), 1)), 4),
                                   round(float((t_ & ~own).sum() / max(t_.sum(), 1)), 4)]
                m_ = t_
        parts[lay] = {"mask": m_, "img": img, "hidden": fill is not None, "bones": ["face"], "mesh": cat[c]}
    moving = [n for n in parts if n.startswith("part_")]
    top = [n for n in moving if n.endswith("_hand")] + [f"part_{pr['name']}" for pr in spec["prop"] if pr["name"] in prop_m] \
        + [n for n in moving if "arm" in parts[n]]
    if order:                             # the person's own order, top first
        want = [f"part_{n.strip()}" for n in order.split(",")]
        if sorted(want) != sorted(moving):
            raise L.Refused(f"--order names {', '.join(w[5:] for w in want)}; the cut parts are {', '.join(m_[5:] for m_ in moving) or 'none'}")
        top = want
    if fault == "order":
        top = top[::-1]
    order = [st[2] for st in states] + top + ["body"]
    out.mkdir(parents=True, exist_ok=True)
    layers, rig_parts, man = {}, [], []
    for name in order:
        p = parts[name]
        a_ = np.zeros((H, W, 4), np.float32)
        m = p["mask"] & (p["img"][..., 3] > 127)
        a_[m] = p["img"][m]
        if p.get("hidden"):               # a fill's skin is a shade off the picture's: the patch fades in
            a_[..., 3] = np.where(m, 255 * np.clip(ndi.distance_transform_edt(m) / max(2.0, tight_r - 1.0), 0, 1), 0)
        layers[name] = a_
        L.save(a_, out / f"{name}.png")
        man.append({"name": name, "png": f"{name}.png", "hidden": bool(p.get("hidden", False))})
        if "arm" in p:                    # one mesh along shoulder, elbow, wrist: it bends, it does not hinge
            g = L.mesh_for(name, a_[..., 3] > 8, p, bones, bidx)
            V = np.array(g["verts"], float).reshape(-1, 2)
            Sp, E, Wp = p["arm"]
            fore = max(float(np.linalg.norm(Wp - E)), 1.0)
            f_e = sm(0.5 + (seg_dist(V, Sp, E)[0] - seg_dist(V, E, Wp)[0]) / (0.5 * fore))
            f_w = sm(0.5 + (seg_dist(V, E, Wp)[1] - 1) * fore / (0.3 * fore))
            bw = []
            for i in range(len(V)):
                w3 = sorted([(0, 1 - f_e[i]), (1, f_e[i] * (1 - f_w[i])), (2, f_e[i] * f_w[i])], key=lambda q: -q[1])
                tot = w3[0][1] + w3[1][1]
                bw += [w3[0][0], round(float(w3[0][1] / tot), 4), w3[1][0], round(float(1 - w3[0][1] / tot), 4)]
            b0 = p["bones"][0][:-2]
            rig_parts.append({"name": name, "bones": [b0 + "_a", b0 + "_b", b0 + "_c"], "verts": g["verts"],
                              "indices": g["indices"], "bw": bw})
            continue
        if name != "body":
            rig_parts.append(L.mesh_for(name, p.get("mesh", a_[..., 3] > 8), p, bones, bidx))
            continue
        # one mesh, three influences up the axis (hips, chest, head), the two largest kept; the
        # head's own vertices lean on head_fwd by their depth instead
        g = L.mesh_for(name, a_[..., 3] > 8, {"bones": ["hips"]}, bones, bidx, step=30)
        V = np.array(g["verts"], float).reshape(-1, 2)
        ax = neck - hips
        ln = float(np.linalg.norm(ax))
        t = ((V - hips) @ (ax / max(ln, 1e-6))) / max(ln, 1e-6)          # 0 at the hips, 1 at the neck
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
        # what swings without being cut: the body's own vertices lean on its bone, more toward the
        # tip and less away from its line, so the picture bends there and no edge opens
        for sf in soft:
            r_, tp = np.array(sf["root"], float), np.array(sf["tip"], float)
            rad = sf.get("r") or 0.18 * float(np.linalg.norm(tp - r_))
            d_, t_ = seg_dist(V, r_, tp)
            w_ = sm((t_ - 0.05) / 0.5) * sm(2 - d_ / max(rad, 1.0))
            if sf.get("end"):             # an arm with its hand at rest: the elbow moves most, the wrist not at all
                d2, t2 = seg_dist(V, tp, np.array(sf["end"], float))
                rad = 0.3 * float(np.linalg.norm(np.array(sf["end"], float) - tp))
                w_ = np.where(d_ <= d2, sm(t_ / 0.9) * sm(2 - d_ / max(rad, 1.0)), (1 - sm(t2 / 0.9)) * sm(2 - d2 / max(rad, 1.0)))
            names.append(sf["name"])
            for i in np.nonzero(w_ > 0.02)[0]:
                dom = bw[4 * i] if bw[4 * i + 1] >= bw[4 * i + 3] else bw[4 * i + 2]
                bw[4 * i:4 * i + 4] = [dom, round(float(1 - w_[i]), 4), len(names) - 1, round(float(w_[i]), 4)]
        rig_parts.append({"name": name, "bones": names, "verts": g["verts"], "indices": g["indices"], "bw": bw})
    # ---- gates
    gates = []
    shown = [n for n in order if not parts[n].get("hidden")]
    comp = L.over([layers[n] for n in reversed(shown)])
    both = (comp[..., 3] > 127) & A
    off = (np.abs(comp[..., :3] - S[..., :3]).max(-1) > 40) & both
    px40 = float(off.sum() + ((comp[..., 3] > 127) != A).sum()) / max(A.sum(), 1)
    gates.append(L.gate("portrait.composite", round(px40, 4), COMPOSITE_MAX, px40 <= COMPOSITE_MAX))
    if whole_of:
        # each part is one thing (a prop: its matte in pieces a hand's width apart at most; an
        # arm: its line inside its mask); swung to its limit it uncovers the fill, not itself;
        # put back in the order given, the parts read as the picture where they cross
        v = min(whole_of.values())
        gates.append(L.gate("portrait.part_whole", v, PART_WHOLE_MIN, v >= PART_WHOLE_MIN, per_part=whole_of))
    if cuts:
        worst_u, per_u = 0.0, {}
        # what is round a part: the body outside every part, blurred. A part's pixel that the
        # fill left as it was shows only where it stands out from that
        wgt = ndi.gaussian_filter((solid(body_img) & ~cut_all).astype(np.float32), 4)
        round_ = np.stack([ndi.gaussian_filter(np.where(solid(body_img) & ~cut_all, body_img[..., k], 0), 4)
                           for k in range(3)], -1) / np.maximum(wgt, 1e-3)[..., None]
        stands = (np.abs(S[..., :3] - round_).max(-1) > 40) | (wgt < 0.05)
        for c_ in cuts:
            bare = np.zeros_like(A)
            for sg in (1, -1):
                bare |= c_["mask"] & ~turned(c_["mask"], c_["pivot"], sg * c_["deg"])
            left = bare & ~cut_all_shown(layers, c_, order) & solid(body_img) & (np.abs(body_img[..., :3] - S[..., :3]).max(-1) <= 16) & stands
            per_u[c_["name"]] = round(float(left.sum() / max(c_["mask"].sum(), 1)), 4)
            worst_u = max(worst_u, per_u[c_["name"]])
        gates.append(L.gate("portrait.part_under", worst_u, UNDER_MAX, worst_u <= UNDER_MAX, per_part=per_u))
        zone = cut_all & A
        ordv = float((off & zone).sum() + (zone & ~(comp[..., 3] > 127)).sum()) / max(zone.sum(), 1)
        gates.append(L.gate("portrait.part_order", round(ordv, 4), PART_ORDER_MAX, ordv <= PART_ORDER_MAX))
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
    if patch_skin:                        # the share of a state's layer that is plain skin: before, after
        gates.append(L.report_only("portrait.patch_skin", max(v[1] for v in patch_skin.values()), per_layer=patch_skin))
    ok = all(g["pass"] for g in gates)
    rig_doc = {"schema": "rig2d/1", "tool": "portrait_rig", "view": "front", "facing": "front", "width": W, "height": H,
               "y_down": True, "sides": [], "layers": order,
               "bones": [{k: (round(float(v), 2) if k not in ("name", "parent") else v) for k, v in b.items()} for b in bones],
               "parts": rig_parts,
               "swaps": [{"category": c, "labels": [st[1] for st in states if st[0] == c],
                          "layers": [st[2] for st in states if st[0] == c]} for c in ("eyes", "mouth") if c in cat],
               "joints": [], "props": [],
               "face": {"head_w": round(head_w, 1), "max_shift": max_shift, "parallax": par, "gaze": []}}
    if sway_rows:
        rig_doc["sway"] = sway_rows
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


def cut_all_shown(layers, cut, order):
    """Where another moving layer still covers the body under this part."""
    import numpy as np
    m = np.zeros(next(iter(layers.values())).shape[:2], bool)
    for n in order:
        if n.startswith("part_") and n not in cut["layers"]:
            m |= layers[n][..., 3] > 127
    return m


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
        checks["gates"] = bool(rep["pass"] and all("margin" in x for x in g.values() if not x.get("report_only")))
        ps = g["portrait.patch_skin"]["per_layer"]
        checks["patch_tight"] = bool(g["portrait.patch_skin"].get("report_only") and all(v[1] <= v[0] for v in ps.values())
                                     and ps["mouth_open"][1] < ps["mouth_open"][0])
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
        # ---- parts: a bar held in a hand at the end of a bent arm, drawn beside the figure
        from PIL import Image, ImageDraw
        cols = np.nonzero(A.any(0))[0]
        x_r = int(cols[-1])
        Sp, E, Wp = (W // 2 + 45, int(0.27 * H)), (x_r + 40, int(0.36 * H)), (x_r + 20, int(0.22 * H))
        tip = (x_r - 10, int(0.40 * H))                   # the bar crosses the upper arm on its way down

        def draw(arm, prop, matte=False):
            im = Image.fromarray(src.astype(np.uint8), "RGBA")
            d = ImageDraw.Draw(im)
            if arm:
                d.line([Sp, E, Wp], fill=(214, 150, 120, 255), width=13)
                d.ellipse([E[0] - 6, E[1] - 6, E[0] + 6, E[1] + 6], fill=(214, 150, 120, 255))
            if prop:
                d.line([Wp, tip], fill=(0, 255, 255, 255) if matte else (40, 60, 200, 255), width=7)
            if arm:
                d.ellipse([Wp[0] - 9, Wp[1] - 9, Wp[0] + 9, Wp[1] + 9], fill=(190, 120, 96, 255))
            return np.asarray(im).astype(np.float32)
        pf = {"matte_bar": draw(True, True, matte=True), "under_bar": draw(True, False), "under_swing": draw(False, False)}
        src0, src = src, draw(True, True)
        A = src[..., 3] > 127
        pdoc = [{"name": "bar", "kind": "prop", "base": None, "colour": "cyan", "matte": {"png": "matte_bar.png", "pass": True},
                 "under": {"png": "under_bar.png", "pass": True}, "pass": True},
                {"name": "swing", "kind": "arm", "base": "under_bar.png", "under": {"png": "under_swing.png", "pass": True}, "pass": True}]

        def pcase(tag, plist, spec, **kw):
            d = t / tag
            d.mkdir()
            L.save(src, d / "source_keyed.png")
            doc = {"tool": "portrait_rig", "canvas": [W, H], "head_box": box, "fills": {}, "parts": plist}
            for k in ("eyes_closed", "mouth_open"):
                f_ = fills[k].copy()                      # the face fills on the picture with its arm
                keep_ = (src0[..., 3] > 127) & ~((np.abs(src - src0).max(-1) > 0))
                f_ = np.where(keep_[..., None], f_, src)
                L.save(f_, d / f"{k}.png")
                doc["fills"][k] = {"png": f"{k}.png", "pass": True}
            for k, im in pf.items():
                L.save(im, d / f"{k}.png")
            (d / "fills.json").write_text(json.dumps(doc), encoding="utf-8")
            rep = rig(d / "source_keyed.png", d / "fills.json", d / "out", parts=spec, **kw)
            return rep, {g["name"]: g for g in rep["gates"]}, json.loads((d / "out" / "rig2d.json").read_text(encoding="utf-8"))
        xy = lambda q: [float(q[0]), float(q[1])]
        spec = {"prop": [{"name": "bar", "grip": xy(Wp), "tip": xy(tip)}], "arm": [{"name": "swing", "pts": [xy(Sp), xy(E), xy(Wp)]}],
                "soft": []}
        rp, gp, rr = pcase("parts", pdoc, spec)
        checks["parts_cut"] = bool(rp["pass"] and rr["layers"][-4:] == ["part_swing_hand", "part_bar", "part_swing", "body"]
                                   and all(k in gp for k in ("portrait.part_whole", "portrait.part_under", "portrait.part_order")))
        bn = {b["name"]: b for b in rr["bones"]}
        arm = next(p_ for p_ in rr["parts"] if p_["name"] == "part_swing")
        checks["parts_bones"] = bool(bn["bar"]["parent"] == "swing_c" and bn["swing_b"]["parent"] == "swing_a"
                                     and bn["swing_a"]["parent"] == "chest" and arm["bones"] == ["swing_a", "swing_b", "swing_c"]
                                     and len(set(np.array(arm["bw"]).reshape(-1, 4)[:, 0])) >= 2)
        checks["parts_sway"] = [w["bone"] for w in rr["sway"]] == ["swing_a", "swing_b", "bar"] and all(w["deg"] > 0 for w in rr["sway"])
        _, go, _ = pcase("order", pdoc, spec, fault="order")
        checks["part_order_fails"] = bool(not go["portrait.part_order"]["pass"])
        _, gb, _ = pcase("behind", pdoc, spec, fault="behind")
        checks["part_under_fails"] = bool(not gb["portrait.part_under"]["pass"])
        # no arm fill: the prop is cut on the chest and the arm bends in place inside the body
        rs, gs_, r_s = pcase("soft", pdoc[:1], spec)
        body_s = next(p_ for p_ in r_s["parts"] if p_["name"] == "body")
        checks["arm_bends_in_place"] = bool("part_swing" not in r_s["layers"] and "part_bar" in r_s["layers"]
                                            and "swing" in body_s["bones"] and any("bends in place" in n for n in rs["notes"])
                                            and {b["name"]: b for b in r_s["bones"]}["bar"]["parent"] == "chest")
        # no fills at all: the prop sways inside the body, a hanging soft part rides a spring
        spec2 = {"prop": spec["prop"], "arm": [], "soft": [{"name": "tail", "root": xy(Sp), "tip": [Sp[0] + 4.0, Sp[1] + 90.0]}]}
        rn, gn, r_n = pcase("nofill", [], spec2)
        sw = {w["bone"]: w for w in r_n.get("sway", [])}
        checks["soft_fallback"] = bool(r_n["layers"][-1] == "body" and not any(l.startswith("part_") for l in r_n["layers"])
                                       and sw["tail"].get("spring") is True and sw["tail"]["gravity"] == 0.5
                                       and "spring" not in sw["bar"] and "portrait.part_order" not in gn)
        try:
            parse_parts(["hand@1,2:3,4"], None, None)
            checks["reserved_name"] = False
        except ValueError:
            checks["reserved_name"] = True
        src, A = src0, src0[..., 3] > 127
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
    f.add_argument("--prop", action="append", metavar="NAME=WHAT", help="a held thing to move on its own: racket='a blue tennis racket'")
    f.add_argument("--arm", action="append", metavar="NAME=WHAT", help="an arm to move on its own: swing='the bare arm at the left of the picture'")
    f.add_argument("--parts-only", action="store_true", help="the face fills are in --out already: make only the parts'")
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
    r.add_argument("--prop", action="append", metavar="NAME@GX,GY:TX,TY", help="a prop's grip and far tip")
    r.add_argument("--arm", action="append", metavar="NAME:SX,SY:EX,EY:WX,WY", help="an arm's shoulder, elbow, wrist")
    r.add_argument("--soft", action="append", metavar="NAME:RX,RY:TX,TY", help="root and tip of what sways without being cut (a ponytail)")
    r.add_argument("--order", help="the cut parts top first, by name (an arm's hand is NAME_hand)")
    r.add_argument("--sway", type=float, default=1.0, help="scales every part's swing")
    a = ap.parse_args(argv)
    if a.selftest:
        return selftest()
    if not a.cmd:
        ap.error("a command is required: fills, rig or --selftest")
    L = ls()
    try:
        spec = parse_parts(a.prop, a.arm, a.soft) if a.cmd == "rig" else None
        if a.cmd == "fills":
            for t in (a.prop or []) + (a.arm or []):
                if not t.partition("=")[2].strip():
                    raise ValueError(f"{t!r}: NAME=what it is, in words")
                part_name(t.partition("=")[0])
    except ValueError as e:
        ap.error(str(e))
    try:
        if a.cmd == "fills":
            return cmd_fills(a)
        rep = rig(a.keyed, a.fills, a.out, a.psb, a.depth, parse_xy(a.neck, 2) if a.neck else None,
                  parse_xy(a.hips, 2) if a.hips else None, a.shift, parts=spec,
                  order=a.order, sway=a.sway)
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
