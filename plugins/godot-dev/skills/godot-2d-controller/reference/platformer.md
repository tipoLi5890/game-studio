# The platformer motor, tick by tick

`resources/platformer_motor_2d.gd` extends `CharacterBody2D` and is the only code that writes the
courier's position. This file is what each part does, the numbers behind it, and how each part
fails where `scripts/motor_probe_2d.py` can see it.

## One physics tick

The order inside `_physics_process` is the design; moving a step changes the feel.

| Step | What happens | Why here |
|---|---|---|
| 1. intent | `read_input` on: `move_axis` and `jump_held` from the actions; a new press calls `press_jump()` (or `press_drop()` with down held) | intent is read once per tick, never mid-move |
| 2. horizontal | `velocity.x` moves towards `move_axis * run_speed` at `ground_accel`, `ground_decel`, `air_accel` or `air_decel` | deceleration above acceleration stops the courier on a ledge |
| 3. jump | a buffered press fires on the floor or inside the coyote window; both timers are consumed | consuming both is what stops a double jump off one press |
| 4. cut | the button up while rising: upward speed times `jump_cut`, once | one cut per jump keeps the short hop repeatable |
| 5. gravity | off the floor only; rise gravity going up, fall gravity coming down; capped at `max_fall_speed` | gravity on the floor is what makes a body creep down slopes (below) |
| 6. one-way mask | during a drop the `one_way_layers` leave `collision_mask` | the mask changes before the move that uses it |
| 7. `move_and_slide()` | the engine moves, slides, snaps to the floor and carries the body on a platform | the one write of position |
| 8. bookkeeping | coyote reset on the floor, `landed` / `left_floor`, timers down, `motion_state` | read after the move, so they describe this tick |

`is_on_floor()` at the top of a tick is the result of the previous tick's move. Every window
below is counted against that.

## Jump from numbers

Pick the apex height and the times; the motor derives the rest every tick:

| Quantity | Formula | Defaults (72 px, 0.36 s, 0.28 s) |
|---|---|---|
| take-off speed | `2h / t_apex` | 400 px/s |
| rise gravity | `2h / t_apex^2` | 1111 px/s^2 |
| fall gravity | `2h / t_land^2` (`time_to_land` 0 uses `t_apex`) | 1837 px/s^2 |

A shorter `time_to_land` than `time_to_apex` gives the quick fall that reads as weight; equal
times give a symmetric arc. Change `jump_height` and the times in the inspector, never the
gravity: the gravity follows.

A fixed step does not reach the asked apex. Gravity is applied before the move each tick, so the
peak is about `v0 * dt / 2` low: asked for 72 px at 60 Hz, the motor rises 68.8 px (the probe's
`predicted_apex` gives the exact fixed-step value, 68.7). A level built from the formula and not
from the probe has every jump 3 px short. Probe, then build:

```bash
python3 scripts/motor_probe_2d.py --jump-height 72 --time-to-apex 0.36 --reach 120,0 --reach 96,48 --miss 200,0
```

With the defaults the probe reports a time to apex of 0.350 s, an airtime of 0.633 s and 139 px of
reach at take-off height from a full run (220 px/s); a 100 px gap and an 80 px gap onto a 40 px
rise are both cleared, 400 px is missed. `--reach GAP,RISE` runs the courier at full speed and
presses jump as its leading edge reaches the edge, which is the press a good player makes; a gap that passes only this way is a
gap most players miss, so leave margin.

## Variable height

Releasing the button while rising multiplies the upward speed by `jump_cut` once. A tap (one
tick held) with the defaults rises 18.3 px against 68.8 px held; the probe's `hop` check wants a
tap below half the full jump. `jump_cut` 1 turns variable height off. A common alternative is
raising gravity while the button is up; the single cut keeps one hop height per tap length,
which is what the probe checks.

## Coyote time and the jump buffer

Both are seconds in the inspector and ticks in the game. At 60 Hz with the defaults:

| Window | Rule in the motor | Pressed | Result (probe) |
|---|---|---|---|
| coyote, 0.1 s = 6 ticks | jumps when `k < coyote_time * fps`, k = ticks off the floor | 3 ticks after walking off | jumps on the press tick |
| | | 9 ticks after | no jump |
| buffer, 0.12 s = 7 ticks | jumps on the first tick on the floor when `k + 1 < jump_buffer * fps`, k = ticks before landing | 3 ticks before landing | jumps on the tick after landing |
| | | 10 ticks before | no jump |

The probe places each press half a window inside and three ticks outside, from the motor's own
settings, so it follows a changed `coyote_time`. A motor whose coyote rule is removed fails
`coyote-in`; one that clears the buffer every tick fails `buffer-in`. Both are cases in the
selftest.

## Floors and slopes

The engine's floor settings live on `CharacterBody2D` itself; the motor reads them as they are:

| Setting | Default | What it decides |
|---|---|---|
| `CharacterBody2D.floor_max_angle` | 45 degrees | steeper than this is a wall: the courier slides down it and cannot walk up |
| `CharacterBody2D.floor_snap_length` | 1 px | how far down the body is pulled to stay on the floor between ticks |
| `CharacterBody2D.floor_stop_on_slope` | on | no creep downhill at rest |
| `CharacterBody2D.floor_constant_speed` | off | on: the same speed up and down a slope, not the slope-projected one |
| `CharacterBody2D.floor_block_on_wall` | on | a wall cannot be climbed by sliding into it |
| `CharacterBody2D.up_direction` | (0, -1) | which way is up; the motor uses it for the jump and gravity |

On a 30 degree slope, in the probe:

- **Walking down leaves the floor.** With the 1 px default snap, the courier walking downhill at
  220 px/s is on the floor 8 ticks of 80: each tick descends 2.1 px, more than the snap, so it
  falls a little, lands, and the state flickers between run and fall. `auto_snap` (on) raises
  the snap to one tick of descent at `run_speed` on a `floor_max_angle` slope plus 2 px (5.7 px
  with the defaults): 80 of 80. The raised snap does not hold the jump down (every jump check
  passes with it); the class reference says the snap is skipped while the body moves along
  `up_direction`.
- **Creep at rest needs gravity on the floor.** A bare `CharacterBody2D` (no deceleration) on a
  30 degree slope for 4 s: with `floor_stop_on_slope` off and gravity added every tick it slides
  49 px; off with gravity added only in the air, it does not move; on, it does not move either
  way. The motor adds gravity only in the air and decelerates on the floor, so it holds still.
- **A slope steeper than `floor_max_angle` is a wall.** With the angle set to 20 degrees the
  courier slides off the 30 degree slope and never stands on it: the probe's `slope-rest`,
  `slope-climb` and `slope-descend` all fail. Set the angle from the steepest slope the level
  designer will draw, then probe it.

## One-way platforms and dropping through

A one-way Ledge is a `StaticBody2D` whose `CollisionShape2D.one_way_collision` is on: it blocks
from above only (`CollisionShape2D.one_way_collision_direction` sets which way;
`CollisionShape2D.one_way_collision_margin` is the thickness that counts as above). Jumping up
through it and landing on top needs nothing from the motor.

Dropping through does. Put every one-way body on its own physics layer, set the motor's
`one_way_layers` to that layer, and call `press_drop()` (down plus jump when `read_input` is on).
The motor checks it is standing on such a body, then takes the layers out of `collision_mask`
for `drop_time` seconds. The probe's `one-way-up` and `drop-through` cover both halves: the
courier rises through a ledge 50 px up, stands on it, and is back on the roof after the drop.

Taking the layer out of the mask needs no change to the ledge, so one call drops through any
number of ledges sharing the layer.

## Moving platforms

The platform is an `AnimatableBody2D` (`resources/moving_platform_2d.gd` eases it between two
points on the physics tick). `move_and_slide()` carries a body standing on any body in
`CharacterBody2D.platform_floor_layers`: in the probe the courier stays within 0.01 px of the
platform's own displacement for 586 ticks with no motor code at all. What happens on
leaving it is `CharacterBody2D.platform_on_leave`, default `PLATFORM_ON_LEAVE_ADD_VELOCITY`: the
class reference says the last platform velocity is applied, so a jump off a fast platform keeps
its speed. `CharacterBody2D.get_platform_velocity()` reads it if the motor needs it.

Move the platform on the physics tick, as the shipped script does: that is the case the probe
checks.
For a platform driven by an `AnimationPlayer`, the class reference recommends
`AnimatableBody2D.sync_to_physics` (on by default).

## Bridge to sprites and animation trees

The motor exposes `motion_state` (`idle`, `run`, `rise`, `fall`) and the signals `jumped`,
`landed`, `left_floor` and `state_changed`. Presentation reads them and never writes the body:
`resources/motor_sprite_bridge_2d.gd` plays the `AnimatedSprite2D` animation named after the
state and flips it when the body moves left (the probe's `bridge` check: every state change
reaches the sprite; the flip follows one tick later, since the sprite reads after physics). An
`AnimationTree` takes the same signals as conditions or travel requests: `godot-animation`.
Building the `SpriteFrames`: `godot-2d-sprites`.

## Failure modes, and the check that sees each

| Symptom | Probe check | Usual cause |
|---|---|---|
| every jump a few px short of the level | `apex` with `predicted_apex` | level built from the formula, not the fixed-step result |
| short hop as high as a full jump | `hop` | `jump_cut` 1, or `jump_held` never released by the input code |
| jump off a ledge fails a tick late | `coyote-in` | coyote window counted from the press instead of from leaving the floor |
| double jump from one press | `coyote-out`, `buffer-out` | the buffer or coyote not consumed on the jump |
| press just before landing ignored | `buffer-in` | buffer cleared every tick, or checked before the move |
| creep or slide on slopes at rest | `slope-rest` | gravity on the floor with `floor_stop_on_slope` off; `floor_max_angle` under the slope |
| run/fall flicker walking downhill | `slope-descend` | `floor_snap_length` shorter than one tick of descent |
| courier left behind by a platform | `moving-platform` | platform moved in `_process`, or its layer not in `platform_floor_layers` |
| keyboard works, gameplay intent does not (or the reverse) | `input` | `read_input` on while gameplay also writes the intent: two writers |
