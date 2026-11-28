# Gameplay recipe — <game name>

<!-- One page, kept in the project beside the design notes. It records which constraints this
     game has, the numbers that follow from them, and which skill answers each need. Fill it top
     to bottom: each block follows from the one above. When a constraint changes, change it here
     first and re-pick every row it touches. Delete these comments as each block is filled. -->

## Perspective

<!-- From the brief, or from `python3 scripts/fingerprint.py . --indent 2` on an existing
     project (the `dimension`, `view` and `projection` verdicts, with their evidence). State
     constraints, not a genre name. -->

| | |
|---|---|
| Dimension | <!-- 2D · 3D --> |
| Projection | <!-- 2D: viewport size and Camera2D.zoom · 3D perspective: fov, distance, pitch · 3D orthographic: size --> |
| View | <!-- side · top-down · behind the character · through its eyes · overhead · fixed per room --> |
| Camera behaviour | <!-- follows in the physics tick, limits per room · orbits on a spring arm · fixed --> |
| Device and input | <!-- keyboard and mouse, gamepad, touch; one thumb or two --> |
| Window and stretch | <!-- viewport size, display/window/stretch/mode, aspect range --> |

## Movement model

| | |
|---|---|
| Model | <!-- free · lane · cell · a destination --> |
| Transform owner | <!-- CharacterBody2D or CharacterBody3D motor · a NavigationAgent feeding the motor · root motion · a RigidBody · the cell map. Exactly one. --> |
| Tick | <!-- physics/common/physics_ticks_per_second; physics interpolation on or off --> |
| 3D physics engine | <!-- GodotPhysics3D · Jolt Physics, written in project.godot, never left to DEFAULT --> |
| Level unit | <!-- tile 32 × 32 px · GridMap cell 2 m · kit module 4 m · lane 2 m × chunk 40 m --> |
| Facing | <!-- the last move direction · the aim · the body's yaw · fixed --> |
| Genre file used | <!-- reference/genre-2d-side.md, reference/genre-2d-topdown.md or reference/genre-3d.md, and the variant row --> |

## The numbers

<!-- Decide the visible numbers, derive the rest with the formulas in
     reference/level-metrics.md, and fill "In the game" from a journey's timeline (section 4
     there). Leave out rows the movement model has no use for. -->

| Number | Designed | In the game | Source |
|---|---|---|---|
| Body: width × height | | | the collision shape |
| Top speed · time to reach · time to stop | | | |
| Apex height · time to apex | | | |
| Rise gravity · take-off speed (derived) | | | `2h / t²` · `2h / t` |
| Fall gravity · max fall speed | | | |
| Coyote time · jump buffer | | | |
| Apex on the fixed step | | | `h ± v0·dt/2` by tick order; measured |
| Air time on level ground | | | measured, in ticks |
| Slope limit (floor_max_angle) · step height | | | |
| Lane: count × spacing · change time · forward speed | | | |
| Cell: size · step time · moves per turn | | | |

### Reach — what a level may contain

<!-- In level units. Main path: centre travel − body width. Widest: centre travel + body width
     (+ speed × coyote time). Between the two is a deliberate challenge only. -->

| Landing relative to take-off | Centre travel | Main path gap | Widest gap |
|---|---|---|---|
| | | | |

| Clearance | Minimum |
|---|---|
| Door or tunnel height | |
| Corridor width | |
| Landing platform length | |
| Ceiling over a full jump | |
| Hazard sight distance (lane): reaction time × speed | |

## Who answers each need

<!-- One row per need this game has. Remove rows that do not apply; keep one alternative where a
     cell offers two. -->

| Need | Answered by | Status |
|---|---|---|
| Project, renderer, settings | `godot-new-project` · `godot-rendering-3d` | |
| Actions, the reader gameplay polls, touch, rebinding | `godot-input` | |
| Player motor | <!-- 2D: `godot-2d-controller` · 3D: `godot-3d-controller` --> | |
| Bodies, layer table, areas, rays | `godot-physics` | |
| Camera rig | `godot-camera` | |
| Character art into the project | <!-- frames: `godot-2d-sprites` · layered rig: `godot-2d-rig` · 3D model: `godot-3d-models` · rigged humanoid: `godot-rigged-character` --> | |
| Animation states, blends, root motion | `godot-animation` | |
| Draw order, parallax, 2D lights | `godot-2d-rendering` | |
| Level geometry and level data | <!-- 2D: `godot-tilemap` · 3D: greybox from the metrics, then kit modules or a GridMap --> | |
| Pathing for sentries | <!-- navigation: `godot-3d-controller` · cells: AStarGrid2D, reference/genre-2d-topdown.md --> | |
| Boot, autoloads, scene changes, pause, saves, checkpoints, pools | `godot-scene-flow` | |
| HUD and menus · sound | `godot-ui` · `godot-audio` | |
| Frame and physics budget | `godot-profiling` | |
| Unit tests of rules and data | `godot-testing` | |
| Journeys and timelines | `godot-play-harness` | |
| The verdict on every change | `godot-verify` | |
| Export | `godot-export` | |

## The checks this recipe is held to

<!-- One line each, runnable, kept in the project for good. Each stage of the order of work ends
     on one of them. -->

| Check | How | Passes when |
|---|---|---|
| The project loads | `godot-verify` → `scripts/godot_verify.py` on the project | exit 0, `PASS` |
| Every action used is defined | `godot-input`'s lint over the project | exit 0 |
| No collision signal that cannot fire | `godot-physics`'s probe over each level scene | exit 0, no `FAIL` line |
| No camera update order that jitters | `godot-camera`'s lint over the project | exit 0 |
| The jump is the designed jump | a jump journey (`godot-play-harness` → `scripts/journey_run.py`), read as in reference/level-metrics.md section 4 | apex, air ticks and reach within the margin written above |
| Controls, character and camera journeys | `godot-play-harness` → `scripts/journey_run.py` | exit 0, violations 0 |

## Changes

<!-- When a constraint or a number changes after levels exist: the reason, what changed, and
     which checks were re-run over which levels. -->

| What changed | Why | Checks re-run |
|---|---|---|
| | | |
