extends Node
## GameState: the run state that outlives a scene change, registered as the autoload `GameState`.
## It holds data and emits signals. It never changes scenes, plays sound or draws UI: those belong
## to the scenes that listen. Save and load go through to_save() / from_save(), which speak plain
## JSON types only (String, float, bool, Array, Dictionary), so a save stays readable and diffable.
# godot-check: autoload GameState

signal parcels_changed(delivered: int)
signal checkpoint_reached(scene_path: String, marker: StringName)
signal run_reset

## Bump when to_save() changes shape, and add the step to migrate_step().
const SAVE_VERSION: int = 2

var route_id: StringName = &"rooftop_route"
var parcels_delivered: int = 0
var checkpoint_scene: String = ""
var checkpoint_marker: StringName = &""


func reset_run() -> void:
	route_id = &"rooftop_route"
	parcels_delivered = 0
	checkpoint_scene = ""
	checkpoint_marker = &""
	run_reset.emit()


func deliver_parcel(count: int = 1) -> void:
	parcels_delivered += count
	parcels_changed.emit(parcels_delivered)


## Records the marker (a Marker2D or Marker3D name in that scene) to respawn at. A name, not a
## position: the level can move the marker without invalidating old saves.
func reach_checkpoint(scene_path: String, marker: StringName) -> void:
	checkpoint_scene = scene_path
	checkpoint_marker = marker
	checkpoint_reached.emit(scene_path, marker)


func has_checkpoint() -> bool:
	return not checkpoint_scene.is_empty() and checkpoint_marker != &""


## The checkpoint marker inside scene_root, or null when this scene holds no such marker.
func respawn_point(scene_root: Node) -> Node:
	if not has_checkpoint() or scene_root == null:
		return null
	if scene_root.scene_file_path != checkpoint_scene:
		return null
	return scene_root.find_child(String(checkpoint_marker), true, false)


func to_save() -> Dictionary:
	return {
		"route_id": String(route_id),
		"parcels_delivered": parcels_delivered,
		"checkpoint": {"scene": checkpoint_scene, "marker": String(checkpoint_marker)},
	}


## Applies a save written by to_save() at SAVE_VERSION. JSON gives every number back as a float,
## so each field is converted here, at the one edge where the types are known.
func from_save(data: Dictionary) -> Error:
	var checkpoint: Variant = data.get("checkpoint", {})
	var delivered: Variant = data.get("parcels_delivered")
	if not (data.get("route_id") is String and (delivered is float or delivered is int)
			and checkpoint is Dictionary):
		return ERR_INVALID_DATA
	var cp: Dictionary = checkpoint
	var count: float = delivered   # a typed local takes the Variant; int() then gets a float
	route_id = StringName(str(data["route_id"]))
	parcels_delivered = int(count)
	checkpoint_scene = str(cp.get("scene", ""))
	checkpoint_marker = StringName(str(cp.get("marker", "")))
	parcels_changed.emit(parcels_delivered)
	return OK


## One migration step: data saved at from_version in, the same data at from_version + 1 out.
## Version 1 kept the checkpoint as two flat keys; version 2 nests it.
static func migrate_step(data: Dictionary, from_version: int) -> Dictionary:
	var out: Dictionary = data.duplicate(true)
	if from_version == 1:
		out["checkpoint"] = {"scene": out.get("checkpoint_scene", ""), "marker": out.get("checkpoint_marker", "")}
		out.erase("checkpoint_scene")
		out.erase("checkpoint_marker")
	return out
