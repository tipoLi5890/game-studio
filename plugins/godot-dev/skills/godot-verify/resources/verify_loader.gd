extends SceneTree
## Loads every file named in a list, in the project's own context, and reports each one.
##
##   godot --headless -l en --path PROJECT --quit-after 300 -s /abs/verify_loader.gd -- /abs/list.txt
##
## The list holds one res:// path per line (.gd .tscn .scn .tres .res .gdshader). Autoloads and
## class_name resolve here, unlike single-file --check-only. A Logger pins each engine error to the
## file being loaded; a scene is also instantiated and freed (its nodes' _init runs, _ready does
## not); a shader is compiled, which load() alone does not do. Prints one line per file and then
## the sentinel. A run that does not print the sentinel has no verdict. The script stays clean with
## every GDScript warning raised to an error, since it compiles under the project's settings.

class ErrorTap extends Logger:
	var lines: Array[String] = []
	var mutex: Mutex = Mutex.new()

	func _log_error(function: String, file: String, line: int, code: String, rationale: String,
			_editor_notify: bool, error_type: int, _script_backtraces: Array[ScriptBacktrace]) -> void:
		var kinds: Array[String] = ["ERROR", "WARNING", "SCRIPT ERROR", "SHADER ERROR"]
		var kind: String = kinds[error_type] if error_type >= 0 and error_type < kinds.size() else "ERROR"
		var text: String = rationale if not rationale.is_empty() else code
		mutex.lock()
		lines.append("%s: %s (%s:%d %s)" % [kind, text, file, line, function])
		mutex.unlock()

	func take() -> Array[String]:
		mutex.lock()
		var out: Array[String] = lines.duplicate()
		lines.clear()
		mutex.unlock()
		return out

	func clear() -> void:
		mutex.lock()
		lines.clear()
		mutex.unlock()


func _initialize() -> void:
	var args: PackedStringArray = OS.get_cmdline_user_args()
	if args.is_empty() or not FileAccess.file_exists(args[0]):
		print("GODOT_VERIFY_DONE stage=load status=no-list files=0 bad=0")
		quit(1)
		return
	var paths: PackedStringArray = FileAccess.get_file_as_string(args[0]).split("\n", false)
	var tap: ErrorTap = ErrorTap.new()
	OS.add_logger(tap)
	var bad: int = 0
	for path: String in paths:
		tap.clear()
		var note: String = ""
		var res: Resource = ResourceLoader.load(path)
		if res == null:
			note = "load() returned null"
		elif res is PackedScene:
			var node: Node = (res as PackedScene).instantiate()
			if node == null:
				note = "instantiate() returned null"
			else:
				node.free()
		elif res is Shader:
			var _uniforms: Array = (res as Shader).get_shader_uniform_list()
		var errors: Array[String] = tap.take()
		if not note.is_empty():
			errors.push_front(note)
		if errors.is_empty():
			print("GODOT_VERIFY_LOAD OK ", path)
		else:
			bad += 1
			print("GODOT_VERIFY_LOAD BAD ", path, " :: ", " || ".join(errors))
	OS.remove_logger(tap)
	print("GODOT_VERIFY_DONE stage=load status=ran files=%d bad=%d" % [paths.size(), bad])
	quit(0)
