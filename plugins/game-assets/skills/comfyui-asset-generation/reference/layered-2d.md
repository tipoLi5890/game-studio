# Layered 2D characters and scenes

A layered PSB/PSD is the shared format for two routes, both ending in the `unity-dev` plugin
today:

- **Unity 2D Animation** (the default, fully automatic): the PSD Importer, then
  `unity-2d-animation` → `reference/auto-rig-2d.md` puts bones, meshes and weights on it.
- **Live2D Cubism** (optional): the same art as a Cubism-ready PSD that a person rigs in the
  Cubism Editor. See `unity-2d-animation` → `reference/live2d-import.md`.

This skill makes the layers. `codex-visual` → `reference/layered-2d-source.md` draws the picture
they are cut from.

A picture that only has to idle in the pose it was drawn in (a versus screen, a dialogue bust)
is not cut at all: `reference/portrait-2d.md`.

## 1. Which tool splits what

| Input | Tool | Why |
|---|---|---|
| A character | `scripts/layer_split.py`: a geometric cut plus Qwen-Image-Edit-2511 fills | Qwen-Image-Layered splits a figure by figure, background and colour, never by body part. Its own template says the prompt does not control what each layer holds. |
| A scene | `scripts/scene_layers.py`: Qwen-Image-Layered | It splits a scene by depth and fills what each layer hides: the sky behind the skyline, the shops behind the props. |

Both write a PSD/PSB with `scripts/psd_write.py`, which needs no Photoshop.

## 2. A character, end to end

The courier-run runner, drawn twice: once from the front, once from the side facing right.

```bash
S=<skills>/comfyui-asset-generation/scripts
# 1. key the concept (codex-visual); the fills step keys its own edits
python3 <skills>/codex-visual/scripts/key_unmix.py runner_front.png --out keyed/runner_front.png --edge tint
# 2. the fills, one job at a time on an idle queue; the source is checked first (gate source.face)
python3 $S/layer_split.py fills runner_front.png --view front --out front/fills \
  --hint "The jacket is teal with a grey chest stripe and a dark crossbody strap." --keep-loaded
python3 $S/layer_split.py fills runner_side.png --view side --facing right --out side/fills
# 3. optional: a depth map of the keyed source, for a head that turns by depth
python3 $S/depth_map.py run front/fills/source_keyed.png --out front/depth --fills front/fills/fills.json
# 4. the split, the rig file, the PSB for Unity
python3 $S/layer_split.py split front/fills/source_keyed.png --fills front/fills/fills.json \
  --out front/layers --psb Runner2D_front.psb --depth front/depth/depth.npy
# 5. optional: the Cubism-ready PSD
python3 $S/cubism_psd.py front/layers --fills front/fills/fills.json --out front/cubism --name Runner2D_front
```

`split` can take the keyed concept from step 1 or the `source_keyed.png` that `fills` writes.
Both are on the same canvas. After `--head-base` only `source_keyed.png` carries the head the
head fills were edited from; `split` refuses another picture there.

### The fills (Qwen-Image-Edit-2511)

- **Graph:** `templates/qwen_image_edit_2511_fill_api.json`. The Lightning LoRA runs 4 steps at
  cfg 1. Picture 1 is also the latent, so the edit keeps its layout.
- **Square input:** every input is padded to a square with the painted key colour and scaled
  to 1024. A 2:3 input drifts the geometry; a square one stays aligned to the pixel.
- **Always edit the source:** never edit an edit. A second-generation edit drifts: the nose goes
  and the key field degrades. The blank face is one edit (hair, eyes, brows and mouth removed
  together), not the bald head edited again.
- **A head the model redraws** (`--head-base`): some concepts (one the edit model drew itself,
  scaled into a full-body frame) come back from every head edit redrawn in the model's own
  line, so `fill.aligned` fails on every seed though the edit did what it was asked. `--head-base`
  first asks for the head crop redrawn as it is (`head_base`); the source's head box takes that
  redraw, faded in over a border of 6 % of the box, and `source_keyed.png` carries it. Every
  head fill is then an edit of that picture, and `split` cuts from it.

The fills:

| Fill | Input | Used for |
|---|---|---|
| `noarms` | the whole canvas | the torso under the arms (and without the held props) |
| `noprop_<name>` (`--props`) | the whole canvas | the body with that prop removed: the hand empty (a board: the feet in the air, soles drawn; a worn bag: the body under it), what it covered drawn whole. One per prop: an edit asked to remove two removes one |
| `prop_<name>` (`--props`) | the whole canvas | that prop alone and complete, the character removed: its hidden parts. `fill.alone` fails a fill that kept the character (≤ 0.6 of it still covered); a failed one is left out of the other fills' keep zones by what its removal fill changed |
| `head_base` | the head crop (`--head-base`) | the source's head, redrawn as it is; gated by `fill.iou` and `fill.inside`, its `fill.aligned` reported only |
| `bald` | the head crop | the head layer; brows complete under the fringe |
| `eyes_closed` | the head crop | the blink swap |
| `mouth_open` | the head crop | the talk swap; Cubism's mouth inside |
| `face_blank` | the head crop | hair, eyes, brows and mouth removed: the skin painted under the moving features, and what the iris, eye white and brow layers are cut against. It is an edit of the `bald` fill when that passed (the eyes, brows and mouth only: asked for hair and features in one edit the model redraws a head with big hair or a hat), else of the source. `--cubism` is accepted and does nothing more |
| `eyes_half`, `mouth_half` | the head crop (optional; `--no-half` skips them) | the half-closed eyes and the half-open mouth: a third state between each swap's two |

**Gates** (`fills.gate.json`):

- `fill.aligned`: the 75th percentile of |RGB| in the zone that must not change ≤ 12. That zone
  is the head and the lower legs for `noarms`, the chin and collar for the bald and blank heads,
  and the whole head for the eyes and mouth.
- `fill.iou`: the silhouettes agree in that zone, ≥ 0.95.
- `fill.inside`: a head fill stays inside the source silhouette, ≤ 0.03.
- `fill.changed`: the closed-eyes and open-mouth fills change ≥ 1 % of the head box by more
  than 40. This only catches a fill that changed nothing; `split.swap_visible` checks the swap.

- `fill.blank`: of the eye and mouth pixels the source draws (where the `eyes_closed` and
  `mouth_open` fills changed it, more than 40 from the skin round them), the blank face paints
  ≥ 0.9 as skin. An edit asked for a blank face can keep the eyes.
- `fill.changed` and `fill.between` on a half state, both report only: the half state changes
  ≥ 0.003 of the head, and ≥ 0.9 of what it changes lies where its full state changes the
  picture (grown 1.2 % of the head box) with ≥ 0.1 of the full state's change still different
  from it. A fill for which both would hold is `usable`.

A failing fill retries the next of `--seeds`; a half state retries until one is `usable`. The
armless fill usually widens the jacket into the gaps beside the arms. That is expected, because
`split` clips it to the source.

**The half states are optional.** A half state that fails, or comes back as the open or the
closed picture, is left out: `fills` still exits 0, prints it under `two_state`, and that swap
keeps its two states. `fills --only eyes_half --seeds 4,5,6` tries more seeds. In
`fills.gate.json` a half state's gates carry `optional: true`: the report's `pass` reads the
other fills only, so a reader that ands every gate leaves those out.

**The source check** runs before any fill is queued (gate `source.face`, also in
`fills.gate.json`; `face_split.py check KEYED.png --view front` runs it alone, exit 2 on a
failure):

| Reason | The source | Redraw |
|---|---|---|
| `head_small` | the head box's side is under 0.22 of the canvas height | a larger head in the frame |
| `eyes_missing` | no eye white found (two on a front view, one on a side view) | eyes fully open, whites showing |
| `eyes_covered` | one eye found, or one much smaller than the other | the fringe clear of both eyes |

`fills` then exits 1 with the reason and the hint and writes `OUT/source.gate.json`; nothing is
queued. With `--props` a prop above the head is in the silhouette, so a failure there is decided
once the props' own fills give the head box without them. `--skip-source-check` queues the fills
anyway (a character drawn with closed eyes). The drawing rules are in `codex-visual` →
`reference/layered-2d-source.md`.

Each fill in `fills.json` keeps the `record` of the job that made it: the client's partial
ledger record, with `workflow_sha256` of the graph as submitted, `overrides`, `prompt_id`, the
`seed`, `prompt_sha256` of the prompt sent (never its text), the `models` file names, the upload
by name and sha256, `raw/<fill>_s<seed>.png` with its sha256, and the fill's verdict (`green` only
when its gates pass).

### The split

The cut is geometric, never a body-part map. An edit-model part map follows clothing, not limbs:
a sleeve is coloured as the jacket.

- **Landmarks:**
  - **Neck:** the narrowest row of the armless fill in the top 8–30 %.
  - **Crotch:** the row where the two legs merge, followed up from the shins.
  - **Hem:** the row where most of the trunk's width changes colour at once.
  - **Ankle:** each leg's narrowest row near its bottom.
  - **Armpit:** the first row with three runs whose islands are arm sized (1 % of the figure):
    an earring or a lock hanging beside the neck makes three runs too. With no island that
    large, the first such row.
- **Arms:**
  - Below the armpit, each arm is an island of its own. An arm held out level (no island under
    an armpit row) is the part of the silhouette that sticks out of the torso fill, and its
    shoulder sits on that arm's axis.
  - **Shoulder joint:** 27 % of the way from the neck to the crotch, on the armless fill's edge
    (front view). In a side view, it is where the two arms' axes meet.
  - A capsule from the joint to the hand, with a round cap, takes the upper arm over the body.
    Any sleeve left over beside it joins the arm.
  - **Sleeve:** where the arm crosses the body, whatever lies over it there and is not in the
    forearm's palette (a strap, a buckle, a drawstring) or is a thick dark stroke is repainted
    from the sleeve around it. Otherwise the strap is cut out with the arm and swings with it.
    A band of the sleeve's own (an armband or a badge: it spans the arm and stops at the arm's
    edge instead of running on across the body) is kept.
    The side view's far arm is left alone, since it only keeps what shows.
  - **Wrist:** the middle of the narrowest cross-section at 50–80 % of the arm. The elbow is
    halfway. On a bent arm the shoulder-to-hand line passes the wrist at its edge; a joint there
    turns the hand about a point half outside it.
- **Torso:**
  - The armless fill, clipped to the source.
  - Where an arm hides the torso's side, a straight segment bridges the visible edge above to
    the visible edge below.
  - The shoulder is rounded, and an outline in the source's outline colour is drawn where the
    new edge has none.
  - So a raised arm shows a round, outlined shoulder, not a straight cut.
- **Side view:**
  - The far arm keeps only what shows. Under the torso it is swept on to the shoulder, so a
    swing never opens a gap.
  - The layer order puts the far arm and leg last, under everything.
  - The near leg is drawn over the pelvis from its hip joint down (its half of the trunk), so a
    thigh swing carries its shorts leg with it and the pelvis under it shows the rest.
- **Head:**
  - The bald fill is the head, and the hair is what differs from it.
  - The eyes and mouth are the patches their fills changed. Each patch is written twice, once
    from the source and once from the fill, as a swap pair.
  - The torso is drawn over the head, so it is cut back from the eyes and mouth; on a hooded
    figure the neck row sits at mouth height and would otherwise hide the open mouth.
  - **Head pivot:** the bottom of the neck skin under the mouth (the face's skin, followed past
    the jaw line to the collar, at most 1.2 eye-to-mouth distances down), or the chin when no
    neck shows. The chin and neck go to the head layer, with a margin under the torso, so a
    turned head carries its chin. The narrowest row only decides where the torso layer starts:
    under a hood it is at mouth height.
  - **The head layer** is the bald fill inside the source's silhouette (a skull the model draws
    larger than the hair never shows round it), plus what hangs from the head past the neck row
    clear of the trunk: an earring stays on the head. Small holes the hair encloses are hair
    (blond hair on fair skin reads as scalp in patches), and pale hair on fair skin (silver
    over a light forehead) is told from the scalp by hue where it joins hair found by value.
- **The face in motion** (`face_split.py`, shared with the Cubism PSD):
  - **Swap states:** each category is one patch, the union of what its fills change, so every
    state binds on the same mesh: eyes `open`, `half`, `closed`; mouth `closed`, `half`, `open`.
    A half state is there only when its fill is `usable`.
  - **Eyes** (with a blank face that passed `fill.blank`): per eye, the opening (the white and
    the iris the lids leave showing) is cut out of `eyes_open`. `eye_white_<side>` is the white
    drawn whole under the iris. `iris_<side>` is the iris, told from the lash by its thickness, an
    ellipse fitted to its edge against the white, cut at the lid line and completed under the lid
    from its mirror image. It rides on `pupil_<side>`, a child of `face`. The eye patch grows a
    tenth of an eye's width, so every state still hides a moved iris.
  - **Gaze travel** (`face.gaze`): as far as the iris goes each way with 85 % of what shows at
    rest still in the opening, the same left and right, at most 0.3 of the opening's width and
    0.12 of its height, and all of it under the eye patch. Both eyes take the smaller reach of the
    two. An iris a lid cuts looks down only as far as its cut edge stays under that lid (the white
    it uncovers above itself stays within 3 % of the iris), which is often a pixel or two: such
    eyes look sideways freely and up or down very little.
  - **Brows:** `brow_<side>`, what the bald fill draws and the blank face does not, above each
    eye: complete under the fringe, on the `face` bone. A lash's tail past the eye's outer
    corner is no brow, and a brow too faint to cut whole stays on the head layer.
  - **Underpaint:** the head layer is painted skin under the eye, brow and mouth patches, from
    the blank face, or without one from the skin round the patches. The patches cover it at
    rest, so the rest pose is unchanged; a feature that moves uncovers skin, not a second copy of
    itself.
  - **The safe shift** (`face.max_shift`): the largest shift up to 0.06 head widths at which the
    patches, moved left, right, up and down, uncover ≤ 0.02 of the drawn features, stay ≥ 0.995
    on the head layer, and each hides ≤ 0.02 of its own area of what the head layer draws beside
    it (the face's outline, the nose). `reach_px` in the gate lists each direction.
  - **Hair:** the hair standing clear of the bald head is `hair_back`, a layer under the head on
    its own spring bone, run on under the head by the safe shift and 2 px. The rest is
    `hair_front`. A spring bone hangs: its pivot sits 35 % down its layer, the top stays on the
    head and the lower half swings. The locks at the skull's edge stay on the head, so a fringe
    slides over the forehead and never off the skull. `--hair-chain` gives the fringe two
    segments (`hair`, `hair_tip`); the part then names three bones and each vertex keeps its
    two largest weights.
  - **A state carries what it draws, not the skin round it.** The head under the features is
    skin, so each swap state shrinks to the pixels that differ from that head, grown 2 px; an eye
    state stays solid round the opening as far as the iris travels, which it hides there. The
    mesh of a category stays its whole patch. `split.patch_skin` (report only) lists per layer
    the share that is plain skin, before and after.
  - **The lids** (`split --eyes auto`, the default): per eye the upper lash with a strip of the
    head's skin above it is `lid_R` / `lid_L` / `lid_near`, on a lid bone under `face`. Each
    vertex's weight on that bone is its column's share of the opening's height, so the lash comes
    down as a curve, and the strip stretches behind it. `face.lids` gives the travel: 0.55 of the
    opening's height at the half state's `eyeOpen`; below that the drawn `eyes_closed` shows. The
    strip is skin only and stops under a brow or a hair shadow. An eye with no lash above its
    opening, or an opening under 4 px, gets no lid: the eyes then close by their drawn states
    alone and a note says so. `--eyes swap` asks for that; `--eyes lid` is `auto`.
  - **The head turn** (`face.parallax`), by group: `face` 1, `hair` 1.4, `hair_back` -0.6 times
    the safe shift at 30°.
  - **By depth** (`split --depth OUT/depth.npy`, used only when `OUT/depth.gate.json` passed):
    the head layer names `[head, head_fwd]` and each vertex weighs on `head_fwd` by how far
    forward it stands, from the 10th percentile of the face's skin (0) to the eyes and mouth (1),
    fading out over 12 % of the head width inside the skull's edge and down the neck, so the
    outline holds and the nose and cheeks move with the features. `face` and `hair` then carry
    the depth they ride at. A map that failed its gate, is on another canvas or is flat leaves
    the group turn and a note in `split.gate.json`.
  - **A blank face that failed its gates** (it kept the eyes, or the model redrew the head:
    common under a hat or big hair): the blank is made from the `bald` fill instead, skin spread
    over its eyes, mouth and what it draws above each eye, and the iris, eye white and brow
    layers are cut against that. `split.gate.json` carries a note.
  - **Fills from an older run, with no blank face at all:** no iris, eye white or brow layers,
    two-state or three-state swaps as the fills allow, and a note. `fills --only face_blank`
    adds it.
- **Held props** (`fills --props "pole=the long wooden guard pole;shield=the round shield"`):
  - The body is cut from the source with each prop replaced by its `noprop_<name>` fill, so the arms,
    hands and legs behind a pole are whole.
  - Each prop is the layer `prop_<name>_<side>`: its visible pixels from the source, the parts
    the body hides from its `prop_<name>` fill. It is bound rigidly to the hand or forearm whose
    layer it touches most, or to the side named as `name@near|far|R|L`, and goes at the depth
    where the stack recomposites the source best.
  - Run the fills one prop at a time; an edit asked to remove two removes one. A thin prop
    whose removal fill re-poses the arm (no more than 40 px thick) is painted out along its
    track from the pixels around it instead. `fills --only noprop_pole` redoes one fill.
  - **A prop whose `prop_<name>` fill fails is completed from what shows.** The model draws a
    round shield huge and face-on whatever the prompt says. A round prop (its outline against
    the background fits an ellipse) becomes the whole ellipse, each hidden pixel copied from a
    mirror image across the ellipse's axes (a near circle: the picture's upright and level
    lines) that shows at rest and agrees with its own mirror. Any other prop gets only the
    bands other layers cut through it, inpainted. Without this, the pole's track across a
    shield opens as a gap in the attack.
  - **A board** (`--props "board@feet=the skateboard under his feet"`): the layer `prop_board`
    on a bone of its own, `board`, a child of hips, with both feet as its contacts. It goes
    under the near foot and over the far one. `RigDriver2D` plants the feet on it. The deck top
    each sole hides is completed from the clear deck beside it, so a lifted foot leaves no
    notch: under the near foot it joins `prop_board`; under the far foot, which the board is
    drawn over, it is `prop_board_under`, just below that foot on the same bone. The
    `split.prop_whole` report lists `deck_notch_px` (before, after).
  - **A worn prop** (`--props "bag@body=the messenger bag at his hip and its shoulder strap"`):
    the layer `prop_<name>`, rigid on `hips`, never on the hand beside it; its removal fill uses
    a wearing prompt. Name the strap with the bag: asked to keep the strap, the edit tends to
    draw the bag again. Look at `noprop_<name>.png`: when the prop's own fill fails,
    `fill.removed` cannot be measured, and a removal fill that redrew the prop passes its gates.
  - **A far arm behind a shield** (`split --far-arm hidden`, chosen by a person): the far arm
    gets its bones but no layers, so a shield bound to it moves with it and no remnant of the
    shield is cut as an arm.
  - The arm still has to stand clear of the body. A prop held low at the hip pulls the arm
    onto the body; draw it held out in front (`codex-visual` → `reference/layered-2d-source.md`).
- **Overlap:** each lower layer runs `--overlap` px (22 by default) under the one above it at a
  joint.

Layer names are the contract, top to bottom:

| View | Layers |
|---|---|
| front | `hand_R arm_R hand_L arm_L torso hair_front eyes_open eyes_half eyes_closed iris_R iris_L eye_white_R eye_white_L brow_R brow_L mouth_closed mouth_half mouth_open head hair_back pelvis foot_R leg_R foot_L leg_L` |
| side | `hand_near arm_near torso hair_front eyes_open eyes_half eyes_closed iris_near eye_white_near brow_near mouth_closed mouth_half mouth_open head hair_back foot_near leg_near pelvis foot_far leg_far hand_far arm_far` |

- `_R` and `_L` are the character's own right and left, so `_R` is on screen left.
- `_near` is the limb drawn over the body. A side view's near arm is the one whose sleeve runs
  onto the torso (where the picture differs from the armless fill), wherever its hand points;
  when neither does, the one toward the facing direction. Legs: the one toward the facing
  direction.
- Every swap state but `eyes_open` and `mouth_closed` is written hidden.
- The order inside the head is the clipping: `eyes_open` (its opening cut out) over the hidden
  lid states, over the `lid_*` layers, over the iris, over the eye white, over the head. A closed
  or half state is solid over the opening, so it hides the iris.
- `eyes_half`, `mouth_half`, the iris, eye white, lid and brow layers and `hair_back` are there when
  their fills allow (above). No layer is named `face`, and no other layer starts with `eyes_` or
  `mouth_`: a reader takes those as swap states.
- With `--props`, a `prop_<name>_<side>` layer per prop (`prop_<name>` for a board or a worn prop) joins the stack where it recomposites best.
- **A renamed layer loses its rig in Unity.** Never rename one; if you must, run the auto-rig
  again.

`rig2d.json` (`rig2d/1`, `schemas/rig2d-1.json`):

- Image pixels, y down, flat arrays for `JsonUtility`.
- `bones[]`: `{name, parent, hx, hy, tx, ty}`.
- `parts[]`: `{name, bones, verts, indices, bw}`, where `bw` holds `i0, w0, i1, w1` per vertex.
  Two-bone smoothstep weights across each joint.
- `layers`, `view`, `facing`, `sides`, `swaps`, `joints` and `landmarks`.
- `face`: `head_w`, `max_shift`, `parallax` `[{bone, k}]` and `gaze` `[{bone, rx, ry}]`, in pixels
  (`schemas/README.md`). A split with no eye or mouth patch writes none.
- `unity-2d-animation` reads it (`unity-2d-animation` → `reference/auto-rig-2d.md`: `FaceDriver2D` turns the parameters
  into bone shifts and labels).

**Gates** (`split.gate.json`, gate/1):

| Gate | Pass |
|---|---|
| `split.composite_iou` | ≥ 0.99: the shown layers against the source |
| `split.composite_px40` | ≤ 0.005: share of pixels more than 40 off |
| `split.alpha_clean` | ≤ 0.01: semi-transparent pixels 3 px or more inside a layer |
| `split.joint_overlap` | ≥ half of `--overlap` px at every joint |
| `split.names` | the view's full set, unique and non-empty |
| `split.limbs` | two arms and two legs (a hidden far arm counts by its bones) |
| `split.shoulder_notch` | where an arm moves away, a 12 px closing adds ≤ 0.1 % of the silhouette, and ≥ 0.7 of the uncovered edge is outlined |
| `split.mesh_cover` | 0 solid layer pixels left outside every triangle of the layer's mesh. An uncovered edge wedge shows as a background sliver in every pose |
| `split.sleeve_fill` | ≤ 0.25 of an arm's over-body pixels repainted. `composite_px40` leaves the repainted pixels out |
| `split.sleeve_own` | ≤ 0.05 of a sleeve's own band (armband, badge) repainted |
| `split.swap_visible` | ≥ 0.9 of each swap's changed pixels still show in the stack with the swap on. Eyes under hair are exempt |
| `split.head_pivot` | the head bone's pivot ≥ 0.5 eye-to-mouth distances below the mouth and above the armpit, and ≤ 0.05 of the chin and neck skin drawn by the torso |
| `split.face_under` | ≤ 0.02 of the drawn eye, brow and mouth pixels still drawn by the head layer and uncovered when the patches move 0.06 head widths. `max_shift`, `reach_px` and `limited_by` say how far the face may go |
| `split.iris` | ≥ 0.98 of each iris layer's pixels that show at rest lie in its eye's opening, and its eye white draws ≥ 0.99 of that opening |
| `split.hair_back` | the back hair runs under ≥ 0.95 of what the layers above it draw within the safe shift and 2 px of where it shows |
| `split.patch_skin` | report only: the largest share of a swap state's layer that is plain skin, with each layer's share before and after the shrink |
| `split.prop_layer` | `--props`: each prop is a layer bound to one bone; ≤ 0.1 of its pixels still drawn in its colours by the body layers under it, ≤ 0.02 left with nothing behind it |
| `split.prop_whole` | `--props`: ≤ 0.01 of a prop's pixels are a band another layer cut through it and left empty (the prop on both sides within its own thickness, 8-64 px, along a row, column or diagonal; a round prop inside its ellipse) |
| `split.prop_contact` | `--props`: a prop under both soles (≥ 0.3 of each) is on the `board` bone with the feet as contacts, never on a hand or one foot |

Every gate with a numeric limit carries `margin` (gate/1). `notes` in `split.gate.json` lists each
fallback taken: a depth map not used, a blank face not used, a half state left out, a face with
no room to shift.

`pose.png` shows the rest pose and both arms raised 120°. Look at the shoulders: the gates see
notches and missing outline, not every odd shape.

**What stays a person's job on the body:**

- Look at `noarms.png`: an edit that lowered the arms to the sides instead of removing them
  passes the fill gates and fails `split.composite_iou` later. Redo it with another seed and a
  `--hint` that says the arms are bare (`fills --only noarms --seeds 2`).
- A sleeveless top: the arm layer can cover a strip of the shoulder strap, which reads in
  `split.composite_px40`. Repaint the top of `arm_<side>.png` when it shows.

**What stays a person's job on the face:**

- Look at the moving face: blink, gaze to each side, the head turned both ways, the mouth states
  (`codex-visual` → `reference/pre-review.md`). The gates read cover and containment, not charm.
- A lash or a shadow drawn across the iris stays on the lid layer and does not follow the gaze;
  repaint `iris_<side>.png` and `eyes_open.png` when it shows.
- A thick lash with long wings breaks into ragged pieces as its lid comes down past half. Look at
  `eyeOpen` 0.6 before shipping; `--eyes swap` gives the drawn half state instead.
- An iris hidden mostly by its lid is completed from its mirror image: check the top of
  `iris_<side>.png` with the eye looking down.
- A half state is the edit model's drawing of one. Open `eyes_half.png` beside the open and the
  closed eyes before shipping a blink that passes through it.
- A depth map is relative and reads line art as relief (`depth.smooth`); compare the depth turn
  with the group turn and keep the one that looks right.

### Draw it for the job

- **Front view:** for a portrait, a dialogue bust or a top-down game.
- **Side view:** for a side-scroller's run. A front view running in place reads weakly.
- **Draw limbs apart:** arms clear of the body below the armpit, legs apart. A held prop needs
  `--props`, and its arm held out clear of the body. A board: both feet flat on the deck in an
  open stance, a gap between the legs down to the deck, the board seen exactly from the side.

## 3. A scene (Qwen-Image-Layered)

```bash
python3 $S/scene_layers.py run street.png --out street --layers 4 --max-size 1024 --seed 5 \
  --names sky,skyline,shops,road,props --prompt "A flat cel-shaded side-scrolling street: ..."
python3 $S/scene_layers.py gate street.png --layers-dir street/raw --out street --names sky,skyline,shops,road,props \
  --scroll sky=0.04,skyline=0.15,shops=0.45,road=1,props=1.35
```

- **Graph:** `templates/qwen_image_layered_api.json`, the official template in API form: 20
  steps, cfg 2.5, euler/simple, shift 1. `LatentCut` drops the composite frame.
  - The prompt describes the whole picture, not the layers.
  - Use the fp8mixed weights: the bf16 file is larger than a 32 GB card.
- **Record:** `run.json` pins the job: `prompt_id`, `workflow_sha256` (the graph as submitted,
  prompt and seed included), `seed`, `prompt_sha256`, the `models` file names, `layers`,
  `max_size` and the client's partial ledger `record`.
- **Order:** layers come back back to front. An empty layer is dropped.
- **Band split:** a layer with a full-width transparent band of at least `--band` rows is cut in
  two. Typically that is sky above and road below. `--names` names the layers after both splits.
- **Ground cut:** the model can return the shopfronts and the road as one layer. A strip with a
  ragged top whose bottom rows are flat (few vertical edges: the median over column blocks, so a
  prop on the road does not count) is cut at the top of that flat band, so the shopfronts and
  the road scroll at their own speeds. `--no-ground-cut` keeps it whole.
- **Props:** the front layer's islands are also written one by one as `props/<name>_<i>.png`,
  each with its box.
  - `scene.json` marks that layer `role: props, tile: false`.
  - Place props as sprites in the level. Never tile or mirror them: a mirrored tile puts a prop
    beside its own copy.
  - The parallax rig in `unity-2d-rendering` → `reference/parallax-layers.md` reads
    `scene.json`. `--scroll` writes each layer's speed there (1 the play line, 0 fixed to the
    camera); the rig refuses a layer without one.

**Gates** (`scene.gate.json`):

| Gate | Pass |
|---|---|
| `scene.recomposite` | ≤ 8 mean \|RGB\| against the source. The model re-renders slightly. |
| `scene.coverage` | ≥ 0.99 |
| `scene.alpha_clean` | ≤ 0.03 interior semi-transparency per layer. A ghost layer fails. |
| `scene.depth_order` | where a back and a front layer overlap, the source matches the front one on ≥ 0.6 of the pixels |
| `scene.ground_split` | no strip left holding a built band over a flat ground band |
| `scene.props_whole` | ≥ 2 props clear of the left and right edges. The parallax rig leaves a prop cut by the frame out of its shuffle, and one prop can only repeat: draw the concept with every prop inside it |

## 4. PSD and PSB without Photoshop

`psd_write.py MANIFEST OUT.psb|.psd` writes 8-bit RGB with transparency, from Adobe's file
format specification:

- PackBits RLE and a merged composite.
- Per layer, `luni` (Unicode names), `lyid` (layer ids) and nested `lsct` groups.
- Hidden layers and groups.

Ids are kept in `ids.json`, keyed by name. A repaint re-exported with the same names keeps every
sprite id, bone and vertex in Unity. A renamed layer gets a new id here (Photoshop would keep
it), so Unity treats it as a new sprite with no rig: run the auto-rig again after a rename.

`psd_write.py read FILE` prints the layer tree from its own reader. The selftest writes both
formats, reads them back and, when `psd-tools` (MIT, optional, a validator only) is installed,
reads them with that too.

- **Unity:** use `.psb`, with the importer in character mode.
- **Cubism:** use `.psd`. Its manual documents PSD, not PSB.

## 5. The Cubism-ready PSD

`cubism_psd.py` follows Live2D's Editor manual:

- **Format:** 8-bit RGB, one part per layer, unique names, no masks or effects, normal blend.
- **Folders** follow the depth order: `Arms`, `Body` (torso and pelvis), `Head`, `Hair back`,
  `Legs`, `Props`; a side view's far limbs are `Arms back` and `Legs back`.
- **The face is the split's own**, not a second cut: the same layers the Unity route binds,
  grouped and named for Cubism. The split needs its eye layers, so the fills need a blank face
  that passed; without them `cubism_psd.py` exits 1.
  - `face_skin`: the split's head layer, skin under the features.
  - Per eye, `eye_white_*`, `iris_*` and `eyelash_*` (the split's `eyes_open` and `lid_*`, one
    per eye: the lids and lashes with the opening cut out).
  - `brow_*`, `mouth_line` (the split's `mouth_closed`).
  - Hidden folders: `Mouth` with `mouth_inside` (the split's `mouth_open`) and `mouth_half`;
    `Lids` with `eyes_half` and `eyes_closed`, the drawn states to deform toward.

**Gates:** composite IoU ≥ 0.99 and ≤ 0.005 of pixels more than 40 off, ≤ 100 layers (the FREE
edition's ArtMesh cap), unique names, read back as version 1, 8 bit, RGB, the mouth folder
hidden, and the face parts present (eye white, iris, eyelash, brow, mouth line, a drawn mouth
inside).

What it cannot do: build the model. The ArtMeshes, deformers and parameters are made by a person
in the Cubism Editor. The Editor and the Cubism SDK come from Live2D (live2d.com), under
Live2D's licences:

- Never vendor or redistribute the SDK.
- Read Live2D's current terms before release, and buy the licence your project needs. The SDK
  is free to release for individuals and small-scale businesses, as Live2D defines them;
  everyone else signs a publication licence.

`unity-2d-animation` → `reference/live2d-import.md` covers the SDK side.

## 6. Housekeeping on a shared GPU

- **One family at a time:** run every fill (front, side) in one family, with `--keep-loaded` on
  all but the last. Call `/free`, then run the depth map or the layered scene. Each is a
  separate family.
- **The queue:** each job waits for an empty queue first, and nothing is queued behind another
  user's job.
