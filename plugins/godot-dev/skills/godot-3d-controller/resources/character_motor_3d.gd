extends CharacterBody3D
## Third- or first-person motor for a CharacterBody3D: the only writer of this body's transform.
##
## Movement is relative to `camera` (any Node3D: the Camera3D or its pivot), or to the world's
## -Z with none. Third person turns the body to face where it moves; first person turns it by
## the look input and strafes. The jump comes from an apex height and two times (rise gravity
## 2h / t_apex^2, take-off speed 2h / t_apex), with coyote time and a jump buffer. Steps up to
## step_height are climbed by a test_move() probe after move_and_slide(); slopes are the
## engine's floor settings (floor_max_angle, floor_snap_length) on this body.
##
## Gameplay or a test sets the intent: move_input (x right, y back, length 0..1), press_jump(),
## release_jump(), add_look(yaw, pitch). With read_input on the motor fills move_input and the
## jump from InputMap actions every physics tick; an action missing from the map reads as zero.

signal jumped
signal landed
signal stepped(height: float)
signal state_changed(new_state: StringName)

enum View { THIRD_PERSON, FIRST_PERSON }

@export var view: View = View.THIRD_PERSON
## Movement is read relative to this node's yaw; none: the world's -Z is forward.
@export var camera: Node3D
## First person: pitched by add_look(); usually the camera's parent at eye height.
@export var head: Node3D

@export_group("Walk")
## m/s.
@export var walk_speed: float = 5.0
## m/s^2 towards walk_speed on the floor, and back to rest.
@export var ground_accel: float = 40.0
@export var ground_decel: float = 50.0
## m/s^2 of steering in the air.
@export var air_accel: float = 10.0
## rad/s the body turns towards its movement in third person.
@export var turn_speed: float = 12.0

@export_group("Jump")
## m from take-off to apex with the button held.
@export var jump_height: float = 1.2
## s from take-off to apex.
@export var time_to_apex: float = 0.4
## s from apex back to take-off height; 0 uses time_to_apex.
@export var time_to_land: float = 0.32
## Share of upward speed kept when the button is released while rising (1 = no cut).
@export_range(0.0, 1.0) var jump_cut: float = 0.5
@export var coyote_time: float = 0.1
@export var jump_buffer: float = 0.12
## m/s cap on falling speed.
@export var max_fall_speed: float = 30.0

@export_group("Steps")
## m of ledge climbed without a jump; 0 turns step climbing off.
@export var step_height: float = 0.35
## m ahead of the body's axis where the step top is looked for; 0: the collision shape's radius
## plus 5 cm. Keep it shorter than the shallowest stair tread.
@export var step_reach: float = 0.0

@export_group("Input")
@export var read_input: bool = true
@export var action_left: StringName = &"ui_left"
@export var action_right: StringName = &"ui_right"
@export var action_forward: StringName = &"ui_up"
@export var action_back: StringName = &"ui_down"
@export var action_jump: StringName = &"ui_accept"

## x right, y back (the Input.get_vector() convention), length 0..1.
var move_input: Vector2 = Vector2.ZERO
var jump_held: bool = false
## idle, walk, rise or fall.
var motion_state: StringName = &"idle"
## First-person pitch in radians, applied to head.
var pitch: float = 0.0

var _coyote_left: float = 0.0
var _buffer_left: float = 0.0
var _cut_pending: bool = false
var _was_on_floor: bool = false
var _glide_left: float = 0.0


func press_jump() -> void:
	_buffer_left = maxf(jump_buffer, 0.0001)
	jump_held = true


func release_jump() -> void:
	jump_held = false


## First person: turn the body by yaw and the head by pitch (radians; mouse delta times a
## sensitivity). Third person ignores it: the camera turns itself.
func add_look(yaw: float, pitch_delta: float) -> void:
	if view != View.FIRST_PERSON:
		return
	rotate_object_local(Vector3.UP, yaw)
	pitch = clampf(pitch + pitch_delta, deg_to_rad(-85.0), deg_to_rad(85.0))
	if head != null:
		head.rotation.x = pitch


func jump_speed() -> float:
	return 2.0 * jump_height / time_to_apex


func rise_gravity() -> float:
	return 2.0 * jump_height / (time_to_apex * time_to_apex)


func fall_gravity() -> float:
	var t: float = time_to_land if time_to_land > 0.0 else time_to_apex
	return 2.0 * jump_height / (t * t)


## The world direction a move_input means, flattened onto the floor plane.
func wish_direction(input: Vector2) -> Vector3:
	var basis_source: Basis = Basis.IDENTITY
	if view == View.FIRST_PERSON:
		basis_source = global_transform.basis
	elif camera != null:
		basis_source = camera.global_transform.basis
	var forward: Vector3 = -basis_source.z
	forward = (forward - up_direction * forward.dot(up_direction)).normalized()
	var right: Vector3 = forward.cross(up_direction).normalized()
	if forward.is_zero_approx():
		return Vector3.ZERO
	var d: Vector3 = right * input.x - forward * input.y
	return d.limit_length(1.0)


func _physics_process(delta: float) -> void:
	if read_input:
		_read_input()
	var up: Vector3 = up_direction
	var on_floor: bool = is_on_floor()
	var wish: Vector3 = wish_direction(move_input.limit_length(1.0))

	var vertical: Vector3 = up * velocity.dot(up)
	var flat: Vector3 = velocity - vertical
	var target: Vector3 = wish * walk_speed
	var rate: float
	if on_floor:
		rate = ground_accel if not wish.is_zero_approx() else ground_decel
	else:
		rate = air_accel
	flat = flat.move_toward(target, rate * delta)

	var jumped_now: bool = false
	if _buffer_left > 0.0 and (on_floor or _coyote_left > 0.0):
		vertical = up * jump_speed()
		_buffer_left = 0.0
		_coyote_left = 0.0
		_cut_pending = true
		jumped_now = true
		jumped.emit()
	var rising: bool = vertical.dot(up) > 0.0
	if _cut_pending and not jump_held and rising:
		vertical *= jump_cut
		_cut_pending = false
	if not rising:
		_cut_pending = false
	if _glide_left > 0.0 and not on_floor and not jumped_now:
		vertical = -up * 0.15
	elif not on_floor or jumped_now:
		var g: float = rise_gravity() if rising else fall_gravity()
		vertical -= up * g * delta
		if -vertical.dot(up) > max_fall_speed:
			vertical = -up * max_fall_speed
	velocity = flat + vertical

	if view == View.THIRD_PERSON and not wish.is_zero_approx():
		var yaw_now: float = global_rotation.y
		var yaw_goal: float = atan2(-wish.x, -wish.z)
		global_rotation.y = rotate_toward(yaw_now, yaw_goal, turn_speed * delta)

	var snap: float = floor_snap_length
	if _glide_left > 0.0:
		floor_snap_length = 0.0
	move_and_slide()
	floor_snap_length = snap
	var stepped_now: bool = false
	if step_height > 0.0 and on_floor and not jumped_now and is_on_wall() and not wish.is_zero_approx():
		stepped_now = _try_step(wish, flat.length())
		if stepped_now:
			velocity = flat

	var now_on_floor: bool = is_on_floor()
	if now_on_floor:
		if not stepped_now:
			_glide_left = 0.0
		_coyote_left = coyote_time
		if not _was_on_floor:
			landed.emit()
	else:
		_coyote_left -= delta
	_was_on_floor = now_on_floor
	_buffer_left = maxf(_buffer_left - delta, 0.0)
	_glide_left = maxf(_glide_left - delta, 0.0)
	_update_state(now_on_floor or _glide_left > 0.0)


## Climb a ledge no higher than step_height. A ray down just past the body's front finds the
## top; it must be walkable, no higher than step_height, with head room above the body. The
## body is lifted onto that height and glides (its speed kept, sinking 0.15 m/s instead of falling,
## no floor snap) until it stands on the top.
func _try_step(direction: Vector3, speed: float) -> bool:
	var up: Vector3 = up_direction
	var reach: float = step_reach if step_reach > 0.0 else _shape_radius() + 0.05
	var column: Vector3 = global_position + direction.normalized() * reach
	var ray: PhysicsRayQueryParameters3D = PhysicsRayQueryParameters3D.create(
			column + up * (step_height + 0.05), column - up * 0.05, collision_mask, [get_rid()])
	var hit: Dictionary = get_world_3d().direct_space_state.intersect_ray(ray)
	if hit.is_empty():
		return false
	var rise: float = (hit.position - global_position).dot(up)
	if rise <= 0.02 or rise > step_height:
		return false
	if (hit.normal as Vector3).angle_to(up) > floor_max_angle:
		return false
	if test_move(global_transform, up * (rise + 0.02)):
		return false
	global_position += up * (rise + 0.005)
	_glide_left = (reach + 0.05) / maxf(speed, 0.5) + 0.05
	stepped.emit(rise)
	return true


func _shape_radius() -> float:
	for child in get_children():
		var holder: CollisionShape3D = child as CollisionShape3D
		if holder == null or holder.shape == null:
			continue
		if holder.shape is CapsuleShape3D:
			return (holder.shape as CapsuleShape3D).radius
		if holder.shape is CylinderShape3D:
			return (holder.shape as CylinderShape3D).radius
		if holder.shape is SphereShape3D:
			return (holder.shape as SphereShape3D).radius
	return 0.3


func _update_state(now_on_floor: bool) -> void:
	var next: StringName
	if now_on_floor:
		next = &"walk" if (velocity - up_direction * velocity.dot(up_direction)).length() > 0.1 else &"idle"
	else:
		next = &"rise" if velocity.dot(up_direction) > 0.0 else &"fall"
	if next != motion_state:
		motion_state = next
		state_changed.emit(next)


func _read_input() -> void:
	move_input = Vector2.ZERO
	if InputMap.has_action(action_left) and InputMap.has_action(action_right) \
			and InputMap.has_action(action_forward) and InputMap.has_action(action_back):
		move_input = Input.get_vector(action_left, action_right, action_forward, action_back)
	var was_held: bool = jump_held
	jump_held = InputMap.has_action(action_jump) and Input.is_action_pressed(action_jump)
	if jump_held and not was_held:
		press_jump()
