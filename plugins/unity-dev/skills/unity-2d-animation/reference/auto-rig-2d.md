# Auto-rig 2D — a layered PSB to a moving character with no Skinning Editor step

`resources/Editor/AutoRig2D.cs` rigs a PSB from its layer names and positions, or from the rig
file a layer splitter wrote beside it. It writes bones, a mesh and weights for every layer
through the same data providers the Skinning Editor's *Apply* uses. It then builds a Sprite
Library of the face states and a Prefab Variant that carries `resources/RigDriver2D.cs` (idle,
talk, run, attack, a board, springs) and `resources/FaceDriver2D.cs` (head turn, gaze, blink,
lip sync, expressions, driven by parameters in Live2D Cubism's ranges).

The tool replaces the hand rig. It does not replace the person who looks at the result (§7).

A rig file from `portrait_rig.py` (`comfyui-asset-generation` → `reference/portrait-2d.md`) is
read the same way: one `body` layer on `hips`, `chest` and `head`, the eye and mouth patches on
`face`, no limbs. `Idle` and `Talk` and every `FaceDriver2D` parameter but the gaze apply.

## 1. Run it

Copy `AutoRig2D.cs`, `Rig2DLayout.cs`, `PoseRaster2D.cs` and `SpriteLibraryBuilder.cs` into one
Editor folder. Copy `RigDriver2D.cs` and `FaceDriver2D.cs` together into a Runtime assembly that
references `Unity.2D.Animation.Runtime`; neither compiles without the other. The Editor assembly
also references `Unity.2D.Animation.Editor`, `Unity.2D.Psdimporter.Editor`,
`Unity.2D.Sprite.Editor` and that Runtime assembly.

- **In the Editor:** select one or more `.psb` files, then choose *Tools/Unity Dev/2D
  Animation/Auto-Rig Selected PSB*. It asks before it replaces bones it did not write.
- **In batch mode:**

```bash
rm -f Logs/autorig2d.json
python3 <unity-cli>/scripts/unity_run.py raw . --sentinel "AutoRig2D report" -- -batchmode -quit \
  -executeMethod UnityDev.Rig2D.AutoRig2D.RunFromCommandLine \
  -rig2dPsb Assets/Art/Courier/Courier_front.psb,Assets/Art/Courier/Courier_side.psb \
  -rig2dPpu 512 -rig2dReport Logs/autorig2d.json
# optional: -rig2dJson PATH|none   -rig2dView front|side   -rig2dFacing right|left   -rig2dOverwrite
#           -rig2dNormals PATH[,PATH]   a normal map per PSB, for 2D lights (§5)
```

Exit codes, the method's own (`exit=` on the runner's last line; `unity run` would turn every
non-zero one into a 6): 0 rigged; 2 a gate failed, or a hand rig was left alone; 1 usage error;
3 harness error. Read the verdict from the report file, written fresh by this run.

The report has one row per PSB:
- `source`: `rig.json` or `layers`.
- Counts: `bones`, `sprites`, `rigged`, `badWeights`, `skins`, `skinsReady`.
- Outputs: `library`, `variant`, `normals` (the repacked normal atlas, or `null`).
- `parts`: one line per layer, with its bones, vertices and triangles.
- `face`: `driver` (the variant carries a `FaceDriver2D`), `source` (`rig.json` or `layers`),
  `headW`, `maxShift`, the number of `parallax` and `gaze` bones, `holes` per face pose,
  `jointCover`, and the face gates' readings: `irisOutside`, `closedIris`, `featureInside`,
  `step` (§3). A reading is `null` when its gate did not run.
- `notes`: renames, replaced meshes, a kept or upgraded variant, a skipped face gate.
- `problems`: empty when every gate holds.

It needs graphics: run it without `-nographics`. The layer alpha comes from the importer's
readable copy of the packed texture.

## 2. Layer names are the contract

Layer names are matched case-insensitively. The side suffix is `_L` / `_R` in a front view (the
character's own left and right, so `_R` is on screen left) or `_near` / `_far` in a side view.

| Layer | Bones it is weighted to |
|---|---|
| `torso` or `body` (required) | `hips` → `chest`; `hips` sits in the pelvis |
| `pelvis` | `hips` |
| `head` | `neck`, which runs from the neck to the top of head and hair |
| `eyes_*`, `eye_*`, `mouth_*`, `brow*`, `nose*`, `blush*`, `eyelash*`, `lash*`, `eye_white_X` | `face`, a child of `neck` |
| `iris_X`, `pupil_X` | `pupil_X`, a child of `face`: the gaze moves it. Drawn under the lids and over `eye_white_X`, so the lids clip it |
| `arm_X`, or `upperarm_X` + `forearm_X` | `shoulder_X` → `elbow_X`; the shoulder is the end nearer the neck |
| `hand_X` | `elbow_X`, `wrist_X` |
| `leg_X`, or `thigh_X` + `shin_X` | `hip_X` → `knee_X` |
| `foot_X` | `knee_X`, `ankle_X` |
| `hair*`, `bag*`, `tail*`, `scarf*`, `cape*`, `ponytail*`, `ribbon*` | its own `<layer>_pivot`, hung from the item's top: hair from `neck`, anything else from `hips`, `chest` or `neck` |
| `prop_<name>_X` (a held prop: a pole, a shield) | `wrist_X`, rigid, so it moves with that hand. A rig file can bind it to `elbow_X` instead |
| `prop_<name>` (stood on: a board) | `board`, a child of `hips`, rigid; the bone comes from a rig file (`layer_split.py --props name@feet=...`), from the layers alone it rides the nearest bone. `RigDriver2D` keeps it on the ground and plants the feet on it. `prop_<name>_under` (the deck under a sole the board is drawn over) rides the same bone; the board's bounds come from the largest layer on it |
| anything else | the nearest bone, rigid |

**Bones are named after joints, never after a part.** The importer renames a bone that shares
a layer's name: bone `head` beside layer `head` becomes `head_1`. A clip, a driver or a script
that looks for `head` then finds nothing, and nothing reports an error.

A rig file that still uses part names (`head`, `hand_R`, `upperarm_R`, `thigh_R`, `foot_R`,
`hair` → `hair_front_pivot`, `hair_back` → `hair_back_pivot`) is mapped to the joint names on
read, and the `face` block's bone names follow. Any other bone that clashes with a layer gets a
`_bone` suffix. Every rename is listed in `notes`.

**Swap states.** Two or more face layers named `<category>_<state>` form one category of the
Sprite Library: `eyes_open` / `eyes_half` / `eyes_closed`, `mouth_closed` / `mouth_half` /
`mouth_open`, `eye_L_open`, and so on. The labels `open`, `half` and `closed` are the ones
`FaceDriver2D` asks for; `half` is optional. A side token (`L`, `R`, `near`, `far`, `front`, `back`, `upper`, `lower`) is never a state,
and body layers never swap: `bag_strap` and `bag_body` are two parts. Every face layer whose
name ends in a non-side token joins a category, so name no other layer `mouth_<word>` or
`eyes_<word>`, and name no layer `face` (the bone of that name is then renamed `face_bone`).

A splitter saves the non-default states hidden. The tool turns on the importer's *Include
Hidden Layers* (`m_ImportHiddenLayers`, which has no public property), so those states become
sprites.

## 3. Where the bones and meshes come from

**From a rig file** (`<name>.rig2d.json` or `rig2d.json` beside the PSB, or `-rig2dJson`):

- **Format:** `rig2d/1` from `comfyui-asset-generation` → `scripts/layer_split.py`. Bones are
  `{name, parent, hx, hy, tx, ty}` in image pixels with y down; the tool flips y. Each part is
  `{name, bones, verts, indices, bw}`, where `bw` is `i0, w0, i1, w1` per vertex.
- **`view` and `facing`** set the variant's driver.
- **Weights:** each vertex keeps its two largest weights, normalised to sum to 1. A part may
  list more than two bones (a head on `neck` and `head_fwd`, hair on `neck`, its pivot and
  `hair_fwd`); the two indices of a vertex point into that list.
- **`face`** (optional): `{head_w, max_shift, parallax:[{bone, k}], gaze:[{bone, rx, ry}]}` in
  pixels. `parallax` lists the bones the head turn shifts, each by `k × max_shift` at the
  limit: the `face` bone, the hair pivots (the front hair further, the back hair the other
  way), and, when the splitter has a depth map, `<layer>_fwd` bones whose vertex weights are
  the depth, so the middle of the face travels further than its outline. `gaze` lists each
  `pupil_X` bone with its travel at the edge of the eye. A bone the file lacks is a problem. A
  `_fwd` bone never becomes a spring.
  With no block (an older file, or no file) the tool makes one from the layers: the `face` bone
  alone shifts, by 0.012 heights, and each `pupil_X` travels half the gap between its iris and
  its `eye_white_X` (a quarter of the iris's width with no eye white).
- **Coverage gate:** a part's mesh must cover at least 99.95 % of the layer's solid pixels
  (alpha ≥ 50 %): the pixel's centre inside a triangle, with no slack. The mesh cuts off
  whatever it leaves out, and a thin wedge cut off an edge shows as a background sliver in
  every pose, so a mesh below that line is replaced by a grid mesh, with a note.
- **Pose gate:** the prefab is skinned on the CPU in the standard poses (front: rest, arm up,
  head turn, crouch, all three; side: rest and four phases of the run, with a `prop_<name>_X`
  layer the attack drawn back and at the hit, and with a `board` bone riding, five phases of the
  push and five of the ollie). At rest no solid layer
  pixel may be drawn by no triangle (0.05 % of the silhouette at most). Posed, the background
  cells a small closing fills inside the silhouette may grow by at most 0.2 % over rest, and a
  small disc round each elbow, wrist, hip, knee and ankle stays 97 % covered.
- **Face gates:** a variant with a `FaceDriver2D` is also posed through the face parameters:
  each one at both ends and its midpoint, the head turn's corners, the turn with the gaze along
  it and against it, the half lids, and the gaze swept under closed lids. `PoseRaster2D` draws
  each pose layer over layer in sorting order, so a gate can ask which layer shows in a cell.

  | Gate | Holds when |
  |---|---|
  | holes, joints | the limits of the pose gate above, in every face pose (`face.holes`, `face.jointCover`). The holes of the two body-lean poses are report only: a lean swings whole limbs, and a narrow gap opening between two separate parts (a hand and the hip) reads as a seam |
  | `face.iris_inside` | over the gaze sweep at most 0.5 % of an iris's pixels shows outside the eye opening: its `eye_white_X`, or the hole the lids enclose. An iris that shows nowhere at rest fails too |
  | `face.closed_hides_iris` | with the `closed` lids shown, no iris cell is visible, wherever the gaze points |
  | `face.feature_inside` | at the ends of the head turn every face layer keeps 99.5 % of its pixels on the `head` layer |
  | `face.step` | report only: the largest move of any vertex between two 1/60 s steps while every parameter is thrown from one end to the other, in pixels |

  A failed face gate is a problem and the run exits 2. `AutoRig2D.FaceGatesFail` is the one
  switch: set it to `false` and they are written to `notes` instead. A gate with nothing to
  judge (no iris layer, no `head` layer) says so in `notes`.
- **Contact gate (a board):** in every skate pose a planted foot lands within 0.01 heights of
  its spot on the deck (the leg reaches), no sole and no board corner sinks more than 0.006
  below the ground, the pushing sole is within 0.01 of the ground while it pushes, and a riding
  board stays down. The report lists `contacts` per pose: miss, sink, push gap, board lift.

**From the layers** (no rig file, or `-rig2dJson none`):

- **Joints:** found from each layer's alpha. A limb's principal axis gives its two ends. The
  root joint is the end nearer the neck (arms) or the hips (legs), set in by half the limb's
  width. The far joint is set in from the other end. The middle joint is the centroid of the
  pixels halfway between, so a bent sleeve still gets its elbow on the sleeve.
- **Mesh:** a grid over the layer, keeping every cell that holds a visible pixel. A cell is
  about a twelfth of the square root of the opaque area, between 4 and 48 px, so a limb bends
  over several rows of vertices.
- **Weights:** two bones per vertex, w ∝ 1/(d² + r²)², where d is the distance to each bone's
  segment and r is a fifth of the part's shorter side. A weight under 2 % is dropped.

A rig file places joints better, because the splitter knows the landmarks: the narrowest
wrist, the kneecap, the armpit. The layer route rigs any PSB that follows the names, including
one an artist drew by hand.

## 4. How the providers are written

The writes go through `SpriteDataProviderFactories` → `GetSpriteEditorDataProviderFromObject`.
The PSD Importer implements the provider interfaces explicitly. The tables are in
`reference/psd-to-rig.md` §7.

| Provider | What is written | Space |
|---|---|---|
| `ICharacterDataProvider` | `CharacterData.bones`: the whole skeleton. `parts[i].bones`: the skeleton indices one layer uses | Document pixels, y up. A root bone is at its document position with its world angle; a child is local to its parent, with x along the parent bone |
| `ISpriteBoneDataProvider.SetBones` | That layer's subset, parents first | A bone whose parent is not in the subset becomes a root, placed against the layer's corner (`spritePosition`) |
| `ISpriteMeshDataProvider` | `SetVertices` (position and `BoneWeight`), `SetIndices`, `SetEdges` (the boundary edges) | Pixels from the layer's bottom-left corner, clamped to its size. Weight indices point into the subset |

Then the tool calls `Apply()` and `SaveAndReimport()`. The importer regenerates the prefab with
a `SpriteSkin` on each part.

Facts the tool depends on:

- **Edit the parts array the getter returned and pass that array back.** `SetCharacterData`
  stores parts in reverse order, and the getter matches them to sprites by id.
- **Bone GUIDs are a hash of the bone name.** A re-run over a repainted file keeps every
  binding. A bone with any other GUID marks a hand rig, and the tool will not replace it
  without `-rig2dOverwrite` or the dialog's *Replace*.
- **Take sprite ids from `GetSpriteRects()`.** `Sprite.GetSpriteID` cannot be reached from a
  user assembly.
- **`SpriteSkin.isValid` is internal.** `AutoRig2D.SkinState` rebuilds the same ladder from
  public data: sprite, bind poses, `rootBone`, `boneTransforms` length, no nulls.
- **Copy each native view at once.** `GetVertexAttribute`, `GetBindPoses` and `GetIndices`
  return views that are invalid after the next accessor call.

## 5. The library and the variant

- **The library:** `<name>_Faces.spriteLib`, written through `SpriteLibraryBuilder.Build`. It
  is rebuilt on every run and keeps its GUID.
- **The variant:** `<name>_Rig.prefab`, a Prefab Variant of the generated prefab. It is written
  only when it does not exist yet, so later runs keep a person's edits on it (the two
  exceptions are below). Delete it to have it built again. It holds:
  - a `SpriteLibrary`;
  - a `SpriteResolver` on each category's default state (`open` for eyes, `closed` for the
    mouth), with Auto Rebind on;
  - the other states, disabled;
  - `RigDriver2D`, with its eye and mouth resolvers, spring bones and each spring bone's own
    length filled in;
  - `FaceDriver2D`, with `headWidth`, `maxShift`, `parallax` and `gaze` filled in from the rig.
- **Upgrading an existing variant.** A later run changes two things on a kept variant and
  lists both in `notes`: a variant with no `FaceDriver2D` gets one, and the four values that
  come from the rig follow the rig. Blink and mouth settings once stored on `RigDriver2D`
  (`blink`, `blinkInterval`, `mouthOpen`) are not carried over: set `blink`, `blinkInterval`
  and `mouthOpenY` on `FaceDriver2D`. Every other field keeps what a person set.
- **Every swap state shares the face bone**, so a resolver swap rebinds cleanly
  (`reference/sprite-library.md` §4).
- **A normal map (optional, `-rig2dNormals`):** a PNG the size of the document, drawn over the
  whole character (`comfyui-asset-generation`'s `depth_map.py --normals` writes `normal.png`).
  The importer packs the layers into a mosaic atlas, so the map is repacked the same way: each
  sprite's atlas rectangle gets the texels of its layer's document rectangle, with a two-texel
  border of its own, and the rest is a flat normal. The result is `<name>_Normal.png` beside
  the PSB, imported as a normal map and set as the sprites' `_NormalMap` secondary texture; a
  map of another size than the document is a problem. The atlas layout follows the layers, so
  pass the flag on every run. It changes nothing unlit: it shows under a URP `Light2D` with
  *Normal Maps* on and a lit sprite material. A texel hidden at rest (the head under the
  fringe) carries the normal of the layer drawn over it.

## 6. RigDriver2D

Every pose is an offset from the bind pose that `Bind()` records. A bone the rig lacks is
skipped, so a sheet without hands still plays.

| Field | Does |
|---|---|
| `motion` | `Idle`: breath, sway. `Talk`: idle plus a nod; `FaceDriver2D` plays the mouth at 8 Hz when no voice drives it. `Run`. `Attack`: a poke. `Push`, `Ollie`: on a board. `None`: leaves the bones to an Animator; the face and the springs still run |
| `pushPeriod`, `olliePeriod`, `pushSide` | A rig with a `board` bone. The board stays where it was bound and the feet are planted on it by two-bone IK (each knee bends the way it bends at rest), in every motion but the run. `Push`: the foot over the tail (or `pushSide`) leaves the deck, comes down beside the front foot (the legs cross; a far leg passes behind the near one and the board), sweeps back along the ground as far as the leg reaches, and swings home; the hips drop as far as that foot needs. `Ollie`: crouch, the board tips nose up about the tail on the ground as the body springs, rises under the tucked feet and levels, falls, and the knees take the landing; the front foot slides up the deck. `FootMiss`, `SinkBelowGround`, `PushGap` and `BoardLift` report the last pose's contacts |
| `attackPeriod`, `attackSide` | Seconds per attack, and the arm that pokes (`near`, or `R` / `L`). The arm draws back with the elbow folding (to 0.4 of the period), thrusts forward with the body leaning in (0.52), holds the hit (to 0.65) and recovers. The wrist turns against the arm, so a prop bound to that hand keeps its angle and pokes |
| `view`, `facesRight` | `Front`: the run in place, knees lifting outward. `Side`: the thighs swing about the hip, the knee folds most in mid-swing, the foot stays near level, each arm swings against its leg, the body leans and bobs. Facing flips the side view for art drawn facing −x. Flip the root, never a bone |
| `stride`, `breathPeriod`, `speed` | Seconds per run cycle (two steps), seconds per breath, time scale |
| `eyes`, `mouths`, `openLabel`, `halfLabel`, `closedLabel` | The resolvers and labels of the face states. `SetEyes(label)` / `SetMouth(label)` show a state; `SetEyes(bool)` / `SetMouth(bool)` are the open / closed short forms. `FaceDriver2D` sets both every frame, so hold a state through its `eyeOpen` and `mouthOpenY` |
| `AddRot(bone, deg)`, `AddMove(bone, d)` | An offset on top of whatever pose the bone has (the motion's, an Animator's), applied once per frame by `ApplyOffsets`. A move is along the root's x and y in the root's units. Offsets never add up from frame to frame: a bone nothing re-posed goes back first |
| `springs`, `springBones`, `springLengths`, … | A 2D spring per `_pivot` bone, each at its own bone's length (0.12 heights when none is given, or one under 0.02 heights), a chain solved parent first: Verlet with stiffness and drag per 1/60 s converted per substep, a share of the pivot's motion carried without lag, a pull back to the animated pose, an angle clamp, and a reset on a teleport. These are the ideas behind `unity-rigged-character`'s SpringSolver, in 2D |
| `sways`, `springGravities` | From the rig file's `sway` rows: `sways` are bones `Idle` turns by `deg × sin(2π (t / period + phase))` (a held prop, an elbow, a ponytail); a row with `spring` also puts its bone in `springBones`, and `springGravities` gives a spring bone its own gravity (under 0 or missing: `springGravity`; 0 for what stands up) |

`RigDriver2D` is the only writer of the bones and the resolvers. One place per frame,
`LateUpdate` (after the Animator; execution order −200, ahead of `SpriteSkin`), runs
`Tick(dt)`: the pose, then the face, then the springs, so hair reacts to a head turn in the
same frame. A capture or a test disables `RigDriver2D` alone (a disabled `FaceDriver2D` is
skipped) and calls `Tick(dt)` per frame, or `Evaluate(t)`, `FaceDriver2D.Step(dt)` and
`StepSprings(dt)` in that order; `FaceDriver2D.Pose(values)` jumps to a face pose with no
smoothing. Frame a
run capture on the bounds of the whole cycle, sampled over one stride, not on the rest pose:
the swinging arms and legs reach half as far again as they do at rest, and a rest-framed
camera cuts them off.
`PoseArmUp`, `PoseHeadTurn` and `PoseCrouch` are the front view's extreme poses for judging
weights. For game states, drive `motion` from the controller, or bake clips from the driver and
hand them to the Animator (`unity-animation`).

### FaceDriver2D

Public floats in Cubism's ranges, keyable from an Animator or a Timeline and settable from
code. The component writes nothing itself: it goes through `RigDriver2D`'s `AddRot`,
`AddMove`, `SetEyes` and `SetMouth`. Cubism parameter IDs: `reference/live2d-import.md` §5.

| Parameter | Range | Drives |
|---|---|---|
| `angleX`, `angleY` | −30 … 30 | Head turn and nod: each `parallax` bone moves `(angle / 30) × k × maxShift` pixels along x (positive: the picture's right) and y (positive: up) |
| `angleZ` | −30 … 30 | Tilt: `neck` turns `(angleZ / 30) × tiltDegrees`, counter-clockwise |
| `bodyAngleX` | −10 … 10 | `chest` leans `(bodyAngleX / 10) × bodyLeanDegrees` toward +x |
| `eyeOpen` | 0 … 1 | The eyes' label: `closed` below 0.25, `open` above 0.75, `half` between; one line at 0.5 when the library has no `half`. With `lids` (the rig's `face.lids`) the `half` label is not used: each lid bone comes down with `1 − eyeOpen`, reaching its `dx`, `dy` at 0.5, where `closed` takes over and the lid goes home |
| `eyeBallX`, `eyeBallY` | −1 … 1 | Gaze: each `gaze` bone moves `eyeBall × (rx, ry)` pixels |
| `mouthOpenY` | 0 … 1 | The mouth's label: `closed` below 0.2, `open` above 0.6, `half` between; one line at 0.35 with no `half` |

Every label line has a hysteresis band, so a level resting on a line does not flicker.

| Field | Does |
|---|---|
| `headSmooth`, `bodySmooth`, `eyeSmooth`, `mouthAttack`, `mouthRelease` | Seconds of critically damped smoothing per group; a value never passes its target. 0 turns it off |
| `lookTarget`, `usePointer`, `pointerScreen`, `pointerCamera` | Look-at a Transform, or a screen point the game writes from its input API (`LookAtPointer`). The eyes take the look at once; the head follows after `headLag` and takes over `headFollow` of it, the body `bodyFollow`. `lookRange` is the distance, in head widths, at which the eyes reach their limit |
| `blink`, `blinkInterval`, `blinkClose`, `blinkHold`, `blinkOpen` | Blinks on an uneven rhythm: a fast close, a hold, a slower open, through `half` when the library has it. `Blink()` asks for one now |
| `doubleBlink`, `blinkOnGazeShift` | The chance a blink is followed by a second; the gaze jump (in `eyeBall` units) that triggers a blink |
| `idleMotion`, `idleAngle`, `saccades`, `saccadeSize` | A small head sway and small jumps of the gaze |
| `voice`, `voiceGain`, `voiceLevel` | Lip sync: the RMS of the `AudioSource`'s output opens the mouth; `voiceLevel` 0 … 1 from another analyser replaces it (−1: read the `AudioSource`). With no voice and `motion = Talk` a pattern plays |
| `expressions`, `SetExpression(name, weight)`, `expressionFade` | Presets as parameter offsets that blend by weight: `curious`, `sleepy`, `surprised`, `shy`; add more in the Inspector |
| `headWidth`, `maxShift`, `parallax`, `gaze` | From the rig's `face` block, in pixels; a later run refreshes them. `tiltDegrees`, `bodyLeanDegrees` scale the two turns |
| `hairSway` | Head widths the spring bones' tips are left behind over a turn from the middle to one end (`RigDriver2D.PushSprings`), so the hair lags a head turn and swings back; 0 turns it off |
| `seed` | Seeds the blink and saccade timing, so a run repeats |

A head turn here is a parallax shift of a few pixels, sized by the splitter's gate, not a
rotation in degrees: `angleX = 30` is the largest safe shift, whatever angle that reads as.

## 7. What still needs a person, or the Skinning Editor

- **The look.** The gates prove that weights sum to 1, that every skin is Ready, that a
  raised arm opens no hole and that the iris stays in the eye. They cannot say that the
  shoulder reads well or that the blink looks alive. Capture the extreme poses, a blink, a gaze
  sweep, a head turn and a spoken line, and show them.
- **A visible flaw** is fixed in the art or the split, not in the weights. A straight shoulder
  edge or a sleeve stub under a raised arm comes from the torso fill: `layer_split.py`'s
  `split.shoulder_notch` gate checks for it.
- **Finer weights** where a joint creases (shoulder, hip), an extra bone (fingers, a ponytail
  chain, a cape with several segments), or vertices along an outline: the Skinning Editor, on
  top of the generated rig. Bones you add there have their own GUIDs, so the next auto-rig
  refuses the file until you pass overwrite.
- **IK targets**: `reference/ik-2d.md`. **A shared skeleton** across files:
  `reference/psd-to-rig.md` §5.

## 8. Re-exports and renames

| The splitter or the artist… | Result |
|---|---|
| repaints layers under the same names (same `lyid`) | Sprite ids, bones, meshes and weights are kept. Re-run the tool anyway when the shapes moved, because the geometry is stored, not regenerated |
| renames a layer | **That part loses its rig.** It becomes a new sprite with no bones; `rigged` falls below `sprites` and `problems` names it. Re-run: it takes seconds. Going back to the old name does not bring the rig back |
| adds a layer | No bones until the re-run, which gives it bones by name |
| re-splits the art, so layer bounds and shapes change, and copies the new PSB over the old one | Delete the PSB's `.meta` first. An import over the old file's settings can keep its sprite rects and meshes: the rig comes out torn, and a layer can go missing. The report names a rig-file layer with no sprite |
| changes the side view to a front view | Use a separate PSB. The two views are separate characters |

The variant survives every re-run. A renamed swap state still needs its resolver fixed by hand,
or the variant deleted and rebuilt.

## Checks

- The report's `problems` is empty, and `rigged` equals `sprites`.
- The EditMode tests in `resources/Tests/Editor/AutoRig2DTests.cs` pass. They build their own
  PSB, so they need no art: every layer rigged, weights summing to 1, every skin Ready, the eye
  swap, a raised arm opening no hole and keeping the shoulder covered, the side run's legs in
  opposite phase, a spring that stays finite and in limits, rig-file bones renamed away from
  layer names, a rig-file layer with no sprite reported, the pose gate passing the rig and
  catching a mesh with triangles cut out, and the rig2d/1 reader. For the face: smoothing that
  never passes its target, the blink's timing on two and on three states, the label swaps, no
  build-up under `motion = None`, an old rig file that still blinks and a variant upgraded in
  place, an iris pushed outside the opening and closed lids that leave it showing both caught,
  the `face` block read and renamed, and a part on four bones.
- A still of rest, arm up, head turn and crouch, one run cycle per view, and the face (blink,
  gaze, head turn, talk), looked at by a person.
