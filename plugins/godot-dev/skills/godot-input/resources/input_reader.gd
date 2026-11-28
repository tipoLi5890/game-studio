extends Node
## One struct the gameplay code reads every physics tick, filled from the InputMap or by a script.
##
## Put it under the player. The motor reads `move` and `jump_held` and calls `consume_jump()` once
## per tick; it never calls `Input` itself. A journey or an AI sets `from_device = false` and fills
## the same fields with `drive()`, so the motor cannot tell the difference.
##
## Sampling happens in `_physics_process` at `process_physics_priority = -100`, so it runs before
## the motor's own `_physics_process` in the same tick. A press is kept for `jump_buffer_time`
## seconds, which catches a press made a few ticks before landing and survives frames that have no
## physics tick (a frame rate above the tick rate).

@export var action_left: StringName = &"move_left"
@export var action_right: StringName = &"move_right"
@export var action_up: StringName = &"move_up"
@export var action_down: StringName = &"move_down"
@export var action_jump: StringName = &"jump"
## Seconds a press stays available to `consume_jump()`.
@export var jump_buffer_time: float = 0.12
## Radians per pixel of mouse motion, added to `look`.
@export var mouse_sensitivity: float = 0.003
## When true, `look` only collects mouse motion while the mouse is captured.
@export var look_needs_capture: bool = true
## False: the device is ignored and a script fills the fields with `drive()`.
@export var from_device: bool = true

enum Device { KEYBOARD_MOUSE, JOYPAD, TOUCH }

var move: Vector2 = Vector2.ZERO
var jump_held: bool = false
## Mouse motion since the previous tick, in radians (x yaw, y pitch). Reset every tick.
var look: Vector2 = Vector2.ZERO
## The device that sent the last button, key, stick or touch event: for prompts and aim.
var last_device: Device = Device.KEYBOARD_MOUSE

var _jump_buffer: float = 0.0
var _look_accum: Vector2 = Vector2.ZERO
var _driven_jump: bool = false


func _ready() -> void:
	process_physics_priority = -100
	var missing: PackedStringArray = []
	for action: StringName in [action_left, action_right, action_up, action_down, action_jump]:
		if not InputMap.has_action(action):
			missing.append(String(action))
	if not missing.is_empty() and from_device:
		push_error("input_reader: actions missing from the InputMap: %s" % ", ".join(missing))
		from_device = false


func _physics_process(delta: float) -> void:
	_jump_buffer = maxf(_jump_buffer - delta, 0.0)
	look = _look_accum
	_look_accum = Vector2.ZERO
	if not from_device:
		return
	move = Input.get_vector(action_left, action_right, action_up, action_down)
	jump_held = Input.is_action_pressed(action_jump)
	if Input.is_action_just_pressed(action_jump):
		_jump_buffer = jump_buffer_time


func _unhandled_input(event: InputEvent) -> void:
	if event is InputEventJoypadButton or event is InputEventJoypadMotion:
		if event is InputEventJoypadButton or absf((event as InputEventJoypadMotion).axis_value) > 0.5:
			last_device = Device.JOYPAD
	elif event is InputEventScreenTouch or event is InputEventScreenDrag:
		last_device = Device.TOUCH
	elif event is InputEventKey or event is InputEventMouseButton:
		last_device = Device.KEYBOARD_MOUSE
	if not from_device or not event is InputEventMouseMotion:
		return
	if look_needs_capture and Input.mouse_mode != Input.MOUSE_MODE_CAPTURED:
		return
	last_device = Device.KEYBOARD_MOUSE
	_look_accum += (event as InputEventMouseMotion).screen_relative * mouse_sensitivity


## True once per press while the buffer lasts; the press is used up.
func consume_jump() -> bool:
	if _jump_buffer <= 0.0:
		return false
	_jump_buffer = 0.0
	return true


## True while a press is waiting, without using it up.
func jump_buffered() -> bool:
	return _jump_buffer > 0.0


## Scripted fill, for journeys and AI: call once per tick before the motor reads. A rising edge
## of `jump_down` buffers a press exactly as a device press does.
func drive(new_move: Vector2, jump_down: bool) -> void:
	move = new_move.limit_length(1.0)
	if jump_down and not _driven_jump:
		_jump_buffer = jump_buffer_time
	_driven_jump = jump_down
	jump_held = jump_down
