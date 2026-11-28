# Third person, first person, and who owns the transform

`resources/character_motor_3d.gd` is one motor with two views. The intent is the same in both
(`move_input`, x right and y back, as `Input.get_vector()` returns it; `press_jump()`,
`release_jump()`); what differs is which way "forward" points and who turns the body.

## Movement relative to the camera

`wish_direction()` takes forward from a basis, flattens it onto the floor plane (removes the
`up_direction` component) and builds right as forward × up:

| View | Forward comes from | Who turns the body |
|---|---|---|
| third person (`view` `THIRD_PERSON`) | the `camera` node's basis: the `Camera3D`, or its pivot | the motor, towards the movement, at `turn_speed` rad/s |
| first person (`FIRST_PERSON`) | the body's own basis | the look input: `add_look(yaw, pitch)` turns the body and pitches `head` |
| no camera set, third person | the world's -Z | the motor |

With the camera turned 90 degrees, a forward input walks the courier 8.1 m along -X in 1.7 s
and turns it to face that way (yaw 90.0 degrees); in first person, `add_look()` of 90 degrees
turns the body and a strafe to the right walks it along -Z with the yaw unchanged.
A motor that reads the world axes instead of the camera fails the probe's `camera` check.

Read the camera's basis every tick, not once: a camera that orbits changes forward while the
stick is held, and the courier should curve with it. Flattening matters for a camera pitched
down: without it, forward points into the roof and the courier walks slower the steeper the
camera looks.

## First person

- The yaw goes on the body (`rotate_object_local`), the pitch on a `head` node (clamped to
  85 degrees each way), so the collision capsule never tilts.
- Feed `add_look()` from mouse motion times a sensitivity, in `_unhandled_input`; capturing the
  pointer (`Input.mouse_mode` to `MOUSE_MODE_CAPTURED`) is input work: `godot-input`.
- The camera is a child of `head` at eye height; `camera` stays empty in first person.

## Facing in third person

The body turns with `rotate_toward()` at `turn_speed` (12 rad/s: a reversal takes about 0.26 s)
and moves in the wanted direction immediately, so a sharp turn reads as a pivot, not a skid.
For a heavier character, turn the movement too: rotate `wish` towards the input at a capped
rate before it is used. Keep facing in the motor; a separate script rotating the mesh is a
second writer the moment it rotates the body.

## Who owns the transform

Exactly one of these writes the courier's position; the others read it.

| Owner | When | How the others read it |
|---|---|---|
| the motor (`move_and_slide()`) | the default: input, AI and journeys set the intent | `motion_state`, `velocity`, the signals |
| the navigation walker (`resources/click_to_move_3d.gd`) | point and click, or an AI walking a path | the agent supplies points; the body still moves itself |
| root motion | an animation whose clips carry the travel (a vault, a climb) | the motor turns the clip's per-tick motion into `velocity` |

Root motion is a hand-off inside the motor, not a second writer: an `AnimationTree` or
`AnimationPlayer` with `AnimationMixer.root_motion_track` set no longer moves the root bone;
`AnimationMixer.get_root_motion_position()` gives this tick's travel in the skeleton's space and
`AnimationMixer.get_root_motion_rotation()` its turn. The motor sets
`velocity = (global_basis * root_motion) / delta` (plus its own gravity) for the frames the
clip owns, then hands back. Setting it up, and which mixer callback mode to use:
`godot-animation` → `reference/root-motion.md`.

## The camera itself

Following, orbiting, collision with walls, smoothing and jitter belong to the camera:
`godot-camera`. The motor needs only a node whose basis says where forward is, read on the
physics tick; a camera smoothed on the frame and read on the tick is one tick behind, which
does not matter for direction and does matter for aiming.
