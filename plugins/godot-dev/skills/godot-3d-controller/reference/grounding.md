# Grounding: floors, slopes, steps and the physics engine

What keeps the courier on the roof in 3D is the engine's floor logic in `move_and_slide()` plus
three settings on the `CharacterBody3D`; climbing a kerb is the motor's own job. Each number
below is what `scripts/motor_probe_3d.py` reports for the shipped
`resources/character_motor_3d.gd` (capsule 0.3 m by 1.8 m, origin at the feet).

## The floor settings

| Setting | Default | What it decides |
|---|---|---|
| `CharacterBody3D.floor_max_angle` | 45 degrees | steeper is a wall |
| `CharacterBody3D.floor_snap_length` | 0.1 m | how far down the body is pulled to stay on the floor between ticks |
| `CharacterBody3D.floor_stop_on_slope` | on | no creep downhill at rest |
| `CharacterBody3D.floor_constant_speed` | off | on: the same ground speed up and down a slope |
| `CharacterBody3D.floor_block_on_wall` | on | sliding into a wall does not climb it |
| `CharacterBody3D.up_direction` | (0, 1, 0) | the motor's jump, gravity and "flat" all follow it |
| `CharacterBody3D.safe_margin` | 0.001 m | the gap kept from surfaces; the courier rests 0.3 to 0.7 mm above the roof |

With the defaults, under either physics engine, the courier walks a 30 degree ramp (5.5 to 5.8 m
of height in 3 s) and a 40 degree one; 55 and 60 degree ramps stop it dead, no height gained.
`floor_max_angle` 20 degrees turns the 30 degree ramp into a wall (the selftest's sabotage
case). Set the angle from the steepest ramp in the levels and probe both sides of it:

```bash
python3 scripts/motor_probe_3d.py --climb slope:40 --block slope:50
```

The motor adds gravity only off the floor, the same rule as the 2D motor, so nothing builds up
in `velocity` while it stands on a slope.

## Steps: the engine does not climb them

`move_and_slide()` treats the face of a 0.25 m step as a wall: with step climbing off
(`step_height` 0) the courier stands against it and never rises, and the five-step stair stops
it at the first riser. The motor climbs after the move:

1. the move ends on the floor, against a wall, with movement wanted;
2. a ray down just past the body's front (`step_reach`; default the capsule radius plus 5 cm)
   finds the top, which must be higher than 2 cm, no higher than `step_height`, and walkable
   (its normal within `floor_max_angle`);
3. `test_move()` straight up checks head room;
4. the body is lifted to the top and glides for a few ticks (its speed kept, no floor snap,
   sinking 0.15 m/s instead of falling) until it stands on the top.

With `step_height` 0.35: a 0.25 m step is climbed in one tick and the courier stands on the top
four ticks later, never below it on the way, at full speed, `motion_state` `walk` throughout;
0.3 m is climbed; 0.45 and 0.6 m stop the courier; five 0.2 m risers with 0.3 m treads climb to
1.005 m. The glide matters: with the floor snap left on, the next tick pulls the lifted body
down onto the step's edge (a 10 cm dip on GodotPhysics3D) and it rides up the edge over four
ticks. Keep `step_reach` shorter than the shallowest tread, or the ray lands on the next step.

```bash
python3 scripts/motor_probe_3d.py --climb step:0.3 --block step:0.45 --set step_height=0.35
```

Stairs can also be a ramp collider hidden under the stair mesh, which needs no step logic;
that is a level decision, and it changes how the courier's feet meet the treads.

## Which physics engine

`physics/3d/physics_engine` in `project.godot` picks the 3D engine: `"GodotPhysics3D"` or
`"Jolt Physics"`. Left out (`DEFAULT`), the probe's numbers are identical to
`"GodotPhysics3D"`, to the fourth decimal. A misspelt name gives no error at all and also runs the
default: check the setting's spelling by running the probe with `--engine`, never by the
absence of a message.

The two engines agree on every check of the probe; they differ in the last millimetres (the
resting height above the roof, 0.3 against 0.7 mm; how far the 30 degree ramp is climbed in 3 s,
5.5 against 5.8 m). Run the probe with the engine the game ships:

```bash
python3 scripts/motor_probe_3d.py --engine jolt
python3 scripts/motor_probe_3d.py --engine godot
```

Under the probe's fast fixed-step loop, Jolt Physics can now and then print
`Jolt Physics job system exceeded the maximum number of jobs ... Waiting for jobs to become
available`, and every check still passes; the probe reports that one line as a `NOTE`.

## Failure modes, and the check that sees each

| Symptom | Probe check | Usual cause |
|---|---|---|
| courier hovers or sinks | lands | the collision shape not offset by half its height above the body's origin |
| stops at every kerb | step-ok, stairs | `step_height` 0, or a step taller than it; the engine never climbs steps by itself |
| runs up walls | slope-steep, block | `floor_max_angle` above the steepest ramp meant to block |
| cannot walk a ramp the level needs | slope-ok, climb | `floor_max_angle` below it |
| bobs on a staircase | stairs | `step_reach` longer than the tread; no glide after the lift |
| different results on the build machine | every check with `--engine` | the project's engine setting differs from the one probed |
