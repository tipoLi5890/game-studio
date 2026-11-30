# Two cameras, one generated video

A motion for a contract-rigged character, filmed by a video model from two cameras at once and fitted
straight onto the character's own skeleton: a walk, a run or an idle as well as what nobody can act
out in front of a phone (a chibi or exaggerated body, a superhuman leap, a stylised strike). The
reader is trained once per character; after that every move is one clip, read and fitted.

## Credits

- The two-camera method is [@CanItCode](https://www.youtube.com/watch?v=AS92HYsEBqo)'s: one frame
  holds a front and a side view of the same model, a video model animates both at once, and a joint
  has the same height in both halves, so two views pin it in 3D.
- The idea of a MiniMax H3 LoRA that keeps the two halves in step is
  [@Graalitoo](https://x.com/Graalitoo/status/2112548557576380659)'s. It is not ported (see
  [Not ported](#not-ported)).
- The code is ported from [patch-gg/anymove](https://github.com/patch-gg/anymove) at commit
  `7a82a0a8fadffddd5c24fabf0697d9b6c814ce6e` under Apache-2.0. Each file's header names its upstream
  file and what changed; `THIRD_PARTY_NOTICES.md` at the repository root carries the licence.
- The reader's backbone is DINOv2 with registers (`facebook/dinov2-with-registers-base`, Apache-2.0).

## The frame

Every stage reads one layout from `rig_info.json` (`scripts/twocam/layout.py`):

| | default |
|---|---|
| frame | 1376 x 768: 16:9 at 768p, both sides multiples of 32 |
| front view (left) | 688 px, an orthographic camera at -Y looking along +Y at the face; image u grows with +X, the character's left |
| side view (right) | 688 px, an orthographic camera at -X looking along +X at the right side; u grows with -Y, so the runner faces right |
| ground | row 688; the 80 rows below are the floor band |
| scale | metres per pixel = height x 1.53 / 688: 2.6 m of frame above the ground for a 1.7 m runner, room for a leap with the arms up |
| studio | grey wall (128, 130, 134), lighter floor (152, 154, 158), a dark divider (34, 34, 38) |

x comes from the front view, y from the side view, height from both (weighted 0.25 front, 1 side).
Keep the frame fixed for a character: the reader, the calibration and the solve all assume it.

## The skeleton

The rig is the humanoid contract (`blender-retarget` → `reference/humanoid-contract.md`).
`scripts/twocam/skeleton.py` turns it into the solve's `rig_info.json`; `blender/prepare_rig.py`
does the same from the rigged character's real armature, so each bone's rest matrix keeps the roll
the rigging tool gave it.

- **Solved bones (22):** Hips (the solve's root: free rotation and translation), Spine, Chest,
  UpperChest, Neck, Head, and per side Shoulder, UpperArm, LowerArm, Hand, UpperLeg, LowerLeg, Foot,
  Toes. Root stays at rest; extract root motion downstream. Fingers stay at rest; put the fixed hand
  shape on after the solve.
- **Keypoints (27):** every solved bone's head, plus HeadTop, HandTip.L/R and ToesTip.L/R.
- **Feet:** Foot, Toes and ToesTip per side. Their rest heights are the ground term's clearances (a
  heel or a ball does not sink below where it stands at rest). Foot and Toes give the two-view
  agreement while they move; with the feet planted it reads the other joints that move
  ([Gates](#gates)).
- **Limb paint:** left arm pink `#F53CD1`, right arm blue `#2F6BFF`, left leg yellow `#FFD21F`, right
  leg cyan `#19D3E0`, from the contract's .L/.R limbs. A limb's paint takes its chain's bones and the
  bones lying between its joints at rest (Auto-Rig Pro's `arm_twist`, `forearm_twist`, `thigh_twist`,
  `leg_twist`), so skin weighted to a twist bone is painted with its limb. The colours keep the
  reader's left and right apart, and the prompt names them.
- **Limits:** Euler XYZ in an anatomical frame per bone, so they mean the same whatever the bone's
  roll: Y along the bone, X the body's left-right axis off the bone (world +Z for the clavicle), Z =
  X x Y. X+ swings a limb backward (hip extension, knee flexion, arm back) and bends the spine
  forward; for a leg Z+ adducts. The right side mirrors Y and Z. `skeleton.py limits` prints the
  table. When the fit stays short of a pose the clip clearly shows, read the overlay first; when the
  readings are right, widen that bone's range in `LIMITS_DEG` and prepare the rig again.

## Stages

`scripts/twocam/twocam.py STAGE CHARACTER ...` runs each stage in upstream's folder layout under
`runs/<character>/`, the same on Windows, macOS and Linux (pure Python; Blender from `--blender` or
`BLENDER`). Run them in this order: `prepare` → `ref` → `film` → look at the H3 take → `dataset` →
`train` → `capture` → `prop` for a held prop → `bake`, then `loop` for a walk or run. A take that is wrong (halves out of step, colours swapped, a limb
lost) costs a reroll, not a dataset and a reader. `RIGGED.blend` is the exported FBX imported into
an empty file with its transforms applied (`character-autorig` → `scripts/autorig.py` writes the
FBX), not the Auto-Rig Pro working file: that one's control and twist bones change the keypoints
and the paint, and a reader from another character then refuses it as `--init`. Times are budgets for planning on a desktop CUDA
GPU, not promises; time the first 100 samples and the first epoch on a new machine.

| Stage | `twocam.py` | Script | Writes | Budget |
|---|---|---|---|---|
| 1 prepare | `prepare CHAR RIGGED.blend [--prop OBJECT]` | `blender/prepare_rig.py` | `rig/rig_info.json` (with `--prop`, its `twocam.prop`), `rig/twocam.blend` (painted copy) | seconds |
| 2 reference | `ref CHAR` | `blender/render_ref.py` | `ref/ref.png`, the first frame | a minute in Cycles |
| 3 prompt | | `make_prompt.py CHARACTER.json RIG_INFO.json "ACTION"` | `prompts/<move>.txt` | none |
| 4 film | `film CHAR MOVE SEED --server-label NAME` | `film.py run` → `comfy_asset_client.py` + `minimax_h3_i2v_api.json` | `videos/<move>/s<seed>/h3.mp4`, `film.json` | minutes per 5 s clip; one move per clip, two seeds |
| 5 dataset | `dataset CHAR` | `blender/render_dataset.py`, 3 processes | `dataset/<i>_{front,side}.png`, `_meta.json` (2,200 samples), `dataset_<k>.log` | about 9 min per 1,000 samples for one Cycles process at 16 samples; less at the default 8 with three processes |
| 6 reader | `train CHAR --cache` | `train.py` | `reader.pt` (the best epoch: weights, joint names, layout), `train.log` | under a minute per 1,000 samples per epoch at batch 20 with 12 GB VRAM free; 20 epochs from scratch, 12 with `--init` |
| 7 read | `capture CHAR VIDEO NAME [--state S]` | `detect.py` | `clips/<name>/det.npz`, `overlay.mp4` | seconds per clip on a GPU; time one clip on a CPU |
| 8 fit | (capture) | `solve.py --samples-out` | `motion.json`, `samples.json` | under a minute on a CPU for 124 frames |
| 9 gates | (capture) | `blender-retarget/scripts/motion_metrics.py samples.json --pops-min-move 0.03`; walk or run: `--state S --travel-mps auto` | `metrics.json` | seconds |
| 10 apply | (capture) | `blender/apply_motion.py ... --glb` | keyed rig, `joints.json`, `render/animation.glb` | seconds; renders extra |
| 11 prop | `prop CHAR NAME [--polarity dark\|light] [--prop-wrist-px PX] [--prop-weight W] [--prop-iters N]`, on a rig prepared with `--prop` | `prop_track.py` → `solve.py --prop-track` → `motion_metrics.py` → `apply_motion.py --glb` | `prop_track.json`, `prop_track_report.json`, `prop_overlay.mp4`; a new `motion.json`, `samples.json`, `solve.json`, `metrics.json` and GLB, the capture's kept as `*_noprop.*` | the track and one arm's refit; time one clip on a CPU |
| 12 bake | `bake CHAR NAME [--state S] [--render]` | `apply_motion.py --save keyed.blend` → `contact_bake.py` (Blender, `--legs contract --rig-info --readings samples.json`; walk or run: `--travel-mps auto`) → `motion_metrics.py`; `--render`: `blender/render_baked.py` | `keyed.blend`, `baked.blend`, `baked_samples.npz`, `bake.json`, `bake_metrics.json`; `--render`: `baked/{front,side}/` frames, `baked.mp4` (front \| side, with ffmpeg) | seconds; a render of 124 frames, minutes in Cycles at 32 samples |
| 13 loop | `loop CHAR NAME [--state walk\|run]` | `motion_metrics.py --loop --pops-min-move 0.03` → `contact_bake.py --sample-only --loop-report` (Blender) → `motion_metrics.py` on the cut | `loop.json`, `cut.npz`, `loop.blend`, `cut_sample.json`, `cut_metrics.json` | seconds |

Stages 1, 2, 5 and 6 run once per character; 3, 4, 7–10 and 12 once per move, 11 once per move with
a held prop, 13 once per walk or run.
After them the back half continues in `reference/pipeline.md` (FBX, the engine import, the record); the motion is
already on the character's own skeleton, so no retarget. Every stage prints one JSON summary and
exits 0 when every step passed, 2 when a gate failed (capture and bake carry on, so the overlay, fit
and GLB are there to read; `prop` stops at a failed track with the free fit back in place and carries
on past a failed solve gate; `loop` stops at a failed search, before it samples a cut), 1 on refused
input or an error (the stage stops there); each step reports its
`seconds`. `capture` exits 2 on the solve's `foot_slide_p95_m` by design: the feet are unlocked until
`bake` locks them, so read its other gates and go on to `bake`.

**Dataset.** Each sample draws from its own seed (`--seed`, its index), so a sample is the same
whichever process renders it, and a stopped run resumes where its metas end. Render data persists
between renders: the front and the side of a sample, and the next pose, reuse the scene's BVH. The
defaults are Cycles at 8 samples with the denoiser on the GPU, scale 0.6, PNGs written uncompressed;
`twocam.py dataset` splits `--count` over `--procs` processes (3) and the CPU threads between them,
and passes `--engine`, `--device`, `--samples`, `--scale` and `--png-compression`. Keep Cycles: in a
comparison on the same character, `--engine eevee` rendered the set more slowly and its reader read
the same clips no better (detect confidence, reprojection); `workbench` is for the selftests.
Uncompressed, a sample takes about 1.5 MB on disk (both views at scale 0.6), and `train --cache`
adds about 0.75 MB per view; plan the disk for the set before rendering it. `--png-compression`
1–9 writes smaller files and spends render time on it, worth it only when disk is short.

**Film.** `film.py run` sets the template's node 1 (the uploaded `ref.png`), node 7 (`prompt` from
the prompt file, `width` 1376, `height` 768, `length` 124: 5 s on H3's 17k+5 grid at 24 fps) and
node 8 (`noise_seed`), and names the server with `--server-label`, never its address. Confirm the
size before the first clip: `film.py object-info --out oi.json` saves the node's own width and height
min, max and step, and `film.py run ... --object-info oi.json` refuses a size it would not take. If
1376 is refused, use 1344 x 768 and set the same width in the character's `layout` before stage 1.
The prompt states silence, and the audio track is dropped (`ffmpeg -an`; without ffmpeg the file
keeps it, which detect never reads).

**Prompt.** One action sentence per clip, in the courier run's words:

```bash
python3 make_prompt.py runner.json runs/runner/rig/rig_info.json \
  "the runner crouches, leaps and throws a right punch at the top, then lands." \
  --out runs/runner/prompts/jump_punch.txt
```

`runner.json`: `{"name": "runner", "noun": "courier runner", "describe": "a lean courier in a grey
jacket, cargo trousers and trainers"}`. The template pins both halves to one moment from two locked
cameras, the model unchanged, the colours unswapped, the body count, the character centred and on
the same spot.

**A walk in place.** Because the character stays on one spot, a walk or run is filmed on a belt: the
stance foot slides backward at the walking speed and never comes under the 0.15 m/s of a plant. Give
the state at capture:

```bash
python3 twocam.py capture runner runs/runner/videos/walk/s1/h3.mp4 walk --state walk
python3 twocam.py bake runner walk
python3 twocam.py loop runner walk
```

With `--state walk` or `run`, `motion_metrics` and `contact_bake` take `--travel-mps auto`: the belt's
speed is read from the feet's stance and added back before the plant test, and each foot is locked in
the belt frame, so it keeps moving at the belt's speed in the clip and stands still once the character
travels at that speed. The clip stays in place; `travel_mps` in `bake.json` is the speed a controller
moves it at. `bake` reads the state from `clips/<name>/metrics.json` and records the one it ran with
in `bake.json` (`state`, `none` without one); `loop` reads that record and refuses anything but a walk
or run. `--state` overrides both. Without a state there is no travel and no coverage gate, and a belt
walk passes on its opening stand, so a walk always takes `--state`. `plant_coverage_min` is the gate
that catches a walk whose feet were not planted: it counts only the frames outside a two-foot stand,
so a stand of any length cannot fill it.

An estimate of `[0, 0]` means no belt was found: the feet stand, or they drift over the ground at more
than half their stance speed, and a skating foot stays a failure. The estimate leaves out the frames
where both feet stand and the samples of a foot landing or lifting, so neither a long stand nor a short
stance moves it. A take it still misreads fails the coverage gate; give that one its speed by hand
(`contact_bake.py --travel-mps VX,VY`).

**Reader.** DINOv2 ViT-B/14 with registers and a small conv head, one 128 x 128 heatmap per joint,
fine-tuned on the dataset's random poses laid on random backdrops and degraded like video (framing,
colour, blur, rescale, noise, JPEG). Samples whose index is a multiple of 25 are held out and read
unaugmented, so their error compares between epochs and runs. `--epochs` (20 from scratch, 12 with
`--init`) runs in full: the learning rate warms up over 300 steps, then follows a cosine over the
epochs, and `reader.pt` is always the best epoch, which the gate reads. Early stops are off by
default: a reader stopped before the cosine ends reads video less well (lower detect confidence,
higher reprojection). `--patience N` stops after N evals past the warmup that improve the best by less
than `--min-delta` (0.1 px); a warm start's held-out error rises while its rate warms up, so the
evals inside the warmup never count. `--target-px PX` stops at the first eval at or under PX, for a
quick preview reader only. `--cache` decodes the PNGs once into a
uint8 memmap in `dataset/.twocam_cache/` (rewritten renders are decoded again); `--follow` starts
training while the dataset still renders (the folder is read again each epoch); `--init OLD.pt`
warm-starts from another reader with the same joint names and refuses any other. Batches travel as
uint8 and are normalised on the GPU, with TF32, a fused AdamW and SDPA attention on CUDA.

**Fit.** Blender's forward kinematics in torch, every Euler angle squashed into its limits by a
sigmoid, fitted in both views at once. It scores the clip first (agreement, height gap, best lag) and
time-warps the front view onto the side view when that cuts the height gap by more than 15 %. It
starts from an analytic IK pose aimed at the triangulated joints, with the root from a weighted Kabsch
fit, and anneals a robust Cauchy reprojection loss from 40 px to 6 px over 1,500 Adam steps, plus
joint acceleration (weight 0.005; `--acc-weight`), angular velocity, a pull to rest and the ground
term. The acceleration term is robust per joint and frame: quadratic up to `--acc-delta-px` (10
px/frame²), then Cauchy (δ² log(1 + a²/δ²)). Reading jitter sits under δ and is smoothed as before; a
strike's hand (100-200 px/frame²) costs only a log, so the fit follows the punch instead of trading it
for a smooth path the bounded reprojection loss lets through (`--acc-delta-px 0` is the old quadratic
term, the default with `--compat-anymove`). Raise `--acc-weight` when the joints jitter on a clean
clip. A whip that swings the arm well past 100° in two frames can still be missed with either term
(neither the acceleration term, the velocity term nor more steps changes it); read the overlay at
`limb_worst`.

## Gates

| Gate | Script | Default | Fails when |
|---|---|---|---|
| `film.size_step`, `film.size_range`, `film.aspect`, `film.frames` | film | 32 step, the node's range, 16:9, 124 | before submission for size; after download for frames, counted by opencv, else `ffprobe -count_frames`; with neither the gate is listed and fails |
| `ref.inside_frame`, `ref.on_ground` | render_ref | | the character is cut off, or stands off the ground row by more than 3 px |
| `dataset.in_view`, `dataset.written` | render_dataset | 95 % | poses leave the frame; files missing |
| `reader.val_mean_px` | train | 8 px x H / 768 | the best epoch's held-out mean error is above it |
| `detect.calibration`, `detect.mean_conf_*` | detect | 0.3 | ECC did not lock the clip onto `ref.png`; the reader is unsure |
| `two_view_agreement` | solve, motion_metrics | >= 0.8 | heights do not correlate between the halves: the video model animated the views differently. Read from the feet that move, or with the feet planted from the worst limb among the other joints that move (`paw_agreement.agreement_source`, `limb_scores`, `worst_limb`). Only frames where a joint reads at confidence >= 0.3 in both views count (`paw_agreement.frames_used` for the feet) |
| `plant_coverage_min` | motion_metrics, `--state walk\|run` | walk >= 0.15, run >= 0.10 (`--plant-coverage-min`) | the foot that plants least is planted on too small a share of the frames outside a two-foot stand (`plants.<side>.coverage_outside_stand`, `stand_frames`): a belt walk measured without its travel, feet that never stand, or a take that is all stand |
| `two_view_reprojection_p95_px` | solve, motion_metrics | <= 8 px x H / 768 | per frame, the median over joints of the front left-right and the side error, averaged over the views, p95 over frames |
| `two_view_limb_reprojection_px` | solve | <= 32 px x H / 768 (`--limb-px`) | per frame, the worst hand or foot, each on the same axes averaged over the views that read it at confidence >= 0.3; the median of each 3-frame run, worst run. `frame` names it, `limb_worst` lists the five worst frames |
| `prop.track_low_share` | prop_track | <= 0.25 | too many frames score under 0.45 of the clip's median best score: they carry an interpolated direction, not a reading |
| `prop.track_vs_hand` | prop_track | >= 0, or the hand-fixed line at >= 0.85 of each frame's best | the tracked line covers the picture's thin line less well than the prop where the fitted hand holds it: the track followed something else |
| `prop.track_evidence` | prop_track | >= 0.5 | on too few frames the tracked line scores at least 0.15 and beats by 0.03 the directions more than 25° from it and from the forearm, the strongest of them set aside: grain, or no prop in the picture |
| `prop.track_off_forearm` | prop_track | <= 0.5 | on too many frames the tracked line lies within 25° of the wrist-to-elbow direction: a sleeve or the arm's outline |
| `prop.axis_error_p95_deg` | solve `--prop-track` | <= 15° | the angle between the prop's axis on the solved hand and the track, p95 over frames |
| `prop.axis_error_worst3_deg` | solve `--prop-track` | <= 30° | the same angle, the worst mean over 3 consecutive frames |
| `exam.max_cm` | exam | `--max-worst-cm` (strike exam: 3 cm) | the worst joint on the worst frame is further from the truth |
| `exam.mean_cm` | exam | 1 cm | the synthetic exam's mean joint error is above it |

Every script prints one JSON object (Blender scripts one `TWOCAM_JSON` line) and exits 0 when every
gate passed, 2 when a gate failed, 1 on refused input or an error. The agreement reads a joint only
on frames where both views are confident about it (0.3, detect's `--min-conf`): a foot hidden behind
the other leg in the side view reads at low confidence, somewhere else (on a hand), and those frames
would drag the correlation down though the views agree. A foot needs 8 such frames and a quarter of
the clip. A foot read confidently on fewer frames than that gives no correlation; when no foot counts
and one was read that little, the gate fails with no value and `unread` names the feet (reshoot, or
after looking at the overlay pass `--agreement-min -1`).

A planted foot's height is reader noise, so a foot counts only when its height spreads at least
4.5 px x H / 768 in either view. The spread is the standard deviation clipped to the 5th-95th
percentiles: a footfall keeps it and one misread frame does not, so a foot stepping in one view alone
counts and scores near 0. When every foot was read and none counts (a strike with both feet planted),
the score comes from the other joints that move: at least 3 of them, each spreading at least
6.5 px x H / 768 in either view, as read and relative to its base. An arm or leg joint's base is its
own limb's root (the rig's upper arm or thigh joint), any other joint's is the root, so a bow both
views share cannot vouch for a limb. The score is the worst limb's mean correlation, so one arm that
differs between the views fails the clip however well the rest agree.
`paw_agreement.agreement_source` says which it read (`feet` or `moving_joints`), `limb_scores` and
`worst_limb` name the limb, `joints_used` the joints and `moving_joints` their correlations. With
fewer than 3 the gate is left out with a warning, and the clip is judged by reprojection and the
overlay.

`solve.py --samples-out` writes `motion-samples/1` with the `two_view` block (`agreement`,
`reprojection_px` per frame, `frame_height_px`), feet `Foot`/`Toes`, the segments and knee and elbow
limits, so `motion_metrics.py` gates plants, ground, jitter, limits and pops on the same clip. Two
more fields let it tell the fit from the video:

- `sole_offsets`: each foot joint's rest height above the ground (`rig_info.json` →
  `twocam.ground`). A foot's sole is the lowest of its joints' heights minus their offsets, so a
  plant is found though the ankle stands well above the sole. `contact_bake.py --rig-info` reads
  the same offsets.
- `reading_joints` (with `reading_names`): the joints triangulated straight from the two views'
  readings, per frame. A pop on a segment whose ends both have readings is compared with the
  readings' own segment speed: a spike the readings show too is in the video (a fast strike, a snap
  the model drew) and is reported as `pops_in_source`, not gated; only the spikes the fit added
  count in the gated `pops`. `contact_bake.py --readings samples.json` (passed by `twocam.py bake`)
  carries them into `baked_samples.npz` under the rig's own bone names, through `rig_info.json` →
  `twocam.contract_names`; a twist bone between two read joints (Auto-Rig Pro's `leg_twist.l`) is read
  at its place along that segment, so the bake keeps the same split. `pops.count` and
  `pops_in_source.count` are one per frame and joint: the twist segment turns with the shin, so
  their spike is one event (`segments` counts both).

`solve.py --despike` (on by default; `--no-despike` turns it off) replaces a one- or two-frame pop
the fit added with a slerp of the bone's local rotation between the neighbouring frames, recomputes
the joints and lists what it changed (`despiked`: bone, frames). `twocam.py capture` also passes
`--pops-min-move 0.03`: a spike counts only when it moves the segment's end by 3 cm, which
reading noise on a short segment does not (the clavicle, Hips to Spine, Spine to Chest, Head to
HeadTop, Hand to HandTip, Toes to ToesTip). A gated pop left after that is the fit's: read the
overlay at its frames; on a short segment of a clean overlay raise `--acc-weight`. Spikes under
`pops_in_source` are judged on the overlay: keep them when the move should snap, reroll the seed
when the video glitched. The jitter gate is source-relative the same way: the 0.1 s high-pass reads
a three-frame punch as jitter, so with `reading_joints` each joint's jitter less 1.2 x the readings'
at the same frame and joint is gated (`jitter_over_source_mps2`; the absolute `jitter_mps2` stays in
the report). The fingers ride the hand with no readings of their own: they take the hand's jitter
allowance, and their pops are held to the forearm-to-hand readings. A strike the video has passes
the bake; jitter or a pop on frames where the readings are calm is still the fit's or the bake's.
Do not raise `--acc-weight` for a strike the readings show: it flattens the punch again.

The limb gate exists because the median over 37 joints cannot see one arm: a punch the fit smoothed
away is a hand and two arm joints, off by 100 px for three to six frames, and the median stays at a
few px. It is a run, not a p95 over frames, because three frames of a 124-frame clip sit above any
p95. A hand the reader is unsure of (front confidence 0.3-0.5) reads 20-30 px off on a good fit;
that is the floor under the limit.

`two_view_reprojection` cannot see two views that disagree: the front view constrains only x, so any
front and side pair reprojects well. Only `two_view_agreement` catches a disagreement. A limb moving
in one view alone scores near 0 and fails it. A difference confined to the end of a limb weighs less:
the limb's score is the mean over its joints, so a forearm that differs under an upper arm in step
lands close to the 0.8 limit. Read the overlay on a clip that passes near it.

## The exam

Run it after preparing a character, and after any change to limits or the fit:

```bash
python3 exam.py make rig/rig_info.json truth.json --seed 7 --frames 124
Blender -b --factory-startup -P blender/apply_motion.py -- rig/twocam.blend rig/rig_info.json \
  truth.json exam --views front,side --engine workbench --paint
python3 exam.py det rig/rig_info.json exam/joints.json det.npz --noise-px 2   # a perfect reader, plus noise
python3 solve.py det.npz rig/rig_info.json solved.json
python3 exam.py score exam/joints.json solved.json                             # gate: mean <= 1 cm
python3 exam.py video rig/rig_info.json exam exam.mp4                           # the same motion as a clip
```

A strike exam checks the acceleration term: `exam.py make ... --strike-frame 60` plants a hand whip
(the arm forward and up and back in five frames, scaled to `--strike-px`, 200 px/frame² at 768 px),
and `exam.py score ... --max-worst-cm 3` gates the worst joint, since five frames of one hand barely
move the mean. The robust term follows it; `solve.py --acc-delta-px 0` misses it by tens of cm and
fails `two_view_limb_reprojection_px`.

To see the agreement gate fail, film a second motion on the side view: `exam.py make` it with another
seed, `exam.py fk` it to `other.json`, then `exam.py det ... --side-joints other.json`; `solve.py`
exits 2 on `two_view_agreement`.

The made-up motion moves every bone inside its limits and keeps the feet above the floor. `det` skips
the reader, so the score isolates the fit; reading `exam.mp4` through `detect.py` with the
character's reader adds the reader's error. `solve.py --compat-anymove creature.json` fits an
upstream rig_info with upstream's names and constants, for comparing with upstream on its examples.

## Reuse

- **One reader per character, trained once.** Every new move is then `film` → `capture` (→ `bake`):
  one clip, read and fitted in minutes. A new mesh, outfit or proportion needs a dataset and a
  reader again.
- **The next character on the same contract** starts from the last one's reader: about 1,000 new
  samples, `twocam.py dataset courier2 --count 1000`, then `twocam.py train courier2 --init
  runs/runner/reader.pt --cache`, 12 epochs by default, a few minutes. The joint names must match
  exactly (`train.py` refuses others); the gate is the same as for a fresh reader. Leave
  `--patience` and `--target-px` off: a warm start's best eval is often its first.
- **Rendering and training at once:** start `train --follow` once the first few hundred samples
  are written; the samples rendered since join at each epoch.

## A held prop

The courier's Mallet is a rigid child of the hand bone from the blend to the FBX: never skinned,
never keyed on its own. Two views do not resolve twist about the forearm, so a strike's arm can fit
while the hand is turned and the Mallet points the wrong way. The Mallet is in both pictures, so the
`prop` stage reads its direction there and turns the hand to it.

```bash
python3 twocam.py prepare runner RIGGED.blend --prop Mallet
python3 twocam.py capture runner runs/runner/videos/strike/s1/h3.mp4 strike
python3 twocam.py prop runner strike
python3 twocam.py bake runner strike --render
```

**1, prepare.** Attach the Mallet to the hand bone in `RIGGED.blend`, at rest, with the object's
origin on the grip (`blender-character-rig` → `reference/prop-on-bone.md`). `ref` renders it into the
first frame and `dataset` into every sample, so the video and the reader both see it. It is parented,
not skinned, so it takes no limb paint. A shape key on the body, at value 1 in `RIGGED.blend`, can
close the fingers round the handle without touching the solved bones.

`--prop Mallet` adds `twocam.prop` to `rig_info.json` (`object`, `bone`, `grip_local`, `axis_local`,
`length`) and changes nothing else in it; a rig prepared without the flag takes it by running
`prepare` again. `axis_local` is the shaft: the principal axis of the faces by area, refined through
the medians of slices along it, so a heavy or one-sided head does not tilt it. `prepare` exits 1 on a
mesh not parented to a solved bone, an origin further from the shaft than a quarter of the prop's span
(at least 10 cm), or further from the bone than 0.25 m or three bone lengths, whichever is more. The
`prop` stage takes a hand bone only.

**2, capture.** The action sentence names what the prop does: "the courier raises the Mallet over
the right shoulder and brings it down in front, both feet planted."

**3, prop.** After `capture`, before `bake`.

- `prop_track.py` finds the thin lines in each view that are darker than the view's median grey
  (`--polarity light` for a prop paler than the wall), scores directions from the grip in both views
  at once and follows one path through the clip. A frame it cannot read takes the direction
  interpolated between the read frames around it. Its four `prop.track_*` gates ([Gates](#gates))
  stop the stage before the solve, with the free fit back in place.
- `solve.py --prop-track` refits the upper arm, forearm and hand, with the root and the other bones
  held and the joint limits unchanged. A robust term pulls the hand's prop axis onto the track
  (`--prop-weight`, 150; `--prop-iters`, 400), so a frame the track got wrong stops pulling. A hinge
  lets the wrist leave the free fit by `--prop-wrist-px` (24 px x H / 768) and charges for anything
  past it. The hinge is a penalty, not a wall.
- The first run keeps the capture's motion, samples, metrics, solve report and GLB as `*_noprop.*`,
  and every run starts again from them, so a rerun with other values does not build on the last one.
  A new `capture` of the clip removes them and the old track.
- The stage reads the video the capture's solve report records (`--video` overrides it) and measures
  with the capture's state and travel, so a walk with a prop stays a walk (`--state` overrides it).
  `--device` picks where the track and the refit run.

**4, read the result.** The two files answer different questions.

- `prop_overlay.mp4` draws the tracked line over the take, green on a read frame and orange on an
  interpolated one. It says whether the track is on the Mallet. It does not show the solved hand.
  On a re-timed clip each frame pairs the two pictures the track read, so its front half is the
  matched moment. Look at it first, across the whole clip and not only at the top of the swing and
  the impact, and at any `excursion_frames` in `prop_track_report.json` (short out-and-back runs of
  the path, listed and not gated).
- The `prop` block of `solve.json` says whether the hand reached the track and what that cost:
  `axis_error_p95_deg`, `axis_error_worst3_deg`, `axis_error_max_deg` and `worst_frame` measure the
  hand against the track, not against the truth; `floor_p95_deg` is the lowest error the search's
  forearm and hand candidates reach inside the limits, the wrist budget set aside;
  `hand_shift_px` (`p95`, `worst3`, `max`) and `elbow_shift_px` (`p95`, `max`) are how far those joints
  moved from the free fit; `despike_kept` lists a pop that could not be repaired without losing the prop's direction.

**The trade-off.** The term buys the Mallet's direction with wrist position: to turn the prop, the
fit moves a wrist the two views also read. Read `prop.hand_shift_px` and `prop.elbow_shift_px` on
every clip, and `two_view_limb_reprojection_px` beside them. The default budget sits under that
gate's 32 px, with room for the reader's own error, so whatever the budget gains comes out of the
gate's margin. Raise `--prop-wrist-px` only after looking at the overlay, when the line is on the
Mallet, `hand_shift_px.max` sits at the budget and the axis error stays above `floor_p95_deg`. An
error near the floor is not bought by a larger budget. A line that is off the Mallet is a track to
fix or a take to reroll: more budget only moves the wrist further for a wrong direction.

**5, bake.** Run `bake` after `prop`, and `loop` after that for a walk or run. A `prop` run does not
invalidate an earlier bake, and `loop` cuts whatever `baked.blend` is there. Compare the Mallet in
`baked.mp4` with the take at the extreme frames, and check that it stayed on the grip with `brt_drift`
(`blender-retarget`).

**What the gates cannot see.**

- A real line in the picture that is not the prop, away from the forearm. A stray line followed for
  up to three frames passes. A line as strong as the prop through the grip can take the track from
  the first frame and hold it for the whole clip with all four gates passing, even when the Mallet
  starts on the hand-fixed line. Only the overlay, read across the clip, shows it.
- A track that failed its gates, when `solve.py` is run by hand: only the runner stops there.
- The prop's contact with the ground. Nothing solves it, so the far tip can sit slightly under the
  floor.

## A Windows host

- Run the runner with the venv's interpreter: `venv\Scripts\python.exe twocam.py train runner
  --cache`. Blender comes from `--blender` or `BLENDER`, else `blender` on `PATH`, else the newest
  `C:\Program Files\Blender Foundation\Blender *\blender.exe`.
- A process started in an SSH session dies with it. Start long jobs (dataset, train) through WMI,
  which gives them no session, and follow their log:

  ```powershell
  Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments @{ CommandLine =
    'cmd /c "cd /d D:\twocam && venv\Scripts\python.exe twocam.py train runner --cache > runs\runner\train_console.log 2>&1"' }
  Get-Content runs\runner\train.log -Wait
  ```

- On a console in a legacy code page (cp932, cp950 and the like), set `PYTHONIOENCODING=utf-8` before
  running a script directly: otherwise a non-ASCII character in a path or a log line stops it with
  `UnicodeEncodeError`. The runner sets it for every child and never stops on a child's line.
- DataLoader workers start under spawn on Windows; `train.py`'s dataset is a module-level class
  that pickles, so `--workers 8` works there as on Linux, and every run drops its `--cache` memmaps
  when it ends, so the cache folder can be rebuilt or removed afterwards.
- A venv made with `--system-site-packages` can inherit a CPU-only torch. Install the CUDA build
  inside the venv and check `python -c "import torch; print(torch.cuda.is_available())"` before the
  first job.
- A Hugging Face cache needs symlinks: keep it on an NTFS volume, not exFAT.
- Packing the code on a Mac, set `COPYFILE_DISABLE=1` for `tar` so no `._` files travel. Unpacking
  on exFAT, `tar` may warn that it cannot restore times.
- Render the dataset on the training machine, with a portable Blender given through `--blender`.
- To know a job ended, wait on a done file the job writes. A match on process command lines can
  match the waiting command itself and never return.

## Licence and the sales territory

Local MiniMax H3 runs on open weights under the H3 community licence, whose V.4 restricts outputs
outside its territory. `film.py` writes `licence: {"source": "minimax-h3-local", "territory":
{"excludes": ["US", "EU", "UK", "KR"]}}` into the clip's record (`art-asset-registry` →
`reference/licences.md`). Record the clip, then the solved motion with a `depends-on` link to it, so
the registry's territory rule reaches the motion without copying the licence:

```bash
python3 registry.py ingest --json runs/runner/videos/jump_punch/s1/film.json --kind other \
  --source generated --write
python3 registry.py ingest --json runs/runner/clips/jump_punch/solve.json --kind clip \
  --source generated --link depends-on=<the clip's id> --write
```

With `Sales territory: undecided` in `ART_DIRECTION.md`, `check` warns; when the declared territory
meets the exclusions, it refuses to approve the motion.

**Upgrade track.** When a move must ship where local H3 output may not, regenerate its clip on H3 Max
hosted on fal, under fal's terms (`fal-h3`, `worldwide`), from the same `ref.png` and prompt, record
it with that licence, capture it with the same reader and solve, and supersede the old clip. This is
a person's decision after the demo, not a gate's.

## Limits

- **Mac:** reading and fitting run on the CPU; training does not run on a Mac (`train.py` refuses
  MPS). Train on a CUDA machine and copy `reader.pt` back. Autocast to bf16 is used on CUDA only.
- **One reader per character.** A new mesh, outfit or proportion needs its dataset and reader again
  (warm-started with `--init`, see [Reuse](#reuse)).
- **What two orthographic views cannot see:** twist about a bone, a hand hidden behind the body in
  both views, fingers. Twist is resolved in one case only, a hand holding a tracked rigid prop
  ([A held prop](#a-held-prop)). Contact with another character is not solved.
- **What the prop tracker reads:** a thin prop with contrast against the studio wall. It looks for
  lines narrower than 13 px x H / 768 and at least 5 grey levels off the view's median, so a thick
  prop, or one close to the wall's grey, reads weakly or not at all.
- **Prop contact with the ground is not solved:** a tip can sit slightly under the floor. Check the
  extreme frames.
- **Video models drift:** the halves play out of step (the time warp catches a constant or slow
  lag), limb colours swap, or a limb appears or vanishes. Reroll the seed before tuning the fit.
- **Root motion:** the solve moves Hips; split travel onto Root in the shared cleanup. A walk filmed
  in place has none to split: its speed is `travel_mps`.

## Not ported

- `mocap/fal.py` and `mocap/generate.py` (the fal queue client): filming goes through ComfyUI.
- `mocap/lora.py` and the LoRA set builder. To train a two-camera H3 LoRA later, confirm first that
  musubi-tuner's `--task fl2va` trains on the installed H3 weights and that the result loads in the
  `LoraLoaderModelOnly` node of `minimax_h3_i2v_api.json`; the dataset would be clips re-rendered
  from solved motions, so the halves are in step by construction. A LoRA on H3 carries H3's
  community licence.
- The fur springs of `apply_motion.py`, the showcase video, the mesh preparation and rig building
  (character-autorig and the contract replace them), and upstream's quadruped assets.
