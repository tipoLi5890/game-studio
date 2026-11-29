# Hand-off to an engine — what blender-character-rig hands over

> Part of the `blender-character-rig` skill. Everything it writes is an engine-neutral file, and an
> engine plugin imports it: `unity-dev`, `godot-dev` or `unreal-dev`. Each row is one artefact, the
> contract it keeps, what the engine does with it, and the skill of each plugin that does it. The
> checks before and after export are `reference/fbx-export.md`.

## Hand-off to an engine

| Artefact | Contract | What the engine does | `unity-dev` skill | `godot-dev` skill | `unreal-dev` skill |
|---|---|---|---|---|---|
| The character FBX: one armature, the skinned mesh, the actions, base colour and normal embedded | proved by re-import and `rig_gate.py`; at most 4 influences; scale applied; clip names decided before export (`reference/fbx-export.md`) | imports the rig, the clips and the materials, builds the maps the import leaves unbound, and wires the controller | `unity-rigged-character` → `reference/unity-import.md`, `reference/textures.md` | `godot-rigged-character` → `reference/retarget.md` | `unreal-asset-import` → `reference/fbx-options.md`; `unreal-rigged-character` → `reference/role-map-to-ik-rig.md` |
| A prop on a hand bone | a bone-parented child of the hand (`reference/prop-on-bone.md`) | keeps it following the hand through every clip | `unity-rigged-character` | `godot-rigged-character` → `reference/retarget.md` | `unreal-rigged-character` → `reference/sockets.md` |
| Skinned LOD levels `<id>_L1`, `<id>_L2` | one skeleton and bind pose, never named `_LOD<n>` (`reference/skinned-lod.md`) | picks a level per quality tier | `unity-scene-optimisation` → `reference/lod.md` | `godot-3d-models` → `reference/import-settings.md` | `unreal-asset-import` → `reference/interchange.md` (the pipeline's LOD settings only) |
| A static prop with no skeleton | its own file at its class's budget row (`comfyui-asset-generation` → `reference/budgets.md`) | imports it to its class's conventions | `unity-3d-models` → `reference/asset-classes.md` | `godot-3d-models` → `reference/import-settings.md` | `unreal-asset-import` → `reference/fbx-options.md` |
| The actions, in play | the expected clip name and length written beside the file | moves the character (controller, grounding, the animator bridge) and proves the action plays in the running game | `unity-3d-controller` → `reference/animator-bridge.md`; `unity-debug` | `godot-3d-controller`; `godot-animation`; `godot-verify` | `unreal-animation` → `reference/anim-instance.md`; `unreal-gameplay-framework` |
| A body of standard proportions, not rigged here | — | rigs it on the Mixamo route | `unity-rigged-character` → `reference/mixamo-route.md` | — | — |

## Per engine

What `reference/fbx-export.md`'s engine check reads in each engine.

- **Unity.** Rig tab → Generic, Create From This Model. A hand at a contact frame is about a
  degree off Blender with the default Keyframe Reduction, a few hundredths with Anim. Compression
  Off. Humanoid only when the game needs a body-part mask or IK, and only after measuring its
  deviation on this clip — on a courier rig it moved bones up to 20° and a hand socket 13–15 cm;
  the extra `Ear`, `EarTip` and `Tail` bones and very short limbs also need the Configure screen
  there (`unity-rigged-character` → `reference/unity-import.md` §1). The import steps themselves — rig type,
  Avatar, clip settings, the Animator — are in `unity-rigged-character` →
  `reference/unity-import.md`.
- **Godot.** The import and its checks are `godot-rigged-character`'s. Run that import on the
  first character before the rest, with the same scale, clip, prop and texture checks.
- **Unreal.** The import and its checks are `unreal-asset-import`'s and `unreal-rigged-character`'s,
  run the same way: the first character before the rest, with the same scale, clip, prop and
  texture checks.
