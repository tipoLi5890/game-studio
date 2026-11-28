# Import settings — what a `.glb` import writes and every knob in its `.import` file

> Part of the `godot-3d-models` skill. The examples are glTF files from Blender's glTF exporter,
> imported headless (`--headless --import`) in a throwaway project. The courier-run props:
> `parcel_crate.glb` (two materials, a 512x256 image, a `-col` and a `-colonly` box) and
> `rooftop_props.glb` (a 3968-triangle SentryDome, `Parcel-rigid`, `Marker-noimp`, a plain
> Ledge with a clip `Spin-loop`).

## 1. What one import writes

`godot --headless -l en --path <project> --import` imports everything new or changed and exits by
itself. For `models/parcel_crate.glb` it writes:

| File | What it is |
|---|---|
| `models/parcel_crate.glb.import` | the settings (below); commit it, it is how the import is reproduced |
| `models/parcel_crate_crate_base.png` and its `.import` | the image embedded in the GLB, extracted beside it and imported as a texture in the same pass (`gltf/embedded_image_handling=1`) |
| `.godot/imported/parcel_crate.glb-<md5>.scn` | the scene the game loads; never commit `.godot/` |
| `.godot/imported/parcel_crate_crate_base.png-<md5>.ctex` | the texture |

No `.uid` file appears for the `.glb`: its uid is the `uid=` line in `[remap]`. A scene that
instances the `.glb` before any import fails to load it (`ERROR: No loader found for resource`)
and Godot still exits 0, so import first and read the output for `ERROR:` lines
(`godot-verify` → `reference/markers.md`).

The imported tree of `parcel_crate.glb`, root first:

```
parcel_crate (Node3D)
  GateBlock (StaticBody3D)                  <- GateBlock-colonly: collision only, no mesh
    CollisionShape3D  ConcavePolygonShape3D
  Ledge (MeshInstance3D)                    <- Ledge-col: the mesh plus a static body
    StaticBody3D
      CollisionShape3D  ConcavePolygonShape3D
  ParcelCrate (MeshInstance3D)  ArrayMesh, 2 surfaces: CrateWood (the 512x256 texture), CrateStrap
```

## 2. The `[params]` section

A fresh import writes every key with its default. The ones that matter for game assets:

| Key | Default | Use |
|---|---|---|
| `nodes/root_type`, `nodes/root_name` | `""` | `"StaticBody3D"` and `"RooftopProps"` make the root that type and name |
| `nodes/root_scale`, `nodes/apply_root_scale` | `1.0`, `true` | scale 2.0 doubles every child's position and leaves every scale at 1: the scale is baked into the content |
| `nodes/use_name_suffixes`, `nodes/use_node_type_suffixes` | `true` | the name suffixes of section 3 |
| `meshes/generate_lods` | `true` | section 5 |
| `meshes/create_shadow_meshes`, `meshes/ensure_tangents`, `meshes/light_baking` | `true`, `true`, `1` | shadow meshes, tangents for normal maps, how the mesh takes baked light (`godot-rendering-3d` → `reference/lighting.md`) |
| `skins/use_named_skins` | `true` | |
| `animation/import`, `animation/fps`, `animation/remove_immutable_tracks`, `animation/import_rest_as_RESET` | `true`, `30`, `true`, `false` | clips: `godot-animation` |
| `import_script/path` | `""` | section 6 |
| `materials/extract`, `materials/extract_format`, `materials/extract_path` | `0`, `0`, `""` | section 4 |
| `_subresources` | `{}` | per node, mesh, material and clip settings (below) |
| `gltf/naming_version`, `gltf/embedded_image_handling`, `gltf/texture_map_mode` | `2`, `1`, `1` | glTF-only |

`ResourceImporterScene` in the class reference lists the importer's own keys (the `gltf/*` keys
come from the glTF reader and are not there).

### `_subresources`

One dictionary, keyed by kind, then by name:

```
_subresources={
"nodes": {
"PATH:Ledge": {
"generate/physics": true,
"physics/shape_type": 3
}
},
"materials": {
"CrateStrap": {
"use_external/enabled": true,
"use_external/path": "res://materials/ledge_blue.tres"
}
},
"animations": {
"Spin": {
"settings/loop_mode": 0
}
}
}
```

- **Nodes** are `PATH:` plus the node's path in the imported scene, root excluded
  (`PATH:Ledge`, `PATH:CourierRig/Skeleton3D`).
- **Materials** and **animations** are keyed by their name in the file, after suffixes are
  stripped (Spin, not Spin-loop).

### Editing the file

Two ways work headless:

- The engine's own writer: a SceneTree script with `ConfigFile` (`load`, `set_value("params",
  "_subresources", {...})`, `save`). It rewrites the whole file and drops `nodes/root_script=null`.
- A text edit (`godot-rigged-character`'s `bone_map.py import-entry` parses and rewrites
  `_subresources`).

**Godot notices a changed `.import` by its modification time, in whole seconds.** An edit made in
the same second as the import that wrote the file is never re-imported, and nothing says so. A
script that imports, edits and re-imports must move the file's time on a second (`os.utime`)
before the second import.

**A hand-written `.import` placed before the first import is honoured** (its `import_script/path`
runs on that first import), and Godot fills in the missing keys, though not always with a fresh
import's defaults: `gltf/texture_map_mode` comes back `0` where a fresh import writes `1`. Prefer
editing the file Godot wrote; write one by hand only to choose the importer up front (an
AnimationLibrary: `godot-rigged-character`).

## 3. Name suffixes in the source file

Name the object in Blender; the suffix is read on import (`nodes/use_name_suffixes`).

| Suffix | Becomes |
|---|---|
| `-col` | the MeshInstance3D plus a StaticBody3D child with a `ConcavePolygonShape3D`; the suffix stripped |
| `-colonly` | a StaticBody3D with the collision shape and no mesh; the suffix stripped |
| `-rigid` | a RigidBody3D holding the mesh and a `ConvexPolygonShape3D`; the node keeps the name `Parcel-rigid` |
| `-noimp` | nothing: the node is left out |
| `-loop` on a clip (Blender action) | the clip Spin with `loop_mode` 1 (linear loop) |

## 4. Collision without a suffix: `generate/physics`

Per node in `_subresources.nodes`: `"generate/physics": true`, a `physics/shape_type` and a
`physics/body_type`.

| `physics/shape_type` | Shape made | `physics/body_type` | Body made |
|---|---|---|---|
| 0, 1 | `ConvexPolygonShape3D` | 0 | a StaticBody3D child under the mesh |
| 2 | `ConcavePolygonShape3D` | 1 | a RigidBody3D in the mesh's place, the mesh as its child |
| 3 | `BoxShape3D` | 2 | an Area3D in the mesh's place, **and the mesh is gone** |
| 4 | `SphereShape3D` | | |
| 5 | `CylinderShape3D` | | |
| 6 | `CapsuleShape3D` | | |
| 7 | `ConcavePolygonShape3D` on the dome | | |

A trimesh (concave) shape suits static level geometry; anything that moves takes a convex or
primitive shape (`godot-physics` → `reference/bodies.md`). Collision class per asset class
(`trigger`, `proxy`, `capsule`) comes from the `3D asset classes` table
(`comfyui-asset-generation` → `reference/budgets.md`).

## 5. Materials

- **Default material.** A primitive with no material in the file still gets one: three
  material-less meshes count as three distinct materials in the audit (`budget-audit.md`).
- **Extract to files**: `materials/extract=1` with `materials/extract_path="res://materials/"`
  writes `CrateWood.tres` and `CrateStrap.tres` there and points the surfaces at them. The files
  are named after the material only, so two models with a material of the same name meet in one
  file: give each model its own folder, or unique material names in the source.
- **Use a project material instead**: `_subresources.materials.<name>` with
  `"use_external/enabled": true` and `"use_external/path"`; the surface then points at that
  `.tres`.
- An embedded image is extracted beside the model (`<model>_<image>.png`) and imported as a
  texture; its size is readable headless (`get_width()`, `get_height()`).

Which material type and maps to use: `godot-rendering-3d` → `reference/lighting.md`.

## 6. Import script

`import_script/path="res://.../post_import_audit.gd"` runs the script's `_post_import(scene)` on
every import of that file, headless included. What it receives:

- the final node types (MeshInstance3D with an ArrayMesh, bodies from suffixes), not importer
  meshes;
- for a rigged model, the skeleton after the retarget (renamed bones);
- `get_source_file()` is the `res://` path of the model.

Whatever it returns is saved as the imported scene; meta set on the root survives into the saved
scene. Nodes it adds are saved only if their `owner` is the scene root. Not every property of a
node built there survives the save: `godot-rigged-character` builds its spring colliders at
runtime for that reason.

## 7. LODs

`meshes/generate_lods=true` builds levels of detail **inside each ArrayMesh**: no extra nodes, and
the level count is not readable from the imported mesh headless (the surface data reports no
`lods`). Its cost shows on disk: the 3968-triangle dome's `.scn` is 147 KB with LODs, 104 KB
without. The level is chosen when drawing (the project setting
`rendering/mesh_lod/lod_change/threshold_pixels`, and `GeometryInstance3D.lod_bias` per node), so
which level shows, and whether it looks right, is a windowed check; a headless run cannot show it.

Hand-made LOD meshes from the asset side are separate nodes: show each in a distance band with
`GeometryInstance3D.visibility_range_begin` and `GeometryInstance3D.visibility_range_end` on the
nodes, and turn `meshes/generate_lods` off for that file so Godot does not add its own levels on
top.

## 8. Orientation and scale

Blender's −Y facing becomes +Z in Godot (the courier's root motion runs along +Z), which is
`Vector3.MODEL_FRONT`. A model whose front is +Z faces away from a `Node3D`'s own forward (−Z):
turn the model on a child under the asset root, so the root keeps the pivot and scale
(`comfyui-asset-generation` → `reference/engine-handoff.md`).
