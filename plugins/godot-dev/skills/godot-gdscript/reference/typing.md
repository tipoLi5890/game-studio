# Static typing

Typed GDScript is checked when the script loads: a typo in a member, a call that cannot exist, a
wrong argument count become load errors a headless gate sees, instead of run-time errors in the
one branch nobody played. Typing everything is also what makes the strict profile
(`reference/warnings.md`) usable.

## Declarations

| Form | Type | Notes |
|---|---|---|
| `var speed: float = 4.0` | declared | always works |
| `var speed := 4.0` | inferred from the value | allowed by the profile (`inferred_declaration` stays 0) |
| `var x := d["a"]` (a `Dictionary` value, an untyped `Array` element, `get()`) | none | **a parse error at any warning level**: "Cannot infer the type of "x" variable because the value doesn't have a set type." Declare it: `var x: int = d["a"]` |
| `var x: int = d["a"]` | declared, from a Variant | loads under the profile; converted when it runs: a float 2.7 becomes 2 without a word, a String is a run-time error ("Trying to assign value of type 'String' to a variable of type 'int'.") |
| `func eta(d: float) -> float:` | parameters and return | `-> void` for none |
| `for parcel: ParcelData in carrying:` | a typed loop variable | an untyped `for p in parcels:` and `for i in 3:` are not flagged by `untyped_declaration` |
| `func(id: StringName) -> void: ...` | a typed lambda | untyped lambdas trip the profile like functions |
| `func sum(...values: Array) -> int:` | a variadic function | `sum(1, 2, 3)` returns 6 |

## Arrays and dictionaries

```gdscript
var carrying: Array[ParcelData] = []
var gate_codes: Dictionary[StringName, int] = {&"north_gate": 1}
```

- A typed array refuses the wrong element at run time: `typed.assign([3, "four"])` on an
  `Array[int]` prints `ERROR: Unable to convert array index 1 from "String" to "int".` and leaves
  the array as it was.
- A typed dictionary (`Dictionary[StringName, int]`) works like one; `is_typed_key()` reports
  true.
- Reading from an untyped `Dictionary` or `Array` gives a Variant: put it in a typed local before
  passing it on, or the profile's `unsafe_call_argument` refuses the call.

## Variants, casts and `is`

| Code | Under the profile |
|---|---|
| `var s: Script = get_script()` | loads: a typed local takes a Variant and is checked at run time |
| `get_script() as Script` | refused: "Casting "Variant" to "Script" is unsafe." |
| `parent as Node2D` with `parent: Node` | loads: a cast between known types; null if it is not one |
| `int(d["n"])` | refused (`unsafe_call_argument`); `var n: float = d["n"]` then `int(n)` loads |
| `if v is String:` / `if v is not String:` | both forms work |
| `size = 1` with `var size: Size` | refused (`int_as_enum_without_cast`); an engine call returning an enum into a typed variable (`var err: Error = DirAccess.make_dir_absolute(path)`, a `ResourceLoader.ThreadLoadStatus`) is not flagged |

## Getting a type for another script: `class_name` or `preload`

| | `class_name Courier` | `const Courier = preload("courier.gd")` |
|---|---|---|
| Scope | global: every script in the project, and the editor's dialogs | the file that declares the constant |
| Needs | an `--import` to write `.godot/global_script_class_cache.cfg` first | nothing: a relative path resolves against the script's folder |
| Two scripts claim the name | one wins; loading the other fails with "Class "Courier" hides a global script class." | no conflict: each constant is local |
| Usable as a type | `var c: Courier` | `var c: Courier` too, the constant is a type |
| Use it for | types the editor must list by name (a custom `Resource` in the New Resource dialog, a node in the Create Node dialog) and types shared by the whole project | everything else, and anything meant to be copied between projects |

The templates here use `preload`; `godot-dev` resources reach each other the same way, so a
copied folder does not claim global names in your project. A `load()` that comes back non-null
is not proof the script compiled: the "hides a global script class" script still returns a
non-null object. Check for error lines.

## Abstract classes

```gdscript
@abstract
extends Node

@abstract func alert_level() -> int

func describe() -> String:
	return "%s level %d" % [name, alert_level()]
```

A subclass (`extends "base_sentry.gd"`) that implements `alert_level()` works; `new()` on the
abstract script itself is a parse error in the calling script: "Cannot construct abstract
class".

## Inner classes

`class Tap extends Logger:` inside a script is a type local to it, used as `var tap: Tap =
Tap.new()`; the headless loaders in this plugin are built that way.
