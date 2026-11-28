extends RefCounted
## The courier run's situations. Copy it into the game, point the project setting
## `harness/situations_script` at the copy, and change the node names and transitions to the
## game's own. Situations creates this object once at startup and calls register().
##
## Assumes a 2D route scene as the main scene, with a `Courier` (CharacterBody2D), a `Gate`
## (Area2D with a CollisionShape2D), Marker2D nodes `Depot` and `GateApproach`, and a root script
## with `phase` (String), `parcels` (int) and `start_at(marker)`, the game's own way of placing
## the run.

const DEPOT_START := "depot-start"
const GATE_APPROACH := "gate-approach"


func register() -> void:
	Situations.add(DEPOT_START, _enter_at.bind("Depot"),
			PackedStringArray(["route", "courier", "courier_grounded"]))
	Situations.add(GATE_APPROACH, _enter_at.bind("GateApproach"),
			PackedStringArray(["route", "courier", "courier_grounded", "gate", "gate_shape"]))


## Reload the route from scratch, then let the game place the courier: a situation is entered
## through the game's own transition, never by assigning a phase by hand.
func _enter_at(marker: String) -> void:
	var tree: SceneTree = Situations.get_tree()
	var main_scene: String = str(ProjectSettings.get_setting("application/run/main_scene", ""))
	if tree.change_scene_to_file(main_scene) != OK:
		push_error("courier_situations: cannot change to %s" % main_scene)
		return
	await tree.scene_changed
	var route: Node = tree.current_scene
	if route.has_method("start_at"):
		route.call("start_at", marker)
	var probe := Situations.probe
	probe.set_player(route.get_node_or_null(^"Courier"))
	probe.set_state(func() -> Variant: return _route_value("phase"))
	probe.count("parcels", func() -> int: return int(_route_value("parcels", 0)))
	probe.register("gateDist", _gate_distance)
	probe.ready_member("route", func() -> bool: return _route() != null and _route().is_node_ready())
	probe.ready_member("courier", func() -> bool: return _node("Courier") != null)
	probe.ready_member("courier_grounded", _courier_grounded)
	probe.ready_member("gate", func() -> bool: return _node("Gate") != null)
	probe.ready_member("gate_shape", _gate_shape_live)


func _route() -> Node:
	var scene: Node = Situations.get_tree().current_scene
	return scene if scene != null and is_instance_valid(scene) else null


func _node(node_name: String) -> Node:
	var route: Node = _route()
	return route.get_node_or_null(NodePath(node_name)) if route != null else null


func _route_value(property: String, fallback: Variant = null) -> Variant:
	var route: Node = _route()
	if route == null:
		return fallback
	var value: Variant = route.get(property)
	return value if value != null else fallback


func _courier_grounded() -> bool:
	var courier: CharacterBody2D = _node("Courier") as CharacterBody2D
	return courier != null and courier.is_on_floor()


func _gate_shape_live() -> bool:
	var shape: CollisionShape2D = _node("Gate/Shape") as CollisionShape2D
	return shape != null and not shape.disabled


func _gate_distance() -> Variant:
	var courier: Node2D = _node("Courier") as Node2D
	var gate: Node2D = _node("Gate") as Node2D
	if courier == null or gate == null:
		return null
	return gate.global_position.x - courier.global_position.x
