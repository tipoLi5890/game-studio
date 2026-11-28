# Checkpoints and object pools

## Checkpoints: store a name, look the node up

A checkpoint is where the courier comes back after a fall: a `Marker2D` (or `Marker3D`) placed in
the level, named for the place (Ledge, NorthGate). GameState stores the scene's path and
the marker's name, never a position:

```gdscript
# on the checkpoint's Area2D, when the courier enters it
func _on_body_entered(body: Node2D) -> void:
	if body.name == &"Courier":
		GameState.reach_checkpoint(owner.scene_file_path, &"Ledge")
		save_run()                       # a checkpoint is the natural moment to save

# in the level's _ready, or after a fall
func respawn(courier: Node2D) -> void:
	var marker: Node2D = GameState.respawn_point(self) as Node2D
	courier.global_position = marker.global_position if marker != null else ($Spawn as Node2D).global_position
```

- A name survives a level edit: move the marker and old saves still respawn at it. A stored
  `Vector2` sends old saves to where the marker used to be.
- `respawn_point(scene_root)` returns null when the checkpoint belongs to another scene or the
  marker is gone (renamed in a later version): fall back to the level's own spawn, never crash.
- The checkpoint goes into the save through `to_save()` (`"checkpoint": {"scene", "marker"}`);
  loading a run is a scene change to `checkpoint_scene`, then a respawn.
- The search is `Node.find_child(name, true, false)`: recursive, and `owned` false so a marker
  added at run time, which has no owner, is found too. It returns the first match in tree order:
  keep checkpoint names unique within a level.

## Pools: park, do not free

Instancing and freeing a scene many times a second (parcels thrown, sparks, sentries' shots)
costs allocations and `_ready` calls; a pool instances a fixed number once and reuses them.

```gdscript
const NodePool = preload("res://flow/node_pool.gd")
var parcels: NodePool

func _ready() -> void:
	parcels = NodePool.new(preload("res://pickups/parcel_token.tscn"), $Parcels, 8, 32)

func drop_parcel(at: Vector2) -> void:
	var p: Node2D = parcels.acquire() as Node2D
	if p == null:
		return                           # 32 already out: skip, or release the oldest yourself
	p.global_position = at

func collect(p: Node) -> void:
	parcels.release(p)
```

What `node_pool.gd` does; `scripts/scene_flow_check.py` checks each step headless:

| Step | Effect |
|---|---|
| `NodePool.new(scene, parent, prewarm, max_size)` | instantiates `prewarm` copies under `parent` and parks them |
| `acquire()` | wakes a parked instance (the most recently parked first), else instantiates one; null once `max_size` are out |
| `release(node)` | parks it: `process_mode = PROCESS_MODE_DISABLED`, `visible = false`, still in the tree |
| a second `acquire()` | returns the same instance (same instance id) |

- **`_ready` runs once per instance, ever.** A parked node stays in the tree, so `_ready` is not
  called again; a node taken out and added back gets `_enter_tree` again but not `_ready` either,
  unless `request_ready()` was called first. Reset per use in `_on_pool_acquire()` (position,
  health, timers, the parcel's id), which `acquire()` calls when the pooled script has it, and
  stop effects in `_on_pool_release()`.
- **Parked means disabled and hidden.** `PROCESS_MODE_DISABLED` stops the node's `_process`: a
  parked instance's frame count stays put while an acquired one's goes on. Whether a disabled physics body or area leaves the physics world is set per
  node by `CollisionObject2D.disable_mode` (and `CollisionObject3D.disable_mode`); check it on
  the pooled scene's root rather than assuming.
- **Release, do not free.** A pooled node that calls `queue_free()` on itself is gone from the
  pool's point of view; `acquire()` drops instances that are no longer valid, so the pool shrinks
  instead of crashing, but the reuse is lost.
- **The pool lives with its scene.** The parent owns the instances: when the level is freed by a
  scene change, its pool's nodes go with it. Make a new pool in the new level's `_ready`; do not
  keep one in an autoload pointing at a freed parent.
- **Measure before pooling.** A handful of spawns a second does not need a pool; `godot-profiling`
  has the before and after.
