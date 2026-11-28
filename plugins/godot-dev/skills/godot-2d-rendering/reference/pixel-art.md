# Pixel-perfect 2D

Pixel-perfect means every art pixel reaches the screen as the same whole number of screen
pixels, in every frame. It is decided by four project settings, the texture filter, and where
the camera and sprites sit. Settings can be read and checked; how the frame looks cannot be seen
headless, so the effects described here are the engine's documented behaviour, to confirm by eye.

## The settings

| Setting in `project.godot` | Pixel art | Default | What it does |
|---|---|---|---|
| `display/window/size/viewport_width`, `viewport_height` | the art's resolution: 320 x 180, 480 x 270, 640 x 360 | 1152 x 648 | the size the game is drawn at |
| `display/window/stretch/mode` | `viewport` | `disabled` | `viewport` draws at the base size and scales the finished image; `canvas_items` draws at window size |
| `display/window/stretch/scale_mode` | `integer` | `fractional` | scale by whole numbers only, with bars round what is left |
| `display/window/stretch/aspect` | `keep`, or `expand` | `keep` | `keep` adds bars; `expand` shows more of the world on wider screens |
| `rendering/textures/canvas_textures/default_texture_filter` | `0` (Nearest) | `1` (Linear) | no blur between art pixels |
| `rendering/2d/snap/snap_2d_transforms_to_pixel`, `snap_2d_vertices_to_pixel` | on with `canvas_items`; try with `viewport` | off | rounds what is drawn to whole pixels |
| `display/window/size/window_width_override`, `window_height_override` | a whole multiple of the base: 1280 x 720 for 320 x 180 | 0 (the base size) | the size the window opens at |

`scripts/canvas_check.py pixel-art PROJECT` reads these from `project.godot` and prints a FAIL line
with the line to paste for each miss; the selftest confirms every name and default in this
table against the engine.

## viewport or canvas_items

| | `viewport` | `canvas_items` |
|---|---|---|
| drawn at | the base size, then scaled up | the window size |
| a sprite between two art pixels | snaps to the low-resolution grid | can land on a fraction of an art pixel: turn both snap settings on |
| rotation and scaling of sprites | in whole art pixels, jagged | smooth, sub-art-pixel |
| text and UI | at art resolution, blocky | sharp at any size |
| cost | one small frame, scaled | a full-resolution frame |

Pick `viewport` for a game whose every element is pixel art; pick `canvas_items` when the UI
or text must stay sharp and the game accepts smooth rotation. Mixing both (a pixel-art world
with a sharp HUD) is a `SubViewport` holding the world at the base size, shown scaled inside a
`canvas_items` project; that set-up is not covered by the check.

## Textures

Filtering and the import settings of the sheets: `godot-2d-sprites` →
`reference/pixel-art-import.md`. The project default filter above covers every node left at
`CanvasItem.TEXTURE_FILTER_PARENT_NODE`; a node can set its own `CanvasItem.texture_filter`.

## Scale, camera and motion

- **Scale in whole numbers.** A sprite scaled by 1.5 draws some art pixels one screen pixel wide
  and some two. Keep node scales at whole numbers (or at `1 / block` for art drawn at a block
  size; `godot-2d-sprites`).
- **Camera zoom in whole numbers.** `Camera2D.zoom` of 2 is clean, 1.5 is not. Camera smoothing
  (`Camera2D.position_smoothing_enabled`) moves the view by fractions of a pixel, which with
  nearest filtering can shimmer; the snap settings, or a camera position rounded to whole
  pixels, keep it steady. Following, limits and smoothing: `godot-camera`.
- **Motion at speeds the grid allows.** At 60 Hz a courier at 50 px/s moves 0.83 px a tick, so on
  the art grid some ticks move a pixel and some do not: an uneven walk. Speeds of whole pixels
  per tick (60, 120 px/s) step evenly. The motor keeps its exact position; only the drawing
  rounds.
- **Switching at run time.** A settings menu can change `Window.content_scale_mode`,
  `Window.content_scale_size` and `Window.content_scale_stretch`
  (`Window.CONTENT_SCALE_STRETCH_INTEGER`) on the root window; they are the run-time faces of the
  stretch settings above.

## Fonts

A pixel font is drawn at whole multiples of its design size with antialiasing off; font import
and themes: `godot-ui`.
