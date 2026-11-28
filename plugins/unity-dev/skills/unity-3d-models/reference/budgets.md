# Budgets: the preset ladder's Unity steps

> Part of the `unity-3d-models` skill. The steps of the generation preset ladder that run in
> Unity, and how the audit takes a class's row. The ladder itself, the two tables a project keeps
> in `ART_DIRECTION.md` under `## 3D` (`3D asset classes`, `3D budgets`), every column, the
> default rows and how a tool reads a row live in the `game-assets` plugin:
> `comfyui-asset-generation` → `reference/budgets.md`.

The default rows are not repeated here. A project copies them from there into its own
`ART_DIRECTION.md`, and every tool reads only the project's file. The ladder's other steps —
generating the rungs, inspecting each GLB, the side-by-side sheet, the person's pick and the row
— are the same for every engine and stay in that file.

## Step 3 · Static copies in the real scene

Import each rung unrigged — a character too, in its rest pose — through glTFast
(`reference/import-and-decimate.md`), and place `instances` copies where the game puts them,
under the game camera, at its usual distance and at its closest. Same light, same
post-processing, nothing else changed. The sheet's screenshots, one per rung from the same
camera, come from this scene.

## Step 5 · A frame window per rung

One `perf-window/1` record per rung, labelled `<class>/<preset>`, plus one with no copies to
subtract — `FrameSampler.cs` and `compare_windows.py`, `unity-profiling` →
`reference/frame-windows.md` and `unity-profiling` → `reference/compare.md`. An Editor window
gives the shape of the curve; the absolute milliseconds come from the target device — skill
`unity-device-testing`. Every window goes into `ArtDirection/budgets/<class>/perf.jsonl`.

## A rigged class

The ladder measures a static mesh. Skinning, bone count and blend shapes add cost the ladder
never sees: confirm the rigged character under the game camera with a frame window at import
(`unity-rigged-character`).

## The row in the audit

`ModelAudit.cs` takes the class's row as seven numbers — `target_tris`, `ceiling_tris`,
`target_tex_px`, `ceiling_tex_px`, `max_materials`, `max_bones`, `max_mb` — as arguments or as
`MODEL_AUDIT_*` variables; the call and the variable for each column are
`reference/model-audit.md`.

- **A row with no date in `calibrated`**: pass no numbers. The audit reports the counts and fails
  nothing, the same rule every tool keeps for an uncalibrated row.
- **A dated row**: each cell as its number; `-` or an empty cell is `0`, and `0` is not checked.
  Past `target × 1.25` warns; over a ceiling or a `max_*` fails.
- `preset`, `lod_ratio`, `calibrated` and `note` are not arguments.

The courier run's `pickup` row of `reference/model-audit.md`, dated, is
`ModelAudit.Audit("Assets/Models/Pickup", 7900, 12000, 1024, 2048, 2, 0, 3f)`.

## Where each need is answered

| Need | Read |
|---|---|
| The ladder, both tables, their default rows, reading a row, gltf-transform or Blender | `comfyui-asset-generation` → `reference/budgets.md` |
| The audit's call, its variables and its report | `reference/model-audit.md` |
| Importing a rung: glTFast, staging, the `Model` child | `reference/import-and-decimate.md` |
| Pivot, scale, collision, LODs and the prefab name per class | `reference/asset-classes.md` |
| Frame windows and comparing them | `unity-profiling` → `reference/frame-windows.md`, `unity-profiling` → `reference/compare.md` |
| The rigged character's import, Avatar and Animator | `unity-rigged-character` |
