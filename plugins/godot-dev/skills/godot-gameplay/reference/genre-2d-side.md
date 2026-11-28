# 2D seen from the side

Platformers, exploration platformers with gated rooms, and auto-runners seen from the side.

## The constraints

| Constraint | Value | In Godot |
|---|---|---|
| Dimension | 2D | `Node2D` scenes, `CharacterBody2D`, `TileMapLayer`, `Camera2D` |
| Projection | orthographic | what fits on screen is the viewport size over `Camera2D.zoom` |
| View | side | up is −y; gravity pulls +y |
| Movement model | free, under gravity | a runner is the same motor with the run axis held at 1 |
| Transform owner | the courier's motor | a `CharacterBody2D` calling `move_and_slide()` in `_physics_process`; moving platforms are `AnimatableBody2D`, tumbling crates `RigidBody2D` |
| Level unit | the tile | `TileSet.tile_size` (16 × 16 unless set) |

## The variants

| Variant | What changes | Camera | Level |
|---|---|---|---|
| Platformer | the base case | follows in physics, limits from the level, look-ahead on the run axis | one route of tiles |
| Exploration with gated rooms | abilities open rooms; the map is revisited | limits per room, re-fitted on each room change | rooms as scenes or regions of one map; checkpoints in the save |
| Auto-runner | `move_axis` fixed at 1; jump, slide, maybe a lane change | fixed offset ahead of the courier, no smoothing on the run axis | chunks spawned ahead, freed behind; speed rises with distance |

## Build it in this order

| Stage | Do | Skill | Done when |
|---|---|---|---|
| Project | a project that imports clean; physics tick and pixel-art settings decided | `godot-new-project`; pixel art: `godot-2d-rendering` | `godot-verify` passes on the empty project |
| Input | actions `move_left`, `move_right`, `jump`, `down`; one reader in the physics tick | `godot-input` → `resources/input_reader.gd` | `godot-input`'s lint finds no undefined action |
| Player | numbers first (`reference/level-metrics.md`), then the platformer motor | `godot-2d-controller` → `reference/platformer.md` | its probe passes: lands, apex, coyote and buffer windows |
| Camera | follow in the physics tick, limits, look-ahead | `godot-camera` → `resources/follow_camera_2d.gd` | its lint reports no idle smoothing on a body |
| Level | tiles with a physics layer; layers named; gaps from the reach table | `godot-tilemap` → `reference/tileset.md`; `godot-physics` → `reference/layers.md` | a journey crosses the widest main-path gap |
| Art | frames to `SpriteFrames`, or a layered rig | `godot-2d-sprites` · `godot-2d-rig` | the motor's states drive the clips |
| Flow | the GameState autoload, checkpoints, respawn, pause | `godot-scene-flow` → `reference/autoloads.md`, `reference/saving.md` | a journey dies, respawns and reaches the gate |
| Verify | every change | `godot-verify`, then `godot-play-harness` | PASS, and the journeys report no violation |

## What goes wrong in this view

| Symptom | Cause | Where |
|---|---|---|
| A jump is missed, or fires twice at a high refresh rate | the press read in `_process` and applied in `_physics_process` | `godot-input` |
| The courier jitters while the camera follows | smoothing on a camera updated per frame, following a body moved per tick | `godot-camera` → `reference/jitter.md` |
| It falls faster than designed | the motor's own gravity and `get_gravity()` both applied | `reference/level-metrics.md` §1 |
| A gap the formulas allow cannot be crossed | the fixed step, a jump cut or a capped fall speed | `reference/level-metrics.md` §3 |
| Dropping through a one-way ledge, a platform that throws the courier off | one-way collision and `platform_on_leave` | `godot-2d-controller` → `reference/platformer.md` |
| A pickup never fires | the area's own mask, `monitoring` | `godot-physics` |

## Who answers each need

| Need | Skill |
|---|---|
| Motor: run, jump, coyote time, buffer, slopes, one-way and moving platforms | `godot-2d-controller` |
| Actions, gamepad, touch buttons, rebinding | `godot-input` |
| Camera follow, limits per room, shake | `godot-camera` |
| Bodies, layers, areas, tunnelling of fast projectiles | `godot-physics` |
| Tiles, terrains, levels from data | `godot-tilemap` |
| Sprites, pixel-art import · bones on a layered character | `godot-2d-sprites` · `godot-2d-rig` |
| Draw order, parallax, 2D lights, pixel-perfect scaling | `godot-2d-rendering` |
| State machines and clips | `godot-animation` |
| HUD, menus · sound | `godot-ui` · `godot-audio` |
| Boot, scene changes, saves, checkpoints, pools | `godot-scene-flow` |
| Journeys and timelines · the verdict on a change | `godot-play-harness` · `godot-verify` |
