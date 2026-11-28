# Draw order

What is in front is decided in four steps, from the class reference. Each "wrong layer" bug is
one of them; find which before changing numbers.

| Step | Decided by | Rule |
|---|---|---|
| 1 | `CanvasLayer.layer` | Lower values draw behind higher ones; the scene itself is layer 0, so -1 is behind it and 1 in front, whatever the `z_index` of the nodes inside. Two layers with the same index: which one is in front is not deterministic. |
| 2 | `CanvasItem.z_index` | Within a layer, a higher final Z is in front. With `CanvasItem.z_as_relative` (on by default) the final Z is the node's plus its parent's. |
| 3 | `CanvasItem.y_sort_enabled` | On a parent: it and its children with a higher Y are drawn in front. Only nodes on the same Z sort against each other. |
| 4 | tree order | Children draw over their parent and later siblings over earlier ones; `CanvasItem.show_behind_parent` puts a child behind its parent. |

`z_index` must lie between `RenderingServer.CANVAS_ITEM_Z_MIN` and
`RenderingServer.CANVAS_ITEM_Z_MAX`. A value one past the maximum prints `ERROR: Tried
to set Z index to an invalid value` and the node keeps its old Z.

Headless runs cannot show what is in front: the dummy renderer draws nothing. The steps above
are the engine's documented rule; check the result by eye in a windowed run
(`godot-play-harness`).

## What to set

| Want | Set |
|---|---|
| The HUD over everything, not moving with the camera | a `CanvasLayer` at layer 1 or more (`godot-ui`) |
| A sky behind the world | a `CanvasLayer` at -1, or a `Parallax2D` (below) |
| The courier behind a chimney's top and in front of its base, seen from above | y-sort (below) |
| A hit spark over the courier wherever it sits in the tree | `z_index` on the spark; `z_as_relative` off for an absolute value |
| The courier's drop shadow under the courier | `show_behind_parent` on the shadow, or `z_index` -1 |
| One node over a y-sorted crowd | a higher `z_index`: y-sort never moves a node across Z |

Each `CanvasLayer` gets its own index, written down with what it holds (-10 sky, -1 far
buildings, 1 HUD, 10 pause menu): two layers on one index swap at random.

## Y-sort for a top-down street

```
Street            Node2D, y_sort_enabled
├─ Ground         TileMapLayer, z_index -1: the flat floor, never sorted with anyone
├─ Props          TileMapLayer, y_sort_enabled: chimneys and crates sort per tile
├─ Courier        CharacterBody2D, origin at the feet
└─ Parcels        Node2D, y_sort_enabled: each parcel sorts with the courier
```

- **The origin is the sort key.** A node sorts by its own Y, so the origin must be where it
  touches the ground. A sprite centred on the origin sorts by its middle and the courier slips
  behind a crate it stands in front of. Move the art, not the node: `Sprite2D.offset`, or the
  offset `godot-2d-sprites` writes for a frame set (the feet on the node's position).
- **Tiles have their own key.** `TileData.y_sort_origin` is the point of each tile used for
  sorting and `TileMapLayer.y_sort_origin` is added to every tile's; a tall chimney tile's key
  belongs at its base. On a y-sorted layer the rendering quadrants are replaced by grouping by
  Y (class reference); `TileMapLayer.x_draw_order_reversed` flips the order along X.
- **A y-sorted child's children travel with it.** With y-sort on the parent and off on a child,
  the child is sorted and its own children draw with it at its Y: the courier's parcel, hat and
  shadow stay together.
- **Flat things leave the sort.** The floor, puddles and road markings go on a lower Z, or they
  pop over the courier's feet as it walks down past them.

Tile levels and their layers: `godot-tilemap` → `reference/levels-from-data.md`.

## Backgrounds: CanvasLayer and Parallax2D

With a `Camera2D` moved 200 px to the right:

| Node | Moves on screen by |
|---|---|
| a node in the world | -200 px |
| a node in a `CanvasLayer` | 0 |
| a node in a `Parallax2D` with `Parallax2D.scroll_scale` (0.5, 1) | -100 px |

- **`CanvasLayer` ignores the camera** unless `CanvasLayer.follow_viewport_enabled` is on; it is
  for things fixed to the screen.
- **`Parallax2D` moves with the camera, scaled.** 1 moves with the world, below 1 slower (further
  away), 0 not at all, above 1 faster (closer). It sets its own position from the camera: the
  class reference says a position set after it enters the tree is overridden unless
  `Parallax2D.ignore_camera_scroll` is on. Shift its art with `Parallax2D.scroll_offset`, which
  is not overridden.
- **Where it lines up.** Its offset is `(1 - scroll_scale)` times the screen's top-left
  corner in world space, so a far layer lines up with the world while that corner is at the
  origin. Place far art for the level's start, or set `scroll_offset`.
- **Endless strips.** `Parallax2D.repeat_size` repeats the children's textures every that many
  pixels and loops the offset; `Parallax2D.repeat_times` adds copies when the camera zooms out;
  `Parallax2D.autoscroll` drifts clouds in pixels per second. How the repeat looks is not
  checked headless.
- **One node per depth.** Each depth is its own `Parallax2D`; the two-node `ParallaxBackground`
  with `ParallaxLayer` children also exists, and this skill does not use it.
- **Inside a `CanvasLayer`**, keep `Parallax2D.follow_viewport` equal to the layer's
  `follow_viewport_enabled` (class reference).

`scripts/canvas_check.py --selftest` checks the three rows of the table.
