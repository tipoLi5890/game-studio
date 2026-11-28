# Save and load under user://

Saves go under `user://`, a folder per project that the engine creates, never under `res://`,
which is the project itself and what an export packs. On macOS it is
`~/Library/Application Support/Godot/app_userdata/<config/name>/`; the engine's own description
of `OS.get_user_data_dir` gives the other platforms and the `config/use_custom_user_dir` variant.
Ask the engine rather than guessing:

```bash
GODOT_BIN=/path/to/Godot python3 scripts/scene_flow_check.py user-dir /path/to/project
```

It reads only `config/name`, `config/use_custom_user_dir` and `config/custom_user_dir_name` from
the project, runs Godot in a temp folder with those settings, and prints the path. Renaming the
project (`config/name`) moves `user://`: an old build's saves are left behind in the old folder.

## Choosing a format

| Route | For | Keeps engine types | Safe for a file a player can swap or share |
|---|---|---|---|
| JSON envelope (`save_store.gd` `save_json`) | run state, progress, anything versioned | no: numbers come back as float, `Vector2` as the string `"(1.5, 2.0)"` | yes |
| `JSON.from_native` / `JSON.to_native` | engine types through JSON | yes | keep `allow_objects` false, its default |
| Resource `.tres` (`save_resource`) | data this game wrote itself, on the same device | yes (`Vector2(3, 4)` stays one) | **no** |
| `ConfigFile` | settings: volume, key bindings, window mode | per key | treat like JSON |

**A `.tres` runs code.** A text resource may carry a `[sub_resource type="GDScript"]` with its
source and use it as its own script: `ResourceLoader.load` of such a file from `user://` runs the
script's `_init`. A player who downloads someone's save, or a save edited to carry a
script, runs that code. Load `.tres` saves only when this game wrote them; take JSON or
`ConfigFile` for anything that crosses a machine.

## What JSON does to your data

With `JSON.stringify` then `JSON.parse_string`:

| Saved | Read back |
|---|---|
| `3` (int) | `3.0`, a float |
| `Vector2(1.5, 2)` | `"(1.5, 2.0)"`, a String |
| `&"rooftop"` (StringName) | `"rooftop"`, a String |
| text that is not JSON | `null`, and `ERROR: Parse JSON failed ...` on stderr |

So convert at one edge. GameState's `to_save()` writes only JSON types (`String(route_id)`,
`parcels_delivered`, a nested `Dictionary`), and GameState's `from_save()` checks each type and
converts back (`int(count)`, `StringName(...)`). A typed `int` member converts the float on
assignment by itself, truncating (2.7 becomes 2); an untyped variable or a `Dictionary` value keeps the float. For the error
position, parse with an instance: `JSON.new().parse(text)` returns `ERR_PARSE_ERROR` (43), with `get_error_line()` and
`get_error_message()`.

`JSON.from_native(data)` writes engine types as tagged objects
(`{"type":"Vector2","args":[1.5,2.0]}`, `"i:3"` for an int, `"sn:rooftop"` for a StringName), and
`JSON.to_native` restores int, `Vector2` and StringName exactly. The file stops being readable by
anything but this engine; prefer it for nested engine types, not for the whole save.

## The envelope, versions and migrations

`save_store.gd` writes

```json
{"version": 2, "saved_unix": 1795886647, "data": {"route_id": "rooftop_route", "parcels_delivered": 17,
 "checkpoint": {"scene": "res://levels/rooftop_route.tscn", "marker": "Ledge"}}}
```

- **Every save carries its version.** `GameState.SAVE_VERSION` says what `to_save()` writes
  today. Change the shape, bump the number, and add the step to `migrate_step(data, from)`.
- **Migrate one step at a time.** `load_json(slot, current, migrate)` calls
  `migrate.call(data, v)` for each `v` from the file's version up to `current`. Each step is
  small and stays forever: a version-1 save from the first release still loads ten versions on.
- **Refuse the future.** A file whose version is newer than this build (a player who went back a
  version) is refused with `ERR_INVALID_DATA` rather than half-read.
- **Write, then rename.** The JSON goes to `slot.json.tmp` and `DirAccess.rename_absolute` moves
  it over `slot.json`, so a crash mid-write leaves the last good save. Renaming over an existing
  file replaces it on macOS; run the selftest on each other desktop target before relying on it.
- **Slots are file names.** `"slot1"`, not a path: `save_json("../escape", ...)` is refused with
  `ERR_INVALID_PARAMETER`.
- **Failures are values.** `load_json` returns `{}` and sets `last_error` (`ERR_FILE_NOT_FOUND`,
  `ERR_PARSE_ERROR`, `ERR_INVALID_DATA`) and `last_message`; a missing save on first launch is
  normal, a parse error is not, and the caller decides which to show.

```gdscript
const SaveStore = preload("res://flow/save_store.gd")
var store: SaveStore = SaveStore.new()      # user://saves

func save_run() -> void:
	if store.save_json("slot1", GameState.SAVE_VERSION, GameState.to_save()) != OK:
		push_error(store.last_message)

func load_run() -> bool:
	var data: Dictionary = store.load_json("slot1", GameState.SAVE_VERSION, GameState.migrate_step)
	if data.is_empty():
		if store.last_error != ERR_FILE_NOT_FOUND:
			push_warning(store.last_message)
		return false
	return GameState.from_save(data) == OK
```

## The Resource route and the cache

`ResourceLoader.load(path)` returns the instance already in memory for that path while anything
still references it: load a slot, rewrite the file, load the slot again while the first instance
is held, and the second load returns the first instance with the old values. `save_store.gd` loads with `ResourceLoader.CACHE_MODE_IGNORE`, which reads the file every
time. Writing with `ResourceSaver.save` stores the script as an `ext_resource` with its `res://`
path, so the save breaks if the script moves; keep save resources' scripts where they are, or
version them like the JSON.

## Inspecting a save without the game

```bash
python3 scripts/scene_flow_check.py save-info "$HOME/Library/Application Support/Godot/app_userdata/CourierRun/saves/slot1.json" --expect-version 2
```

prints the version, the save time and the data keys; exit 2 when it is not JSON, not an
envelope, or not at `--expect-version`.

## Other platforms

Web (a browser-managed virtual folder), Android and iOS (sandboxed storage), Linux and Windows
each put `user://` somewhere of their own: run `user-dir` there, and a save and load round trip
on the device, before trusting a path.
