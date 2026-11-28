# Renderers — Forward+, Mobile, Compatibility, and what each one drops

> Part of the `godot-rendering-3d` skill. The project setting, the flag and the warnings below are
> what a headless run reports; what each renderer draws is from the engine's class reference and
> is guidance (headless renders nothing).

## 1. Choosing it

`rendering/renderer/rendering_method` in `project.godot`, one of `forward_plus` (the default),
`mobile`, `gl_compatibility`, with per-platform overrides that default to the cheaper renderers:

```
[rendering]

renderer/rendering_method="forward_plus"
renderer/rendering_method.mobile="mobile"
renderer/rendering_method.web="gl_compatibility"
```

A headless run reports the method it is configured with: `RenderingServer.get_current_rendering_method()`
returns `mobile` in a project set to it. `--rendering-method gl_compatibility` overrides the
setting for one run (the setting still reads `mobile`, the current method `gl_compatibility`).

| Renderer | Pick it when | Main limits (class reference) |
|---|---|---|
| `forward_plus` | desktop and console, the full feature set: SDFGI, VoxelGI, SSR, SSIL, volumetric fog | the heaviest; SDFGI is not suited to integrated graphics |
| `mobile` | phones and tablets, low-end desktop GPUs | no SSAO, SSR, SSIL, SDFGI, VoxelGI or volumetric fog; 8 omni, 8 spot lights, 8 decals and 8 reflection probes per mesh; glow has less range; auto-exposure is Forward+ only |
| `gl_compatibility` | the web, the oldest GPUs | no SSR, SSIL, SDFGI, VoxelGI, volumetric fog, decals, depth of field or light projectors; a simpler glow (most glow settings ignored); 2 reflection probes per mesh; LightmapGI cannot be baked from it |

Pick it **before** the look is built: an Environment tuned on Forward+ loses its SSR and fog on
the other two, and the scene reads differently.

## 2. What a headless run can tell you

The dummy renderer of a headless run still does two useful things:

- **It warns when an Environment enables what the renderer lacks.** One Environment per effect,
  put on a WorldEnvironment, under each method:

  | Effect on | Mobile | Compatibility |
  |---|---|---|
  | `ssao_enabled` | `WARNING: Screen-space ambient occlusion (SSAO) is only available when using the Forward+ or Compatibility renderers.` | — |
  | `ssil_enabled` | `WARNING: Screen-space indirect lighting (SSIL) is only available when using the Forward+ renderer.` | the same |
  | `ssr_enabled` | `WARNING: Screen-space reflections (SSR) are only available when using the Forward+ renderer.` | the same |
  | `sdfgi_enabled` | `WARNING: SDFGI is only available when using the Forward+ renderer.` | the same |
  | `volumetric_fog_enabled` | `WARNING: Volumetric fog is only available when using the Forward+ renderer.` | the same |
  | `glow_enabled`, `fog_enabled`, `adjustment_enabled` | — | — |

  Forward+ prints nothing for any of them. Adding a VoxelGI, LightmapGI, ReflectionProbe,
  FogVolume or Decal node prints nothing under any renderer: their limits do not warn.

- **It compiles the shader language.** A spatial shader with a type error prints
  `SHADER ERROR: ...` and a listing with the bad line marked `E  21->` on stdout, under every
  renderer. GPU back-end compilation (Metal, Vulkan, OpenGL pipelines) is not done headless.

`scripts/renderer_check.py` runs both checks for a list of files under the renderers you target:

```bash
python3 scripts/renderer_check.py templates/courier_environment.tres resources/toon.gdshader \
    --renderer forward_plus --renderer mobile
```

The courier environment passes on Forward+ and fails on Mobile (its SSAO); the toon shader passes
on all three. Exit 0 clean, 2 a warning or error under some renderer, 3 nothing verified, 1 usage.

## 3. Seeing the frame

A frame needs a window: a run without `--headless`, with `--resolution 64x48 --position 0,0
--quit-after N`, captures `get_viewport().get_texture().get_image()` on a desktop session, and
`--rendering-driver opengl3` on such a run gives the Compatibility renderer. That is a desktop
check, not a CI one (`godot-verify` → `reference/traps.md`). Judge colour, contrast and banding
there, on each renderer you ship.
