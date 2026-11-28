extends SceneTree
## Sample one scene's frame time and Performance monitors over a window of frames, and write the
## window as JSON (format perf-window/1, read by scripts/compare_runs.py). Run it with -s:
##
##   godot --headless -l en --path . --fixed-fps 60 --quit-after 1400 -s res://perf/perf_sampler.gd -- \
##       --scene=res://rooftop_route.tscn --warmup=120 --frames=600 --out=/tmp/perf/before.json --label=before
##
## frame_usec is the wall time between two process frames, measured here with Time.get_ticks_usec().
## Under --fixed-fps the loop is not throttled, so it is what a frame costs the CPU; in a real-time
## run it includes the wait for the next frame. The engine's time monitors (TIME_FPS, TIME_PROCESS,
## TIME_PHYSICS_PROCESS) refresh once per wall-clock second and TIME_PROCESS holds the slowest
## frame of that second, so they say little about a window shorter than a few seconds of wall time.
##
## Prints PERF_DONE frames=N wall_s=S out=PATH and quits 0, or PERF_ERROR <why> and quits 2.
## A SceneTree script cannot name autoloads; the scene's own scripts can.

const MONITORS: Dictionary = {
	"time_fps": Performance.TIME_FPS,
	"time_process": Performance.TIME_PROCESS,
	"time_physics_process": Performance.TIME_PHYSICS_PROCESS,
	"memory_static": Performance.MEMORY_STATIC,
	"object_count": Performance.OBJECT_COUNT,
	"object_resource_count": Performance.OBJECT_RESOURCE_COUNT,
	"object_node_count": Performance.OBJECT_NODE_COUNT,
	"object_orphan_node_count": Performance.OBJECT_ORPHAN_NODE_COUNT,
	"render_total_objects_in_frame": Performance.RENDER_TOTAL_OBJECTS_IN_FRAME,
	"render_total_primitives_in_frame": Performance.RENDER_TOTAL_PRIMITIVES_IN_FRAME,
	"render_total_draw_calls_in_frame": Performance.RENDER_TOTAL_DRAW_CALLS_IN_FRAME,
	"render_video_mem_used": Performance.RENDER_VIDEO_MEM_USED,
	"physics_2d_active_objects": Performance.PHYSICS_2D_ACTIVE_OBJECTS,
	"physics_3d_active_objects": Performance.PHYSICS_3D_ACTIVE_OBJECTS,
}
const UNITS: Dictionary = {
	"frame_usec": "usec",
	"time_fps": "frames/s",
	"time_process": "s",
	"time_physics_process": "s",
	"memory_static": "bytes",
	"render_video_mem_used": "bytes",
}


func _initialize() -> void:
	var opts: Dictionary = _options()
	var scene_path: String = opts.get("scene", str(ProjectSettings.get_setting("application/run/main_scene", "")))
	var out_path: String = opts.get("out", "")
	var warmup: int = int(opts.get("warmup", "120"))
	var frames: int = int(opts.get("frames", "600"))
	if out_path.is_empty() or frames < 1:
		_fail("pass --out=PATH and --frames=N (N >= 1) after --")
		return
	var packed: PackedScene = load(scene_path) as PackedScene if not scene_path.is_empty() else null
	if packed == null:
		_fail("cannot load the scene %s" % scene_path)
		return
	await process_frame
	var scene: Node = packed.instantiate()
	root.add_child(scene)
	current_scene = scene
	for i: int in warmup:
		await process_frame
	var series: Dictionary = {"frame_usec": []}
	for name: String in MONITORS:
		series[name] = []
	var custom_ids: Array[StringName] = Performance.get_custom_monitor_names()
	for id: StringName in custom_ids:
		series["custom:" + String(id)] = []
	var start: int = Time.get_ticks_usec()
	var last: int = start
	var deltas: Dictionary = {}
	for i: int in frames:
		await process_frame
		var now: int = Time.get_ticks_usec()
		(series["frame_usec"] as Array).append(now - last)
		last = now
		deltas[snappedf(root.get_process_delta_time(), 0.000001)] = true
		for name: String in MONITORS:
			(series[name] as Array).append(Performance.get_monitor(MONITORS[name]))
		for id: StringName in custom_ids:
			var value: Variant = Performance.get_custom_monitor(id) if Performance.has_custom_monitor(id) else null
			(series["custom:" + String(id)] as Array).append(value if value is int or value is float else null)
	var wall_s: float = float(Time.get_ticks_usec() - start) / 1000000.0
	var info: Dictionary = Engine.get_version_info()
	var window: Dictionary = {
		"format": "perf-window/1",
		"label": opts.get("label", ""),
		"scene": scene_path,
		"frames": frames,
		"warmup": warmup,
		"wall_s": snappedf(wall_s, 0.0001),
		"display": DisplayServer.get_name(),
		"fixed_fps": _fixed_fps(deltas),
		"engine": {"name": "godot", "version": "%d.%d.%d.%s" % [info["major"], info["minor"], info["patch"], info["status"]]},
		"units": UNITS,
		"series": series,
	}
	DirAccess.make_dir_recursive_absolute(out_path.get_base_dir())
	var file: FileAccess = FileAccess.open(out_path, FileAccess.WRITE)
	if file == null:
		_fail("cannot write %s (error %d)" % [out_path, FileAccess.get_open_error()])
		return
	file.store_string(JSON.stringify(window, "", false))
	file.close()
	scene.queue_free()
	await process_frame
	print("PERF_DONE frames=%d wall_s=%.4f out=%s" % [frames, wall_s, out_path])
	quit(0)


func _options() -> Dictionary:
	var out: Dictionary = {}
	for raw: String in OS.get_cmdline_user_args():
		if raw.begins_with("--") and raw.find("=") > 2:
			out[raw.substr(2, raw.find("=") - 2)] = raw.substr(raw.find("=") + 1)
	return out


## The --fixed-fps rate, read from the deltas: one constant delta is a fixed step (the engine does
## not list its own options in OS.get_cmdline_args()); 0 means a real-time run.
func _fixed_fps(deltas: Dictionary) -> int:
	if deltas.size() != 1:
		return 0
	var delta: float = deltas.keys()[0]
	return roundi(1.0 / delta) if delta > 0.0 else 0


func _fail(why: String) -> void:
	print("PERF_ERROR %s" % why)
	quit(2)
