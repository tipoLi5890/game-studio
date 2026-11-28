# 2D lights and shadows

Lights add to what the canvas draws; shadows come from occluders. None of it can be seen in a
headless run, so this page is the engine's documented model plus the values a new node starts
with. Judge the look in a windowed run.

## The pieces

| Node or resource | Does | Starts as |
|---|---|---|
| `PointLight2D` | a light at a point; its shape is `PointLight2D.texture`, scaled by `PointLight2D.texture_scale` | no texture, so give it one |
| `DirectionalLight2D` | parallel rays along its node's +Y (down when unrotated); position ignored | |
| `LightOccluder2D` | casts shadows from its `LightOccluder2D.occluder`, an `OccluderPolygon2D` | no polygon |
| `CanvasModulate` | tints the whole canvas: the dark of a night scene that lights then lift | |
| `CanvasTexture` | a sprite texture with `CanvasTexture.normal_texture` for lit relief | |

A lamp's texture can be made without art: a `GradientTexture2D` with `GradientTexture2D.fill`
set to `GradientTexture2D.FILL_RADIAL`, white at the centre fading to transparent.

## Who is lit, who casts

| Pair | Must share a bit | Starts as |
|---|---|---|
| lit by the light | the item's `CanvasItem.light_mask` and the light's `Light2D.range_item_cull_mask` | 1 and 1 |
| casts a shadow from the light | the occluder's `LightOccluder2D.occluder_light_mask` and the light's `Light2D.shadow_item_cull_mask` | 1 and 1 |
| on a lit canvas layer | the item's `CanvasLayer` index within `Light2D.range_layer_min` .. `Light2D.range_layer_max` | 0 .. 0 |
| at a lit Z | the item's final Z within `Light2D.range_z_min` .. `Light2D.range_z_max` | -1024 .. 1024 |

- **`DirectionalLight2D` ignores `range_item_cull_mask`** and lights every item (class
  reference); only its shadow mask selects.
- **The layer range starts at 0 .. 0**, so a light in the world reaches layer 0 only: a HUD on
  `CanvasLayer` 1 stays unlit, and so does a background on -1 unless the range is widened.
- **Shadows are off on a new light** (`Light2D.shadow_enabled`). Then pick
  `Light2D.shadow_filter` (`Light2D.SHADOW_FILTER_PCF5` softens the edge) and
  `Light2D.shadow_color`. The project setting `rendering/2d/shadow_atlas/size` (2048 by default)
  sizes the atlas the 2D shadows are drawn into.

## A night rooftop

1. `CanvasModulate` with a dark blue `CanvasModulate.color`: the scene goes dark.
2. A `PointLight2D` at each street lamp, a radial gradient texture, `Light2D.energy` and
   `Light2D.color` to taste, `shadow_enabled` on.
3. Occluders on the chimneys: on a tile level, an occlusion layer on the `TileSet`
   (`godot-tilemap` → `reference/tileset.md`); elsewhere a `LightOccluder2D` per prop.
4. The courier with a normal map: its texture a `CanvasTexture`; `PointLight2D.height` sets how
   steeply the lamp's light falls on it.
5. The HUD on `CanvasLayer` 1, outside the lamps' layer range.

Something that must never be lit (a glowing sign, a pickup marker): a `CanvasItemMaterial` with
`CanvasItemMaterial.light_mode` set to `CanvasItemMaterial.LIGHT_MODE_UNSHADED`, or
`render_mode unshaded;` in its shader. `CanvasItemMaterial.LIGHT_MODE_LIGHT_ONLY` draws a node
only where light falls on it.

## When the light does nothing

A checklist:

- The `PointLight2D` has no texture.
- `light_mask` and `range_item_cull_mask` share no bit; or the item is on another canvas layer.
- No shadow: `shadow_enabled` is off, the occluder has no polygon, or the occluder mask and the
  light's shadow mask share no bit.
- The item's material is unshaded (`LIGHT_MODE_UNSHADED`, or `render_mode unshaded;`).

`scripts/canvas_check.py --selftest` checks the defaults in the tables above.
