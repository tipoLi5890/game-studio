# FBX options: static mesh, skeletal mesh, animation

> Part of the `unreal-asset-import` skill. The legacy importer's options object, `unreal.FbxImportUI`,
> passed as an `AssetImportTask`'s `options` (`reference/asset-import-task.md`). Whether the engine
> in use sends FBX through Interchange instead is `reference/interchange.md` §1: read it first.

## 1. The object and its three parts

```python
options = unreal.FbxImportUI()
options.set_editor_property('automated_import_should_detect_type', False)   # say what it is
options.set_editor_property('mesh_type_to_import', unreal.FBXImportType.FBXIT_SKELETAL_MESH)
options.set_editor_property('import_mesh', True)
options.set_editor_property('import_as_skeletal', True)
options.set_editor_property('skeleton', unreal.load_asset('/Game/CourierRun/Characters/SK_Courier'))
data = options.get_editor_property('skeletal_mesh_import_data')
data.set_editor_property('import_morph_targets', True)
```

| Part | Holds |
|---|---|
| `FbxImportUI` itself | `import_mesh`, `import_as_skeletal`, `import_animations`, `import_materials`, `import_textures`, `skeleton`, `mesh_type_to_import`, `create_physics_asset`, `physics_asset`, `automated_import_should_detect_type`, `override_full_name` |
| `static_mesh_import_data` | `combine_meshes`, `auto_generate_collision`, `one_convex_hull_per_ucx`, `generate_lightmap_u_vs`, `build_nanite`, `remove_degenerates`, `normal_import_method`, `bake_pivot_in_vertex`, `transform_vertex_to_absolute` |
| `skeletal_mesh_import_data` | `import_morph_targets`, `use_t0_as_ref_pose`, `update_skeleton_reference_pose`, `import_meshes_in_bone_hierarchy`, `preserve_smoothing_groups`, `keep_sections_separate`, `threshold_position`, `import_content_type` |
| `anim_sequence_import_data` | `animation_length`, `frame_import_range`, `use_default_sample_rate`, `custom_sample_rate`, `import_bone_tracks`, `import_custom_attribute`, `remove_redundant_keys`, `delete_existing_morph_target_curves`, `do_not_import_curve_with_zero`, `snap_to_closest_frame_boundary` |

Each part also carries scene settings: `convert_scene` and `import_uniform_scale` in all three;
`convert_scene_unit` (the file's unit to centimetres) and `force_front_x_axis` in the two mesh
parts; `import_translation` and `import_rotation` in the static one. The import dialog shows the same
settings under their labels (Skeleton, Import Mesh, Import Morph Targets, Use T0 As Ref Pose,
Create PhysicsAsset, Import Animations, Animation Length, Convert Scene, Force Front XAxis, Convert
Scene Unit, Normal Import Method, Material Import Method).

## 2. Three recipes

| Kind | `mesh_type_to_import` | Also |
|---|---|---|
| A prop | `FBXIT_STATIC_MESH` | `import_as_skeletal` False; `combine_meshes` True for one asset per file; `auto_generate_collision` for a simple shape |
| A rigged character | `FBXIT_SKELETAL_MESH` | `import_as_skeletal` True; `skeleton` to share an existing skeleton, or none for a new one; `create_physics_asset` True; `import_morph_targets` for shape keys |
| Clips onto a skeleton | `FBXIT_ANIMATION` | `import_mesh` False, `import_animations` True, `skeleton` required; `import_bone_tracks` True |

`templates/import_static_meshes.py` and `templates/import_skeletal_mesh.py` are these recipes,
item by item from an import plan.

## 3. The settings that cause the classic failures

- **Type detection.** With `automated_import_should_detect_type` left on, the importer decides
  static or skeletal from what the file holds, not from what the plan meant. Turn it off
  and set `mesh_type_to_import`.
- **Clips need the skeleton.** An animation import with no `skeleton` has nothing to play on;
  pass the skeleton asset the character was imported onto, never a second copy of it.
- **One skeleton per rig.** Importing a character twice without `skeleton` makes two skeletons;
  clips imported onto one do not play on a mesh of the other. Import the body once, then pass its
  skeleton to every later file of that rig.
- **Reference pose.** `use_t0_as_ref_pose` takes the first frame as the rest pose; leave it off for
  a file whose rest pose is the bind pose the asset side exported. `update_skeleton_reference_pose`
  rewrites an existing skeleton's rest pose from the file: off, unless that is the intent.
- **Units and axes.** `convert_scene_unit` brings the file's unit to centimetres; `convert_scene`
  converts the file's axes. Leave both on for files from the asset side and check the height once
  (`reference/interchange.md` §4); a file that needs `import_uniform_scale` other than 1 points at
  an export setting to fix at the source.
- **Takes in the character's file.** The asset side's Unreal export carries one take per action,
  named as the action, from frame 0, and its own result lists them (`export.clips`:
  `blender-retarget` (`game-assets` plugin) → `reference/engine-handoff.md`, The FBX for Unreal).
  Import the character with `import_animations` on (the skeletal template's `CLIPS`), then, on the
  first character, count the animation assets the import made, and the skeleton each sits on,
  against that list; a take that did not arrive goes in as its own animation import onto the
  character's skeleton (§2).
- **Bones in the mesh's hierarchy.** `import_meshes_in_bone_hierarchy` imports meshes parented under
  bones as part of the skeletal mesh; a held prop exported under the hand comes in welded to the
  body unless the asset side exported it on its own (`unreal-rigged-character` → `reference/sockets.md`).

## 4. From the symptom

| You see | Cause | Fix |
|---|---|---|
| A character came in as a static mesh | type detection, or `import_as_skeletal` off | §3, type detection |
| Clips import but do nothing on the character | imported onto another skeleton | pass the character's skeleton (`templates/import_skeletal_mesh.py` checks it) |
| The mesh stands 100 times too tall, or lies on its back | units or axes not converted, or converted twice | §3, units and axes |
| Shape keys are missing | `import_morph_targets` off, or the exporter dropped them | turn it on; check the exporter's shape key option on the asset side |
| A bone the rig needs is missing after import | the exporter left it out (a deform-only export drops a bone whose Deform flag is off) | `templates/import_skeletal_mesh.py` compares against the `skeleton/1` file and names it |
| The prop in the hand is part of the body mesh | the prop was exported under the hand bone | export the prop on its own; attach it at runtime to a socket |
