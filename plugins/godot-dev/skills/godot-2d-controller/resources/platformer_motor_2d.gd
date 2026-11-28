extends CharacterBody2D
## Side-view platformer motor: the only writer of this body's position.
##
## The jump comes from an apex height and two times, not from tuned constants: rise gravity is
## 2h / t_apex^2, take-off speed 2h / t_apex, fall gravity 2h / t_land^2. Coyote time, a jump
## buffer, a variable jump height (cut on release), one-way drop-through and moving platforms
## (any body on platform_floor_layers) are handled here; everything else reads the signals.
##
## Gameplay or a test sets the intent: move_axis, jump_held, press_jump(), press_drop(). With
## read_input on, the motor fills the intent from InputMap actions every physics tick; an action
## missing from the map reads as released.

signal jumped
signal landed
signal left_floor
signal state_changed(new_state: StringName)

@export_group("Run")
## Top horizontal speed, px/s.
@export var run_speed: float = 220.0
## px/s^2 towards run_speed on the floor, and back to rest.
@export var ground_accel: float = 1800.0
@export var ground_decel: float = 2400.0
## The same in the air; lower values make the jump arc harder to steer.
@export var air_accel: float = 1200.0
@export var air_decel: float = 600.0

@export_group("Jump")
## px from take-off to apex with the button held.
@export var jump_height: float = 72.0
## s from take-off to apex.
@export var time_to_apex: float = 0.36
## s from apex back down to take-off height; 0 uses time_to_apex.
@export var time_to_land: float = 0.28
## Share of upward speed kept when the button is released while rising (1 = no cut).
@export_range(0.0, 1.0) var jump_cut: float = 0.45
## s after walking off a ledge during which a press still jumps.
@export var coyote_time: float = 0.1
## s a press is remembered while airborne, so a press just before landing still jumps.
@export var jump_buffer: float = 0.12
## px/s cap on falling speed.
@export var max_fall_speed: float = 900.0

@export_group("Floor")
## Raise floor_snap_length to what run_speed needs on the steepest walkable slope, so walking
## down a slope does not leave the floor every tick. The engine default (1 px) is shorter than
## one tick of descent at most run speeds.
@export var auto_snap: bool = true

@export_group("One-way")
## Physics layers whose bodies are one-way platforms; press_drop() falls through them.
@export_flags_2d_physics var one_way_layers: int = 0
## s the one-way layers stay out of the collision mask after a drop.
@export var drop_time: float = 0.2

@export_group("Input")
@export var read_input: bool = true
@export var action_left: StringName = &"ui_left"
@export var action_right: StringName = &"ui_right"
@export var action_jump: StringName = &"ui_accept"
@export var action_down: StringName = &"ui_down"

## -1..1, set by gameplay or read from input.
var move_axis: float = 0.0
## Whether the jump button is held; releasing it while rising cuts the jump.
var jump_held: bool = false
## idle, run, rise or fall.
var motion_state: StringName = &"idle"

var _coyote_left: float = 0.0
var _buffer_left: float = 0.0
var _drop_left: float = 0.0
var _cut_pending: bool = false
var _was_on_floor: bool = false
var _base_mask: int = 0


func _ready() -> void:
	_base_mask = collision_mask
	if auto_snap:
		floor_snap_length = maxf(floor_snap_length, needed_snap())


## px of descent in one physics tick at run_speed on a slope of floor_max_angle, plus 2 px.
func needed_snap() -> float:
	var ticks: float = float(Engine.physics_ticks_per_second)
	return run_speed / ticks * tan(minf(floor_max_angle, deg_to_rad(75.0))) + 2.0


## Remember a jump press for jump_buffer seconds; it fires on the floor or inside coyote time.
func press_jump() -> void:
	_buffer_left = maxf(jump_buffer, 0.0001)
	jump_held = true


func release_jump() -> void:
	jump_held = false


## Fall through the one-way platform underfoot. False when not standing on one.
func press_drop() -> bool:
	if one_way_layers == 0 or not is_on_floor() or not _on_one_way_floor():
		return false
	_drop_left = drop_time
	_buffer_left = 0.0
	return true


func rise_gravity() -> float:
	return 2.0 * jump_height / (time_to_apex * time_to_apex)


func fall_gravity() -> float:
	var t: float = time_to_land if time_to_land > 0.0 else time_to_apex
	return 2.0 * jump_height / (t * t)


func jump_speed() -> float:
	return 2.0 * jump_height / time_to_apex


func _physics_process(delta: float) -> void:
	if read_input:
		_read_input()
	var up: Vector2 = up_direction
	var on_floor: bool = is_on_floor()

	# Horizontal: accelerate towards the target, decelerate harder than you accelerate.
	var target: float = move_axis * run_speed
	var speeding_up: bool = absf(target) > 0.01 and signf(target) == signf(velocity.x)
	var rate: float
	if on_floor:
		rate = ground_accel if speeding_up or is_zero_approx(velocity.x) else ground_decel
	else:
		rate = air_accel if absf(target) > 0.01 else air_decel
	velocity.x = move_toward(velocity.x, target, rate * delta)

	# Jump: buffered press, on the floor or inside the coyote window. Both are consumed.
	var jumped_now: bool = false
	if _buffer_left > 0.0 and (on_floor or _coyote_left > 0.0):
		velocity = velocity.slide(up) + up * jump_speed()
		_buffer_left = 0.0
		_coyote_left = 0.0
		_cut_pending = true
		jumped_now = true
		jumped.emit()

	# Variable height: one cut of the upward speed when the button is let go while rising.
	var rising: bool = velocity.dot(up) > 0.0
	if _cut_pending and not jump_held and rising:
		var along: float = velocity.dot(up)
		velocity += up * (along * jump_cut - along)
		_cut_pending = false
	if not rising:
		_cut_pending = false

	# Gravity: rise and fall gravity differ; the floor holds the body, so none is added there.
	if not on_floor or jumped_now:
		var g: float = rise_gravity() if rising else fall_gravity()
		velocity -= up * g * delta
		var down_speed: float = -velocity.dot(up)
		if down_speed > max_fall_speed:
			velocity += up * (down_speed - max_fall_speed)

	# One-way drop-through: the platform layers leave the mask for drop_time.
	if _drop_left > 0.0:
		collision_mask = _base_mask & ~one_way_layers
	else:
		collision_mask = _base_mask

	move_and_slide()

	var now_on_floor: bool = is_on_floor()
	if now_on_floor:
		_coyote_left = coyote_time
		if not _was_on_floor:
			landed.emit()
	else:
		if _was_on_floor and not jumped_now:
			left_floor.emit()
		_coyote_left -= delta
	_was_on_floor = now_on_floor
	_buffer_left = maxf(_buffer_left - delta, 0.0)
	_drop_left = maxf(_drop_left - delta, 0.0)
	_update_state(now_on_floor)


func _update_state(now_on_floor: bool) -> void:
	var next: StringName
	if now_on_floor:
		next = &"run" if absf(velocity.x) > 1.0 else &"idle"
	else:
		next = &"rise" if velocity.dot(up_direction) > 0.0 else &"fall"
	if next != motion_state:
		motion_state = next
		state_changed.emit(next)


func _on_one_way_floor() -> bool:
	for i in get_slide_collision_count():
		var hit: KinematicCollision2D = get_slide_collision(i)
		if hit.get_normal().dot(up_direction) < 0.7:
			continue
		var other: CollisionObject2D = hit.get_collider() as CollisionObject2D
		if other != null and (other.collision_layer & one_way_layers) != 0:
			return true
	return false


func _read_input() -> void:
	move_axis = _strength(action_right) - _strength(action_left)
	var was_held: bool = jump_held
	jump_held = _held(action_jump)
	if jump_held and not was_held:
		if _held(action_down) and press_drop():
			return
		press_jump()


func _held(action: StringName) -> bool:
	return InputMap.has_action(action) and Input.is_action_pressed(action)


func _strength(action: StringName) -> float:
	return Input.get_action_strength(action) if InputMap.has_action(action) else 0.0
