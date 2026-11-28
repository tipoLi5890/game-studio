# Layers and masks

## The rule, as the engine applies it

`collision_layer` is what an object **is**. `collision_mask` is what it **looks for**. Every case
below gives the same result in 2D and in 3D (GodotPhysics3D and Jolt):

| Pair | What happens |
|---|---|
| Area A, body B | A reports B (`body_entered`) only when **A's mask** holds a layer of B. B's mask holding A's layer changes nothing. |
| Area A, area B | A reports B (`area_entered`) only when A's mask holds a layer of B **and** B is `monitorable`. A also needs `monitoring`. |
| Moving body A into body B, only A's mask holds B | A is stopped; B does not move. |
| only B's mask holds A | A passes through B; B is pushed along. |
| neither mask | they pass through each other. |
| both masks | both respond (A slows, B moves). |
| Rigid body whose mask lacks the floor's layer (the floor's mask holds the body) | it falls through: a static body's mask does nothing for others. |
| `CharacterBody2D`/`3D` into a rigid body its mask holds | the character stops (slide collisions reported); the rigid body does not move, even when its own mask holds the character. |
| the character's mask lacks the rigid body | the character walks through and the rigid body, if its mask holds the character, is pushed. |

So the question for every silent signal is "does **the detector's** mask hold the other's layer?",
and for every missing collision "does **the mover's** mask hold what it should hit?".

## Numbers and bits

The inspector shows layers 1 to 32; the properties are bit masks.

| Layer number | Bit value | In scene text |
|---|---|---|
| 1 | 1 | `collision_layer = 1` (the default, also the default mask) |
| 2 | 2 | `collision_layer = 2` |
| 3 | 4 | |
| 6 | 32 | `collision_mask = 36` is layers 3 and 6 |
| n | `1 << (n - 1)` | |

In code use the 1-based helpers and never shift by hand in gameplay code:

```gdscript
set_collision_layer_value(2, true)          # this is the courier
set_collision_mask_value(1, true)           # it hits the rooftop
set_collision_mask_value(5, false)          # vision cones look for it, not the other way
var sees_parcels := get_collision_mask_value(4)
```

## A layer table for the courier run

Write it down before the first scene, and name the layers in `project.godot` so the inspector
shows names (`layer_names/2d_physics/layer_N`, `layer_names/3d_physics/layer_N`):

```ini
[layer_names]

2d_physics/layer_1="rooftop"
2d_physics/layer_2="courier"
2d_physics/layer_3="sentry"
2d_physics/layer_4="parcel"
2d_physics/layer_5="vision"
2d_physics/layer_6="gate"
```

| Object | Layer (is) | Mask (looks for) | Why |
|---|---|---|---|
| Rooftop, Ledge (static) | rooftop | — | it never looks for anything |
| Courier (character) | courier | rooftop, gate | walks on roofs, is stopped by closed gates |
| Sentry (character) | sentry | rooftop | walks on roofs, through couriers |
| Parcel (area) | parcel | courier | `body_entered` when the courier touches it |
| sentry vision (area) | vision | courier | `body_entered` when the courier is seen |
| Gate (static) | gate | — | blocks the courier; the courier's mask does the work |
| the camera's `SpringArm3D` | — | rooftop, gate | walls pull the camera in; couriers and parcels do not |

A pickup sits on its own layer and looks for the player, not the other way round: the area's
mask is what fires the signal.

## Areas: monitoring and monitorable

- `monitoring` — this area reports what enters it. Off: no `body_entered`, no `area_entered`,
  `get_overlapping_bodies()` stays empty.
- `monitorable` — other areas can report this one. Off: no area ever gets `area_entered` for it.
- A sentry vision cone that only detects: `monitoring` on, `monitorable` off. A parcel that the
  courier's own pickup area looks for: `monitorable` on (and `monitoring` off if the parcel itself
  needs no signal).
- Toggling either inside one of the area's own signals fails with an `ERROR:` and does nothing:
  `set_deferred("monitoring", false)`.

## Checking a scene

`scripts/physics_probe.py PROJECT res://scene.tscn --pairs` prints every `PAIR a -> b` where a's
mask holds a layer of b, marked `one-way` when b's mask does not hold a, and flags
`mask-direction` when an area's mask matches no body while some body's mask matches the area: the
mask was set on the wrong object.
