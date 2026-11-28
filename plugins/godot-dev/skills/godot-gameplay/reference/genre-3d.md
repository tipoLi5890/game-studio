# 3D

Third person, first person, lane runners, click-to-move and overhead views, fixed-camera rooms.

## The constraints

| Constraint | Values | In Godot |
|---|---|---|
| Dimension | 3D | `Node3D` scenes, `CharacterBody3D`, `Camera3D`, metres, y up |
| Projection | perspective · orthographic | `Camera3D.fov` (75 degrees, vertical with the default `keep_aspect`) · `Camera3D.projection` = `PROJECTION_ORTHOGONAL` with `Camera3D.size` in metres |
| View | behind the character · through its eyes · overhead · fixed per room · behind, on rails (lanes) | decides what "forward" means to the stick |
| Movement model | free · lane · a destination (click or AI) | |
| Transform owner | the motor (`CharacterBody3D` and `move_and_slide()`) · the motor fed by a `NavigationAgent3D` · root motion turned into velocity · a `RigidBody3D` for a ball or a vehicle | exactly one writes the position |
| Level unit | a kit module in metres · a `GridMap` cell (`GridMap.cell_size`, 2 m by default) · lane width × chunk length | |

## The variants

| Variant | Controller | Camera | Level unit |
|---|---|---|---|
| Third person | `godot-3d-controller` → `reference/third-person.md` (its motor, `resources/character_motor_3d.gd`); input turned by the camera's yaw | `godot-camera` → `resources/orbit_camera_3d.gd`: a pivot, a `SpringArm3D` that excludes the courier, a `Camera3D` | kit modules |
| First person | the same motor, look turning the body and pitching a head node (`godot-3d-controller` → `reference/third-person.md`) | a `Camera3D` under the head; the mouse captured (`godot-input` → `reference/actions.md`) | kit modules; doors and ceilings from eye height |
| Lane runner | `godot-3d-controller` | a fixed offset behind, no orbit | lane width × chunk length; hazards spaced by reaction time × speed |
| Click-to-move, overhead | `godot-3d-controller` → `reference/navigation.md` (its walker, `resources/click_to_move_3d.gd`) | high and fixed, perspective or orthographic; the click is a ray from the camera | the navigation mesh |
| Fixed camera rooms | the motor, input read against the room camera's basis | one `Camera3D` per room, `make_current()` on entry | rooms |

## Build it in this order

| Stage | Do | Skill | Done when |
|---|---|---|---|
| Project | renderer, physics engine and tick chosen and written down | `godot-new-project`; `godot-rendering-3d` → `reference/renderers.md`; engine: `godot-physics` | `godot-verify` passes on the empty project |
| Input | move, look, jump; mouse capture for first person; one reader | `godot-input` | its lint finds no undefined action |
| Player | numbers first (`reference/level-metrics.md`, in metres), then the motor on a greybox | `godot-3d-controller` → `templates/courier_3d.tscn` | its probe passes: lands, walk, slopes, steps, apex |
| Camera | the rig for the view; collision mask holding only walls and roofs | `godot-camera` → `reference/camera-3d.md` | its lint is clean; the arm shortens at a wall and never at the courier |
| Level | greybox from the metrics; collision layers named | `godot-physics` → `reference/layers.md` | a journey walks the route on boxes |
| Art | the model and its budget; a rigged courier; clips | `godot-3d-models` → `reference/budget-audit.md` · `godot-rigged-character` → `reference/retarget.md` · `godot-animation` | the audit passes; the motor's states drive the clips |
| Look | environment, lights, shadows | `godot-rendering-3d` | the frame reads at the target renderer |
| Flow | the GameState autoload, scene changes, saves | `godot-scene-flow` | a journey saves, reloads and resumes |
| Verify | every change | `godot-verify`, then `godot-play-harness` | PASS, and the journeys report no violation |

Character, camera and controls each pass one journey on untextured boxes before any art arrives:
a model hides a motor bug and a camera bug behind each other.

## What goes wrong in 3D

| Symptom | Cause | Where |
|---|---|---|
| Pushing forward walks into the ground or slows when the camera looks down | the camera's full basis used for input; take the yaw only | `godot-camera` → `reference/camera-3d.md` |
| The camera snaps to the courier's head | the spring arm hit the courier's own capsule | `godot-camera` → `reference/camera-3d.md` |
| Even motion looks uneven at a high refresh rate | a body moved per tick, a camera per frame, physics interpolation off | `godot-camera` → `reference/jitter.md` |
| A headless test gives different numbers each run | a run without `--fixed-fps`; two machines set to different 3D engines | `godot-physics` |
| No path on the first frame; a runtime bake that never appears | the navigation map not synced yet | `godot-3d-controller` → `reference/navigation.md` |
| Feet slide; the clip and the body disagree | two transform owners: root motion and the motor | `godot-animation` → `reference/root-motion.md` |
| A ramp the courier should climb acts as a wall | steeper than `floor_max_angle` (45 degrees) | `godot-3d-controller` |
| The model is huge, tiny or lying down | import scale and axes | `godot-3d-models` → `reference/import-settings.md` |

## Who answers each need

| Need | Skill |
|---|---|
| Motor, first person, lanes, click-to-move, grounding, steps | `godot-3d-controller` |
| Actions, mouse capture, sticks, touch, rebinding | `godot-input` |
| Orbit rig, spring arm, shake, jitter | `godot-camera` |
| Layers, areas, rays, tunnelling, the physics engine | `godot-physics` |
| glTF import and budget · a rigged humanoid and retargeting | `godot-3d-models` · `godot-rigged-character` |
| Animation trees, blend spaces, root motion | `godot-animation` |
| Renderer, environment, lights, materials | `godot-rendering-3d` |
| HUD, menus · positional sound | `godot-ui` · `godot-audio` |
| Saves, scene changes, pools | `godot-scene-flow` |
| Frame and physics time | `godot-profiling` |
| Journeys · the verdict | `godot-play-harness` · `godot-verify` |
