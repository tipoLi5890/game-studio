extends RefCounted
## Versioned save slots in one folder (default user://saves).
##
##   const SaveStore = preload("save_store.gd")
##   var store: SaveStore = SaveStore.new()
##   store.save_json("slot1", GameState.SAVE_VERSION, GameState.to_save())
##   var data: Dictionary = store.load_json("slot1", GameState.SAVE_VERSION, GameState.migrate_step)
##   if data.is_empty(): push_warning(store.last_message)
##
## JSON route: an envelope {"version", "saved_unix", "data"} written to a temporary file and renamed
## over the slot, so a crash mid-write leaves the previous save. Older versions are migrated one
## step at a time; a newer version is refused. The Resource route (save_resource / load_resource)
## keeps engine types, but loading a .tres runs any script inside it: use it only for files this
## game wrote on this machine, never for a save a player can swap or share.

var base_dir: String
var last_error: Error = OK
var last_message: String = ""


func _init(dir: String = "user://saves") -> void:
	base_dir = dir


func slot_path(slot: String, extension: String = "json") -> String:
	return base_dir.path_join("%s.%s" % [slot, extension])


func save_json(slot: String, version: int, data: Dictionary) -> Error:
	if not _valid_slot(slot) or _ensure_dir() != OK:
		return last_error
	var envelope: Dictionary = {"version": version, "saved_unix": int(Time.get_unix_time_from_system()), "data": data}
	var path: String = slot_path(slot)
	var tmp: String = path + ".tmp"
	var file: FileAccess = FileAccess.open(tmp, FileAccess.WRITE)
	if file == null:
		return _fail(FileAccess.get_open_error(), "cannot write %s" % tmp)
	var stored: bool = file.store_string(JSON.stringify(envelope, "\t"))
	file.close()
	if not stored:
		return _fail(ERR_FILE_CANT_WRITE, "short write to %s" % tmp)
	var err: Error = DirAccess.rename_absolute(tmp, path)
	if err != OK:
		return _fail(err, "cannot move %s over %s" % [tmp, path])
	return _ok()


## The slot's data at current_version, or {} with last_error and last_message set.
## migrate is called as migrate.call(data, from_version) -> Dictionary, once per version step.
func load_json(slot: String, current_version: int, migrate: Callable = Callable()) -> Dictionary:
	if not _valid_slot(slot):
		return {}
	var path: String = slot_path(slot)
	if not FileAccess.file_exists(path):
		_fail(ERR_FILE_NOT_FOUND, "no save at %s" % path)
		return {}
	var json: JSON = JSON.new()
	if json.parse(FileAccess.get_file_as_string(path)) != OK:
		_fail(ERR_PARSE_ERROR, "%s line %d: %s" % [path, json.get_error_line(), json.get_error_message()])
		return {}
	var envelope: Variant = json.data
	var env: Dictionary = envelope if envelope is Dictionary else {}
	if not (env.get("data") is Dictionary and env.get("version") is float):
		_fail(ERR_INVALID_DATA, "%s is not a save envelope (version, data)" % path)
		return {}
	var stamped: float = env["version"]   # JSON numbers come back as float
	var version: int = int(stamped)
	var data: Dictionary = env["data"]
	if version > current_version:
		_fail(ERR_INVALID_DATA, "%s is version %d, newer than this build's %d" % [path, version, current_version])
		return {}
	while version < current_version:
		if not migrate.is_valid():
			_fail(ERR_INVALID_DATA, "%s is version %d and no migration was given" % [path, version])
			return {}
		data = migrate.call(data, version)
		version += 1
	_ok()
	return data


func save_resource(slot: String, resource: Resource) -> Error:
	if not _valid_slot(slot) or _ensure_dir() != OK:
		return last_error
	var err: Error = ResourceSaver.save(resource, slot_path(slot, "tres"))
	return _ok() if err == OK else _fail(err, "ResourceSaver.save failed for %s" % slot_path(slot, "tres"))


## Always reads the file: the default cache mode returns the instance already in memory while
## anything still holds it, which is the save from before the last write.
func load_resource(slot: String) -> Resource:
	if not _valid_slot(slot):
		return null
	var path: String = slot_path(slot, "tres")
	if not FileAccess.file_exists(path):
		_fail(ERR_FILE_NOT_FOUND, "no save at %s" % path)
		return null
	var res: Resource = ResourceLoader.load(path, "", ResourceLoader.CACHE_MODE_IGNORE)
	if res == null:
		_fail(ERR_FILE_CORRUPT, "cannot load %s" % path)
		return null
	_ok()
	return res


func has_slot(slot: String) -> bool:
	return FileAccess.file_exists(slot_path(slot)) or FileAccess.file_exists(slot_path(slot, "tres"))


func delete_slot(slot: String) -> Error:
	if not _valid_slot(slot):
		return last_error
	for ext: String in ["json", "tres"]:
		if FileAccess.file_exists(slot_path(slot, ext)):
			var err: Error = DirAccess.remove_absolute(slot_path(slot, ext))
			if err != OK:
				return _fail(err, "cannot delete %s" % slot_path(slot, ext))
	return _ok()


func _valid_slot(slot: String) -> bool:
	if slot.is_valid_filename() and not slot.contains("."):
		return true
	_fail(ERR_INVALID_PARAMETER, "slot %s is not a plain file name" % slot)
	return false


func _ensure_dir() -> Error:
	if DirAccess.dir_exists_absolute(base_dir):
		return OK
	var err: Error = DirAccess.make_dir_recursive_absolute(base_dir)
	return OK if err == OK else _fail(err, "cannot create %s" % base_dir)


func _ok() -> Error:
	last_error = OK
	last_message = ""
	return OK


func _fail(err: Error, message: String) -> Error:
	last_error = err
	last_message = message
	return err
