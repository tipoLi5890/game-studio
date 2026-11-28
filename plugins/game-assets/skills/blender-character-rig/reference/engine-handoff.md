# Hand-off to an engine — what blender-character-rig hands over

> Part of the `blender-character-rig` skill. Everything it writes is an engine-neutral file, and an
> engine plugin imports it. Each row is one artefact, the contract it keeps, what the engine does
> with it, and the skill that does it in Unity (`unity-dev` plugin). The checks before and after
> export are `reference/fbx-export.md`.

## Hand-off to an engine

| Artefact | Contract | What the engine does | `unity-dev` skill |
|---|---|---|---|
| The character FBX: one armature, the skinned mesh, the actions, base colour and normal embedded | proved by re-import and `rig_gate.py`; at most 4 influences; scale applied; clip names decided before export (`reference/fbx-export.md`) | imports the rig, the clips and the materials, builds the maps the import leaves unbound, and wires the controller | `unity-rigged-character` → `reference/unity-import.md`, `reference/textures.md` |
| A prop on a hand bone | a bone-parented child of the hand (`reference/prop-on-bone.md`) | keeps it following the hand through every clip | `unity-rigged-character` |
| Skinned LOD levels `<id>_L1`, `<id>_L2` | one skeleton and bind pose, never named `_LOD<n>` (`reference/skinned-lod.md`) | picks a level per quality tier | `unity-scene-optimisation` → `reference/lod.md` |
| A static prop with no skeleton | its own file at its class's budget row (`comfyui-asset-generation` → `reference/budgets.md`) | imports it to its class's conventions | `unity-3d-models` → `reference/asset-classes.md` |
| The actions, in play | the expected clip name and length written beside the file | moves the character (controller, grounding, the animator bridge) and proves the action plays in the running game | `unity-3d-controller` → `reference/animator-bridge.md`; `unity-debug` |
| A body of standard proportions, not rigged here | — | rigs it on the Mixamo route | `unity-rigged-character` → `reference/mixamo-route.md` |
