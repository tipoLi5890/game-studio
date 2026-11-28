# Pixel art: import settings, filtering and scale

> Part of `godot-2d-sprites`. What the `.import` file can say, what it cannot, and where the
> rest lives.

## 1. Filtering is not an import setting

In this engine a texture's import settings decide how it is stored (compression, mipmaps); how
it is sampled is a property of whatever draws it:

| What | Where | Pixel art |
|---|---|---|
| Sampling (nearest or linear) | `CanvasItem.texture_filter` on the node (`1` nearest, `2` linear, ...); a node left at `0` inherits from its parent, up to the viewport's `Viewport.canvas_item_default_texture_filter`, which starts from the project setting | `texture_filter = 1` on the sprite, or the project setting below |
| The project-wide default | `rendering/textures/canvas_textures/default_texture_filter` in `project.godot` (`0` Nearest, `1` Linear, the default) | `0` |
| Compression | the `.import` file, `compress/mode` (`0` lossless) | `0` |
| Mipmaps | the `.import` file, `mipmaps/generate` | `false` |
| The switch to VRAM compression when the editor sees the texture used in 3D | the `.import` file, `detect_3d/compress_to` (default `1`) | `0` |

So a blurry pixel sprite is fixed in the project setting or on the node, never by re-importing.
The 2D import defaults are already lossless with no mipmaps: a pixel `.import` pins them (a
project can change its importer defaults) and turns the 3D detection off.

## 2. The .import file

`frames_to_spriteframes.py` writes this beside each texture of a pixel set that has no
`.import` yet (an existing one is never touched, a NOTE says so):

```
[remap]

importer="texture"
type="CompressedTexture2D"

[params]

compress/mode=0
mipmaps/generate=false
detect_3d/compress_to=0
```

`--import` reads a partial `.import` like this, keeps the values it gives, and fills in the
rest (`uid`, `path`, `[deps]`, every other `[params]` key at its default). A hand-written
`mipmaps/generate=true` survives the import and gives a texture with mipmaps, so the file is read,
not overwritten. Commit the `.import` files with the PNGs; Godot regenerates `.godot/imported/`
from them.

To check after an import, headless:

```gdscript
var tex := load("res://art/courier/courier.png") as Texture2D
print(tex.get_image().has_mipmaps())          # false for a pixel sheet
```

and read the `.import` text for the three keys (the selftest does both).

## 3. Scale and the art-pixel grid

A frames/1 pixel set carries `pixel.block_px` = F: each art pixel is F x F file pixels. Godot 2D
units are pixels, so:

- Draw art pixels at one world pixel: scale the character's root by `1 / F`.
- Keep the character's scale from section 4 of `reference/spriteframes.md` a multiple of
  `1 / F` so art pixels stay whole.
- Positions: whole art pixels look steadier than fractions. The project settings
  `rendering/2d/snap/snap_2d_transforms_to_pixel` and `rendering/2d/snap/snap_2d_vertices_to_pixel`
  round what is drawn.
- A low-resolution game renders at its art size and scales up: `display/window/stretch/mode` =
  `viewport` with `display/window/stretch/scale_mode` = `integer` gives whole-number scaling only.

The last two items change only what reaches the screen; their effect is not observable headless,
so check them in a windowed run.

## 4. Failure modes

| Symptom | Cause | Fix |
|---|---|---|
| Soft, blurred pixels | linear sampling: the project default is `1` (Linear) | `default_texture_filter=0`, or `texture_filter = 1` on the node |
| Shimmer or uneven pixel widths while moving | fractional positions or scale | whole art pixels, the snap settings, integer stretch |
| Colour bands, blocky noise in flat areas | a lossy or VRAM compression mode | `compress/mode=0`, `detect_3d/compress_to=0` |
| Edge pixels of a neighbouring cell show | linear filtering over a packed sheet | nearest filtering; padding between cells |
| The `.import` changes do nothing | the file is misnamed (it must be `<file>.png.import`), or the project was not imported since | re-run `--import`, then read the `.import` back |
