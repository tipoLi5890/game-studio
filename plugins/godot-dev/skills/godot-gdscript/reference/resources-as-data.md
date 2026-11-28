# Resources as data, exports and @tool

A custom `Resource` script is a typed record the engine can save, load, show in the inspector and
share between scenes: parcel kinds, sentry tunings, route definitions. Numbers live in `.tres`
files a designer edits, not in node scripts.

## The pattern

`templates/parcel_data.gd` (abridged):

```gdscript
extends Resource

enum Size { SMALL, MEDIUM, LARGE }

@export var id: StringName = &""
@export var size: Size = Size.SMALL
@export_range(0, 500, 1) var reward: int = 10
@export_range(0.1, 50.0, 0.1, "suffix:kg") var weight_kg: float = 1.0:
	set(value):
		weight_kg = clampf(value, 0.1, 50.0)
		emit_changed()

func delivery_reward(late_seconds: float) -> int:
	...
```

`templates/parcel_express.tres`, a data file that names the script by a relative path:

```ini
[gd_resource type="Resource" format=3]

[ext_resource type="Script" path="parcel_data.gd" id="1"]

[resource]
script = ExtResource("1")
id = &"express"
size = 1
reward = 40
weight_kg = 2.5
```

Use it with a typed `preload` and `load`:

```gdscript
const ParcelData = preload("res://data/parcel_data.gd")

func _ready() -> void:
	var express: ParcelData = load("res://data/parcel_express.tres") as ParcelData
	print(express.delivery_reward(4.0))
```

- An enum field is stored as its integer (`size = 1` is `Size.MEDIUM`): renumbering the enum
  changes every saved file's meaning. Append new values; never reorder.
- A setter runs for every write: from code, and when the `.tres` is loaded (a file with
  `weight_kg = 80.0` loads as 50.0). Clamp and validate there, and call `emit_changed()` so
  listeners of `changed` can react.
- A `Resource` script needs no `class_name` to be saved, loaded or typed through `preload`. Add
  `class_name ParcelData` in your project when the editor's New Resource dialog should list it;
  the name is then global, and two scripts claiming it break one of them (`reference/typing.md`).

## Shared, unless you say otherwise

The most common data bug: two things that look like separate copies are one object.

| Case | Result |
|---|---|
| `load("res://data/parcel_express.tres")` twice | the same object both times (`e1 == e2`): change one, both change |
| a `[sub_resource]` assigned to a node in a scene, the scene instanced twice | both instances hold the same resource |
| the same, with `resource_local_to_scene = true` on the sub-resource | each instance gets its own |
| `[a, a]` in an array | one object in two slots |
| `a.duplicate()` | a separate copy; `duplicate(true)` copies nested resources too |

So: data shared on purpose (a parcel kind's definition) is loaded and read; state that changes
per instance (this parcel's remaining time) lives on the node, or in a `duplicate()` made when the
node is created, or the sub-resource is marked local to scene.

## @export

| Annotation | For |
|---|---|
| `@export var reward: int = 10` | an inspector field saved in the scene or `.tres` |
| `@export_range(min, max, step, hints)` | a slider and a range in the inspector; code is not held to it (`set("unclamped", 99)` on a 0 to 10 range keeps 99): clamp in a setter |
| `@export_enum("Small", "Medium", "Large") var size_name: String` | a string or int from a fixed list |
| `@export_file("*.tres") var next_route: String` | a path picked in the inspector |
| `@export_group("Delivery")` | groups the fields below it in the inspector |
| `@export_storage` | saved but not shown: its property usage has the storage flag and not the editor one |
| `@export var data: ParcelData` (a preload constant or `class_name` type) | a slot for a resource of that type |

Exported values in a scene or `.tres` override the script's defaults. A key the script does not
have is dropped silently: a `.tres` with `wieght = 3.0` loads without a message, so a renamed
exported variable loses every saved value (`godot-scene-files` → `reference/tscn-format.md`).
Every annotation above compiles in one script, `@export var data: ParcelData` with a `preload`
constant as the type included; how the inspector draws each hint is editor behaviour, outside a
headless check.

## @tool

`@tool` on the first line makes a script run inside the editor too: setters, `_ready`, `_process`
then run on the scene being edited. Guard what must only happen in the game:

```gdscript
@tool
extends Node2D

@export var lane_count: int = 3:
	set(value):
		lane_count = maxi(value, 1)
		if Engine.is_editor_hint():
			queue_redraw()         # editor preview only
```

- In a headless `-s` run, `Engine.is_editor_hint()` is false, also inside a `@tool` script, so
  a headless test runs the game branch. What a `@tool` script does inside the editor cannot be
  checked headless: try its editor branch in the editor, on a copy of the scene.
- A `@tool` script that frees or adds nodes in the editor changes the scene the user is editing,
  and the next save writes it. Keep editor branches to previews and validation.
- `@export_tool_button("Rebuild route") var rebuild: Callable = _rebuild` puts a button in the
  inspector of a `@tool` script; editor only.
