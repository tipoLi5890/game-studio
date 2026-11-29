# Interchange: glTF in, pipelines decide what comes out

> Part of the `unreal-asset-import` skill. The import framework that handles glTF, its pipelines
> and its Python entry point. The task-based route is `reference/asset-import-task.md`.

## 1. What goes through it

The plugins "Interchange Editor" and "Interchange Framework" are on by default. glTF (`.gltf`,
`.glb`) and MaterialX always go through Interchange. FBX goes through it only when the engine in
use routes it there, behind the console variable `Interchange.FeatureFlags.Import.FBX` (and
`Interchange.FeatureFlags.Import.FBX.ToLevel` for a level import); a format Interchange does not
handle falls back to the legacy importer. Read the variable before relying on either route:

```text
Interchange.FeatureFlags.Import.FBX ?          (in the editor's console: prints its help)
```

```python
unreal.SystemLibrary.get_console_variable_bool_value('Interchange.FeatureFlags.Import.FBX')
```

`templates/import_static_meshes.py` prints which route FBX takes before it imports, so the log of
every run says which options applied.

## 2. Pipelines

A pipeline turns what the file holds into assets and settings. The project's stack lives in
Project Settings > Engine > Interchange; the defaults are the Default Assets Pipeline, Default
Material Pipeline, Default Texture Pipeline, Default Scene Assets Pipeline and Default Scene Level
Pipeline. A re-import reuses the stack the asset was first imported with.

The generic assets pipeline (`unreal.InterchangeGenericAssetsPipeline`) carries the settings a
script cares about, in groups:

| Group | Settings that decide a game asset |
|---|---|
| `common_meshes_properties` | `force_all_mesh_as_type`, `auto_detect_mesh_type`, `import_lods`, `bake_meshes`, `recompute_normals`, `recompute_tangents`, `use_mikk_t_space`, `remove_degenerates`, `import_sockets`, `keep_sections_separate` |
| `common_skeletal_meshes_and_animations_properties` | `skeleton`, `import_only_animations`, `use_t0_as_ref_pose`, `import_meshes_in_bone_hierarchy`, `add_curve_metadata_to_skeleton` |
| `mesh_pipeline` | `import_static_meshes`, `import_skeletal_meshes`, `combine_static_meshes`, `import_collision`, `create_physics_asset`, `import_morph_targets`, `build_nanite`, `generate_lightmap_u_vs`, `lod_group`, `bone_influence_limit` |
| `animation_pipeline` | `import_animations`, `import_bone_tracks`, `animation_range`, `frame_import_range`, `custom_bone_animation_sample_rate`, `remove_curve_redundant_keys` |
| top level | `import_offset_rotation`, `import_offset_translation`, `import_offset_uniform_scale`, `use_source_name_for_asset`, `asset_name`, `reimport_strategy` |

Custom pipelines are classes: `UInterchangePipelineBase` with `ExecutePipeline(...)` in C++ or
Blueprint, `unreal.InterchangePythonPipelineBase` with `@unreal.uclass()` and `unreal.uproperty(...)`
in Python.

## 3. Importing from Python

```python
import unreal

params = unreal.ImportAssetParameters(
    is_automated=True,                    # no modal window
    replace_existing=True,
    destination_name='SM_Parcel',
    override_pipelines=[unreal.SoftObjectPath('/Game/CourierRun/Import/PropPipeline')])
source = unreal.InterchangeManager.create_source_data('C:/Work/Art/props/parcel_crate.glb')
manager = unreal.InterchangeManager.get_interchange_manager_scripted()
objects = manager.import_asset('/Game/CourierRun/Props', source, params) or []
unreal.EditorAssetLibrary.save_directory('/Game/CourierRun/Props')
```

- `create_source_data` and `get_interchange_manager_scripted` are class methods.
- `import_asset` returns the imported objects, or `None`: treat an empty or `None` result as a
  failed import. `import_scene` returns a bool and places the scene in a level;
  `scripted_import_asset_async` does not wait. `can_translate_source_data(source)` asks first
  whether any translator reads the file.
- **`override_pipelines` takes pipeline asset paths** (`unreal.SoftObjectPath`), not pipeline
  objects built in the script. To change a setting, keep a pipeline asset in the project
  (`/Game/CourierRun/Import/PropPipeline`, made and saved in the editor) and point at it; with no
  override the project's stack applies.
- Save after the import: the Interchange call does not take a `save` flag.

Runtime and Blueprint import nodes exist too (Create Source Data, Get Interchange Manager Scripted,
Import Asset, Import Scene), but skeletal meshes and animations are not supported that way; a
character goes through the editor script.

## 4. glTF from the asset side

The asset side hands props and characters over as files it has checked on disk
(`comfyui-asset-generation` (`game-assets` plugin) → `reference/engine-handoff.md`). A glTF is in
metres with +Y up; the engine's unit is the centimetre (the FBX option Convert Scene Unit converts
to it). Check once per pipeline that a 1.8 m courier imports about 180 units tall: a factor of 100
in either direction means a pipeline or a source scale is wrong, not the mesh.

## 5. From the symptom

| You see | Cause | Fix |
|---|---|---|
| A dialog opens in an editor script, or a headless run hangs | `is_automated` left `False` | set it |
| FBX options in the script change nothing | FBX goes through Interchange in this engine | read the console variable (§1); set the options on a pipeline asset |
| The prop is 100 times too large or too small | a scale in the pipeline (`import_offset_uniform_scale`) or the source | §4; fix it once in the pipeline asset |
| A re-import ignores a new pipeline | a re-import reuses the original stack | delete the asset and import it again with the new pipeline |
| Materials made per mesh, one per primitive | the source has one material per primitive | merge materials on the asset side; the budget audit counts them |
