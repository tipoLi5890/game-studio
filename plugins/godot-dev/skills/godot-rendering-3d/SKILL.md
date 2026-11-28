---
name: godot-rendering-3d
description: >-
  Godot 3D look: renderer choice, Environment and post effects, lights, shadows and GI, materials
  and spatial shaders; a dark or flat scene.
---

# godot-rendering-3d — the 3D frame

The renderer fixes what the frame can have; the `Environment` and the lights decide what it does
have. Pick the renderer first, keep the look in files (`.tres`, `.gdshader`) a diff can show, and
check those files headless under every renderer the game ships on. Whether the frame looks right
is a person's judgement on a windowed run.

## Load what the situation needs

| The situation | Read |
|---|---|
| Which renderer; the project setting and its per-platform overrides | `reference/renderers.md` §1 |
| What a headless run can check about the look, and what it cannot | `reference/renderers.md` §2 |
| Fine on the desktop, different or dark on a phone or the web | `reference/renderers.md` §1–2, then `scripts/renderer_check.py` |
| Capturing a frame to judge colour and contrast | `reference/renderers.md` §3 |
| Sky, ambient light, tonemap, glow, fog, SSAO: the Environment | `reference/environment.md` §1–2, `templates/courier_environment.tres` |
| The scene is black, flat, washed out or lost in fog | `reference/environment.md` §3 |
| Placing the sun and local lights; light limits per mesh | `reference/lighting.md` §1 |
| Shadows blurry, striped, detached or popping | `reference/lighting.md` §2 |
| Global illumination: lightmaps, VoxelGI, SDFGI, reflection probes | `reference/lighting.md` §3 |
| Which meshes take baked light; second UV set for lightmaps | `reference/lighting.md` §3 (the import option `meshes/light_baking`) |
| `StandardMaterial3D`, `ORMMaterial3D` or a `ShaderMaterial`; transparency modes | `reference/lighting.md` §4 |
| A cel look for the courier: banded light and a rim | `reference/lighting.md` §4, `resources/toon.gdshader` |
| A shader of your own fails to compile, or only on one renderer | `reference/renderers.md` §2, `scripts/renderer_check.py` |
| Scripted post passes (`Compositor`, `CompositorEffect`) | `reference/environment.md` §1 (guidance) |

## Four facts a headless run shows

1. **The renderer is a project setting**: `rendering/renderer/rendering_method`, with `.mobile`
   and `.web` overrides; `--rendering-method` overrides it for one run, and
   `RenderingServer.get_current_rendering_method()` reports what the run uses.
2. **An Environment effect the renderer lacks prints a `WARNING:`** when the Environment goes on
   a `WorldEnvironment`: SSAO on Mobile; SSIL, SSR, SDFGI and volumetric fog off Forward+. Nodes
   the renderer lacks (`VoxelGI`, `Decal`, `FogVolume`) print nothing.
3. **The shader language is compiled headless**: a type error is a `SHADER ERROR:` with the bad
   line marked, under every renderer. GPU pipeline compilation is not.
4. **A headless run bakes no light**: `LightmapGI` has no bake method (the class reference keeps
   lightmap baking to the editor), and a headless `VoxelGI.bake()` gives data with no cells. Bake
   in the editor and commit the data; CI checks it, it does not make it.

## Check the look files

```bash
python3 scripts/renderer_check.py templates/courier_environment.tres resources/toon.gdshader \
    --renderer forward_plus --renderer mobile --json-out renderer_check.json
```

Each renderer gets a temp project set to it; each file is loaded and put to use (an Environment on
a `WorldEnvironment`, a shader or material on a mesh), and every error and warning is collected
per file. The output is a count of clean files per renderer, one `FAIL <renderer>: <file>: <line>`
per collected line, then `renderer_check: PASS|FAIL`. The
courier environment passes on Forward+ and fails on Mobile, for its SSAO; the toon shader passes
on all three. Exit 0 clean, 2 an error or warning under some renderer, 3 nothing verified (no
Godot, no sentinel, a timeout, a missing file), 1 usage. `--renderer` repeats; the default is all
three. Godot comes from `--godot` or `$GODOT_BIN`.

## The starting files

- `templates/courier_environment.tres`: daylight over the rooftop route; a procedural sky for
  background, ambient and reflections, AgX tonemapping, a little glow, thin depth fog, SSAO.
  Copy it per level; for a Mobile build turn `ssao_enabled` off.
- `resources/toon.gdshader`: a spatial shader with banded diffuse and a rim, done in `light()` so
  it follows every light. Uniforms `albedo`, `albedo_texture`, `bands`, `shadow_tint`,
  `rim_strength`, `rim_width`; it ignores roughness, metallic and normal maps.

## Discipline

- **Renderer before look.** An Environment tuned on Forward+ loses SSR, SSIL, SDFGI and
  volumetric fog elsewhere; decide the targets, then tune on the weakest.
- **One Environment file per look**, assigned to a `WorldEnvironment`; no sub-resource copies in
  each level.
- **One shadowed sun**, ambient from the sky, local lights for the story with
  `distance_fade_enabled` where there are many.
- **GI chosen by level**: lightmaps for static levels and low-end targets, `VoxelGI` or SDFGI only
  on Forward+; set `meshes/light_baking` on the import to match.
- **Every look file through `renderer_check.py`** for each shipped renderer, in CI.
- **One change, one frame.** Judge a setting by a capture from a fixed camera before and after,
  on a windowed run, on each renderer.

## Scope — what this skill does NOT do

| Not here | Go to |
|---|---|
| The 2D look: canvas items, 2D lights, CanvasItem shaders | `godot-2d-rendering` |
| Importing models, their materials and LODs, the triangle and texture audit | `godot-3d-models` |
| What the frame costs: frame time, draw calls, GPU time | `godot-profiling` |
| Camera placement, framing, field of view | `godot-camera` |
| Running Godot headless or windowed, marker lines, CI | `godot-verify` · `godot-cli` |
| Painting or baking textures for a mesh | `mesh-texture-paint` |
