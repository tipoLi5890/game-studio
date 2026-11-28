extends Node
## Journey approach-gate: from the situation gate-approach, hold move_right until the courier has
## passed the gate, tapping jump on frames a seed chooses, and record every frame.
##
## Run it through the Situations autoload (never with -s: a SceneTree script cannot name an
## autoload):
##   godot --headless --path . --fixed-fps 60 --quit-after 3600 -- \
##       --journey=res://journeys/approach_gate_journey.gd --journey-out=/tmp/journeys --seed=7
## It prints JOURNEY_DONE and quits 0 when every invariant held, 1 when one broke.

const JOURNEY := "approach-gate"
const SITUATION := "gate-approach"
const MAX_FRAMES := 600
const FRAMES_AFTER_ARRIVAL := 20
const MAX_RUN_SPEED := 260.0
const JUMP_CHANCE := 0.03

var _rng: RandomNumberGenerator = RandomNumberGenerator.new()
var _release_jump_at: int = -1


func _ready() -> void:
	_run()


func _run() -> void:
	var recorder := Situations.open_journey(JOURNEY, SITUATION)
	var violations: PackedStringArray = []
	if recorder == null:
		violations.append("the timeline could not be opened")
		Situations.finish_journey(recorder, violations)
		return
	_rng.seed = int(Situations.arg("seed", "1"))
	if not await Situations.enter(SITUATION):
		violations.append("situation %s never became ready" % SITUATION)
		Situations.finish_journey(recorder, violations)
		return
	_press("move_right", true)
	var arrived_at: int = -1
	for i: int in MAX_FRAMES:
		await get_tree().process_frame
		_maybe_jump(i)
		var snap: Dictionary = Situations.probe.snapshot(get_tree())
		var milestone: String = ""
		if arrived_at < 0 and snap["state"] == "passed":
			arrived_at = i
			milestone = "arrival"
		recorder.sample(snap, milestone)
		_check(snap, violations)
		if milestone == "arrival" and Situations.flag("capture"):
			await recorder.capture(get_viewport(), "arrival")
		if arrived_at >= 0 and i - arrived_at >= FRAMES_AFTER_ARRIVAL:
			break
	_press("move_right", false)
	_press("jump", false)
	if arrived_at < 0:
		violations.append("the courier never passed the gate in %d frames" % MAX_FRAMES)
	Situations.finish_journey(recorder, violations)


## Invariants over every sample: transitions and bounds, never exact values.
func _check(snap: Dictionary, violations: PackedStringArray) -> void:
	var where: String = "frame=%d" % int(snap["frame"])
	if snap["state"] == null:
		violations.append("state went null at %s" % where)
	var vel: Variant = snap["vel"]
	if vel is Array and absf(float((vel as Array)[0])) > MAX_RUN_SPEED:
		violations.append("run speed %.1f > %.1f at %s" % [absf(float((vel as Array)[0])), MAX_RUN_SPEED, where])


## Jump taps on frames the seed chooses: the same seed replays the same run under --fixed-fps.
func _maybe_jump(i: int) -> void:
	if i == _release_jump_at:
		_press("jump", false)
	elif _release_jump_at < i and _rng.randf() < JUMP_CHANCE:
		_press("jump", true)
		_release_jump_at = i + 3


## Through the input pipeline, as a player's press: InputEventAction reaches _input and
## _unhandled_input as well as Input.is_action_pressed. Input.action_press reaches only the latter.
func _press(action: StringName, pressed: bool) -> void:
	var event := InputEventAction.new()
	event.action = action
	event.pressed = pressed
	Input.parse_input_event(event)
