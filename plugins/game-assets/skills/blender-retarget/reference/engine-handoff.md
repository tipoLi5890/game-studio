# Hand-off to an engine — the contract chosen before export, and what crosses it

> Part of the `blender-retarget` skill. How a `brt_*` module is called and what every `run`
> returns are in `SKILL.md`. Every file below is engine-neutral; the engine plugins are `unity-dev`,
> `godot-dev` and `unreal-dev`. Unity's import half is
> `unity-rigged-character` (`unity-dev` plugin) → `reference/blender-handoff.md`, Godot's
> `godot-rigged-character` (`godot-dev` plugin), Unreal's `unreal-rigged-character`
> (`unreal-dev` plugin). The stage
> order around all three is `game-character-pipeline`'s (S11 export and round trip, S12 engine import).

A retargeted library in Blender is a control rig driving a mesh. An engine needs a runtime
skeleton, skin on it, and clips keyed on that skeleton. Choose the contract first — which skeleton
is the runtime one, which file is the animation source, which side owns the hand and prop
corrections — then export the smallest set that tests it.

## One route: the clips are baked onto the runtime skeleton

The rig exports the deform skeleton and the skin; every clip is baked from the control rig onto
those deform bones and exported with them. The engine receives clips that already fit the
character and never retargets them across skeletons. Every correction made in Blender — the rest
conversion, the wrist, the mapping, the grip — is in every clip; a clip fixed later is re-baked
and re-exported. Bones outside the humanoid set (a tail, ears) animate as keyed.

Importing the source clip files raw and letting the engine retarget them is not used: the Blender
corrections are not in those files. Which rig type the engine imports the baked clips as, and what
its own retargeting would move, is measured on the engine side (the table at the end).

**The other route needs no hand-off from here.** When one pack supplies the motion, the character
is fitted to the pack's skeleton and the engine plays the purchased files themselves
(`blender-character-rig` → `reference/fit-to-clip-skeleton.md`). That route is not "importing the
source clips raw and retargeting in the engine": the skeleton already is the clips' skeleton, so
nothing is retargeted anywhere. Baking those same clips per character in Blender made the imported
library larger (6.7× in Unity's import) and carried Blender's reading of
late-starting curves (`reference/route-bakeoff.md`).

## A control rig is not a runtime skeleton

An Auto-Rig Pro control rig — like any control rig — carries controllers, IK targets, poles and
mechanism bones beside the deform bones. Exported as it stands, the engine gets hundreds of
transforms that deform nothing, IK that never evaluates there, and a hierarchy a humanoid mapping
cannot read.

- Export the deform skeleton only, through the rig's own export path for a humanoid target, and
  bake the clips onto it. Confirm that exporter's options on the installed version before relying
  on one; do not carry them over from another rig.
- Deform-only is right here and wrong for a hand-built rig whose root is non-deform:
  `blender-character-rig` → `reference/fbx-export.md` keeps `use_armature_deform_only` off for
  that reason. Either way, check the exported skeleton keeps a single root above the hips.
- Count the exported bones and read their names. The hips → spine → chest → neck → head chain,
  and per side the shoulder, upper arm, forearm, hand, thigh, shin and foot, are what a humanoid
  mapping reads (`reference/humanoid-contract.md`).

## The GLB for Godot

`brt_arp` op `pipeline` or `export` with `engine: "godot"` and `glb` writes the same rig as a
binary glTF through the add-on's own glTF exporter, then reads it back with Blender's glTF importer.

- **The same names as the FBX.** The add-on's *Rename for Godot* is off: it would rename the body
  to Godot's humanoid profile but a face's bones to names outside it (`reference/humanoid-contract.md`).
  The GLB read back has the FBX's bones, parents, deform flags and heads; its tails are the glTF
  importer's guess (glTF stores none), and contract_map's gates read heads. `next` is
  `contract_map.py map <stem>.glb.skeleton.json --map arp --require contract --min-fingers 30
  --godot-out <stem>.bone-names.json`: the profile's name for each mapped bone.
- **Metres.** The add-on's glTF *Units x100* is off (`units_x100` False for godot).
- **Its own skeleton file.** The read-back writes `<stem>.glb.skeleton.json`, so an FBX and a GLB
  of one stem keep separate skeleton files; `skeleton_out` names another.
- **One clip per action.** Every action of the file that keys the rig's bones is baked onto the
  deform bones and written as one glTF animation under the action's name, over the action's own
  frames and starting at 0 (an action keyed over frames 10 to 50 is a clip of 40 frames). The
  add-on's own default bakes the active action alone; the godot export turns Only Active off and
  sets the bake type Actions, the first slot, each action's frame range, one GLB, and no actions
  list or name filter (all put back after). An action keyed on another armature's bones becomes a
  clip too, the hidden `<name>_Source` skeleton that `retarget`'s `keep_source` leaves included; an
  action of another object without bone keys is skipped. `export.clips` lists the GLB's clips,
  `{name: seconds}`: export from a file whose actions are the library's alone, and check that list
  against the library before the engine imports it.
- **The add-on's glTF hooks.** Each export prints `ERROR: Extension hook gather_actions_hook fails`
  (`'ActionsData' object has no attribute 'blender_tracks'`), and on a rig with no active action
  also `ERROR: Extension hook animation_switch_loop_hook fails` (`'NoneType' object has no
  attribute 'slots'`). Both are harmless: the first hook has already kept only the add-on's baked
  actions when it fails, so the GLB holds the baked clips and none of the actions they were baked
  from; the second leaves the rig without an active action, as it was. The cause is in the add-on,
  not changed here.
- **Extras.** The glTF exporter writes the scene's settings into the GLB's scene extras, the
  add-on's own record of the export's absolute path (`arp_ge_fp`) among them, and each action's
  custom properties into its clip's extras, `retarget`'s `brt_source_file` among them. The export
  rewrites the GLB without the scene's file and folder path settings and without each clip's
  `brt_source_file` (`export.extras_removed` names what went); the other settings and a clip's other
  properties (`brt_clip`, `brt_family`) stay. The read-back does not copy the extras onto the open
  scene.
- **In Godot**: one `Skeleton3D` under the armature's node, the skinned mesh bound to it, the bone
  names as exported (dots kept), Y up, facing +Z (`Vector3.MODEL_FRONT`) at the height authored in
  Blender, each action an `AnimationPlayer` clip of its name and length. A `BoneMap` built from the
  bone-names file and set as the skeleton node's `retarget/bone_map` in the `.import` file
  retargets it on the next import: renamed GeneralSkeleton, each profile bone the file names
  present, every other bone under its own name, the mesh still bound, the clips' tracks on the
  profile names (`%GeneralSkeleton:LeftUpperArm`). How is `godot-rigged-character`'s.

## The FBX for Unreal

`brt_arp` op `pipeline` or `export` with `engine: "unreal"` and `fbx` writes the rig through the
add-on's FBX exporter in its Unreal mode, then reads it back with Blender's FBX importer.

- **The add-on's names.** Its *Rename for UE* is off: the FBX keeps the names the Unity FBX has, the
  ones contract_map's `arp` preset reads, so `next` is `contract_map.py map
  <stem>.unreal.skeleton.json --map arp --require contract --min-fingers 30`. The mode adds each
  hand's four finger metacarpals (`c_index1_base.l` …), which the parent chain passes between the
  hand and the first finger joint. The add-on's *UE4* option is off, and so are its IK bones
  (`ik_foot_root` and the others): each would be a root beside `c_traj`.
- **No engine names file.** contract_map has no Unreal column: `--unreal-out` refuses, exit 1 with
  `engine_names_missing`, and writes nothing (`reference/humanoid-contract.md`). In the engine the
  retarget goes through an IK Rig instead: `unreal-rigged-character` →
  `reference/role-map-to-ik-rig.md` turns `role-map/1` (`contract_map.py --map-out`) into a chain
  plan with no engine and builds the IK Rig's retarget chains on the source bone names it lists,
  and an IK Retargeter maps them onto the target's chains. The target's bone names are read from
  the target asset, never from a table here.
- **Centimetres.** The add-on's *Units x100* is on (`units_x100` True, as for Unity): the file is in
  centimetres, the unit the engine's FBX import converts a scene to (*Convert Scene Unit*). The
  read-back armature object sits at scale 0.01, and its skeleton file is in metres like the others.
- **The root.** The master trajectory `c_traj` is the exported root bone (the contract's `Root`,
  non-deform) and keeps its own track: an action that keys `c_traj` (a vault's travel) carries that
  travel on it. The add-on's *Root Motion*, which moves that track onto the armature object, is off.
  The engine takes root motion from the skeleton's root bone when a sequence has *Enable Root
  Motion* on: read which bone the imported skeleton's root is before relying on it.
- **Mannequin Axes** is on, the add-on's own value for this mode (it orients the bones' axes for the
  engine's mannequin); contract_map's gates read heads.
- **Its own skeleton file.** The read-back writes `<stem>.unreal.skeleton.json`, so one stem's Unity
  FBX, Godot GLB and Unreal FBX keep three skeleton files. The Unity and Unreal exports both write
  the file `fbx` names: give the Unreal FBX a path of its own (`export/unreal/Runner.fbx`).
- **One take per action.** The bake is the GLB's (Only Active off, bake type Actions, the first slot,
  each action's frame range, one file, no actions list or name filter, all put back after), and each
  take is named as its action alone (the add-on's *Only Action Name*; its default puts the rig's name
  first), over the action's own frames from 0. `export.clips` lists the FBX's takes, `{name:
  seconds}`, read from the file's take records: check that list against the library before the
  engine imports it.
- **Machine paths.** The FBX exporter writes the saved .blend's absolute path into the file's scene
  info and each embedded texture's absolute path into its texture and video records. The export
  overwrites every absolute path that names a folder in place with a relative path of the same
  length (the path under the FBX's folder, else the file name, led by `./` segments), so each record
  keeps its length and offset; `export.paths_removed` names the fields
  (`SceneInfo.Original|ApplicationNativeFile`, `Texture.FileName`, `Video.Filename`, `Video.Path`).
  The read-back runs on the rewritten file. The Unity export does not rewrite its file.
- **In Unreal**: importing the skinned mesh and its takes onto one skeleton is
  `unreal-asset-import` → `reference/fbx-options.md`; the IK Rig from `role-map/1` and the
  retargeter `unreal-rigged-character` → `reference/role-map-to-ik-rig.md`; root motion and
  montages `unreal-animation` → `reference/montages.md`.

## What survives the export

The rows are the FBX's; check a GLB's props, shape keys and materials in the engine the same way
before relying on them.

| In Blender | In the FBX | Do instead |
|---|---|---|
| a prop parented straight to a hand bone | a child of that bone | expected; confirm in the engine |
| a prop held by an anchor Empty or a Child Of constraint | the constraint is not written; the Empty arrives as a bare node, and only when empties are exported | parent the prop to the bone for the export, or leave it out and build the socket in the engine |
| a driver, on a shape key or a bone | nothing | bake it: step through the clip, key the driven value on every frame, remove the driver; or drive the value from game code |
| bone constraints and IK | sampled into bone keys by the bake | expected; the constraint itself is gone |
| a shape key, keyed | a BlendShape with a `blendShape.<name>` curve in the clip, only when the exporter writes shape keys | check that option on your exporter version: the stock FBX exporter documents that Apply Modifiers prevents shape keys; then check the engine importer's blend-shape option |
| a shape held through every clip | — | bake it into the mesh, but only if the open shape is never needed |

A prop is its own mesh, parented at runtime to a hand socket: an empty node — or a socket bone
exported with the skeleton — under the hand bone, holding the grip offset read in Blender, the
prop's rest transform relative to that bone. A socket bone in a deform-only export must have its
**Deform flag on**: the export drops every bone whose flag is off, weighted or not (a socket needs
the flag, not weights).
The grip point is the prop's origin, or `brt_grip_local` (a 4x4 in the prop's own space) when the
origin sits elsewhere: the same point `brt_drift` checks. Swapping, dropping and handing over are
then game code, not animation.

## Before export

Export the character, the prop, the idle and one action (`GateLatchSwing`) before the library.
Before any export:

- **The prop stays in the hand across every clip**: `brt_drift`, `drift.max_drift` (position) and
  `drift.max_rotation` (angle), with `per_action` and `per_action_rotation` naming the clip that
  slips.
- **Pack only what is used.** Images no material uses can point at paths that do not exist on this
  machine, and `pack_all` then fails on them. Remove or report the images without users, then pack
  the textures the character and the prop use.
- **The saved .blend passes `brt_audit`** from the host shell: exit 0 on `audit.expect_matches`
  (an `--expect` that includes `"images_without_users": 0` and `"images_unpacked": 0`) and
  `audit.props_parented` (`--props`: the anchor's parent and bone, the prop's parent). Exit 1 is a
  failed gate; exit 2 is refused input, such as an empty `--expect`. Its one `BRT_AUDIT_JSON` line
  holds the metrics; `actions` counts only the library's registered actions.

All of these read the file as Blender plays it; none reads the FBX.

## Back into Blender

Re-import the exported files and read bone names and parents, scale 1, weights (groups present, at
most 4 influences, nothing unweighted) and each action's frame range. `blender-character-rig` →
`reference/fbx-export.md` runs it as snapshot → export → re-import → gate. Then the engine's import
checks, in a throwaway project first (the table at the end), and only then the whole library.

## What retargeted clips do not know

Retargeting moves a pose from one skeleton to another. It knows nothing of the game.

- **Contact and timing**: when the swing meets the latch, where the latch is, which way the face
  points. Events and windows in the engine's animation states; the target's position comes from
  the game.
- **Reach**: a different body puts the hand somewhere else. Hand IK toward a target is a runtime
  layer in the engine.
- **Feet**: no planting on uneven ground. Foot IK and grounding run in the engine.
- **A second actor**: a two-person clip needs two characters, their relative placement and one
  shared clock — not two clips played one after the other.
- **The budget**: a dense generated mesh needs LODs, retopology and rebaked maps for the target
  platform, and no triangle count fits every game. Retopology or decimation after skinning breaks
  the weight backups (`reference/weight-repair.md`) and the UV match of the baked maps: plan it
  once the skeleton and the movement are proven in the engine, before rigging the final asset.

## Hand-off to an engine

| Artefact | Contract | What the engine does | `unity-dev` skill | `godot-dev` skill | `unreal-dev` skill |
|---|---|---|---|---|---|
| The body file: the deform skeleton and its skin, at rest; an FBX for Unity, a GLB for Godot (`engine: "godot"`), an FBX for Unreal (`engine: "unreal"`) | the humanoid contract (`reference/humanoid-contract.md`); deform bones only, one root above the hips, scale 1, at most 4 influences; read back in Blender first | imports it with a rig type that plays the Blender pose as baked; checks scale, axes and bones against Blender | `unity-rigged-character` → `reference/blender-handoff.md`, `reference/unity-import.md` | `godot-rigged-character` → `reference/retarget.md` | `unreal-asset-import` → `reference/fbx-options.md`; `unreal-rigged-character` → `reference/role-map-to-ik-rig.md` |
| The clips, baked onto the deform skeleton | one route for the whole library; in place by default (`reference/clip-sources.md`); each action's name from the call's result | sets each clip's loop, root motion and events; decides who moves the character | `unity-animation` → `reference/root-motion.md`, `reference/events-and-windows.md`; `unity-3d-controller` | `godot-animation` → `reference/trees.md`; `godot-3d-controller` | `unreal-animation` → `reference/montages.md`, `reference/notifies.md` |
| The role map and the names derived from it | `role-map/1` (`contract_map.py --map-out`); the Unity column as `unity-human-map/1` (`--unity-out`); the Godot column as `bone-names/1` (`--godot-out`); no Unreal column (`--unreal-out` refuses) | builds a humanoid map from it only when the game needs humanoid features; in Godot, a `BoneMap` that retargets the skeleton to the humanoid profile; in Unreal, IK Rig chains on the source bone names it lists | `unity-rigged-character` → `reference/blender-handoff.md` | `godot-rigged-character` → `reference/retarget.md` | `unreal-rigged-character` → `reference/role-map-to-ik-rig.md` |
| A held prop | its own mesh; a socket bone with its Deform flag on, or the grip offset read in Blender; `brt_drift` within tolerance on every clip | keeps it on a hand socket at runtime; swapping and dropping are game code | `unity-rigged-character` → `reference/unity-import.md` | `godot-rigged-character` → `reference/retarget.md` | `unreal-rigged-character` → `reference/sockets.md` |
| The materials the file carries | base colour, normal, metallic and roughness maps, packed in the .blend and carried in the export | rebuilds the maps its importer leaves unbound | `unity-rigged-character` → `reference/textures.md` | `godot-3d-models` → `reference/import-settings.md` | `unreal-asset-import` → `reference/fbx-options.md` (materials and textures at import; no map rebuild) |
| What the clips do not know: contact, reach, feet | — | events and windows, hand and foot IK, grounding, at runtime | `unity-animation` → `reference/ik-and-rigging.md`; `unity-3d-controller` → `reference/grounding-and-slopes.md` | `godot-animation` → `reference/root-motion.md`; `godot-3d-controller` | `unreal-animation` → `reference/notifies.md` (events and windows; no IK or grounding method) |
| The library in play | the idle and one action proved before the rest | proves the clips play in the running game | `unity-debug` | `godot-verify` | `unreal-automation-tests` (tests in the editor; no check that a clip plays) |
