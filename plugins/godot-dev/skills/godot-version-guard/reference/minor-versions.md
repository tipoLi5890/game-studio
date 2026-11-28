# Between 4.x minors: probe the engine in use, do not assume

Godot 4 minors add classes, syntax and file fields, and deprecate older ones. Which minor added
what is not something this skill states; what it gives is how to find out, on the binary the
project actually uses, before code or files depend on it. `VERSIONS.md` carries the plugin's engine
version.

## Read what the project and the binary say

```bash
"$GODOT_BIN" --version                       # <major>.<minor>.<patch>.<status>.<build>
grep -n 'config_version\|config/features' project.godot
```

- `config_version=5` is every Godot 4 project (4 is Godot 3).
- `config/features=PackedStringArray("<major>.<minor>", ...)` names the minor that last saved
  the project (`ProjectSettings.save` writes it). Treat a project saved by a newer minor than the
  binary in use as unknown ground: check it loads clean (`godot-verify`) before anyone saves it
  with the older editor.
- Pin the minor for the whole team and CI in one place (`godot-new-project`), so that nobody's
  editor upgrades the files on save.

## Probe a feature before using it

One command answers "does the engine in use have this":

```bash
python3 scripts/version_scan.py api TileMapLayer Logger OS.add_logger @abstract @export_tool_button --godot "$GODOT_BIN"
```

For syntax, load a one-line script: a construct the parser does not know is a `SCRIPT ERROR:`.
Features the skills of this plugin rely on, and the probe for each:

| Feature | Probe | Used by |
|---|---|---|
| `Logger` and `OS.add_logger`: catching engine errors in a script | `api Logger OS.add_logger` | the verify loader and the test runner |
| `TileMapLayer`, one node per layer | `api TileMapLayer` | 2D levels |
| typed dictionaries, `Dictionary[String, bool]` | load `var d: Dictionary[String, bool] = {}` | the test runner |
| typed loop variables, `for x: int in` | load `for i: int in 3: pass` | every shipped script |
| `@warning_ignore_start` / `@warning_ignore_restore` | `api @warning_ignore_start` | code that must stay clean under strict warnings |
| `@abstract`, `@export_tool_button` | `api @abstract @export_tool_button` | optional |

If a probe fails, the engine in use is older than the code: change the code, or the engine pin,
not the probe.

## What changes in files when a project moves up a minor

These are written by the engine, not by people, and show up in the first diff after an upgrade:

- **`.uid` files.** `--import` writes a `.uid` beside every `.gd` and `.gdshader` (one line,
  `uid://...`); scenes and resources keep their uid in their header. Commit them
  (`godot-new-project` sets up what a repository keeps).
- **`unique_id=` on scene nodes.** `ResourceSaver.save()` writes `[node name="Depot"
  type="Node2D" unique_id=351840013]`. A hand-written scene without it loads fine; a scene saved
  again from a script gains it, which makes a large but harmless diff.
- **`ext_resource` with a `uid=`** that does not exist any more falls back to its `path` with a
  `WARNING: ... invalid UID ... using text path instead`. Harmless once, a sign of stale
  references when it repeats; `godot-verify` fails on it by default.
- **Deprecated, still loadable.** The class reference's own description of `TileMapLayer` calls
  `TileMap` deprecated; both exist in the engine in use, so old scenes load and new levels use one
  `TileMapLayer` per layer. Deprecation is not marked anywhere a scan can read (the dumped XML has
  no deprecated flag); read the class description with `godot-cli` → `reference/api-lookup.md`.

## A review checklist for an upgrade

1. `--version` of the new binary, and `config/features` of the project.
2. `--import` on a copy, then the whole gate: `godot-verify` with `--copy`.
3. `version_scan.py scan` for Godot 3 names an earlier port left behind.
4. Commit the regenerated `.uid` files and the `config/features` line in their own commit, so the
   real changes stay readable.
