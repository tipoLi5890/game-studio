# project.godot settings

> Part of `godot-new-project`. What `templates/project.godot` sets, what each setting does, and
> what saving does to a hand-written file. `scripts/new_project.py check` prints each setting
> back; a section marked guidance is advice the script does not check.

## The file

```ini
; Engine configuration file.
; It's best edited using the editor UI and not directly,
; since the parameters that go here are not all obvious.
;
; Format:
;   [section] ; section goes between []
;   param=value ; assign values to parameters

config_version=5

[application]

config/name="Courier Run"
run/main_scene="res://main/main.tscn"
config/features=PackedStringArray("<major>.<minor>")
config/icon="res://icon.svg"
```

`config_version=5` comes before any section; the setting names under `[application]` are the
part of the path after `application/` (`application/config/name` is `config/name`). Strings are
double-quoted, typed values use the engine's text form (`PackedStringArray(...)`, `Object(...)`).

## What saving does to a hand-written file

`ProjectSettings.save_custom()` on the template writes:

- the same header comment, then `config_version=5`;
- `config/features=PackedStringArray("<major>.<minor>")`, the engine's version only, added even
  when the file has no features line;
- no `[rendering]` section: `renderer/rendering_method="forward_plus"` equals the default, and a
  setting equal to its default is left out;
- every input event expanded from the short form to the full property list
  (`"resource_local_to_scene":false, ... "physical_keycode":68, ... "script":null`).

A plain `--import` leaves the file as written. The editor saves through the same `ProjectSettings`
writer, so expect its first save to rewrite a hand-written file into that form; review that diff
once and commit it (guidance).

## The settings the template sets

| Setting | Value | What it does |
|---|---|---|
| `application/config/name` | `"Courier Run"` | the project's name; `user://` resolves to a folder named after it (`app_userdata/<name>/` under the editor's data folder on macOS) |
| `application/run/main_scene` | `"res://main/main.tscn"` | what a plain run opens; a `-s` script run does not open it |
| `application/config/features` | `PackedStringArray("<major>.<minor>")` | the engine version the project was made with; when the line is missing it reads back as `PackedStringArray()` and the import is clean |
| `application/config/icon` | `"res://icon.svg"` | the project icon; an asset, so it gets an `.import` file |
| `debug/gdscript/warnings/untyped_declaration` | `2` | an untyped variable, parameter or return type is a parse error (below) |
| `display/window/size/viewport_width`, `viewport_height` | `1280`, `720` | the base resolution the game is laid out at |
| `[input]` actions | six actions, below | the input map, read by `InputMap` at start |
| `rendering/renderer/rendering_method` | `"forward_plus"` | the desktop renderer (below) |

## Strict typing

GDScript warning levels are `0` ignore (the default for `untyped_declaration`), `1` warn, `2`
error. At `2`, `var speed = 1` in `main/main.gd` gives:

```
SCRIPT ERROR: Parse Error: Variable "speed" has no static type. (Warning treated as error.)
ERROR: Failed to load script "res://main/main.gd" with error "Parse error".
```

and `func deliver(parcel) -> void` and `func weight():` give `Parameter "parcel" has no static
type.` and `Function "weight()" has no static return type.`

The scene still loads, without its script, and the run exits 0; only the marker lines show it.
The setting applies to every script the project runs, a `-s` script from outside the project
included. Typed forms that pass: `var speed: float = 1.0`, `var speed := 1.0`,
`for parcel: Node in parcels`, `func deliver(parcel: Node) -> void`. Turn it off with
`--no-strict` for a project that must load untyped third-party code, or raise it later; the
other GDScript warnings are `godot-gdscript`'s subject.

## The input map

```ini
[input]

move_right={
"deadzone": 0.2,
"events": [Object(InputEventKey,"device":-1,"physical_keycode":68), Object(InputEventKey,"device":-1,"physical_keycode":4194321)]
}
```

The short `Object(InputEventKey, ...)` form names only the properties that differ from the
defaults; the engine reads it, and `InputMap.event_is_action()` matches a press of each key
(device 0) against the stored event (device -1). The template maps:

| Action | Keys (`physical_keycode`) |
|---|---|
| `move_left` | A (65), Left (4194319) |
| `move_right` | D (68), Right (4194321) |
| `move_up` | W (87), Up (4194320) |
| `move_down` | S (83), Down (4194322) |
| `jump` | Space (32) |
| `interact` | E (69) |

`physical_keycode` names the key by its position, so WASD stays under the same fingers on any
keyboard layout; `keycode` names it by the letter it types (guidance). Gamepad events and
rebinding at run time belong to `godot-input`.

## The renderer

| Setting | Default | Notes |
|---|---|---|
| `rendering/renderer/rendering_method` | `"forward_plus"` | desktop; `"mobile"` and `"gl_compatibility"` are the others |
| `rendering/renderer/rendering_method.mobile` | `"mobile"` | its own setting: it stays `"mobile"` when the main value is `"gl_compatibility"`, so `--renderer gl_compatibility` writes both |
| `rendering/renderer/rendering_method.web` | `"gl_compatibility"` | web builds use the compatibility renderer |

Headless, `RenderingServer.get_current_rendering_method()` reports the setting's value while the
dummy renderer draws nothing: a headless run proves the setting is read, not that the renderer
works on a GPU. Choosing between the renderers, and what each lacks, is `godot-rendering-3d`'s
subject.

## Pinning the engine version (guidance)

`config/features` records only `<major>.<minor>`. The team and CI need the exact version and
status (`godot --version`, for example `<major>.<minor>.<patch>.stable`): write it where the team
and the CI file read it, download the same build everywhere, and change it in one commit. Export
templates must match the exact version (`godot-export` → `reference/templates.md`).
