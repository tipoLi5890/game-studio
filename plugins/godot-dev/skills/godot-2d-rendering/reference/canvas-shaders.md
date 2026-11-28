# canvas_item shaders

A `canvas_item` shader replaces how a 2D node is drawn: `fragment()` writes `COLOR`, `vertex()`
can move the corners, `light()` decides how each 2D light falls on it. It goes on a `ShaderMaterial` in the node's `CanvasItem.material`.

## What a headless run proves

The dummy renderer of a headless run compiles the shader language when the shader loads and
draws nothing:

| Case | What the load prints | What the script gets |
|---|---|---|
| an unknown name in the code | `SHADER ERROR: Unknown identifier in expression: 'amont'.` with the line, then `ERROR: Shader compilation failed.` | `load()` still returns a `Shader`, with an empty uniform list |
| a misspelt hint, `source_colour` | `SHADER ERROR: Expected valid type hint after ':'.` | the same |
| an unknown `render_mode` | `SHADER ERROR: Invalid render mode` | the same |
| an include that is not there | `SHADER ERROR: Tokenizer: Unknown character #35: '#'` at the include line | the same |
| a built-in sampler (`TEXTURE`) passed to a function of the shader | an `ERROR:` from the shader compiler, no `SHADER ERROR` | uniforms listed as normal |
| `shader_type spatial;` on a `Sprite2D`'s material | nothing | `Shader.get_mode()` is not `Shader.MODE_CANVAS_ITEM` |
| a correct shader, a relative or `res://` include, an `instance uniform` | nothing | its uniforms from `Shader.get_shader_uniform_list()`; instance uniforms not among them |

So `load() != null` is no check, and neither is the exit code: read what the load prints, and
the shader's mode. Not proved headless: the pixels, the GPU pipeline compile on each driver, and
what each renderer supports (`godot-rendering-3d` loads shaders under each renderer). Hint
names are American spellings of the engine (`source_color`), whatever the house style.

## Parameter names fail silently

None of these prints a message at any point:

- `ShaderMaterial.set_shader_parameter()` with a misspelt name stores the value under that name
  and `ShaderMaterial.get_shader_parameter()` reads it back.
- A `shader_parameter/flash_amont = 0.7` line in a scene loads and keeps the value.
- `CanvasItem.set_instance_shader_parameter()` with a misspelt name does the same.

The one name that complains: a `Tween.tween_property()` on `"shader_parameter/flash_amount"` of a
material that has never had `flash_amount` set is refused (`The tweened property ... does not
exist`, and the call returns null). Set the parameter once before the first tween.

`scripts/canvas_check.py shaders SHADER... --uses DIR` compiles the shaders and checks every
parameter name the scripts and scenes under `DIR` set against the uniforms that exist.

## Shared materials

A `ShaderMaterial` saved in a scene is one object shared by every instance of that scene
(two instances hold one material). Flash one courier and every courier flashes. Either:

| Way | When |
|---|---|
| `Resource.resource_local_to_scene` on the material (each instance gets its own) | each instance needs its own parameters |
| `instance uniform` in the shader and `CanvasItem.set_instance_shader_parameter()` per node | many nodes, one material, a per-node value |
| `Resource.duplicate()` in `_ready()` | a material assigned from code |

## The shipped shaders

`resources/outline.gdshader` draws `outline_color` on transparent texels next to opaque ones.

| Uniform | Default | Use |
|---|---|---|
| `outline_color` | near-black | the outline; its alpha fades it |
| `width` | 1 | in texels of the sprite's texture, so it stays one art pixel |
| `diagonals` | on | off leaves the corners open |
| `alpha_threshold` | 0.5 | from which alpha a texel counts as opaque |
| `strength` | 1 | tween it to show and hide a highlight |

The outline sits inside the sprite's rectangle: leave `width` transparent texels round the art,
and between the frames of a sheet, or it is cut at the frame's edge or picks up the next frame.

`resources/hit_flash.gdshader` blends towards `flash_color` by `flash_amount`, keeping alpha:

```gdscript
func flash(sprite: CanvasItem) -> void:
	var material: ShaderMaterial = sprite.material as ShaderMaterial
	material.set_shader_parameter("flash_amount", 0.0)
	create_tween().tween_property(material, "shader_parameter/flash_amount", 0.0, 0.12).from(1.0)
```

Both are compiled by `canvas_check.py --selftest`; how they look is not checked.

## Reading the screen

A shader that distorts what is behind it (heat haze over a vent, a water ripple) reads the screen
through a uniform: `uniform sampler2D screen : hint_screen_texture, filter_nearest;`, sampled at
`SCREEN_UV`. A `BackBufferCopy` node decides what that texture holds when several such shaders
stack (`BackBufferCopy.copy_mode`).
