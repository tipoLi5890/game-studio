extends CharacterBody3D
## Lane runner: the courier runs forward on its own; the player only changes lane and jumps.
## The only writer of this body's transform.
##
## Lanes are lane_width apart, centred on the x (or the axis across `forward`) the body starts
## on; lane 0 is the leftmost. A lane change moves across at lane_width / lane_change_time and
## ends exactly on the lane's centre line. The jump comes from an apex height and a time.
##
## Gameplay or a test calls shift_lane(-1 or 1), press_jump(), release_jump(). With read_input
## on, a new press of action_left / action_right shifts and action_jump jumps.

signal lane_changed(lane: int)
signal lane_refused(lane: int)
signal jumped
signal landed

## World direction of the run; the lanes lie across it.
@export var forward: Vector3 = Vector3(0.0, 0.0, -1.0)
## m/s along forward.
@export var run_speed: float = 9.0
@export_range(1, 9) var lane_count: int = 3
## m between lane centres.
@export var lane_width: float = 2.0
## s to cross one lane.
@export var lane_change_time: float = 0.18
## The lane the body starts in; -1 is the middle one.
@export var start_lane: int = -1

@export_group("Jump")
@export var jump_height: float = 1.4
@export var time_to_apex: float = 0.38
@export var time_to_land: float = 0.3
@export_range(0.0, 1.0) var jump_cut: float = 0.5
@export var jump_buffer: float = 0.12
@export var max_fall_speed: float = 30.0

@export_group("Input")
@export var read_input: bool = true
@export var action_left: StringName = &"ui_left"
@export var action_right: StringName = &"ui_right"
@export var action_jump: StringName = &"ui_accept"

var current_lane: int = 0
var jump_held: bool = false
## run, rise or fall.
var motion_state: StringName = &"run"

var _centre: float = 0.0
var _buffer_left: float = 0.0
var _cut_pending: bool = false
var _was_on_floor: bool = false
var _held_left: bool = false
var _held_right: bool = false


func _ready() -> void:
	current_lane = start_lane if start_lane >= 0 else floori((lane_count - 1) * 0.5)
	current_lane = clampi(current_lane, 0, lane_count - 1)
	_centre = _across(global_position) - lane_offset(current_lane)


## Signed distance of a lane's centre line from the middle of all lanes, m.
func lane_offset(lane: int) -> float:
	return (float(lane) - float(lane_count - 1) * 0.5) * lane_width


## Move one lane left (-1) or right (1). False, and lane_refused, past the outer lanes.
func shift_lane(direction: int) -> bool:
	var next: int = current_lane + signi(direction)
	if next < 0 or next >= lane_count:
		lane_refused.emit(next)
		return false
	current_lane = next
	lane_changed.emit(current_lane)
	return true


func press_jump() -> void:
	_buffer_left = maxf(jump_buffer, 0.0001)
	jump_held = true


func release_jump() -> void:
	jump_held = false


func _physics_process(delta: float) -> void:
	if read_input:
		_read_input()
	var up: Vector3 = up_direction
	var run_dir: Vector3 = (forward - up * forward.dot(up)).normalized()
	var across: Vector3 = run_dir.cross(up).normalized()
	var on_floor: bool = is_on_floor()

	var vertical: float = velocity.dot(up)
	var jumped_now: bool = false
	if _buffer_left > 0.0 and on_floor:
		vertical = 2.0 * jump_height / time_to_apex
		_buffer_left = 0.0
		_cut_pending = true
		jumped_now = true
		jumped.emit()
	if _cut_pending and not jump_held and vertical > 0.0:
		vertical *= jump_cut
		_cut_pending = false
	if vertical <= 0.0:
		_cut_pending = false
	if not on_floor or jumped_now:
		var t: float = time_to_apex if vertical > 0.0 else (time_to_land if time_to_land > 0.0 else time_to_apex)
		vertical = maxf(vertical - 2.0 * jump_height / (t * t) * delta, -max_fall_speed)

	# Across: as fast as lane_change_time allows, and never past the target line.
	var off: float = (_centre + lane_offset(current_lane)) - _across(global_position)
	var side_speed: float = lane_width / maxf(lane_change_time, 0.01)
	var side: float = clampf(off / delta, -side_speed, side_speed)

	velocity = run_dir * run_speed + across * side + up * vertical
	move_and_slide()

	var now_on_floor: bool = is_on_floor()
	if now_on_floor and not _was_on_floor:
		landed.emit()
	_was_on_floor = now_on_floor
	_buffer_left = maxf(_buffer_left - delta, 0.0)
	motion_state = &"run" if now_on_floor else (&"rise" if velocity.dot(up) > 0.0 else &"fall")


func _across(point: Vector3) -> float:
	var up: Vector3 = up_direction
	var run_dir: Vector3 = (forward - up * forward.dot(up)).normalized()
	return point.dot(run_dir.cross(up).normalized())


func _read_input() -> void:
	var left: bool = InputMap.has_action(action_left) and Input.is_action_pressed(action_left)
	var right: bool = InputMap.has_action(action_right) and Input.is_action_pressed(action_right)
	if left and not _held_left:
		shift_lane(-1)
	if right and not _held_right:
		shift_lane(1)
	_held_left = left
	_held_right = right
	var was_held: bool = jump_held
	jump_held = InputMap.has_action(action_jump) and Input.is_action_pressed(action_jump)
	if jump_held and not was_held:
		press_jump()
