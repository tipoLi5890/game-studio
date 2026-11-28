# Hand-off to an engine — what a repaint leaves, and who takes it

> Part of the `mesh-texture-paint` skill. The painted GLB and its texture are engine-neutral
> files; the engine plugin today is `unity-dev`, whose `unity-3d-models` (`unity-dev` plugin)
> imports a painted prop. The last column names its skill for each artefact.

## Hand-off to an engine

| Artefact | Contract | What the engine does | `unity-dev` skill |
|---|---|---|---|
| A prop's `<glb-stem>_painted.glb`: mesh, UVs, normal and occlusion unchanged, only the base-colour image replaced | `inspect_glb.py --require base,normal,occlusion` exit 0 (`reference/pipeline.md` §6); the `licence_source` in `gates.json`, recorded by `art-asset-registry` | imports the GLB: scale, pivot, the class's triangle and texture budget | `unity-3d-models` → `reference/import-and-decimate.md`, `reference/budgets.md` |
| A character's painted GLB, or S5b's `textures/<name>_BaseColor.png` | not imported from here: `game-character-pipeline` S4 (and S5 on the ship track) first, then the character's FBX at S11 | rebuilds the PBR maps on the imported character at S12 | `unity-rigged-character` → `reference/textures.md` |
