extends Camera2D
## A Camera2D that follows a target from anywhere in the tree, on the tick the target moves.
##
## The camera is not a child of the player, so the player can be freed, flipped or respawned
## without taking the camera with it. Every physics tick it aims at the target's position plus a
## look-ahead along the target's velocity, and its own smoothing runs on the physics tick too
## (`process_callback = CAMERA2D_PROCESS_PHYSICS`): a body moved in `_physics_process` and a camera
## smoothed every rendered frame drift against each other, which is the commonest 2D jitter.
## With `physics/common/physics_interpolation` on, the camera's centre is interpolated between
## ticks too, so the view moves evenly every frame.
##
##   [node name="Camera" type="Camera2D" parent="."]
##   script = ExtResource("follow_camera_2d")
##   target_path = NodePath("../Courier")
##
## Teleports (a respawn, a door) call `snap()`, which also drops the smoothing and the
## physics-interpolation history so the camera does not glide across the level.

@export var target_path: NodePath
## Seconds of the target's velocity to look ahead (0 = none).
@export var look_ahead_time: float = 0.0
## The look-ahead never moves the aim further than this, in pixels.
@export var look_ahead_max: float = 96.0
## Smoothing of the look-ahead itself, per second; higher follows the velocity faster.
@export var look_ahead_speed: float = 4.0

var _target: Node2D
var _look: Vector2 = Vector2.ZERO


func _init() -> void:
	# Set before the node enters the tree: with physics interpolation on, a Camera2D that enters
	# on the idle callback is switched to physics by the engine with a WARNING line.
	process_callback = Camera2D.CAMERA2D_PROCESS_PHYSICS
	# after the motors (priority 0), so the aim is this tick's position, not the last one
	process_physics_priority = 10


func _ready() -> void:
	_target = get_node_or_null(target_path) as Node2D
	if _target == null and not target_path.is_empty():
		push_error("follow_camera_2d: %s is not a Node2D" % target_path)
	snap()


func _physics_process(delta: float) -> void:
	if _target == null:
		return
	var wanted := Vector2.ZERO
	if look_ahead_time > 0.0:
		var velocity: Variant = _target.get("velocity")
		if _target is RigidBody2D:
			velocity = (_target as RigidBody2D).linear_velocity
		if velocity is Vector2:
			wanted = ((velocity as Vector2) * look_ahead_time).limit_length(look_ahead_max)
	_look = _look.lerp(wanted, clampf(look_ahead_speed * delta, 0.0, 1.0))
	global_position = _target.global_position + _look


## Jump to the target now: no smoothing, no look-ahead history, no interpolation from the old spot.
func snap() -> void:
	_look = Vector2.ZERO
	if _target != null:
		global_position = _target.global_position
	reset_smoothing()
	reset_physics_interpolation()


## Set the four limits from a rectangle in global pixels (a room, or a level's used tiles).
func fit_limits(rect: Rect2) -> void:
	limit_left = floori(rect.position.x)
	limit_top = floori(rect.position.y)
	limit_right = ceili(rect.end.x)
	limit_bottom = ceili(rect.end.y)
	reset_smoothing()


## Limits from the used cells of a TileMapLayer, in global pixels.
func fit_limits_to_layer(layer: TileMapLayer) -> void:
	if layer.tile_set == null:
		return
	var used := layer.get_used_rect()
	var half := Vector2(layer.tile_set.tile_size) * 0.5
	var top_left := layer.to_global(layer.map_to_local(used.position) - half)
	var bottom_right := layer.to_global(layer.map_to_local(used.end - Vector2i.ONE) + half)
	fit_limits(Rect2(top_left, bottom_right - top_left))
