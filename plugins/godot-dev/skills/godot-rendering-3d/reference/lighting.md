# Lighting — lights, shadows, global illumination, materials

> Part of the `godot-rendering-3d` skill. Names and limits are from the engine's class reference;
> the import rows in §3 and the material class in §4 are what a headless import produces. How any
> of it looks is guidance: a headless run cannot check it; judge it in a windowed run.

## 1. The lights

| Node | Use it for | The settings that matter first |
|---|---|---|
| `DirectionalLight3D` | the sun over the rooftops; one per scene casts shadows | `light_energy`, `light_color`, `shadow_enabled`, `sky_mode` (light and sky, light only, sky only) |
| `OmniLight3D` | a lamp over a doorway, a glowing parcel | `omni_range`, `omni_attenuation`, `shadow_enabled` only where the shadow reads |
| `SpotLight3D` | a street light, the courier's head torch | `spot_range`, `spot_angle`, `spot_attenuation` |

Common to all (`Light3D`): `light_cull_mask` against `VisualInstance3D.layers` keeps a light off
what it should not touch; `distance_fade_enabled` with `distance_fade_begin` and
`distance_fade_length` drops small lights far from the camera, which matters on Mobile and
Compatibility with their per-mesh light limits (`reference/renderers.md`); `light_bake_mode`
(`BAKE_DISABLED`, `BAKE_STATIC`, `BAKE_DYNAMIC`) says whether the light counts in a GI bake.

Light the level with one shadowed sun and the sky's ambient light (`reference/environment.md`),
then add local lights for the story; a second shadowed directional light gives every object two
shadows.

## 2. Shadows

| Problem | Setting |
|---|---|
| Sun shadows blurry near the courier | `DirectionalLight3D.directional_shadow_max_distance` shorter (the shadow covers less, so sharper); `directional_shadow_mode` `SHADOW_PARALLEL_4_SPLITS` for a long view, `SHADOW_ORTHOGONAL` for a fixed top-down camera |
| Shadows pop out at a distance | `directional_shadow_fade_start`; the split distances `directional_shadow_split_1` to `_3` |
| Stripes of shadow on lit faces (acne) | raise `Light3D.shadow_bias` or `shadow_normal_bias` a little |
| The shadow detaches from the feet | lower the same biases |
| Low resolution everywhere | `ProjectSettings` `rendering/lights_and_shadows/directional_shadow/size` and `rendering/lights_and_shadows/positional_shadow/atlas_size` (each has a `.mobile` override) |
| A prop should not cast, or should only cast | `GeometryInstance3D.cast_shadow`: `SHADOW_CASTING_SETTING_OFF`, `SHADOW_CASTING_SETTING_ON`, `SHADOW_CASTING_SETTING_DOUBLE_SIDED`, `SHADOW_CASTING_SETTING_SHADOWS_ONLY` |

Change one setting at a time and compare frames from one fixed camera.

## 3. Global illumination

| Option | Renderers | Fits | Cost and catch |
|---|---|---|---|
| None: sky ambient plus SSAO | all (SSAO not on Mobile) | small scenes, stylised looks, the toon shader | flat interiors |
| `LightmapGI` | baked from Forward+ or Mobile, drawn by all | static levels: the rooftop blocks, the depot; low-end hardware | baked only in the editor, only the children of its parent; meshes need a second UV set (a `PrimitiveMesh` has none); moving objects take light from its probes (`generate_probes_subdiv`) |
| `VoxelGI` | Forward+ only | a room or a courtyard with moving lights | `subdiv` and `size` set its detail; light leaks through one-sided walls; demanding on integrated graphics |
| SDFGI (`Environment.sdfgi_enabled`) | Forward+ only | large open levels | no bake; heavy on integrated graphics |
| `ReflectionProbe` | all (2 per mesh on Compatibility) | glossy floors and windows | `update_mode` `UPDATE_ONCE` unless the room changes |

Which meshes take part is the import option `meshes/light_baking` (`godot-3d-models` →
`reference/import-settings.md` §2). A re-import sets
`GeometryInstance3D.gi_mode` on every mesh of the model:

| `meshes/light_baking` | `gi_mode` after import | Second UV set |
|---|---|---|
| 0 | `GI_MODE_DISABLED` | no |
| 1 (the default) | `GI_MODE_STATIC` | no |
| 2 | `GI_MODE_STATIC` | yes: `ARRAY_FORMAT_TEX_UV2` set and `ArrayMesh.lightmap_size_hint` filled, sized by `meshes/lightmap_texel_size` (0.2 by default) |
| 3 | `GI_MODE_DYNAMIC` | no |

So use 2 for level geometry that a `LightmapGI` bakes, 1 for props lit by `VoxelGI`, and 3 for
what moves. Bake in the editor and commit the result (`LightmapGI.light_data`,
`VoxelGI.data`). `LightmapGI` has no bake method, and the class reference keeps lightmap baking
to the editor. `VoxelGI` can be baked by a running game, says the class reference, but a headless
`VoxelGI.bake()` returns a `VoxelGIData` with no octree cells: a headless CI run makes neither.
`LightmapGI.quality` (`BAKE_QUALITY_LOW` to `BAKE_QUALITY_ULTRA`) trades bake time for noise.

## 4. Materials

A glTF import gives `StandardMaterial3D` for every material, textured or not
(`godot-3d-models` → `reference/import-settings.md` §5 for extracting them to `.tres`).

| Material | When | Maps |
|---|---|---|
| `StandardMaterial3D` | the default; separate maps | `albedo_texture`; `normal_enabled` + `normal_texture`; `roughness_texture` with `roughness_texture_channel`; `metallic_texture` with `metallic_texture_channel`; `ao_enabled` + `ao_texture`; `emission_enabled` + `emission_texture`, `emission_energy_multiplier` |
| `ORMMaterial3D` | one packed map from the asset side | `BaseMaterial3D.orm_texture`: occlusion in red, roughness in green, metallic in blue (the class reference); albedo and normal as above |
| `ShaderMaterial` | a look the standard material cannot make | `shader`, then `set_shader_parameter(name, value)` per uniform |

Settings that change cost or sorting: `transparency` (`TRANSPARENCY_ALPHA_SCISSOR` for fences,
leaves and cut-outs: drawn in the depth prepass and casts shadows; `TRANSPARENCY_ALPHA_HASH` for
hair; `TRANSPARENCY_ALPHA` only where it must blend, the slowest and with no shadow),
`shading_mode` `SHADING_MODE_UNSHADED` for signs and effects that ignore
light, `cull_mode` for single-sided cloth, and `texture_filter` for pixel-art textures.

### The toon shader

`resources/toon.gdshader` is a spatial shader with banded diffuse and a rim light, done in
`light()` so it follows every light the renderer gives the object. It passes the shader-language
check under all three renderers (`scripts/renderer_check.py`). Its uniforms:

| Uniform | Default | Effect |
|---|---|---|
| `albedo` | white | base colour, multiplied with the texture |
| `albedo_texture` | white when unset | base colour map |
| `bands` | 3 | light steps, 1 to 8 |
| `shadow_tint` | blue-grey | the colour of the darkest band |
| `rim_strength`, `rim_width` | 0.25, 0.3 | the edge light on lit sides |

```gdscript
var toon := ShaderMaterial.new()
toon.shader = preload("res://shaders/toon.gdshader")
toon.set_shader_parameter("bands", 4)
toon.set_shader_parameter("albedo_texture", preload("res://courier/courier_albedo.png"))
$Courier/Body.material_override = toon
```

It ignores roughness, metallic and normal maps and writes no specular; give it the albedo only.
A shader of your own goes through the same check before it ships:
`python3 scripts/renderer_check.py path/to/your.gdshader --renderer mobile`.
