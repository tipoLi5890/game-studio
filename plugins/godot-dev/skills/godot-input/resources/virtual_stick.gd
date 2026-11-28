extends Control
## An on-screen stick for touch play. A finger that lands inside this Control and drags presses
## four actions with a strength from 0 to 1, so gameplay reads `Input.get_vector()` exactly as it
## does for a gamepad stick, and the InputMap needs no touch events.
##
## Put it on a CanvasLayer with no transform: touch positions arrive in viewport pixels and are
## compared with this Control's global rectangle. Each finger has an index; the stick follows the
## one that started inside it and ignores the rest, so a second thumb can press a jump button.

@export var radius: float = 64.0
@export var action_left: StringName = &"move_left"
@export var action_right: StringName = &"move_right"
@export var action_up: StringName = &"move_up"
@export var action_down: StringName = &"move_down"

## The current stick value, length at most 1.
var value: Vector2 = Vector2.ZERO

var _finger: int = -1
var _origin: Vector2 = Vector2.ZERO


func _input(event: InputEvent) -> void:
	if event is InputEventScreenTouch:
		var touch := event as InputEventScreenTouch
		if touch.pressed and _finger == -1 and get_global_rect().has_point(touch.position):
			_finger = touch.index
			_origin = touch.position
			_apply(Vector2.ZERO)
			get_viewport().set_input_as_handled()
		elif not touch.pressed and touch.index == _finger:
			_finger = -1
			_apply(Vector2.ZERO)
	elif event is InputEventScreenDrag:
		var drag := event as InputEventScreenDrag
		if drag.index == _finger:
			_apply(((drag.position - _origin) / radius).limit_length(1.0))
			get_viewport().set_input_as_handled()


func _notification(what: int) -> void:
	if what == NOTIFICATION_EXIT_TREE or what == NOTIFICATION_APPLICATION_FOCUS_OUT:
		_finger = -1
		_apply(Vector2.ZERO)


func _apply(stick: Vector2) -> void:
	value = stick
	_press(action_left, -stick.x)
	_press(action_right, stick.x)
	_press(action_up, -stick.y)
	_press(action_down, stick.y)


func _press(action: StringName, strength: float) -> void:
	if not InputMap.has_action(action):
		return
	if strength > 0.0:
		Input.action_press(action, strength)
	else:
		Input.action_release(action)
