# Hand-off to an engine — what the ledger hands over, and who takes it

> Part of the `art-asset-registry` skill. The ledger and every file it records are engine-neutral;
> the engine plugins are `unity-dev`, `godot-dev` and `unreal-dev`, and each one's model skill audits
> an imported model against its record and budget row (`unity-3d-models`, `unity-dev` plugin;
> `godot-3d-models`, `godot-dev` plugin; `unreal-asset-import`, `unreal-dev` plugin). The last three
> columns name each plugin's skill for each artefact.

## Hand-off to an engine

| Artefact | Contract | What the engine does | `unity-dev` skill | `godot-dev` skill | `unreal-dev` skill |
|---|---|---|---|---|---|
| A recorded file (a mesh, a sheet, a clip) and its current approved record | `reference/ledger-schema.md`; the class's `3D budgets` row, `comfyui-asset-generation` → `reference/budgets.md` | imports the file and reads what each imported model costs (triangles, textures) against its class's row | `unity-3d-models` → `reference/model-audit.md`, `reference/budgets.md` | `godot-3d-models` | `unreal-asset-import` → `reference/budget-check.md` |
| `check --json` and its exit code | 0 green, 2 failed or refused, 3 harness (`reference/ledger-schema.md`) | a CI step reads the ledger's verdict beside the engine's own tests, the three codes meaning the same as its test merger's (`merge_results.py`) | `unity-debug` → `reference/parallel-runs.md` | `godot-testing` → `reference/runner.md` | `unreal-automation-tests` → `reference/reading-results.md` |
