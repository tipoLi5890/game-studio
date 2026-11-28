# Scripts that run headless with -s

A script given to `-s` replaces the main loop: it extends `SceneTree` (or `MainLoop`), runs in
the project's context with its autoloads loaded, and ends the process when it calls `quit()`.
This is how a tool bakes data, runs a scene for a number of frames, or checks something, with no
editor and no window.

## The shape

```gdscript
extends SceneTree
## Writes one line per route to the file named by out=PATH.
##   godot --headless -l en --path . --quit-after 600 -s res://tools/bake_routes.gd -- route=ledge out=/tmp/routes.txt


func _initialize() -> void:
	var options: Dictionary[String, String] = _options(OS.get_cmdline_user_args())
	var route: String = options.get("route", "rooftop")
	var out_path: String = options.get("out", "user://routes.txt")
	var file: FileAccess = FileAccess.open(out_path, FileAccess.WRITE)
	if file == null:
		printerr("cannot write %s: %s" % [out_path, error_string(FileAccess.get_open_error())])
		quit(1)
		return
	var written: bool = file.store_line("route=%s" % route)
	file.close()
	if not written:
		printerr("cannot write %s" % out_path)
		quit(1)
		return
	print("ROUTES_BAKED route=%s out=%s" % [route, out_path])
	quit(0)


func _options(args: PackedStringArray) -> Dictionary[String, String]:
	var found: Dictionary[String, String] = {}
	for arg: String in args:
		var at: int = arg.find("=")
		if at > 0:
			found[arg.left(at)] = arg.substr(at + 1)
	return found
```

```bash
python3 scripts/godot_run.py run --project . --sentinel ROUTES_BAKED -- -s res://tools/bake_routes.gd -- route=ledge
```

What makes it hold up:

- **`_initialize()` is the entry point; `quit(code)` is the exit code.** `quit(1)` on a refusal
  lets the caller tell it from a pass without reading the text.
- **The sentinel is printed last, after the work, then `quit()`.** A runtime error aborts the rest
  of `_initialize()` and leaves the tree running; `--quit-after` then ends the process with exit 0
  and no sentinel, which is how the caller knows (`godot-verify` → `reference/timeouts.md`).
- **Never print the sentinel from `_finalize()`.** It runs on every way out, including the backstop
  ending a script that errored. Use it for a "did not finish" line, as the verify gate's scene runner
  does.
- **Options as `key=value` after `--`.** `OS.get_cmdline_user_args()` returns them as strings, in
  order; anything before `--` belongs to Godot.
- **Files go where the caller says.** An absolute path passed as an argument, or `user://`, which
  is the project's user data folder (`ProjectSettings.globalize_path("user://")` gives the real
  path). Writing into `res://` changes the project the caller asked you to look at.
- **`printerr()` for diagnostics, `push_error()` for failures.** `printerr()` writes a plain
  stderr line that no gate counts; `push_error()` prints an `ERROR:` line that every gate in this
  plugin fails on.
- **Static types on every declaration.** A project that treats warnings as errors refuses to
  load a script that discards a return value (`FileAccess.store_line` returns a bool) or leaves a
  type out; the example above loads clean with every GDScript warning set to error.

## Running a scene for N frames

```gdscript
extends SceneTree
## Runs the depot scene for 120 frames, then reports.


func _initialize() -> void:
	var packed: PackedScene = load("res://depot.tscn") as PackedScene
	if packed == null:
		printerr("res://depot.tscn is not a scene")
		quit(1)
		return
	var depot: Node = packed.instantiate()
	root.add_child(depot)
	current_scene = depot
	for i: int in 120:
		await process_frame
	print("DEPOT_RAN frames=120")
	quit(0)
```

`add_child` runs the scene's `_ready`; `await process_frame` (`SceneTree.process_frame`) lets one
frame pass, with `_process` and physics running. Add `--fixed-fps 60` to the command so physics
steps once per frame and no frame waits for real time. A runtime error in the scene's `_ready`
returns control to this script, which goes on: judge the run by its output, not by reaching the
sentinel. The scene stage of `godot-verify` is this runner, with a sentinel and a report for a
scene that quits the tree early.

To run a scene with no script of your own, pass it to Godot: `--scene res://depot.tscn
--quit-after 120`. A scene that calls `get_tree().quit(5)` sets the exit code to 5.

## A loop of your own

```gdscript
extends SceneTree

var frames: int = 0


func _process(_delta: float) -> bool:
	frames += 1
	return frames >= 30


func _finalize() -> void:
	print("FRAMES_COUNTED %d" % frames)
```

A `SceneTree` script can override `_process`: returning true ends the main loop, and
`_finalize()` runs after it. `--main-loop NAME` runs a global class extending `MainLoop` the same
way, but it needs the class cache from an `--import` and a main scene set in the project, and a
misspelt name hangs without a word; `-s` with a path has neither problem.

## What the script can see

| Question | Answer in a `-s` run of the editor binary |
|---|---|
| Autoloads | loaded, as in a game run |
| `class_name` types | only after one `--import` (it writes the class cache); `preload` by relative path needs none |
| `Engine.is_editor_hint()` | false |
| `OS.has_feature("editor")` | true: editor classes such as `EditorScenePostImport` load |
| `OS.is_debug_build()` | true |
| `DisplayServer.get_name()` | `headless` with `--headless`; nothing is rendered, so the image of `Viewport.get_texture` is empty |
| Its own arguments | `OS.get_cmdline_user_args()`, everything after `--` or `++` |

## Catching errors inside the script

Engine errors are printed, not thrown: a failed `load()`, a missing node or a null call prints its
line and the script goes on (or, inside `_initialize`, stops there). To see them in the script,
register a `Logger` with `OS.add_logger` before the work and read what it collected after; the
pattern, with the eight-argument `_log_error`, is in `godot-verify` → `reference/markers.md`.

## Not a check

`--check-only -s res://tools/bake_routes.gd` parses the file and quits without running it, exits
0 on a parse error too, and misjudges `class_name` types and autoloads. To know whether scripts
load, use the verify gate (`godot-verify` → `reference/traps.md`).
