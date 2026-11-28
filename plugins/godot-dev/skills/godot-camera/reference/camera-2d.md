# Camera2D: follow, smoothing, limits, zoom

## Child camera or follow script

| | `Camera2D` as a child of the player | `follow_camera_2d.gd` anywhere in the tree |
|---|---|---|
| Set-up | none: it follows its parent | `target_path` |
| Rotation | ignored by default (`ignore_rotation`) | ignored |
| Player freed, respawned, swapped | the camera goes with it | the camera stays; point it at the new target and `snap()` |
| Look-ahead | no | `look_ahead_time`, capped by `look_ahead_max` |
| Tick | set `process_callback = 0` yourself | physics, priority 10 (after the motors) |

A child camera is fine for a prototype. A game with respawns, cut-aways or two players wants the
script: the camera's life is not the player's.

## Smoothing

`position_smoothing_enabled` moves the centre toward the target each update at
`position_smoothing_speed` (per second, exponential: faster when far). It runs on the camera's
`process_callback` tick, which is why that tick must be the one the target moves on
(`reference/jitter.md`). `limit_smoothed` lets the smoothing ease into a limit instead of
stopping hard.

`reset_smoothing()` jumps to the target now. Call it after a teleport, after changing limits,
and on the first frame of a level; `follow_camera_2d.gd`'s `snap()` and `fit_limits()` do.

`get_target_position()` is the aim from the camera's last update. A script that moves the camera
in its own `_physics_process` (as `follow_camera_2d.gd` does) runs after the camera's internal
update in the same tick, so the aim read back lags one tick; `get_screen_center_position()` is
what the screen shows.

## Limits

`limit_left`, `limit_top`, `limit_right`, `limit_bottom` (pixels, global) clamp the **visible
rectangle**, so the centre stops half a screen inside them:

```
centre.x ≤ limit_right - visible_width / zoom.x / 2
centre.x ≥ limit_left  + visible_width / zoom.x / 2
```

`zoom` greater than 1 shows less of the world (zoom 2 halves the visible width), so the centre can
come closer to the limit. Keep each room's limits at least one screen wide and tall at the zoom in
use; the selftest covers no smaller rectangle.

`follow_camera_2d.gd` sets them from a rectangle (`fit_limits(Rect2)`) or from a tile layer's
used cells (`fit_limits_to_layer(layer)`: `TileMapLayer.get_used_rect` times the tile size, in
global pixels, so a layer placed at (64, 0) with cells from (0, 0) to (9, 4) of 32-pixel tiles
gives 64, 0, 384, 160).

**Headless tests:** the headless viewport is not the project's window size (it is 64 × 64,
whatever `display/window/size/*` says). Compute the expected centre from
`get_viewport_rect().size` at the moment of the check.

## Drag margins and anchor

`drag_horizontal_enabled` / `drag_vertical_enabled` with `drag_left_margin` ... `drag_bottom_margin`
(fractions of half the screen) let the target move inside a box before the camera follows, which
suits a platformer's vertical axis: the view does not bob on every jump. `anchor_mode`
`ANCHOR_MODE_DRAG_CENTER` (the default) puts the position at the screen centre;
`ANCHOR_MODE_FIXED_TOP_LEFT` puts it at the top-left corner. The selftest does not cover drag
margins.

## Which camera is current

One `Camera2D` per viewport draws: the current one (`make_current()`, `is_current()`,
`Viewport.get_camera_2d`). `enabled` false takes a camera out of the running. A split screen is
one `SubViewport` per player, each with its own camera (`godot-ui` lays out the viewports).

## Pixel art

Snapping the camera and the sprites to whole pixels, integer zoom and stretch modes belong to the
look of the frame: `godot-2d-rendering`.
