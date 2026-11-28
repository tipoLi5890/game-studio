extends SceneTree
## Runs one scene as the current scene for N frames, then prints the sentinel and quits.
##
##   godot --headless -l en --path PROJECT --fixed-fps 60 --quit-after 360 \
##       -s /abs/scene_runner.gd -- res://rooftop_route.tscn 60
##
## The scene's _ready runs inside add_child(); a runtime error there returns control here, so the
## run goes on and the error is judged from the output. A scene that quits the tree by itself is
## reported by _finalize() with the frames it reached. No sentinel means no verdict.

var _path: String = ""
var _wanted: int = 0
var _seen: int = 0
var _done: bool = false


func _initialize() -> void:
	var args: PackedStringArray = OS.get_cmdline_user_args()
	if args.size() < 2 or not args[1].is_valid_int():
		_finish("bad-args")
		quit(1)
		return
	_path = args[0]
	_wanted = args[1].to_int()
	var packed: PackedScene = load(_path) as PackedScene
	if packed == null:
		_finish("not-a-scene")
		quit(0)
		return
	var node: Node = packed.instantiate()
	if node == null:
		_finish("not-instantiated")
		quit(0)
		return
	root.add_child(node)
	current_scene = node
	for i: int in _wanted:
		await process_frame
		_seen += 1
	_finish("ran")
	quit(0)


func _finish(status: String) -> void:
	_done = true
	print("GODOT_VERIFY_DONE stage=scene status=%s frames=%d/%d path=%s" % [status, _seen, _wanted, _path])


func _finalize() -> void:
	if not _done:
		print("GODOT_VERIFY_DONE stage=scene status=quit-early frames=%d/%d path=%s" % [_seen, _wanted, _path])
