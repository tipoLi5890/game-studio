# Markers: the lines that decide a run

A Godot run is judged by its text. Strip ANSI colour codes, then scan **both** streams line by
line. Every engine error and warning goes to stderr; the shader source listing (`E   4->` on the
bad line) goes to stdout. The marker words are English whatever the locale (`-l en` is still
needed, because the editor's own progress and export messages are translated otherwise).

```python
MARKER = re.compile(r'^\s*(SCRIPT ERROR:|SHADER ERROR:|ERROR:|WARNING:)|handle_crash:|Program crashed with signal')
ANSI = re.compile(r'\x1b\[[0-9;]*[A-Za-z]')
```

| Marker | Raised by | Example line |
|---|---|---|
| `SCRIPT ERROR:` | GDScript: parse and compile errors, runtime errors, a failed `assert` | `SCRIPT ERROR: Parse Error: Expected expression for variable initial value after "=".` · `SCRIPT ERROR: Cannot call method 'get_name' on a null value.` |
| `SHADER ERROR:` | the shader language compiler (it runs headless too) | `SHADER ERROR: No matching function found for: 'no_such_function'.` |
| `ERROR:` | the engine: failed loads, imports and autoloads, a scene that references a missing file; and every `push_error()` | `ERROR: res://depot.tscn:17 - Parse Error: [ext_resource] referenced non-existent resource at: res://missing_parcel.png.` · `ERROR: Failed to instantiate an autoload, can't load from path: res://route_state.gd.` |
| `WARNING:` | engine warnings and every `push_warning()`: duplicate uids, an unknown uid falling back to the path, objects leaked at exit | `WARNING: UID duplicate detected between res://dup/b.tscn and res://dup/a.tscn.` · ``WARNING: 1 ObjectDB instance was leaked at exit (run with `--verbose` for details).`` (a node created and never freed) |
| `handle_crash:` / `Program crashed with signal` | a crash; the exit code is negative or a signal | `handle_crash: Program crashed with signal 11` |

Each marker is followed by an indented `at:` line naming the source (`at: _ready
(res://courier.gd:12)` for a script, a C++ file for the engine), and a script error adds a
`GDScript backtrace (most recent call first):` block. Keep the `at:` line with the marker when
you report it: it is the file and line to open.

Things that look like markers and are not, or are and do not look like it:

- `Parse Error` is not a marker of its own. It appears inside `SCRIPT ERROR:` (a script) and
  inside `ERROR:` (scene or resource text).
- There is no `USER ERROR:` prefix. `push_error("X")` prints `ERROR: X` with a backtrace, exactly
  like an engine error; `push_warning("X")` prints `WARNING: X`. A game that reports its own
  problems through them fails the gate, which is the point.
- `printerr("X")` prints a plain `X` on stderr with no marker. It never fails a gate; do not use
  it for anything a gate must see.
- During `--import`, a scene that fails to load can add an editor-internal line,
  `ERROR: Plugin is not attached to debugger.` It only appears beside a real error.
- A shader error has no script file in its `at:` line (`at: (null) (:4)`); the file comes from
  whatever was being loaded at the time. `scripts/godot_verify.py` reports it against that file.

## What the gate does with each

| Marker | Default | With `--allow-warnings` |
|---|---|---|
| `SCRIPT ERROR:`, `SHADER ERROR:`, `ERROR:`, crash banner | FAIL | FAIL |
| `WARNING:` | FAIL | a `NOTE` line, not a failure |

Warnings fail by default because the ones a headless run prints are real: a duplicate uid makes
one scene resolve to another, a uid fallback means a reference is stale, and `push_warning()` is a
game saying something is wrong. Allow them only for a project that knowingly prints warnings,
and read the `NOTE` lines before calling the run green. GDScript's own warnings (unused
variables, narrowing conversions) print nothing at their default level; to make them count,
raise them to errors in `project.godot` (`debug/gdscript/warnings/<name>=2`) and the script then
fails to load with `(Warning treated as error.)` (`godot-gdscript` covers which ones).

## Catching errors inside the engine: a `Logger`

Text markers say that something failed; a `Logger` says which file was being loaded or which
test was running when it did. Register one with `OS.add_logger` for the span you care about:

```gdscript
class ErrorTap extends Logger:
	var lines: PackedStringArray = []
	var mutex: Mutex = Mutex.new()

	func _log_error(function: String, file: String, line: int, code: String, rationale: String,
			_editor_notify: bool, error_type: int, _script_backtraces: Array[ScriptBacktrace]) -> void:
		mutex.lock()
		lines.append("%d %s:%d %s" % [error_type, file, line, rationale if not rationale.is_empty() else code])
		mutex.unlock()

# var tap := ErrorTap.new(); OS.add_logger(tap); ...load or call...; OS.remove_logger(tap)
```

`error_type` is `Logger.ERROR_TYPE_ERROR` (0), `ERROR_TYPE_WARNING` (1), `ERROR_TYPE_SCRIPT` (2)
or `ERROR_TYPE_SHADER` (3). The tap receives every parse and runtime error raised while the
loader loads or calls other scripts, and a runtime error inside a called method returns
control to the caller, so one run can judge many files. `resources/verify_loader.gd` is the
whole pattern; the stderr markers stay the backstop for anything raised before the tap is
added (an autoload failing at startup).

## Sentinels

A marker-free run proves nothing unless it gets to the end. Every script a gate runs prints one
line of its own as its last act, and the caller requires it:

```
GODOT_VERIFY_DONE stage=load status=ran files=7 bad=0
GODOT_VERIFY_DONE stage=scene status=ran frames=60/60 path=res://depot.tscn
```

No sentinel is no verdict: UNVERIFIED, exit 3, never PASS, whatever the exit code. Put counts in
it (files, frames, tests), so a run that checks nothing shows as `files=0`.
