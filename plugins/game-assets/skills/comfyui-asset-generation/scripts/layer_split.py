#!/usr/bin/env python3
"""layer_split.py — cut a front- or side-view 2D character into rig layers: the occlusion fills
(Qwen-Image-Edit-2511 on square-padded crops), a geometric part split, joints, meshes, weights
and the gates. Writes the layer PNGs, a psd_write.py manifest and rig2d.json (rig2d/1).

  layer_split.py fills CONCEPT.png --view front|side [--facing right|left] --out FILLS_DIR
                       [--seeds 1,2,3] [--hint TEXT] [--head-base] [--no-half] [--skip-source-check]
                       [--server URL]
                       [--props "pole=the long wooden pole;shield@far=the round shield"] [--only a,b]
                       (name@near|far|L|R: the arm that holds it; name@feet: stood on, a board;
                       name@body: worn, a bag on a strap)
  layer_split.py split KEYED.png --fills FILLS_DIR/fills.json --out OUT_DIR [--overlap 22]
                       [--psb NAME.psb] [--depth DEPTH_DIR/depth.npy] [--hair-chain] [--eyes auto|lid|swap]
  layer_split.py --selftest          offline: synthetic front and side figures, gates, template

The concept is drawn for cutting (codex-visual reference/layered-2d-source.md): front or side
view, limbs apart, eyes open, mouth closed, a held prop only with --props, a flat key background. KEYED.png is the
same picture keyed (codex-visual key_unmix.py).

`fills` first checks the source (face_split.py, gate source.face): the head box side >= 0.22 of
the canvas height, both eyes found on a front view (one on a side view), neither covered by hair.
A source that fails is refused before any job is queued: exit 1 with the reason (head_small,
eyes_missing, eyes_covered) and what to redraw, OUT/source.gate.json written. With --props a
failure waits for the head box found without the props. --skip-source-check queues the fills anyway.

`fills` (network, one job at a time, an empty queue first): templates/qwen_image_edit_2511_fill_api.json,
4 Lightning steps, picture 1 is also the latent so the layout is kept. Every edit starts from the
SOURCE (never an edit of an edit: a second-generation edit drifts). Inputs are padded to a square
with the painted key colour and scaled to 1024 (a non-square input drifts the geometry):
  head_base     (--head-base, before the other head fills) the head crop redrawn as it is: the
                source's head box takes it (blended over a feathered border), so every head fill
                is an edit of a picture the model has already drawn at that size; gates fill.iou and
                fill.inside, its fill.aligned reported only (the restyle is the point)
  noarms        the whole canvas, both arms removed, the body drawn closed under them
  bald          the head crop: hair removed, the scalp drawn
  eyes_closed   the head crop: eyes shut
  mouth_open    the head crop: mouth open
  face_blank    the head crop: hair, eyes, brows and mouth removed; an edit of the bald fill when
                that passed (eyes, brows and mouth only), else of the source in ONE edit
                (--cubism, which used to ask for it, is accepted and ignored)
  eyes_half     (optional; --no-half skips both) the head crop: the upper lids halfway down
  mouth_half    (optional) the head crop: the lips just parted
  prop_<name>   (--props, first) the whole canvas: only that held prop, complete, in place
  noprop_<name> (--props) the whole canvas: that prop removed, the hand empty (a board: the feet
                in the air, soles drawn; a worn prop: the body under it), what it covered drawn whole (one per prop: an edit
                asked to remove two removes one); noarms also
                removes them
Each result is keyed (key_unmix.py --edge tint) and placed back on the canvas. Gates per fill,
in the zone that must not change (noarms: the head and lower legs; bald, face_blank: the chin and
collar; eyes, mouth: the whole head): fill.aligned (75th percentile |RGB|) <= 12; fill.iou (the
silhouettes there) >= 0.95; fill.inside (head fills: outside the source silhouette grown 4 px)
<= 0.03; fill.changed (eyes_closed, mouth_open: share of the head changed by more than 40) >= 0.01;
face_blank: fill.blank (the eye and mouth pixels the source draws, painted skin) >= 0.9; a half
state, report only: fill.changed >= 0.003 and fill.between (its changed pixels that lie where its
full state changes the picture >= 0.9, and >= 0.1 of that change still unlike the full state): a
half state for which both hold is `usable`, its seeds are tried until one is, and one that never is
(or fails its other gates) leaves that swap with two states: reported under `two_state`, never a
failed run;
prop_<name>: fill.inside <= 0.03, fill.present >= 0.2 % of the canvas and fill.alone (the share of the
character it still covers) <= 0.6; noprop_<name>: fill.removed
(the prop's pixels changed) >= 0.7; noarms and noprop_<name> leave the props out of their keep zones
(a prop whose own fill failed: what its removal fill changed). The head
box is found without the props. --only redoes the named fills and keeps the rest.
A failing fill retries the next seed. The armless fill may widen the clothes into the
gaps beside the arms: split clips it to the source. Writes FILLS_DIR/fills.json, the placed
fills, source_keyed.png and head_crop/*.png (the 1024 px crops, to look at).
Each fill in fills.json keeps its job's `record` (comfy_asset_client.py's partial ledger record):
tool, params (workflow_sha256 of the submitted graph, overrides, prompt_id, seed, prompt_sha256 of
the prompt sent, models: the unet/clip/vae/lora file names), inputs (the upload's name and sha256),
files (raw/<fill>_s<seed>.png with its sha256) and verdict (the fill's: green only when its gates pass).

`split` (offline), cut by geometry, never by a body-part map:
  landmarks  from the armless fill's silhouette: neck = the narrowest row in the top 8-30 %,
             crotch = where the two legs merge, followed up from the shins,
             hem = the row where the most of the trunk's width changes colour at once, ankle =
             each leg's narrowest row near its bottom, knee = halfway hip to ankle.
  arms       below the armpit row (the first with three runs) each arm is an island of its
             own; the shoulder joint sits 27 % of the way from the neck to the crotch on the
             armless fill's edge (front) or where the two arms' axes meet (side); a capsule from
             it to the hand, with a round cap, takes the upper arm over the body, and sleeve left
             over beside it joins the arm. Over the body the capsule also takes what is drawn
             there (a strap, a buckle, a chest stripe): pixels unlike the free forearm's colours,
             or dark and wider than two outlines, are repainted from the sleeve around them, so
             they stay on the torso when the arm swings. The wrist is the middle of the
             narrowest cross-section at 50-80 %, the elbow halfway. Front: _R is the character's right
             (screen left), _L its left. Side: _near is the arm whose sleeve is drawn over the
             body (>= 400 px where the picture differs from the armless fill, joined to its island;
             the other has at most half that), its shoulder at the top of that sleeve, the far one
             half a width inside where its arm goes behind the body; when
             neither is, the limb forward in the facing direction; the far arm keeps what shows
             and is swept on under the torso to the shoulder.
  torso      the armless fill clipped to the source; where an arm hides the torso's side, a
             straight segment bridges the visible edge above and below; the shoulder is rounded
             and outlined in the source's outline colour where the new edge has none, so a raised
             arm shows a round, outlined shoulder, never a straight cut.
  head/hair  the bald fill is the head; the hair is what differs from it; eyes and mouth are the
             patches their fills changed, with the thin strokes joined to them (a mouth line's
             ends): one patch per category, the union over its states (SWAP_STATES: eyes open,
             half, closed; mouth closed, half, open), so every state binds on the same mesh. The
             torso is cut away from both: drawn over the head from the neck row, it would hide them.
  face       (face_split.py) with a blank face that passed fill.blank: per eye the opening is cut
             out of eyes_open, eye_white_<side> is the white drawn whole and iris_<side> the iris
             completed under the lid, on a pupil_<side> bone under face; brow_<side> is what the
             bald fill draws and the blank face does not. The head layer is painted skin under the
             eye, brow and mouth patches (from the blank face, else from the skin round them).
             rig2d.json's `face` holds head_w, max_shift (the largest shift up to 0.06 head widths
             the patches can move with nothing baked uncovered, every feature on the head, the
             outline and nose not hidden), parallax (face 1, hair 1.4, hair_back -0.6) and gaze
             (each iris's travel). Draw order: eyes_open, eyes_half, eyes_closed, iris, eye white,
             brows, mouth states, head, hair_back.
  hair       the hair standing clear of the bald head is hair_back, under the head on its own
             spring bone, run on under the head by max_shift + 2 px; the rest is hair_front. A
             spring bone hangs from 35 % down its layer: the top stays on the head, the lower half
             swings, and the fringe's locks at the skull's edge stay on the head. --hair-chain
             splits the fringe's bone in two (hair, hair_tip: three bones on hair_front, the two
             largest weights per vertex kept; off by default).
  depth      (--depth, depth_map.py's depth.npy, only when the depth.gate.json beside it passed)
             the head layer names [head, head_fwd]; a vertex weighs on head_fwd by how far forward
             it stands: 0 at the 10th percentile of the face's skin, 1 at the eyes and mouth,
             fading out over 12 % of the head width inside the skull's edge and down the neck.
             parallax then starts with head_fwd 1 and gives face and hair the depth they ride at.
             Otherwise the head turns by group, and split.gate.json's notes say why.
  pivot      the head bone pivots at the bottom of the neck skin under the mouth (the chin when no
             neck shows); the chin and neck go to the head layer, cut from the torso.
  props      (fills with --props) the body is cut from the source with the props replaced by the
             noprop_<name> fills; each prop is the layer prop_<name>_<side> (visible pixels from the
             source, hidden ones from its own fill), rigid on the hand or forearm it touches most,
             at the depth where the stack recomposites the source best. When its own fill failed,
             what is hidden is completed: a round prop (its outline against the background fits
             an ellipse within 3 % over 2 rad) becomes the whole ellipse, each hidden pixel copied
             from a mirror image that shows at rest; any other prop gets the bands other layers
             cut through it inpainted. A prop stood on (name@feet) is the layer prop_<name> on a
             bone of its own, `board`, a child of hips, with both feet as its contacts. A prop worn
             (name@body: a bag on a strap) is the layer prop_<name> rigid on hips (name the strap
             with the bag: its removal fill then draws the body under both), at the depth where
             the stack recomposites the source best. The deck
             top a sole hides is completed (raised to the line between the clear deck beside it,
             copied from there): under a foot drawn over the board it joins prop_<name>; under a
             foot the board is drawn over it is prop_<name>_under, just below that foot, on `board`.
  legs       (side) the near leg is drawn over the pelvis from its hip joint down, its half of the
             trunk with it, so a thigh swing carries its shorts leg.
  overlap    each lower layer runs --overlap px under the one above at its joint.
  rig        bones in image pixels (y down), a Delaunay mesh per part that draws every pixel of
             its layer (a triangle the edge test drops is given back when it holds one),
             two-bone smoothstep weights across each joint; rig2d.json, manifest.json,
             debug.png, pose.png (rest and the arms raised 120 degrees: look at the shoulders).
Gates (split.gate.json, gate/1): split.composite_iou >= 0.99 and split.composite_px40 <= 0.005
(the layers against the source, outside what the sleeve fill repainted); split.sleeve_fill (the
share of an arm repainted) <= 0.25; split.mesh_cover (layer pixels no triangle draws: each
renders as background, a sliver along the edge) == 0; split.swap_visible (the share of what each
swap changes that still shows under the layers above it at rest; bangs may hide the eyes) >= 0.9;
split.alpha_clean (semi-transparent pixels 3 px or more inside
any layer) <= 0.01; split.joint_overlap >= 0.5 x --overlap px at every joint; split.names (the
view's full set, unique); split.limbs (two arms, two legs); split.shoulder_notch: where an arm
moves away, the body left behind has no notch (closing with a 12 px disc adds <= 0.1 % of the
silhouette) and its exposed edge is outlined (>= 0.7 of that edge as dark as the source outline);
split.head_pivot: the pivot >= 0.5 eye-to-mouth distances below the mouth and above the armpit, and
the torso draws <= 0.05 of the chin and neck skin; split.prop_layer (--props): each prop is a layer
on one bone, the body under it keeps <= 0.1 of its pixels in its colours and leaves <= 0.02 bare;
split.prop_whole: no band another layer cut through a prop is left empty (pixels with the prop on
both sides within its thickness, 8-64 px, along a row, column or diagonal; a round prop inside its
ellipse) <= 0.01 of its pixels; split.prop_contact: a prop under both soles (>= 0.3 of each) is on
the `board` bone with the feet as contacts, never on a hand or one foot; split.face_under: moved
0.06 head widths, the eye, brow and mouth patches uncover <= 0.02 of the drawn features still on
the head layer; split.iris: >= 0.98 of each iris that shows at rest lies in its eye's opening and
the eye white draws >= 0.99 of it; split.hair_back: the back hair runs under >= 0.95 of what is
drawn over it within max_shift + 2 px of where it shows. A gate with a numeric limit carries
`margin`. `notes` lists every fallback taken.

Exit codes: 0 done (gates passed); 1 usage error or a refused input; 2 a gate failed (outputs
are still written, to look at); 3 a server or job failure.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

if __name__ == "__main__":            # one instance, however the module is reached
    sys.modules.setdefault("layer_split", sys.modules[__name__])

HERE = Path(__file__).resolve().parent
SKILL = HERE.parent
CLIENT = HERE / "comfy_asset_client.py"
TEMPLATE = SKILL / "templates" / "qwen_image_edit_2511_fill_api.json"
TEMPLATE_ARGS = ("REPLACE_WITH_SQUARE_INPUT.png", "REPLACE_WITH_PROMPT")
KEY_UNMIX = SKILL.parent / "codex-visual" / "scripts" / "key_unmix.py"
EDIT_SIZE = 1024
FILL_CHANGED_MIN = 0.01   # share of the head an eyes_closed or mouth_open fill must change
SWAP_VISIBLE_MIN = 0.9    # share of what the open mouth changes that must show at rest
SLEEVE_FILL_MAX = 0.25    # a quarter of an arm repainted: the capsule took the body, not a sleeve
HALF_CHANGED_MIN = 0.003  # share of the head a half state must change (report only)
HALF_BETWEEN_MIN = 0.9    # share of a half state's change that lies where its full state changes (report only)
HAIR_BACK_MIN = 0.05      # share of the hair that must stand clear of the bald head to be a layer of its own
HAIR_BACK_COVER_MIN = 0.95  # share of the head's band beside the back hair that the layer runs under

# The swap states, in draw order: category, label, layer, the fill it is cut from (None: the
# source), hidden at rest, required. A state that is not required is cut only when its fill
# passed; a category then swaps between the states it has.
SWAP_STATES = (
    ("eyes", "open", "eyes_open", None, False, True),
    ("eyes", "half", "eyes_half", "eyes_half", True, False),
    ("eyes", "closed", "eyes_closed", "eyes_closed", True, True),
    ("mouth", "closed", "mouth_closed", None, False, True),
    ("mouth", "half", "mouth_half", "mouth_half", True, False),
    ("mouth", "open", "mouth_open", "mouth_open", True, True),
)
SWAP_LAYERS = tuple(s[2] for s in SWAP_STATES)
SWAP_HIDDEN = tuple(s[2] for s in SWAP_STATES if s[4])
SWAP_FULL = tuple(s[3] for s in SWAP_STATES if s[3] and s[5])          # eyes_closed, mouth_open
HALF_OF = {"eyes_half": "eyes_closed", "mouth_half": "mouth_open"}     # the full state past each half

MODELS = {
    "unet": "qwen_image_edit_2511_int8_convrot.safetensors",
    "clip": "qwen_2.5_vl_7b_fp8_scaled.safetensors",
    "vae": "qwen_image_vae.safetensors",
    "lora": "Qwen-Image-Edit-2511-Lightning-4steps-V1.0-bf16.safetensors",
}

KEEP = ("Keep everything else exactly the same and in exactly the same place, pixel for pixel. "
        "Same drawing style, same outlines. Keep the flat background colour.")
KEEP_PROP = "Same drawing style, same outlines, same position, size and angle. Keep the flat background colour."
PROMPTS = {
    "noprops": "Picture 1 shows a 2D character holding {what}. Redraw the same image with {what} completely "
               "removed: the hands stay where they are as empty gripping hands, and the arms, body, clothing, "
               "legs and feet are drawn complete and closed where they were covered. Everything else stays. ",
    "noprops_body": "Picture 1 shows a 2D character wearing {what}. Redraw the same image with {what} "
                    "completely removed: the body, clothing, arms and legs are drawn complete and closed where "
                    "it covered them. Everything else stays. ",
    "noprops_feet": "Picture 1 shows a 2D character standing on {what}. Redraw the same image with {what} "
                    "completely removed: the feet stay exactly where they are, in the air, with the whole shoes "
                    "and their soles drawn; the legs, body, arms, clothing and everything else stay. ",
    "prop": "Picture 1 shows a 2D character with {what}. Redraw the image showing ONLY {what}, whole and "
            "complete, its hidden parts drawn too, in exactly the same place, size and angle: it covers "
            "the same pixels as in Picture 1 plus its hidden part; do not enlarge it, centre it or turn it "
            "to face the viewer. The character and everything else are removed, leaving only the flat "
            "background colour. ",
    "noarms_front": "Picture 1 shows a 2D character from the front. Redraw the same image with both arms "
                    "completely removed, from the shoulders to the fingertips: draw the body and its clothing "
                    "complete and closed where the arms covered it, with rounded shoulders and the outline of "
                    "the body's sides. The head, hair, body, clothing, straps, legs and feet stay. ",
    "noarms_side": "Picture 1 shows a 2D character in side view. Redraw the same image with both arms "
                   "completely removed, the near arm and the far arm, from the shoulders to the fingertips: "
                   "draw the body and its clothing complete where the near arm covered it, with a rounded "
                   "shoulder and the outline of the chest and back. The head, hair, body, clothing, bag, legs "
                   "and feet stay. ",
    "head_base": "Picture 1 is a close-up of a 2D character's head. Redraw it exactly as it is: the same face, "
                 "eyes open, mouth closed, the same hair, headwear, ears, neck and collar, the same colours and "
                 "outlines. ",
    "bald": "Picture 1 is a close-up of a 2D character's head. Redraw it with all the hair removed: a smooth "
            "bald head, the bare skin of the forehead and scalp shown where the hair was, in the same skin "
            "tone, with the same outline. The face, eyes, eyebrows, nose, mouth, ears, neck and collar stay. ",
    "eyes_closed": "Picture 1 is a close-up of a 2D character's head. Redraw it with the eyes gently closed: "
                   "each eye becomes one curved dark eyelid line with its lashes, the lid skin in the same skin "
                   "tone. The hair, eyebrows, nose, mouth, ears and neck stay. ",
    "mouth_open": "Picture 1 is a close-up of a 2D character's head. Redraw it with the mouth open as if "
                  "saying 'ah' while talking: a small open mouth with a dark inside and a hint of teeth and "
                  "tongue. The hair, eyes, eyebrows, nose, ears and neck stay. ",
    "eyes_half": "Picture 1 is a close-up of a 2D character's head. Redraw it with the eyes half closed, caught "
                 "in the middle of a blink: each upper eyelid is lowered halfway, so the lid skin in the same skin "
                 "tone covers the top half of the eye and its dark lash line crosses the middle of the iris; the "
                 "lower half of each iris and of the white of the eye still shows. The eyes are neither fully "
                 "open nor fully closed. The hair, eyebrows, nose, mouth, ears and neck stay. ",
    "mouth_half": "Picture 1 is a close-up of a 2D character's head. Redraw it with the mouth slightly open, the "
                  "lips just parted as if starting to speak: a small narrow opening with a dark inside, about half "
                  "as tall as a mouth saying 'ah', no teeth or tongue showing. The mouth is neither closed nor "
                  "wide open. The hair, eyes, eyebrows, nose, ears and neck stay. ",
    "face_blank": "Picture 1 is a close-up of a 2D character's head. Redraw it with all the hair removed (a "
                  "smooth bald scalp in the skin tone, same outline) AND the eyes, eyebrows and mouth removed: "
                  "smooth blank skin where they were. The nose, the ears and anything worn on them, the face "
                  "outline, the chin, the neck, the collar and the shoulders stay exactly as they are. ",
    # the same, asked of the bald fill: a smaller edit, which the model makes in place
    "face_blank_bald": "Picture 1 is a close-up of a 2D character's bald head. Redraw it with the eyes, the "
                       "eyebrows and the mouth removed: smooth blank skin where they were. The scalp, the nose, "
                       "the ears and anything worn on them, the face outline, the chin, the neck, the collar and "
                       "the shoulders stay exactly as they are. ",
}


class Refused(Exception):
    pass


class JobFailed(Exception):
    pass


def graph(image: str, prompt: str, seed=1, prefix="layer_split/fill", models=MODELS) -> dict:
    """Qwen-Image-Edit-2511 + Lightning, one picture that is also the latent (layout kept)."""
    return {
        "1": {"class_type": "UNETLoader", "inputs": {"unet_name": models["unet"], "weight_dtype": "default"}},
        "2": {"class_type": "LoraLoaderModelOnly", "inputs": {"model": ["1", 0], "lora_name": models["lora"], "strength_model": 1.0}},
        "3": {"class_type": "ModelSamplingAuraFlow", "inputs": {"model": ["2", 0], "shift": 3.1}},
        "4": {"class_type": "CFGNorm", "inputs": {"model": ["3", 0], "strength": 1.0}},
        "5": {"class_type": "CLIPLoader", "inputs": {"clip_name": models["clip"], "type": "qwen_image", "device": "default"}},
        "6": {"class_type": "VAELoader", "inputs": {"vae_name": models["vae"]}},
        "7": {"class_type": "LoadImage", "inputs": {"image": image}},
        "9": {"class_type": "TextEncodeQwenImageEditPlus", "inputs": {"clip": ["5", 0], "prompt": prompt, "vae": ["6", 0], "image1": ["7", 0]}},
        "10": {"class_type": "TextEncodeQwenImageEditPlus", "inputs": {"clip": ["5", 0], "prompt": "", "vae": ["6", 0], "image1": ["7", 0]}},
        "11": {"class_type": "FluxKontextMultiReferenceLatentMethod", "inputs": {"conditioning": ["9", 0], "reference_latents_method": "index_timestep_zero"}},
        "12": {"class_type": "FluxKontextMultiReferenceLatentMethod", "inputs": {"conditioning": ["10", 0], "reference_latents_method": "index_timestep_zero"}},
        "13": {"class_type": "VAEEncode", "inputs": {"pixels": ["7", 0], "vae": ["6", 0]}},
        "14": {"class_type": "KSampler", "inputs": {"model": ["4", 0], "seed": seed, "steps": 4, "cfg": 1.0, "sampler_name": "euler",
                                                    "scheduler": "simple", "positive": ["11", 0], "negative": ["12", 0],
                                                    "latent_image": ["13", 0], "denoise": 1.0}},
        "15": {"class_type": "VAEDecode", "inputs": {"samples": ["14", 0], "vae": ["6", 0]}},
        "16": {"class_type": "SaveImage", "inputs": {"images": ["15", 0], "filename_prefix": prefix}},
    }


# ------------------------------------------------------------------------------------- arrays
def _np():
    import numpy as np
    return np


def _ndi():
    from scipy import ndimage as ndi
    return ndi


def fs():
    """face_split.py: the face cut this script shares with cubism_psd.py."""
    if str(HERE) not in sys.path:
        sys.path.insert(0, str(HERE))
    import face_split
    return face_split


def load(p):
    np = _np()
    from PIL import Image
    return np.asarray(Image.open(p).convert("RGBA")).astype(np.float32)


def save(a, p):
    np = _np()
    from PIL import Image
    Image.fromarray(np.clip(a, 0, 255).astype(np.uint8)).save(p)


def resize_rgba(a, w, h):
    """Premultiplied resize, so a keyed edge does not pick up the colour under alpha 0."""
    np = _np()
    from PIL import Image
    al = a[..., 3:4] / 255
    pm = np.concatenate([a[..., :3] * al, a[..., 3:4]], -1)
    chans = [np.asarray(Image.fromarray(pm[..., c].astype(np.float32), "F").resize((w, h), Image.LANCZOS))
             for c in range(4)]
    out = np.stack(chans, -1).clip(0, 255)
    al2 = out[..., 3:4] / 255
    out[..., :3] = np.where(al2 > 1e-3, out[..., :3] / np.maximum(al2, 1e-3), 0)
    return out.clip(0, 255)


def runs(row):
    np = _np()
    d = np.diff(np.r_[0, row.astype(np.int8), 0])
    return list(zip(np.nonzero(d == 1)[0], np.nonzero(d == -1)[0]))


def disk(r):
    np = _np()
    y, x = np.mgrid[-r:r + 1, -r:r + 1]
    return x * x + y * y <= r * r


def largest(m, keep_frac=0.0):
    np, ndi = _np(), _ndi()
    lab, n = ndi.label(m)
    if n <= 1:
        return m
    sz = ndi.sum(m, lab, range(1, n + 1))
    if keep_frac <= 0:
        return lab == (int(np.argmax(sz)) + 1)
    return np.isin(lab, [i + 1 for i, v in enumerate(sz) if v >= keep_frac * sz.max()])


def smooth(m, r=2):
    ndi = _ndi()
    m = ndi.binary_opening(m, structure=disk(r))
    return ndi.binary_closing(m, structure=disk(r))


def luma(rgb):
    return 0.299 * rgb[..., 0] + 0.587 * rgb[..., 1] + 0.114 * rgb[..., 2]


# --------------------------------------------------------------------------------- landmarks
def landmarks(A, T, view):
    """Rows and centres from the source silhouette A and the armless silhouette T."""
    np = _np()
    H, W = A.shape
    rows = np.nonzero(A.any(1))[0]
    if len(rows) < 50:
        raise Refused("the source silhouette is empty or tiny; is KEYED.png keyed?")
    y_top, y_bot = int(rows[0]), int(rows[-1])
    h = y_bot - y_top
    width = T.sum(1).astype(float)
    lo, hi = y_top + int(0.08 * h), y_top + int(0.30 * h)
    band = [y for y in range(lo, hi) if width[y] > 0]
    if not band:
        raise Refused("no neck row: the armless fill has no pixels below the head")
    y_neck = int(min(band, key=lambda y: width[y]))
    nr = [(s, e) for s, e in runs(T[y_neck]) if e - s > 2]
    x_mid = float(np.mean([(s + e) / 2 for s, e in nr])) if nr else float(np.nonzero(T[y_neck])[0].mean())
    neck_w = float(max((e - s for s, e in nr), default=width[y_neck]))
    minrun = max(3, int(0.01 * W))
    # the crotch: follow the two legs up from the shins until their runs merge (runs that are not
    # the legs, such as what the armless fill left beside the arms, are never followed)
    y = y_bot - int(0.15 * h)
    legs = sorted([r for r in runs(T[y]) if r[1] - r[0] >= minrun], key=lambda r: r[0] - r[1])[:2]
    y_crotch = None
    if len(legs) == 2:
        while y > y_neck:
            y -= 1
            rr = [r for r in runs(T[y]) if r[1] - r[0] >= 2]
            nxt = []
            for a, b in legs:
                hit = [r for r in rr if r[0] < b and r[1] > a]
                if not hit:
                    break
                nxt.append(max(hit, key=lambda r: r[1] - r[0]))
            if len(nxt) < 2:
                break
            if nxt[0] == nxt[1]:
                y_crotch = y + 1
                break
            legs = nxt
    if y_crotch is None:
        raise Refused("no crotch row: the legs never separate in the armless fill (draw the legs apart)")
    return {"y_top": y_top, "y_bot": y_bot, "h": h, "y_neck": y_neck, "x_mid": x_mid,
            "neck_w": neck_w, "y_crotch": int(y_crotch)}


def hem_row(B, T, y0, y1):
    """The row where the largest share of the trunk's width changes colour at once."""
    np = _np()
    best, by = 0.0, None
    rgb = B[..., :3]
    for y in range(max(y0, 4), y1):
        m = T[y - 3] & T[y + 3]
        if m.sum() < 10:
            continue
        d = np.abs(rgb[y + 3] - rgb[y - 3]).max(-1)
        frac = float(((d > 40) & m).sum() / m.sum())
        if frac > best:
            best, by = frac, y
    return by, best


# -------------------------------------------------------------------------------------- split
SHOULDER = 0.27        # the shoulder joint's row, as a share of neck -> crotch


ARM_ISLAND_MIN = 0.01     # share of the figure an arm's island below the armpit row has at least


def find_arms(A, S, T, L, view, facing, ov, Tf=None):
    """Each arm: below the armpit row (the first with three runs) it is an island of its own,
    which gives the hand's tip and the width. The shoulder joint sits SHOULDER of the way from the
    neck to the crotch on the armless fill's edge (front view), or where the two arms' axes meet
    (side view). A capsule from the joint to the tip, with a round cap, takes the upper arm over
    the body; finish_arms() gives the arm whatever sleeve is left over beside it."""
    np, ndi = _np(), _ndi()
    H, W = A.shape
    yy, xx = np.mgrid[:H, :W]
    minrun = max(3, int(0.006 * W))
    xm = int(round(L["x_mid"]))

    def islands(y_pit):
        out = []
        lab, n = ndi.label(A & (yy >= y_pit))
        for k in range(1, n + 1):
            m = lab == k
            if m[y_pit:L["y_crotch"], max(xm - 2, 0):xm + 3].any():
                continue                                      # the trunk (and the legs below it)
            if m.sum() >= max(150, 0.002 * A.sum()):
                out.append(m)
        return sorted(out, key=lambda m: -m.sum())[:2]
    # an earring or a lock of hair hanging beside the neck makes three runs too: the armpit row is
    # the first whose islands are arm sized (ARM_ISLAND_MIN of the figure); with none that large,
    # the first row with three runs, as before
    y_pit, comps, first = None, [], None
    y = L["y_neck"] + 4
    while y < L["y_crotch"]:
        if all(len([r for r in runs(A[y_]) if r[1] - r[0] >= minrun]) >= 3 for y_ in range(y, min(y + 6, H))):
            got = islands(y)
            if first is None:
                first = (y, got)
            if got and got[0].sum() >= ARM_ISLAND_MIN * A.sum():
                y_pit, comps = y, got
                break
            y += 4                                            # a small island: look below it
            continue
        y += 1
    if y_pit is None and first is not None:
        y_pit, comps = first
    level = not comps
    if level:
        # no arm island below an armpit row: an arm held out level (a prop held in front) never
        # leaves a gap below it. Its core is what stands clear of the armless fill instead.
        out_ = A & ~ndi.binary_dilation(T, iterations=3) & (yy > L["y_neck"]) & (yy < L["y_crotch"])
        lab, n = ndi.label(ndi.binary_opening(out_, iterations=2))
        comps = [lab == k for k in range(1, n + 1)]
        comps = sorted([m for m in comps if m.sum() >= max(150, 0.002 * A.sum())], key=lambda m: -m.sum())[:2]
        if not comps:
            raise Refused("no armpit row and no arm clear of the armless fill: draw the arms clear of the body")
        y_pit = int(min(np.nonzero(m.any(1))[0].min() for m in comps))
    L["y_armpit"] = y_pit
    y_sh = L["y_neck"] + SHOULDER * (L["y_crotch"] - L["y_neck"])
    row = int(round(y_sh))
    trs = runs(T[row]) or [(xm - 1, xm + 1)]
    tr = min(trs, key=lambda r: 0 if r[0] <= xm < r[1] else min(abs(r[0] - xm), abs(r[1] - xm)))
    PP = np.dstack([xx, yy]).astype(np.float64)
    axes = []
    for core in comps:
        cy, cx_ = np.nonzero(core)
        pts = np.c_[cx_, cy].astype(np.float64)
        c = pts.mean(0)
        _, _, vt = np.linalg.svd(pts - c, full_matrices=False)
        axes.append((c, vt[0] if vt[0][1] > 0 else -vt[0]))
    meet = None
    if view == "side" and len(axes) == 2:                     # side: the two arms' axes meet at the
        (c1, u1), (c2, u2) = axes                             # shoulder (an inverted V from there)
        try:
            t = np.linalg.solve(np.array([u1, -u2]).T, c2 - c1)
            P = c1 + t[0] * u1
            if L["y_neck"] - 0.05 * L["h"] < P[1] < y_pit:
                meet = P
        except np.linalg.LinAlgError:
            meet = None
    arms = []
    for core, (c, ua) in zip(comps, axes):
        edt = ndi.distance_transform_edt(core)
        cy, cx_ = np.nonzero(core)
        sgn = 1 if cx_.mean() > L["x_mid"] else -1
        w = 2 * float(np.percentile(edt[core], 97))
        if level:                                           # the arm's axis where it meets the trunk
            P0 = np.array([(tr[0] + tr[1]) / 2, y_sh])
            J = c + float((P0 - c) @ ua) * ua
        elif view == "front":
            J = np.array([(tr[1] - 1 if sgn > 0 else tr[0]) - sgn * 0.5 * w, y_sh])
        elif meet is not None:
            J = meet + 0.3 * w * ua
        else:
            J = c + ((y_sh - c[1]) / ua[1]) * ua if abs(ua[1]) > 1e-3 else np.array([(tr[0] + tr[1]) / 2, y_sh])
        d = np.hypot(cx_ - J[0], cy - J[1])
        Tip = np.array([cx_[np.argmax(d)], cy[np.argmax(d)]], float)
        u = (Tip - J) / max(np.linalg.norm(Tip - J), 1e-6)
        nrm = np.array([-u[1], u[0]])
        tt, ss = (PP - J) @ u, (PP - J) @ nrm
        t1 = float(np.linalg.norm(Tip - J))
        cap = (tt < 0) & (np.hypot(xx - J[0], yy - J[1]) > 0.62 * w)
        capsule = (np.abs(ss) <= 0.5 * w + 3) & (tt >= -0.62 * w) & (tt <= t1 + 2) & ~cap
        mask = ((A & capsule & (yy > L["y_neck"])) | core)
        mask = largest(ndi.binary_closing(mask, structure=disk(2)) & A)
        tW, sW = wrist_at(tt[mask], ss[mask], t1)
        Wr = J + tW * u + sW * nrm
        arms.append({"J": J, "E": (J + Wr) / 2, "W": Wr, "Tip": Tip, "u": u, "w": w, "tW": tW, "level": level,
                     "tt": tt, "ss": ss, "full": mask, "core": core})
    sides = {}
    if view == "front":
        for g in arms:
            sides["R" if g["Tip"][0] < L["x_mid"] else "L"] = g
    else:
        fwd = 1 if facing == "right" else -1
        order = sorted(arms, key=lambda g: -fwd * (g["Tip"][0] - L["x_mid"]))
        over = arm_over(arms, A, S, T, Tf) if Tf is not None and len(arms) == 2 and not level else None
        if over is not None:
            L["arm_over"] = [int(v) for v in over]
            hi, lo = max(over), min(over)
            if hi >= ARM_OVER_MIN and lo <= 0.5 * hi:
                # the near arm is the one drawn over the body (its sleeve runs onto the torso; the
                # far one starts at the torso's edge), wherever its hand points; its shoulder sits
                # at the top of that sleeve, on its axis, half a width inside the cap
                gn = arms[int(np.argmax(over))]
                order = [gn] + [g for g in arms if g is not gn]
                J = gn["J_over"] - 0.5 * gn["w"] * gn["u"]
                reshape_arm(gn, J, A, L, xx, yy, PP)
                for g in order[1:]:               # the far shoulder: where its own arm goes behind the
                    c, ua = axes[next(i for i, x in enumerate(arms) if x is g)]     # body, half a width in
                    cy, cx_ = np.nonzero(g["core"])
                    t0 = float(((np.c_[cx_, cy] - c) @ ua).min())
                    reshape_arm(g, c + (t0 - 0.5 * g["w"]) * ua, A, L, xx, yy, PP)
        for name, g in zip(("near", "far"), order):
            sides[name] = g
    return sides


ARM_OVER_MIN = 400        # px of sleeve drawn over the body: below this neither arm is in front


def arm_over(arms, A, S, T, Tf):
    """Per arm (side view): the pixels inside the armless silhouette where the picture differs from
    the armless fill and that join the arm's own island, within one arm width of its axis: the
    sleeve drawn over the body. Sets g["J_over"], that sleeve's far end on the axis."""
    np, ndi = _np(), _ndi()
    diff = (np.abs(S[..., :3] - Tf[..., :3]).max(-1) > 40) & A & T & (Tf[..., 3] > 127)
    diff = ndi.binary_opening(diff, iterations=1)          # outlines redrawn a pixel off are not a sleeve
    H, W = A.shape
    yy, xx = np.mgrid[:H, :W]
    out = []
    for g in arms:
        lab, _ = ndi.label(diff | g["core"])
        ids = np.unique(lab[g["core"]])
        comp = np.isin(lab, ids[ids > 0]) & diff
        c = g["core"]
        cy, cx = np.nonzero(c)
        c0 = np.array([cx.mean(), cy.mean()])
        u = -g["u"]                                        # from the hand toward the shoulder
        nrm = np.array([-u[1], u[0]])
        tt = (xx - c0[0]) * u[0] + (yy - c0[1]) * u[1]
        ss = (xx - c0[0]) * nrm[0] + (yy - c0[1]) * nrm[1]
        band = comp & (np.abs(ss) <= g["w"]) & (tt > 0)
        out.append(float(band.sum()))
        if band.any():
            t95 = float(np.percentile(tt[band], 95))
            g["J_over"] = c0 + t95 * u
        else:
            g["J_over"] = g["J"].copy()
    return out


def wrist_at(tm, sm, t1):
    """The wrist: the narrowest cross-section at 50-80 % of the shoulder-to-tip axis (tm along it, sm
    across it, for the arm's pixels). Returns (its distance along the axis, the middle of that
    cross-section across it): a bent arm's axis can pass the wrist at its edge, and a joint on the
    outline turns the hand about a point half outside it."""
    np = _np()
    best, tW, sW = 1e9, 0.65 * t1, 0.0
    for a_ in np.linspace(0.5 * t1, 0.8 * t1, 16):
        sel = np.abs(tm - a_) < max(2.0, 0.02 * t1)
        if sel.sum() > 5:
            lo, hi = float(np.percentile(sm[sel], 3)), float(np.percentile(sm[sel], 97))
            if hi - lo < best:
                best, tW, sW = hi - lo, float(a_), (lo + hi) / 2
    return tW, sW


def reshape_arm(g, J, A, L, xx, yy, PP):
    """The arm's capsule, wrist and tip again from a new shoulder joint J (as find_arms does)."""
    np, ndi = _np(), _ndi()
    core, w = g["core"], g["w"]
    cy, cx_ = np.nonzero(core)
    d = np.hypot(cx_ - J[0], cy - J[1])
    Tip = np.array([cx_[np.argmax(d)], cy[np.argmax(d)]], float)
    u = (Tip - J) / max(np.linalg.norm(Tip - J), 1e-6)
    nrm = np.array([-u[1], u[0]])
    tt, ss = (PP - J) @ u, (PP - J) @ nrm
    t1 = float(np.linalg.norm(Tip - J))
    cap = (tt < 0) & (np.hypot(xx - J[0], yy - J[1]) > 0.62 * w)
    capsule = (np.abs(ss) <= 0.5 * w + 3) & (tt >= -0.62 * w) & (tt <= t1 + 2) & ~cap
    mask = ((A & capsule & (yy > L["y_neck"])) | core)
    mask = largest(ndi.binary_closing(mask, structure=disk(2)) & A)
    tW, sW = wrist_at(tt[mask], ss[mask], t1)
    Wr = J + tW * u + sW * nrm
    g.update(J=np.asarray(J, float), E=(J + Wr) / 2, W=Wr, Tip=Tip, u=u, tW=tW, tt=tt, ss=ss, full=mask)


def finish_arms(geo, A, S, torso, taken, view, ov):
    """Leftover sleeve beside an arm joins it; a far arm (side view) keeps only what shows and is
    swept on under the torso to the shoulder, so a swing never opens a gap. Returns the arm and
    hand masks and the picture each arm layer takes its pixels from."""
    np, ndi = _np(), _ndi()
    left = A & ~torso & ~taken
    for g in geo.values():
        left &= ~g["full"]
    lab, n = ndi.label(left)
    rest = np.zeros_like(A)
    for k in range(1, n + 1):
        m = lab == k
        ring = ndi.binary_dilation(m, iterations=2)
        best = max(geo.values(), key=lambda g: (ring & g["full"]).sum(), default=None)
        if best is not None and (ring & best["full"]).any():
            # sleeve beside the arm joins it; beside an arm held out level, a sliver behind the
            # shoulder cap or off to the side (a hood's edge above it) stays on the body
            tt, ss = best["tt"][m], best["ss"][m]
            if not best.get("level") or (float(np.median(tt)) >= -0.62 * best["w"] and
                                         float(np.median(np.abs(ss))) <= 0.75 * best["w"]):
                best["full"] = best["full"] | m
            else:
                rest |= m
    for name, g in geo.items():
        img = S.copy()
        if view == "side" and name == "far":
            hidden = g["full"] & torso
            shown = g["full"] & ~torso
            if shown.any() and hidden.any():
                t_b = float(np.percentile(g["tt"][shown], 1)) + 3
                ys, xs = np.nonzero(hidden)
                dt = np.maximum(t_b - g["tt"][ys, xs], 0)
                qx = np.clip(np.round(xs + dt * g["u"][0]), 0, A.shape[1] - 1).astype(int)
                qy = np.clip(np.round(ys + dt * g["u"][1]), 0, A.shape[0] - 1).astype(int)
                img[ys, xs] = S[qy, qx]
        if not (view == "side" and name == "far"):
            g["occluders"] = sleeve_fill(img, g, A)
        g["img"] = img
        g["arm"] = g["full"] & (g["tt"] <= g["tW"] + 2)
        g["hand"] = g["full"] & (g["tt"] > g["tW"] - ov)
    return rest


def sleeve_fill(img, g, A):
    """Where the upper arm lies over the body, the capsule also takes what is drawn there: a
    strap, a buckle, a chest stripe, drawstrings. Those belong to the body and would swing with
    the arm. Pixels unlike the sleeve (its colours, measured on the free forearm) or dark and
    thick (a strap, not a 1-3 px outline) are repainted in place from the sleeve around them.
    Returns the repainted mask; the torso layer keeps what was there."""
    np, ndi = _np(), _ndi()
    sleeve = g["core"] & (g["tt"] <= g["tW"])          # the forearm clear of the body
    if sleeve.sum() < 200:
        sleeve = g["core"]                              # a short forearm: the hand's colours join in
    over = g["full"] & ~ndi.binary_dilation(g["core"], iterations=2) & (g["tt"] <= g["tW"])
    if sleeve.sum() < 200 or not over.any():
        return np.zeros_like(A)
    rgb = img[..., :3]
    # the sleeve's colours: 16 levels a channel, a bin counts when 0.05 % of the forearm is in it
    q = lambda c: (np.clip(c, 0, 255) // 16).astype(int)
    hist = np.zeros((16, 16, 16), np.int64)
    qs = q(rgb[sleeve])
    np.add.at(hist, (qs[:, 0], qs[:, 1], qs[:, 2]), 1)
    known_bins = ndi.binary_dilation(hist >= max(3, 0.0005 * sleeve.sum()), iterations=1)
    qo = q(rgb)
    unlike = over & ~known_bins[qo[..., 0], qo[..., 1], qo[..., 2]]
    lum = luma(rgb)
    dark_lim, _, width = outline_style(img, A)
    # dark and wider than two outlines side by side (an arm's edge on the body's edge): a strap
    thick = ndi.binary_opening((lum < dark_lim) & over, structure=disk(width + 1))
    occ = (unlike | thick) & over
    occ = ndi.binary_opening(occ, iterations=1)
    lab_, n = ndi.label(occ)
    if n:
        sizes = ndi.sum(occ, lab_, range(1, n + 1))
        occ = np.isin(lab_, 1 + np.nonzero(sizes >= 30)[0])
    # a band of the sleeve's own (an armband) stays on the arm: a piece that spans the arm's whole
    # width and does not continue onto the body beside it, with what it encloses (its badge). A
    # strap spans the arm and continues; a drawstring ends on the arm but does not span it.
    occ &= ~own_pattern(occ, rgb, A & ~g["full"], g["ss"], g["w"])
    dark = (lum < dark_lim) & over                      # an occluder's own outline goes with it
    occ |= dark & ndi.binary_dilation(occ, iterations=4)
    occ = ndi.binary_dilation(occ, iterations=2) & over
    if not occ.any():
        return occ
    known = g["full"] & ~occ & (g["tt"] <= g["tW"]) & (lum >= dark_lim)   # sleeve, not its outline
    todo = occ.copy()
    for sig in (2, 4, 8, 16, 32, 64):                   # normalised convolution, finest scale first
        w = ndi.gaussian_filter(known.astype(np.float32), sig)
        ok = todo & (w > 1e-3)
        if ok.any():
            for c in range(3):
                v = ndi.gaussian_filter(np.where(known, rgb[..., c], 0).astype(np.float32), sig)
                img[..., c][ok] = (v / np.maximum(w, 1e-6))[ok]
            todo &= ~ok
        if not todo.any():
            break
    return occ


CROSS_MIN = 0.2           # share of the body just beside an occluder that must share its colour
SLEEVE_OWN_MAX = 0.05     # share of an arm's repainted pixels that were the sleeve's own pattern


def own_pattern(occ, rgb, body, ss, w, r=8):
    """The pieces of occ that are the sleeve's own band: each colour of a piece (light and dark
    apart) that spans >= 0.75 of the arm's width w across the arm (ss) and does not continue onto
    `body` (< CROSS_MIN of the body pixels within r px share its median colour, within 45), plus
    whatever such a band encloses."""
    np, ndi = _np(), _ndi()
    own = np.zeros_like(occ)
    lum = luma(rgb)
    gap = max(2, int(0.2 * w))            # a band's ends just past the capsule are still sleeve
    body = body & ~ndi.binary_dilation(~body & ndi.binary_dilation(occ, iterations=gap + r), iterations=gap)
    for part in (occ & (lum < 70), occ & (lum >= 70)):
        lab, n = ndi.label(part)
        for k in range(1, n + 1):
            c = lab == k
            if c.sum() < 30 or float(np.ptp(ss[c])) < 0.75 * w:
                continue
            ring = ndi.binary_dilation(c, iterations=r + gap) & body
            med = np.median(rgb[c], 0)
            if ring.sum() >= 10 and float((np.abs(rgb[ring] - med).max(-1) < 45).mean()) >= CROSS_MIN:
                continue                                  # it runs on over the body: a strap
            own |= c
    if own.any():
        own = ndi.binary_fill_holes(ndi.binary_dilation(own, iterations=3)) & occ
        lab, n = ndi.label(occ)                           # a badge inside the band goes with it
        inside = ndi.binary_fill_holes(ndi.binary_closing(own, iterations=6))
        for k in range(1, n + 1):
            c = lab == k
            if (c & ~inside).sum() < 0.1 * c.sum():
                own |= c
    return own


def sleeve_own(layers, S, A, sides, geo=None):
    """split.sleeve_own: of the arm pixels repainted away from the source (> 40), the share that is
    the sleeve's own band (own_pattern: spans the arm, does not continue onto the body)."""
    np, ndi = _np(), _ndi()
    tot, own, per = 0, 0, {}
    for k in sides:
        a = layers.get(f"arm_{k}")
        if a is None or k == "far":                    # a far arm's hidden part is swept on purpose
            continue
        on = a[..., 3] > 127
        rep = on & (np.abs(a[..., :3] - S[..., :3]).max(-1) > 40) & A
        rep = ndi.binary_opening(rep, iterations=1)
        if not rep.any():
            continue
        g = (geo or {}).get(k)
        if g is None:
            continue
        own_m = own_pattern(rep, S[..., :3], A & ~ndi.binary_dilation(on, iterations=1), g["ss"], g["w"])
        n_own = int(own_m.sum())
        tot += int(rep.sum())
        own += n_own
        per[f"arm_{k}"] = {"repainted": int(rep.sum()), "own": n_own}
    v = own / max(tot, 1)
    return gate("split.sleeve_own", round(v, 4), SLEEVE_OWN_MAX, v <= SLEEVE_OWN_MAX, per_arm=per)


def split(src_path: Path, fills_path: Path, out: Path, overlap=22, far_arm="shown", depth=None,
          hair_chain=False, fault=None, eyes_mode="auto") -> dict:
    """`fault` (the selftest's fault cases) breaks one step a gate must then catch: "underpaint"
    (split.face_under), "iris" (an iris pushed out of its eye: split.iris), "hair_margin" (the back
    hair cut at the head's edge: split.hair_back), "pivot" (the head pivoting about its mouth:
    split.head_pivot), "swap" (a swap state cut empty: split.names)."""
    np, ndi = _np(), _ndi()
    fsm = fs()
    fills = json.loads(fills_path.read_text(encoding="utf-8"))
    fd = fills_path.parent
    notes = []

    def usable(k):
        r = fills["fills"].get(k)
        return r is not None and r.get("pass", True) is not False and r.get("usable", True) is not False
    view, facing = fills["view"], fills.get("facing", "front")
    S = load(src_path)
    H, W = S.shape[:2]
    if [W, H] != fills["canvas"]:
        raise Refused(f"KEYED.png is {W}x{H}; the fills were made for {fills['canvas']}")
    base = fills["fills"].get("head_base") or {}
    if base.get("pass") and (fd / "source_keyed.png").is_file():
        x0, y0, x1, y1 = (int(v) for v in base["box"])   # the head fills are edits of the base head
        pm = lambda X: np.concatenate([X[..., :3] * X[..., 3:4] / 255, X[..., 3:4]], -1)
        kept, here = pm(load(fd / "source_keyed.png")[y0:y1, x0:x1]), pm(S[y0:y1, x0:x1])
        if kept.shape != here.shape or np.abs(kept - here).max() > 2:
            raise Refused("fills.json has a head_base: split the fills' source_keyed.png, which carries "
                          "the base head the head fills were edited from, not the keyed concept")
    props = list(fills.get("props") or [])
    need = ["noarms", "bald"] + list(SWAP_FULL) + [f"{k}_{p}" for p in props for k in ("prop", "noprop")]
    for k in need:
        if k not in fills["fills"]:
            raise Refused(f"fills.json has no {k!r} fill")
    F = {k: load(fd / v["png"]) for k, v in fills["fills"].items()}
    S0 = S
    A0 = A = S[..., 3] > 127
    P = {}
    if props:                         # held props: the body is cut from the picture with them removed
        ok_iso = {p: fills["fills"][f"prop_{p}"].get("pass", True) is not False for p in props}
        ok_np = {p: fills["fills"][f"noprop_{p}"].get("pass", True) is not False for p in props}
        S, P = body_without_props(S0, A0, {p: F[f"noprop_{p}"] if ok_np[p] else None for p in props},
                                  {p: F[f"prop_{p}"] if ok_iso[p] else None for p in props})
        A = S[..., 3] > 127
    PA = np.zeros_like(A0)
    for v in P.values():
        PA |= v["vis"]
    PA = ndi.binary_dilation(PA, iterations=3) if PA.any() else PA
    Tfill = F["noarms"]
    T = smooth((Tfill[..., 3] > 127) & ndi.binary_dilation(A, iterations=1), 2)
    T = largest(T)                    # the fill may widen into the gaps beside the arms: clipped
    L = landmarks(A, T, view)
    ov = int(overlap)
    yy, xx = np.mgrid[:H, :W]
    sd = ("R", "L") if view == "front" else ("near", "far")
    geo = find_arms(A, S, T, L, view, facing, ov, Tfill)
    hidden = {}
    if far_arm == "hidden" and view == "side" and "near" in geo and "far" not in geo:
        # chosen by a person: the far arm is wholly behind the body (or a shield). It gets bones,
        # hanging from the near arm's shoulder a little forward, and no layers.
        g = geo["near"]
        fwd = 1 if facing == "right" else -1
        ln = float(np.linalg.norm(g["W"] - g["J"]))
        u = np.array([0.26 * fwd, 0.966])
        hidden["far"] = {"J": g["J"].copy(), "E": g["J"] + 0.5 * ln * u, "W": g["J"] + ln * u,
                         "Tip": g["J"] + 1.3 * ln * u, "hand": np.zeros_like(A), "arm": np.zeros_like(A)}
    allarms = np.zeros_like(A)
    for g in geo.values():
        allarms |= g["full"]
    # the body picture: the source, and the armless fill wherever an arm covered the body
    B = S.copy()
    under = T & np.any([g["full"] for k, g in geo.items() if k != "far"] or [np.zeros_like(A)], axis=0)
    B[under] = Tfill[under]
    y_lo = L["y_neck"] + int(0.55 * (L["y_crotch"] - L["y_neck"]))
    y_hem, hem_frac = hem_row(B, T, y_lo, L["y_crotch"] - 4)
    if y_hem is None or hem_frac < 0.5:
        y_hem = int(L["y_crotch"] - 0.2 * (L["y_crotch"] - L["y_neck"]))
    L["y_hem"], L["hem_edge"] = int(y_hem), round(hem_frac, 3)
    h = L["h"]
    bones, parts, joints = [], {}, {}

    def bone(name, parent, head, tail):
        bones.append({"name": name, "parent": parent or "", "hx": float(head[0]), "hy": float(head[1]),
                      "tx": float(tail[0]), "ty": float(tail[1])})

    x_mid, y_neck, y_top, y_crotch = L["x_mid"], L["y_neck"], L["y_top"], L["y_crotch"]
    y_hip = (y_hem + y_crotch) / 2
    y_mid = (y_neck + y_hem) / 2
    trunk_x = lambda y: float(np.mean(np.nonzero(T[int(y)])[0])) if T[int(y)].any() else x_mid
    bone("hips", None, (trunk_x(y_hip), y_hip), (trunk_x(y_mid), y_mid))
    bone("chest", "hips", (trunk_x(y_mid), y_mid), (x_mid, y_neck + 8))
    bone("head", "chest", (x_mid, y_neck + 8), (x_mid, y_top))
    y_eye = y_top + 0.62 * (y_neck - y_top)
    bone("face", "head", (x_mid, y_eye), (x_mid, y_eye - 0.2 * (y_neck - y_top)))
    bone("hair", "head", (x_mid, y_top + 0.35 * (y_neck - y_top)), (x_mid, y_top))
    for k, g in geo.items():
        bone(f"upperarm_{k}", "chest", g["J"], g["E"])
        bone(f"forearm_{k}", f"upperarm_{k}", g["E"], g["W"])
        bone(f"hand_{k}", f"forearm_{k}", g["W"], g["Tip"])
        joints[f"shoulder_{k}"], joints[f"elbow_{k}"], joints[f"wrist_{k}"] = g["J"], g["E"], g["W"]
    for k, g in hidden.items():
        bone(f"upperarm_{k}", "chest", g["J"], g["E"])
        bone(f"forearm_{k}", f"upperarm_{k}", g["E"], g["W"])
        bone(f"hand_{k}", f"forearm_{k}", g["W"], g["Tip"])
    torso, torso_img = shape_torso(S, A, T, B, geo, allarms, L, yy, xx)
    parts["torso"] = {"mask": torso, "img": torso_img, "bones": ["hips", "chest"], "bw": 0.04 * h}
    rest = finish_arms(geo, A, S, torso, ~((yy > y_neck) & (yy <= y_hem)), view, ov)
    parts["torso"]["mask"] = parts["torso"]["mask"] | rest
    for k, g in geo.items():
        parts[f"arm_{k}"] = {"mask": g["arm"], "img": g["img"], "bones": [f"upperarm_{k}", f"forearm_{k}"], "bw": 0.35 * g["w"]}
        parts[f"hand_{k}"] = {"mask": g["hand"], "img": g["img"], "bones": [f"forearm_{k}", f"hand_{k}"], "bw": 0.6 * ov}
    lower = T & (yy > y_crotch - ov)
    lab, n = ndi.label(T & (yy > y_crotch))
    comps = sorted([(lab == i + 1) for i in range(n)], key=lambda m: -m.sum())[:2]
    legs = {}
    if len(comps) == 2:
        cx = [float(np.nonzero(m)[1].mean()) for m in comps]
        if view == "front":
            keys = ["R", "L"] if cx[0] < cx[1] else ["L", "R"]
        else:
            fwd = 1 if facing == "right" else -1
            keys = ["near", "far"] if fwd * cx[0] > fwd * cx[1] else ["far", "near"]
        rr = sorted(runs(T[y_crotch + 2]), key=lambda r: -(r[1] - r[0]))[:2]
        rr.sort()
        x_split = (rr[0][1] + rr[1][0]) / 2 if len(rr) == 2 else (cx[0] + cx[1]) / 2
        for k, m, x in zip(keys, comps, cx):
            sel = (xx < x_split) if x == min(cx) else (xx >= x_split)
            legm = (m | (lower & sel & (yy <= y_crotch))) & T
            ly = np.nonzero(legm.any(1))[0]
            y_b = int(ly.max())
            ll = y_b - y_crotch
            ws = {y: int(legm[y].sum()) for y in range(int(y_b - 0.22 * ll), int(y_b - 0.03 * ll))}
            y_ank = min(ws, key=lambda y: ws[y]) if ws else int(y_b - 0.1 * ll)
            lx = lambda y, m_=legm: float(np.nonzero(m_[int(y)])[0].mean()) if m_[int(y)].any() else x_split
            hipj = (lx(y_crotch + 4), y_hip)
            aj = (lx(y_ank), y_ank)
            ky = (y_crotch + y_ank) / 2
            kj = (lx(ky), ky)
            foot = legm & (yy >= y_ank - 4)
            fy, fx = np.nonzero(foot)
            if view == "front":
                toe = (float(fx.mean()), float(fy.max()))
            else:
                toe = (float(fx.max() if facing == "right" else fx.min()), float(fy.mean()))
            legs[k] = legm
            bone(f"thigh_{k}", "hips", hipj, kj)
            bone(f"shin_{k}", f"thigh_{k}", kj, aj)
            bone(f"foot_{k}", f"shin_{k}", aj, toe)
            joints[f"hip_{k}"], joints[f"knee_{k}"], joints[f"ankle_{k}"] = hipj, kj, aj
            parts[f"leg_{k}"] = {"mask": legm & (yy < y_ank + ov) & (yy > y_crotch - ov), "img": B,
                                 "bones": [f"thigh_{k}", f"shin_{k}"], "bw": 0.026 * h}
            parts[f"foot_{k}"] = {"mask": foot, "img": B, "bones": [f"shin_{k}", f"foot_{k}"], "bw": 0.008 * h}
    legmask = np.zeros_like(A)
    for k in legs:
        legmask |= parts[f"leg_{k}"]["mask"] & (yy > y_crotch + 6)
    pelvis = T & (yy > y_hem - ov) & (yy <= y_crotch + 6) & ~legmask
    if view == "side" and "near" in legs:  # the near thigh is drawn over the pelvis from its hip joint
        hx, hy = joints["hip_near"]       # down: a swing carries the whole shorts leg, and the pelvis
        side = (xx < x_split) if hx < x_split else (xx >= x_split)        # under it shows the rest
        parts["leg_near"]["mask"] |= T & side & (yy > hy) & (yy <= y_crotch + 6)
    parts["pelvis"] = {"mask": pelvis, "img": B, "bones": ["hips"]}
    # head, hair, face
    HB = F["bald"]
    hbA = HB[..., 3] > 127
    head = hbA & (yy < y_neck + ov) & ((yy < y_neck) | (np.abs(xx - x_mid) < 0.5 * L["neck_w"] + 4))
    head &= A | (yy >= y_neck)            # a bald skull drawn larger than the hair never shows round it
    # what hangs from the head past the neck row (an earring, a lock beside the neck): the islands
    # the bald fill and the source both draw below that row, cut by it, clear of the trunk and
    # smaller than an arm, stay on the head
    labh, nh = ndi.label(A & hbA & (yy >= y_neck))
    xm_ = int(round(x_mid))
    for k in range(1, nh + 1):
        m = labh == k
        if m[y_neck:, max(xm_ - 2, 0):xm_ + 3].any() or not m[y_neck:y_neck + 2].any() or m.sum() >= ARM_ISLAND_MIN * A.sum():
            continue
        head |= m
        parts["torso"]["mask"] = parts["torso"]["mask"] & ~m
    diff = np.abs(S[..., :3] - HB[..., :3]).max(-1)
    hair = A & (yy < y_neck) & (~hbA | (diff > 45)) & ~PA
    # pale hair on fair skin (silver, blond) differs from the bald scalp by less than that in
    # value: there the hue tells them apart (skin is warm; R-G and G-B both move). Such pixels
    # are hair only where they join hair found the plain way, so a tinted cheek stays skin
    cs, cb = S[..., :3], HB[..., :3]
    hue = np.maximum(np.abs((cs[..., 0] - cs[..., 1]) - (cb[..., 0] - cb[..., 1])),
                     np.abs((cs[..., 1] - cs[..., 2]) - (cb[..., 1] - cb[..., 2])))
    pale = ndi.binary_opening(A & (yy < y_neck) & (diff > 10) & (hue > 10) & ~PA, iterations=2)
    lab, _ = ndi.label(hair | pale)
    hair |= pale & np.isin(lab, np.unique(lab[hair]))
    hair = ndi.binary_opening(hair, iterations=1)
    hair = largest(hair, keep_frac=0.02)
    hair = ndi.binary_closing(hair, iterations=2) & A
    # hair near the skin's colour (blond on a fair scalp) reads as scalp in patches: the small
    # holes the hair encloses are hair
    holes, nh = ndi.label(ndi.binary_fill_holes(hair) & ~hair)
    if nh:
        sz = ndi.sum(np.ones_like(holes), holes, range(1, nh + 1))
        hair |= np.isin(holes, [k + 1 for k in range(nh) if sz[k] < 0.02 * hbA.sum()]) & A & ~PA
    parts["head"] = {"mask": head, "img": HB, "bones": ["head"]}
    # a spring layer hangs from its top: `flip` weights it along its own bone, the crown on the
    # parent, the tips on the spring bone (hang() seats that bone once the layer's mask is final)
    parts["hair_front"] = {"mask": hair, "img": S, "bones": ["head", "hair"], "bw": 0.033 * h, "flip": True}

    def patch(variant, y0, y1):
        d2 = np.abs(variant[..., :3] - S[..., :3]).max(-1)
        m0 = (d2 > 40) & (yy > y0) & (yy < y1) & A & ~hair & (variant[..., 3] > 127) & ~PA
        m = ndi.binary_opening(m0, iterations=1)
        m = largest(m, keep_frac=0.15) if m.any() else m
        if m.any():                           # thin strokes joined to it (a mouth line's ends) belong too
            lab, _ = ndi.label(m0 | m, structure=np.ones((3, 3)))
            m |= np.isin(lab, np.unique(lab[m]))
        m = ndi.binary_dilation(m, iterations=6)
        return ndi.binary_fill_holes(m) & A & ~hair & (variant[..., 3] > 127)

    # the states each category has: a half state only when its fill passed and reads as one
    states = []
    for st in SWAP_STATES:
        if st[3] is None or st[5] or usable(st[3]):
            states.append(st)
        elif st[3] in fills["fills"]:
            notes.append(f"{st[2]}: its fill did not pass as a state between the two; {st[0]} swaps without it")
    alts = {c: [st[3] for st in states if st[0] == c and st[3]] for c in ("eyes", "mouth")}
    hh = y_neck - y_top                        # eyes in the face's middle band, the mouth below them
    em = np.zeros_like(A)                      # one mask per category, the union over its states, so
    for k in alts["eyes"]:                     # every state is the same patch on the same mesh
        em |= patch(F[k], y_top + 0.35 * hh, y_top + 0.85 * hh)
    eb = int(np.nonzero(em.any(1))[0].max()) if em.any() else int(y_top + 0.7 * hh)
    mm = np.zeros_like(A)
    for k in alts["mouth"]:
        mm |= patch(F[k], eb + 0.02 * hh, y_neck + 0.05 * hh)
    mm &= ~em
    # the blank face: used only when it draws skin where the eyes and mouth are (an edit asked for
    # a blank face can keep the eyes)
    blank = F["face_blank"] if usable("face_blank") else None
    if blank is not None:
        ch = np.zeros_like(A)
        for c_, m_ in (("eyes", em), ("mouth", mm)):
            for k in alts[c_]:
                ch |= m_ & (np.abs(F[k][..., :3] - S[..., :3]).max(-1) > 40)
        bg = fsm.blank_gate(blank, S, A, ch)
        if not bg["pass"]:
            notes.append(f"face_blank still draws the eyes or mouth (fill.blank {bg['value']} < {fsm.BLANK_MIN}): "
                         "not used; redo it with fills --only face_blank")
            blank = None
    if blank is None and "face_blank" in fills["fills"]:      # asked for and not usable: made here
        blank = fsm.local_blank(HB, em, mm)
        if blank is not None:
            notes.append("no usable face_blank fill: the blank face is the bald fill with skin painted over its "
                         "eyes, brows and mouth")
    if blank is not None and em.any():        # room for an iris to travel under the lids: the eye
        lab_, n_ = ndi.label(em)              # patch grows by a tenth of an eye's width, so every
        wid = [np.ptp(np.nonzero(lab_ == i + 1)[1]) + 1 for i in range(n_)]       # state still hides it
        ok_ = A & ~hair & ~PA & ~ndi.binary_dilation(mm, iterations=2) & (yy > y_top + 0.3 * hh)
        for k in alts["eyes"]:
            ok_ &= F[k][..., 3] > 127
        grown = ndi.binary_dilation(em, iterations=max(2, int(round(0.1 * max(wid))))) & ok_ & ~em
        if n_ > 1:                            # two eyes stay two patches: nothing where they would meet
            ix_ = ndi.distance_transform_edt(lab_ == 0, return_distances=False, return_indices=True)
            near_ = lab_[ix_[0], ix_[1]]
            seam = (ndi.maximum_filter(near_, 5) != ndi.minimum_filter(near_, 5))
            grown &= ~seam
        em = em | grown
    cat_mask = {"eyes": em, "mouth": mm}
    for c, _, lay, fill, hid, _ in states:
        parts[lay] = {"mask": cat_mask[c], "mesh": cat_mask[c], "img": S if fill is None else F[fill], "bones": ["face"]}
        if hid:
            parts[lay]["hidden"] = True
    # the torso is drawn over the head (a collar or hood over the neck) and starts at the neck
    # row, which on a hooded figure can sit as high as the mouth: it must never cover a face swap
    parts["torso"]["mask"] = parts["torso"]["mask"] & ~ndi.binary_dilation(em | mm, iterations=2)
    # the head pivots at the bottom of the neck, not at the cut row: the chin and neck go to the
    # head layer, which runs --overlap px under the collar below the pivot
    dark_lim, _, o_w = outline_style(S, A)
    piv = neck_pivot(S, A, em, mm, L, dark_lim, o_w)
    if piv is not None and piv["y"] > y_neck + 8:
        reg = piv["region"]
        col = (yy >= piv["y"]) & (yy < piv["y"] + ov) & (xx >= piv["x0"] - 4) & (xx <= piv["x1"] + 4) & A
        # a margin round the chin runs under the torso, so a turned head never opens the cut
        margin = ndi.binary_dilation(reg, iterations=max(2, ov // 2)) & A & (yy >= y_neck)
        parts["head"]["mask"] = (head & (yy < y_neck)) | reg | col | margin | \
            (head & (yy >= y_neck) & ~parts["torso"]["mask"])
        himg = HB.copy()
        himg[yy[:, 0] >= y_neck] = S[yy[:, 0] >= y_neck]
        parts["head"]["img"] = himg
        parts["torso"]["mask"] = parts["torso"]["mask"] & ~reg
        bm = {b["name"]: b for b in bones}
        bm["chest"]["tx"], bm["chest"]["ty"] = piv["x"], float(piv["y"])
        bm["head"]["hx"], bm["head"]["hy"] = piv["x"], float(piv["y"])
    if piv is not None:
        L["y_neck_pivot"], L["y_mouth"], L["y_eye"] = int(piv["y"]) if piv["y"] > y_neck + 8 else y_neck + 8, \
            round(piv["y_mouth"], 1), round(piv["y_eye"], 1)
    if fault == "pivot":                      # the head pivoting about its mouth
        next(b for b in bones if b["name"] == "head")["hy"] = float(piv["y_mouth"]) if piv is not None else y_top + 0.8 * hh
    # ---- the face in motion: what the patches cover at rest, the eye's own layers, the brows,
    # the head painted skin under them, the safe shift, the back hair
    keep_of = {c: (largest(m, keep_frac=0.6) if m.any() else m) for c, m in cat_mask.items()}
    U = keep_of["eyes"] | keep_of["mouth"]
    drawn = np.zeros_like(A)                  # the features that move: what any state changes
    for c in alts:
        for k in alts[c]:
            drawn |= keep_of[c] & (np.abs(F[k][..., :3] - S[..., :3]).max(-1) > 40)
    eyes, brows = [], {}
    if blank is not None:
        eyes, n_ = fsm.eye_parts(S, blank, keep_of["eyes"], view)
        notes += n_
        xm = float(np.mean([e["centre"][0] for e in eyes])) if len(eyes) == 2 else x_mid
        brows = fsm.brow_parts(HB, blank, parts["head"]["mask"] & (yy < y_neck), keep_of["eyes"], view, xm)
    else:
        notes.append("no usable face_blank fill: no iris, eye white or brow layers, the head painted from the "
                     "skin round the eyes and mouth")
    hole = np.zeros_like(A)
    for e in eyes:
        k = e["side"]
        cx, cy = e["centre"]
        bone(f"pupil_{k}", "face", (cx, cy), (cx, cy - max(2.0, 0.04 * hh)))
        parts[f"iris_{k}"] = {"mask": e["iris"], "img": e["iris_img"], "bones": [f"pupil_{k}"]}
        parts[f"eye_white_{k}"] = {"mask": e["white"], "img": e["white_img"], "bones": ["face"]}
        hole |= e["opening"]
    for k, m in brows.items():                # drawn whole by the bald fill, they ride on the face bone
        parts[k] = {"mask": m, "img": HB, "bones": ["face"]}
        U = U | m
        drawn |= m
    if eyes:
        parts["eyes_open"]["mask"] = em & ~hole
        if fault == "iris":                   # the first iris pushed out below its eye patch
            e = eyes[0]
            dy = int(np.ptp(np.nonzero(e["comp"].any(1))[0])) + 2
            pi = parts[f"iris_{e['side']}"]
            pi["mask"], pi["img"] = fsm.shifted(pi["mask"], 0, dy), fsm.shifted(pi["img"], 0, dy)
    if fault == "swap":                       # a swap state cut empty
        parts[SWAP_HIDDEN[-1]]["mask"] = np.zeros_like(A)
    face_info, max_shift, face_g, skin, patch_skin, lid_info = None, 0, None, None, {}, []
    head_w = fsm.head_width(parts["head"]["mask"], y_neck)
    if U.any():
        skin, skin_rgb = face_skin(S, A, em, mm, dark_lim, o_w)
        if skin_rgb is None:                  # no skin read round the mouth: the head's own median
            near = ndi.binary_dilation(U, iterations=8) & ~U & parts["head"]["mask"]
            near &= luma(parts["head"]["img"][..., :3]) >= dark_lim
            skin_rgb = np.median(parts["head"]["img"][near][:, :3], 0) if near.any() else np.array([230.0, 190, 165])
        if fault != "underpaint":
            parts["head"]["img"], up_info = fsm.underpaint(parts["head"]["img"], U & parts["head"]["mask"], blank, skin)
        else:
            up_info = {"method": "none", "px": 0}
        # a state carries what it draws, not the skin round it: the head under it is skin already,
        # so each state's layer shrinks to the pixels that differ from that head (grown 2 px, the
        # ring in the head's own colour). A lid state stays solid over the eye opening, which it
        # hides. The mesh stays the category's whole patch, the same for every state.
        under = parts["head"]["img"]
        if up_info.get("method") != "none" and fault != "underpaint":
            lid_zone = ndi.binary_dilation(hole, iterations=max(3, int(round(0.03 * head_w)))) if hole.any() else hole
            # the open state stays solid where the iris can come out from under the opening: the
            # iris swept over its gaze travel, 2 px more
            sweep = np.zeros_like(hole)
            for e in eyes or []:
                rx, ry = int(np.ceil(e.get("rx", 0))) + 2, int(np.ceil(e.get("ry", 0))) + 2
                sweep |= ndi.binary_dilation(e["iris"], structure=np.ones((2 * ry + 1, 2 * rx + 1), bool))
            for c, _, lay, fill, hid, _ in states:
                pm, img = parts[lay]["mask"], parts[lay]["img"]
                if not pm.any():
                    continue
                own = pm & (np.abs(img[..., :3] - under[..., :3]).max(-1) > PATCH_OWN)
                lab_o, n_o = ndi.label(own)               # a speck of a few pixels is the fill's noise
                if n_o:
                    sz_o = ndi.sum(own, lab_o, range(1, n_o + 1))
                    own = np.isin(lab_o, [k + 1 for k in range(n_o) if sz_o[k] >= 8])
                if c == "eyes":
                    own |= pm & (lid_zone if hid else sweep)
                tight = ndi.binary_fill_holes(ndi.binary_dilation(own, iterations=2)) & pm
                if c == "eyes" and not hid:
                    tight &= ~hole
                if not tight.any():
                    continue
                ring = tight & ~own
                img = img.copy()
                img[ring, :3] = under[ring, :3]
                before = pm & ~lid_zone
                patch_skin[lay] = [round(float((before & ~own).sum()) / max(int(before.sum()), 1), 4),
                                   round(float((ring & ~lid_zone).sum()) / max(int((tight & ~lid_zone).sum()), 1), 4)]
                parts[lay]["mask"], parts[lay]["img"] = tight, img
        # the lids: per eye the open state's part above the opening's middle (the upper lash and
        # lid line) with a strip of the head's skin over it is a layer of its own, weighted to a
        # lid bone by column (each column travels its own share of the opening's height there) and
        # by row (the strip's top stays on the face, the lash rides the bone whole). Lowered, the
        # strip stretches over the eye; the closed state then swaps in over it.
        lids = []
        if eyes and eyes_mode != "swap" and up_info.get("method") != "none" and fault != "underpaint":
            keep_out = np.zeros_like(A)                 # a brow the strip would paint over stays whole
            for n_ in parts:
                if n_.startswith("brow_"):
                    keep_out |= ndi.binary_dilation(parts[n_]["mask"], iterations=1)
            lids, lid_why = cut_lids(eyes, parts, under, hole, head_w, keep_out)
            if not lids:
                notes.append(f"no lid layers ({lid_why}): the eyes close by their drawn states only")
        if lids and (parts["eyes_open"]["mask"] & ~np.any([ld["mask"] for ld in lids], 0)).sum() < 9:
            # an eye with no lower lash leaves the open state empty: it keeps a 3 px square of the
            # head's own skin under the first opening, so the label still has a sprite
            oy = np.nonzero((hole & (np.abs(xx - lids[0]["pivot"][0]) < 3)).any(1))[0]
            ay, ax = (int(oy.max()) if len(oy) else int(lids[0]["pivot"][1])) + 4, int(round(lids[0]["pivot"][0]))
            sq = np.zeros_like(A)
            sq[ay:ay + 3, ax - 1:ax + 2] = True
            sq &= parts["eyes_open"]["mesh"] & (under[..., 3] > 127)
            io = parts["eyes_open"]["img"].copy()
            io[sq] = under[sq]
            parts["eyes_open"]["img"], parts["eyes_open"]["mask"] = io, parts["eyes_open"]["mask"] | sq
        for ld in lids:
            k = ld["side"]
            bone(f"lid_{k}", "face", ld["pivot"], (ld["pivot"][0], ld["pivot"][1] - max(2.0, 0.04 * hh)))
            parts[f"lid_{k}"] = {"mask": ld["mask"], "img": ld["img"], "bones": ["face", f"lid_{k}"], "depth": ld["weight"]}
            parts["eyes_open"]["mask"] = parts["eyes_open"]["mask"] & ~ld["mask"]
            for lay in ("eyes_half", "eyes_closed"):        # a drawn lid state hides the lid at rest too
                if lay in parts and parts[lay]["mask"].any():
                    parts[lay]["mask"] = parts[lay]["mask"] | (ld["rest"] & parts[lay]["mesh"])
            lid_info.append({"bone": f"lid_{k}", "dx": 0.0, "dy": ld["travel"]})

        def layer_of(n):
            a = np.zeros((H, W, 4), np.float32)
            m = parts[n]["mask"] & (U if n in SWAP_LAYERS else True)
            a[m] = parts[n]["img"][m]
            return a
        shown_face = [n for n in parts if (n in SWAP_LAYERS or n.startswith(("iris_", "eye_white_", "brow_", "lid_")))
                      and not parts[n].get("hidden")]
        face_g, max_shift = fsm.face_under(layer_of("head"), [layer_of(n) for n in shown_face], S, drawn,
                                           skin_rgb, head_w, patch_px=int(U.sum()))
        face_g["underpaint"] = up_info
        face_info = {"head_w": round(head_w, 1), "max_shift": int(max_shift)}
        if max_shift < 1:
            notes.append(f"the face has no room to shift (limited by {face_g.get('limited_by')}): the head turn moves nothing")
    # the hair: what stands clear of the bald head is the back hair, a layer under the head that
    # runs on under it by the shift and 2 px, so a turned head never opens a gap at its edge
    # the locks at the temples stay on the head: a fringe that slides or swings moves over the
    # forehead, never off the skull's edge (the bald head's forehead row gives its half width)
    row = hbA[int(y_top + 0.3 * hh)] if 0 <= int(y_top + 0.3 * hh) < H else hbA[0]
    cols = np.nonzero(row)[0]
    if len(cols) > 8:
        parts["hair_front"]["centre"] = (float(cols.mean()), float(np.ptp(cols) + 1) / 2)
    back, back_g = back_hair(hair, hbA, head_w), None
    if back is not None:
        reach = int(max_shift) + 2
        cover = (parts["head"]["mask"] | (hair & ~back)) & ~back
        ext = (ndi.distance_transform_edt(~back) <= (0 if fault == "hair_margin" else reach)) & cover
        inner = ndi.binary_erosion(back, iterations=4)             # off the outline: the run-on is hair, not line
        img, left = fsm.spread(np.where(back[..., None], S, 0).astype(np.float32), inner if inner.any() else back, ext)
        ext &= ~left
        parts["hair_front"]["mask"] = hair & ~back
        parts["hair_back"] = {"mask": back | ext, "img": img, "bones": ["head", "hair_back"], "flip": True,
                              "bw": max(0.033 * h, 0.2 * (float(np.ptp(np.nonzero(back.any(1))[0])) + 1))}
        bone("hair_back", "head", (x_mid, y_top), (x_mid, y_top + 1))
        hang(bones[-1], back)
        back_g = (back, reach)
    else:
        notes.append("no hair standing clear of the bald head: no hair_back layer")
    fm = parts["hair_front"]["mask"]
    front_any = bool(fm.any())
    hang(next(b for b in bones if b["name"] == "hair"), fm)
    if front_any:
        parts["hair_front"]["bw"] = max(0.033 * h, 0.2 * (float(np.ptp(np.nonzero(fm.any(1))[0])) + 1))
    if hair_chain and front_any:
        # two segments: the spring bone ends halfway, hair_tip carries the lower half
        b = next(b for b in bones if b["name"] == "hair")
        mid = ((b["hx"] + b["tx"]) / 2, (b["hy"] + b["ty"]) / 2)
        tip = (b["tx"], b["ty"])
        b["tx"], b["ty"] = mid
        bone("hair_tip", "hair", mid, tip)
        parts["hair_front"]["bones"] = ["head", "hair", "hair_tip"]
    # the head turn: by group (the face, the fringe more, the back hair the other way), or with a
    # depth map that passed its gate, by depth: each vertex of the head layer weighted to head_fwd
    # by how far forward it stands, from the face's far edge (0, the 10th percentile of the skin)
    # to the eyes and mouth (1, their median; what is nearer moves no further), fading to 0 over
    # the 12 % of the head width inside the skull's edge, so the outline holds still. The features
    # ride at the depth of the skin under them, the fringe at its own.
    dfield, why = depth_field(depth, (H, W))
    draw = None
    if dfield is not None and not U.any():
        dfield, why = None, "no eye or mouth patch to read it at"
    if dfield is not None:
        skull = parts["head"]["mask"] & (yy < y_neck)
        fm_ = (skin & skull) if skin is not None and (skin & skull).sum() > 200 else (skull & ~hair)
        if fm_.sum() < 50:
            dfield, why = None, "no face skin to read it on"
        else:
            lo, hi = float(np.percentile(dfield[fm_], 10)), float(np.median(dfield[U]))
            if hi - lo < 0.05:
                dfield, why = None, "the eyes and mouth stand no further forward than the face's edge"
            else:
                e_ = np.clip(ndi.distance_transform_edt(skull) / max(0.12 * head_w, 1.0), 0, 1)
                draw = (dfield - lo) / (hi - lo)
                dfield = np.clip(draw, 0, 1) * e_ * e_ * (3 - 2 * e_)
    if depth is not None and dfield is None:
        notes.append(f"--depth not used ({why}): the head turns by group")
    if face_info is not None:
        par = []
        k_face, k_hair = 1.0, 1.4
        if dfield is not None:
            y_piv = L.get("y_neck_pivot", y_neck + 8)
            fade = np.clip((y_piv - yy) / max(y_piv - L.get("y_mouth", y_neck), 1.0), 0, 1)
            b = next(b for b in bones if b["name"] == "head")
            bone("head_fwd", "head", ((b["hx"] + b["tx"]) / 2, (b["hy"] + b["ty"]) / 2), (b["tx"], b["ty"]))
            parts["head"]["bones"] = ["head", "head_fwd"]
            parts["head"]["depth"] = dfield * fade * fade * (3 - 2 * fade)       # the neck's base stays put
            par.append({"bone": "head_fwd", "k": 1.0})
            k_face = round(float(np.median(dfield[U])), 3)
            if front_any:
                c = parts["hair_front"].get("centre")
                mid = fm & (np.abs(xx - c[0]) < 0.6 * c[1]) if c else fm
                k_hair = round(float(np.clip(np.median(draw[mid if mid.any() else fm]), k_face, 1.4)), 3)
        par.append({"bone": "face", "k": k_face})
        if front_any:
            par.append({"bone": "hair", "k": k_hair})
        if "hair_back" in parts:
            par.append({"bone": "hair_back", "k": -0.6})
        face_info["parallax"] = par
        # both eyes travel alike: the smaller reach of the two
        g_rx, g_ry = min((e["rx"] for e in eyes), default=0), min((e["ry"] for e in eyes), default=0)
        face_info["gaze"] = [{"bone": f"pupil_{e['side']}", "rx": g_rx, "ry": g_ry} for e in eyes]
        if lid_info:
            face_info["lids"] = lid_info
    by_cat = lambda c: [st[2] for st in states if st[0] == c]
    face = ["hair_front"] + by_cat("eyes") + [f"lid_{x['bone'][4:]}" for x in lid_info] + [f"iris_{e['side']}" for e in eyes] + \
        [f"eye_white_{e['side']}" for e in eyes] + sorted(brows, reverse=True) + by_cat("mouth") + ["head"] + \
        (["hair_back"] if "hair_back" in parts else [])
    if view == "front":
        order = ["hand_R", "arm_R", "hand_L", "arm_L", "torso"] + face + ["pelvis", "foot_R", "leg_R", "foot_L", "leg_L"]
    else:
        order = ["hand_near", "arm_near", "torso"] + face + ["foot_near", "leg_near", "pelvis", "foot_far", "leg_far",
                                                            "hand_far", "arm_far"]
    out.mkdir(parents=True, exist_ok=True)
    if P:
        order = place_props(P, parts, order, geo, S0, A0, view, hidden, fills.get("prop_sides") or {})
        for name, v in P.items():         # a prop stood on: its bone runs along the deck from the
            if parts[v["layer"]].get("side") != "feet":           # middle to the front end
                continue
            m = parts[v["layer"]]["mask"]
            ys, xs = np.nonzero(m)
            cx = float(xs.mean())
            col = np.nonzero(m[:, int(round(cx))])[0]
            y_deck = float(col.min()) if len(col) else float(ys.min())
            x_end = float(xs.min() if facing == "left" else xs.max())
            bone(STOOD_BONE, "hips", (cx, y_deck), (x_end, y_deck))
            v["contacts"] = [f"foot_{k}" for k in legs]
            parts[v["layer"]]["contacts"] = v["contacts"]
    layers = {}
    bidx = {b["name"]: i for i, b in enumerate(bones)}
    rig_parts, manifest_layers = [], []
    for name in order:
        if name not in parts:
            continue
        p = parts[name]
        m = p["mask"]
        mesh_m = None
        if name in SWAP_LAYERS:                           # every state of a category: the same patch
            mesh_m = keep_of[next(st[0] for st in SWAP_STATES if st[2] == name)]
            m = m & mesh_m
        elif m.any() and not name.startswith(("prop_", "iris_", "eye_white_", "brow_", "hair_back")):   # these may show in pieces
            m = largest(m, keep_frac=0.05)
        a = np.zeros((H, W, 4), np.float32)
        a[m] = p["img"][m]
        layers[name] = a
        save(a, out / f"{name}.png")
        manifest_layers.append({"name": name, "png": f"{name}.png", "hidden": bool(p.get("hidden", False))})
        rig_parts.append(mesh_for(name, (a[..., 3] > 8) if mesh_m is None else (mesh_m | (a[..., 3] > 8)), p, bones, bidx))
    present = [n for n in order if n in layers]
    # ---- gates ----
    gates = []
    shown = [n for n in present if not parts[n].get("hidden")]
    comp = over([layers[n] for n in reversed(shown)])
    cA = comp[..., 3] > 127
    iou = float((cA & A0).sum() / max((cA | A0).sum(), 1))
    both = cA | A0
    d = np.abs(comp[..., :3] * (comp[..., 3:4] / 255) - S0[..., :3] * (S0[..., 3:4] / 255)).max(-1)
    # what sleeve_fill repainted on purpose is measured by its own gate, not as a split error
    painted = np.zeros_like(A)
    share = {}
    for k, g in geo.items():
        occ = g.get("occluders")
        if occ is not None and occ.any() and f"arm_{k}" in layers:
            on = layers[f"arm_{k}"][..., 3] > 8
            painted |= occ & on
            share[f"arm_{k}"] = round(float((occ & on).sum() / max(on.sum(), 1)), 4)
    px40 = float(((d > 40) & both & ~painted).sum() / max(both.sum(), 1))
    gates.append(gate("split.composite_iou", round(iou, 4), 0.99, iou >= 0.99))
    gates.append(gate("split.composite_px40", round(px40, 4), 0.005, px40 <= 0.005,
                      repainted_px=int(painted.sum())))
    worst_fill = max(share.values(), default=0.0)
    gates.append(gate("split.sleeve_fill", worst_fill, SLEEVE_FILL_MAX, worst_fill <= SLEEVE_FILL_MAX, per_arm=share))
    worst, per = 0.0, {}
    for n, a in layers.items():
        al = a[..., 3]
        core = ndi.binary_erosion(al > 8, iterations=3)
        v = float(((al > 8) & (al < 247) & core).sum() / max(core.sum(), 1))
        per[n] = round(v, 4)
        worst = max(worst, v)
    gates.append(gate("split.alpha_clean", round(worst, 4), 0.01, worst <= 0.01, per_layer=per))
    uncovered = {}                             # layer pixels no triangle of the mesh draws
    for rp in rig_parts:
        al = layers[rp["name"]][..., 3] > 8
        v = np.array(rp["verts"], np.float64).reshape(-1, 2)
        t = np.array(rp["indices"], int).reshape(-1, 3)
        n_un = int((al & ~tri_cover(v, t, al.shape)).sum()) if len(t) else int(al.sum())
        if n_un:
            uncovered[rp["name"]] = n_un
    n_unc = sum(uncovered.values())
    gates.append(gate("split.mesh_cover", n_unc, 0, n_unc == 0, per_layer=uncovered))
    jo = joint_overlaps(layers, joints, bones, view, sd, ov, L)
    jmin = min(jo.values()) if jo else 0.0
    gates.append(gate("split.joint_overlap", round(jmin, 1), 0.5 * ov, bool(jo) and jmin >= 0.5 * ov, per_joint=jo))
    # a held prop is in order only when the fills name it; a hidden far arm has no layers
    expect = [n for n in order if not (hidden and n in (f"arm_{k}" for k in hidden) or n in (f"hand_{k}" for k in hidden))]
    missing = [n for n in expect if n not in layers or not (layers[n][..., 3] > 8).any()]
    gates.append(gate("split.names", len(present) - len(missing), len(expect),
                      not missing and len(set(present)) == len(present), missing=missing))
    gates.append(gate("split.limbs", len(geo) + len(hidden) + len(legs), 4,
                      len(geo) + len(hidden) == 2 and len(legs) == 2, arms=sorted(geo), legs=sorted(legs),
                      hidden=sorted(hidden)))
    sv = swap_visible(layers, present, parts)
    gates.append(gate("split.swap_visible", sv["worst"], SWAP_VISIBLE_MIN, sv["worst"] >= SWAP_VISIBLE_MIN, **sv))
    notch = shoulder_notch(layers, S, A, geo, L)
    gates.append(gate("split.shoulder_notch", notch["notch_share"], 0.001,
                      notch["notch_share"] <= 0.001 and notch["outlined"] >= 0.7, **notch))
    if P:
        gates.append(prop_gate(layers, present, parts, P, S0))
        gates.append(prop_whole_gate(layers, P, A0))
        gates.append(prop_contact_gate(layers, parts, P))
    gates.append(sleeve_own(layers, S, A, sd, geo))
    head_hy = next(b["hy"] for b in bones if b["name"] == "head")
    gates.append(head_pivot_gate(layers, head_hy, piv, L.get("y_armpit", L["y_crotch"])))
    if face_g is not None:
        gates.append(face_g)
    if patch_skin:                            # the share of a state's layer that is plain skin: before, after
        gates.append(report_only("split.patch_skin", max(v[1] for v in patch_skin.values()), per_layer=patch_skin))
    if eyes:
        gates.append(fsm.iris_gate(layers, present, parts, eyes))
    if back_g is not None:
        gates.append(hair_back_gate(layers, present, parts, *back_g))
    ok = all(g["pass"] for g in gates)
    W_, H_ = W, H
    rig = {"schema": "rig2d/1", "tool": "layer_split", "view": view, "facing": facing, "width": W_, "height": H_,
           "y_down": True, "sides": list(sd), "layers": present, "bones": bones, "parts": rig_parts,
           "swaps": [{"category": c, "labels": [st[1] for st in states if st[0] == c], "layers": by_cat(c)}
                     for c in ("eyes", "mouth")],
           "joints": [{"name": k, "x": float(v[0]), "y": float(v[1])} for k, v in joints.items()],
           "props": [{"layer": v["layer"], "bones": parts[v["layer"]]["bones"], "contacts": v.get("contacts") or []}
                     for v in P.values() if v.get("layer") in layers],
           "landmarks": {k: (float(v) if not isinstance(v, (int, list)) else v) for k, v in L.items() if v is not None}}
    if face_info is not None:
        rig["face"] = face_info
    (out / "rig2d.json").write_text(json.dumps(rig), encoding="utf-8")
    man = {"width": W_, "height": H_, "ids": "ids.json", "layers": manifest_layers}
    (out / "manifest.json").write_text(json.dumps(man, indent=1), encoding="utf-8")
    rep = {"schema": "gate/1", "tool": "layer_split", "pass": ok, "gates": gates, "view": view, "notes": notes}
    (out / "split.gate.json").write_text(json.dumps(rep, indent=1), encoding="utf-8")
    debug(S, parts, present, bones, out / "debug.png")
    pose_preview(layers, present, geo, out / "pose.png",
                 prop_side={n: parts[n]["side"] for n in present if n.startswith("prop_")})
    return rep


def hang(b, m):
    """Seat a spring bone on its layer, as a thing that hangs: the pivot 35 % below the layer's top
    over the middle of its top third, the tip 5 % above its bottom. With a weight band of a fifth
    of the layer's height each side of the pivot, the top sixth stays on the parent and everything
    below 55 % swings."""
    np = _np()
    if not m.any():
        return
    ys, xs = np.nonzero(m)
    y0, y1 = float(ys.min()), float(ys.max())
    cx = float(xs[ys <= y0 + 0.3 * (y1 - y0)].mean())
    b["hx"], b["hy"], b["tx"], b["ty"] = cx, y0 + 0.35 * (y1 - y0), cx, max(y1 - 0.05 * (y1 - y0), y0 + 0.35 * (y1 - y0) + 2)


def back_hair(hair, hbA, head_w):
    """The hair standing clear of the bald head: what lies outside the bald fill's silhouette, is
    thicker than a rim (an opening by a disc of 3 % of the head width keeps a piece) and reaches a
    tenth of the head width out from the skull, with what joins it. The hair's own volume over the
    skull is not that. None when it is under HAIR_BACK_MIN of the hair or 200 px: the hair then
    stays one layer."""
    np, ndi = _np(), _ndi()
    out = hair & ~hbA
    if not out.any():
        return None
    core = ndi.binary_opening(out, structure=disk(max(3, int(round(0.03 * head_w)))))
    if core.sum() < max(200, HAIR_BACK_MIN * hair.sum()) or \
            float(ndi.distance_transform_edt(~hbA)[core].max()) < 0.1 * head_w:
        return None
    lab, _ = ndi.label(out)
    ids = np.unique(lab[core])
    return np.isin(lab, ids[ids > 0])


def hair_back_gate(layers, present, parts, back, reach):
    """split.hair_back: of the band the layers above the back hair draw within `reach` px (the
    safe shift and 2) of where it shows, the back hair layer runs under >= HAIR_BACK_COVER_MIN.
    Less, and a turned head opens a gap between its edge and the hair behind it."""
    np, ndi = _np(), _ndi()
    above = np.zeros_like(back)
    for n in present[:present.index("hair_back")]:
        if not parts[n].get("hidden"):
            above |= layers[n][..., 3] > 127
    band = (ndi.distance_transform_edt(~back) <= reach) & above & ~back
    v = float(((layers["hair_back"][..., 3] > 127) & band).sum() / max(band.sum(), 1))
    return gate("split.hair_back", round(v, 4), HAIR_BACK_COVER_MIN, v >= HAIR_BACK_COVER_MIN,
                margin_px=int(reach), band_px=int(band.sum()), back_px=int(back.sum()))


def depth_field(path, shape):
    """depth_map.py's depth.npy (1 = near, NaN outside the subject): used only when the gate report
    beside it (depth.gate.json, gate/1) passed and the map is on this canvas. NaN takes the nearest
    reading, the values are held to 0..1 and smoothed by 1.5 px.
    -> (map, None) or (None, why it is not used)."""
    np, ndi = _np(), _ndi()
    if path is None:
        return None, None
    path = Path(path)
    gp = path.parent / "depth.gate.json"
    try:
        rep = json.loads(gp.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None, f"no readable {gp.name} beside it"
    if not isinstance(rep, dict) or rep.get("schema") != "gate/1" or rep.get("pass") is not True:
        failed = [g.get("name") for g in (rep.get("gates") if isinstance(rep, dict) else None) or []
                  if isinstance(g, dict) and g.get("pass") is not True]
        return None, f"{gp.name} did not pass" + (f": {', '.join(map(str, failed))}" if failed else "")
    try:
        d = np.load(path)
    except (OSError, ValueError) as e:
        return None, f"unreadable: {e}"
    if d.ndim != 2 or d.shape != tuple(shape):
        return None, f"it is {'x'.join(str(v) for v in d.shape[::-1])}, the canvas {shape[1]}x{shape[0]}"
    d = d.astype(np.float32)
    valid = np.isfinite(d)
    if valid.sum() < 50:
        return None, "it holds no depth"
    idx = ndi.distance_transform_edt(~valid, return_distances=False, return_indices=True)
    d = np.clip(d[idx[0], idx[1]], 0, 1)
    return ndi.gaussian_filter(d, 1.5), None


PROP_BAKED_MAX = 0.1      # share of a held prop's pixels a body layer may still draw in the prop's colours
PROP_HOLE_MAX = 0.02      # share of a held prop's pixels left with nothing behind them once it moves


def body_without_props(S, A, NPs, isos):
    """The body picture: the source with each held prop replaced by its own removal fill
    noprop_<name> (the hand as an empty grip, the body behind drawn whole). An edit asked to remove
    two props removes one, so each has its own, made from the source. A prop's visible pixels are
    where the source differs from its removal fill near its own fill (the prop alone, complete);
    its hidden pixels are where that fill lies inside the silhouette behind the body."""
    np, ndi = _np(), _ndi()
    out, P, taken = S.copy(), {}, np.zeros_like(A)
    # props with a removal fill first, then those inpainted (from the picture with the others
    # already removed, so a pole across a shield is not filled with shield); within each, props
    # with a fill of their own first. One without (its fill failed its gates) takes what its
    # removal fill changed that no other prop explains, and shows only its visible part.
    for name, iso in sorted(isos.items(), key=lambda kv: (NPs[kv[0]] is None, kv[1] is None)):
        NP = NPs[name]
        region, info = None, None
        if NP is None:                    # its removal fill failed (re-posed the arm): a thin prop's
            if iso is None:               # track is inpainted from round it instead
                raise Refused(f"prop {name!r}: neither its own fill nor its removal fill passed")
            im = ndi.binary_opening(iso[..., 3] > 127, iterations=2)
            im = largest(im, keep_frac=0.05) if im.any() else im
            like = np.abs(S[..., :3] - iso[..., :3]).max(-1) < 40      # the fingers over it stay
            vis = ndi.binary_closing(im & A & like, iterations=1) & im & A & ~taken
            thick = 2 * float(ndi.distance_transform_edt(vis).max()) if vis.any() else 0.0
            if thick > PROP_INPAINT_MAX:
                raise Refused(f"prop {name!r}: its removal fill failed and it is {thick:.0f} px thick, "
                              f"too wide to inpaint (<= {PROP_INPAINT_MAX}); redo noprop_{name}")
            region = ndi.binary_dilation(im, iterations=3) & ~taken    # its soft edge goes too
            NP = inpaint_track(out, region)
            NPs[name] = NP
        npA = NP[..., 3] > 127
        diff = (np.abs(S[..., :3] - NP[..., :3]).max(-1) > 40) | ~npA
        diff = ndi.binary_closing(ndi.binary_opening(diff & A, iterations=1), iterations=2) & A
        if iso is None:
            vis = diff & ~taken
            if vis.any():                 # the prop, split by what crosses it; not the edit's crumbs
                main = largest(vis)
                lab, n = ndi.label(vis)
                near = ndi.binary_dilation(main, iterations=40)
                sz = ndi.sum(vis, lab, range(1, n + 1))
                vis = np.isin(lab, [k + 1 for k in range(n) if sz[k] >= 0.02 * main.sum() and (near & (lab == k + 1)).any()])
            # its own fill failed: what other layers hid of it is completed from what shows
            # (a round prop by its mirror across the fitted outline's axes), or it would open as
            # a gap the moment the prop or the layer across it moves
            full, iso, info = complete_prop(vis, S, A)
        else:
            im = ndi.binary_opening(iso[..., 3] > 127, iterations=2)
            if im.any():
                im = largest(im, keep_frac=0.05)
            vis = diff & ndi.binary_dilation(im, iterations=4) & ~taken
            lab, n = ndi.label(vis)                          # crumbs the edit changed elsewhere stay body
            if n:
                sz = ndi.sum(vis, lab, range(1, n + 1))
                vis = np.isin(lab, 1 + np.nonzero(sz >= 50)[0])
            full = im & (A | vis)
        taken |= vis
        region = vis if region is None else (region | vis)
        out[region] = NP[region]
        out[region & ~npA, 3] = 0
        P[name] = {"vis": vis, "iso": iso, "full": full, "np": NP}
        if info:
            P[name]["fit"] = info.pop("_fit", None)
            P[name]["completion"] = info
    return out, P


PROP_GAP_MAX = 0.01       # share of a held prop's pixels: what other layers cut out of it, left empty


def prop_gaps(m, A, reach=None):
    """The pixels inside the character that the prop `m` has on both sides within `reach` px along
    a row, a column or a diagonal: a band another layer cut through it (a pole across a shield, an
    arm over a board). Reach defaults to the prop's own thickness, 8-64 px, so a thin prop's bend
    is not a gap."""
    np, ndi = _np(), _ndi()
    if not m.any():
        return np.zeros_like(m)
    if reach is None:
        reach = int(np.clip(2 * ndi.distance_transform_edt(m).max(), 8, 64))
    ys, xs = np.nonzero(m)
    p = reach + 1
    y0, y1, x0, x1 = max(ys.min() - p, 0), ys.max() + p + 1, max(xs.min() - p, 0), xs.max() + p + 1
    c = np.pad(m[y0:y1, x0:x1], p)
    gap = np.zeros_like(c)
    for dy, dx in ((0, 1), (1, 0), (1, 1), (1, -1)):
        fw, bw = np.zeros_like(c), np.zeros_like(c)
        for k in range(1, reach + 1):
            fw |= np.roll(c, (-k * dy, -k * dx), (0, 1))
            bw |= np.roll(c, (k * dy, k * dx), (0, 1))
        gap |= fw & bw
    out = np.zeros_like(m)
    out[y0:y1, x0:x1] = gap[p:-p, p:-p]
    return out & A & ~m


def fit_ellipse(xs, ys):
    """Direct least-squares ellipse (Halir-Flusser): centre, semi-axes (a >= b), angle of a, or None."""
    np = _np()
    mx, my, sc = xs.mean(), ys.mean(), max(xs.std(), ys.std(), 1e-6)
    x, y = (xs - mx) / sc, (ys - my) / sc
    D1 = np.c_[x * x, x * y, y * y]
    D2 = np.c_[x, y, np.ones_like(x)]
    S1, S2, S3 = D1.T @ D1, D1.T @ D2, D2.T @ D2
    try:
        T = -np.linalg.solve(S3, S2.T)
        M = S1 + S2 @ T
        M = np.array([M[2] / 2, -M[1], M[0] / 2])
        w, v = np.linalg.eig(M)
    except np.linalg.LinAlgError:
        return None
    v = np.real(v)
    cond = 4 * v[0] * v[2] - v[1] ** 2
    if not (cond > 0).any():
        return None
    a1 = v[:, np.argmax(cond > 0)]
    A_, B, C = a1
    Dd, E, F = T @ a1
    den = B * B - 4 * A_ * C
    if den >= 0:
        return None
    cx = (2 * C * Dd - B * E) / den
    cy = (2 * A_ * E - B * Dd) / den
    num = 2 * (A_ * E * E + C * Dd * Dd - B * Dd * E + den * F)
    root = np.sqrt((A_ - C) ** 2 + B * B)
    try:
        ax1 = -np.sqrt(num * (A_ + C + root)) / den
        ax2 = -np.sqrt(num * (A_ + C - root)) / den
    except FloatingPointError:
        return None
    if not (np.isfinite(ax1) and np.isfinite(ax2)) or ax1 <= 0 or ax2 <= 0:
        return None
    th = 0.5 * np.arctan2(-B, C - A_)
    a, b = max(ax1, ax2), min(ax1, ax2)
    if ax2 > ax1:
        th += np.pi / 2
    return np.array([cx * sc + mx, cy * sc + my]), a * sc, b * sc, th


ROUND_FIT_MAX = 0.03      # a round prop: its outline within 3 % of the fitted ellipse
ROUND_ARC_MIN = 2.0       # radians of that outline seen against the background


MIRROR_AGREE = 45         # blurred colour a pixel and its mirror image may differ by and agree


def mirror_fill(S, seen, todo, fit):
    """Each pixel of `todo` copied from the nearest of its three mirror images (across the
    symmetry line, across the line at right angles to it, through the centre) that lies in
    `seen`, eroded 2 px; what no mirror reaches is inpainted from round it."""
    np, ndi = _np(), _ndi()
    c, a, b, t = fit
    H, W = seen.shape
    iso = np.zeros(S.shape, np.float32)
    src_ok = ndi.binary_erosion(seen, iterations=2)
    ct, st = np.cos(t), np.sin(t)

    def mirrors(px, py):
        u, v = (px - c[0]) * ct + (py - c[1]) * st, -(px - c[0]) * st + (py - c[1]) * ct
        for su, sv in ((1, -1), (-1, 1), (-1, -1)):
            mx = np.rint(c[0] + su * u * ct - sv * v * st).astype(int)
            my = np.rint(c[1] + su * u * st + sv * v * ct).astype(int)
            inb = (mx >= 0) & (mx < W) & (my >= 0) & (my < H)
            yield np.where(inb, mx, 0), np.where(inb, my, 0), inb
    # a pixel that shows is a source only when one of its mirrors that also shows agrees with it
    # (or none shows): something drawn over the prop at rest (a jacket edge the removal fill moved)
    # is not copied round the prop
    blur = np.stack([ndi.gaussian_filter(S[..., k] * (S[..., 3] / 255), 2) for k in range(3)], -1)
    sy_, sx_ = np.nonzero(src_ok)
    agree, any_seen = np.zeros(len(sy_), bool), np.zeros(len(sy_), bool)
    for mx, my, inb in mirrors(sx_, sy_):
        sn = inb & seen[my, mx]
        any_seen |= sn
        agree |= sn & (np.abs(blur[sy_, sx_] - blur[my, mx]).max(-1) <= MIRROR_AGREE)
    src_ok[sy_[any_seen & ~agree], sx_[any_seen & ~agree]] = False
    ty, tx = np.nonzero(todo)
    best = np.full(len(ty), np.inf)
    sy, sx = np.zeros(len(ty), int), np.zeros(len(ty), int)
    for mx, my, inb in mirrors(tx, ty):
        okk = inb & src_ok[my, mx]
        dist = np.hypot(mx - tx, my - ty)
        better = okk & (dist < best)
        best[better], sy[better], sx[better] = dist[better], my[better], mx[better]
    got = np.isfinite(best)
    iso[ty[got], tx[got]] = S[sy[got], sx[got]]
    iso[ty[got], tx[got], 3] = 255
    left = todo.copy()
    left[ty[got], tx[got]] = False
    if left.any():
        pic = np.zeros_like(S)
        pic[src_ok] = S[src_ok]
        pic[todo & ~left] = iso[todo & ~left]
        iso[left] = inpaint_track(pic, left)[left]
        iso[left, 3] = 255
    return iso, int(got.sum()), int(left.sum())


def complete_prop(vis, S, A):
    """A held prop whose own fill failed shows only its visible pixels. The hidden ones it needs
    when it moves are completed here. A round prop (a shield, a wheel, a disc: its outline against
    the background fits an ellipse within ROUND_FIT_MAX over ROUND_ARC_MIN radians) becomes the
    whole ellipse, each hidden pixel copied from a mirror image (mirror_fill; place_props redoes
    it from what still shows once the layers above it are known); any other prop gets only the
    gaps other layers cut through it (prop_gaps), inpainted from round them.
    Returns (full mask, picture of the hidden pixels, info)."""
    np, ndi = _np(), _ndi()
    iso = np.zeros(S.shape, np.float32)
    info = {"method": "none", "added_px": 0}
    if not vis.any():
        return vis.copy(), iso, info
    H, W = vis.shape
    op = ndi.binary_opening(vis, iterations=2)
    core = largest(op) if op.any() else vis
    rim = core & ~ndi.binary_erosion(core) & ndi.binary_dilation(~A, iterations=2)
    ys, xs = np.nonzero(rim)
    full = None
    if len(xs) >= 40:
        keep = np.ones(len(xs), bool)
        fit = None
        for _ in range(4):                # trim what is not the outline (an edit's crumb, a strap)
            fit = fit_ellipse(xs[keep].astype(float), ys[keep].astype(float))
            if fit is None:
                break
            c, a, b, th = fit
            R = np.array([[np.cos(th), -np.sin(th)], [np.sin(th), np.cos(th)]])
            uv = (np.c_[xs - c[0], ys - c[1]]) @ R
            res = np.abs(np.hypot(uv[:, 0] / a, uv[:, 1] / b) - 1)
            keep = res < max(3 * np.median(res[keep]), 0.01)
        if fit is not None and keep.sum() >= 30:
            c, a, b, th = fit
            ang = np.sort(np.arctan2(uv[keep, 1] / b, uv[keep, 0] / a))
            arc = 2 * np.pi - np.diff(np.r_[ang, ang[0] + 2 * np.pi]).max()
            p90 = float(np.percentile(res[keep], 90))
            yy, xx = np.mgrid[:H, :W]
            u = (xx - c[0]) * np.cos(th) + (yy - c[1]) * np.sin(th)
            v = -(xx - c[0]) * np.sin(th) + (yy - c[1]) * np.cos(th)
            ell = (u / a) ** 2 + (v / b) ** 2 <= 1.0
            info.update(fit=[round(float(c[0]), 1), round(float(c[1]), 1), round(float(a), 1), round(float(b), 1),
                             round(float(np.degrees(th)), 1)], arc=round(float(arc), 2), fit_p90=round(p90, 4),
                        outline_kept=round(float(keep.mean()), 3))
            if p90 <= ROUND_FIT_MAX and keep.mean() >= 0.7 and arc >= ROUND_ARC_MIN and b >= 0.2 * a \
                    and ell.sum() <= 3 * vis.sum() and (vis & ell).sum() >= 0.8 * vis.sum():
                full = ell & (A | vis)
                seen = vis & ell
                # a near circle's axes are not told by its outline: the picture's upright and
                # level lines are its symmetry lines (the three mirrors span both)
                t = th if a >= 1.1 * b else 0.0
                iso, n_m, n_i = mirror_fill(S, seen, full & ~seen, (c, a, b, t))
                info.update(method="mirror", axis_deg=round(float(np.degrees(t)), 1),
                            added_px=int((full & ~seen).sum()), mirrored_px=n_m, inpainted_px=n_i)
                info["_fit"] = (c, a, b, t)
    if full is None:                       # not round: only the bands cut through it
        gap = prop_gaps(vis, A)
        full = vis | gap
        if gap.any():
            pic = np.zeros_like(S)
            pic[vis] = S[vis]
            iso[gap] = inpaint_track(pic, gap)[gap]
            iso[gap, 3] = 255
        info.update(method="gaps" if gap.any() else "none", added_px=int(gap.sum()))
    return full, iso, info


PROP_INPAINT_MAX = 40     # px: a prop this thin can be inpainted when its removal fill fails


def inpaint_track(S, todo):
    """The picture with the pixels in `todo` filled from round them by normalised convolution,
    finest scale first, on premultiplied RGBA, so a pole across a gap between the legs leaves
    background there and one across a jacket leaves jacket."""
    np, ndi = _np(), _ndi()
    out = S.copy()
    al = S[..., 3:4] / 255
    pm = np.concatenate([S[..., :3] * al, S[..., 3:4]], -1)
    known = ~todo
    left = todo.copy()
    for sig in (2, 4, 8, 16, 32):
        w = ndi.gaussian_filter(known.astype(np.float32), sig)
        ok = left & (w > 1e-3)
        if ok.any():
            for c in range(4):
                v = ndi.gaussian_filter(np.where(known, pm[..., c], 0).astype(np.float32), sig)
                pm[..., c][ok] = (v / np.maximum(w, 1e-6))[ok]
            left &= ~ok
        if not left.any():
            break
    a = pm[..., 3]
    out[..., 3] = np.where(todo, np.where(a > 127, 255, 0), S[..., 3])
    rgb = pm[..., :3] / np.maximum(a[..., None] / 255, 1e-3)
    out[..., :3] = np.where(todo[..., None], np.clip(rgb, 0, 255), S[..., :3])
    return out


STOOD_BONE = "board"       # the bone of a prop stood on (--props name@feet=...): skateboard, snowboard
DECK_FILL_MAX = 0.03      # of the height: the deepest notch under a sole the deck completion fills


def deck_notches(m, feet):
    """The deck top under each sole, where the shoe hides it: {foot: (columns, the top raised to
    the line between the clear deck beside the sole, the reference column per column)}, and the
    deepest notch in px. A column is under a sole when the foot's pixels sit right above its top."""
    np = _np()
    has = m.any(0)
    top = np.where(has, m.argmax(0), -1)
    cols = np.nonzero(has)[0]
    under = {f: np.array([x for x in cols if fm[max(top[x] - 3, 0):top[x], x].any()], int) for f, fm in feet.items()}
    hidden = np.zeros(m.shape[1], bool)
    for c in under.values():
        hidden[c] = True
    clear = np.array([x for x in cols if not hidden[x]], int)
    out, deep = {}, 0
    for f, c in under.items():
        if not len(c) or not len(clear):
            continue
        runs = np.split(c, np.nonzero(np.diff(c) > 1)[0] + 1)
        xs, ts, refs = [], [], []
        for r in runs:
            n = len(r)
            lft = clear[(clear < r[0]) & (clear >= r[0] - n)]
            rgt = clear[(clear > r[-1]) & (clear <= r[-1] + n)]
            if not len(lft) and not len(rgt):
                continue
            xl = int(lft.max()) if len(lft) else int(rgt.min())
            xr = int(rgt.min()) if len(rgt) else xl
            for x in r:
                k = 0.0 if xr == xl else (x - xl) / (xr - xl)
                xs.append(int(x))
                ts.append(int(round((1 - k) * top[xl] + k * top[xr])))
                refs.append(xl if abs(x - xl) <= abs(x - xr) else xr)
        xs, ts = np.array(xs, int), np.array(ts, int)
        if len(xs):
            deep = max(deep, int((top[xs] - ts).max()))
        out[f] = (xs, ts, np.array(refs, int))
    return out, max(deep, 0), top


def complete_deck(mask, img, S0, feet, cap):
    """A board's deck top under each sole, which the shoe hides at rest and shows when the foot
    lifts: each column raised to the line between the clear deck beside the sole (at most cap px),
    the pixels copied from the nearest clear column at the same depth below its top. Only pixels
    the foot itself covers at rest. -> {foot: added mask}, img updated in place."""
    np = _np()
    notch, _, top = deck_notches(mask, feet)
    added = {}
    for f, (xs, ts, refs) in notch.items():
        add = np.zeros_like(mask)
        for x, t, xr in zip(xs, ts, refs):
            d = top[x] - t
            if d <= 0 or d > cap:
                continue
            for y in range(t, top[x]):
                if feet[f][y, x]:
                    add[y, x] = True
                    img[y, x] = S0[min(y - t + top[xr], S0.shape[0] - 1), xr]
                    img[y, x, 3] = 255
        if add.any():
            added[f] = add
    return added


def _prop_depth(lay, mask, parts, order, S0, A0, near_i):
    """The stack with `lay` inserted where the layers recomposite the source best; among the best
    (within 0.5 % of the prop's pixels), the place nearest near_i (its hand, or the far foot)."""
    np, ndi = _np(), _ndi()
    ys, xs = np.nonzero(ndi.binary_dilation(mask, iterations=8))
    y0, y1, x0, x1 = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
    crop = lambda a: a[y0:y1, x0:x1]

    def stack_err(ordr):
        ls_ = []
        for n in reversed(ordr):
            p = parts.get(n)
            if p is None or p.get("hidden"):
                continue
            a = np.zeros(crop(S0).shape, np.float32)
            m = crop(p["mask"])
            a[m] = crop(p["img"])[m]
            ls_.append(a)
        c = over(ls_)
        dd = np.abs(c[..., :3] * (c[..., 3:4] / 255) - crop(S0)[..., :3] * (crop(S0)[..., 3:4] / 255)).max(-1)
        return int(((dd > 40) & ((c[..., 3] > 127) | crop(A0))).sum())
    cands = [(stack_err(order[:i] + [lay] + order[i:]), i, order[:i] + [lay] + order[i:]) for i in range(len(order) + 1)]
    err = min(c[0] for c in cands)
    ok = [c for c in cands if c[0] <= err + 0.005 * mask.sum()]
    return min(ok, key=lambda c: abs(c[1] - near_i))[2]


def place_props(P, parts, order, geo, S0, A0, view, hidden_arms=None, sides=None):
    """Each held prop becomes the layer prop_<name>_<side>: its visible pixels from the source, its hidden
    ones (inside the silhouette, behind the body) from its own fill, bound rigidly to the hand or
    forearm it touches most. It goes at the depth where the layers recomposite the source best."""
    np, ndi = _np(), _ndi()
    order = list(order)
    for name, v in P.items():
        vis, full = v["vis"], v["full"]
        hidden = full & ~vis & A0
        img = S0.copy()
        img[hidden] = v["iso"][hidden]
        mask = vis | hidden
        img[..., 3] = np.where(mask, 255, 0)
        near = ndi.binary_dilation(vis, iterations=6)
        best, side, bone = -1, None, None
        want = (sides or {}).get(name)
        if want == "feet":                # stood on: a bone of its own, the feet planted on it
            lay = v["layer"] = f"prop_{name}"
            parts[lay] = {"mask": mask, "img": img, "bones": [STOOD_BONE], "side": "feet"}
            order = _prop_depth(lay, mask, parts, order, S0, A0, order.index("foot_far") if "foot_far" in order else len(order))
            # the deck under each sole: a foot drawn over the board hides it, so it joins the
            # board; under a foot the board is drawn over it would show at rest, so it is the
            # layer prop_<name>_under, just below that foot, on the same bone
            feet = {f: parts[f]["mask"] for f in order if f.startswith("foot_") and f in parts}
            _, before, _ = deck_notches(mask, feet)
            added = complete_deck(mask, img, S0, feet, DECK_FILL_MAX * mask.shape[0])
            under = np.zeros_like(mask)
            for f, add in added.items():
                if order.index(f) < order.index(lay):
                    mask |= add
                else:
                    under |= add
            img[..., 3] = np.where(mask, 255, 0)
            if under.any():
                u_img = img.copy()
                u_img[..., 3] = np.where(under, 255, 0)
                below = max(order.index(f) for f in added if order.index(f) > order.index(lay))
                parts[f"{lay}_under"] = {"mask": under, "img": u_img, "bones": [STOOD_BONE], "side": "feet"}
                order.insert(below + 1, f"{lay}_under")
            _, after, _ = deck_notches(mask | under, feet)
            v.setdefault("completion", {}).update(deck_notch_px=[before, after], deck_added_px=int(sum(
                a.sum() for a in added.values())))
            continue
        if want == "body":                # worn (a bag on a strap): rigid on the hips, never on an arm
            lay = v["layer"] = f"prop_{name}"
            parts[lay] = {"mask": mask, "img": img, "bones": ["hips"], "side": "body"}
            order = _prop_depth(lay, mask, parts, order, S0, A0, order.index("torso") if "torso" in order else 0)
            continue
        for k, g in geo.items():
            if want and k != want:
                continue
            for b, m in ((f"hand_{k}", g.get("hand")), (f"forearm_{k}", g.get("arm"))):
                if m is None:
                    continue
                o = int((near & m).sum())
                if o > best:
                    best, side, bone = o, k, b
        if want and want in (hidden_arms or {}):       # held by the hidden arm a person named
            side, bone = want, f"forearm_{want}"
        elif best <= 0 and hidden_arms:                # touching no arm that shows: the hidden one
            side = next(iter(hidden_arms))
            bone = f"forearm_{side}"
        elif best <= 0 and want in geo:
            side, bone = want, f"hand_{want}"
        elif best <= 0:                                # touching nothing: the nearest wrist
            ys, xs = np.nonzero(vis)
            k = min(geo, key=lambda k: np.min(np.hypot(xs - geo[k]["W"][0], ys - geo[k]["W"][1])))
            side, bone = k, f"hand_{k}"
        lay = v["layer"] = f"prop_{name}_{side}"
        parts[lay] = {"mask": mask, "img": img, "bones": [bone], "side": side}
        # a hidden arm is the bottom of a side view's stack
        hand_i = order.index(f"hand_{side}") if f"hand_{side}" in order else \
            (len(order) if side in (hidden_arms or {}) else 0)
        order = _prop_depth(lay, mask, parts, order, S0, A0, hand_i)
        if v.get("fit"):                  # a mirrored prop: copy only from what shows at rest, so
            above = np.zeros_like(mask)   # the body the layers above draw over it is not copied
            for n in order[:order.index(lay)]:
                if n in parts and not parts[n].get("hidden"):
                    above |= parts[n]["mask"]
            seen = vis & full & ~above
            todo = full & ~seen
            iso, n_m, n_i = mirror_fill(S0, seen, todo, v["fit"])
            img[todo] = iso[todo]
            img[..., 3] = np.where(mask, 255, 0)
            v.setdefault("completion", {}).update(added_px=int(todo.sum()), mirrored_px=n_m, inpainted_px=n_i)
    return order


def prop_gate(layers, present, parts, P, S0):
    """split.prop_layer: each held prop is a layer of its own bound to one arm bone, the body
    layers under it do not still draw it (<= PROP_BAKED_MAX of its pixels within 30 of the
    source there) and leave no hole behind it where its removal fill shows body (<= PROP_HOLE_MAX)."""
    np = _np()
    body = [n for n in present if not parts[n].get("hidden") and not n.startswith("prop_")]
    comp = over([layers[n] for n in reversed(body)])
    per, ok = {}, True
    for name, v in P.items():
        lay = v.get("layer", f"prop_{name}")
        vis = v["vis"]
        n = max(int(vis.sum()), 1)
        same = (np.abs(comp[..., :3] - S0[..., :3]).max(-1) < 30) & (comp[..., 3] > 127) & vis
        hole = vis & (v["np"][..., 3] > 127) & (comp[..., 3] <= 127)
        baked, holes = float(same.sum() / n), float(hole.sum() / n)
        has = lay in layers and bool((layers[lay][..., 3] > 8).any())
        bones = parts[lay]["bones"] if has and lay in parts else []
        per[lay] = {"layer": has, "baked": round(baked, 4), "holes": round(holes, 4), "bones": bones,
                    "px": int(vis.sum())}
        ok &= has and baked <= PROP_BAKED_MAX and holes <= PROP_HOLE_MAX and len(bones) == 1
    worst = max((x.get("baked", 1.0) for x in per.values()), default=1.0)
    return gate("split.prop_layer", round(worst, 4), PROP_BAKED_MAX, ok, per_prop=per, hole_max=PROP_HOLE_MAX)


def prop_whole_gate(layers, P, A0):
    """split.prop_whole: no held prop has a band cut through it by another layer and left empty
    (prop_gaps, as a share of its pixels <= PROP_GAP_MAX; a round prop's within its ellipse): the
    band opens as a gap the moment the prop or the layer across it moves."""
    per, worst = {}, 0.0
    for name, v in P.items():
        lay = v.get("layer", f"prop_{name}")
        if lay not in layers:
            continue
        m = layers[lay][..., 3] > 8
        if v.get("fit"):                  # a round prop: its disc (a sleeve edge past it is not a gap)
            m &= v["full"]
        g = prop_gaps(m, A0)
        share = float(g.sum() / max(int(m.sum()), 1))
        per[lay] = {"gap_px": int(g.sum()), "share": round(share, 4), **(v.get("completion") or {})}
        worst = max(worst, share)
    return gate("split.prop_whole", round(worst, 4), PROP_GAP_MAX, worst <= PROP_GAP_MAX, per_prop=per)


def under_feet(prop, foot):
    """The share of a foot's sole (its bottom row of pixels, column by column) with the prop
    within 6 px below it: 1 when the foot stands on the prop."""
    np = _np()
    cols = np.nonzero(foot.any(0))[0]
    if not len(cols):
        return 0.0
    hit = 0
    for x in cols:
        yb = int(np.nonzero(foot[:, x])[0].max())
        hit += bool(prop[yb + 1:yb + 7, x].any() or prop[max(yb - 2, 0):yb + 1, x].any())
    return hit / len(cols)


STOOD_MIN = 0.3           # share of each sole over the prop: the prop is stood on


def prop_contact_gate(layers, parts, P):
    """split.prop_contact: a prop under both feet (STOOD_MIN of each sole over it) is a board: it
    is on a bone of its own (STOOD_BONE) with the feet as its contacts, so a driver can plant them
    on it; bound rigidly to a hand or a foot it would fly with that limb (a push lifts one foot
    off the deck, an ollie tips the board under both)."""
    per, ok = {}, True
    for name, v in P.items():
        lay = v.get("layer", f"prop_{name}")
        if lay not in layers:
            continue
        m = layers[lay][..., 3] > 8
        soles = {f: round(under_feet(m, layers[f][..., 3] > 8), 3) for f in layers if f.startswith("foot_")}
        stood = len(soles) >= 2 and all(x >= STOOD_MIN for x in soles.values())
        bones = parts[lay]["bones"]
        good = not stood or (bones == [STOOD_BONE] and sorted(v.get("contacts") or []) == sorted(soles))
        per[lay] = {"soles": soles, "stood_on": stood, "bones": bones, "contacts": v.get("contacts") or []}
        ok &= good
    return gate("split.prop_contact", int(ok), 1, ok, per_prop=per, stood_min=STOOD_MIN)


HEAD_PIVOT_MIN = 0.5      # the head pivot sits this many eye-to-mouth distances below the mouth
CHIN_ON_TORSO_MAX = 0.05  # share of the chin and neck skin the torso layer may still draw


def face_skin(S, A, em, mm, dark_lim, width):
    """The face's skin and the outlines inside it: a pixel near the colour of the skin round the
    closed mouth (its chroma, and 0.55..1.2 of its luma, so the shaded tone counts), connected to
    the mouth. A jaw line between face and neck is bridged; hair and clothing are not skin."""
    np, ndi = _np(), _ndi()
    rgb = S[..., :3]
    lum = luma(rgb)
    ref_m = mm & (lum >= dark_lim)
    if ref_m.sum() < 20:
        return None, None
    ref = np.median(rgb[ref_m], 0)
    ref_l = float(luma(ref[None])[0])
    tot = np.maximum(rgb.sum(-1), 1)
    rt = ref.sum() + 1e-6
    c1, c2 = (rgb[..., 0] - rgb[..., 1]) / tot, (rgb[..., 1] - rgb[..., 2]) / tot
    r1, r2 = (ref[0] - ref[1]) / rt, (ref[1] - ref[2]) / rt
    skin = A & (np.abs(c1 - r1) < 0.11) & (np.abs(c2 - r2) < 0.08) & (lum > 0.55 * ref_l) & (lum < 1.2 * ref_l + 20)
    skin = ndi.binary_opening(skin, iterations=1)
    bridge = A & (lum < dark_lim) & ndi.binary_dilation(skin, iterations=width + 2)
    lab, n = ndi.label(skin | bridge | em | mm)
    seeds = np.unique(lab[mm & (lab > 0)])
    comp = np.isin(lab, seeds[seeds > 0]) & skin
    return comp, ref


def neck_pivot(S, A, em, mm, L, dark_lim, width):
    """The head's pivot: the bottom of the neck skin below the mouth (the last skin row before the
    collar), at most 1.2 eye-to-mouth distances below the mouth; the chin when no neck shows. The
    narrowest-row cut can sit at mouth height on a hooded figure (the hood flares under the chin),
    which pivots the head about its mouth and leaves the chin on the torso layer."""
    np, ndi = _np(), _ndi()
    if not em.any() or not mm.any():
        return None
    my = np.nonzero(mm.any(1))[0]
    ey = np.nonzero(em.any(1))[0]
    y_m, y_e = float(my.mean()), float(ey.mean())
    d = max(y_m - y_e, 4.0)
    comp, ref = face_skin(S, A, em, mm, dark_lim, width)
    if comp is None:
        return None
    y_lim = int(min(my.max() + 1.2 * d, L.get("y_armpit", L["y_crotch"]) - 4))
    rows = [y for y in range(int(my.max()), y_lim + 1) if comp[y].sum() >= 3]
    y_piv = int(rows[-1]) if rows else int(my.max())
    yy = np.arange(A.shape[0])[:, None]
    # the chin and the neck down to the pivot, with the outlines round them
    low = comp & (yy > y_m) & (yy <= y_piv)
    reg = ndi.binary_fill_holes(ndi.binary_dilation(low, iterations=width + 1)) & A & (yy > y_m) & (yy <= y_piv)
    xs = np.nonzero(low[max(y_piv - 3, 0):y_piv + 1].any(0))[0]
    if not len(xs):
        xs = np.nonzero(comp[int(y_m):y_piv + 1].any(0))[0]
    if not len(xs):
        return None
    return {"y": y_piv, "x": float((xs.min() + xs.max()) / 2), "x0": int(xs.min()), "x1": int(xs.max()),
            "y_mouth": y_m, "y_eye": y_e, "d": d, "region": reg, "skin": comp & (yy > y_m) & (yy <= y_piv)}


def head_pivot_gate(layers, head_hy, piv, y_armpit):
    """split.head_pivot: the head bone's pivot is >= HEAD_PIVOT_MIN eye-to-mouth distances below
    the mouth and above the armpit, and the torso layer draws <= CHIN_ON_TORSO_MAX of the chin and
    neck skin (a chin on the torso stays put when the head turns)."""
    if piv is None:
        return gate("split.head_pivot", None, HEAD_PIVOT_MIN, True, skipped="no face skin below the mouth")
    v = (head_hy - piv["y_mouth"]) / piv["d"]
    t = layers.get("torso")
    sk = piv["skin"]
    share = float((sk & (t[..., 3] > 127)).sum() / max(sk.sum(), 1)) if t is not None and sk.any() else 0.0
    return gate("split.head_pivot", round(float(v), 3), HEAD_PIVOT_MIN,
                v >= HEAD_PIVOT_MIN and share <= CHIN_ON_TORSO_MAX and head_hy < y_armpit,
                pivot_y=round(float(head_hy), 1), neck_bottom_y=int(piv["y"]), mouth_y=round(piv["y_mouth"], 1),
                eye_mouth_px=round(piv["d"], 1), chin_on_torso=round(share, 4), chin_on_torso_max=CHIN_ON_TORSO_MAX)


def outline_style(S, A):
    """The source outline: its luminance limit, colour and width in px."""
    np, ndi = _np(), _ndi()
    lum = luma(S[..., :3])
    ring = A & ~ndi.binary_erosion(A, iterations=3)
    dark = float(np.percentile(lum[ring], 20)) + 45 if ring.any() else 90.0
    near = A & ~ndi.binary_erosion(A, iterations=8)
    dr = near & (lum < dark)
    perim = max(int((A & ~ndi.binary_erosion(A)).sum()), 1)
    width = int(np.clip(round(dr.sum() / perim), 2, 6))
    colour = np.median(S[..., :3][dr], 0) if dr.any() else np.array([20.0, 20, 25])
    return dark, colour, width


def shape_torso(S, A, T, B, geo, allarms, L, yy, xx):
    """The torso layer: the armless fill clipped to the source silhouette; where an arm hid the
    torso's side, that side is bounded by the line of its visible edge below, the shoulder is
    rounded, and an outline is drawn where the new edge has none, so a raised arm never leaves a
    straight, unoutlined cut."""
    np, ndi = _np(), _ndi()
    y_neck, y_hem = L["y_neck"], L["y_hem"]
    sil = T & ndi.binary_dilation(A, iterations=1) & (yy >= y_neck) & (yy <= y_hem)
    visible = A & ~allarms
    y_pit = L.get("y_armpit") or y_neck
    for y in range(int(y_pit), int(y_hem) + 1):                # below the armpit the torso is one run
        rr = runs(sil[y])
        if len(rr) > 1:
            keep = min(rr, key=lambda r: 0 if r[0] <= L["x_mid"] < r[1] else min(abs(r[0] - L["x_mid"]), abs(r[1] - L["x_mid"])))
            sil[y, :keep[0]] = False
            sil[y, keep[1]:] = False
    R = np.zeros_like(A)
    for g in geo.values():
        sgn = 1 if g["Tip"][0] > L["x_mid"] else -1          # the torso edge this arm hides
        R |= ndi.binary_dilation(g["full"], iterations=max(3, int(0.5 * g["w"])))
        edge, vis = {}, {}
        for y in range(int(y_neck), int(y_hem)):
            rr = [r for r in runs(sil[y]) if r[0] <= L["x_mid"] < r[1]] or runs(sil[y])
            if not rr:
                continue
            xe = rr[0][1] - 1 if sgn > 0 else rr[0][0]
            xo = int(np.clip(xe + sgn * 3, 0, A.shape[1] - 1))
            xi = int(np.clip(xe - sgn * 2, 0, A.shape[1] - 1))
            edge[y], vis[y] = xe, (not A[y, xo]) and bool(visible[y, xi])
        # the rows where the arm hides this edge: bridge them with the straight segment from the
        # last visible edge point above to the first one below, and cut what lies beyond it
        ys = sorted(edge)
        arm_rows = np.nonzero(g["full"].any(1))[0]
        if not len(arm_rows):
            continue
        a0, a1 = int(arm_rows.min()), int(arm_rows.max())
        best = None
        i = 0
        while i < len(ys):
            if vis[ys[i]] or ys[i] < a0 or ys[i] > a1:
                i += 1
                continue
            j = i
            while j + 1 < len(ys) and not vis[ys[j + 1]]:
                j += 1
            if best is None or ys[j] - ys[i] > best[1] - best[0]:
                best = (ys[i], ys[j])
            i = j + 1
        if best is None:
            continue
        above = [y for y in ys if y < best[0] and vis[y]]
        below = [y for y in ys if y > best[1] and vis[y]]
        if not below:
            continue
        y1 = below[0]
        y0 = above[-1] if above else max(int(g["J"][1] - 0.62 * g["w"]), int(y_neck))
        x0 = edge.get(y0, edge[min(edge, key=lambda y: abs(y - y0))])
        x1 = edge[y1]
        line = x0 + (x1 - x0) * (yy - y0) / max(y1 - y0, 1)
        cut = (yy > y0) & (yy < y1) & (sgn * (xx - line) > 1)
        sil &= ~cut
    r = max(3, int(0.25 * np.median([g["w"] for g in geo.values()]))) if geo else 3
    opened = ndi.binary_opening(sil, structure=disk(r))
    sil = (sil & ~R) | (opened & R)
    sil = largest(sil)
    img = B.copy()
    dark, colour, width = outline_style(S, A)
    ring = sil & ~ndi.binary_erosion(sil, iterations=width) & allarms & ~ndi.binary_dilation(visible & ~T, iterations=1)
    ring &= luma(img[..., :3]) >= dark
    ring &= ~(A & ~allarms & ~ndi.binary_erosion(A, iterations=width + 1))  # the source's own edge stays
    img[ring, :3] = colour
    img[ring, 3] = 255
    return sil, img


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


# each limit's direction; a gate that is not here (an exact count, a string) carries no margin
GATE_OPS = {
    "split.composite_iou": ">=", "split.composite_px40": "<=", "split.sleeve_fill": "<=", "split.alpha_clean": "<=",
    "split.mesh_cover": "<=", "split.joint_overlap": ">=", "split.names": ">=", "split.limbs": ">=",
    "split.swap_visible": ">=", "split.shoulder_notch": "<=", "split.prop_layer": "<=", "split.prop_whole": "<=",
    "split.prop_contact": ">=", "split.sleeve_own": "<=", "split.head_pivot": ">=", "split.face_under": "<=",
    "split.iris": ">=", "split.hair_back": ">=", "source.face": ">=",
    "fill.aligned": "<=", "fill.iou": ">=", "fill.inside": "<=", "fill.changed": ">=", "fill.present": ">=",
    "fill.alone": "<=", "fill.removed": ">=", "fill.blank": ">=",
    "cubism.composite_iou": ">=", "cubism.composite_px40": "<=", "cubism.layers": "<=",
    "portrait.composite": "<=", "portrait.swap_visible": ">=", "portrait.face_under": "<=", "portrait.mesh_cover": "<=",
}


def gate(name, value, limit, ok, **extra):
    """One gate/1 gate. `margin` is added when the limit has a direction (GATE_OPS) and agrees with
    the verdict: a gate that fails on a second condition carries none."""
    g = {"name": name, "value": value, "limit": limit, "pass": bool(ok), **extra}
    m = gate_margin(value, limit, GATE_OPS.get(name))
    if m is not None and (m >= 0) == bool(ok):
        g["margin"] = m
    return g


LID_TRAVEL = 0.55       # the lid bone's travel, as a share of the eye opening's height: the closed state swaps in past it


def cut_lids(eyes, parts, under, hole, head_w, keep_out):
    """Per eye: the lid layer. -> ([{side, mask, img, weight, rest, pivot, travel}], why not).
    mask: the open state's pixels above the opening's middle line with a strip of head skin above
    them; weight: 0..1 to the lid bone (0 at the strip's top, 1 from the lash down, times the
    column's share of the tallest opening column); rest: the lash's footprint, for a drawn lid
    state to hide; keep_out: what the strip leaves alone (the brows); travel: LID_TRAVEL of the opening's height, px down. None when an eye has no
    lash above its opening or an opening under 4 px tall."""
    np, ndi = _np(), _ndi()
    H, W = hole.shape
    yy, xx = np.mgrid[:H, :W]
    eo, img_o = parts["eyes_open"]["mask"], parts["eyes_open"]["img"]
    out = []
    for e in eyes:
        op = e["opening"] & hole
        lab, n = ndi.label(op)
        if not n:
            return [], f"the {e['side']} eye has no opening"
        op = lab == 1 + int(np.argmax(ndi.sum(op, lab, range(1, n + 1))))
        cols = np.nonzero(op.any(0))[0]
        x0, x1 = int(cols[0]), int(cols[-1])
        ht = np.array([np.nonzero(op[:, x])[0][0] if op[:, x].any() else -1 for x in range(x0, x1 + 1)], float)
        hb = np.array([np.nonzero(op[:, x])[0][-1] if op[:, x].any() else -1 for x in range(x0, x1 + 1)], float)
        ok = ht >= 0
        ht, hb = np.interp(np.arange(len(ht)), np.nonzero(ok)[0], ht[ok]), np.interp(np.arange(len(hb)), np.nonzero(ok)[0], hb[ok])
        gap = ndi.gaussian_filter1d(hb - ht + 1, max(1.0, 0.02 * (x1 - x0)))
        if gap.max() < 4:
            return [], f"the {e['side']} eye's opening is under 4 px tall"
        near = ndi.binary_dilation(e["comp"], iterations=2)
        pm = eo & near
        pc = np.nonzero(pm.any(0))[0]
        if not len(pc):
            return [], f"the {e['side']} eye has no open state round its opening"
        xa, xb = int(pc[0]), int(pc[-1])
        # each line extended past the opening's ends by its end value, where the corners meet
        full = lambda v: np.interp(np.arange(xa, xb + 1), np.arange(x0, x1 + 1), v)
        top_c, mid_c, gap_c = full(ht), full((ht + hb) / 2), np.interp(np.arange(xa, xb + 1), np.arange(x0, x1 + 1), gap, left=0, right=0)
        col = np.clip(xx - xa, 0, xb - xa)
        inx = (xx >= xa) & (xx <= xb)
        lash = pm & inx & (yy < mid_c[col]) & ~keep_out
        ll, ln_ = ndi.label(lash, structure=np.ones((3, 3)))       # the lash touches the opening; a piece of brow does not
        if ln_ > 1:
            lash = np.isin(ll, np.setdiff1d(np.unique(ll[ndi.binary_dilation(op, iterations=3) & lash]), [0]))
        if lash.sum() < 12:
            return [], f"the {e['side']} eye has no lash above its opening"
        lt = np.where(lash.any(0), np.argmax(lash, 0), H)[xa:xb + 1].astype(float)   # the lash's top by column
        lt = np.where(lt >= H, top_c, np.minimum(lt, top_c))
        lt = ndi.minimum_filter1d(lt, 5)
        strip_h = max(3.0, 0.3 * float(gap.max()))
        strip = inx & (yy >= lt[col] - strip_h) & (yy < top_c[col] + 1) & ~op & ~lash & ~keep_out & (under[..., 3] > 127) & \
            (gap_c[col] > 0.5)
        # the strip is skin only: a brow or a hair shadow in it would stretch as the lid comes
        # down, so each column stops under the lowest pixel that is not the strip's own skin
        if strip.any():
            off = strip & (np.abs(under[..., :3] - np.median(under[strip][:, :3], 0)).max(-1) > 22)
            low = np.where(off.any(0), H - 1 - np.argmax(off[::-1], 0), -1)
            strip &= yy > low[None, :] + 1
            # neighbouring columns start at nearly the same height, or the lid shears as it lowers
            top_s = np.where(strip.any(0), np.argmax(strip, 0), -1).astype(float)[xa:xb + 1]
            top_s = np.where(top_s < 0, lt - 1, top_s)
            top_s = ndi.gaussian_filter1d(ndi.maximum_filter1d(top_s, 9), 2.0)
            strip &= inx & (yy >= top_s[col])
        mask = lash | strip
        img = np.where(lash[..., None], img_o, under).astype(np.float32)
        st = np.where(strip.any(0), np.argmax(strip, 0), H).astype(float)[None, :]       # the strip's top by column
        st = np.where(st >= H, lt[col] - 1, st)
        wy = np.clip((yy - st) / np.maximum(lt[col] - st, 1.0), 0, 1)
        weight = np.where(mask, wy * np.clip(gap_c[col] / float(gap.max()), 0, 1), 0.0).astype(np.float32)
        cy, cx = float((ht + hb).mean() / 2), float((x0 + x1) / 2)
        out.append({"side": e["side"], "mask": mask, "img": img, "weight": weight,
                    "rest": ndi.binary_dilation(lash, iterations=2), "pivot": (cx, cy),
                    "travel": round(LID_TRAVEL * float(gap.max()), 1)})
    return out, None


PATCH_OWN = 30          # a swap state's pixel is its own when it differs from the head under it by more


def report_only(name, value, **extra):
    """A gate a person reads and nothing rests on (gate/1: limit null, pass true, report_only)."""
    return {"name": name, "value": value, "limit": None, "pass": True, "report_only": True, **extra}


def over(layers):
    """Composite RGBA float layers (0..255), back to front."""
    np = _np()
    acc = np.zeros_like(layers[0])
    for L in layers:
        sa, da = L[..., 3:4] / 255, acc[..., 3:4] / 255
        oa = sa + da * (1 - sa)
        rgb = np.where(oa > 0, (L[..., :3] * sa + acc[..., :3] * da * (1 - sa)) / np.maximum(oa, 1e-6), 0)
        acc = np.concatenate([rgb, oa * 255], -1)
    return acc


def joint_overlaps(layers, joints, bones, view, sd, ov, L):
    """Depth (px along the bone) of the overlap between the two layers that meet at each joint."""
    np = _np()
    pairs = []
    for k in sd:
        pairs += [(f"shoulder_{k}", f"arm_{k}", "torso"), (f"wrist_{k}", f"hand_{k}", f"arm_{k}"),
                  (f"hip_{k}", f"leg_{k}", "pelvis"), (f"ankle_{k}", f"foot_{k}", f"leg_{k}")]
    out = {}
    for j, a, b in pairs:
        if j not in joints or a not in layers or b not in layers:
            continue
        both = (layers[a][..., 3] > 8) & (layers[b][..., 3] > 8)
        ys, xs = np.nonzero(both)
        if not len(ys):
            out[j] = 0.0
            continue
        J = np.array(joints[j], float)
        r = np.hypot(xs - J[0], ys - J[1])
        near = r < 3 * ov + 40
        if near.sum() < 5:
            out[j] = 0.0
            continue
        out[j] = round(float(np.ptp(_proj(xs[near], ys[near], j, joints, bones))), 1)
    for j, a, b in (("neck", "head", "torso"), ("hem", "pelvis", "torso")):
        if a in layers and b in layers:
            both = (layers[a][..., 3] > 8) & (layers[b][..., 3] > 8)
            ys = np.nonzero(both.any(1))[0]
            out[j] = float(len(ys))
    return out


def _proj(xs, ys, j, joints, bones):
    """Projection of points on the bone that starts or ends at joint j."""
    np = _np()
    J = np.array(joints[j], float)
    best = None
    for end in ("t", "h"):                       # the bone that ends at j, else the one that starts there
        for b in bones:
            p = np.array([b[end + "x"], b[end + "y"]])
            v = np.array([b["tx"] - b["hx"], b["ty"] - b["hy"]])
            if best is None and np.hypot(*(p - J)) < 1e-3 and np.linalg.norm(v) > 1e-6:
                best = v / np.linalg.norm(v)
    if best is None:
        best = np.array([0.0, 1.0])
    return (np.c_[xs, ys] - J) @ best


def swap_visible(layers, present, parts):
    """Each swap state against its default, composited under every layer above it at rest: the
    share of the pixels the swap changes (|RGB| > 40) that still change in the picture, and the
    mean change there. A layer above that covers the mouth leaves a swap no one sees."""
    np = _np()
    out, worst = {}, 1.0
    shown_of = {s[0]: s[2] for s in SWAP_STATES if not s[4]}
    for default, alt in [(shown_of[s[0]], s[2]) for s in SWAP_STATES if s[4]]:
        if default not in layers or alt not in layers:
            continue
        a, b = layers[default], layers[alt]
        m = (a[..., 3] > 127) | (b[..., 3] > 127)
        if not m.any():
            out[alt] = {"visible": 0.0, "changed_px": 0, "mean_delta": 0.0}
            worst = 0.0
            continue
        ys, xs = np.nonzero(m)                # read in the patch's own window: nothing changes outside it
        win = (slice(ys.min(), ys.max() + 1), slice(xs.min(), xs.max() + 1))
        a, b = a[win], b[win]

        def under(state):                     # the state over what lies below it: an eye's opening
            below = [n for n in present[present.index(default) + 1:]      # shows the iris and the white
                     if not parts[n].get("hidden") and n != default]
            return over([layers[n][win] for n in reversed(below)] + [layers[state][win]])
        changed = (np.abs(under(default)[..., :3] - under(alt)[..., :3]).max(-1) > 40) & \
            ((a[..., 3] > 127) | (b[..., 3] > 127))
        if not changed.any():
            out[alt] = {"visible": 0.0, "changed_px": 0, "mean_delta": 0.0}
            worst = 0.0
            continue

        def stack(state):
            shown = [n for n in present if not parts[n].get("hidden") and n != default] + [state]
            order = [n for n in present if n in shown]
            return over([layers[n][win] for n in reversed(order)])
        ca, cb = stack(default), stack(alt)
        d = np.abs(ca[..., :3] - cb[..., :3]).max(-1)
        vis = float(((d > 40) & changed).sum() / changed.sum())
        hair = any(n.startswith("hair") for n in present[:present.index(default)])
        out[alt] = {"visible": round(vis, 3), "changed_px": int(changed.sum()),
                    "mean_delta": round(float(d[changed].mean()), 1)}
        if alt.startswith("mouth") or not hair:   # bangs may hide the eyes; nothing hides the mouth
            worst = min(worst, vis)
    return {"worst": round(worst, 3), "per_swap": out}


def shoulder_notch(layers, S, A, geo, L):
    """Where an arm moves away, the body left behind must be whole and outlined."""
    np, ndi = _np(), _ndi()
    body = np.zeros_like(A)
    for n, a in layers.items():
        if not n.startswith(("arm_", "hand_", "prop_")) and n not in SWAP_HIDDEN:
            body |= a[..., 3] > 127
    region, under = np.zeros_like(A), np.zeros_like(A)
    for g in geo.values():
        region |= ndi.binary_dilation(g["arm"], iterations=6)
        under |= ndi.binary_dilation(g["arm"], iterations=2)
    yy = np.arange(A.shape[0])[:, None]
    region &= yy <= L.get("y_hem", A.shape[0])
    closed = ndi.binary_closing(body, structure=disk(12))
    notch = closed & ~body & region
    edge = body & ~ndi.binary_erosion(body, iterations=2) & under & region   # the edge the arm hid
    ring = A & ~ndi.binary_erosion(A, iterations=3)
    dark = float(np.percentile(luma(S[..., :3])[ring], 20)) + 45 if ring.any() else 90.0
    lum = luma(S[..., :3])
    torso_img = layers.get("torso")
    if torso_img is not None:
        lum = np.where(torso_img[..., 3] > 127, luma(torso_img[..., :3]), lum)
    # an edge pixel counts as outlined when it or a neighbour within 2 px is outline-dark
    darkm = ndi.binary_dilation((lum < dark) & body, iterations=2)
    outlined = float((edge & darkm).sum() / max(edge.sum(), 1)) if edge.any() else 1.0
    return {"notch_share": round(float(notch.sum() / max(A.sum(), 1)), 5), "notch_px": int(notch.sum()),
            "outlined": round(outlined, 3), "edge_px": int(edge.sum()), "dark_luma": round(dark, 1)}


def tri_cover(pts, tris, shape):
    """Pixels whose centre lies in any of the triangles, as a GPU rasterises them."""
    np = _np()
    out = np.zeros(shape, bool)
    H, W = shape
    for s in tris:
        a, b, c = pts[s[0]], pts[s[1]], pts[s[2]]
        den = (b[1] - c[1]) * (a[0] - c[0]) + (c[0] - b[0]) * (a[1] - c[1])
        if abs(den) < 1e-9:
            continue
        x0, x1 = max(0, int(np.floor(min(a[0], b[0], c[0])))), min(W - 1, int(np.ceil(max(a[0], b[0], c[0]))))
        y0, y1 = max(0, int(np.floor(min(a[1], b[1], c[1])))), min(H - 1, int(np.ceil(max(a[1], b[1], c[1]))))
        if x1 < x0 or y1 < y0:
            continue
        py, px = np.mgrid[y0:y1 + 1, x0:x1 + 1] + 0.5
        l1 = ((b[1] - c[1]) * (px - c[0]) + (c[0] - b[0]) * (py - c[1])) / den
        l2 = ((c[1] - a[1]) * (px - c[0]) + (a[0] - c[0]) * (py - c[1])) / den
        out[y0:y1 + 1, x0:x1 + 1] |= (l1 >= -1e-4) & (l2 >= -1e-4) & (1 - l1 - l2 >= -1e-4)
    return out


def mesh_for(name, mask, p, bones, bidx, step=22):
    """Grid and contour vertices inside the grown mask, Delaunay, triangles kept inside; two-bone
    smoothstep weights across the joint the part's two bones share."""
    np, ndi = _np(), _ndi()
    from scipy.spatial import Delaunay
    empty = {"name": name, "bones": p["bones"], "verts": [], "indices": [], "bw": []}
    if not mask.any():
        return empty
    grown = ndi.binary_dilation(mask, iterations=3)
    ys, xs = np.nonzero(grown)
    step = int(np.clip(np.sqrt(mask.sum()) / 12, 4, step))     # small parts (eyes, mouth) get a finer grid
    pts = [(x, y) for y in range(ys.min(), ys.max() + 1, step) for x in range(xs.min(), xs.max() + 1, step) if grown[y, x]]
    edge = grown & ~ndi.binary_erosion(grown)
    ey, ex = np.nonzero(edge)
    taken = np.zeros_like(grown)
    for i in np.argsort(ey * 100000 + ex):
        y, x = ey[i], ex[i]
        r_ = max(2, step // 3)
        if not taken[max(0, y - r_):y + r_ + 1, max(0, x - r_):x + r_ + 1].any():
            taken[y, x] = True
            pts.append((x, y))
    H, W = grown.shape
    for _ in range(3):
        pts = np.unique(np.array(pts, np.float64), axis=0)
        if len(pts) < 3:
            return empty
        try:
            tri = Delaunay(pts)
        except Exception:
            return empty
        keep, dropped = [], []
        for s in tri.simplices:
            q = [pts[s].mean(0)] + [(pts[s[i]] + pts[s[(i + 1) % 3]]) / 2 for i in range(3)]
            inside = all(grown[min(H - 1, int(round(v[1]))), min(W - 1, int(round(v[0])))] for v in q)
            (keep if inside else dropped).append(s)
        # a triangle the test above drops along a wavy edge leaves a sliver of the layer uncovered,
        # which renders as background: give back every dropped triangle that holds a layer pixel
        miss = mask & ~tri_cover(pts, keep, mask.shape)
        for s in dropped:
            if not miss.any():
                break
            r = tri_cover(pts, [s], mask.shape)
            if (r & miss).any():
                keep.append(s)
                miss &= ~r
        if not miss.any():
            break
        my, mx = np.nonzero(miss)                 # outside every triangle (a thin tip): add the
        corners = [np.c_[mx + dx, my + dy] for dx in (0, 1) for dy in (0, 1)]   # pixels' corners
        pts = np.vstack([pts] + corners).astype(np.float64)
    if not keep:
        return empty
    keep = np.array(keep)
    used = np.unique(keep)
    remap = {int(o): i for i, o in enumerate(used)}
    verts = pts[used]
    idx = [remap[int(v)] for s in keep for v in s]
    bw = []
    bwid = max(float(p.get("bw", 20)), 2.0)

    def across(b0, b1, own):
        """0..1 per vertex across the joint at b1's head: along b0's head -> b1's tail, or (`own`,
        a bone that hangs back toward its parent) along b1 itself."""
        J = np.array([b1["hx"], b1["hy"]])
        u = np.array([b1["tx"] - (b1["hx"] if own else b0["hx"]), b1["ty"] - (b1["hy"] if own else b0["hy"])])
        u = u / max(np.linalg.norm(u), 1e-6)
        f = np.clip(((verts - J) @ u + bwid) / (2 * bwid), 0, 1)
        return f * f * (3 - 2 * f)
    if p.get("depth") is not None:                  # [bone, bone_fwd]: the forward bone takes the depth
        D = p["depth"]
        for v in verts:
            d = float(D[min(H - 1, max(0, int(round(v[1])))), min(W - 1, max(0, int(round(v[0]))))])
            bw += [0, round(1 - d, 4), 1, round(d, 4)]
    elif len(p["bones"]) == 1:
        for _ in verts:
            bw += [0, 1.0, 0, 0.0]
    elif len(p["bones"]) == 3:                      # a chain: parent, spring, tip; the two largest kept
        bs = [bones[bidx[n]] for n in p["bones"]]
        f1, f2 = across(bs[0], bs[1], True), across(bs[1], bs[2], True)
        if p.get("centre"):
            cx, half = p["centre"]
            g = np.clip((0.9 - np.abs(verts[:, 0] - cx) / max(half, 1.0)) / 0.3, 0, 1)
            f1 = f1 * g * g * (3 - 2 * g)
        for a_, b_ in zip(f1, f2):
            w = sorted(enumerate([1 - a_, a_ * (1 - b_), a_ * b_]), key=lambda t: -t[1])[:2]
            tot = w[0][1] + w[1][1]
            bw += [w[0][0], round(float(w[0][1] / tot), 4), w[1][0], round(float(1 - w[0][1] / tot), 4)]
    else:
        b0, b1 = bones[bidx[p["bones"][0]]], bones[bidx[p["bones"][1]]]
        fs_ = across(b0, b1, bool(p.get("flip")))
        if p.get("centre"):                         # the locks at the skull's edge stay on the parent
            cx, half = p["centre"]
            g = np.clip((0.9 - np.abs(verts[:, 0] - cx) / max(half, 1.0)) / 0.3, 0, 1)
            fs_ = fs_ * g * g * (3 - 2 * g)
        for f in fs_:
            f = float(f)
            bw += [0, round(1 - f, 4), 1, round(f, 4)]
    return {"name": name, "bones": p["bones"], "verts": [round(float(c), 2) for c in verts.ravel()],
            "indices": idx, "bw": bw}


def debug(S, parts, present, bones, path):
    np, ndi = _np(), _ndi()
    from PIL import Image, ImageDraw
    bg = Image.new("RGBA", (S.shape[1], S.shape[0]), (40, 40, 40, 255))
    bg.alpha_composite(Image.fromarray(np.clip(S, 0, 255).astype(np.uint8)))
    ov = np.zeros(S.shape[:2] + (4,), np.uint8)
    rng = np.random.RandomState(3)
    for n in present:
        m = parts[n]["mask"]
        e = m & ~ndi.binary_erosion(m, iterations=2)
        ov[e] = list(rng.randint(80, 255, 3)) + [255]
    bg.alpha_composite(Image.fromarray(ov))
    d = ImageDraw.Draw(bg)
    for b in bones:
        d.line([(b["hx"], b["hy"]), (b["tx"], b["ty"])], fill=(255, 255, 0, 255), width=4)
        d.ellipse([b["hx"] - 7, b["hy"] - 7, b["hx"] + 7, b["hy"] + 7], outline=(255, 0, 0, 255), width=3)
    bg.convert("RGB").save(path)


def pose_preview(layers, present, geo, path, angle=120, prop_side=None):
    """Rest, and every arm raised by rotating its arm and hand layers about the shoulder joint."""
    np = _np()
    from PIL import Image
    H, W = next(iter(layers.values())).shape[:2]

    def compose(rot):
        acc = Image.new("RGBA", (W, H), (205, 210, 220, 255))
        for n in reversed(present):
            if n in SWAP_HIDDEN:
                continue
            im = Image.fromarray(np.clip(layers[n], 0, 255).astype(np.uint8))
            side = n.split("_", 1)[1] if n.startswith(("arm_", "hand_")) else (prop_side or {}).get(n)
            if rot and side in geo:
                J = geo[side]["J"]
                sgn = -1 if (geo[side]["Tip"][0] < J[0]) else 1
                im = im.rotate(sgn * angle, resample=Image.BICUBIC, center=(float(J[0]), float(J[1])))
            acc.alpha_composite(im)
        return acc.convert("RGB")

    a, b = compose(False), compose(True)
    s = Image.new("RGB", (W * 2 + 16, H), (40, 40, 40))
    s.paste(a, (0, 0))
    s.paste(b, (W + 16, 0))
    s.resize(((W * 2 + 16) // 2, H // 2), Image.LANCZOS).save(path)


# -------------------------------------------------------------------------------------- fills
def client_mod():
    sys.path.insert(0, str(HERE))
    import comfy_asset_client as cac
    return cac


def require_stage(stage: str = "layer_fill") -> dict:
    """The fill stage's backend (backend_config.py); Refused for an invalid .game-assets configuration or a
    cloud backend whose adapter is not installed, before any job."""
    sys.path.insert(0, str(HERE))
    import backend_config as bc
    try:
        return bc.require(stage, warn_to=sys.stderr)
    except bc.BackendError as e:
        raise Refused(str(e)) from None


def wait_idle(base: str, seconds: float) -> None:
    cac = client_mod()
    end = time.monotonic() + seconds
    while not cac.queue_empty(base):
        if time.monotonic() > end:
            raise JobFailed("the ComfyUI queue stayed busy; nothing submitted")
        time.sleep(15)


def key_colour(rgb):
    np = _np()
    border = np.concatenate([rgb[:8].reshape(-1, 3), rgb[-8:].reshape(-1, 3), rgb[:, :8].reshape(-1, 3),
                             rgb[:, -8:].reshape(-1, 3)])
    return np.median(border, 0)


def pad_square(rgb, box, key, size=EDIT_SIZE):
    """Crop box (x0,y0,x1,y1, may leave the canvas) -> a square filled with the key colour."""
    np = _np()
    from PIL import Image
    x0, y0, x1, y1 = box
    side = max(x1 - x0, y1 - y0)
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    sx0, sy0 = int(round(cx - side / 2)), int(round(cy - side / 2))
    sq = np.empty((side, side, 3), np.float32)
    sq[:] = key
    H, W = rgb.shape[:2]
    ax0, ay0, ax1, ay1 = max(sx0, 0), max(sy0, 0), min(sx0 + side, W), min(sy0 + side, H)
    sq[ay0 - sy0:ay1 - sy0, ax0 - sx0:ax1 - sx0] = rgb[ay0:ay1, ax0:ax1, :3]
    im = Image.fromarray(sq.clip(0, 255).astype(np.uint8)).resize((size, size), Image.LANCZOS)
    return im, (sx0, sy0, side)


def place(rgba_sq, square, W, H):
    """A keyed square edit back onto the canvas."""
    np = _np()
    sx0, sy0, side = square
    big = resize_rgba(rgba_sq, side, side)
    c = np.zeros((H, W, 4), np.float32)
    ax0, ay0, ax1, ay1 = max(sx0, 0), max(sy0, 0), min(sx0 + side, W), min(sy0 + side, H)
    c[ay0:ay1, ax0:ax1] = big[ay0 - sy0:ay1 - sy0, ax0 - sx0:ax1 - sx0]
    return c


def key_rgba(png: Path, out: Path, key) -> Path:
    """Key an edit's flat background with codex-visual's key_unmix.py; a plain distance key when
    that skill is not installed beside this one."""
    np = _np()
    hexkey = "#%02x%02x%02x" % tuple(int(round(v)) for v in key)
    if KEY_UNMIX.is_file():
        r = subprocess.run([sys.executable, str(KEY_UNMIX), str(png), "--out", str(out), "--edge", "tint",
                            "--key-color", "#ff00ff" if np.abs(np.array(key) - [255, 0, 255]).max() < 60 else hexkey],
                           capture_output=True, text=True)
        if out.is_file():
            return out
    a = load(png)
    d = np.abs(a[..., :3] - np.array(key)).max(-1)
    a[..., 3] = np.where(d < 80, 0, 255)
    save(a, out)
    return out


def head_box(A, W, H):
    """A square around the head: from the top of the hair to just below the neck."""
    np = _np()
    rows = np.nonzero(A.any(1))[0]
    y_top, y_bot = int(rows[0]), int(rows[-1])
    h = y_bot - y_top
    width = A.sum(1)
    lo, hi = y_top + int(0.08 * h), y_top + int(0.30 * h)
    y_neck = int(lo + np.argmin(width[lo:hi]))
    top = largest(A[y_top:y_neck]) if y_neck > y_top + 4 else A[y_top:y_neck]   # the head, not a stray tip
    cols = np.nonzero(top.any(0))[0]
    x0, x1 = int(cols[0]), int(cols[-1])
    side = int(max(y_neck - y_top, x1 - x0) * 1.2) + 16
    cx = (x0 + x1) / 2
    top = y_top - int(0.06 * side)
    return [int(cx - side / 2), top, int(cx - side / 2) + side, top + side]


def keep_zone(name, A, box):
    """Where a fill must not have changed: the head and the lower legs for noarms; the chin,
    neck and collar (the box's bottom 30 %) for bald and face_blank; the whole box for eyes and
    mouth (a small change, so the 75th percentile ignores it)."""
    np = _np()
    H, W = A.shape
    yy, xx = np.mgrid[:H, :W]
    rows = np.nonzero(A.any(1))[0]
    y_top, h = int(rows[0]), int(rows[-1] - rows[0])
    if name == "noarms":
        return (yy < y_top + 0.15 * h) | (yy > y_top + 0.72 * h)
    if name.startswith("noprop_"):        # a held prop can cross the legs: only the head must hold
        return yy < y_top + 0.15 * h
    x0, y0, x1, y1 = box
    inbox = (xx >= x0) & (xx < x1) & (yy >= y0) & (yy < y1)
    if name in ("bald", "face_blank"):
        return inbox & (yy >= y1 - 0.3 * (y1 - y0))
    return inbox


PROP_ALONE_MAX = 0.6      # share of the character a prop's own fill may still cover: more is the
                          # character kept, and as a keep-zone mask it would hide every other fill
PROP_REMOVED_MIN = 0.7    # share of a prop's pixels its removal fill must change


def removed_gate(fill, S, A, props_mask):
    """fill.removed: where the prop's own fill lies on the character, its removal fill changed
    >= PROP_REMOVED_MIN of the pixels (by more than 40, or to background). An edit can keep the
    prop it was asked to remove."""
    np = _np()
    if props_mask is None or not props_mask.any():
        return gate("fill.removed", None, PROP_REMOVED_MIN, True, note="unmeasured: the prop's own fill failed")
    m = props_mask & A
    ch = (np.abs(fill[..., :3] - S[..., :3]).max(-1) > 40) | (fill[..., 3] <= 127)
    v = float((ch & m).sum() / max(m.sum(), 1))
    return gate("fill.removed", round(v, 4), PROP_REMOVED_MIN, v >= PROP_REMOVED_MIN)


def fill_gates(name, fill, S, A, box, ignore=None):
    """fill.aligned: 75th percentile |RGB| in the keep zone; fill.iou: silhouettes agree there;
    fill.inside (head fills): the fill stays inside the source silhouette grown 4 px; fill.changed
    (eyes, mouth): the share of the head the fill changes by more than 40. The armless fill may
    widen into the gaps beside the arms; split clips it to the source."""
    np, ndi = _np(), _ndi()
    fA = fill[..., 3] > 127
    if name.startswith("prop_"):          # the prop alone: inside the source, drawn at all, and
        grown = ndi.binary_dilation(A, iterations=4)          # without the character round it
        inside = float((fA & ~grown).sum() / max(fA.sum(), 1))
        share = float(fA.mean())
        alone = float((fA & A).sum() / max(A.sum(), 1))
        return [gate("fill.inside", round(inside, 4), 0.03, inside <= 0.03),
                gate("fill.present", round(share, 4), 0.002, share >= 0.002),
                gate("fill.alone", round(alone, 4), PROP_ALONE_MAX, alone <= PROP_ALONE_MAX)]
    kz = keep_zone(name, A, box)
    if ignore is not None:                # where a held prop was: the fill removed it on purpose
        kz = kz & ~ignore
    both = fA & A & kz
    d = np.abs(fill[..., :3] - S[..., :3]).mean(-1)[both]
    p75 = float(np.percentile(d, 75)) if len(d) else 999.0
    iou = float((fA & A & kz).sum() / max(((fA | A) & kz).sum(), 1))
    gs = [gate("fill.aligned", round(p75, 2), 12, p75 <= 12),
          gate("fill.iou", round(iou, 4), 0.95, iou >= 0.95)]
    if name != "noarms":
        x0, y0, x1, y1 = box
        inb = np.zeros_like(fA)
        inb[max(y0, 0):y1, max(x0, 0):x1] = True
        grown = ndi.binary_dilation(A, iterations=4)
        inside = float((fA & ~grown & inb).sum() / max((fA & inb).sum(), 1))
        gs.append(gate("fill.inside", round(inside, 4), 0.03, inside <= 0.03))
    if name in SWAP_FULL:
        # the swap must read at a glance: lips that only part (a hint of teeth) change well under
        # 1 % of the head; a mouth open with its dark inside, or shut eyes, 2-3 %
        x0, y0, x1, y1 = box
        inb = np.zeros_like(fA)
        inb[max(y0, 0):y1, max(x0, 0):x1] = True
        head = A & inb
        ch = (np.abs(fill[..., :3] - S[..., :3]).max(-1) > 40) & head & fA
        share = float(ch.sum() / max(head.sum(), 1))
        gs.append(gate("fill.changed", round(share, 4), FILL_CHANGED_MIN, share >= FILL_CHANGED_MIN))
    return gs


SIDES = {}                                # prop name -> the side a person said holds it


def parse_props(text):
    """'pole=a long wooden pole;shield=a round shield' -> {'pole': ..., 'shield': ...}."""
    out = {}
    for kv in (text or "").split(";"):
        if not kv.strip():
            continue
        k, eq, v = kv.partition("=")
        k = k.strip().lower()
        k, at, side = k.partition("@")
        if at:                            # name@side: the person says which arm holds it, or
            if side not in ("near", "far", "l", "r", "feet", "body"):  # feet: stood on; body: worn
                raise ValueError(f"--props side must be near, far, L, R, feet or body, got {side!r}")
            SIDES[k] = side.upper() if side in ("l", "r") else side
        if not eq or not k.isidentifier() or not v.strip():
            raise ValueError(f"--props wants name=description;..., got {kv!r}")
        out[k] = v.strip()
    return out


def fill_record(client_stdout: str, raw: Path, out: Path, seed: int, prompt: str, models=MODELS) -> dict:
    """One fill job's record, kept in fills.json: the partial ledger record comfy_asset_client.py
    prints (tool, params with workflow_sha256 and overrides, inputs, files, verdict), with the
    seed, the sha256 of the prompt sent and the model file names added to its params. The client
    names files in the job's temporary folder: the input keeps the upload's name and sha256, the
    output becomes the raw file kept here. Client output that is not JSON keeps only what this
    script knows, with `client_output: "unreadable"`."""
    try:
        res = json.loads(client_stdout)
    except (TypeError, ValueError):
        res = None
    res = res if isinstance(res, dict) else {}
    job = res.get("record") if isinstance(res.get("record"), dict) else {}
    params = dict(job.get("params") or {}) if isinstance(job.get("params"), dict) else {}
    for k in ("workflow_sha256", "workflow_name", "overrides"):
        if k not in params and k in res:
            params[k] = res[k]
    params.update(prompt_id=res.get("prompt_id"), seed=seed,
                  prompt_sha256=hashlib.sha256(prompt.encode("utf-8")).hexdigest(), models=dict(models))
    inputs = [{"path": Path(str(i.get("path"))).name, "sha256": i.get("sha256")}
              for i in job.get("inputs") or [] if isinstance(i, dict)]
    rel = raw.relative_to(out).as_posix() if raw.is_relative_to(out) else raw.name
    record = {"tool": job.get("tool") or {"skill": "comfyui-asset-generation", "script": "comfy_asset_client.py"},
              "params": params, "inputs": inputs,
              "files": [{"path": rel, "sha256": hashlib.sha256(raw.read_bytes()).hexdigest(),
                         "bytes": raw.stat().st_size}],
              "verdict": job.get("verdict", "green")}
    if not res:
        record["client_output"] = "unreadable"
    return record


def fill_verdict(job: dict, passed: bool) -> dict:
    """The fill's record with the fill's own verdict: the client's says only that the job ran."""
    return dict(job, verdict="green" if passed else "failed")


HEAD_BASE_FEATHER = 0.06  # the base head fades into the source over this share of the head box's side


def blend_base(S, placed, box):
    """The source with its head box taken from the head_base fill: full inside, fading linearly to the
    source over a border of HEAD_BASE_FEATHER x the box side (at least 8 px), so no seam is left
    where the redraw's outlines sit a pixel off the source's."""
    np = _np()
    H, W = S.shape[:2]
    x0, y0, x1, y1 = box
    f = max(8.0, HEAD_BASE_FEATHER * max(x1 - x0, y1 - y0))
    yy, xx = np.mgrid[:H, :W]
    d = np.minimum.reduce([xx - x0 + 0.5, x1 - 0.5 - xx, yy - y0 + 0.5, y1 - 0.5 - yy])
    w = np.clip(d / f, 0, 1)[..., None]
    out = S.copy()
    both = (S[..., 3] > 127) & (placed[..., 3] > 127)
    out[..., :3] = np.where(both[..., None], S[..., :3] * (1 - w) + placed[..., :3] * w, S[..., :3])
    take = (w[..., 0] >= 0.5) & ((placed[..., 3] > 127) != (S[..., 3] > 127))   # the redraw's outline
    out[take] = placed[take]
    return out


def submit_fill(name, sq, prompt, seed, base, a, out):
    """One edit job: the padded square uploaded, the graph queued once the queue is empty, the
    result kept as OUT/raw/<name>_s<seed>.png. -> (that file, the job's record)."""
    with tempfile.TemporaryDirectory() as td:
        t = Path(td)
        inp = t / "in.png"
        sq.save(inp)
        h = hashlib.sha256(inp.read_bytes()).hexdigest()[:10]
        up = t / f"layer_split_{name}_{h}.png"
        shutil.copyfile(inp, up)
        wf = t / "graph.json"
        wf.write_text(json.dumps({"client_id": "layer-split", "prompt": graph(
            up.name, prompt, seed, f"layer_split/{name}_{h}")}), encoding="utf-8")
        wait_idle(base, a.wait_idle)
        cmd = [sys.executable, str(CLIENT), "--workflow", str(wf), "--output-dir", str(t / "o"),
               "--upload", str(up), "--timeout-seconds", str(a.timeout), "--server", base, "--keep-loaded"]
        r = subprocess.run(cmd, capture_output=True, text=True)
        pngs = sorted((t / "o").glob("**/*.png")) if (t / "o").exists() else []
        if r.returncode != 0 or not pngs:
            raise JobFailed(f"{name}: client exit {r.returncode}: {r.stderr[-400:]}")
        raw = out / "raw" / f"{name}_s{seed}.png"
        shutil.copyfile(pngs[0], raw)
        return raw, fill_record(r.stdout, raw, out, seed, prompt)


def cmd_fills(a) -> int:
    np = _np()
    from PIL import Image
    out = a.out
    (out / "raw").mkdir(parents=True, exist_ok=True)
    (out / "head_crop").mkdir(exist_ok=True)
    rgb = np.asarray(Image.open(a.concept).convert("RGB")).astype(np.float32)
    H, W = rgb.shape[:2]
    key = key_colour(rgb)
    src_keyed = out / "source_keyed.png"
    key_rgba(a.concept, src_keyed, key)
    S = load(src_keyed)
    A = S[..., 3] > 127
    hb = head_box(A, W, H)                # recomputed without the props before the first head fill
    props = parse_props(a.props)
    fsm = fs()

    def refuse(g):
        (out / "source.gate.json").write_text(json.dumps(
            {"schema": "gate/1", "tool": "layer_split", "pass": False, "gates": [g]}, indent=1), encoding="utf-8")
        raise Refused(f"source.face: {g['reason']}: {g['hint']} (codex-visual reference/layered-2d-source.md; "
                      "--skip-source-check to queue the fills anyway)")
    # the source, before any fill is queued: a head too small for an iris, or eyes the cut cannot
    # find, cost a full run of fills to learn otherwise. A prop above the head is in the silhouette
    # here: with --props a failure waits for the head box found without them (head_now)
    src_gate = None if a.skip_source_check else fsm.source_check(S, A, a.view)
    if src_gate is not None and not src_gate["pass"] and not props:
        refuse(src_gate)
    require_stage()
    cac = client_mod()
    base = cac.resolve_server(a.server, cac.load_config(cac.DEFAULT_CONFIG))
    hint = (a.hint.strip() + " ") if a.hint else ""
    gone = ""
    if props:
        what = " and ".join(props.values())
        gone = f"Also remove {what} completely, and draw what they covered. "
    jobs = []
    for k, v in props.items():            # first: each prop's own fill gates its removal fill
        jobs += [(f"prop_{k}", [0, 0, W, H], PROMPTS["prop"].format(what=v)),
                 (f"noprop_{k}", [0, 0, W, H],
                  PROMPTS[{"feet": "noprops_feet", "body": "noprops_body"}.get(SIDES.get(k), "noprops")].format(what=v)
                  + hint)]
    jobs.append(("noarms", [0, 0, W, H], PROMPTS["noarms_" + a.view] + gone + hint))
    jobs += [(k, "HEAD", PROMPTS[k]) for k in (("head_base",) if a.head_base else ()) + ("bald",) + SWAP_FULL +
             ("face_blank",) + (() if a.no_half else tuple(HALF_OF))]
    seeds = [int(s) for s in a.seeds.split(",")]
    doc = {"tool": "layer_split", "view": a.view, "facing": a.facing if a.view == "side" else "front",
           "canvas": [W, H], "key": [round(float(v), 1) for v in key], "head_box": hb, "edit_size": EDIT_SIZE,
           "source": src_keyed.name, "fills": {}, "props": list(props), "prop_sides": dict(SIDES)}
    if a.only:                            # redo some fills, keep the others from fills.json
        only = [x.strip() for x in a.only.split(",") if x.strip()]
        old = json.loads((out / "fills.json").read_text(encoding="utf-8")) if (out / "fills.json").is_file() else {}
        doc["fills"] = {k: v for k, v in old.get("fills", {}).items() if k not in only}
        jobs = [j for j in jobs if j[0] in only]
    kept = doc["fills"].get("head_base")
    # the kept base head goes on before the first head fill, as in a full run: the whole-canvas
    # fills are edits of the concept as drawn, gated against it
    pending = (load(out / "head_base.png"), kept["box"]) if kept and kept.get("pass") and \
        (out / "head_base.png").is_file() else None

    def rebase(S, placed, box):
        S = blend_base(S, placed, box)
        save(S, src_keyed)
        return S, S[..., 3] > 127, S[..., :3] * (S[..., 3:4] / 255) + key * (1 - S[..., 3:4] / 255)

    def head_now():
        """The head box, found once the props' own fills exist: a pole above the head would
        otherwise widen the box to the whole upper body."""
        m = A.copy()
        for k in props:
            pf = out / f"prop_{k}.png"
            if pf.is_file() and doc["fills"].get(f"prop_{k}", {}).get("pass"):
                m &= ~(load(pf)[..., 3] > 127)
        b = head_box(m, W, H)
        doc["head_box"] = b
        nonlocal src_gate
        if src_gate is not None and not src_gate["pass"]:
            src_gate = fsm.source_check(S, m, a.view)
            if not src_gate["pass"]:
                refuse(src_gate)
        sq_src, _ = pad_square(S[..., :3] * (S[..., 3:4] / 255) + key * (1 - S[..., 3:4] / 255), b, key)
        sq_src.save(out / "head_crop" / "source.png")
        return b
    hb = None
    for name, box, prompt in jobs:
        if box == "HEAD" and pending:
            S, A, rgb = rebase(S, *pending)
            pending = None
        if box == "HEAD":
            hb = hb or head_now()
            box = hb
        full = HALF_OF.get(name)              # a half state is read against its full state
        if full and not (doc["fills"].get(full, {}).get("pass") and (out / f"{full}.png").is_file()):
            print(json.dumps({"fill": name, "skipped": f"no {full} fill that passed"}), flush=True)
            continue
        src_rgb = rgb
        if name == "face_blank" and doc["fills"].get("bald", {}).get("pass") and (out / "bald.png").is_file():
            B = load(out / "bald.png")    # hair, eyes, brows and mouth in one edit redraws the head: edit the bald fill
            src_rgb = B[..., :3] * (B[..., 3:4] / 255) + key * (1 - B[..., 3:4] / 255)
            prompt = PROMPTS["face_blank_bald"]
        sq, square = pad_square(src_rgb, box, key)
        inbox = np.zeros_like(A)
        inbox[max(box[1], 0):box[3], max(box[0], 0):box[2]] = True
        rec = None
        for seed in seeds:
            raw, job = submit_fill(name, sq, prompt + (KEEP_PROP if name.startswith("prop_") else KEEP), seed,
                                   base, a, out)
            keyed = key_rgba(raw, out / "raw" / f"{name}_s{seed}_keyed.png", key)
            ks = load(keyed)
            placed = place(ks, square, W, H)
            ign = None
            if (name == "noarms" or name.startswith("noprop_")) and props:
                import scipy.ndimage as ndi_
                ign = np.zeros_like(A)
                for k in (props if name == "noarms" else [name[len("noprop_"):]]):
                    pf, nf = out / f"prop_{k}.png", out / f"noprop_{k}.png"
                    if pf.is_file() and doc["fills"].get(f"prop_{k}", {}).get("pass"):
                        ign |= load(pf)[..., 3] > 127
                    elif name == "noarms" and nf.is_file() and doc["fills"].get(f"noprop_{k}", {}).get("pass"):
                        nfa = load(nf)             # its own fill failed: where its removal changed the picture
                        ign |= A & ((np.abs(nfa[..., :3] - S[..., :3]).max(-1) > 40) | (nfa[..., 3] <= 127))
                pm, ign = ign, ndi_.binary_dilation(ign, iterations=8)
            gs = fill_gates(name, placed, S, A, box, ign)
            if name == "head_base":       # a restyle, not an edit: its alignment is reported only
                gs = [g for g in gs if g["name"] != "fill.changed"]
                for g in gs:
                    if g["name"] == "fill.aligned":
                        g["pass"], g["note"] = True, "report only: the base is the restyle the head fills edit"
            if name.startswith("noprop_"):
                gs.append(removed_gate(placed, S, A, pm))
            if name == "face_blank":      # the eyes and mouth gone: read where their fills changed the head
                feat = np.zeros_like(A)
                for k in SWAP_FULL:
                    if doc["fills"].get(k, {}).get("pass") and (out / f"{k}.png").is_file():
                        fk = load(out / f"{k}.png")
                        feat |= (np.abs(fk[..., :3] - S[..., :3]).max(-1) > 40) & A & inbox & (fk[..., 3] > 127)
                gs.append(fsm.blank_gate(placed, S, A, feat))
            usable = None
            if full:                      # a state between the two, or the swap stays two-state
                bg, usable = fsm.between(placed, load(out / f"{full}.png"), S, A & inbox, HALF_CHANGED_MIN,
                                         HALF_BETWEEN_MIN, max(2, int(round(0.012 * (box[2] - box[0])))))
                gs += bg
            passed = all(g["pass"] for g in gs)
            rec = {"png": f"{name}.png", "raw": f"raw/{name}_s{seed}.png", "seed": seed, "box": box,
                   "pass": passed, "gates": gs, "record": fill_verdict(job, passed)}
            if full:
                rec["optional"], rec["usable"] = True, bool(passed and usable)
            print(json.dumps({"fill": name, "seed": seed, "pass": rec["pass"],
                              **({"usable": rec["usable"]} if full else {}),
                              "gates": {g["name"]: g["value"] for g in gs}}), flush=True)
            if rec["pass"] and rec.get("usable", True):
                break
        save(placed, out / f"{name}.png")
        if box == hb:
            save(ks, out / "head_crop" / f"{name}.png")
        doc["fills"][name] = rec
        if rec["pass"] and name == "head_base":         # the source takes the base head: every later fill and the split
            S, A, rgb = rebase(S, placed, box)
            sq_src, _ = pad_square(rgb, box, key)
            sq_src.save(out / "head_crop" / "source.png")
    if pending:                           # no head fill redone: the split still cuts the base head
        S, A, rgb = rebase(S, *pending)
    # a half state is optional: one that failed or reads as no state between the two leaves a
    # two-state swap, never a failed run
    failed = [n for n, r in doc["fills"].items() if not r.get("pass") and not r.get("optional")]
    two_state = [n for n in HALF_OF if not (doc["fills"].get(n) or {}).get("usable")]
    (out / "fills.json").write_text(json.dumps(doc, indent=1), encoding="utf-8")
    rep = {"schema": "gate/1", "tool": "layer_split", "pass": not failed,
           "gates": ([src_gate] if src_gate is not None else []) +
           [dict(g, name=f"{g['name']}.{n}", **({"optional": True} if r.get("optional") else {}))
            for n, r in doc["fills"].items() for g in r.get("gates") or []],
           "notes": [f"{n}: no usable fill, {n.split('_')[0]} swaps between two states" for n in two_state]}
    (out / "fills.gate.json").write_text(json.dumps(rep, indent=1), encoding="utf-8")
    if not a.keep_loaded and cac.queue_empty(base):
        cac.request(base, "/free", {"unload_models": True, "free_memory": True})
    print(json.dumps({"fills": str(out / "fills.json"), "pass": not failed, "failed": failed, "two_state": two_state}))
    return 0 if not failed else 2


# ----------------------------------------------------------------------------------- selftest
def synth(view="front", facing="right", notch=False, strap=False, hood=False, pole=False, face=False):
    """A flat, outlined figure on the canvas plus its four fills, as split() expects them. `face`
    draws a face to move (larger eyes whose lids cut the iris, brows, hair standing off the skull)
    and adds the face_blank, eyes_half and mouth_half fills."""
    np = _np()
    from PIL import Image, ImageDraw
    W, H = 360, 540
    OUT = (20, 20, 25, 255)

    def figure(arms=True, hair=True, eyes="open", mouth="closed", bite=False, strap=strap, pole=pole, only=False,
               brows=face):
        im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        cx = 180
        s_ = 1 if facing == "right" else -1
        ends = [(cx + s_ * 155, 235), (cx - s_ * 70, 440)]      # through the near hand, across hips and legs
        if only:
            d.line(ends, fill=OUT, width=16)
            d.line(ends, fill=(200, 140, 70, 255), width=10)
            return np.asarray(im).astype(np.float32)
        skin, jacket, shorts, sock = (235, 190, 160, 255), (30, 170, 180, 255), (60, 60, 66, 255), (25, 25, 30, 255)
        if view == "front":
            arm_pts = [((132, 142), (84, 300)), ((228, 142), (276, 300))]
        else:
            s = 1 if facing == "right" else -1
            arm_pts = [((cx, 140), (cx + s * 95, 290)), ((cx, 140), (cx - s * 95, 290))]
        if arms and view == "side":                         # the far arm is behind the body
            p, q = arm_pts[1]
            d.line([p, q], fill=OUT, width=34)
            d.line([p, q], fill=jacket, width=26)
            d.ellipse([q[0] - 16, q[1] - 16, q[0] + 16, q[1] + 16], fill=OUT)
            d.ellipse([q[0] - 12, q[1] - 12, q[0] + 12, q[1] + 12], fill=skin)
        legs = [(152, 140), (208, 220)] if view == "front" else [(cx - 10, cx - 50), (cx + 10, cx + 50)]
        for x_top, x_bot in legs:
            d.line([(x_top, 330), (x_bot, 490)], fill=OUT, width=36)
            d.line([(x_top, 330), (x_bot, 490)], fill=sock, width=28)
            d.ellipse([x_bot - 26, 482, x_bot + 26, 512], fill=OUT)
            d.ellipse([x_bot - 22, 486, x_bot + 22, 508], fill=(240, 240, 240, 255))
        tw = 64 if view == "front" else 44
        d.rounded_rectangle([cx - tw - 4, 116, cx + tw + 4, 344], 22, fill=OUT)
        d.rounded_rectangle([cx - tw, 120, cx + tw, 270], 18, fill=jacket)
        d.rectangle([cx - tw, 270, cx + tw, 340], fill=shorts)
        if bite:                                            # a straight, unoutlined cut at the shoulder
            d.rectangle([cx - tw - 4, 116, cx - tw + 22, 170], fill=(0, 0, 0, 0))
            d.rectangle([cx + tw - 22, 116, cx + tw + 4, 170], fill=(0, 0, 0, 0))
        if hood:                                            # a hood down round the neck, wider than the jaw
            d.rounded_rectangle([cx - 74, 92, cx + 74, 160], 30, fill=OUT)
            d.rounded_rectangle([cx - 70, 96, cx + 70, 156], 26, fill=jacket)
        d.rectangle([cx - 13, 100, cx + 13, 124], fill=OUT)
        d.rectangle([cx - 9, 100, cx + 9, 124], fill=skin)
        d.ellipse([cx - 52, 10, cx + 52, 112], fill=OUT)
        d.ellipse([cx - 48, 14, cx + 48, 108], fill=skin)
        if hair and face:                                   # tufts standing off the skull, behind it
            for sx in ((-1, 1) if view == "front" else (-(1 if facing == "right" else -1),)):
                d.ellipse([cx + sx * 58 - 16, 2, cx + sx * 58 + 16, 70], fill=OUT)
                d.ellipse([cx + sx * 58 - 12, 6, cx + sx * 58 + 12, 66], fill=(130, 80, 40, 255))
            d.ellipse([cx - 52, 10, cx + 52, 112], fill=OUT)
            d.ellipse([cx - 48, 14, cx + 48, 108], fill=skin)
        if hair:
            d.chord([cx - 54, 4, cx + 54, 84], 180, 360, fill=OUT)
            d.chord([cx - 50, 8, cx + 50, 80], 180, 360, fill=(130, 80, 40, 255))
        ex = [cx - 20, cx + 20] if view == "front" else [cx + (22 if facing == "right" else -22)]
        for x in ex:
            if face:                                        # an almond white, the lid cutting the iris
                if brows:
                    d.line([(x - 10, 38), (x + 10, 38)], fill=(110, 60, 30, 255), width=4)
                if eyes == "open":
                    d.ellipse([x - 12, 57, x + 12, 73], fill=(250, 250, 250, 255))
                    d.ellipse([x - 6, 55, x + 6, 71], fill=(70, 110, 190, 255), outline=OUT, width=1)
                    d.ellipse([x - 2, 61, x + 2, 67], fill=OUT)
                    d.rectangle([x - 14, 52, x + 14, 57], fill=skin)
                    d.line([(x - 13, 57), (x + 13, 57)], fill=OUT, width=2)
                elif eyes == "half":
                    d.ellipse([x - 12, 57, x + 12, 73], fill=(250, 250, 250, 255))
                    d.ellipse([x - 6, 55, x + 6, 71], fill=(70, 110, 190, 255), outline=OUT, width=1)
                    d.ellipse([x - 2, 61, x + 2, 67], fill=OUT)
                    d.rectangle([x - 14, 52, x + 14, 64], fill=skin)
                    d.line([(x - 13, 65), (x + 13, 65)], fill=OUT, width=2)
                elif eyes == "closed":
                    d.line([(x - 12, 69), (x + 12, 69)], fill=OUT, width=3)
            elif eyes == "open":
                d.ellipse([x - 8, 56, x + 8, 72], fill=(250, 250, 250, 255), outline=OUT, width=2)
                d.ellipse([x - 4, 59, x + 4, 69], fill=(90, 50, 20, 255))
            else:
                d.line([(x - 9, 66), (x + 9, 66)], fill=OUT, width=3)
        mx = cx if view == "front" else cx + (24 if facing == "right" else -24)
        if mouth == "closed":
            d.line([(mx - 10, 90), (mx + 10, 90)], fill=OUT, width=3)
        elif mouth == "half":
            d.ellipse([mx - 8, 87, mx + 8, 94], fill=(120, 20, 30, 255), outline=OUT, width=2)
        elif mouth == "open":
            d.ellipse([mx - 9, 84, mx + 9, 98], fill=(120, 20, 30, 255), outline=OUT, width=2)
        if pole:                                            # a held pole, the near hand drawn over it
            d.line(ends, fill=OUT, width=16)
            d.line(ends, fill=(200, 140, 70, 255), width=10)
        if arms:
            for i, (p, q) in enumerate(arm_pts):
                if view == "side" and i == 1:
                    continue
                d.line([p, q], fill=OUT, width=34)
                d.line([p, q], fill=jacket, width=26)
                d.ellipse([p[0] - 17, p[1] - 17, p[0] + 17, p[1] + 17], fill=OUT)
                d.ellipse([p[0] - 13, p[1] - 13, p[0] + 13, p[1] + 13], fill=jacket)
                d.ellipse([q[0] - 16, q[1] - 16, q[0] + 16, q[1] + 16], fill=OUT)
                d.ellipse([q[0] - 12, q[1] - 12, q[0] + 12, q[1] + 12], fill=skin)
        if strap:                                           # a bag strap drawn across arm and chest
            d.line([(cx - 40, 215), (cx + 50, 150)], fill=(50, 50, 55, 255), width=14)
        return np.asarray(im).astype(np.float32)

    src = figure()
    fills = {"noarms": figure(arms=False, bite=notch, pole=False), "bald": figure(hair=False),
             "eyes_closed": figure(eyes="closed"), "mouth_open": figure(mouth="open")}
    if pole:
        fills["noprop_pole"] = figure(pole=False)
        fills["prop_pole"] = figure(only=True)
    if face:
        fills["face_blank"] = figure(hair=False, eyes="none", mouth="none", brows=False)
        fills["eyes_half"], fills["mouth_half"] = figure(eyes="half"), figure(mouth="half")
    return src, fills


def write_case(d, src, fills, view="front", facing="front", props=(), flags=None):
    """A fills folder as cmd_fills leaves it, for split(): the keyed source and each fill, placed."""
    d.mkdir(parents=True, exist_ok=True)
    save(src, d / "src.png")
    doc = {"tool": "layer_split", "view": view, "facing": facing, "canvas": [src.shape[1], src.shape[0]],
           "source": "src.png", "fills": {}, "props": list(props)}
    for k, v in fills.items():
        save(v, d / f"{k}.png")
        doc["fills"][k] = dict({"png": f"{k}.png"}, **((flags or {}).get(k) or {}))
    (d / "fills.json").write_text(json.dumps(doc), encoding="utf-8")
    return d / "src.png", d / "fills.json"


def selftest() -> int:
    np = _np()
    checks = {}
    with tempfile.TemporaryDirectory() as td:
        t = Path(td)
        for view, facing in (("front", "front"), ("side", "right"), ("side", "left")):
            src, fills = synth(view, facing)
            d = t / f"{view}_{facing}"
            d.mkdir()
            save(src, d / "src.png")
            doc = {"tool": "layer_split", "view": view, "facing": facing, "canvas": [src.shape[1], src.shape[0]],
                   "fills": {}}
            for k, v in fills.items():
                save(v, d / f"{k}.png")
                doc["fills"][k] = {"png": f"{k}.png"}
            (d / "fills.json").write_text(json.dumps(doc), encoding="utf-8")
            rep = split(d / "src.png", d / "fills.json", d / "out", overlap=10)
            g = {x["name"]: x for x in rep["gates"]}
            failing = [n for n, x in g.items() if not x["pass"]]
            checks[f"{view}_{facing}_gates"] = rep["pass"]
            if failing:
                print(json.dumps({view + "_" + facing: {n: g[n] for n in failing}}, default=str), file=sys.stderr)
            rig = json.loads((d / "out" / "rig2d.json").read_text(encoding="utf-8"))
            sums = [rig_p["bw"][i + 1] + rig_p["bw"][i + 3] for rig_p in rig["parts"] for i in range(0, len(rig_p["bw"]), 4)]
            checks[f"{view}_{facing}_weights"] = bool(sums) and max(abs(s - 1) for s in sums) < 1e-3
            names = set(rig["layers"])
            sides = ("R", "L") if view == "front" else ("near", "far")
            checks[f"{view}_{facing}_names"] = {f"arm_{s}" for s in sides} <= names and "eyes_closed" in names
            if view == "side":
                bones = {b["name"]: b for b in rig["bones"]}
                fwd = 1 if facing == "right" else -1
                checks[f"side_{facing}_near_forward"] = fwd * (bones["hand_near"]["tx"] - bones["hand_far"]["tx"]) > 0
            if view == "front":
                bones = {b["name"]: b for b in rig["bones"]}
                checks["front_right_on_screen_left"] = bones["hand_R"]["tx"] < bones["hand_L"]["tx"]
                man = json.loads((d / "out" / "manifest.json").read_text(encoding="utf-8"))
                checks["manifest_hidden_swaps"] = {x["name"] for x in man["layers"] if x["hidden"]} == {"eyes_closed", "mouth_open"}
                req = ("schema", "width", "height", "bones", "parts", "layers", "swaps", "view")
                checks["rig2d_keys"] = all(k in rig for k in req) and rig["schema"] == "rig2d/1"
                contract_out("selftest.rig2d.json", rig)
                # fills from before the blank face and the half states: two-state swaps, no eye
                # layers, the head painted from the skin round the patches, and a note saying so
                fu = g.get("split.face_under") or {}
                checks["old_fills_still_split"] = bool(
                    [x["labels"] for x in rig["swaps"]] == [["open", "closed"], ["closed", "open"]]
                    and not any(n.startswith(("iris_", "eye_white_", "brow_")) for n in names)
                    and rig.get("face", {}).get("gaze") == [] and rig["face"]["parallax"][0] == {"bone": "face", "k": 1.0}
                    and fu.get("pass") and fu.get("underpaint", {}).get("method") == "skin"
                    and any("no usable face_blank" in n for n in rep["notes"]))
                checks["gates_carry_margin"] = all("margin" in x for n, x in g.items()
                                                   if n in GATE_OPS and x["value"] is not None)
                checks["hair_spring_swings_the_fringe"] = hair_hangs(rig, "hair_front", 180.0, 44.0)
        # a kept head_base: split takes the fills' source_keyed.png (the base head), never the concept
        d = t / "front_front"
        doc = json.loads((d / "fills.json").read_text(encoding="utf-8"))
        hsrc = load(d / "src.png")
        ys, xs = np.nonzero(hsrc[..., 3] > 127)
        box = [int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.min()) + 20]
        doc["fills"]["head_base"] = {"png": "src.png", "box": box, "pass": True}
        (d / "fills.json").write_text(json.dumps(doc), encoding="utf-8")
        save(hsrc, d / "source_keyed.png")
        same = split(d / "src.png", d / "fills.json", d / "out_base", overlap=10)["pass"]
        based = hsrc.copy()
        based[box[1]:box[3], box[0]:box[2], :3] = 255 - based[box[1]:box[3], box[0]:box[2], :3]
        save(based, d / "source_keyed.png")
        try:
            split(d / "src.png", d / "fills.json", d / "out_base2", overlap=10)
            refused = False
        except Refused as exc:
            refused = "source_keyed" in str(exc)
        checks["head_base_split_takes_its_source"] = bool(same and refused)
        src, fills = synth("front", notch=True)                 # the straight shoulder cut is caught
        d = t / "notch"
        d.mkdir()
        save(src, d / "src.png")
        doc = {"view": "front", "facing": "front", "canvas": [src.shape[1], src.shape[0]], "fills": {}}
        for k, v in fills.items():
            save(v, d / f"{k}.png")
            doc["fills"][k] = {"png": f"{k}.png"}
        (d / "fills.json").write_text(json.dumps(doc), encoding="utf-8")
        rep = split(d / "src.png", d / "fills.json", d / "out", overlap=10)
        notch = next(x for x in rep["gates"] if x["name"] == "split.shoulder_notch")
        checks["notch_caught"] = not notch["pass"]
        man = json.loads((t / "front_front" / "out" / "manifest.json").read_text(encoding="utf-8"))["layers"]
        lay = {x["name"]: load(t / "front_front" / "out" / x["png"]) for x in man}
        hid = {x["name"]: {"hidden": x["hidden"]} for x in man}
        order = [x["name"] for x in man]
        ok_before = swap_visible(lay, order, hid)["worst"] >= SWAP_VISIBLE_MIN
        ys, xs = np.nonzero(lay["mouth_open"][..., 3] > 127)          # the torso drawn over the mouth
        lay["torso"][ys, xs] = lay["head"][ys, xs]
        lay["torso"][ys, xs, 3] = 255
        rp = next(p for p in json.loads((t / "front_front" / "out" / "rig2d.json").read_text(encoding="utf-8"))["parts"]
                  if p["name"] == "torso")
        v, tri = np.array(rp["verts"]).reshape(-1, 2), np.array(rp["indices"]).reshape(-1, 3)
        al = load(t / "front_front" / "out" / "torso.png")[..., 3] > 8
        checks["mesh_gap_caught"] = bool(not (al & ~tri_cover(v, tri, al.shape)).any() and
                                         (al & ~tri_cover(v, tri[np.arange(len(tri)) % 3 != 0], al.shape)).any())
        checks["swap_hidden_caught"] = bool(ok_before and swap_visible(lay, order, hid)["worst"] < SWAP_VISIBLE_MIN)
        src, fills = synth("side", "right", strap=True)         # a strap across the near arm
        d = t / "strap"
        d.mkdir()
        save(src, d / "src.png")
        doc = {"view": "side", "facing": "right", "canvas": [src.shape[1], src.shape[0]], "fills": {}}
        for k, v in fills.items():
            save(v, d / f"{k}.png")
            doc["fills"][k] = {"png": f"{k}.png"}
        (d / "fills.json").write_text(json.dumps(doc), encoding="utf-8")
        rep = split(d / "src.png", d / "fills.json", d / "out", overlap=10)
        arm = load(d / "out" / "arm_near.png")
        on = arm[..., 3] > 127
        strap_left = (on & (np.abs(arm[..., :3] - np.array([50, 50, 55])).max(-1) < 12)).sum()
        sf = next(x for x in rep["gates"] if x["name"] == "split.sleeve_fill")
        checks["strap_off_the_sleeve"] = bool(rep["pass"] and strap_left < 20 and sf["value"] > 0)
        src, fills = synth("front", hood=True)                  # a hood flaring under the chin
        d = t / "hood"
        d.mkdir()
        save(src, d / "src.png")
        doc = {"view": "front", "facing": "front", "canvas": [src.shape[1], src.shape[0]], "fills": {}}
        for k, v in fills.items():
            save(v, d / f"{k}.png")
            doc["fills"][k] = {"png": f"{k}.png"}
        (d / "fills.json").write_text(json.dumps(doc), encoding="utf-8")
        rep = split(d / "src.png", d / "fills.json", d / "out", overlap=10)
        hp = next(x for x in rep["gates"] if x["name"] == "split.head_pivot")
        rig = json.loads((d / "out" / "rig2d.json").read_text(encoding="utf-8"))
        lay = {n: load(d / "out" / f"{n}.png") for n in rig["layers"]}
        Ls = rig["landmarks"]
        A_ = src[..., 3] > 127
        dk, _, w_ = outline_style(src, A_)
        pv = neck_pivot(src, A_, lay["eyes_open"][..., 3] > 8, lay["mouth_closed"][..., 3] > 8, Ls, dk, w_)
        old = {k: v.copy() for k, v in lay.items()}               # the 0.42.1 cut: pivot on the cut row,
        ys, xs = np.nonzero(pv["region"]) if pv else (np.array([], int), np.array([], int))
        old["torso"][ys, xs] = src[ys, xs]                        # the chin left on the torso
        old_g = head_pivot_gate(old, Ls["y_neck"] + 8, pv, Ls["y_armpit"])
        src, fills = synth("side", "right", pole=True)          # a pole held across the body
        res = {}
        for tag, props in (("pole", ["pole"]), ("pole_baked", [])):
            d = t / tag
            d.mkdir()
            save(src, d / "src.png")
            fl = dict(fills) if props else {k: v for k, v in fills.items() if not k.startswith(("noprop_", "prop_"))}
            doc = {"view": "side", "facing": "right", "canvas": [src.shape[1], src.shape[0]], "fills": {}, "props": props}
            for k, v in fl.items():
                save(v, d / f"{k}.png")
                doc["fills"][k] = {"png": f"{k}.png"}
            (d / "fills.json").write_text(json.dumps(doc), encoding="utf-8")
            res[tag] = split(d / "src.png", d / "fills.json", d / "out", overlap=10)
        g = {x["name"]: x for x in res["pole"]["gates"]}
        rig = json.loads((t / "pole" / "out" / "rig2d.json").read_text(encoding="utf-8"))
        pp = next((p for p in rig["parts"] if p["name"].startswith("prop_pole")), None)
        # the same picture through the 0.42.1 route: the pole stays in the body layers
        man = json.loads((t / "pole_baked" / "out" / "manifest.json").read_text(encoding="utf-8"))["layers"]
        lay = {x["name"]: load(t / "pole_baked" / "out" / x["png"]) for x in man}
        _, Pb = body_without_props(src, src[..., 3] > 127, {"pole": fills["noprop_pole"]}, {"pole": fills["prop_pole"]})
        old_g = prop_gate(lay, [x["name"] for x in man], {x["name"]: {"hidden": x["hidden"]} for x in man}, Pb,
                          src)
        checks["prop_layer"] = bool(res["pole"]["pass"] and g["split.prop_layer"]["pass"] and pp is not None
                                    and pp["name"] == "prop_pole_near" and pp["bones"] in (["hand_near"], ["forearm_near"])
                                    and not old_g["pass"])
        checks["hood_head_pivot"] = bool(hp["pass"] and hp["value"] is not None and rep["pass"] and not old_g["pass"])
    selftest_face(checks)
    selftest_fills(checks)
    keep = dict(SIDES)
    try:
        pr = parse_props("pole=a long pole; shield@far=a round shield")
        checks["props_side"] = pr == {"pole": "a long pole", "shield": "a round shield"} and SIDES.get("shield") == "far"
        try:
            parse_props("shield@back=a shield")
            checks["props_side"] = False
        except ValueError:
            pass
        checks["props_side"] &= parse_props("board@feet=a skateboard") == {"board": "a skateboard"} and \
            SIDES.get("board") == "feet" and parse_props("bag@body=a bag") == {"bag": "a bag"} and SIDES.get("bag") == "body"
    finally:
        SIDES.clear()
        SIDES.update(keep)
    # a fill's job record: the client's partial record kept, its temporary paths cut to names, the
    # seed, the prompt's hash and the model files added; no prompt text, no temporary folder
    with tempfile.TemporaryDirectory() as td:
        o = Path(td)
        (o / "raw").mkdir()
        raw = o / "raw" / "noarms_s1.png"
        raw.write_bytes(b"placed fill bytes")
        wsha, isha = "ab" * 32, "cd" * 32
        client = {"prompt_id": "job-17", "workflow_sha256": wsha, "overrides": {},
                  "record": {"tool": {"skill": "comfyui-asset-generation", "script": "comfy_asset_client.py"},
                             "params": {"workflow_sha256": wsha, "workflow_name": "graph.json", "overrides": {},
                                        "server_label": None},
                             "inputs": [{"path": "/tmp/job/layer_split_noarms_0a1b.png", "sha256": isha}],
                             "files": [{"path": "/tmp/job/o/layer_split_00001_.png", "sha256": "ef" * 32,
                                        "bytes": 17}], "verdict": "green"}}
        fr = fill_record(json.dumps(client, indent=2), raw, o, 1, "Remove both arms.")
        text = json.dumps(fr)
        checks["fill_record"] = (fr["params"]["workflow_sha256"] == wsha and fr["params"]["seed"] == 1
                                 and fr["params"]["models"] == MODELS and fr["params"]["prompt_id"] == "job-17"
                                 and fr["params"]["prompt_sha256"] == hashlib.sha256(b"Remove both arms.").hexdigest()
                                 and fr["inputs"] == [{"path": "layer_split_noarms_0a1b.png", "sha256": isha}]
                                 and fr["files"] == [{"path": "raw/noarms_s1.png", "bytes": 17,
                                                      "sha256": hashlib.sha256(b"placed fill bytes").hexdigest()}]
                                 and fr["verdict"] == "green" and "/tmp/job" not in text and "Remove both" not in text)
        bad = fill_record("comfy_asset_client: no JSON", raw, o, 2, "p")
        checks["fill_verdict"] = (fill_verdict(fr, False)["verdict"] == "failed"
                                  and fill_verdict(fr, True)["verdict"] == "green" and fr["verdict"] == "green")
        checks["fill_record_unreadable"] = (bad["client_output"] == "unreadable" and bad["params"]["seed"] == 2
                                            and "workflow_sha256" not in bad["params"] and bad["files"][0]["bytes"] == 17)
    try:
        tpl = json.loads(TEMPLATE.read_text(encoding="utf-8"))
        checks["template_matches"] = set(tpl) == {"client_id", "prompt"} and tpl["prompt"] == graph(*TEMPLATE_ARGS)
    except (OSError, json.JSONDecodeError):
        checks["template_matches"] = False
    g = graph("a.png", "p", seed=5)
    links = [v for n in g.values() for v in n["inputs"].values() if isinstance(v, list)]
    checks["graph"] = all(v[0] in g for v in links) and g["13"]["inputs"]["pixels"] == ["7", 0] and \
        g["14"]["inputs"]["steps"] == 4 and g["14"]["inputs"]["seed"] == 5
    im, sq = pad_square(np.zeros((300, 200, 3), np.float32), [0, 0, 200, 300], np.array([255, 0, 255.0]), size=64)
    checks["square_pad"] = im.size == (64, 64) and sq == (-50, 0, 300)
    # a round shield half behind a body, a pole across it: what shows is completed by its mirror
    yy, xx = np.mgrid[:240, :240]
    disc = (xx - 100) ** 2 + (yy - 120) ** 2 <= 70 ** 2
    body = (xx > 130) & (yy > 20) & (yy < 230)
    pole = np.abs((xx - 40) - (yy - 30)) < 9
    S = np.zeros((240, 240, 4), np.float32)
    S[disc] = (40, 50, 90, 255)
    S[disc & (np.hypot(xx - 100, yy - 120) > 60)] = (240, 200, 20, 255)          # the rim
    S[disc & (np.abs(yy - 120) < 6)] = (120, 70, 30, 255)                        # a level strap
    S[body] = (60, 120, 200, 255)
    S[pole & (yy < 230)] = (230, 170, 100, 255)
    A_ = S[..., 3] > 127
    vis = disc & ~body & ~(pole & (yy < 230))
    gaps0 = float(prop_gaps(vis, A_).sum() / vis.sum())
    full, iso, info = complete_prop(vis, S, A_)
    lay = vis | full
    rim_hidden = disc & body & (np.hypot(xx - 100, yy - 120) > 62)
    checks["round_prop_completed"] = gaps0 > PROP_GAP_MAX and info["method"] == "mirror" and \
        float(prop_gaps(lay, A_).sum()) / lay.sum() <= PROP_GAP_MAX and (full & disc).sum() >= 0.97 * disc.sum() \
        and float(np.abs(iso[rim_hidden][:, :3] - (240, 200, 20)).max(-1).mean()) < 30
    # a prop's own fill that kept the character fails fill.alone
    fa = {g["name"]: g["pass"] for g in fill_gates("prop_x", S.copy(), S, A_, [0, 0, 240, 240])}
    checks["prop_fill_alone"] = fa["fill.alone"] is False
    # a board under both feet: on its own bone with the feet as contacts, never on a hand
    fl = np.zeros((240, 240, 4), np.float32)
    feet = {"foot_near": fl.copy(), "foot_far": fl.copy()}
    feet["foot_near"][180:200, 150:190] = 255
    feet["foot_far"][180:200, 50:90] = 255
    bd = fl.copy()
    bd[200:210, 30:210] = 255
    lays = dict(feet, prop_board=bd)
    Pb = {"board": {"layer": "prop_board", "contacts": ["foot_near", "foot_far"]}}
    good = prop_contact_gate(lays, {"prop_board": {"bones": [STOOD_BONE]}}, Pb)
    bad = prop_contact_gate(lays, {"prop_board": {"bones": ["hand_near"]}}, {"board": {"layer": "prop_board"}})
    checks["stood_prop_contact"] = good["pass"] and not bad["pass"]
    # the deck under each sole: the near foot is drawn over the board, the board over the far
    # foot; both shoes hide the deck's top 5 px. The near notch joins the board, the far one is
    # prop_board_under just below the far foot, and the rest pose recomposites unchanged
    S = np.zeros((240, 240, 4), np.float32)
    deck = (yy >= 200) & (yy < 212) & (xx >= 30) & (xx < 210)
    S[deck] = (200, 150, 90, 255)
    S[deck & (yy < 203)] = (20, 20, 25, 255)                                   # the grip top
    shoe = {"foot_near": (yy >= 170) & (yy < 205) & (xx >= 150) & (xx < 190),
            "foot_far": (yy >= 170) & (yy < 205) & (xx >= 50) & (xx < 90)}
    S[shoe["foot_far"]] = (240, 120, 30, 255)
    S[shoe["foot_near"]] = (250, 130, 40, 255)
    vis = deck & ~shoe["foot_near"] & ~shoe["foot_far"]
    pt = {f: {"mask": m, "img": S.copy()} for f, m in shoe.items()}
    Pd = {"board": {"vis": vis, "full": vis, "iso": np.zeros_like(S)}}
    _, d0, _ = deck_notches(vis, shoe)
    od = place_props(Pd, pt, ["foot_near", "foot_far"], {}, S, S[..., 3] > 127, "side", None, {"board": "feet"})
    bm, um = pt["prop_board"]["mask"], pt.get("prop_board_under", {}).get("mask")
    stack = over([np.where(pt[n]["mask"][..., None], pt[n]["img"], 0) for n in reversed(od)])
    checks["deck_completed"] = bool(d0 == 5 and um is not None and od.index("prop_board_under") == od.index("foot_far") + 1
                                    and od.index("foot_near") < od.index("prop_board") < od.index("foot_far")
                                    and Pd["board"]["completion"]["deck_notch_px"] == [5, 0]
                                    and bm[200, 150:190].all() and um[200, 50:90].all() and not um[:, 90:].any()
                                    and float(np.abs(pt["prop_board"]["img"][200, 160, :3] - (20, 20, 25)).max()) < 1
                                    and float(np.abs(stack - S).max()) < 1)
    # the head base: the box takes the redraw inside, the source at its edge, a ramp between
    S = np.zeros((240, 240, 4), np.float32)
    S[20:220, 20:220] = (200, 150, 120, 255)
    Pb_ = S.copy()
    Pb_[..., :3] = (100, 50, 20)
    Pb_[20:24, 20:220, 3] = 0                                   # the redraw's outline a few px lower
    Bb = blend_base(S, Pb_, [40, 40, 200, 200])
    checks["head_base_blend"] = bool(np.allclose(Bb[120, 120, :3], (100, 50, 20))
                                     and np.allclose(Bb[30, 120], S[30, 120]) and np.allclose(Bb[40, 120], S[40, 120], atol=8)
                                     and 100 < Bb[45, 120, 0] < 200 and (Bb[20:24, 20:220, 3] == 255).all())
    # a bag worn at the hip beside the hand: on hips (not the hand it touches), in front of the torso
    S = np.zeros((240, 240, 4), np.float32)
    torso_m = (xx >= 80) & (xx < 160) & (yy >= 40) & (yy < 200)
    bag_m = (xx >= 60) & (xx < 100) & (yy >= 140) & (yy < 180)
    hand_m = (xx >= 40) & (xx < 62) & (yy >= 150) & (yy < 175)
    S[torso_m] = (30, 170, 180, 255)
    S[hand_m] = (235, 190, 160, 255)
    S[bag_m] = (25, 25, 30, 255)
    pt = {"torso": {"mask": torso_m, "img": S.copy()}, "hand_R": {"mask": hand_m & ~bag_m, "img": S.copy()}}
    geo = {"R": {"hand": hand_m, "arm": np.zeros_like(hand_m), "W": (50, 150)}}
    Pg = {"bag": {"vis": bag_m, "full": bag_m, "iso": np.zeros_like(S)}}
    ob = place_props(Pg, pt, ["hand_R", "torso"], geo, S, S[..., 3] > 127, "front", None, {"bag": "body"})
    checks["worn_prop_on_hips"] = bool(Pg["bag"]["layer"] == "prop_bag" and pt["prop_bag"]["bones"] == ["hips"]
                                       and ob.index("prop_bag") < ob.index("torso"))
    # the wrist sits mid cross-section, not on the axis: an arm 20 wide across s in [0, 20), its
    # narrowest at t 70 (8 wide, s in [12, 20)); the joint lands at t 70, s 16, never on the outline
    tg, sg = np.meshgrid(np.arange(100.0), np.arange(20.0), indexing="ij")
    keep = ~((np.abs(tg - 70) < 3) & (sg < 12))
    tW, sW = wrist_at(tg[keep], sg[keep], 100.0)
    checks["wrist_mid_cross_section"] = bool(abs(tW - 70) < 2.5 and abs(sW - 16) < 1.0)
    ok = all(checks.values())
    print(json.dumps({"checks": checks, "pass": ok}))
    return 0 if ok else 2


def hair_hangs(rig, layer, cx, half):
    """The spring bone of a hair layer swings its tips, not its crown: the bone points down, the
    vertices in the layer's top quarter weigh < 0.25 on it on average, those in its bottom quarter
    near the middle > 0.75, and a lock at the skull's edge (front hair) none."""
    np = _np()
    part = next((x for x in rig["parts"] if x["name"] == layer), None)
    if part is None or len(part["bones"]) != 2:
        return False
    b = next(x for x in rig["bones"] if x["name"] == part["bones"][1])
    v, bw = np.array(part["verts"]).reshape(-1, 2), np.array(part["bw"]).reshape(-1, 4)
    w = np.where(bw[:, 0] == 1, bw[:, 1], 0) + np.where(bw[:, 2] == 1, bw[:, 3], 0)
    y0, y1 = v[:, 1].min(), v[:, 1].max()
    mid = (np.abs(v[:, 0] - cx) < 0.5 * half) | (layer != "hair_front")
    crown, tips = v[:, 1] <= y0 + 0.25 * (y1 - y0), (v[:, 1] >= y1 - 0.25 * (y1 - y0)) & mid
    locks = np.abs(v[:, 0] - cx) > 0.95 * half
    return bool(b["ty"] > b["hy"] and crown.any() and tips.any() and w[crown].mean() < 0.25 and w[tips].mean() > 0.75
                and (layer != "hair_front" or not locks.any() or w[locks].max() < 0.05))


def selftest_face(checks) -> None:
    """The face in motion on a synthetic front figure: the eye, brow and back hair layers, the
    face block, the three-state swaps, the depth turn, each fallback and each fault case."""
    np = _np()
    with tempfile.TemporaryDirectory() as td:
        t = Path(td)
        src, fills = synth("front", face=True)
        H, W = src.shape[:2]

        def run(tag, fl=fills, flags=None, **kw):
            a, b = write_case(t / tag, src, fl, flags=flags)
            rep = split(a, b, t / tag / "out", overlap=10, **kw)
            return rep, {x["name"]: x for x in rep["gates"]}, \
                json.loads((t / tag / "out" / "rig2d.json").read_text(encoding="utf-8"))
        rep, g, rig = run("face")
        names, face = rig["layers"], rig.get("face") or {}
        at = names.index
        bn = {b["name"]: b for b in rig["bones"]}
        P = {x["name"]: x for x in rig["parts"]}
        want = {"iris_R", "iris_L", "eye_white_R", "eye_white_L", "brow_R", "brow_L", "eyes_half", "mouth_half", "hair_back"}
        checks["face_layers"] = bool(rep["pass"] and want <= set(names) and "face" not in names and not
                                     [n for n in names if n.startswith(("eyes_", "mouth_")) and n not in SWAP_LAYERS])
        checks["face_draw_order"] = want <= set(names) and at("hair_front") < at("eyes_open") < at("eyes_half") < \
            at("eyes_closed") < at("iris_R") < at("eye_white_R") < at("mouth_closed") < at("head") < at("hair_back")
        # the lids: a layer and a bone an eye, under the drawn lid states and over the iris, weighted
        # from the face (the strip's top) to the lid bone (the lash); --eyes swap leaves them out
        lw = np.array(P["lid_R"]["bw"]).reshape(-1, 4)[:, 3] if "lid_R" in P else np.zeros(1)
        checks["lids"] = bool({"lid_R", "lid_L"} <= set(names) and at("eyes_closed") < at("lid_R") < at("iris_R")
                              and P["lid_R"]["bones"] == ["face", "lid_R"] and lw.max() > 0.9 and lw.min() < 0.1
                              and [x["bone"] for x in face.get("lids", [])] == ["lid_R", "lid_L"]
                              and all(x["dy"] >= 2 for x in face["lids"]) and bn["lid_R"]["parent"] == "face")
        rep_s, _, rig_s = run("eyes_swap", eyes_mode="swap")
        checks["lids_off"] = bool(rep_s["pass"] and not [n for n in rig_s["layers"] if n.startswith("lid_")]
                                  and "lids" not in rig_s["face"])
        # a state's layer is what it draws: less plain skin in it than its whole patch held
        ps = g["split.patch_skin"]["per_layer"]
        checks["patch_tight"] = bool(g["split.patch_skin"].get("report_only") and ps["mouth_open"][1] < ps["mouth_open"][0]
                                     and ps["eyes_open"][1] < ps["eyes_open"][0])
        man = json.loads((t / "face" / "out" / "manifest.json").read_text(encoding="utf-8"))
        checks["face_swaps"] = [x["labels"] for x in rig["swaps"]] == [["open", "half", "closed"], ["closed", "half", "open"]] \
            and {x["name"] for x in man["layers"] if x["hidden"]} == set(SWAP_HIDDEN)
        checks["face_key"] = bool(face and face["head_w"] > 0 and face["max_shift"] >= 1
                                  and face["parallax"] == [{"bone": "face", "k": 1.0}, {"bone": "hair", "k": 1.4},
                                                           {"bone": "hair_back", "k": -0.6}]
                                  and [x["bone"] for x in face["gaze"]] == ["pupil_R", "pupil_L"]
                                  and all(x["rx"] >= 1 and x["ry"] >= 0 for x in face["gaze"])
                                  and all(x["bone"] in bn for x in face["parallax"] + face["gaze"])
                                  and bn["pupil_R"]["parent"] == "face" and P["iris_R"]["bones"] == ["pupil_R"]
                                  and P["brow_R"]["bones"] == ["face"] and P["hair_back"]["bones"] == ["head", "hair_back"])
        checks["face_gates"] = all(g[n]["pass"] and "margin" in g[n] for n in ("split.face_under", "split.iris", "split.hair_back")) \
            and g["split.face_under"]["underpaint"]["method"] == "face_blank"
        # every state of a category is the same patch on the same mesh
        checks["swap_states_one_mesh"] = all(P[a_]["verts"] == P[b_]["verts"] and P[a_]["indices"] == P[b_]["indices"]
                                             for a_, b_ in (("eyes_open", "eyes_half"), ("eyes_open", "eyes_closed"),
                                                            ("mouth_closed", "mouth_half"), ("mouth_closed", "mouth_open")))
        head = load(t / "face" / "out" / "head.png")
        eyes_open = load(t / "face" / "out" / "eyes_open.png")
        checks["head_skin_under_the_eyes"] = bool(np.abs(head[64, 160, :3] - (235, 190, 160)).max() < 30
                                                  and np.abs(head[38, 160, :3] - (235, 190, 160)).max() < 30
                                                  and eyes_open[64, 160, 3] < 8)          # the opening is cut out
        checks["hair_hangs"] = hair_hangs(rig, "hair_front", 180.0, 44.0) and hair_hangs(rig, "hair_back", 180.0, 44.0)
        contract_out("selftest_face.rig2d.json", rig)
        # a depth map that passed its gate: the head layer weighted to head_fwd by depth, the skull's
        # edge and the neck still; with it a two-segment fringe (three bones, the two largest weights)
        yy, xx = np.mgrid[:H, :W]
        dome = np.clip(1 - ((xx - 180) ** 2 + (yy - 61) ** 2) / 56.0 ** 2, 0, 1).astype(np.float32)
        dome[src[..., 3] <= 127] = np.nan
        for tag, ok in (("depth_ok", True), ("depth_bad", False)):
            (t / tag).mkdir()
            np.save(t / tag / "depth.npy", dome)
            (t / tag / "depth.gate.json").write_text(json.dumps(
                {"schema": "gate/1", "tool": "depth_map", "pass": ok,
                 "gates": [{"name": "depth.face_forward", "value": 0.3 if ok else 0.05, "limit": ">= 0.15", "pass": ok}]}),
                encoding="utf-8")
        rep, g, rig = run("depth", depth=t / "depth_ok" / "depth.npy", hair_chain=True)
        P = {x["name"]: x for x in rig["parts"]}
        v, bw = np.array(P["head"]["verts"]).reshape(-1, 2), np.array(P["head"]["bw"]).reshape(-1, 4)
        wf = np.where(bw[:, 0] == 1, bw[:, 1], 0) + np.where(bw[:, 2] == 1, bw[:, 3], 0)
        mid = np.hypot(v[:, 0] - 180, v[:, 1] - 70) < 14
        par = (rig.get("face") or {}).get("parallax") or [{}]
        ks = {x.get("bone"): x.get("k") for x in par}
        checks["depth_turn"] = bool(rep["pass"] and P["head"]["bones"] == ["head", "head_fwd"]
                                    and par[0] == {"bone": "head_fwd", "k": 1.0} and 0.5 <= ks["face"] <= 1.0
                                    and ks["face"] <= ks["hair"] <= 1.4 and ks["hair_back"] == -0.6
                                    and wf[mid].mean() > 0.6 and wf[v[:, 1] < 18].max() < 0.2 and wf[v[:, 1] > 116].max() < 0.05
                                    and not any(n.endswith("_fwd") for n in rig["layers"]))
        hf = P["hair_front"]
        hb = np.array(hf["bw"]).reshape(-1, 4)
        checks["hair_chain"] = bool(hf["bones"] == ["head", "hair", "hair_tip"] and hb[:, [0, 2]].max() == 2
                                    and np.abs(hb[:, 1] + hb[:, 3] - 1).max() < 1e-3
                                    and next(b for b in rig["bones"] if b["name"] == "hair_tip")["parent"] == "hair")
        # the fallbacks, none an error: a depth map whose gate failed, a blank face that kept the
        # eyes (the blank is then made from the bald fill), a half state that reads as no state
        # between the two
        rep, g, rig = run("fallback", dict(fills, face_blank=fills["bald"]), {"eyes_half": {"pass": True, "usable": False}},
                          depth=t / "depth_bad" / "depth.npy")
        notes = " | ".join(rep["notes"])
        checks["fallbacks"] = bool(rep["pass"] and "--depth not used" in notes and "depth.face_forward" in notes
                                   and "face_blank still draws" in notes and "eyes_half" in notes
                                   and [x["labels"] for x in rig["swaps"]] == [["open", "closed"], ["closed", "half", "open"]]
                                   and "the bald fill with skin painted over" in notes      # the blank made here
                                   and {"iris_R", "iris_L", "brow_R", "brow_L"} <= set(rig["layers"])
                                   and g["split.iris"]["pass"] and len(rig["face"]["gaze"]) == 2
                                   and rig["face"]["parallax"][0]["bone"] == "face"
                                   and g["split.face_under"]["underpaint"]["method"] == "face_blank")
        checks["depth_refusals"] = depth_field(t / "depth_ok" / "depth.npy", (8, 8))[0] is None and \
            depth_field(t / "face" / "src.png", (H, W))[0] is None and depth_field(None, (H, W)) == (None, None)
        # a side view: one eye, its layers and bone named near; the depth turn on a profile
        ssrc, sfills = synth("side", "right", face=True)
        a, b = write_case(t / "side", ssrc, sfills, "side", "right")
        sdome = np.clip(1 - ((xx - 190) ** 2 + (yy - 61) ** 2) / 56.0 ** 2, 0, 1).astype(np.float32)
        sdome[ssrc[..., 3] <= 127] = np.nan
        np.save(t / "depth_ok" / "depth.npy", sdome)
        rep = split(a, b, t / "side" / "out", overlap=10, depth=t / "depth_ok" / "depth.npy")
        rig = json.loads((t / "side" / "out" / "rig2d.json").read_text(encoding="utf-8"))
        checks["face_side"] = bool(rep["pass"] and {"iris_near", "eye_white_near", "eyes_half", "hair_back"} <= set(rig["layers"])
                                   and [x["bone"] for x in rig["face"]["gaze"]] == ["pupil_near"]
                                   and rig["face"]["parallax"][0]["bone"] == "head_fwd"
                                   and not any(n.endswith(("_R", "_L")) for n in rig["layers"]))
        # the fault cases: each is caught by the gate that names it
        for fault, gate_name in (("underpaint", "split.face_under"), ("iris", "split.iris"), ("hair_margin", "split.hair_back"),
                                 ("pivot", "split.head_pivot"), ("swap", "split.names")):
            rep, g, _ = run(f"fault_{fault}", fault=fault)
            checks[f"fault_{fault}_caught"] = bool(not rep["pass"] and not g[gate_name]["pass"])


def selftest_fills(checks) -> None:
    """cmd_fills offline: the job submission and the server replaced, the edits drawn by synth().
    A source with a covered eye is refused before any job; face_blank is a default fill and its
    first seed, which keeps the eyes, fails fill.blank; a half state that comes back closed leaves
    a two-state swap and a passing run; the fills then split."""
    global submit_fill, client_mod, KEY_UNMIX
    np = _np()
    from PIL import Image
    keep = (submit_fill, client_mod, KEY_UNMIX)
    key = np.array([255.0, 0.0, 255.0])
    src, fills = synth("front", face=True)
    H, W = src.shape[:2]
    flat = lambda a: a[..., :3] * (a[..., 3:4] / 255) + key * (1 - a[..., 3:4] / 255)
    jobs = []

    def fake(name, sq, prompt, seed, base, a, out):
        pic = fills["bald" if (name, seed) == ("face_blank", 1) else "eyes_closed" if name == "eyes_half" else name]
        box = [0, 0, W, H] if name == "noarms" else json.loads(json.dumps(head_box(src[..., 3] > 127, W, H)))
        raw = out / "raw" / f"{name}_s{seed}.png"
        pad_square(flat(pic), box, key)[0].save(raw)
        jobs.append((name, seed))
        return raw, fill_record("{}", raw, out, seed, prompt)

    class Server:
        DEFAULT_CONFIG = None
        load_config = staticmethod(lambda p: {})
        resolve_server = staticmethod(lambda s, c: "http://offline")
        queue_empty = staticmethod(lambda b: True)
        request = staticmethod(lambda *a_, **k_: None)
    import contextlib
    import io
    try:
        submit_fill, client_mod, KEY_UNMIX = fake, (lambda: Server), Path("/nonexistent/key_unmix.py")
        with tempfile.TemporaryDirectory() as td:
            t = Path(td)
            Image.fromarray(flat(src).clip(0, 255).astype(np.uint8)).save(t / "concept.png")
            cov = src.copy()
            cov[50:80, 186:216] = (130, 80, 40, 255)                    # the fringe down over one eye
            Image.fromarray(flat(cov).clip(0, 255).astype(np.uint8)).save(t / "covered.png")
            buf, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(err):
                refused = main(["fills", str(t / "covered.png"), "--view", "front", "--out", str(t / "no")])
                n_refused = len(jobs)
                code = main(["fills", str(t / "concept.png"), "--view", "front", "--out", str(t / "f"), "--seeds", "1,2",
                             "--cubism"])
            sg = json.loads((t / "no" / "source.gate.json").read_text(encoding="utf-8"))["gates"][0]
            checks["fills_source_refused"] = bool(refused == 1 and n_refused == 0 and sg["reason"] == "eyes_covered"
                                                  and "eyes_covered" in err.getvalue() and not (t / "no" / "fills.json").exists())
            doc = json.loads((t / "f" / "fills.json").read_text(encoding="utf-8"))
            fl = doc["fills"]
            rep = json.loads((t / "f" / "fills.gate.json").read_text(encoding="utf-8"))
            gt = {x["name"]: x for x in rep["gates"]}
            last = json.loads(buf.getvalue().strip().splitlines()[-1])
            checks["fills_default_set"] = code == 0 and list(fl) == ["noarms", "bald", "eyes_closed", "mouth_open",
                                                                    "face_blank", "eyes_half", "mouth_half"]
            checks["fills_blank_gate"] = bool(fl["face_blank"]["seed"] == 2 and fl["face_blank"]["pass"]
                                              and ("face_blank", 1) in jobs and gt["fill.blank.face_blank"]["pass"])
            checks["fills_half_optional"] = bool(
                rep["pass"] and last["two_state"] == ["eyes_half"] and fl["eyes_half"]["usable"] is False
                and fl["eyes_half"]["optional"] and fl["mouth_half"]["usable"] is True
                and gt["fill.between.eyes_half"].get("report_only") and gt["fill.between.eyes_half"]["pass"]
                and gt["fill.between.eyes_half"]["would_pass"] is False and gt["fill.between.mouth_half"]["would_pass"]
                and gt["source.face"]["pass"] and [n for n, _ in jobs].count("eyes_half") == 2
                and any("eyes_half" in n for n in rep["notes"]))
            contract_out("selftest_fills.gate.json", rep)
            sp = split(t / "f" / "source_keyed.png", t / "f" / "fills.json", t / "f" / "layers", overlap=10)
            rig = json.loads((t / "f" / "layers" / "rig2d.json").read_text(encoding="utf-8"))
            checks["fills_then_split"] = bool(sp["pass"] and "iris_R" in rig["layers"] and "mouth_half" in rig["layers"]
                                              and "eyes_half" not in rig["layers"])
    finally:
        submit_fill, client_mod, KEY_UNMIX = keep


def contract_out(name: str, doc: dict) -> None:
    """Hand a sample to tools/check-contracts.py when it asks (UNITY_DEV_CONTRACT_OUT)."""
    d = os.environ.get("UNITY_DEV_CONTRACT_OUT")
    if not d:
        return
    p = Path(d) / f"layer_split.{name}"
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
    ap = UsageParser(prog="layer_split.py", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--selftest", action="store_true")
    sub = ap.add_subparsers(dest="cmd", parser_class=UsageParser)
    f = sub.add_parser("fills")
    f.add_argument("concept", type=Path, help="the opaque concept on its flat key field")
    f.add_argument("--view", choices=["front", "side"], required=True)
    f.add_argument("--facing", choices=["right", "left"], default="right", help="side view: where the face points")
    f.add_argument("--out", type=Path, required=True)
    f.add_argument("--seeds", default="1,2,3")
    f.add_argument("--hint", help="one sentence on the clothing under the arms, added to the noarms prompt")
    f.add_argument("--cubism", action="store_true",
                   help="accepted and ignored: the blank face it asked for is a default fill")
    f.add_argument("--no-half", action="store_true",
                   help="skip the optional eyes_half and mouth_half fills: blink and mouth swap between two states")
    f.add_argument("--skip-source-check", action="store_true",
                   help="queue the fills although gate source.face would refuse the concept")
    f.add_argument("--head-base", action="store_true",
                   help="redraw the head crop as it is first and edit the head fills from that (a concept "
                        "whose head the model redraws in its own style: fill.aligned fails on every seed)")
    f.add_argument("--props", help="held props, name=description;...: each becomes the layer prop_<name>, "
                                   "bound to the hand that holds it, the body drawn whole behind it")
    f.add_argument("--server", default=None, help="ComfyUI URL (else COMFYUI_SERVER_URL, .game-assets/local.toml, "
                                                  "the client config)")
    f.add_argument("--wait-idle", type=float, default=900)
    f.add_argument("--timeout", type=float, default=900)
    f.add_argument("--keep-loaded", action="store_true", help="skip the /free after the last fill")
    f.add_argument("--only", help="comma-separated fills to redo; the others are kept from OUT/fills.json")
    s = sub.add_parser("split")
    s.add_argument("keyed", type=Path, help="the keyed source (RGBA) on the fills' canvas")
    s.add_argument("--fills", type=Path, required=True)
    s.add_argument("--out", type=Path, required=True)
    s.add_argument("--overlap", type=int, default=22, help="px a lower layer runs under the one above")
    s.add_argument("--psb", help="also write OUT/NAME.psb with psd_write.py")
    s.add_argument("--far-arm", choices=["shown", "hidden"], default="shown",
                   help="side view: 'hidden' when a person sees the far arm wholly behind the body or a "
                        "shield; it gets bones and no layers, and split.limbs counts it")
    s.add_argument("--depth", type=Path,
                   help="depth_map.py's OUT/depth.npy: the head turns by depth when OUT/depth.gate.json passed, "
                        "by group otherwise")
    s.add_argument("--eyes", choices=["auto", "lid", "swap"], default="auto",
                   help="lid: the upper lash is a layer of its own on a lid bone, lowered over the eye before the "
                        "closed state swaps in; swap: the drawn states only; auto: lid where the lash can be cut")
    s.add_argument("--hair-chain", action="store_true",
                   help="two spring segments on the fringe (hair, hair_tip): hair_front then names three bones")
    a = ap.parse_args(argv)
    if a.selftest:
        return selftest()
    if not a.cmd:
        ap.error("choose fills or split")
    if a.cmd == "fills":
        if not a.concept.is_file():
            ap.error(f"concept not found: {a.concept}")
        try:
            parse_props(a.props)
        except ValueError as e:
            ap.error(str(e))
        try:
            return cmd_fills(a)
        except Refused as e:
            print(f"layer_split.py: refused: {e}", file=sys.stderr)
            return 1
        except (JobFailed, OSError, json.JSONDecodeError) as e:
            print(f"layer_split.py: {e}", file=sys.stderr)
            return 3
    for p in (a.keyed, a.fills) + ((a.depth,) if a.depth else ()):
        if not p.is_file():
            ap.error(f"not found: {p}")
    try:
        rep = split(a.keyed, a.fills, a.out, a.overlap, a.far_arm, depth=a.depth, hair_chain=a.hair_chain,
                    eyes_mode=a.eyes)
    except Refused as e:
        print(f"layer_split.py: refused: {e}", file=sys.stderr)
        return 1
    if a.psb:
        sys.path.insert(0, str(HERE))
        import psd_write
        psd_write.write_manifest(a.out / "manifest.json", a.out / a.psb)
    print(json.dumps({"pass": rep["pass"], "out": str(a.out),
                      "gates": {g["name"]: g["value"] for g in rep["gates"]}, "notes": rep.get("notes") or []}))
    return 0 if rep["pass"] else 2


if __name__ == "__main__":
    sys.exit(main())
