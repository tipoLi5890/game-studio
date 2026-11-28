# Environment — background, ambient light, tonemap, glow, fog, ambient occlusion

> Part of the `godot-rendering-3d` skill. `templates/courier_environment.tres` is the starting
> point; that it loads, and which renderer warns about it, is checked headless
> (`scripts/renderer_check.py`). How any value looks is guidance: a headless run cannot check it;
> judge it in a windowed run.

## 1. Where it lives

One `Environment` resource per look, assigned to a `WorldEnvironment` node in the level (or to
`Camera3D.environment` for one camera). Keep it a `.tres` file, not a sub-resource inside a
scene, so levels share it and a diff shows a change. Post effects that are not environment
settings go in a `Compositor` (`WorldEnvironment.compositor`, `Camera3D.compositor`) with
`CompositorEffect` resources; those are scripted render passes, outside what the check loads
(guidance).

## 2. The settings, in the order they decide the frame

| Setting | Template value | What it is for |
|---|---|---|
| `background_mode` | 2, sky | Sky: a `Sky` with a `ProceduralSkyMaterial` (or a panorama). Clear colour or a flat colour for interiors |
| `ambient_light_source` | 3, sky | where unlit sides get their light: the sky, a colour, the background, or none |
| `reflected_light_source` | 2, sky | what glossy surfaces reflect when no probe covers them |
| `tonemap_mode` | 4, AgX | how HDR light becomes screen colour: Linear, Reinhardt, Filmic, ACES, AgX (`Environment.tonemap_mode`'s `TONE_MAPPER_*` constants) |
| `tonemap_exposure`, `tonemap_white` | 1.0, 1.0 | brightness before and the white point of the curve; the class reference asks for a white of 2.0 or lower on Mobile |
| `glow_enabled`, `glow_intensity`, `glow_bloom` | on, 0.4, 0.05 | bright pixels bleed; Compatibility uses a simpler glow and ignores most glow settings |
| `fog_enabled`, `fog_density`, `fog_light_color` | on, 0.002 | depth fog that separates the rooftop from the skyline; `volumetric_fog_enabled` is Forward+ only |
| `ssao_enabled` | on | contact shadow in corners; Forward+ and Compatibility, not Mobile (a `WARNING:` there) |
| `ssr_enabled`, `ssil_enabled`, `sdfgi_enabled` | off | Forward+ only; SDFGI is global illumination (`reference/lighting.md`) |
| `adjustment_enabled` | off | brightness, contrast, saturation, a colour correction ramp: the last grade |

The template, as a file:

```
[gd_resource type="Environment" load_steps=3 format=3]

[sub_resource type="ProceduralSkyMaterial" id="ProceduralSkyMaterial_rooftop"]
sky_top_color = Color(0.32, 0.5, 0.78, 1)
...
[resource]
background_mode = 2
sky = SubResource("Sky_rooftop")
ambient_light_source = 3
tonemap_mode = 4
glow_enabled = true
ssao_enabled = true
```

For a Mobile build, copy it and turn `ssao_enabled` off; `renderer_check.py --renderer mobile`
then passes.

## 3. A dark or flat scene, by cause

| Looks like | Check, in this order |
|---|---|
| Everything black but the sky | a light exists and is not culled; the material is not unshaded-black; `ambient_light_source` is not Disabled |
| Flat, no shape on the courier | one light from straight behind the camera; no ambient occlusion; ambient too strong against the sun (`ambient_light_energy`) |
| Washed out, grey highlights | `tonemap_mode` Linear with bright lights: try AgX or Filmic, then lower `tonemap_exposure` |
| Fine on the desktop, dark or different on a phone or the web | the renderer: the effect is dropped there (`reference/renderers.md`); run `renderer_check.py` for that renderer |
| Glowing edges everywhere | `glow_intensity` or `glow_bloom` too high, or emission on a material that should not have it |
| Distant geometry vanishes into grey | `fog_density` too high for the level's size; depth fog is per metre |

Every row is a windowed check: change one setting, capture a frame from the same camera, compare.
