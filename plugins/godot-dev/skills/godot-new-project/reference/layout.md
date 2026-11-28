# Project layout, generated files and git

> Part of `godot-new-project`. The folder `scripts/new_project.py create` writes, the files the
> editor adds beside it, and which of them git keeps. A section marked guidance is advice the
> script does not check.

## What `create` writes

```
courier_run/
  project.godot        templates/project.godot with the name, features and renderer filled in
  icon.svg             the project icon (config/icon)
  .gitignore           templates/gitignore
  .gitattributes       templates/gitattributes
  main/
    main.tscn          the main scene: one root node (Node2D, Node3D or Control) with main.gd
    main.gd            prints MAIN_READY in _ready()
```

After the first `--import` the same folder holds:

```
  .godot/              editor/, imported/, uid_cache.bin, global_script_class_cache.cfg
  icon.svg.import      import settings and the asset's uid
  main/main.gd.uid     one line: uid://...
```

## Generated files: commit or ignore

| File | Written by | Holds | Git |
|---|---|---|---|
| `.godot/` | every import and editor session | the imported copies of assets (`imported/`), the class cache, the uid cache, editor state | ignore: a fresh clone has none, and `--import` rebuilds it |
| `X.gd.uid`, `X.gdshader.uid` | the import, beside each script and shader | the file's uid, one line | commit, and move it with its script |
| `X.svg.import`, `X.png.import`, ... | the import, beside each asset | the import settings, the uid, the path of the converted copy in `.godot/imported/` | commit: every clone must share the settings and the uid |
| `.tscn`, `.tres` | the editor or by hand | their uid in their own header, when they have one; no `.uid` file is written beside them | commit |

A folder holding a `.gdignore` file is skipped by the editor's scan: a script and an image inside
it gets no `.uid` and no `.import`. Use it for source art, tool scripts that are not Godot's, or
anything else that sits in the project folder only to be versioned with it.

A uid that no longer matches a file is not fatal: a scene whose `ext_resource` carries a wrong
uid loads with

```
WARNING: res://main/main.tscn:3 - ext_resource, invalid UID: uid://courierbogus1 - using text path instead: res://main/main.gd
```

and `check` fails on that line, because it is a sign of a script moved without its `.uid`. The
editor's FileSystem dock moves the pair together (guidance); outside the editor, move both.
Writing uids by hand is `godot-scene-files`' subject.

## res:// and user://

| Path | Is | Notes |
|---|---|---|
| `res://` | the project folder | scenes, scripts, assets; what an export packs |
| `user://` | a per-project folder for saves and settings | named after `application/config/name`: on macOS `~/Library/Application Support/Godot/app_userdata/<name>/`; `ProjectSettings.globalize_path("user://")` prints it |

Renaming the project therefore moves its saves to a new folder. In an exported game `res://` is
the read-only pack, so anything the game writes goes to `user://` (guidance).

## Folders (guidance)

- Group by feature, not by file type: `courier/` holds the courier's scene, script, sprites and
  sounds; `parcels/`, `route/`, `ui/` likewise. A feature can then be moved or deleted as one
  folder.
- `main/` holds the entry scene; `addons/` third-party editor plugins (the export template leaves
  it out of builds: `godot-export` → `templates/export_presets.cfg`); `tests/` the test scenes.
- Name files and folders in `snake_case`, the case GDScript uses for files. Desktop file systems
  may ignore case where an exported pack does not, so `Courier.png` and `courier.png` are trouble.
- Keep source files the game never loads (`.blend`, `.psd`, `.kra`) in a folder with a
  `.gdignore`, or outside the project.

## Git (guidance beyond the ignore rules)

- `templates/gitignore` ignores `.godot/`, `/build/` and OS clutter, and says what to commit.
  `check` fails a `.gitignore` without a `.godot/` line or with a `*.uid` or `*.import` rule, and
  in a git work tree asks `git check-ignore` the same questions.
- `templates/gitattributes` keeps text files LF on every checkout and marks binary assets as
  binary, so a scene saved on one OS does not show every line as changed.
- Git LFS for large binaries (textures, models, audio) is worth it once the repository grows;
  the template's LFS lines are commented out because every clone needs LFS installed first.
- Commit `export_presets.cfg` without passwords (`godot-export` → `reference/presets.md`).

## The first import and the first run

```bash
godot --headless -l en --path courier_run --import              # writes .godot/, .uid, .import
godot --headless -l en --path courier_run --quit-after 60        # runs the main scene
python3 scripts/new_project.py check courier_run                 # both, judged by marker lines
```

A run exits 0 with a script error in its log (`reference/settings.md`), which is why `check`
reads the log. The command line itself (finding the binary, `--quit-after`, `-s`) is
`godot-cli`'s subject.
