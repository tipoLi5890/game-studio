extends CharacterBody3D
## Click-to-move over a NavigationRegion3D: a NavigationAgent3D child plans the path, this
## body walks it. The only writer of this body's transform; the agent only answers where next.
##
## go_to(point) sets the destination. click(camera, screen_point) casts a ray from the camera
## through the point onto the collision layers in click_mask and goes where it hits. With
## read_input on, a left mouse press in _unhandled_input does the same.
##
## The navigation map syncs on a worker thread after the region enters the tree; a query made
## before its first sync fails with an engine error. A destination set early is held until
## NavigationServer3D.map_get_iteration_id() of the agent's map is above 0.

signal arrived(at: Vector3)
signal destination_set(point: Vector3)
signal click_missed(screen_point: Vector2)

## The agent this body follows; default: the first NavigationAgent3D child.
@export var agent: NavigationAgent3D
## m/s.
@export var walk_speed: float = 4.0
## m/s^2 towards the wanted velocity.
@export var accel: float = 30.0
## rad/s the body turns towards where it walks.
@export var turn_speed: float = 10.0
## m/s^2 while off the floor.
@export var gravity: float = 20.0
## Physics layers a click may land on.
@export_flags_3d_physics var click_mask: int = 1
## m the click ray reaches.
@export var click_range: float = 500.0
@export var read_input: bool = true

var walking: bool = false

var _pending: bool = false
var _pending_point: Vector3 = Vector3.ZERO


func _ready() -> void:
	if agent == null:
		for child in get_children():
			if child is NavigationAgent3D:
				agent = child
				break


## Walk to the nearest reachable point to `point`.
func go_to(point: Vector3) -> void:
	_pending = true
	_pending_point = point
	destination_set.emit(point)


## Cast from camera through screen_point; go to the hit. False when nothing was hit.
func click(cam: Camera3D, screen_point: Vector2) -> bool:
	var origin: Vector3 = cam.project_ray_origin(screen_point)
	var to: Vector3 = origin + cam.project_ray_normal(screen_point) * click_range
	var query: PhysicsRayQueryParameters3D = PhysicsRayQueryParameters3D.create(origin, to, click_mask, [get_rid()])
	var hit: Dictionary = get_world_3d().direct_space_state.intersect_ray(query)
	if hit.is_empty():
		click_missed.emit(screen_point)
		return false
	go_to(hit.position)
	return true


func map_ready() -> bool:
	return agent != null and NavigationServer3D.map_get_iteration_id(agent.get_navigation_map()) > 0


func _unhandled_input(event: InputEvent) -> void:
	if not read_input:
		return
	var press: InputEventMouseButton = event as InputEventMouseButton
	if press != null and press.pressed and press.button_index == MOUSE_BUTTON_LEFT:
		var cam: Camera3D = get_viewport().get_camera_3d()
		if cam != null:
			click(cam, press.position)


func _physics_process(delta: float) -> void:
	if agent == null:
		return
	if _pending and map_ready():
		_pending = false
		agent.target_position = _pending_point
		walking = true
	var flat_velocity: Vector3 = velocity - up_direction * velocity.dot(up_direction)
	var wanted: Vector3 = Vector3.ZERO
	if walking and not _pending:
		if agent.is_navigation_finished():
			walking = false
			arrived.emit(global_position)
		else:
			var next: Vector3 = agent.get_next_path_position()
			var to_next: Vector3 = next - global_position
			to_next -= up_direction * to_next.dot(up_direction)
			if to_next.length() > 0.001:
				wanted = to_next.normalized() * walk_speed
	flat_velocity = flat_velocity.move_toward(wanted, accel * delta)
	var vertical: Vector3 = up_direction * velocity.dot(up_direction)
	if is_on_floor():
		vertical = Vector3.ZERO
	else:
		vertical -= up_direction * gravity * delta
	velocity = flat_velocity + vertical
	if wanted.length() > 0.1:
		global_rotation.y = rotate_toward(global_rotation.y, atan2(-wanted.x, -wanted.z), turn_speed * delta)
	move_and_slide()
