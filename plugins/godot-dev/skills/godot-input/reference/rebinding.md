# Rebinding: capture, swap, save, load

`resources/rebind_store.gd` is a `RefCounted` with no globals. It owns one list of rebindable
actions and one file; everything else stays in the InputMap.

## The flow

```gdscript
const RebindStore = preload("res://input/rebind_store.gd")
var store := RebindStore.new(PackedStringArray(["jump", "dash", "move_left", "move_right"]))
var waiting_for := ""                       # the action whose "press a key" prompt is open

func _ready() -> void:
	for problem in store.load_bindings():   # at boot, before the player moves
		push_warning(problem)

func _input(event: InputEvent) -> void:
	if waiting_for.is_empty() or not RebindStore.capturable(event):
		return
	get_viewport().set_input_as_handled()   # the key that rebinds does not also act
	var displaced := store.rebind(waiting_for, event)
	if not displaced.is_empty():
		show_swap_notice(displaced)          # "dash moved to the old key"
	store.save_bindings()
	waiting_for = ""
```

- **Capture in `_input`**, before the GUI and the game: the prompt is the only listener.
  `capturable()` accepts a key, mouse button or pad button going down (no echoes, no releases) and
  a stick or trigger pushed past half way; mouse motion and small stick drift never bind.
- **One event per family.** `rebind()` replaces the action's keyboard-or-mouse event when a key is
  captured, and its pad event when a pad is, so rebinding the keyboard keeps the pad binding.
- **Conflicts swap.** When another rebindable action already answers to the new event, it loses it
  and takes the action's old event; `rebind()` returns its name so the UI can say so. Actions
  outside the list (`ui_*`, debug keys) are never touched.
- **Keys are stored by physical position** (`physical_keycode`), pads by button or axis and sign,
  with device -1, so a binding made on pad 2 works on pad 1 tomorrow.

## The file

`save_bindings()` writes JSON (default `user://input_bindings.json`), format 1:

```json
{
	"bindings": {
		"dash": [{"physical_keycode": 67, "type": "key"}],
		"jump": [{"button_index": 0, "type": "joy_button"}, {"physical_keycode": 88, "type": "key"}]
	},
	"format": 1
}
```

Plain fields, never serialised objects: `str_to_var` or a `ConfigFile` holding `Object(...)`
would build whatever class a hand-edited file names. `load_bindings()`:

- does nothing when the file does not exist (nothing rebound yet);
- returns a list of problems instead of printing them, so the caller decides whether a corrupt
  file is a warning or a reset;
- skips an action that is not in the rebindable list or not in the InputMap;
- keeps an action's current binding when any of its entries does not parse.

`reset()` calls `InputMap.load_from_project_settings`, which restores `project.godot` **and drops
every action added at runtime** — add those again after a reset. Delete the file too, or the next
boot loads the old bindings again.

`user://` is the per-project user data folder (`OS.get_user_data_dir`), named after
`application/config/name`; renaming the project moves it, and the saved bindings with it. Save
other settings beside it with `godot-scene-flow`.

## What the selftest proves

In one process: rebind `jump` from Space to C (the pad binding stays), then to X, which `dash`
held, so `dash` takes C; save. In a second process started from `project.godot` (jump = Space,
dash = X): load, and X now presses `jump` and not `dash`; `reset()` brings Space back; a file with
an unparsable `jump` entry and an unknown action reports two problems and leaves `jump` alone.

## Showing the binding

Show the key's label on the player's keyboard, not its US position:
`DisplayServer.keyboard_get_label_from_physical(physical_keycode)` with `OS.get_keycode_string`.
Pad glyphs depend on the pad (`Input.get_joy_name`); the reader's `last_device` says which set of
prompts to draw (`godot-ui`). Label lookup needs a real keyboard layout, which a headless run
does not have: check it in a windowed run.
