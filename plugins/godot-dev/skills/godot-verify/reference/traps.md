# The exit 0 traps: what each command can and cannot tell you

Godot sets a non-zero exit code in three cases only: the script called `SceneTree.quit` with a
code, an export failed (exit 1), or the process crashed (a negative code or a signal, with
`handle_crash:` on stderr). After every other failure it exits **0**: a parse error, a runtime
error, a failed `assert`, a broken shader, a missing resource, a missing autoload, a corrupt
asset, and a hang ended by `--quit-after`. So the question is never "what did it exit with" but
"which command could have shown this failure, and did it print a marker".

## Which failure shows up where

Each row is one failure kind; each column a command run headless with `-l en` on a small
project. "silent" means the run prints no marker for it and exits 0, which reads as a pass.

| Failure | `--import` | `--check-only -s file.gd` | `--quit` / `--quit-after N` (main scene) | loader by `-s` (loads every file) | scene runner by `-s` |
|---|---|---|---|---|---|
| parse error in a script the main scene uses | `SCRIPT ERROR: Parse Error` (the editor opens the main scene) | the same lines, still exit 0 | the same, the script never attaches | caught, pinned to the file | caught |
| parse error in a script nothing loads at startup | **silent** | caught only if you name that file | **silent** | caught, pinned to the file | silent unless the scene uses it |
| runtime error in `_ready` (a call on null) | silent | silent | `SCRIPT ERROR: Cannot call method ...`; the rest of `_ready` is skipped and the scene keeps running | silent (instantiating runs `_init`, not `_ready`) | caught |
| missing resource in a `.tscn` | `ERROR: Failed loading resource` plus editor noise | silent | `ERROR: Resource file not found` and `Parse Error: [ext_resource] referenced non-existent resource`; the scene still runs | caught | caught |
| broken shader on a material in the main scene | `SHADER ERROR:` | silent | `SHADER ERROR:` plus the source listing on stdout | caught | caught |
| broken `.gdshader` no scene uses | **silent** | silent | **silent** | caught only because the loader compiles each shader (`Shader.get_shader_uniform_list`); `load()` alone is silent | silent |
| missing autoload script | `ERROR: Failed to create an autoload` | silent (`--check-only` registers no autoloads) | `ERROR: Failed to instantiate an autoload`; the scene runs anyway | caught at startup (autoloads load in `-s` runs) | caught at startup |
| corrupt `.png` or `.glb` | `ERROR: Error importing ...` and `WARNING:` lines | silent | silent if nothing uses it | silent (assets are not in the load list) | silent unless a scene uses it |
| `class_name` used before any import | n/a: the import writes the class cache | false error: `Could not find type` | the script fails to load | false error on a fresh project; correct after `--import` | correct after `--import` |
| a correct script that uses an autoload | silent | false error: `Identifier not found` | fine | fine | fine |
| unused variable at the default warning level | silent | silent | silent | silent | silent |

What follows from the table:

- **No single command catches everything.** `--import` misses scripts and shaders that the main
  scene does not reach; the loader misses runtime errors in `_ready`; only a scene run reaches
  those. That is the gate order: import, load every file, run the scenes that matter.
- **Single-file `--check-only` is the wrong tool.** It is wrong in both directions: it reports
  false errors for `class_name` (before an import) and for every autoload (after one), and it
  exits 0 on the true errors anyway. Load files in the project context instead.
- **`load()` returning non-null is not proof.** A script that fails with `Class "X" hides a
  global script class` still comes back non-null, and `load()` of a broken `.gdshader` prints
  nothing at all. The loader judges each file by the errors a `Logger` caught while loading it.
- **A scene keeps running after an error.** A failed `_ready` aborts only that function; the
  tree goes on, and so would any check that only waits for the run to end.

## The commands one at a time

| Command | What it tells you | What it cannot |
|---|---|---|
| `--version` | the binary runs and which engine it is; check the line matches `<major>.<minor>...` | anything about a project |
| `--import` | import errors for assets, the scripts and shaders the main scene reaches; writes `.godot/`, the class cache, a `.uid` beside each `.gd` and `.gdshader`, a `.import` beside each asset; exits by itself | unused scripts and shaders; runtime errors. It writes into the folder: run it on a copy when the folder must stay clean |
| `--check-only -s file.gd` | parse errors of that one file | `class_name` and autoloads (false errors); a non-zero exit (it exits 0 on real errors too) |
| `--quit` | the main scene's first frame | anything later; it is a one-frame smoke run with no sentinel |
| `--quit-after N` | the main scene for N iterations | a verdict: it ends a hang with exit 0, so a run that stopped early and one that finished look the same |
| `-s script.gd` (a `SceneTree` script) | whatever the script prints; `quit(code)` sets the exit code | nothing when the script fails before `quit()`: the tree runs forever (`--quit-after` then ends it, exit 0, no sentinel) |
| `--scene res://x.tscn` | runs that scene instead of the main one | the same limits as `--quit-after` |
| `--export-release` / `--export-debug` | the export itself: these do exit 1 on failure, for example with no export templates | whether the game runs |
| `--export-pack` | the data pack; needs no export template, exit 0 when written | whether the game runs |

## What a headless run can never show

The headless display driver uses a dummy renderer: `get_viewport().get_texture().get_image()`
comes back empty (with an `ERROR:` from the dummy texture storage), and `--write-movie` crashes.
Shaders are parsed by the shader language compiler, which is why a broken shader prints
`SHADER ERROR:` headless, but the GPU back-end (the pipeline the real renderer builds) is never
compiled. Audio runs on the dummy driver. A gate that runs headless says so in its report and
never calls pixels, GPU shaders or sound "passed". A frame or a movie needs a windowed run on a
desktop session (`godot-play-harness` covers it).
