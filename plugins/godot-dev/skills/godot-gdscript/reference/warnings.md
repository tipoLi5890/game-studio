# Warnings as errors

Every GDScript warning has a project setting `debug/gdscript/warnings/<name>` with a level:
0 ignore, 1 warn, 2 error. At level 2 the script **fails to load**:

```text
SCRIPT ERROR: Parse Error: Variable "speed" has no static type. (Warning treated as error.)
          at: GDScript::reload (res://src/courier_untyped.gd:4)
ERROR: Failed to load script "res://src/courier_untyped.gd" with error "Parse error".
```

That is the point: a headless loader sees a load failure, while a level-1 warning prints
**nothing** in a headless load or with `--check-only`. Level 1 is for the editor's warning panel;
a gate needs level 2. Godot still exits 0 after the failure, so the gate reads the lines, not the
exit code (`godot-verify` → `reference/markers.md`).

## The strict profile

`scripts/gdscript_strict.py settings` prints it as a `[debug]` block for `project.godot`:

```ini
[debug]

gdscript/warnings/untyped_declaration=2
gdscript/warnings/unsafe_property_access=2
gdscript/warnings/unsafe_method_access=2
...
```

Each warning, what trips it in a headless load, and the fix:

| Warning | Tripped by | Message (after "Parse Error:") | Fix |
|---|---|---|---|
| `untyped_declaration` | `var speed = 4.0` · `func deliver(parcel):` · `func eta(d: float):` · `func(x): return x` | Variable "speed" has no static type. · Parameter "parcel" has no static type. · Function "eta()" has no static return type. · Function "<anonymous lambda>()" has no static return type. | `var speed: float = 4.0` or `var speed := 4.0`; type every parameter and return, lambdas too |
| `unsafe_method_access` | `var n: Node = get_node("Courier")` then `n.deliver()` | The method "deliver()" is not present on the inferred type "Node" (but may be present on a subtype). | type the variable as the script: `var c: CourierScript = get_node("Courier") as CourierScript` |
| `unsafe_property_access` | `get_parent().speed` through a `Node` | The property "speed" is not present on the inferred type "Node" ... | the same |
| `unsafe_call_argument` | `f(d["a"])` with `func f(x: int)`; `int(d["n"])` | The argument 1 of the function "f()" requires the subtype "int" but the supertype "Variant" was provided. | take the Variant into a typed local first: `var n: float = d["n"]`, then `int(n)` |
| `unsafe_cast` | `get_script() as Script`, `json.data as Dictionary` | Casting "Variant" to "Script" is unsafe. | a typed local (`var s: Script = get_script()`), or test with `is` first |
| `integer_division` | `n / 2` with two ints | Integer division. Decimal part will be discarded. | `n / 2.0`, or say so: `@warning_ignore("integer_division")` |
| `narrowing_conversion` | `var y: int = x` with `x: float` | Narrowing conversion (float is converted to int and loses precision). | `int(x)`, `roundi(x)`, `floori(x)` |
| `confusable_capture_reassignment` | `count += 1` inside a lambda, `count` a local | Reassigning lambda capture does not modify the outer local variable "count". | capture an `Array` or `Dictionary` and change its contents (`reference/signals-await.md`) |
| `int_as_enum_without_cast` | `size = 1` with `var size: Size` | Integer used when an enum value is expected. ... | `size = Size.MEDIUM`, or `1 as Size` |
| `shadowed_variable` | a parameter `speed` in a class with `var speed` | The local function parameter "speed" is shadowing an already-declared variable at line 3 in the current class. | rename one |
| `unused_variable`, `unused_parameter` | a local never read; a signal handler's unused argument | The local variable "unused" is declared but never used ... | delete it, or prefix `_`: `func _on_body_entered(_body: Node2D)` |
| `standalone_expression` | `1 + 2` on a line of its own | Standalone expression (the line may have no effect). | delete it |
| `unreachable_code` | a statement after `return` | Unreachable code (statement after return) in function "f()". | delete it |

Also raised to 2 by the profile, with no example in the table: `unused_local_constant`,
`unused_private_class_variable`, `shadowed_variable_base_class`, `shadowed_global_identifier`,
`unassigned_variable`, `redundant_await`, `incompatible_ternary`.

Left at their defaults on purpose:

- `inferred_declaration` (0): `:=` is allowed. A `:=` whose value has no type is a **hard parse
  error at any level**: `var x := d["a"]` gives "Cannot infer the type of "x" variable because the
  value doesn't have a set type." with no "(Warning treated as error.)".
- `return_value_discarded` (0): too many engine calls return a value nobody needs.
- `unused_signal` (1): a signal another script emits counts as unused in its own class.
- `missing_await` (0).

Already errors by default (level 2) in this engine, so a project without the profile still fails
on them: `get_node_default_without_onready` (a class-level `var sign_node: Node = $Sign`: "The
default value uses "$" which won't return nodes in the scene tree before "_ready()" is called. Use
the "@onready" annotation to solve this."), `inference_on_variant`, `native_method_override`,
`onready_with_export`.

## Narrowing the rule

| Need | How | Behaviour |
|---|---|---|
| one declaration | `@warning_ignore("untyped_declaration")` on the line above | the next `var` loads under the profile |
| a region | `@warning_ignore_start("integer_division")` ... `@warning_ignore_restore("integer_division")` | run `check` on the file before relying on it |
| a whole folder (third-party code, an old module) | `debug/gdscript/warnings/directory_rules`, a Dictionary of folder to level; the default is `{ "res://addons": 0 }` | `{"res://addons": 0, "res://legacy": 0}` lets an untyped script in `res://legacy` load under the profile |
| a check on a copy, the project untouched | the same keys in an `override.cfg` beside `project.godot`; it overrides the project's values | raises `untyped_declaration` to 2 for a project without it |

`gdscript_strict.py check PATH` uses the last row: it copies the project to a temp folder and
gives the copy a `config/name` of its own (an `--import` names the `user://` folder from
`project.godot`, not from `override.cfg`), writes the profile to the copy's `override.cfg`,
imports it once, loads every `.gd` with a `Logger` tap, and prints one `FAIL` line per message.
`res://addons/` is skipped unless `--include-addons`, which also clears `directory_rules` in the
copy so the add-ons are held to the profile; a script built into a `.tscn` is not loaded. Exit 0 clean, 2 a script failed, 3 nothing verified,
1 usage.

## Adopting it in a project that is not typed yet

1. Run `gdscript_strict.py check .` and count the `FAIL` lines per warning.
2. Put the profile in `project.godot` with the noisy warnings at 1 and the rest at 2.
3. Fix folder by folder; `directory_rules` holds the untouched folders at 0 meanwhile.
4. Raise each warning to 2 once its count is zero, and keep the check in CI.

How the editor shows these warnings, and whether an exported game reports them, is outside
`check`: it loads scripts headless and runs no export.
