extends Node
## The one place gameplay talks to a character's AnimationTree, and the tree talks back.
##
## Gameplay calls set_speed(), set_condition() and travel(); the tree's state changes come back as
## `state_changed`, clip events as `animation_event` (a clip's method track calls anim_event() on
## this node with the event name), and root motion as a velocity in world space
## (root_motion_velocity()). With `apply_root_motion` on, the bridge moves `body` itself in
## _physics_process; then set the tree's callback mode to Physics, so the root motion read here is
## the one this physics step produced.
##
##     @onready var anim: Node = $AnimationBridge
##     func _physics_process(_delta: float) -> void:
##         anim.set_speed(Vector2(velocity.x, velocity.z).length())
##         anim.set_condition(&"grounded", is_on_floor())

signal state_changed(previous: StringName, current: StringName)
signal animation_event(event: StringName)

@export var tree: AnimationTree
## Receives root motion when apply_root_motion is on; its vertical velocity is left to gameplay.
@export var body: CharacterBody3D
@export var apply_root_motion: bool = false
## The state machine's playback parameter.
@export var playback_parameter: String = "parameters/playback"
## The blend position set_speed() writes; empty when the tree has no speed blend.
@export var speed_parameter: String = "parameters/Locomotion/blend_position"

var _state: StringName = &""


func set_speed(speed: float) -> void:
	if speed_parameter != "":
		tree.set(speed_parameter, speed)


func set_condition(condition: StringName, value: bool) -> void:
	tree.set("parameters/conditions/" + String(condition), value)


func travel(state: StringName) -> void:
	playback().travel(state)


func current_state() -> StringName:
	return playback().get_current_node()


func playback() -> AnimationNodeStateMachinePlayback:
	return tree.get(playback_parameter)


## Key this from a method track: method `anim_event`, one argument, the event's name.
func anim_event(event: StringName) -> void:
	animation_event.emit(event)


## The last tree update's root motion as a world-space velocity: the motion is in the character's
## own space (its +Z is the model's front), so it is turned by the body's (or this node's parent's)
## rotation, then divided by the step.
func root_motion_velocity(delta: float) -> Vector3:
	if delta <= 0.0:
		return Vector3.ZERO
	var owner_3d: Node3D = body if body != null else get_parent() as Node3D
	var turn: Basis = owner_3d.global_basis.orthonormalized() if owner_3d != null else Basis.IDENTITY
	return turn * tree.get_root_motion_position() / delta


## Call once per update after the tree advanced; _physics_process does when the node processes.
func poll_state() -> void:
	var now: StringName = current_state()
	if now != _state:
		var before: StringName = _state
		_state = now
		state_changed.emit(before, now)


func _physics_process(delta: float) -> void:
	if tree == null:
		return
	poll_state()
	if apply_root_motion and body != null:
		var v: Vector3 = root_motion_velocity(delta)
		body.velocity.x = v.x
		body.velocity.z = v.z
		body.move_and_slide()
