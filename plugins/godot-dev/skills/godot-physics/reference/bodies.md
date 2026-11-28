# Bodies: who moves what

Exactly one thing writes a body's position. The body type says which.

| Body | Who moves it | Use it for | Collision report |
|---|---|---|---|
| `StaticBody2D`/`3D` | nothing (or code, without affecting others) | roofs, walls, ledges | none of its own |
| `AnimatableBody2D`/`3D` | an `AnimationPlayer`, a tween or code; pushes what it meets | moving platforms, lifts, doors | none of its own |
| `CharacterBody2D`/`3D` | your motor: `velocity` then `move_and_slide()` | the courier, sentries | `get_slide_collision_count()`, `get_slide_collision(i)`, `is_on_floor()` |
| `RigidBody2D`/`3D` | the solver: forces, impulses, gravity | crates, parcels that tumble, debris | `body_entered` with `contact_monitor` and `max_contacts_reported` > 0 |
| `Area2D`/`3D` | anything (it is not solid) | pickups, triggers, vision, water | `body_entered`, `area_entered`, overlaps |

The class reference's own one-liners: a static body "can't be moved by external forces. When moved
manually, it doesn't affect other bodies in its path"; an animatable body, "When moved manually,
it affects other bodies in its path". `AnimatableBody2D.sync_to_physics` (on by default) keeps an
animated move in step with the physics frame; do not combine it with `move_and_collide`.

## A rigid body is the solver's

Writing `position` every tick does **not** hold a rigid body. A `RigidBody2D` whose
`_physics_process` sets `position = Vector2.ZERO` for 60 ticks is 15 px below the origin when
read, with `linear_velocity.y` built up to 918 px/s under gravity; released, it shoots 180 px in
10 ticks. To place or hold one:

```gdscript
extends RigidBody2D

var hold_at: Variant = null        # a Vector2 to pin the crate there, null to let it go

func _integrate_forces(state: PhysicsDirectBodyState2D) -> void:
	if hold_at != null:
		state.transform = Transform2D(0.0, hold_at)
		state.linear_velocity = Vector2.ZERO
```

That pins it at the origin with zero velocity, and releases it cleanly. For a body that should
stop simulating for a while, set `freeze = true`; `freeze_mode` picks whether the frozen body
behaves as a static or a kinematic one (`RigidBody2D.FREEZE_MODE_STATIC`,
`RigidBody2D.FREEZE_MODE_KINEMATIC`). A body that is always frozen is a `StaticBody2D` or an
`AnimatableBody2D` instead. Freezing is guidance: the selftest does not exercise it.

## A character does not push

`move_and_slide()` stops the character at a rigid body its mask holds and reports the slide
collision; the rigid body does not move, whatever its own mask says. (If the character's mask
lacks the rigid body's layer, the character walks through, and a rigid body whose mask holds the
character is shoved along.) To push crates, apply an impulse from the motor:

```gdscript
const PUSH := 20.0

func _physics_process(_delta: float) -> void:
	move_and_slide()
	for i in get_slide_collision_count():
		var hit := get_slide_collision(i)
		var crate := hit.get_collider() as RigidBody2D
		if crate != null:
			crate.apply_central_impulse(-hit.get_normal() * PUSH)
```

With this, a courier walking at 300 px/s moves a 1 kg crate 190 px in 60 ticks and follows it.
Scale `PUSH` with the crate's `mass` and the courier's speed; the impulse is per tick.

## Which one for the courier run

- The courier and the sentries: `CharacterBody2D`/`3D` (`godot-2d-controller`,
  `godot-3d-controller`). The motor owns the position; nothing else writes it.
- Parcels that are picked up: an `Area2D` with a sprite. Parcels that fall off a ledge and bounce:
  a `RigidBody2D` with an `Area2D` child for the pickup.
- Gates that slide open: `AnimatableBody2D` driven by an `AnimationPlayer` (`godot-animation`), so
  a courier standing in the way is pushed, not overlapped.
- Rooftops and ledges: `StaticBody2D`, or the physics layer of a `TileMapLayer` (`godot-tilemap`).

## Continuous collision, sleep, damping

- `RigidBody2D.continuous_cd` takes `CCD_MODE_CAST_RAY` (stops a fast body at a thin wall
  every time) or `CCD_MODE_CAST_SHAPE` (does not, in the same cases); `RigidBody3D.continuous_cd`
  is a bool. A `CharacterBody2D` moving 200 px per tick through `move_and_slide()` stops at a 4 px
  wall on its own.
- Rigid bodies lose speed to the project's default damping (`physics/2d/default_linear_damp`,
  0.1): the 12000 px/s body of the tunnelling case covers about 1785 px in 10 ticks, not 2000. Set
  `linear_damp_mode` to `DAMP_MODE_REPLACE` and `linear_damp` 0 for a projectile that should keep
  its speed.
- `can_sleep` (on) lets a resting body stop simulating. A sleeping body that something should wake
  is woken by contact or by `sleeping = false`; sleep behaviour is guidance: the selftest does not
  exercise it.
