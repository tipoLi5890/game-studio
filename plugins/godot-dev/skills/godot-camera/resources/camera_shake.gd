extends Node
## Camera shake as an offset that decays: put this node under a Camera2D or a Camera3D and call
## `add_trauma()` on a hit, a landing or an explosion.
##
## Trauma runs from 0 to 1 and falls by `decay` per second. The offset is
## `max_offset * trauma * trauma * noise`, so small hits barely move the view and big ones shake it
## hard, and the shake fades out instead of stopping. The offset is added to the camera's own
## offset (Camera2D `offset`, Camera3D `h_offset` and `v_offset`) and the camera is never moved,
## so the follow logic and the limits are untouched; at trauma 0 the offset is exactly the one
## the camera had before.

## Largest offset at trauma 1: pixels for a Camera2D, metres for a Camera3D.
@export var max_offset: Vector2 = Vector2(12.0, 8.0)
## Trauma lost per second.
@export var decay: float = 1.5
## How fast the noise is walked, in noise units per second.
@export var frequency: float = 25.0
@export var noise_seed: int = 0

var trauma: float = 0.0

var _camera: Node
var _base: Vector2 = Vector2.ZERO
var _time: float = 0.0
var _noise := FastNoiseLite.new()


func _ready() -> void:
	_camera = get_parent()
	if not (_camera is Camera2D or _camera is Camera3D):
		push_error("camera_shake: the parent must be a Camera2D or a Camera3D")
		set_process(false)
		return
	_noise.seed = noise_seed
	_noise.noise_type = FastNoiseLite.TYPE_SIMPLEX
	_noise.frequency = 1.0
	_base = _read_offset()


func add_trauma(amount: float) -> void:
	trauma = clampf(trauma + amount, 0.0, 1.0)


func _process(delta: float) -> void:
	if trauma <= 0.0:
		return
	trauma = maxf(trauma - decay * delta, 0.0)
	_time += delta * frequency
	var strength := trauma * trauma
	var shake := Vector2(_noise.get_noise_2d(_time, 0.0), _noise.get_noise_2d(0.0, _time + 100.0))
	_write_offset(_base + max_offset * strength * shake.clampf(-1.0, 1.0))


## The offset this node is adding right now.
func current_offset() -> Vector2:
	return _read_offset() - _base


func _read_offset() -> Vector2:
	if _camera is Camera2D:
		return (_camera as Camera2D).offset
	var camera := _camera as Camera3D
	return Vector2(camera.h_offset, camera.v_offset)


func _write_offset(value: Vector2) -> void:
	if _camera is Camera2D:
		(_camera as Camera2D).offset = value
	else:
		(_camera as Camera3D).h_offset = value.x
		(_camera as Camera3D).v_offset = value.y
