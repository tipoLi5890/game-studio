# Fit the mesh to the clip pack's skeleton — rig once, play every clip unchanged

> Part of the `blender-character-rig` skill. The stages run headless:
> `reference/headless-pipeline.md`. When this route beats retargeting, with the numbers:
> `blender-retarget` → `reference/route-bakeoff.md`.

**The character fits the skeleton; the skeleton does not fit the character.** When one purchased
or captured pack supplies the motion, its skeleton becomes the canonical one. Each new character
moves that skeleton's joints onto its mesh once, and every clip in the pack then plays as bought,
Generic, with no per-clip step. In one game, 75 purchased clips played on two fitted
characters with limb directions within 0.0002° of the same clip on the pack's own body.

## What fit may change, and what it may not

| Kept exactly as the pack's | Changed per character |
|---|---|
| bone names, parents, the root node and its transform | joint positions, so bone lengths |
| every bone's **rest rotation** (its local axes, the roll convention every clip assumes) | the mesh, posed into the pack's rest pose |
| the bone count; no bone added except sockets | sockets for props, children of a hand bone |

A clip key is a rotation away from the bone's rest, so the rest rotations are the contract: gate
them (`rest_rotation_max_deg` < 0.5°; measured 0.00002°). Names and parents are gated at 0
differences, the bone count exactly.

## The fit, step by step

1. **Survey both bodies the same way.** Slice the pack's own body and the character's mesh with
   `bcr_survey`'s method (cross-section outlines: crotch, shoulder line, neck, top, torso and leg
   centre lines, shoulder to fingertip). Read each pack joint in those body-relative coordinates
   and write it back in the character's. Average left and right into a mirror pair.
2. **Canonical scale.** `k = pack hip height / character hip height`. Scale the whole character by
   `k`, so the hip translation in every standard clip lands at this character's hip unchanged; the
   Unity prefab root takes `display_scale = 1 / k` to give back the real height (one character:
   k = 1.056487, display 0.946533). Put the root node where the pack's clip files put it.
3. **Build the armature in the mesh's pose.** Limbs, neck and head are swung from the pack's
   direction onto the measured one (shortest arc, the pack's roll kept); hip and spine untouched.
4. **Bake the mesh into the pack's rest pose; the skeleton is not edited.** The mesh is A-pose,
   the pack T-pose. Step 3 leaves two skeletons with the same bone names: the one laid on the mesh
   and the pack's rest one (its rotations exactly) at this character's joints. The bake moves the
   mesh from the first to the second once, and its result is the bind shape for good
   ([the rest-pose bake](#the-rest-pose-bake)). The weights that carry it, in order of preference:
   - **A donor rig's weights.** A solver-bound rig of the same model in the same pose (the
     `character-autorig` export of the prep mesh): `scripts/bcr_weight_donor.py` gives each vertex
     its nearest donor vertex's weights, the donor's bones folded onto the pack's (twist bones into
     their limb, fingers into the hand; `resources/arp_unity_fold.json` for an Auto-Rig Pro
     export). Its gates: `donor.nearest_p95` < 0.005 H, `donor.unmapped` 0, `donor.unweighted`
     0, `donor.max_influences`, `donor.weight_sum`.
   - **No donor** (no Auto-Rig Pro on the machine): `bcr_skin`'s positional weights on the
     step-3 skeleton, through the same bake and its shoulder handover. The shoulder top comes out
     level, but the underside of the upper arm sags into a web; look at the picture.

   ```bash
   blender -b --factory-startup --python scripts/bcr_weight_donor.py -- \
     --target prep/runner.blend --donor rig/Runner.fbx --rig fit/runner_mesh_pose.blend \
     --into fit/runner_mesh_pose.blend --map fit/runner.map.json --out fit/runner_donor.blend
   blender -b --factory-startup --python scripts/bcr_rest_bake.py -- \
     --modelled fit/runner_donor.blend --modelled-rig fit/runner_mesh_pose.blend \
     --rest-rig fit/runner_rest.blend --map fit/runner.map.json --out fit/runner_baked.blend
   blender -b --factory-startup --python scripts/rest_gate.py -- \
     --modelled fit/runner_mesh_pose.blend --rest fit/runner_baked.blend \
     --modelled-rig fit/runner_mesh_pose.blend --rest-rig fit/runner_rest.blend \
     --map fit/runner.map.json --out fit/runner.rest_gate.json
   ```

   The donor is matched against the prep mesh, at the donor's own scale (the alignment only
   moves it), and the weights land on the mesh step 2 scaled (`--into`, the same vertex order).
   `--map` is the pack skeleton's contract map (`{"bones": {contract: name}}` or a `contract_map`
   report). A fold target the map does not name (a spine bone the pack lacks) counts in
   `donor.unmapped`: edit a copy of the fold file to point it at the pack's bone. The donor's
   map and the bake's are not always one file ([below](#the-rest-pose-bake)). The bake writes out the file it read the mesh from
   (or `--base`, an existing rest mesh being repaired) with only the vertex positions replaced, so
   the donor's groups come along when its output is the `--modelled` file. To repair an existing
   rest mesh, put the donor's groups on it first (`--into` that file), then bake with that output
   as both `--weights` and `--base`. The bake measures its own result with
   `rest_gate.py`'s gates; run `rest_gate.py` alone on a bake made any other way. All three exit
   0 pass, 2 a gate failed, 3 an unreadable input, 1 a refused input: a stage that wraps them maps
   2 onto its own gate failure.
5. **Sockets.** The pack's demo prop, bone-parented to the hand in every clip file, is the grip
   convention: the socket sits at the prop's grip in the hand's local frame, scaled by the hand
   ratio. A second socket for the prop's working point (a mallet head's striking face, +Y along the
   face normal) is measured from the game's own prop mesh. The prop mesh is bone-parented to the
   socket.

## The rest-pose bake

**A notch in the bind pose is not a weight fault.** The bind pose is the mesh itself, not a skin
evaluated on it: every clip key is a rotation away from that shape, so whatever the bake left at
the shoulder is carried into every frame, and no weight set applied afterwards lifts it. A gate
that compares a pose with the rig's own bind pose reads such a notch as zero. Re-bake it.

**Why a plain bake fails.** Weights computed by position give part of the outer deltoid to the
clavicle. Blended linearly while the arm swings up from the A-pose, that skin stays behind: the
shoulder top sinks into a notch between the trapezius and the upper arm, and the upper arm's
outline drops. The bake is offline, so `bcr_rest_bake.py` does what a game skin cannot:

| Step | Flag (default) | What it does |
|---|---|---|
| handover | `--handover 100,200` | on the outer side of each shoulder the arm's share runs from 1 to 0 by the angle about the shoulder joint (0 down the arm, 90 straight out of the deltoid, about 150 the shoulder top), so the whole deltoid goes with the arm |
| armpit | `--armpit-smooth 20` | the armpit side keeps the transport weights, their arm share averaged over the mesh edges near the joint |
| blend | `--blend dqs` | dual quaternions: a vertex shared by two bones turns about the joint instead of cutting the corner |
| relax | `--relax 4` | delta mush: smooth the baked mesh, add back the modelled detail turned with each vertex |
| mask | (the upper body) | only vertices weighted to the chest, neck, head and arm chains move; the rest keep their coordinates bit for bit |

**The gates measure against the modelled mesh**, the modelled arm carried rigidly onto the rest
skeleton's upper arm, which is what an undamaged bake looks like:

| Gate | Limit | Reads |
|---|---|---|
| `fit.rest_notch` | ≤ 0.009 H | how far the front outline's top falls under its own upper hull between the neck and the upper arm |
| `fit.rest_deltoid_drop` | ≤ 0.003 H | the outer upper-arm outline's largest shortfall against the rigid carry |
| `fit.vertex_order` | true | same vertices and faces in the same order |
| `bake.outside_mask_move` | 0 | the largest move of a vertex outside the mask |
| `bake.rigid_check` | ≤ 0.0005 H | vertices one bone holds alone, against that bone's rigid move |
| `bake.rig_unchanged` | true | both rig files hash the same after the run |

`fit.modelled_notch` (the model's own muscle line, which a good bake keeps) and the edge-length
ratios near the shoulder are reported only. H is the modelled mesh's height.

**The defaults are one tested combination, not constants.** Another body or arm angle is held by
the gates. When one fails, move the handover first: too narrow squeezes a fold out over the
shoulder top, too wide presses a dent above the clavicle. Then the armpit smoothing (a pinched web
under the arm); the relax passes last. The limits are not loosened.

- **A steep trapezius**: on a body whose shoulder line slopes steeply to the neck, the default
  `--handover 100,200` can leave `fit.rest_notch` on a shallow saddle between the trapezius slope
  and the top of the upper arm, its deepest point inside the shoulder joint. Raising the upper end
  toward the neck (`100,230`) lifts the trapezius with the arm and lowers the reading; narrowing it
  (`100,180`) changes little. After each change, look for a new fold and a dent above the clavicle.
- Radii and windows in the scripts are shares of H, so two bodies of different height do not get
  the same metres; a method tuned in fixed metres will differ slightly. That is by design.

**Two role maps.** The donor's `--map` sends contract names to the target skeleton by anatomy: a
pack whose chest bone sits where the contract's `UpperChest` is maps `UpperChest` to it and
`Chest` to the spine bone below. The bake's `--map` decides the upper body (`Chest`, `Neck`,
`Head` and the arm chains): give `Chest` the bone where the upper-body mask should start. The
contract map there puts a mid-spine bone in the mask and moves several hundred more vertices
around the waist while every gate still passes. Read `masked_vertices` and `untouched_vertices` in
the report's `bake` object: a mask that starts too low shows as more masked vertices, the
shoulder readings unchanged.

**What is left after a passing bake**, each checked by eye:

- With the arm raised, a small patch of skin on the chest side of the armpit can fold.
- Below the armpit toward the waist the outline comes out wider than after a linear bake: the
  modelled shape is no longer pulled toward the arm. A loose top or the side of the chest can look
  flared; check it through the game camera.
- Overhead the shoulder still flattens: the limit of linear skinning in the game. Doing better
  takes a helper bone between the clavicle and the upper arm, which changes the bone count.
- Custom normals are kept as they were: look at the shoulder's shading under the engine's
  material.
- Skinned LODs are rebuilt from the repaired LOD0 and each level is looked at
  (`reference/skinned-lod.md`).
- Long hair hanging below the shoulder line can read as part of the outline and inflate
  `fit.rest_notch`; look at the front picture before moving a parameter.
- `bake.rigid_check` verifies the bake, not its inputs: a bone frame given wrong moves its
  vertices rigidly too. Check the two skeletons themselves.

## Choices the numbers settled

- **Hip width: take the pack's, not the mesh's.** With the width measured from the mesh, the added
  foot slide on the fastest swing clip was 2.1 cm and on an overhead swing 1.85 cm (gate ≤ 1.5); with the pack's width,
  1.2 and 0.95 cm. A wider stance moves the feet off the paths the mocap planted.
- **Soles on the floor: measure `k` on the straightened legs** (an option, on where needed). `k`
  read from the A-pose hip height left one character's rest soles at −1.15 cm (gate |z| < 1 cm),
  because the clips stand her on legs swung 8.6° straighter, which reach lower. Fix: after the
  bake, read the lowest sole `s` and the hip height `h`, scale everything (mesh, joints, sockets,
  bone lengths) by `c = h / (h − s)` about the vertical through the origin and lift by
  `dz = (1 − c) h`: the hip stays at the pack's height and the soles land on Z 0. Here s = −1.154
  cm, h = 1.00367 m, c = 0.98863, dz = 1.141 cm; `k` 1.14895 → 1.13589, `display_scale` 0.87036 →
  0.88037. The gate is not loosened and the mesh shape is not edited. Measuring the mesh's own hip
  width also fixed the soles, but raised added slide to 3.1 cm: rejected.
- **Turning the option on for a character already installed** changes its `k` (0.8% on the other
  body) and every measurement taken on it; it was left off there because −0.81 cm passed.
- **Skin method by measured self-intersection, not by habit.** Run bone heat and positional
  skinning (`bcr_skin`) on the baked mesh, and take the donor's weights the bake carried as a
  third candidate; pose each through about 18 extreme poses, count newly self-intersecting
  triangles, keep the lowest. A double-shell body (clothes over a body): heat leaked no weight but
  tore the shorts, p95 13.2%; positional 6.3%. Chosen automatically, gated ≤ 8%.
- **A middle spine bone that gets no vertex** (`deform_bones_without_vertices` fails; its best
  weight 0.29 under distance ÷ radius) → weight the spine bones as one `gradients` chain
  (`reference/armature-and-skinning.md`): 156 vertices, intersections p95 2.0%.
- **Fingers do not deform** when the game camera cannot see them; their weights go to the hand.
- **At most 4 influences.** Measured with 2 in Unity: new intersections 6.2 → 6.8%, 3.7 → 4.6%,
  5.5 → 6.4% on three clips, joints unchanged. The game raised its low tier to 4 bones instead:
  `unity-rigged-character` (`unity-dev` plugin) → `reference/unity-import.md` §3.

## What fit does not fix

- **Grip error from proportions.** On every route the hand ended 5 to 7 cm from where the pack's
  body held the prop at contact (one character's shoulders 4.7 cm wider per side, arms 92% of the
  pack's): the same joint angles put a different hand in a different place. It is a position
  error, not an angle error; IK in the game closes it (`unity-animation`). Lengthening the arms in
  fit would change the character's look, which is a person's call.
- **Absolute foot slide in the mocap itself** (`blender-retarget` → `reference/route-bakeoff.md`).

## A rig from a service, on this route

An auto-rig service's export can replace fit only if it passes fit's and skin's gates: the pack's
bone names and parents exactly, the root node the pack's, rest rotations within 0.5° of the pack's
rest, joints inside the mesh, asymmetry < 3 cm, rest soles |z| < 1 cm, no unweighted vertex,
≤ 4 influences. A general service returns its own skeleton (own names, A-pose, own roll), which
fails this contract; converting it is redoing the second half of fit. Its weights can still serve:
the same model in the same pose is a donor for step 4 (`bcr_weight_donor.py`, a fold file naming
its bones).
