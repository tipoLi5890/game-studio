extends SceneTree
## A unit test runner with no add-on. Copy it and test_case.gd into res://tests/, then:
##
##   godot --headless -l en --path PROJECT --fixed-fps 60 --quit-after 100000 \
##       -s res://tests/run_tests.gd -- res://tests [--match TEXT] [--frames N]
##
## Finds every test_*.gd under the folder (sub-folders too), and calls each method whose name
## starts with test_ on a fresh instance, passing the checker (test_case.gd) when the method
## takes one argument. A test may await; it gets N frames (default 600) to finish. A Logger
## catches every error raised during a test, so a runtime error or a failed assert() inside a
## test is that test's ERROR and the run goes on. Prints one TEST line per test and then
##   TESTS_DONE passed=P failed=F errors=E tests=T files=N
## and quits 0 only when every test passed and at least one ran. A run that does not print
## TESTS_DONE has no verdict. Clean with every GDScript warning raised to an error.
# godot-check: run-script -- ../templates

const TestCase = preload("test_case.gd")


class ErrorTap extends Logger:
	var lines: Array[String] = []
	var mutex: Mutex = Mutex.new()

	func _log_error(function: String, file: String, line: int, code: String, rationale: String,
			_editor_notify: bool, error_type: int, _script_backtraces: Array[ScriptBacktrace]) -> void:
		var kinds: Array[String] = ["ERROR", "WARNING", "SCRIPT ERROR", "SHADER ERROR"]
		var kind: String = kinds[error_type] if error_type >= 0 and error_type < kinds.size() else "ERROR"
		mutex.lock()
		lines.append("%s: %s (%s:%d %s)" % [kind, rationale if not rationale.is_empty() else code,
				file, line, function])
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


var _tap: ErrorTap = ErrorTap.new()


func _initialize() -> void:
	var folder: String = "res://tests"
	var match_text: String = ""
	var budget: int = 600
	var args: PackedStringArray = OS.get_cmdline_user_args()
	var i: int = 0
	while i < args.size():
		if args[i] == "--match" and i + 1 < args.size():
			match_text = args[i + 1]
			i += 1
		elif args[i] == "--frames" and i + 1 < args.size() and args[i + 1].is_valid_int():
			budget = args[i + 1].to_int()
			i += 1
		else:
			folder = args[i]
		i += 1
	folder = folder.simplify_path()

	OS.add_logger(_tap)
	var runner: Script = get_script()
	var checker: Script = TestCase
	var skip: Array[String] = [runner.resource_path, checker.resource_path]
	var files: Array[String] = _find(folder, skip)
	files.sort()
	var passed: int = 0
	var failed: int = 0
	var errored: int = 0
	for path: String in files:
		_tap.clear()
		var script: GDScript = load(path) as GDScript
		var load_errors: Array[String] = _tap.take()
		if script == null or not load_errors.is_empty() or not script.can_instantiate():
			errored += 1
			print("TEST ERROR ", path, " :: does not load :: ", " || ".join(load_errors))
			continue
		var seen: Dictionary[String, bool] = {}
		for method: Dictionary in script.get_script_method_list():
			var name: String = method["name"]
			if not name.begins_with("test_") or seen.has(name):
				continue
			seen[name] = true
			var id: String = "%s::%s" % [path, name]
			if not match_text.is_empty() and not id.contains(match_text):
				continue
			var method_args: Array = method["args"]
			var outcome: String = await _run_one(script, name, method_args.size(), budget, id)
			match outcome:
				"PASS":
					passed += 1
				"FAIL":
					failed += 1
				_:
					errored += 1
	OS.remove_logger(_tap)
	var total: int = passed + failed + errored
	print("TESTS_DONE passed=%d failed=%d errors=%d tests=%d files=%d" % [passed, failed, errored, total, files.size()])
	quit(0 if failed == 0 and errored == 0 and passed > 0 else 1)


func _run_one(script: GDScript, name: String, arg_count: int, budget: int, id: String) -> String:
	print("TEST START ", id)
	var t: TestCase = TestCase.new()
	t.tree = self
	var case: Object = script.new()
	var state: Dictionary[String, bool] = {"done": false}
	_tap.clear()
	@warning_ignore("missing_await")    # started, not awaited: the loop below gives it a frame budget
	_call(case, name, t if arg_count > 0 else null, state)
	var waited: int = 0
	while not state["done"] and waited < budget:
		await process_frame
		waited += 1
	var errors: Array[String] = _tap.take()
	t.cleanup()
	if case is Node and is_instance_valid(case):
		(case as Node).free()
	if not state["done"]:
		print("TEST ERROR ", id, " :: did not finish within ", budget, " frames")
		return "ERROR"
	if not errors.is_empty():
		print("TEST ERROR ", id, " :: ", " || ".join(errors))
		return "ERROR"
	if not t.failures.is_empty():
		print("TEST FAIL ", id, " :: ", " || ".join(t.failures))
		return "FAIL"
	print("TEST PASS ", id)
	return "PASS"


func _call(case: Object, name: String, t: TestCase, state: Dictionary[String, bool]) -> void:
	if t == null:
		await case.call(name)
	else:
		await case.call(name, t)
	state["done"] = true


func _find(folder: String, skip: Array[String]) -> Array[String]:
	var out: Array[String] = []
	var dir: DirAccess = DirAccess.open(folder)
	if dir == null:
		return out
	for sub: String in dir.get_directories():
		if not sub.begins_with("."):
			out.append_array(_find(folder.path_join(sub), skip))
	for file: String in dir.get_files():
		var path: String = folder.path_join(file)
		if file.begins_with("test_") and file.ends_with(".gd") and not path in skip:
			out.append(path)
	return out
