# The top-down motor

`resources/topdown_motor_2d.gd` moves a courier seen from above: no gravity, no floor, eight
directions or a full analogue stick, acceleration towards the wanted velocity and friction back
to rest. Like the platformer motor it is the only writer of position, and gameplay or a test
sets one intent, `move_vector` (length 0..1).

## Floating, not grounded

`_ready()` sets `CharacterBody2D.motion_mode` to `MOTION_MODE_FLOATING`. In the default grounded
mode `move_and_slide()` sorts contacts into floor, wall and ceiling against `up_direction`, and
the floor settings act on them; seen from above there is no up, so leave grounded mode to
platformers. In floating mode every contact is a wall, and
`CharacterBody2D.wall_min_slide_angle` (15 degrees by default; the class reference says it only
applies in floating mode) is the shallowest angle at which the body still slides along a wall
instead of stopping. The probe's `td-wall` check runs the courier diagonally into a wall: it holds
at the wall and slides 583 px along it in 4 s.

## The wanted velocity

| Step | Code | Note |
|---|---|---|
| intent | `move_vector`, or `Input.get_vector()` of four actions with `deadzone` | the class reference says the vector is limited to length 1 with a circular deadzone; right and down held through the actions give 160 px/s at 45 degrees, not 226 |
| clamp | `move_vector.limit_length(1.0)` | a gameplay intent of (1, 1) is no faster on a diagonal; a motor without the clamp fails `td-diagonal` |
| eight-way | the angle snapped to 45 degree steps, the stick's length kept | off (`eight_way` false) for a twin-stick or a mouse-aimed courier |
| accelerate | `velocity.move_toward(target, accel * delta)` | defaults: 160 px/s reached in 6 ticks (0.1 s) |
| stop | `velocity.move_toward(Vector2.ZERO, friction * delta)` | stops in about `v^2 / 2f`: 5.8 px at 1800 px/s^2, 20 px at 600 |
| facing | the last non-zero direction, eight-way when snapping is on | for the sprite and for aiming; never the velocity, which is zero at rest |

Separate `accel` and `friction` are the two numbers that set the feel: a high friction stops
on the spot; a low one slides like ice. Tune them by the stopping distance the probe reports:

```bash
python3 scripts/motor_probe_2d.py --kind topdown --set friction=600
python3 scripts/motor_probe_2d.py --kind topdown --set eight_way=false
```

## Facing and the sprite

`facing` changes only when there is input, and emits `facing_changed`; `motion_state` is `idle`
or `walk` and emits `state_changed`. `resources/motor_sprite_bridge_2d.gd` with `directional` on
plays `walk_up`, `walk_down` or `walk_side` (flipped for left), falling back to `walk`. The
probe's `td-facing` check: an input of (-0.3, -1) faces straight up and plays `walk_up`; then
left faces (-1, 0) and plays `walk_side`, flipped. A sheet with separate left and right rows
names them in the `SpriteFrames` and turns `flip_for_left` off.

Which courier draws in front of which when they overlap is draw order, not movement: y-sort is
in `godot-2d-rendering`.

## What this motor is not

- **Cell movement** (one tile per press, turn-based): position belongs to the cell map, and the
  body only tweens between cells; the motor would be a second writer. Cells from tiles:
  `godot-tilemap`.
- **Click to move** in 2D: let a `NavigationAgent2D` set `move_vector` towards
  `NavigationAgent2D.get_next_path_position()`, so the motor stays the writer. The 3D form is in `godot-3d-controller`.
- **Knockback and dashes**: add them as a short override of `velocity` inside the motor, never
  as a second script moving the body.
