extends SceneTree
## Builds two scenes from code and saves them as text: parcel_token.tscn (an Area2D pickup with
## its own collision shape) and depot.tscn, which instances it twice, overrides one instance,
## and keeps one signal connection. Then it re-reads each saved file and checks that every node
## meant to be saved is in it: the usual builder bug is a node with no owner, which is dropped.
##
##   godot --headless --path PROJECT --quit-after 600 -s res://tools/build_scene.gd -- res://levels/depot
##
## The argument is the output folder: a res:// or user:// path, or a path relative to this
## script's folder. It prints one BUILD_SCENE SAVED line per file and BUILD_SCENE_DONE saved=2,
## and quits 0; on any failure a BUILD_SCENE FAIL line and quit 1.
# godot-check: run-script -- built

const PARCEL_FILE: String = "parcel_token.tscn"
const DEPOT_FILE: String = "depot.tscn"


func _initialize() -> void:
	var args: PackedStringArray = OS.get_cmdline_user_args()
	if args.size() != 1:
		print("BUILD_SCENE FAIL usage: -s build_scene.gd -- OUTPUT_FOLDER")
		quit(1)
		return
	var out_dir: String = args[0]
	if not (out_dir.begins_with("res://") or out_dir.begins_with("user://")):
		var this_script: Script = get_script()
		out_dir = this_script.resource_path.get_base_dir().path_join(out_dir)
	var err: Error = DirAccess.make_dir_recursive_absolute(out_dir)
	if err != OK:
		print("BUILD_SCENE FAIL cannot create %s: %s" % [out_dir, error_string(err)])
		quit(1)
		return
	var parcel_path: String = out_dir.path_join(PARCEL_FILE)
	var depot_path: String = out_dir.path_join(DEPOT_FILE)
	if not _save(_build_parcel(), parcel_path, 2):
		quit(1)
		return
	var parcel_scene: PackedScene = ResourceLoader.load(parcel_path, "PackedScene", ResourceLoader.CACHE_MODE_IGNORE) as PackedScene
	if parcel_scene == null:
		print("BUILD_SCENE FAIL %s does not load back" % parcel_path)
		quit(1)
		return
	# Depot, Spawn, Parcels, ParcelA, ParcelB, Gate, GateShape: 7 saved nodes. The instance
	# children (each Shape) belong to parcel_token.tscn and are not written again.
	if not _save(_build_depot(parcel_scene), depot_path, 7):
		quit(1)
		return
	print("BUILD_SCENE_DONE saved=2")
	quit(0)


func _build_parcel() -> Node:
	var parcel: Area2D = Area2D.new()
	parcel.name = "Parcel"
	var shape: CollisionShape2D = CollisionShape2D.new()
	shape.name = "Shape"
	var circle: CircleShape2D = CircleShape2D.new()
	circle.radius = 12.0
	shape.shape = circle           # saved as a [sub_resource] inside the scene file
	_add(parcel, shape, parcel)
	return parcel


func _build_depot(parcel_scene: PackedScene) -> Node:
	var depot: Node2D = Node2D.new()
	depot.name = "Depot"
	var spawn: Marker2D = Marker2D.new()
	spawn.name = "Spawn"
	spawn.unique_name_in_owner = true    # reachable as %Spawn from any script in this scene
	_add(depot, spawn, depot)
	var parcels: Node2D = Node2D.new()
	parcels.name = "Parcels"
	_add(depot, parcels, depot)
	for i: int in 2:
		var token: Area2D = parcel_scene.instantiate() as Area2D
		token.name = "Parcel" + ["A", "B"][i]
		token.position = Vector2(96.0 * (i + 1), 0.0)   # written as an override on the instance line
		_add(parcels, token, depot)
		# Picking a parcel removes it: the connection is saved only with CONNECT_PERSIST.
		token.body_entered.connect(token.queue_free.unbind(1), CONNECT_PERSIST)
	var gate: StaticBody2D = StaticBody2D.new()
	gate.name = "Gate"
	gate.position = Vector2(320, 0)
	_add(depot, gate, depot)
	var gate_shape: CollisionShape2D = CollisionShape2D.new()
	gate_shape.name = "GateShape"
	var rect: RectangleShape2D = RectangleShape2D.new()
	rect.size = Vector2(16, 96)
	gate_shape.shape = rect
	_add(gate, gate_shape, depot)
	# A node with no owner is a runtime helper: PackedScene.pack leaves it out of the file.
	var debug_label: Label = Label.new()
	debug_label.name = "DebugLabel"
	depot.add_child(debug_label)
	return depot


## add_child first, then owner: the owner must already be an ancestor, or set_owner fails.
func _add(parent: Node, child: Node, owner_node: Node) -> void:
	parent.add_child(child)
	child.owner = owner_node


func _save(root_node: Node, path: String, expected_nodes: int) -> bool:
	var packed: PackedScene = PackedScene.new()
	var err: Error = packed.pack(root_node)
	root_node.free()
	if err != OK:
		print("BUILD_SCENE FAIL pack %s: %s" % [path, error_string(err)])
		return false
	err = ResourceSaver.save(packed, path)
	if err != OK:
		print("BUILD_SCENE FAIL save %s: %s" % [path, error_string(err)])
		return false
	var reread: PackedScene = ResourceLoader.load(path, "PackedScene", ResourceLoader.CACHE_MODE_IGNORE) as PackedScene
	var count: int = reread.get_state().get_node_count() if reread != null else -1
	if count != expected_nodes:
		print("BUILD_SCENE FAIL %s holds %d nodes, expected %d (a node without an owner is not saved)" % [path, count, expected_nodes])
		return false
	print("BUILD_SCENE SAVED %s nodes=%d" % [path, count])
	return true
