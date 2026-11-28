# Checking API names against the binary in use

An answer from memory, a forum post or an older project names classes and members that may not
exist in the engine the project runs. The class reference the binary dumps is the authority:
check names against it before writing code with them, and before trusting a scan's suggestion.

## One command

```bash
python3 scripts/version_scan.py api CharacterBody2D Node.queue_redraw deg_to_rad KEY_CTRL @export --godot "$GODOT_BIN"
```

```
FOUND   CharacterBody2D
MISSING Node.queue_redraw
FOUND   deg_to_rad
FOUND   KEY_CTRL
FOUND   @export
version_scan: FAIL 1 missing of 5 checked against 1076 classes
```

Node.queue_redraw is missing because the method belongs to `CanvasItem`: a lookup walks up the
inheritance chain (`Node2D.queue_redraw` is found), never down. Exit 0 when every name is found,
2 when one is not, 3 when the binary does not dump.

| Form | Looked up in |
|---|---|
| `<Class>` | the class list (nodes, resources, servers, built-in types such as `Vector2`) |
| `<Class>.<member>` | the class and its parents: methods, properties, the setter and getter methods of properties (Window.set_title is found although the reference lists only `Window.title`), signals, constants and enum values |
| `<name>` | global functions and constants: @GlobalScope (`deg_to_rad`, `KEY_CTRL`, `MOUSE_BUTTON_LEFT`) and @GDScript (`preload`, `inst_to_dict`, Color8) |
| `@<name>` | GDScript annotations (`@export`, `@onready`, `@rpc`, `@warning_ignore`) |

Not in the reference, so `api` cannot confirm them and reports them missing although they are
right: GDScript keywords and syntax (`await`, `super`, `class_name`, `match`), shader built-ins
(`NORMAL_MAP`), project settings that only an add-on registers, and anything a project declares
itself. Load a file for those.

## The rename table, checked

```bash
python3 scripts/version_scan.py api --table --godot "$GODOT_BIN"
```

Every current name the scanner offers must be FOUND and every old name it reports as a HIT must
be absent; otherwise it is not a HIT on this engine. `--selftest --engine` adds the two checks the
reference cannot make: what `--convert-3to4` really rewrites, and that old syntax and shader
built-ins fail to compile while their replacements compile clean. Run it when the engine pin
moves, before trusting the table on the new binary.

## How the dump is made

`api` runs `--headless --doctool <temp folder>` from an empty temp directory and reads the XML it
writes (one file per class, the core classes under `doc/classes/`, modules and platforms in their
own folders). The dumped XML has names, signatures, defaults, signals, constants and enums,
but empty descriptions and no deprecation flags. For descriptions, and for searching the reference
by hand, see `godot-cli` → `reference/api-lookup.md`.

## The parser is the final check

A name in the reference can still be used wrongly: wrong argument count, a property on a class
that does not have it, a static call on an instance method. Load the file in the project
(`godot-verify`): the parser reports those with the reason (`Too many arguments for
"intersect_ray()" call`). Two blind spots of the parser, and so of the gate, are worth knowing:

- **A removed property assigned on a typed node parses.** `animation_player.playback_speed = 2.0`
  loads clean and fails only when it runs; a removed Label property raises nothing at all.
- **A removed signal awaited on a typed object parses.** `await get_tree().idle_frame` loads
  clean.

Those are the cases where checking the name first, by hand or with a scan, is the only check
before a run.
