extends RefCounted
## Writes one journey's timeline.jsonl in the timeline/1 contract: a meta line first, one line
## per sample, and an end line from close(). Every line is flushed as it is written, so a run that
## hangs or crashes keeps what it recorded and has no end line, which is how a reader tells an
## unfinished run from a finished one.
##
## Layout: <out root>/<journey id>/timeline.jsonl, plus NN_<label>.png from capture() in a
## windowed run. open() deletes the files a previous run of the same journey left there.

var journey: String = ""
var directory: String = ""
var path: String = ""
var samples: int = 0
var milestones: PackedStringArray = []
var shots: PackedStringArray = []

var _file: FileAccess = null


## Start the file and write the meta line. `params` values are written as strings.
## Returns OK or the error that stopped it (it also prints an ERROR line).
func open(out_root: String, journey_id: String, situation_id: String, params: Dictionary = {}) -> int:
	journey = journey_id
	directory = ProjectSettings.globalize_path(out_root).path_join(journey_id)
	var err: int = DirAccess.make_dir_recursive_absolute(directory)
	if err != OK:
		push_error("journey_recorder: cannot create %s (error %d)" % [directory, err])
		return err
	_remove_previous_run()
	path = directory.path_join("timeline.jsonl")
	_file = FileAccess.open(path, FileAccess.WRITE)
	if _file == null:
		err = FileAccess.get_open_error()
		push_error("journey_recorder: cannot write %s (error %d)" % [path, err])
		return err
	var text_params: Dictionary = {}
	for key: Variant in params:
		text_params[str(key)] = str(params[key])
	var info: Dictionary = Engine.get_version_info()
	_write({
		"meta": true,
		"schema": "timeline/1",
		"journey": journey_id,
		"situation": situation_id if not situation_id.is_empty() else null,
		"params": text_params,
		"startedUtc": Time.get_datetime_string_from_system(true) + "Z",
		"batch": DisplayServer.get_name() == "headless",
		"engine": {"name": "godot", "version": "%d.%d.%d.%s" % [info["major"], info["minor"], info["patch"], info["status"]]},
	})
	print("[JOURNEY] OPEN %s %s" % [journey_id, path])
	return OK


## One sample line: the probe's snapshot with `n` first; `milestone` tags this frame.
func sample(snapshot: Dictionary, milestone: String = "") -> void:
	if _file == null:
		return
	var line: Dictionary = {"n": samples}
	for key: Variant in snapshot:
		line[key] = snapshot[key]
	if not milestone.is_empty():
		line["milestone"] = milestone
		milestones.append(milestone)
	_write(line)
	samples += 1


## The end line. A run that never reaches close() has none.
func close() -> void:
	if _file == null:
		return
	_write({"end": true, "samples": samples, "milestones": milestones})
	_file.close()
	_file = null


func is_open() -> bool:
	return _file != null


## Save the viewport as NN_<label>.png beside the timeline. A headless run renders nothing, so
## there this returns "" at once; a windowed run waits for the frame to be drawn first.
## Use it as `await recorder.capture(get_viewport(), "arrival")`.
func capture(viewport: Viewport, label: String) -> String:
	if DisplayServer.get_name() == "headless" or directory.is_empty():
		return ""
	await RenderingServer.frame_post_draw
	var image: Image = viewport.get_texture().get_image()
	if image == null or image.is_empty():
		push_warning("journey_recorder: the viewport gave no image for %s" % label)
		return ""
	var shot: String = directory.path_join("%02d_%s.png" % [shots.size() + 1, label])
	if image.save_png(shot) != OK:
		push_warning("journey_recorder: cannot save %s" % shot)
		return ""
	shots.append(shot)
	print("[JOURNEY] FRAME %s %dx%d" % [shot, image.get_width(), image.get_height()])
	return shot


func _remove_previous_run() -> void:
	var dir: DirAccess = DirAccess.open(directory)
	if dir == null:
		return
	var shot_name: RegEx = RegEx.create_from_string("^\\d\\d_.+\\.png$")
	for file_name: String in dir.get_files():
		if file_name == "timeline.jsonl" or shot_name.search(file_name) != null:
			dir.remove(file_name)


func _write(line: Dictionary) -> void:
	_file.store_line(JSON.stringify(_clean(line), "", false))
	_file.flush()


## Round floats, and turn values JSON cannot carry (NaN, infinities) into null, so the line stays
## valid and JSON.stringify prints no warning.
func _clean(value: Variant) -> Variant:
	if value is float:
		var f: float = value
		return snappedf(f, 0.0001) if is_finite(f) else null
	if value is Dictionary:
		var src: Dictionary = value
		var out: Dictionary = {}
		for key: Variant in src:
			out[key] = _clean(src[key])
		return out
	if value is Array:
		var items: Array = value
		var cleaned: Array = []
		for item: Variant in items:
			var c: Variant = _clean(item)
			if c == null and item != null:
				return null
			cleaned.append(c)
		return cleaned
	if value is PackedStringArray:
		return Array(value)
	return value
