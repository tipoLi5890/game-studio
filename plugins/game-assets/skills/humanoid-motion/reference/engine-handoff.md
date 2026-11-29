# Hand-off to an engine — what a gated clip carries, and who takes it

> Part of the `humanoid-motion` skill. Every file below is engine-neutral; the engine plugins are
> `unity-dev`, `godot-dev` and `unreal-dev`, whose rigged-character skills run stage 5 of the back
> half (`reference/pipeline.md`): `unity-rigged-character` (`unity-dev` plugin),
> `godot-rigged-character` (`godot-dev` plugin), `unreal-rigged-character` (`unreal-dev` plugin).
> The last three columns name each plugin's skill for each artefact.

## Hand-off to an engine

| Artefact | Contract | What the engine does | `unity-dev` skill | `godot-dev` skill | `unreal-dev` skill |
|---|---|---|---|---|---|
| The clip FBX from stage 4, `rig_gate.py` exit 0 | the humanoid contract, `blender-retarget` → `reference/humanoid-contract.md`; `<rig>/Root/Hips` the one bone that translates; a walk in place carries its speed in `travel_mps` | stage 5: imports the clip folder once for every contract character; every binding resolves on each. In Unity, `SharedSkeletonClipImporter.cs` with `RootNode` the armature object's name in the FBX and `RootBonePath` = `RootNode + "/Root/Hips"` | `unity-rigged-character` → `reference/shared-skeleton-generic.md` | `godot-rigged-character` → `reference/retarget.md`; `godot-animation` | `unreal-asset-import` → `reference/fbx-options.md`; `unreal-rigged-character` → `reference/retargeting.md` |
| The fixed hand poses, as one-frame clips | `reference/hands.md` | a hand state that changes in play (relaxed while running, a grip on pickup) as a mask layer for the hands, with the avatar that mask needs | `unity-rigged-character` → `reference/unity-import.md` | `godot-animation` → `reference/trees.md` | `unreal-animation` → `reference/anim-instance.md` (the Animation Blueprint; no layered-blend method) |
| The baked, gated clips and their `motion_metrics` reports | the one plant definition (sole under 4 cm, under 0.15 m/s ground-relative, 3 frames); the loop cut, `reference/pipeline.md` §2 | runtime foot IK, blending and root motion, measured with the same plant definition | `unity-animation` → `reference/motion-metrics.md`, `reference/foot-lock-and-prop-ik.md` | `godot-animation` → `reference/trees.md` | `unreal-animation` → `reference/montages.md` (root motion) |
