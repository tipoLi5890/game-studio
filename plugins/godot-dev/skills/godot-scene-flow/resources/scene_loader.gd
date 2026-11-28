extends Node
## A scene change behind a loading screen: a threaded load, progress while it runs, then
## change_scene_to_packed and a signal once the new scene is current.
##
## It must outlive the scene it replaces, so it lives under the root: register it as an autoload
## under a name the project chooses, or add it once from the boot scene
## (get_tree().root.add_child.call_deferred(loader)). It keeps working while the tree is paused.
##
##   loader.progress_changed.connect(func(_path: String, ratio: float) -> void: bar.value = ratio)
##   loader.scene_ready.connect(_on_route_ready)
##   loader.load_failed.connect(func(path: String, err: Error) -> void: push_error("%s: %s" % [path, error_string(err)]))
##   loader.change_scene("res://levels/rooftop_route.tscn")

signal progress_changed(path: String, ratio: float)
signal scene_ready(path: String, scene: Node)
signal load_failed(path: String, error: Error)

var loading_path: String = ""
var _progress: Array = []
var _waiting_for_change: bool = false


func _init() -> void:
	process_mode = Node.PROCESS_MODE_ALWAYS
	set_process(false)


func is_busy() -> bool:
	return not loading_path.is_empty()


## Starts the change and returns at once; the result arrives as scene_ready or load_failed.
## A missing path is refused here: a threaded request for it returns OK and only fails later.
func change_scene(path: String, use_sub_threads: bool = false) -> Error:
	if is_busy():
		return ERR_BUSY
	if not ResourceLoader.exists(path, "PackedScene"):
		load_failed.emit(path, ERR_FILE_NOT_FOUND)
		return ERR_FILE_NOT_FOUND
	var err: Error = ResourceLoader.load_threaded_request(path, "PackedScene", use_sub_threads)
	if err != OK:
		load_failed.emit(path, err)
		return err
	loading_path = path
	_progress.clear()
	set_process(true)
	return OK


func _process(_delta: float) -> void:
	if _waiting_for_change or loading_path.is_empty():
		return
	var status: ResourceLoader.ThreadLoadStatus = ResourceLoader.load_threaded_get_status(loading_path, _progress)
	match status:
		ResourceLoader.THREAD_LOAD_IN_PROGRESS:
			var ratio: float = _progress[0] if not _progress.is_empty() else 0.0
			progress_changed.emit(loading_path, ratio)
		ResourceLoader.THREAD_LOAD_LOADED:
			progress_changed.emit(loading_path, 1.0)
			var packed: PackedScene = ResourceLoader.load_threaded_get(loading_path) as PackedScene
			_finish_change(packed)
		_:
			_fail(ERR_CANT_OPEN)


func _finish_change(packed: PackedScene) -> void:
	if packed == null:
		_fail(ERR_INVALID_DATA)
		return
	var tree: SceneTree = get_tree()
	var err: Error = tree.change_scene_to_packed(packed)
	if err != OK:
		_fail(err)
		return
	# current_scene is null until the tree swaps the scene in; scene_changed marks that moment.
	_waiting_for_change = true
	await tree.scene_changed
	_waiting_for_change = false
	var path: String = loading_path
	loading_path = ""
	set_process(false)
	scene_ready.emit(path, tree.current_scene)


func _fail(err: Error) -> void:
	var path: String = loading_path
	loading_path = ""
	set_process(false)
	load_failed.emit(path, err)
