# Hand-off to an engine — what the ledger hands over, and who takes it

> Part of the `art-asset-registry` skill. The ledger and every file it records are engine-neutral;
> the engine plugin today is `unity-dev`, whose `unity-3d-models` (`unity-dev` plugin) audits each
> imported model against its record and budget row. The last column names its skill for each artefact.

## Hand-off to an engine

| Artefact | Contract | What the engine does | `unity-dev` skill |
|---|---|---|---|
| A recorded file (a mesh, a sheet, a clip) and its current approved record | `reference/ledger-schema.md`; the class's `3D budgets` row, `comfyui-asset-generation` → `reference/budgets.md` | imports the file and reads what each imported model costs (triangles, textures) against its class's row | `unity-3d-models` → `reference/model-audit.md`, `reference/budgets.md` |
| `check --json` and its exit code | 0 green, 2 failed or refused, 3 harness (`reference/ledger-schema.md`) | a CI step reads the ledger's verdict beside the engine's own tests, the three codes meaning the same as its test merger's (`merge_results.py`) | `unity-debug` → `reference/parallel-runs.md` |
