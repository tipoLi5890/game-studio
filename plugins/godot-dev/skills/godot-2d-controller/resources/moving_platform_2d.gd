extends AnimatableBody2D
## A moving platform: travels from where it starts to start + travel and back, easing at both
## ends, on the physics tick. A CharacterBody2D standing on it is carried by move_and_slide()
## (the platform must be on one of the body's platform_floor_layers), and keeps the platform's
## velocity when it jumps off (platform_on_leave).

## Offset of the far end from the start position, px.
@export var travel: Vector2 = Vector2(160.0, 0.0)
## s for one full trip there and back.
@export var period: float = 3.0
## s waited at each end.
@export var pause: float = 0.4

var _start: Vector2
var _clock: float = 0.0


func _ready() -> void:
	_start = position


func _physics_process(delta: float) -> void:
	_clock += delta
	position = _start + travel * _phase(_clock)


## 0 at the start, 1 at the far end; eased, with a pause at each end.
func _phase(t: float) -> float:
	var leg: float = maxf(period * 0.5 - pause, 0.0001)
	var cycle: float = fmod(t, leg * 2.0 + pause * 2.0)
	if cycle < leg:
		return _ease(cycle / leg)
	cycle -= leg
	if cycle < pause:
		return 1.0
	cycle -= pause
	if cycle < leg:
		return 1.0 - _ease(cycle / leg)
	return 0.0


func _ease(x: float) -> float:
	return 0.5 - 0.5 * cos(PI * clampf(x, 0.0, 1.0))
