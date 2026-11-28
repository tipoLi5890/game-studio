extends Node
## Bridge from a 2D motor to an AnimatedSprite2D: reads, never writes, the motor.
##
## Plays the animation named after the motor's motion_state (idle, run, rise, fall for the
## platformer motor; idle, walk for the top-down one). With directional on it first tries
## "<state>_up", "<state>_down" or "<state>_side" from the motor's facing, and flips the sprite
## for left. A missing animation falls back to "<state>", then leaves the sprite as it is.

## The motor body (platformer_motor_2d.gd or topdown_motor_2d.gd).
@export var motor: CharacterBody2D
@export var sprite: AnimatedSprite2D
## Pick up / down / side variants from the motor's facing (top-down sheets).
@export var directional: bool = false
## Mirror the sprite when the body moves left.
@export var flip_for_left: bool = true


func _ready() -> void:
	if motor == null or sprite == null:
		return
	if motor.has_signal(&"state_changed"):
		motor.connect(&"state_changed", _on_state_changed)
	if directional and motor.has_signal(&"facing_changed"):
		motor.connect(&"facing_changed", func(_f: Vector2) -> void: _on_state_changed(motor.get(&"motion_state")))
	_on_state_changed(motor.get(&"motion_state"))


func _process(_delta: float) -> void:
	if motor == null or sprite == null or not flip_for_left:
		return
	var vx: float = motor.velocity.x
	if absf(vx) > 1.0:
		sprite.flip_h = vx < 0.0


func _on_state_changed(new_state: StringName) -> void:
	if sprite.sprite_frames == null or new_state == &"":
		return
	var anim: StringName = new_state
	if directional:
		var facing: Vector2 = motor.get(&"facing") if &"facing" in motor else Vector2.DOWN
		var suffix: String = "side"
		if absf(facing.y) > absf(facing.x):
			suffix = "up" if facing.y < 0.0 else "down"
		var directed: StringName = StringName("%s_%s" % [new_state, suffix])
		if sprite.sprite_frames.has_animation(directed):
			anim = directed
	if sprite.sprite_frames.has_animation(anim) and sprite.animation != anim:
		sprite.play(anim)
