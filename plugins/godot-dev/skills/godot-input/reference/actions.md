# Actions: project.godot, runtime, devices, mouse

## In project.godot

Each action is one entry of the `[input]` section: a deadzone and a list of events written as
`Object(...)` with every property of the event. This is what `ProjectSettings.save()` writes; a
hand-written entry in the same shape loads the same way.

```ini
[input]

jump={
"deadzone": 0.2,
"events": [Object(InputEventKey,"resource_local_to_scene":false,"resource_name":"","device":-1,"window_id":0,"alt_pressed":false,"shift_pressed":false,"ctrl_pressed":false,"meta_pressed":false,"pressed":false,"keycode":0,"physical_keycode":32,"key_label":0,"unicode":0,"location":0,"echo":false,"script":null)
, Object(InputEventJoypadButton,"resource_local_to_scene":false,"resource_name":"","device":-1,"button_index":0,"pressure":0.0,"pressed":false,"script":null)
]
}
move_left={
"deadzone": 0.2,
"events": [Object(InputEventJoypadMotion,"resource_local_to_scene":false,"resource_name":"","device":-1,"axis":0,"axis_value":-1.0,"script":null)
]
}
```

- `physical_keycode` 32 is Space and `keycode` 0 leaves the layout's key out of it: the event
  matches by position. The numbers are the global key, pad button and pad axis enums (`KEY_SPACE`
  32, `JOY_BUTTON_A` 0, `JOY_AXIS_LEFT_X` 0).
- A stick direction is one `InputEventJoypadMotion` per action with the sign in `axis_value`:
  `move_left` holds axis 0 at -1.0, `move_right` axis 0 at +1.0.
- The engine adds its own `ui_*` actions (`ui_accept`, `ui_cancel`, `ui_left` ... and the
  `ui_text_*` editing actions) to every project; an empty project already has dozens. An entry
  named `ui_accept` in `[input]` replaces the engine's bindings for it.

## At runtime

```gdscript
InputMap.add_action("dash")                       # deadzone 0.2 unless given
var key := InputEventKey.new()
key.physical_keycode = KEY_X
InputMap.action_add_event("dash", key)
InputMap.action_erase_events("dash")              # every event of the action
InputMap.load_from_project_settings()             # back to project.godot
```

- `ProjectSettings.set_setting("input/dash", {...})` does not create the action;
  `InputMap.load_from_project_settings` reads every `input/*` setting again, which creates it,
  and **drops every action that was added at runtime**. Use it as a reset, not as an update.
- An action that does not exist is not an error until a line reads it:
  `Input.is_action_pressed("jmup")` returns false and prints
  `ERROR: The InputMap action "jmup" doesn't exist.` each time it runs. `scripts/input_check.py`
  finds these without running the game.

## Devices and several pads

| Event | Default `device` | In an action |
|---|---|---|
| `InputEventKey` | 16 (`InputEvent.DEVICE_ID_KEYBOARD`) | matches keyboard events |
| `InputEventMouseButton` | 32 (`InputEvent.DEVICE_ID_MOUSE`) | matches mouse events |
| `InputEventJoypadButton`, `InputEventJoypadMotion` | 0 | **only pad 0** |
| any event with `device` -1 | — | every device |

A pad event created in code has device 0, so an action built from it ignores pad 1. Set
`device = -1` for "any pad" (the editor's "All Devices"), or keep the number for local
multiplayer:

```gdscript
for player in 2:
	var action := "p%d_jump" % (player + 1)
	InputMap.add_action(action)
	var button := InputEventJoypadButton.new()
	button.button_index = JOY_BUTTON_A
	button.device = player
	InputMap.action_add_event(action, button)
```

Pads that come and go: `Input.get_connected_joypads` and the `Input.joy_connection_changed`
signal. This is guidance: the selftest attaches no pad, so check connection handling with a real
pad.

## Deadzones and strength

Each action has a deadzone (0.2 by default). Past it, the strength is rescaled to 0..1: a stick
at 0.3 on a 0.2 action reads `Input.get_action_strength` 0.125, while
`Input.get_action_raw_strength` keeps 0.3; below the deadzone both strength and vector are 0.
`Input.get_vector` takes four actions and returns a vector of length at most 1, with a circular
deadzone (by default the average of the four actions' deadzones). `Input.action_press(action,
strength)` sets the strength directly: 0.5 reads 0.5.

Read movement with `get_vector`, never as four booleans: diagonals stay length 1 and a half-pushed
stick walks.

## Mouse

- **Look (3D, or a free-aim 2D camera).** Capture the mouse with
  `Input.mouse_mode = Input.MOUSE_MODE_CAPTURED` and add `InputEventMouseMotion.screen_relative`
  (unscaled screen pixels, independent of the window's stretch) times a sensitivity, in
  `_unhandled_input`, so clicks on UI do not turn the camera. The reader does this into `look`,
  reset every tick. Headless there is no cursor to capture, so the tests inject motion with
  `look_needs_capture = false`.
- **Aim (2D).** From a `Node2D`: `(get_global_mouse_position() - global_position).normalized()`
  (`CanvasItem.get_global_mouse_position` is relative to the `CanvasLayer` that holds the node,
  the same space as its `global_position`). With a pad, aim from a second stick:
  `Input.get_vector("aim_left", "aim_right", "aim_up", "aim_down")`. Pick between the two by the
  reader's `last_device`, and keep the last stick direction when the stick is centred.
- `_input` sees every event before the GUI; `Node._unhandled_input` only what no `Control`
  consumed. Gameplay listens in `_unhandled_input`.

Mouse capture, cursor shapes and real pointer motion need a window and a desktop session; a
headless run cannot check them, so judge them in a windowed run.
