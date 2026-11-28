# Camera3D: third person, first person, current

## The third-person rig

```
Courier (CharacterBody3D)             the motor moves it on the physics tick
OrbitCamera (Node3D, orbit_camera_3d.gd)   not a child of the courier; follows it per frame
  SpringArm3D                         casts a sphere along its +Z
    Camera3D                          looks along -Z, back at the pivot
```

- The pivot follows `target.get_global_transform_interpolated().origin + (0, pivot_height, 0)` in
  `_process`. With physics interpolation on that is where the courier is drawn this frame; with it
  off, it is the plain transform (the camera then steps on ticks with the body). The rig's own
  `physics_interpolation_mode` is off: it is moved per frame already.
- `rotation = (pitch, yaw, 0)` with the default Euler order (`EULER_ORDER_YXZ`): yaw turns the
  pivot round the up axis, pitch tilts the arm. Negative pitch lifts the camera above the pivot
  (looking down); the rig clamps it between `min_pitch_degrees` and `max_pitch_degrees`.
- `apply_look(Vector2)` takes radians: the reader's `look` (`godot-input`) or a stick vector times
  a turn speed times delta.
- `move_direction(stick)` returns the stick as a flat world direction under the camera's yaw: up on
  the stick walks away from the camera, whatever way the camera faces. The motor multiplies it by
  its speed (`godot-3d-controller`).

## The spring arm

`SpringArm3D` casts its `shape` (or a ray when `shape` is null) from its origin along its +Z for
`spring_length`, and moves its children to the first hit minus `margin` along the cast. The
table in `SKILL.md` (*Clipping*) gives the arm length for each case; the rules that follow from it:

- **Mask the level, not the player.** `collision_mask` holds the layers of walls and props. A
  layer missing from the mask is a wall the camera passes through.
- **Exclude the body.** A cast that starts inside the player's own shape does not hit it, but one
  that crosses it does (a camera pitched low behind the character): the camera ends inside the
  capsule. `add_excluded_object(body.get_rid())` takes it out; the rig does this for its target.
- **A sphere, not a ray.** The sphere stops its radius short of the wall, so the camera keeps
  clearance; give `probe_radius` more than the camera's `near` distance.
- **Transparent obstacles** (glass, foliage) live on a layer outside the arm's mask.

If the camera's jumps toward a wall look abrupt, smooth the camera's local z toward
`get_hit_length()` per frame in a child script; the rig does not.

## First person

Yaw on the body, pitch on a head node, the camera on the head at eye height, no spring arm:

```
Courier (CharacterBody3D)       yaw: rotate_y(-look.x)
  Head (Node3D, y = 1.6)        pitch: rotation.x = clampf(rotation.x - look.y, -1.5, 1.5)
    Camera3D                    near = 0.05 (the default)
```

Capture the mouse (`godot-input`). Turning the body from mouse events and moving it on the tick
mixes clocks: with physics interpolation on, the body's drawn rotation trails the mouse by up to a
tick. A common answer is to apply yaw and pitch to the camera every frame and hand the yaw to the
body on the tick. This is guidance the skill's scripts do not check; judge it in a windowed run.

## Which camera is current

One `Camera3D` per viewport renders: the current one (`current = true`, `make_current()`,
`clear_current()`, `Viewport.get_camera_3d`). A cut-scene makes its own camera current and the
gameplay camera current again at the end; nothing needs freeing. An orthographic overhead view is
`projection = PROJECTION_ORTHOGONAL` with `size` the visible height in metres.

## Shake

`resources/camera_shake.gd` under the `Camera3D` writes `h_offset` and `v_offset`, which shift the
view without moving the camera node, so the spring arm and the follow are untouched.
