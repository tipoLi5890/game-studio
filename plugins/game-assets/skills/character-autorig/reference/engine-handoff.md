# Hand-off to an engine — the rig and its spring chains

> Part of the `character-autorig` skill. Every file below is engine-neutral, and an engine plugin
> imports it: `unity-dev`, `godot-dev` or `unreal-dev`. For Unity that is `unity-rigged-character`
> (`unity-dev` plugin), for Godot `godot-rigged-character` (`godot-dev` plugin), for Unreal
> `unreal-rigged-character` (`unreal-dev` plugin). The last three columns name each plugin's skill
> for each artefact. The files to take on are the ones `autorig.py`'s summary lists.

## Hand-off to an engine

| Artefact | Contract | What the engine does | `unity-dev` skill | `godot-dev` skill | `unreal-dev` skill |
|---|---|---|---|---|---|
| The rig's FBX (`export/NAME.fbx`, or `secondary/NAME.fbx` once chains are added) | the humanoid contract with Auto-Rig Pro's bone names (`blender-retarget` → `reference/humanoid-contract.md`, whose `contract_map.py` also writes the role map a humanoid avatar needs); names, parents, weights and ≤ 4 influences read back from the file; centimetres in the file (`reference/arp-pipeline.md`, Units ×100) | imports the skinned model and picks the rig type (Generic by default, a humanoid avatar when the game needs one); on the first character, checks once that the imported root reads scale 1 | `unity-rigged-character` → `reference/unity-import.md` | `godot-rigged-character` → `reference/retarget.md` | — (the FBX for Unreal, below) |
| The rig's GLB, from `blender-retarget`'s `brt_arp` op `export` with `engine: "godot"` on the bound rig | the same skeleton and names as the FBX, in metres; `contract_map.py --godot-out` writes `bone-names/1`, the profile's name for each mapped bone (`reference/arp-pipeline.md`, The GLB for Godot) | imports the skinned model; a `BoneMap` from the names retargets it to the humanoid profile when the game needs it | — | `godot-rigged-character` → `reference/retarget.md` | — |
| The rig's FBX for Unreal, from `blender-retarget`'s `brt_arp` op `export` with `engine: "unreal"` on the bound rig | the same skeleton and names as the Unity FBX plus each hand's four finger metacarpals, in centimetres; `<stem>.unreal.skeleton.json` on the contract tier; no engine names file (`contract_map.py --unreal-out` refuses), so the retarget's chains are built on the source names of `role-map/1` (`reference/arp-pipeline.md`, The FBX for Unreal) | imports the skinned model and its takes onto one skeleton; an IK Rig on the source names and an IK Retargeter when the game retargets | — | — | `unreal-asset-import` → `reference/fbx-options.md`; `unreal-rigged-character` → `reference/role-map-to-ik-rig.md` |
| `secondary/NAME.secondary.json` | `secondary/2`: the `cc_` chains and body colliders, every bone as exported; `parent_role`, `a_role` and `b_role` the contract role (Shoulder.L, Hips, Head), left out for a bone without one (`reference/secondary-chains.md`) | builds the springs and colliders on the imported bones, mapping a role onto its own names where a bone name is not found | `unity-rigged-character` → `reference/secondary-motion.md` | `godot-rigged-character` → `reference/secondary.md` | `unreal-rigged-character` → `reference/secondary-motion.md` |

## Per engine

- **Unity.** The first character's scale check (`reference/arp-pipeline.md`, Units ×100): the
  imported root reads scale 1 with File Scale 1.
- **Godot.** The GLB is in metres. The add-on's FBX with Units ×100 imported at the same height as
  the GLB of the same rig (`blender-retarget` → `reference/engine-handoff.md`, The GLB for Godot).
- **Unreal.** The add-on's FBX in its Unreal mode, in centimetres with Units ×100, its own
  skeleton file and the library's takes (`blender-retarget` → `reference/engine-handoff.md`, The FBX
  for Unreal).
