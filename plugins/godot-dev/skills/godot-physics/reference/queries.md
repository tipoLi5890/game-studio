# Ray and shape queries

## Two ways to ask

| | Direct space state | `RayCast2D`/`RayCast3D`, `ShapeCast2D`/`ShapeCast3D` nodes |
|---|---|---|
| Call | `get_world_2d().direct_space_state.intersect_ray(query)` | read `is_colliding()`, `get_collider()` |
| Updated | when called | once per physics tick, or now with `force_raycast_update()` / `force_shapecast_update()` |
| Default mask | **all layers** (`PhysicsRayQueryParameters2D.collision_mask` = 0xFFFFFFFF) | **layer 1 only** (`collision_mask` = 1) |
| Areas | off (`collide_with_areas` false) | off |
| Its own body | not excluded: pass `exclude` | `exclude_parent` true: the parent is skipped |

The defaults differ, and that is the commonest "the raycast misses": a `RayCast2D` that only
looks at layer 1 while the level is on layer 3. On the nodes, set the mask by layer number
(`RayCast2D.set_collision_mask_value`); a query parameter object takes the bits.

```gdscript
func _physics_process(_delta: float) -> void:
	var space := get_world_2d().direct_space_state
	var query := PhysicsRayQueryParameters2D.create(global_position, global_position + aim * 400.0)
	query.collision_mask = (1 << 0) | (1 << 2)                # layers 1 (rooftop) and 3 (sentries)
	query.exclude = [get_rid()]                               # RIDs, not nodes
	var hit := space.intersect_ray(query)
	if not hit.is_empty():
		print(hit.collider, hit.position, hit.normal)
```

## What the selftest checks (2D, `scripts/physics_probe.py --selftest`)

| Case | Result |
|---|---|
| A body added in the same frame, queried at once | found |
| `exclude = [wall.get_rid()]` | the wall is skipped |
| A mask without the wall's layer | empty |
| An area in the way, default query | skipped: the wall behind it is hit |
| The same with `collide_with_areas = true` | the area is hit |
| A ray that **starts inside** a shape | that shape is not hit |
| The same with `hit_from_inside = true` | hit at the start point, `normal` = `Vector2.ZERO` |
| A body moved by setting `position`, queried in the same frame | found at its **old** place |
| The same after one physics tick | found at the new place |
| A default `RayCast2D` against walls on layers 2 and 3 | not colliding; with the mask set and `force_raycast_update()`, colliding at once |
| `get_overlapping_bodies()` of an area added this frame | empty; filled after a tick |

The moved-body case also holds in 3D under both engines. It is why queries belong in
`_physics_process`: that is when the space matches what the nodes say.

## Sweeping a fast body

CCD does not help an area, and a fast projectile can skip a thin one in one tick. Cast from where
it was to where it is:

```gdscript
var _last: Vector2

func _ready() -> void:
	_last = global_position

func _physics_process(_delta: float) -> void:
	var query := PhysicsRayQueryParameters2D.create(_last, global_position, parcel_mask)
	query.collide_with_areas = true
	query.collide_with_bodies = false
	var hit := get_world_2d().direct_space_state.intersect_ray(query)
	if not hit.is_empty():
		hit.collider.collect(self)
	_last = global_position
```

A 12000 px/s body crosses a 4 px area without one `body_entered`; the swept ray
catches it. For a body with a size, sweep its shape: `PhysicsShapeQueryParameters2D` with `motion`
and `PhysicsDirectSpaceState2D.cast_motion`, or a `ShapeCast2D` from the last position.

## Shape queries

`intersect_shape(params)` lists what overlaps a shape at a transform (a melee hitbox for one tick,
"is this spawn point free"), `cast_motion(params)` returns the safe and unsafe fractions of a
motion, `get_rest_info(params)` the closest contact. Same mask and area defaults as the ray. These
three are guidance: the selftest exercises only the ray rules above.
