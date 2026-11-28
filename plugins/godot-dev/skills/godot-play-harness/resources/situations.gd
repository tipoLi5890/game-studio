extends Node
# godot-check: autoload Situations
## Boot into a named moment from the command line, wait until that moment really exists, and run
## a journey. Register this script as the autoload `Situations`.
##
## Arguments after `--` (read with OS.get_cmdline_user_args):
##   --situation=ID        enter situation ID once the game has started (a person, a screenshot)
##   --journey=RES_PATH    load that Node script under this autoload and let it drive the run
##   --journey-out=DIR     where timelines go (default user://journeys)
##   --seed=N, --capture   read by journeys through arg() and flag()
##
## The game's situations come from the script named by the project setting
## `harness/situations_script`: Situations creates it once and calls its register().

const GameProbe := preload("game_probe.gd")
const JourneyRecorder := preload("journey_recorder.gd")
const PROVIDER_SETTING := "harness/situations_script"

signal situation_ready(id: String)
signal situation_failed(id: String, missing: PackedStringArray)

var probe: GameProbe = GameProbe.new()
var args: Dictionary[String, String] = {}
var current: String = ""

var _situations: Dictionary[String, Dictionary] = {}
var _provider: Object = null
var _journey: Node = null


func _ready() -> void:
	process_mode = Node.PROCESS_MODE_ALWAYS
	for raw: String in OS.get_cmdline_user_args():
		if raw.begins_with("--"):
			var body: String = raw.substr(2)
			var eq: int = body.find("=")
			if eq < 0:
				args[body] = "true"
			else:
				args[body.substr(0, eq)] = body.substr(eq + 1)
	_load_provider()
	_boot.call_deferred()


func _process(delta: float) -> void:
	if not get_tree().paused:
		probe.tick(delta)


## The value of `--name=value` after `--`, or `fallback`.
func arg(name: String, fallback: String = "") -> String:
	return args.get(name, fallback)


## True when `--name` (or `--name=true`) was passed after `--`.
func flag(name: String) -> bool:
	return args.get(name, "false") == "true"


## Declare a situation. `enter` performs the game's own transition into the moment (it may
## await); `members` are probe readiness members that must all be true before the moment counts.
func add(id: String, enter: Callable, members: PackedStringArray, timeout_s: float = 10.0) -> void:
	_situations[id] = {"enter": enter, "members": members, "timeout": timeout_s}


func ids() -> PackedStringArray:
	var out: PackedStringArray = []
	for id: String in _situations:
		out.append(id)
	return out


## Enter a situation and wait until every readiness member is true. The wait ends after
## timeout_s seconds of wall clock or timeout_s x physics ticks per second frames, whichever
## comes first: under --fixed-fps frames run far faster than the clock, and a wall-clock wait
## alone would outlast the --quit-after backstop. Prints `[SITUATION] READY id frames=N` or
## `[SITUATION] TIMEOUT id not ready after N frames (S s): missing members`.
func enter(id: String) -> bool:
	if not _situations.has(id):
		print("[SITUATION] UNKNOWN %s (known: %s)" % [id, ", ".join(ids())])
		situation_failed.emit(id, PackedStringArray())
		return false
	var entry: Dictionary = _situations[id]
	var members: PackedStringArray = entry["members"]
	var timeout_s: float = entry["timeout"]
	var max_frames: int = maxi(1, int(timeout_s * Engine.physics_ticks_per_second))
	current = id
	probe.situation = id
	var enter_call: Callable = entry["enter"]
	await enter_call.call()
	var start_usec: int = Time.get_ticks_usec()
	var frames: int = 0
	while true:
		var still: PackedStringArray = probe.missing(members)
		if still.is_empty() and not members.is_empty():
			print("[SITUATION] READY %s frames=%d" % [id, frames])
			situation_ready.emit(id)
			return true
		var waited: float = float(Time.get_ticks_usec() - start_usec) / 1000000.0
		if waited > timeout_s or frames >= max_frames:
			var named: String = ", ".join(still) if not members.is_empty() else "no readiness members declared"
			print("[SITUATION] TIMEOUT %s not ready after %d frames (%.1fs): %s" % [id, frames, waited, named])
			situation_failed.emit(id, still)
			return false
		await get_tree().process_frame
		frames += 1
	return false


## A recorder with its meta line written, for a journey. `params` gains the seed when one was
## passed. Returns null (after an ERROR line) when the file cannot be written.
func open_journey(journey_id: String, situation_id: String, params: Dictionary = {}) -> JourneyRecorder:
	var all_params: Dictionary = params.duplicate()
	if args.has("seed"):
		all_params["seed"] = args["seed"]
	var recorder: JourneyRecorder = JourneyRecorder.new()
	if recorder.open(arg("journey-out", "user://journeys"), journey_id, situation_id, all_params) != OK:
		return null
	return recorder


## Close the timeline, print each violation and the sentinel, and quit: 0 clean, 1 violations.
func finish_journey(recorder: JourneyRecorder, violations: PackedStringArray) -> void:
	for v: String in violations:
		print("[JOURNEY] VIOLATION %s" % v)
	var journey_id: String = "?"
	var samples: int = 0
	var timeline: String = ""
	if recorder != null:
		recorder.close()
		journey_id = recorder.journey
		samples = recorder.samples
		timeline = recorder.path
	print("[JOURNEY] %s samples=%d violations=%d" % [journey_id, samples, violations.size()])
	print("JOURNEY_DONE journey=%s samples=%d violations=%d timeline=%s" % [journey_id, samples, violations.size(), timeline])
	get_tree().quit(0 if violations.is_empty() else 1)


func _load_provider() -> void:
	var provider_path: String = str(ProjectSettings.get_setting(PROVIDER_SETTING, ""))
	if provider_path.is_empty():
		return
	var script: GDScript = load(provider_path) as GDScript
	if script == null:
		push_error("Situations: %s names %s, which did not load" % [PROVIDER_SETTING, provider_path])
		return
	_provider = script.new()
	if not _provider.has_method("register"):
		push_error("Situations: %s has no register()" % provider_path)
		return
	_provider.call("register")


func _boot() -> void:
	var journey_path: String = arg("journey")
	if not journey_path.is_empty():
		var script: GDScript = load(journey_path) as GDScript
		if script == null:
			push_error("Situations: --journey=%s did not load" % journey_path)
			get_tree().quit(3)
			return
		_journey = script.new() as Node
		if _journey == null:
			push_error("Situations: --journey=%s is not a Node script" % journey_path)
			get_tree().quit(3)
			return
		_journey.name = "Journey"
		add_child(_journey)
		return
	var situation: String = arg("situation")
	if not situation.is_empty():
		await enter(situation)
