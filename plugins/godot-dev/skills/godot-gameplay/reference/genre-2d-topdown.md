# 2D seen from above

Action-adventures and RPGs seen from above, twin-stick shooters, and games that step one cell at
a time (tile puzzles, tactics boards).

## The constraints

| Constraint | Free movement | Cell movement |
|---|---|---|
| Dimension | 2D | 2D |
| Projection | orthographic | orthographic |
| View | top-down: no gravity; what is lower on screen is nearer and drawn in front | the same, or a fixed board |
| Movement model | free, eight directions or analogue | cell: one cell per step or per turn |
| Transform owner | a `CharacterBody2D` with `motion_mode` = `MOTION_MODE_FLOATING`, calling `move_and_slide()` | the cell map: gameplay changes a cell, a `Tween` only presents the move |
| Level unit | the tile (`TileSet.tile_size`) | the cell, which is the tile |
| Pathing for sentries | `NavigationAgent2D` over a `NavigationRegion2D` or a `TileMapLayer` navigation layer | a search over cells (below) |

## Build it in this order

| Stage | Do | Skill | Done when |
|---|---|---|---|
| Project | a project that imports clean; pixel-art settings if the art is pixel art | `godot-new-project` · `godot-2d-rendering` | `godot-verify` passes on the empty project |
| Input | four move actions read with `Input.get_vector()`; aim from the right stick or the mouse | `godot-input` → `reference/actions.md` | its lint finds no undefined action |
| Player | the top-down motor, or the cell mover below | `godot-2d-controller` → `reference/topdown.md` | its probe passes: diagonal speed, stop distance, facing |
| Camera | follow in the physics tick, limits from the map | `godot-camera` → `reference/camera-2d.md` | its lint reports no idle smoothing on a body |
| Level | tiles with physics and navigation layers; draw order by y | `godot-tilemap` → `reference/tileset.md`; `godot-2d-rendering` | a journey walks the depot to the gate |
| Sentries | perception areas on their own layer; patrol and chase over navigation | `godot-physics` → `reference/layers.md`; agents: `godot-3d-controller` → `reference/navigation.md` (the 2D agent has the same calls) | a journey is seen, then escapes |
| Flow | the GameState autoload, room changes, saves | `godot-scene-flow` | a journey saves, reloads and finds the parcels where they were |
| Verify | every change | `godot-verify`, then `godot-play-harness` | PASS, and the journeys report no violation |

## Free movement: what goes wrong

| Symptom | Cause | Where |
|---|---|---|
| Faster on a diagonal | a vector built from two axes and never limited; `Input.get_vector()` limits it to length 1 | `godot-2d-controller` → `reference/topdown.md` |
| Walls act as floors or ceilings; the floor settings change how it slides | the body left in the grounded motion mode, which sorts contacts against `up_direction` | `godot-2d-controller` → `reference/topdown.md` |
| Facing snaps back when the stick is released | facing taken from the velocity, which is zero at rest | `godot-2d-controller` → `reference/topdown.md` |
| Drift from a stick at rest; a slow walk that will not start | the action deadzone | `godot-input` → `reference/actions.md` |
| The courier walks behind a crate it stands in front of | y-sort off on the parent, or the sprite's origin not at its feet | `godot-2d-rendering` |
| A sentry sees through walls | an area alone cannot tell; add a ray to the courier on the wall's layer | `godot-physics` → `reference/queries.md` |
| A sentry has no path on the first frame | in 3D, a map queried before its first sync; check the 2D agent the same way | `godot-3d-controller` → `reference/navigation.md` |

## Cell movement in a few lines

No skill owns board rules; the pattern is short. The cell is the truth, the tween is the picture,
and a step is refused while one is running:

```gdscript
extends Node2D

@export var floor_layer: TileMapLayer      # a sibling with the same transform
@export var step_time := 0.12

var cell := Vector2i.ZERO
var _busy := false

func try_step(dir: Vector2i) -> bool:
	var next := cell + dir
	if _busy or floor_layer.get_cell_source_id(next) == -1:
		return false
	cell = next
	_busy = true
	var tween := create_tween()
	tween.tween_property(self, "position", floor_layer.map_to_local(cell), step_time)
	tween.finished.connect(func() -> void: _busy = false)
	return true
```

Headless, on a three-cell row of 32 px tiles: a step into an empty cell returns false, a step
right returns true and ends on `map_to_local(Vector2i(1, 0))`, a second press during the tween
is refused, and a step off the last cell is refused.

- `cell + dir` is a square board's neighbour. On isometric and hexagonal boards
  (`TileSet.tile_shape`) take neighbours from `TileMapLayer.get_surrounding_cells()`: headless,
  cell (2, 2) has 4 neighbours on a square board, 4 on an isometric one that does not include
  (3, 2), and 6 on a hexagonal one. `AStarGrid2D` (below) covers square and, through
  `cell_shape`, isometric layouts; for hexagons, an `AStar2D` joined along those neighbours (as
  guidance).
- `local_to_map()` turns a click or a body position into a cell (`to_local()` first for a global
  position); `map_to_local()` gives the cell's centre.
- Occupancy (who stands where) is a `Dictionary` keyed by `Vector2i`, written by gameplay and read
  by every rule. The tile map holds terrain only.
- Pathing over cells: `AStarGrid2D`. Set `region` to the map's cells, call `update()`, then
  `set_point_solid()` for each blocked cell; `get_id_path(from, to)` returns the cells. Headless,
  around a two-cell wall on a 5 × 3 board it goes round the open end; fully blocked it returns an
  empty array (with `allow_partial_path` true, the cells up to the nearest reachable one). Set
  `diagonal_mode` to `DIAGONAL_MODE_NEVER` for four-way boards: under the default,
  `DIAGONAL_MODE_ALWAYS`, the same path steps diagonally past the wall's corner. `get_point_path()` returns cell corners (with `offset`
  left at zero), not centres: walk the ids and use `map_to_local()`.
- A turn-based game asserts on cells in its journeys, never on pixels.

## Who answers each need

| Need | Skill |
|---|---|
| Floating motor: eight directions, friction, wall slides, facing | `godot-2d-controller` |
| Actions, sticks, mouse aim, touch stick, rebinding | `godot-input` |
| Camera follow, limits, shake | `godot-camera` |
| Hit boxes, vision areas, rays, layers | `godot-physics` |
| Tiles, terrains, navigation layers, levels from data | `godot-tilemap` |
| Y-sort, draw order, 2D lights | `godot-2d-rendering` |
| Sprites in eight directions · rigs | `godot-2d-sprites` · `godot-2d-rig` |
| HUD, inventory, menus · sound | `godot-ui` · `godot-audio` |
| Saves, rooms, pools | `godot-scene-flow` |
| Journeys · the verdict | `godot-play-harness` · `godot-verify` |
