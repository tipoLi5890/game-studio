extends CharacterBody2D
## Top-down motor seen from above: analogue or eight-way movement with acceleration and
## friction, sliding along walls, and a facing that animation reads. The only writer of
## position. Gravity does not exist here: the body runs in MOTION_MODE_FLOATING.
##
## Gameplay or a test sets move_vector (length 0..1). With read_input on, the motor fills it
## from four InputMap actions every physics tick; an action missing from the map reads as zero.

signal state_changed(new_state: StringName)
signal facing_changed(new_facing: Vector2)

## Top speed, px/s.
@export var max_speed: float = 160.0
## px/s^2 towards the input direction.
@export var accel: float = 1400.0
## px/s^2 back to rest when there is no input.
@export var friction: float = 1800.0
## Snap the input to the eight compass directions (keeps the speed of an analogue stick).
@export var eight_way: bool = true

@export_group("Input")
@export var read_input: bool = true
@export var action_left: StringName = &"ui_left"
@export var action_right: StringName = &"ui_right"
@export var action_up: StringName = &"ui_up"
@export var action_down: StringName = &"ui_down"
## Below this stick length the input reads as zero.
@export_range(0.0, 0.9) var deadzone: float = 0.2

## The wanted direction and strength, length 0..1.
var move_vector: Vector2 = Vector2.ZERO
## The last direction moved in, unit length, eight-way when eight_way is on.
var facing: Vector2 = Vector2.DOWN
## idle or walk.
var motion_state: StringName = &"idle"


func _ready() -> void:
	motion_mode = CharacterBody2D.MOTION_MODE_FLOATING


func _physics_process(delta: float) -> void:
	if read_input:
		move_vector = _read_vector()
	var wish: Vector2 = move_vector.limit_length(1.0)
	if eight_way and not wish.is_zero_approx():
		wish = Vector2.from_angle(snappedf(wish.angle(), PI / 4.0)) * wish.length()
	var target: Vector2 = wish * max_speed
	var rate: float = accel if not target.is_zero_approx() else friction
	velocity = velocity.move_toward(target, rate * delta)
	move_and_slide()

	if not wish.is_zero_approx():
		var face: Vector2 = wish.normalized()
		if not face.is_equal_approx(facing):
			facing = face
			facing_changed.emit(facing)
	var next: StringName = &"walk" if velocity.length() > 1.0 else &"idle"
	if next != motion_state:
		motion_state = next
		state_changed.emit(next)


func _read_vector() -> Vector2:
	for action: StringName in [action_left, action_right, action_up, action_down]:
		if not InputMap.has_action(action):
			return Vector2.ZERO
	return Input.get_vector(action_left, action_right, action_up, action_down, deadzone)
