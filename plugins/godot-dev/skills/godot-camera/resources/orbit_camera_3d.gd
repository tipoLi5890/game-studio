extends Node3D
## A third-person camera rig: this node is the pivot, a SpringArm3D hangs off it and the Camera3D
## rides the end of the arm, pulled in when a wall is in the way.
##
##   OrbitCamera (this script)       follows the target, holds yaw and pitch
##     SpringArm3D                    created if missing; casts a sphere backwards
##       Camera3D                     created if missing
##
## The pivot follows `target.get_global_transform_interpolated()` every rendered frame. With
## physics interpolation on (`physics/common/physics_interpolation`), that is the position the
## target is drawn at this frame, so the camera moves evenly although the body moves on ticks;
## with it off, it is the plain global transform. The rig itself is moved per frame, so its
## own interpolation is switched off.
##
## The arm excludes the target's own collision object: a cast that passes through the player's
## capsule (a camera pitched low, under the pivot) would otherwise pull the camera into it.
## Feed look input from `apply_look()` (mouse motion in radians, or a stick times delta).

@export var target_path: NodePath
## Height of the pivot above the target's origin, in metres.
@export var pivot_height: float = 1.5
@export var distance: float = 4.0
## Radius of the sphere the arm casts: the camera stops this far (plus the arm's margin) from a
## wall. 0 casts a ray.
@export var probe_radius: float = 0.2
@export_flags_3d_physics var collision_mask: int = 1
@export_range(-89.0, 0.0) var min_pitch_degrees: float = -70.0
@export_range(0.0, 89.0) var max_pitch_degrees: float = 40.0
@export var exclude_target: bool = true

var yaw: float = 0.0
var pitch: float = deg_to_rad(-15.0)
var arm: SpringArm3D
var camera: Camera3D

var _target: Node3D


func _ready() -> void:
	physics_interpolation_mode = Node.PHYSICS_INTERPOLATION_MODE_OFF
	arm = get_node_or_null("SpringArm3D") as SpringArm3D
	if arm == null:
		arm = SpringArm3D.new()
		arm.name = "SpringArm3D"
		add_child(arm)
	camera = arm.get_node_or_null("Camera3D") as Camera3D
	if camera == null:
		camera = Camera3D.new()
		camera.name = "Camera3D"
		arm.add_child(camera)
	arm.spring_length = distance
	arm.collision_mask = collision_mask
	if probe_radius > 0.0:
		var sphere := SphereShape3D.new()
		sphere.radius = probe_radius
		arm.shape = sphere
	_target = get_node_or_null(target_path) as Node3D
	if _target == null and not target_path.is_empty():
		push_error("orbit_camera_3d: %s is not a Node3D" % target_path)
	if exclude_target and _target is CollisionObject3D:
		arm.add_excluded_object((_target as CollisionObject3D).get_rid())
	_apply_rotation()
	_follow()


func _process(_delta: float) -> void:
	_follow()


## Turn the rig: x is yaw, y is pitch, both in radians (mouse motion times a sensitivity).
func apply_look(delta_radians: Vector2) -> void:
	yaw = wrapf(yaw - delta_radians.x, -PI, PI)
	pitch = clampf(pitch - delta_radians.y, deg_to_rad(min_pitch_degrees), deg_to_rad(max_pitch_degrees))
	_apply_rotation()


## A stick or WASD vector turned into a flat world direction relative to the camera's yaw:
## up on the stick walks away from the camera.
func move_direction(stick: Vector2) -> Vector3:
	var flat := Basis(Vector3.UP, yaw)
	return (flat * Vector3(stick.x, 0.0, stick.y)).limit_length(1.0)


## After a teleport: follow at once, without the old position in the interpolation history.
func snap() -> void:
	_follow()
	reset_physics_interpolation()


func _apply_rotation() -> void:
	rotation = Vector3(pitch, yaw, 0.0)


func _follow() -> void:
	if _target == null:
		return
	global_position = _target.get_global_transform_interpolated().origin + Vector3(0.0, pivot_height, 0.0)
