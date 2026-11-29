# AssetImportTask and AssetTools: the scripted import

> Part of the `unreal-asset-import` skill. The editor Python objects that import a file the same
> way every time; Interchange's own entry point is `reference/interchange.md`, the FBX options
> `reference/fbx-options.md`. Running an editor script headless is `unreal-editor-python`.

## 1. One task per file

```python
import unreal

task = unreal.AssetImportTask()
task.set_editor_property('filename', 'C:/Work/Art/props/parcel_crate.fbx')
task.set_editor_property('destination_path', '/Game/CourierRun/Props')
task.set_editor_property('destination_name', 'SM_Parcel')
task.set_editor_property('replace_existing', True)
task.set_editor_property('automated', True)     # no dialog: a headless run would wait for one forever
task.set_editor_property('save', True)          # write the package to disk after the import
task.set_editor_property('options', options)    # an FbxImportUI, reference/fbx-options.md
unreal.AssetToolsHelpers.get_asset_tools().import_asset_tasks([task])
imported = task.get_objects()                   # the objects made; empty when the import failed
```

| Property | Set it to | Why |
|---|---|---|
| `filename` | the absolute source path | the result never depends on where the editor started |
| `destination_path` | a `/Game/...` folder | where the asset lands |
| `destination_name` | the asset name, or empty for the file's stem | names the asset; two files with one name overwrite each other |
| `replace_existing` | `True` on a re-import | replace the asset of that name instead of keeping it |
| `replace_existing_settings` | `True` to apply new options on a re-import | this task's options win over the ones stored with the asset |
| `automated` | `True` | no modal dialog |
| `save` | `True` | without it the asset exists only in memory and the run ends without it |
| `options` | the importer's options object | without it the importer's defaults decide |
| `async_` | leave `False` | a script that reads the result must not race the import |

`get_objects()` is the result; `imported_object_paths` holds the same as paths, and `result` is
deprecated in its favour. **An empty result is a failed import.** Check it every time: a script
that does not look at the result reports success for an import that made nothing.

## 2. AssetTools beyond import

`unreal.AssetToolsHelpers.get_asset_tools()` returns `unreal.AssetTools`, which also has
`import_assets_automated(import_data)`, `create_asset(asset_name, package_path, asset_class,
factory, ...)` (an IK Rig is made this way: `unreal-rigged-character`), `duplicate_asset`,
`rename_assets`, `export_assets` and `find_soft_references_to_object`.

## 3. After the import

| Check | How |
|---|---|
| It made what you asked for | `isinstance(o, unreal.StaticMesh)`, `unreal.SkeletalMesh`, `unreal.AnimSequence` over the result |
| The triangles reaching the frame | `StaticMesh.get_num_triangles(0)` (LOD 0's render data), `get_num_lods()` |
| A skeletal mesh is on the intended skeleton | its `skeleton` property against the skeleton you passed |
| No bone was dropped | the bone names (`unreal.SkeletonModifier`, `get_all_bone_names()`) against the asset side's `skeleton/1` file |
| It is saved | `task.save`, or `unreal.EditorAssetLibrary.save_directory('/Game/CourierRun/Props')` |

`templates/import_static_meshes.py` and `templates/import_skeletal_mesh.py` do all of this per item
of an import plan and end with one `UNREAL_DEV_DONE` or `UNREAL_DEV_FAIL` line, which is what the
headless runner of `unreal-editor-python` requires; they also write their summary to the JSON file
the runner names in `UNREAL_DEV_OUT`.

## 4. From the symptom

| You see | Cause | Fix |
|---|---|---|
| The headless run never ends | `automated` left `False`: the import asks through a dialog | set it; the runner's timeout ends such a run |
| The run passes, the asset is not in the Content Browser after a restart | `save` left `False` | set it, or save the folder |
| A re-import changes nothing | `replace_existing` off, or the old options kept | `replace_existing`, and `replace_existing_settings` for new options |
| The script logs success and nothing was imported | the result was never checked | treat an empty `get_objects()` as a failure |
| Two props overwrite each other | one `destination_name` for two files | `import_plan.py` fails a plan that does this |
| A mesh is a skeletal mesh, or the other way round | the importer detected the type | set the type in the options (`reference/fbx-options.md`) and turn detection off |
