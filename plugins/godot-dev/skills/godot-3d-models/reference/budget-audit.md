# Budget audit — an imported model against its class's row

> Part of the `godot-3d-models` skill. `scripts/model_audit.py` imports glTF models in a throwaway
> project and checks what Godot built against one row of the `3D budgets` table;
> `resources/post_import_audit.gd` is the counter it uses, and also works as a model's import
> script. The default rows, the ladder that picks a row and how a row is read:
> `comfyui-asset-generation` → `reference/budgets.md`. This file is the Godot side only.

## 1. Run it

The row's numbers are arguments; a column the project leaves `-` is a flag left out.

```bash
export GODOT_BIN=/path/to/Godot            # or --godot PATH
python3 scripts/model_audit.py models/pickup/ --target-tris 7900 --ceiling-tris 12000 \
    --target-tex-px 1024 --ceiling-tex-px 2048 --max-materials 2 --max-mb 3 \
    --json-out /tmp/model-audit/pickup.json
echo "exit=$?"
```

| Flag | `3D budgets` column | Kind |
|---|---|---|
| `--target-tris` | `target_tris` | warning past target x 1.25, never a failure |
| `--ceiling-tris` | `ceiling_tris` | gate |
| `--target-tex-px` | `target_tex_px` | warning past target x 1.25 |
| `--ceiling-tex-px` | `ceiling_tex_px` | gate |
| `--max-materials` | `max_materials` | gate |
| `--max-bones` | `max_bones` | gate |
| `--max-mb` | `max_mb` | gate (MB of 2^20 bytes, the file plus a `.gltf`'s buffers and images) |

A row with no date in `calibrated` is report-only: pass no limits, and the audit prints the counts,
warns `no budget given`, and checks only that each model loaded. A hard limit wanted before the
ladder has run is passed as an explicit number.

| Exit | Means |
|---|---|
| 0 | every model loaded and passed every gate that was given |
| 2 | a gate failed, or a model did not import or load (`loaded` gate): a verdict |
| 3 | nothing was verified: no Godot, a missing file, a timeout, no sentinel from the audit run |
| 1 | usage, or a file that is not `.glb` / `.gltf` |

The last line is the verdict, `model_audit: PASS|FAIL|UNVERIFIED ...`, with the counts in it; each
failed gate has a `FAIL` line above it.

## 2. What is counted, and where from

Godot's view of the model after an import with the importer's defaults, not the source file's
(the source file's own counts are `inspect_glb.py` on the asset side, skill
`comfyui-asset-generation`).

| Field | Read from |
|---|---|
| `tris` | every MeshInstance3D's surfaces: index count / 3, or vertex count / 3 when not indexed; LOD levels are not added |
| `surfaces` | material slots in total |
| `materials` | distinct materials on those surfaces (`MeshInstance3D.get_active_material`, so overrides count) |
| `tex_px` / `tex_path` | the longest side of the largest texture on those materials: every `BaseMaterial3D` texture slot, every texture uniform of a `ShaderMaterial`, and `next_pass` materials |
| `bones` | the largest Skeleton3D's bone count |
| `collision_shapes`, `clips`, `root_type` | reported, not gated |
| `mb` | the file on disk |

Two things the counts show on the courier-run props:

- **A primitive with no material gets one of its own.** `rooftop_props.glb` (three meshes, no
  materials in the file) counts three materials. Give the source one shared material, or expect
  the count.
- **Collision helpers count.** The `-col` mesh of `parcel_crate.glb` is a real mesh in the game
  and its triangles are in `tris`; a `-colonly` box is not a mesh and adds none.

## 3. The report

`--json-out` writes a gate/1 report: `pass`, `verdict` (`green` or `failed`), `gates` (every
model's gates, named `<file>.<gate>`), `warnings`, `budget` (the limits given), `godot` (the
version that imported), and `models`, one row per file:

```json
{"path": "models/pickup/parcel_dome.glb", "res": "res://models/000/parcel_dome.glb", "mb": 0.031,
 "loaded": true, "root": "parcel_dome", "root_type": "Node3D", "tris": 224, "surfaces": 2,
 "non_triangle_surfaces": 0, "meshes": 1, "materials": 2, "tex_px": 256,
 "tex_path": "res://models/000/parcel_dome_parcel_label.png", "bones": 0, "skeletons": 0,
 "collision_shapes": 0, "clips": [], "import_errors": [], "errors": [],
 "gates": [{"name": "loaded", "value": true, "limit": true, "pass": true},
           {"name": "ceiling_tris", "value": 224, "limit": 223, "pass": false}],
 "warnings": [], "verdict": "failed"}
```

Hand the report to the asset ledger as evidence (skill `art-asset-registry`); the row of the
`3D budgets` table stays in the project's `ART_DIRECTION.md`, never copied into the game.

## 4. The same counts on every import

`resources/post_import_audit.gd` as a model's import script prints the same counts on every
(re)import, and stores them as meta `import_audit` on the scene root:

```
IMPORT_AUDIT {"bones":0,"clips":[],"collision_shapes":0,"materials":2,"meshes":1,...,"source":"res://models/parcel_dome.glb","surfaces":2,"tex_px":256,"tris":224}
```

Copy it into the project (any folder), then set `import_script/path` to its `res://` path in the
model's `.import` (`reference/import-settings.md` §2, mind the whole-second rule) and import.
Game code reads the numbers back with `get_meta(&"import_audit")` on the instanced root, which is
how a test can hold a level's props to a budget without re-importing anything.

## 5. Placing the rungs

The ladder's engine half (static copies of each rung under the game camera, one frame window per
rung) is a windowed run: frames and frame times are not produced headless. Instance each rung's
imported scene `instances` times where the game puts that class, with nothing else changed, and
record the windows with `godot-profiling` → `reference/method.md`. The audit above is the part that
runs headless and in CI.
