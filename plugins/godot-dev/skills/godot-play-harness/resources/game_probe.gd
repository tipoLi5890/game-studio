extends RefCounted
## One snapshot of the running game per call, shaped as a timeline/1 sample without `n`.
##
## The probe reads and never writes game state. Every value it reports comes from a Callable
## that is evaluated again on each snapshot, so nothing it says can go stale: a readiness member
## is a predicate, never a bool set during a load that may have been cancelled.
##
##   var probe := Situations.probe
##   probe.set_player(courier)                                 # pos, vel, speed
##   probe.set_state(func() -> Variant: return route.phase)    # the game's own state machine
##   probe.ready_member("gate", func() -> bool: return is_instance_valid(gate))
##   probe.count("parcels", func() -> int: return route.parcels)
##   probe.register("gateDist", func() -> float: return courier.position.distance_to(gate.position))

var situation: String = ""
var player: Node = null

var _state: Callable = Callable()
var _velocity: Callable = Callable()
var _ready_members: Dictionary[String, Callable] = {}
var _counts: Dictionary[String, Callable] = {}
var _custom: Dictionary[String, Callable] = {}
var _t: float = 0.0
var _dt: float = 0.0
var _start_usec: int = Time.get_ticks_usec()
var _last_pos: Vector3 = Vector3.ZERO
var _last_frame: int = -1
var _last_vel: Variant = null


## The node whose position is `pos`. `velocity_source` returns a Vector2 or Vector3; without it
## the probe reads CharacterBody velocity, then RigidBody linear_velocity, then the position delta.
func set_player(node: Node, velocity_source: Callable = Callable()) -> void:
	player = node
	_velocity = velocity_source
	_last_frame = -1
	_last_vel = null


## `state` in every sample: a Callable returning the game's own state name (a String or null).
func set_state(source: Callable) -> void:
	_state = source


## A readiness member: a predicate returning true once that part of the moment really exists.
func ready_member(member: String, predicate: Callable) -> void:
	_ready_members[member] = predicate


## A named integer in `counts`.
func count(counter: String, source: Callable) -> void:
	_counts[counter] = source


## A game-specific value in `custom` (a number, bool, String, Vector2 or Vector3).
func register(key: String, source: Callable) -> void:
	_custom[key] = source


## Forget every hook, for a situation that wants to start from an empty set.
func clear() -> void:
	player = null
	_state = Callable()
	_velocity = Callable()
	_ready_members.clear()
	_counts.clear()
	_custom.clear()
	_last_frame = -1
	_last_vel = null


## Called once per process frame by Situations: the scaled clock that `t` and `dt` report.
func tick(delta: float) -> void:
	_dt = delta
	_t += delta


## The members of `members` whose predicate is not true now (an unknown member counts as missing).
func missing(members: PackedStringArray) -> PackedStringArray:
	var out: PackedStringArray = []
	for member: String in members:
		if not _is_ready(member):
			out.append(member)
	return out


func snapshot(tree: SceneTree) -> Dictionary:
	var frame: int = Engine.get_process_frames()
	var pos: Variant = _position()
	var vel: Variant = _velocity_now(pos, frame)
	var ready_now: Dictionary = {}
	var all_ready: bool = not _ready_members.is_empty()
	for member: String in _ready_members:
		var ok: bool = _is_ready(member)
		ready_now[member] = ok
		all_ready = all_ready and ok
	var counts: Dictionary = {}
	for counter: String in _counts:
		counts[counter] = _call_int(_counts[counter])
	var custom: Dictionary = {}
	for key: String in _custom:
		custom[key] = _call_value(_custom[key])
	var speed: Variant = null
	if vel is Array:
		var v: Array = vel
		speed = Vector3(float(v[0]), float(v[1]), float(v[2])).length()
	var scene: Node = tree.current_scene
	return {
		"frame": frame,
		"t": _t,
		"ut": float(Time.get_ticks_usec() - _start_usec) / 1000000.0,
		"dt": _dt,
		"timeScale": Engine.time_scale,
		"scene": _scene_name(scene),
		"situation": situation if not situation.is_empty() else null,
		"state": _call_string(_state),
		"cam": _camera_name(tree.root),
		"pos": pos,
		"vel": vel,
		"speed": speed,
		"ready": ready_now,
		"allReady": all_ready,
		"counts": counts,
		"custom": custom,
		"milestone": null,
	}


func _is_ready(member: String) -> bool:
	if not _ready_members.has(member):
		return false
	var predicate: Callable = _ready_members[member]
	if not predicate.is_valid():
		return false
	var value: Variant = predicate.call()
	return value is bool and value


func _player_vector() -> Variant:
	if player == null or not is_instance_valid(player) or not player.is_inside_tree():
		return null
	if player is Node2D:
		var p2: Vector2 = (player as Node2D).global_position
		return Vector3(p2.x, p2.y, 0.0)
	if player is Node3D:
		return (player as Node3D).global_position
	return null


func _position() -> Variant:
	var p: Variant = _player_vector()
	if p == null:
		return null
	return _as_array(p)


func _velocity_now(pos: Variant, frame: int) -> Variant:
	if pos == null:
		return null
	var v: Variant = null
	if _velocity.is_valid():
		v = _velocity.call()
	elif player is CharacterBody2D:
		v = (player as CharacterBody2D).velocity
	elif player is CharacterBody3D:
		v = (player as CharacterBody3D).velocity
	elif player is RigidBody2D:
		v = (player as RigidBody2D).linear_velocity
	elif player is RigidBody3D:
		v = (player as RigidBody3D).linear_velocity
	else:
		var now: Vector3 = _player_vector()
		if frame == _last_frame:
			return _last_vel
		if _last_frame >= 0 and _dt > 0.0:
			v = (now - _last_pos) / _dt
		_last_pos = now
		_last_frame = frame
		_last_vel = _as_array(v) if v != null else null
		return _last_vel
	return _as_array(v)


func _as_array(v: Variant) -> Variant:
	if v is Vector2:
		var v2: Vector2 = v
		return [v2.x, v2.y, 0.0] if v2.is_finite() else null
	if v is Vector3:
		var v3: Vector3 = v
		return [v3.x, v3.y, v3.z] if v3.is_finite() else null
	return null


func _call_value(source: Callable) -> Variant:
	if not source.is_valid():
		return null
	var value: Variant = source.call()
	if value is Vector2 or value is Vector3:
		return _as_array(value)
	if value is StringName:
		return String(value)
	if value == null or value is bool or value is int or value is float or value is String:
		return value
	return str(value)


func _call_int(source: Callable) -> int:
	if not source.is_valid():
		return 0
	var value: Variant = source.call()
	return int(value) if value is int or value is float or value is bool else 0


func _call_string(source: Callable) -> Variant:
	if not source.is_valid():
		return null
	var value: Variant = source.call()
	if value == null:
		return null
	return str(value)


func _scene_name(scene: Node) -> Variant:
	if scene == null:
		return null
	if not scene.scene_file_path.is_empty():
		return scene.scene_file_path.get_file().get_basename()
	return String(scene.name)


func _camera_name(viewport: Viewport) -> Variant:
	var cam2d: Camera2D = viewport.get_camera_2d()
	if cam2d != null:
		return String(cam2d.name)
	var cam3d: Camera3D = viewport.get_camera_3d()
	if cam3d != null:
		return String(cam3d.name)
	return null
