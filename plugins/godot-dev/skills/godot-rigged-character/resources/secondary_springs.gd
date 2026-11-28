extends Node
## Put this node in a rigged character's scene, as a child of the instanced model (or anywhere under
## it). On ready it finds the model's Skeleton3D, reads the character's secondary/2 file and, when
## given, its bone-names/1 file, and builds the spring chains with spring_chains.gd. The chains are
## built here, at runtime, because an import script's colliders lose their bone offsets when the
## imported scene is saved.
##
## secondary_file:  res:// path of `<name>.secondary.json` (secondary/2), copied beside the model
## bone_names_file: res:// path of the bone-names/1 file the BoneMap came from; needed when the
##                  secondary file names bones the retarget renamed (Head stays Head, Hand.L does not)

const SpringChains = preload("spring_chains.gd")

@export_file("*.json") var secondary_file: String = ""
@export_file("*.json") var bone_names_file: String = ""

var simulator: SpringBoneSimulator3D = null


func _ready() -> void:
	var host: Node = get_parent()
	var found: Array[Node] = host.find_children("*", "Skeleton3D", true, false) if host != null else []
	if found.is_empty():
		push_error("secondary_springs: no Skeleton3D under %s" % [host])
		return
	var spec: Dictionary = read_json(secondary_file)
	if String(spec.get("schema", "")) != "secondary/2":
		push_error("secondary_springs: %s is not a secondary/2 file" % secondary_file)
		return
	simulator = SpringChains.build(found[0], spec, read_names(bone_names_file), null)


## A bone-names/1 file (engine godot) as {role: engine bone, source bone: engine bone}; {} otherwise.
static func read_names(path: String) -> Dictionary:
	var doc: Dictionary = read_json(path)
	var out: Dictionary = {}
	if String(doc.get("schema", "")) != "bone-names/1" or String(doc.get("engine", "")) != "godot":
		return out
	for entry: Dictionary in doc.get("names", []):
		out[String(entry["role"])] = String(entry["engine"])
		out[String(entry["bone"])] = String(entry["engine"])
	return out


static func read_json(path: String) -> Dictionary:
	if path == "" or not FileAccess.file_exists(path):
		return {}
	var parsed: Variant = JSON.parse_string(FileAccess.get_file_as_string(path))
	return parsed if parsed is Dictionary else {}
