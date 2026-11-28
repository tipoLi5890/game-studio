# Godot's command line, flag by flag

`"$GODOT_BIN" --help` of the binary in use is the source for every flag here; read it again when
the engine pin moves. Each flag in `--help` carries a letter saying which builds have it:

| Letter | Available in |
|---|---|
| R | editor builds and both export templates |
| D | editor builds and debug export templates |
| X | editor builds, and templates built with path overrides allowed |
| E | editor builds only |

The legend line names the build: `Option legend (this build = editor):`. An exported game is a
template build, so E flags (`--import`, `--doctool`, exports, conversion) are not in it, and X
flags (`--path`, `--scene`, `-s`) may not be.

## The binary

| Where | Path |
|---|---|
| `GODOT_BIN` | the one variable every script of this plugin reads; set it once per shell or CI job |
| macOS | `Godot.app/Contents/MacOS/Godot`: the `.app` folder itself does not run |
| PATH | whatever name the install chose; check with `command -v` before relying on it |

`--version` prints one line, `<major>.<minor>.<patch>.<status>.<build>.<commit>`, exit 0.
`scripts/godot_run.py which` prints the path, where it came from, the version and the build kind.
Linux and Windows install paths, and the .NET build's binary name, are not covered here.

## On every headless run

| Flag | Does | Worth knowing |
|---|---|---|
| `--headless` | `--display-driver headless --audio-driver Dummy` | `DisplayServer.get_name()` returns `headless`; nothing is rendered (`godot-play-harness` for frames) |
| `-l en`, `--language en` | the locale | the editor's own messages (import progress, exports) follow the system locale without it; the marker words (`ERROR:`, `SCRIPT ERROR:`) are never translated |
| `--path DIR` | the project folder | without it, the `project.godot` in the working directory is used; in an empty directory `res://` is that directory. A path that does not exist: exit 1 and `Invalid project path specified: "<dir>", aborting.` on stdout; an existing folder with no `project.godot` runs nothing and exits 0 |
| `--quiet` | silences stdout | `print()` output is gone, a sentinel line with it; stderr still shows errors. Never on a run judged by a sentinel |
| `--no-header` | drops the `Godot Engine v...` line | |
| `--log-file FILE` | writes stdout and stderr, in order, to FILE | a relative FILE is relative to the project folder, so it lands in the project; a folder that does not exist gives `ERROR: Failed to open log file for writing` and the run goes on |
| `-v`, `--verbose` | verbose stdout | |

Without `--log-file`, a run of a project logs to `logs/godot.log` in the project's user data
folder (below), and keeps earlier logs beside it with a timestamp in the name.

## What runs

| Flag | Runs | Worth knowing |
|---|---|---|
| `-s PATH`, `--script PATH` | a script extending `SceneTree` or `MainLoop` as the main loop | `reference/headless-scripts.md`. Autoloads are loaded; `class_name` types need an `--import` first |
| `--scene PATH` | that scene instead of the main scene | a path or a uid |
| (neither) | the project's `run/main_scene` | with no main scene: `Error: Can't run project: no main scene defined in the project.` on stdout, then a hang that `--quit-after` does not end |
| `--main-loop NAME` | the global class NAME, extending `MainLoop` | the class cache must exist (`--import`) and the project needs a main scene; a misspelt NAME hangs with no output at all |
| `--check-only` with `-s` | parses the script and quits; `_initialize` does not run | exit 0 on a parse error too, and it misjudges `class_name` and autoloads: never a check on its own (`godot-verify` → `reference/traps.md`) |

## Bounding a run

| Flag | Does | Worth knowing |
|---|---|---|
| `--quit` | quits after the first iteration | a scene's `_ready` runs |
| `--quit-after N` | quits after N iterations (frames); 0 turns it off | applies to `-s` scripts and to scenes. It ends a script that errored before `quit()` with **exit 0**, so it is a backstop, never a verdict. It cannot end a script stuck in a loop inside one frame, nor the no-main-scene hang |
| `--fixed-fps N` | a fixed N frames per second with no real-time wait | a 2-second `Timer` finishes in a few milliseconds of wall time: frame-exact and quick in tests |
| `--time-scale X` | scales game time, real-time pacing kept | a 2-second timer at 4 ends in about half a second of wall time |
| (a wall clock) | kills the process | the only end for a busy loop. macOS ships no `timeout` command: use `subprocess.run(..., timeout=...)` or `scripts/godot_run.py run --timeout` (`godot-verify` → `reference/timeouts.md`) |

## Arguments for the script

Everything after `--` (or `++`) is left for the script and read with
`OS.get_cmdline_user_args()`, as strings, in order. Godot reads none of it, so a script's own options
(`--route rooftop`) go there. `OS.get_cmdline_args()` is not the place to look: in a
`-s` run it holds only the `-s` pair.

## Editor commands

These need an editor build, and they are the only commands that write into the project.

| Command | Writes | Ends by itself |
|---|---|---|
| `--import` | `.godot/` (the import cache and `global_script_class_cache.cfg`), a `.uid` beside every `.gd` and `.gdshader`, a `.import` beside every imported asset | yes; repeat it if a pass still reports missing imports |
| `--doctool DIR` | the class reference as XML into DIR, which must exist (`reference/api-lookup.md`) | yes |
| `--dump-extension-api`, `--dump-extension-api-with-docs` | `extension_api.json` in the working directory | yes |
| `--validate-conversion-3to4`, `--convert-3to4` | `.godot/`; the second rewrites the project in place | yes (`godot-version-guard` → `reference/renames-3-to-4.md`) |
| `--export-release`, `--export-debug`, `--export-pack`, `--export-patch` | the build | yes; a failed export exits 1 by itself (`godot-export`) |
| `-e`, `--editor`, `-p`, `--project-manager` | editor windows | not a run; `godot_run.py` refuses them |

`--quit`, `--quit-after`, `-s` and `--check-only` on a project that was never imported write
nothing into it. Run editor commands on a copy when the project is not yours to change.

## Window, rendering and capture

Leave out `--headless` and a window opens, which needs a desktop session: `--resolution WxH`,
`--position X,Y`, `--rendering-driver` (`opengl3` for the Compatibility renderer), `--write-movie
FILE` (one PNG per frame and a `.wav`; it crashes under `--headless`). Frames and screenshots
belong to `godot-play-harness`.

## Exit codes

| Exit | When |
|---|---|
| 0 | a clean run, and also: a parse error, a runtime error, a failed `assert`, a missing resource, a broken shader, a missing autoload, `--check-only` on a broken script, a hang the backstop ended |
| N | `quit(N)` in a `-s` script, `get_tree().quit(N)` from a running scene |
| 1 | `--path` names a folder that does not exist; an export that failed |
| negative | a crash (`handle_crash: Program crashed with signal 11` on stderr) |
| (none) | a hang: only the wall clock ends it |

So the output decides, not the exit code: a run proves something only when it prints its own
sentinel line and no marker line (`godot-verify` → `reference/markers.md`).

## Where Godot writes outside the project (macOS)

| Path | Holds |
|---|---|
| `~/Library/Application Support/Godot/app_userdata/<config/name>/` | `user://` (`OS.get_user_data_dir()`), `logs/`, shader caches; `[unnamed project]` for a project with no name |
| `~/Library/Application Support/Godot/` | editor settings, `export_templates/<version>.<status>/`, script templates |
| `~/Library/Caches/Godot/` | the editor's docs cache, which `--doctool` rebuilds |

Give each throwaway project a distinctive `config/name`, so its user data folder is its own.
Linux and Windows locations are not covered here.
