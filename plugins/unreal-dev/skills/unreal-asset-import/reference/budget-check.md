# The budget check and the import plan

> Part of the `unreal-asset-import` skill. `scripts/import_plan.py` reads the source files with no
> engine, holds them to one row of the project's `3D budgets` table, and writes the plan the editor
> scripts follow. The default rows, the preset ladder and how a row is picked are the asset side's:
> `comfyui-asset-generation` (`game-assets` plugin) → `reference/budgets.md`. This file keeps no
> copy of them.

## 1. Run it

```bash
python3 scripts/import_plan.py Art/props/ --dest /Game/CourierRun/Props \
    --budgets ART_DIRECTION.md --class pickup --out ImportPlans/props.plan.json
echo "exit=$?"
```

```
parcel_crate.glb: static, tris 1204, materials 1, tex_px 1024, bones 0, mb 0.412
WARN parcel_crate.glb: tex_px 1024 is past target_tex_px 512 x 1.25
vent_cap.glb: static, tris 96, materials 1, tex_px 0, bones 0, mb 0.02
import_plan: PASS 2 sources (2 static, 0 skeletal, 0 animation), 7 limits; plan ImportPlans/props.plan.json
```

The row's numbers come from the project's own `ART_DIRECTION.md`, read by its documented rules, or
as flags when the project keeps none:

| Flag | `3D budgets` column | Kind |
|---|---|---|
| `--target-tris` | `target_tris` | a warning past target x 1.25, never a failure |
| `--ceiling-tris` | `ceiling_tris` | gate |
| `--target-tex-px` | `target_tex_px` | a warning past target x 1.25 |
| `--ceiling-tex-px` | `ceiling_tex_px` | gate |
| `--max-materials` | `max_materials` | gate |
| `--max-bones` | `max_bones` | gate |
| `--max-mb` | `max_mb` | gate (MB of 2^20 bytes; a `.gltf`'s buffers and images included) |

- `--budgets FILE --class NAME` reads the first table whose first column is `class` under the
  heading `3D budgets`. `-` or an empty cell is not set.
- **A row with no date in `calibrated` is report only**: counts printed, nothing gated, one warning.
  A flag given beside it still applies, which is how a hard limit is held before the ladder has run.
- A cell that is not a plain number, a `calibrated` that is neither a date nor `-`, or a class the
  table lacks: refused (exit 1).

## 2. What is counted

| Count | From |
|---|---|
| `tris` | every mesh instance in the glTF's default scene: indices / 3 (or vertices / 3 unindexed), strips and fans n − 2; points and lines are reported, not counted |
| `materials` | distinct materials over those primitives; a primitive with none counts one default material |
| `tex_px` | the longest side of the largest image a used material references, through any `...Texture` slot or a texture extension's source; PNG and JPEG are read from their headers |
| `bones` | joints of the largest skin; for an FBX, the deform bones of its `skeleton/1` file |
| `mb` | the file and its external buffers and images |
| `clips` | the glTF's animations, by name |

**Unknown is not zero.** An image in another format (WebP, KTX2) leaves `tex_px` unknown; an FBX
with no glTF of the same stem beside it leaves `tris`, `materials` and `tex_px` unknown. A gate
set on an unknown count fails with the reason, so a budget is never passed by not reading the file.
Have the asset side write the GLB beside the FBX, or audit in Blender before export.

These are the source file's counts. What renders is the imported mesh: after the import,
`templates/import_static_meshes.py` logs `StaticMesh.get_num_triangles(0)` per mesh beside the
source count, and Nanite or generated LODs change what a frame draws again.

## 3. Kinds and the plan

| Kind | Read from | The plan needs |
|---|---|---|
| `static` | a glTF with meshes and no skin; an FBX with `--kind static` | a `/Game/` folder |
| `skeletal` | a glTF with a skinned mesh; an FBX with its `skeleton/1` file beside it (`<stem>.unreal.skeleton.json`, else `<stem>.skeleton.json`) | optional `--skeleton` (else a new skeleton) |
| `animation` | a glTF with clips and no mesh; an FBX with `--kind animation` | `--skeleton`, the skeleton the clips play on |

An FBX and a glTF of the same stem in one folder are one model: the FBX is planned, the glTF is
read for its counts. Each item carries `source`, `format`, `kind`, `destination_path`,
`destination_name` (the stem, letters, digits and `_` only), `counts`, `clips`, `skeleton` and
`skeleton_json` where they apply, and its `problems` and `warnings`. The plan's `pass` is false
when any item has a problem, and both editor scripts refuse such a plan.

| Exit | Verdict | When |
|---|---|---|
| 0 | `PASS` | every source planned, every gate held |
| 2 | `FAIL` | a gate failed; a source that does not parse; an FBX of unknown kind; an animation without `--skeleton`; two sources with one destination name |
| 3 | `UNVERIFIED` | a source path that does not exist; no model under the paths |
| 1 | refused | a bad flag; a `--dest` outside `/Game/`; a budgets file that breaks the reading rules |

## 4. In the project

Keep the plan with the import: commit `ImportPlans/*.plan.json` (a project folder of its own;
`Saved/` is rebuilt and never the place for it) and hand it to the asset ledger as evidence
(`art-asset-registry` (`game-assets` plugin)). Re-running the plan on the same
files gives the same assets; a changed count in the plan's diff is the first sign that a source
file changed.
