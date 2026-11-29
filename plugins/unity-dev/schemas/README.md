# Data contracts

Files that cross skill boundaries, each defined once, here, as JSON Schema (draft 2020-12).
A producer stamps the file with `schema`. `tools/check-contracts.py` validates producer output
against these schemas in CI. Skills never import a validator: each skill's scripts stay copyable
on their own, and a selftest checks its own output's required keys by hand.

Stamps take the form `<name>/<major>`, the form already used by `skeleton/1`, `role-map/1`,
`motion-samples/1` and `contacts/1`. A new major version means a reader of the old one would
misread the file. Adding an optional key does not need a new version.

| Contract | Schema | Producers | Consumers |
|---|---|---|---|
| A frame set's `frames.json` | [`frames-1.json`](frames-1.json) | `codex-visual` `sheet_to_frames.py`, `breathe.py`; `sprite-from-video` `video_loop.py` | `audit_frames.py`, `audit_pixel.py`, `frames_to_anim.py`, `registry_ingest.py`; an engine plugin (`unity-dev`: `unity-2d-sprites` `FramesJsonImporter`, `SheetToAnimationClip`, `SpriteFramesAudit`; `godot-dev`: `godot-2d-sprites` `frames_to_spriteframes.py`) |
| A gate script's report | [`gate-1.json`](gate-1.json) | `rig_gate`, `deform_gate`, `mesh_check`, `motion_metrics`, `clip_metrics`, `contact_bake`, `twocam/solve`, the Blender ops (`blender_common` / `bcommon` `report()`), `contract_map map`, `inspect_glb`, `audit_3d_source`, `camera_gate`, `autorig.py all --repeat` (`autorig.stability.json`), `concept_match`, `audit_identity` (report-only) | `autorig.py`, `rig_exam.py bench`, `twocam.py`, `registry_ingest.py`, `contact_sheet.py --require`, `bakeoff_report.py` |
| A character's parts plan `<c>.parts.json` | [`parts-1.json`](parts-1.json) | `blender-character-rig` `part_math.py plan`; `comfyui-asset-generation` `part_views.py` (its own keys) | `part_views.py`, `assemble_parts.py` |
| One line of a journey's `timeline.jsonl` | [`timeline-1.json`](timeline-1.json) | `unity-play-harness` `JourneyRecorder.cs` (samples from `GameProbe.ToJson`); `godot-play-harness` `journey_recorder.gd` (samples from `game_probe.gd`) | `journey_report.py`, `jump_report.py`, `camera_jitter.py`; `godot-play-harness` `timeline_report.py` |
| A rigged character's `<name>.secondary.json` | [`secondary-2.json`](secondary-2.json); `secondary/1` read for one release ([`secondary-1.json`](secondary-1.json)) | `character-autorig` `secondary_chains.py` | an engine plugin (`unity-dev`: `unity-rigged-character` `SecondarySpec`, `SecondaryMotionSetup`; `godot-dev`: `godot-rigged-character` `secondary_springs.gd`; `unreal-dev`: `unreal-rigged-character` `role_map_chains.py`) |
| A layered 2D character's `rig2d.json` | [`rig2d-1.json`](rig2d-1.json) | `comfyui-asset-generation` `layer_split.py split` | an engine plugin (`unity-dev`: `unity-2d-animation` `AutoRig2D`; `godot-dev`: `godot-2d-rig` `rig2d_to_scene.py`) |
| The rig exam's files (`NAME.truth.json`, `fault.json`, `exam.json`) | [`exam-1.json`](exam-1.json) | `character-autorig` `rig_exam.py` (`reference`, `faults`, `score`), `rig_exam_blender.py` (`cast`) | `rig_exam.py score`, `bench` |
| One version's rig readings, `<label>.bench.json` | [`bench-1.json`](bench-1.json) | `character-autorig` `rig_exam.py bench` | `rig_exam.py compare` |
| A pre-review of one review sheet `NAME.review.json` | [`review-1.json`](review-1.json) | `codex-visual` `prereview.py` (`new`, `answer`, `check`) | `prereview.py check`, `registry_ingest.py` |
| A rest skeleton (`<fbx>.skeleton.json`, `contract_map.py contract/bvh --out`) | [`skeleton-1.json`](skeleton-1.json) | `blender-retarget` `contract_map.py contract`, `bvh`, `brt_arp.py` `pipeline`/`export`; `humanoid-motion` `twocam/skeleton.py` (`demo_skeleton`) | `contract_map.py map`, `suggest`; `twocam/skeleton.py rig-info`; `unreal-dev`: `unreal-rigged-character` `role_map_chains.py`, `unreal-asset-import` `import_plan.py` |
| A role map, contract bone → source bone (`contract_map.py map --map-out`, `suggest --out`, or a person's file) | [`role-map-1.json`](role-map-1.json) | `blender-retarget` `contract_map.py` (`map --map-out`, `suggest`); a person | `contract_map.py map --map`; `character-autorig` `secondary_chains.py`, `deform_gate.py`; `blender-character-rig` `rest_gate.py`, `bcr_rest_bake.py`, `bcr_weight_donor.py`; `humanoid-motion` `twocam/skeleton.py`; `unreal-dev`: `unreal-rigged-character` `role_map_chains.py` |
| Unity's Humanoid map (`contract_map.py map --unity-out`) | [`unity-human-map-1.json`](unity-human-map-1.json) | `blender-retarget` `contract_map.py map --unity-out` | `unity-dev`: `unity-rigged-character` `CharacterHumanoidAvatar` (the `humanMap` of `CharacterImportSettings`) |
| A rig's bones under one engine's names (`contract_map.py map --godot-out`, `--unreal-out`) | [`bone-names-1.json`](bone-names-1.json) | `blender-retarget` `contract_map.py map --godot-out` (`--unreal-out` refuses: its column is not filled) | `godot-dev`: `godot-rigged-character` `bone_map.py`; `unreal-dev`: `unreal-rigged-character` `role_map_chains.py` (optional, engine `unreal`) |
| One clip's joint positions (`samples.json`, or `.npz` with a JSON `meta`) | [`motion-samples-1.json`](motion-samples-1.json) | `humanoid-motion` `twocam/solve.py --samples-out` (JSON), `contact_bake.py --samples-out` (NPZ) | `blender-retarget` `motion_metrics.py`, `clip_metrics.py`; `contact_bake.py --rig-info`, `--readings` |
| One generation stage's backend (`backend_config.py resolve STAGE --json`) | [`backends-1.json`](backends-1.json) | `comfyui-asset-generation` `backend_config.py` (`resolve`) | `paint_loop.py`, `part_views.py`, `layer_split.py`, `scene_layers.py`, `portrait_rig.py`, `depth_map.py`, `twocam/film.py`; an agent picking a template or an adapter |

A consumer written as "an engine plugin" is whichever engine plugin imports the file: `unity-dev`,
`godot-dev` and `unreal-dev` today. The asset side writes these files in its own frame and vocabulary, and the engine
plugin converts on read.

## frames/1

- **`key_color`** is the declared chroma key that the frames were keyed against: the colour
  picked before generating, in lowercase `#rrggbb`. The fringe and tint checks measure the rim
  against this colour, on both the Python and the engine side. `key_painted` is optional and
  records the colour the model actually painted. `null` is allowed only when the producer was told
  explicitly that the art was never keyed (native alpha). A reader then skips the fringe check and
  prints that it did. It never treats `null` as a pass.
- **The margin field is `register.foot_margin_px`**: the transparent pixels between the reference
  frame's feet line and the bottom of the canvas. The other name, `margin_px`, is refused in
  frames/1.
- **`register.reference_core_height_px`** is required and is an integer of at least 1: the
  reference frame's core height, in pixels of the written frame files, after any pixel upscale.
  Every set of one character carries the same number.
- **PPU rule:** `PPU = reference_core_height_px / the character's height in world units`, with one
  PPU for every set of the character. The core height is measured on the written files, so a pixel
  set's upscale factor F (`pixel.block_px`) is already included. For pixel art, choose the world
  height so that `PPU / block_px` is a whole number: the art-pixel PPU that the tiles and a
  pixel-perfect camera use.
- **Pivot:** `pivot_norm` `[x, y]` is a fraction of the canvas, origin bottom-left and y up; an
  engine whose sprite origin is top-left, y down, reads `1 − y`. The importer sets that pivot on
  every frame, and the feet then sit at the sprite's position (`unity-2d-sprites`:
  `SpriteAlignment.Custom` with `spritePivot = pivot_norm`). `pivot` (`bottom-center`, `center` or
  `foot-center`) is only a coarse statement kept for older readers.
- **`loop`** is always written, because a typed reader, one that fills a fixed class from the file,
  cannot tell a missing bool from `false`. **`hold_last`** is a bool, default false: true means a
  one-shot that ends on its last pose and holds it, which implies `loop: false`. It is not a count
  of frames.
- **`fps_hint`** sets the clip's frame rate. **`pixel.block_px`** is the integer F. It is present
  only for a pixel set.
- `register` stays flat, with no object-valued member. `verdict` is the producer's own
  `{ok, faults}`. It is not a gate/1 report, and it is bridged to a `pass` gate when the set is
  recorded in the registry.

## gate/1

- The report is `{schema, pass, gates: [{name, value, limit, pass, margin?}]}`. Both levels accept
  extra keys (`tool`, `clip`, `blender`, per-gate detail). The required keys are what catch a
  misspelt or old-dialect verdict.
- **A gate without a boolean `pass` has failed. A report without a boolean `pass` has failed.**
  A reader never defaults to passing.
- `pass: true` needs at least one gate, every gate passing, no `refused` and no `error`. A
  refused or harness report is `pass: false`, with `gates` possibly empty.
- `value` and `limit` can be any JSON value, including null or a string such as `"<= 0.03"`.
- **`margin`** (optional, a number on a gate) is the signed distance from `value` to the limit,
  scaled by the limit, so margins compare across gates, runs and characters. Positive is safe,
  negative is failing, and 0 sits on the limit:

  | Limit | `margin` |
  |---|---|
  | `<= L` (a ceiling) | `(L - v) / abs(L)` |
  | `>= L` (a floor) | `(v - L) / abs(L)` |
  | `[lo, hi]` (a range) | `min(v - lo, hi - v) / ((hi - lo) / 2)` |
  | `L = 0`, or `hi = lo` | the plain difference, not scaled |
  | a value or limit that is null, a bool, a string (other than `"<= L"` / `">= L"`) or not finite | no `margin` |

  It is rounded to 4 decimals. Example: a self-intersection p95 of 0.06 against `<= 0.08` has a
  margin of 0.25, and 0.10 has -0.25. Most limits in a report do not say whether they are a
  ceiling or a floor, so the producer passes the direction itself. A gate whose verdict also rests
  on a second condition carries no margin while that condition fails (a tear gate with too few
  edges to read). Every
  producer computes it with the same pasted `gate_margin(value, limit, op)`, from
  `tools/shared-blocks/gate_margin.py`.
- **A report-only gate** has `limit: null`, `pass: true`, `"report_only": true` and no `margin`: it
  is read by a person and gates nothing. When it could not be measured its `value` is null and it
  is listed in a top-level `not_measured: [{name, why}]` (`concept_match`, `audit_identity`). Not
  measured is not a pass.
- **`ok` is gone.** It was the old name of `pass`. No producer writes it, and the schema refuses a
  stamped report or a gate that carries `ok`.

## timeline/1

- Each line validates on its own. The first line is meta and is the only line that carries
  `"schema": "timeline/1"`. Each sample is one probe snapshot with `n` (`GameProbe` in Unity,
  `game_probe.gd` in Godot). The last line is end, and a run that did not finish has no end line.
- **`engine`** (optional, on the meta line) names the engine that recorded the run, as
  `{"name": "godot", "version": "<major>.<minor>.<patch>.<status>"}`. `name` is the engine word
  of the producing plugin's `KIND` (`engine godot`, `engine unity`); `version` is that engine's
  own version string. The Godot recorder writes it; the Unity recorder writes `unity` (its Editor
  version) and may write `engine` as well. Both keys are optional, so a file without either stays
  valid, and a reader prints whichever it finds.
- A sample line is closed at its top level. Game-specific values go in `custom`, `counts` and
  `ready`. `pos` and `vel` are three numbers or null: a 2D game writes `[x, y, 0]` in its own
  frame (Godot 2D is y down, so `pos.y` falls as the courier rises).
- Keys resolve in one order: `pos.x|y|z` and `vel.x|y|z` (or `.0` to `.2`), then an exact dotted
  path, then `custom.<k>`, `counts.<k>`, `ready.<k>`, then a top-level field. Every reader carries
  the same pasted `resolve()`, which is kept identical by `tools/shared-blocks`.

## secondary/2

- Every bone is named as the FBX exports it. A chain lists `bones` root to tip, each a `cc_` bone;
  the last is the unweighted tip `cc_<chain>_end.<side>`, since an FBX carries no bone tails.
  `parent` is the exported bone the chain hangs from.
- **Roles are contract roles.** `parent_role`, and a collider's `a_role` and `b_role`, hold the
  bone's contract role (`Shoulder.L`, `Hips`, `Head`: the bone names of the role-map/1 contract).
  The key is left out when the bone has no contract role; it never falls back to a raw bone name.
  A reader uses the role when the name lookup fails, in its engine's own names. In Unity a `.L` or
  `.R` suffix becomes a `Left` or `Right` prefix, a finger's `1`, `2`, `3` become `Proximal`,
  `Intermediate`, `Distal` (`Thumb1.L` → `LeftThumbProximal`), `Eye.L` becomes `LeftEye`, and a
  centre bone keeps its name.
- Positions are checks, not the source: `joints`, `parent_head` and a sphere's `center` are in
  the skeleton/1 frame (metres, +Z up, facing −Y). A capsule is two bone origins and a radius.
- `chains: []` is valid: the body has nothing loose, and the rig was left unchanged.
- **secondary/1** is the previous major: the same file with each role a Unity `HumanBodyBones`
  name. The Unity reader still reads it for one release, with one `WARN` per file, and the release
  after removes it. No producer writes it.

## parts/1

- **The anchor comes first.** `anchor` (required unless the tier is `whole`) is the whole-body mesh
  every part is registered onto; `glb_sha256` pins it, and a reader refuses a plan whose anchor file
  no longer matches. Geometry is in the anchor GLB's own frame (glTF: +Y up, front = the multi-view
  front); paths are relative to the plan.
- **Each writer owns its keys.** `part_math.py plan` writes `anchor` (with `painted_glb` when given
  `--painted`), `region_box`, the `seam` heights and `views.boxes`; `part_views.py` writes `views.dir`, `views.sheet`, `views.colours` and
  `generated`; a person edits `tier`, `preset`, `seam.mode`, `prompt_hint`, `budget_share` and
  `split.delta`. A writer rewrites only its own keys.
- **Rules the tools check** (exit 1): exactly one `source: anchor`; the tier's region set (`three`
  = body, head, hair); a split's `from` names a generated part; no `Large` on a part that carries
  hair; budget shares sum to at most 1. `fine` and `custom`, and the regions beyond body, head and
  hair, are reserved: the tools refuse them.
- `budget_share` is a fraction of the class's `3D budgets` row, never a triangle count.

## Migration (the 0.34 dialect)

The pipeline readers (autorig.py, twocam.py and the frames readers) still read
the unstamped 0.34 dialect. Each time they do, they print one `WARN` line naming the file and the
old key. `registry.py ingest` does not: it refuses `ok` at every level (exit 3).

- `frames.json` with no `schema`: read as the old dialect. `margin_px` is read as
  `foot_margin_px`. `set_metrics.key_color` is read as `key_color`. When there is no key at all,
  the fringe check reports `n/a` with a warning and is not counted as passed. A missing or zero
  `reference_core_height_px` skips the size check, with a warning.
- A gate report with no `schema`: a gate's `ok` is read as `pass`, and a report's `ok` is read as
  `pass`. Producers no longer write `ok` at either level, and a stamped gate/1 report that carries
  it is refused (see gate/1).
- A timeline meta line with `"schema": 1` is read as `timeline/1`.

Only an unstamped file gets this treatment. A file stamped with a contract's previous major gets
a grace of its own, for one release with one `WARN` per file (today `secondary/1`: see
secondary/2). A file stamped
`frames/1`, `gate/1` or `timeline/1` that is missing a required key is a producer bug, and the
reader fails on it rather than warning. A Blender op that reports with zero gates is returning a
result, not a gate report: it has no `schema` or `pass`, and carries `ok`.

This reading exists only for files written before the stamps. New files are never written in the
old dialect.

## rig2d/1

- **Image pixels, y down**, on the layered file's own canvas; a y-up engine's reader flips y. Arrays
  are flat (`hx, hy, tx, ty`; `verts` as x, y pairs; `bw` as `i0, w0, i1, w1` per vertex, indices
  into the part's own `bones`), so a typed reader needs no nested arrays.
- **`layers`** is the layer order, top to bottom, and every name is the PSB layer's name: a renamed
  layer loses its rig, so the auto-rig runs again after any rename.
- **`view`** is `front` (sides `R`, `L`: the character's own) or `side` (sides `near`, `far`, with
  `facing` `right` or `left`). **`swaps`** names the layers a reader switches (in Unity, a Sprite
  Resolver), per category, with one label each: eyes open, half, closed; mouth closed, half, open.
  The half state is there only when its fill read as one, so a reader takes the labels it finds.
- **`face`** (optional) is what the head turn and the gaze move, in canvas pixels: `head_w`,
  `max_shift` (the largest shift the split's gate found safe; 0 when the face has no room),
  `parallax` `[{bone, k}]` and `gaze` `[{bone, rx, ry}]`. A parallax bone is translated by
  (angle / 30) x k x `max_shift` px, along x for angleX and y for angleY. Turning by group, the list
  is `face` 1, `hair` 1.4, `hair_back` -0.6. Turning by depth, it starts with `head_fwd` 1: the head
  layer names `[head, head_fwd]` and each vertex's weight on `head_fwd` is how far forward it stands,
  with `face` and `hair` at the depth they ride at. A gaze bone (`pupil_R`, `pupil_L`, `pupil_near`)
  travels `rx`, `ry` px at eyeBall = 1. Bone names are the file's own, before a reader renames any.
  A file without `face` is a rig from before it: the reader turns the `face` bone alone.
  `lids` `[{bone, dx, dy}]` (optional) is a lid bone per eye: it rests at eyeOpen 1 and stands
  `dx`, `dy` px lower at the half state's eyeOpen, where the drawn closed state takes over; the lid
  layer's vertices carry their own share of that travel in their weights. With `lids` a reader lowers
  the lid and does not use the `half` eye label.
- **`sway`** (optional) `[{bone, deg, period, phase, spring, gravity}]` is what the idle turns a
  little: a held prop, an elbow, a ponytail, each by deg x sin(2 pi (t / period + phase)). `spring`
  puts the bone on the driver's spring too, with `gravity` its own (0 for what stands up).
- **A part names one to eight bones, and a vertex takes two of them.** `bw` holds two (index, weight)
  pairs per vertex, so a part with three bones (the fringe as a two-segment chain, behind
  `split --hair-chain`) gives each vertex its two largest weights.

## exam/1

- **One `kind` per file.** `truth` (a built body: `name`, `height`, `landmarks` in the GLB's frame,
  `fingers.separate`, `expect_fail`), `reference` (the markers a person accepted, in the prepared
  frame: `frame: "prepared"`), `fault` (`fault`, `base`, `steps` with each step's `failed_gates`) and
  `report` (`summary`, `cases`, `faults`). A landmark is `[x, y, z]` in metres, +Z up.
- **The summary** is what `bench` carries and `compare` reads: `outcomes` (case names per outcome),
  `false_pass`, `false_fail`, `faults_caught`, `faults_slipped` (`fault@base`), `control_fail` (bases)
  and `fingers_right`.
- The exam folder and its files stay outside the repository: a reference case holds a real
  character's mesh.

## bench/1

- **`exam`** is exam/1's report summary (the same required keys), or null when no exam case was
  scored. **`real`** has one entry per character folder: `name`, `stages` (per `autorig.py` step,
  `{pass, gates}`, each gate `{name, value, limit, pass, margin}` with `margin` null when the gate has
  none), `stability` (the folder's `autorig.stability.json`, gate/1, or null) and `worst_margin`.
- **`repair`** (optional, per character) is what `autorig.py`'s repair ladder did:
  - `chosen`, for the run `OUT/autorig.all.json` stands for:
    - `result`: passed, exhausted, error or not_applicable; kept_repair or kept_original after a
      near-limit ladder; or none, not_reached or unknown;
    - `trigger`: failed or near_limit;
    - `fired`, `used`, `attempts`, `hinges` and `rungs` [{hinges, amount, cross_side, passed}].
  - `runs`, after `--repeat`: {n, chosen, read, repaired, used, per_run}; null without it.

  A bench without `repair`, or with a run that was not read, reads to `compare` as `repair_unknown`.
- **`compare` keys a gate by character, step and gate name.** A margin is compared only when both
  files carry a number for it; a gate a later version renames reads as not read. It prints:
  - `regressions` and `improvements`;
  - `repair`: repair_now, repair_gone, repair_changed or repair_unknown;
  - `repair_tradeoffs`: a volume or self-intersection drop paid for by a rise in the other, when one
    side's bind is a repair and the new margin stays at `--tradeoff-floor` or above;
  - `informational`: a drop of at most `--near` that ends at `--near` or above.

  A pass to fail, `stable` and a gate no longer read always regress.
- Bench files are kept beside the exam folder, outside the repository; the repository holds the
  tools, not the scores.

## review/1

- **Two passes, one checklist.** For one sheet, `sheets` is `[a, b]`: a in the spec's cell order
  (`order: null`), b the same cells shuffled by `contact_sheet.py --order` (`order[k]` = the spec item
  in cell k, `seed` from the subject's sha256). A spec of several sheets gives every sheet an a and a
  b entry, each naming its `sheet` (`NAME-SHEET.a.png`, `NAME-SHEET.b.png`); `labels` then lists every
  sheet's labels, unique across sheets. Every checklist item is answered once looking at the a sheets
  and once looking at the b sheets:
  `answers.a` / `answers.b` = `{id: {answer: defect | clear | unsure, view: label | null, note}}`.
- **Compatible.** A one-sheet review keeps the `[a, b]` shape it always had and still validates;
  readers that walk `sheets` for `path` and `sha256` read either shape.
- **Flagged** = defect or unsure in either pass, or the passes disagree. `verdict` is `draft`
  until `prereview.py check` writes `clear` (nothing flagged) or `flagged`.
- **Paths** (the sheets, the subject) are relative to the review file's folder; `subject.sha256`
  and each sheet's `sha256` pin the bytes, and `check` refuses a review whose files changed.
- **It approves nothing.** `registry.py ingest` refuses a draft, a review whose answers no longer
  give its `flagged` ids, a sheet changed since the review, and `--status approved`; it records a
  review as `qa-sheet` with its verdict and flagged ids in `params`, and changes no status;
  `check` warns `review-flagged` when an approved asset's latest pre-review flagged items.

## skeleton/1

- Metres, +Z up, facing −Y. A file stamped `up: "+Y"` (a BVH header kept in its own axes) is turned on
  read with (x, y, z) → (x, −z, y). `units` is `m`, or `file units x S` for a BVH read at `--scale S`.
- Each bone needs `name` and `parent` (null for a root). `head` and `tail` are optional for
  `contract_map.py` (it then skips its position gates); `twocam/skeleton.py` refuses a bone without them.
- `deform` is true for a bone that deforms skin. `brt_arp` sets it from the weights, since the FBX importer
  marks every bone deform.

## role-map/1, unity-human-map/1 and bone-names/1

- **The role map is the contract.** Its vocabulary is the contract's bone names (`Hips`,
  `UpperArm.L`, `Thumb1.L`, `Jaw`, `Eye.L`, ...: `blender-retarget` → `reference/humanoid-contract.md`).
  `bones` maps each contract bone to the source rig's bone, or to a list of candidates where the
  first one present wins; a source name also matches with its namespace stripped.
- **Engine names are derived from it**, never the other way round. `unity-human-map/1`
  (`--unity-out`) is the Unity-shaped copy, `{schema, preset, human: [{humanName, boneName}]}`,
  written byte for byte as before. `bone-names/1` is the one shape for any other engine:
  `{schema, tool, engine, preset, names: [{role, engine, bone}]}`, with `role` the contract bone,
  `engine` that engine's bone name and `bone` the source bone, in contract order; a role the engine
  does not name is left out.
- **The Unity and Godot columns are filled.** `--godot-out` writes `bone-names/1` with `engine`
  `godot`, the `engine` names being `SkeletonProfileHumanoid` bones (`Hips`, `LeftUpperArm`,
  `LeftThumbMetacarpal`, ...), one per contract bone. `--unreal-out` is reserved: it refuses (exit
  1, one line, `engine_names_missing`) and writes nothing until its column is filled;
  `unreal-rigged-character`'s `role_map_chains.py` reads `role-map/1` instead, and a `bone-names/1`
  file with `engine` `unreal` only when one is given.

## motion-samples/1

- `fps`, and `joints` with one [x, y, z] per frame per joint, are required. Every other key is optional.
  Without `feet`, `motion_metrics` needs `--feet`.
- The NPZ form carries `positions` (frames, joints, 3), `names`, `fps`, optional `contacts` (frames, 2) and
  `reading_joints` with `reading_names`, and a JSON string `meta` holding the optional keys. A reader stamps
  it and rebuilds `joints`. `check-contracts.py` validates it the same way.

## backends/1

- One object per stage: `backend`, where it runs (`local` or `cloud`), the layer that chose it (`source`), and
  the licence its output carries (`licence_source`, `territory`; `terms` says whether licences.md records it).
- No address, host or key: `key_env` names the variable. A record copies `backend`, `licence_source` and
  `territory`, never `endpoint`.
- `adapter: "unavailable"` is a cloud backend with no adapter installed: a script refuses it before any job.
