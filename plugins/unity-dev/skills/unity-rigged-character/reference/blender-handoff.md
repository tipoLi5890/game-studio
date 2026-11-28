# A character baked in Blender — rig type, clip settings, the import checks

> Part of the `unity-rigged-character` skill. The Blender half — the runtime skeleton, the bake,
> what survives the FBX export, the checks before export and back in Blender — is
> `blender-retarget` → `reference/engine-handoff.md` (`game-assets` plugin). The skeleton itself:
> `blender-retarget` → `reference/humanoid-contract.md`.

The Auto-Rig Pro route hands Unity a deform skeleton with the skin on it and every clip baked onto
those bones, plus each held prop as its own mesh. Every correction made in Blender — the rest
conversion, the wrist, the mapping, the grip — is in every clip, so Unity never retargets across
skeletons: it picks the rig type, sets the clip options and checks the import.

## Generic by default

Clips arrive baked onto the contract skeleton, so the character imports **Generic**
(`character-pipeline.json` `"rig"` defaults to `Generic`): the Blender pose plays exactly.
Importing the source clip files raw and letting a Humanoid Avatar retarget them is not used: the
Blender corrections are not in those files, and Humanoid alone moves the pose, so bones and a hand
socket can end off the Blender pose on the same clip (`reference/unity-import.md` §1).

Choose Humanoid only when the game needs foot or hand IK, a body-part AvatarMask or other avatars,
only after that deviation is measured on the real clip, and then build the Avatar from the
explicit map, not Unity's automatic mapping (which can leave Chest out and maps no finger on many
rigs):

1. `"rig": "Humanoid"` in the folder's `character-pipeline.json`; for a skeleton that is not the
   contract's, also `"humanMap": "runner.human.json"` (written by `blender-retarget`'s
   `contract_map.py --unity-out`). Reimport Character Folder.
2. **Build Humanoid Avatar** (`CharacterHumanoidAvatar.Build(folder)`): every `HumanTrait.BoneName`
   in the map, the skeleton from the imported body, then the gate: `isValid`, `isHuman`, `Chest`
   mapped, at least `minFingerBones` (default 10) finger bones mapped.
3. **Link Animation Avatars**: the linker applies the same gate before it links any clip.
4. Open Configure once. An A-pose builds a valid Avatar; if IK reaches look wrong, use Enforce
   T-Pose there and save, then compare a hand on a Generic and a Humanoid copy
   (`reference/unity-import.md` §1).

## Clips and who moves the character

| Setting | Default | Note |
|---|---|---|
| Clip variant | in place (clip vendors label it NoRoot or InPlace) | the controller owns the position |
| Apply Root Motion | off | `unity-animation` → `reference/root-motion.md` |
| Bake Into Pose, Root Transform Rotation | on for locomotion | no slow turn over a long run |
| Bake Into Pose, Root Transform Position (Y) | on, except a clip whose height change the game wants (`HurdleVault` may) | read Based Upon (Original or Feet) per clip |
| Bake Into Pose, Root Transform Position (XZ) | only on a clip authored in place | §3 of that reference says why |
| Foot IK on the Animator state | off on Generic | Humanoid only; measure the pose deviation first |

On Generic, set Rig tab → Root node to the root bone first: the Root Transform and Bake Into
Pose settings appear only then, and Based Upon offers Original or the root node — Feet is
Humanoid only. Confirm the exact option names in the installed Unity version before scripting
any of them.

- **Root motion only with a single writer of position**: the Animator, or a script in
  `OnAnimatorMove` — never also a controller calling `Move` with its own velocity
  (`unity-3d-controller`).
- **A take's length is not the game's window.** A source take carries lead-in and settle. Start,
  contact and end frames and the input windows are design decisions, written as events
  (`unity-animation` → `reference/events-and-windows.md`).
- Locomotion becomes a blend tree over direction and speed; one-off actions become states
  (`reference/unity-import.md` §5).

## Into Unity — the import checks

In a throwaway project first, with the character, the prop, the idle and one action
(`GateLatchSwing`) exported before the library and the Blender-side checks passed. Each check
reads the imported asset:

- **Rig type.** Generic. Anim. Compression Off when a held prop must line up; the default
  Keyframe Reduction costs about a degree. `avatar.isValid` is true.
- **Scale.** Exported with scale applied, the model imports at File Scale 1 with the root at
  (1, 1, 1). Read three bone positions and compare with the Blender heads in metres under the axis
  change (Blender (x, y, z) reads as Unity (−x, z, −y)): they match to the millimetre, or scale
  was not applied in the .blend.
- **Axes.** The character faces +Z with the root at rotation (0, 0, 0). A −90° X on the root is
  an axis conversion that was not baked.
- **The socket.** It exists under the hand. With Optimize Game Objects on, it survives only when
  listed in Extra Transforms to Expose, and then sits as a direct child of the model root, still
  following the hand: at a mid-clip frame it is where the socket of an un-optimized copy is
  (`reference/unity-import.md` §3).
- **Clips.** Each clip has the expected name (`Scene`, or `<rig>|<action>` when all actions
  were baked, until renamed) and frame range. The model's default pose is the first frame of
  the clip, not the Blender rest pose; a Humanoid Avatar is set up with Enforce T-Pose or an
  explicit skeleton, never on that default.
- **Pose against Blender.** Sample one clip at its contact frame and compare a hand or the
  socket with the same frame in Blender: about a degree on Generic. A bigger gap is the rig
  type or the compression, not the clip.
- **Materials.** Base colour and normal arrive bound; the metallic and roughness maps do not,
  though the FBX carries them. Build the metallic/smoothness map in Unity
  (`reference/textures.md`); no white mannequin, no plastic.
- **Shape keys.** A held prop's shape key arrives as a BlendShape with a `blendShape.<name>`
  curve in the clip, and moves in Play mode (Unity weights run 0–100; `reference/unity-import.md`
  §4).
- The idle and the action play on the character, and the prop follows the hand.

Only then the whole library. The importer mechanics are `reference/unity-import.md`; the
automation that runs them from one config file is `reference/editor-scripts.md`.

## What the clips leave to the game

Retargeting moves a pose from one skeleton to another; it knows nothing of the game.

- **Contact and timing**: when the swing meets the latch, where the latch is. Events and windows
  in the Animator; the target's position comes from the game.
- **Reach**: a different body puts the hand somewhere else. Hand IK toward a target is a runtime
  layer (`unity-animation` → `reference/ik-and-rigging.md`).
- **Feet**: no planting on uneven ground. Foot IK and grounding (`unity-3d-controller`).
- **The cost**: what the character costs per frame is read with `unity-profiling`.
