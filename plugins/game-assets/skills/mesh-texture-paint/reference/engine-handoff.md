# Hand-off to an engine — what a repaint leaves, and who takes it

> Part of the `mesh-texture-paint` skill. The painted GLB and its texture are engine-neutral
> files; the engine plugins are `unity-dev`, `godot-dev` and `unreal-dev`, whose model skills import
> a painted prop (`unity-3d-models`, `unity-dev` plugin; `godot-3d-models`, `godot-dev` plugin;
> `unreal-asset-import`, `unreal-dev` plugin). The last three columns name each plugin's skill for
> each artefact.

## Hand-off to an engine

| Artefact | Contract | What the engine does | `unity-dev` skill | `godot-dev` skill | `unreal-dev` skill |
|---|---|---|---|---|---|
| A prop's `<glb-stem>_painted.glb`: mesh, UVs, normal and occlusion unchanged, only the base-colour image replaced | `inspect_glb.py --require base,normal,occlusion` exit 0 (`reference/pipeline.md` §6); the `licence_source` in `gates.json`, recorded by `art-asset-registry` | imports the GLB: scale, pivot, the class's triangle and texture budget | `unity-3d-models` → `reference/import-and-decimate.md`, `reference/budgets.md` | `godot-3d-models` → `reference/import-settings.md` | `unreal-asset-import` → `reference/interchange.md`, `reference/budget-check.md` |
| A character's painted GLB, or S5b's `textures/<name>_BaseColor.png` | not imported from here: `game-character-pipeline` S4 (and S5 on the ship track) first, then the character's FBX at S11 | rebuilds the PBR maps on the imported character at S12 | `unity-rigged-character` → `reference/textures.md` | `godot-rigged-character` → `reference/retarget.md` | `unreal-asset-import` → `reference/fbx-options.md` (materials and textures at import; no map rebuild) |
