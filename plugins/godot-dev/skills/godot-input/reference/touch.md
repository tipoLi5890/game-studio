# Touch: a stick, buttons, several fingers

Touch fills the same actions as a pad, so the motor never learns that a phone exists.

## The events

| Event | Fields that matter |
|---|---|
| `InputEventScreenTouch` | `index` (which finger), `position` (viewport pixels), `pressed`, `canceled`, `double_tap` |
| `InputEventScreenDrag` | `index`, `position`, `relative`, `screen_relative`, `velocity` |

Every finger keeps its `index` from touch-down to touch-up. Follow one finger by index; never
assume the first touch is the stick, because the thumb on the jump button may land first.

`input_devices/pointing/emulate_mouse_from_touch` (on by default) also turns the first finger into
mouse events, so `Control` buttons work with a finger. Gameplay code that also listens to the mouse
then sees the same finger twice: read touch events or mouse events in one place, not both.

## The stick: resources/virtual_stick.gd

A `Control` on a `CanvasLayer`. A finger that lands inside its rectangle owns it until that finger
lifts; the drag from the landing point divided by `radius` (clamped to length 1) presses
`move_left`/`move_right`/`move_up`/`move_down` with `Input.action_press(action, strength)`. The
motor keeps reading `Input.get_vector` through the reader.

```
[node name="TouchControls" type="CanvasLayer" parent="."]

[node name="Stick" type="Control" parent="TouchControls"]
offset_top = 400.0
offset_right = 240.0
offset_bottom = 640.0
script = ExtResource("virtual_stick")
radius = 64.0
```

What the selftest pins: a drag of one radius to the right reads (1, 0); half a radius up reads
`move_up` at 0.5 with `move_right` released; a second finger outside the stick changes nothing;
lifting the owning finger returns the vector to zero.

- The stick compares the touch `position` (viewport pixels) with the Control's global rectangle,
  which holds on a `CanvasLayer` without a transform. Under a stretched or scaled canvas, convert
  first (`get_viewport().get_screen_transform()` / `get_global_transform_with_canvas()`).
- `action_press` with a strength does not go through the action's deadzone: the stick's own
  `radius` is the only scaling. Add a dead centre in `_apply` if small thumb drift moves the
  character.
- It releases its actions when it leaves the tree or the app loses focus, so a phone call does not
  leave the courier running.

## Buttons: TouchScreenButton

`TouchScreenButton` is a `Node2D` with a `shape` and an `action`: the button presses that action
(the class reference: "Actions can be handled with InputEventAction"), so `jump` from a touch
button reaches the reader's buffer like a key. `visibility_mode` =
`TouchScreenButton.VISIBILITY_TOUCHSCREEN_ONLY` keeps it for touch screens; `passby_press` emits
`pressed` when a finger slides onto it. `scripts/input_check.py` reads its `action = "..."` line
in scenes, so a renamed action fails the lint. The selftest does not drive the button itself:
check it on a device.

## What is not covered here

The headless tests inject touch events with `Input.parse_input_event`; how a real screen reports
fingers (palm rejection, the system's edge gestures, multi-touch limits per device), safe areas and
`TouchScreenButton` hit-testing are guidance: a headless run cannot show them, so check them on a
device. Layout of the overlay for several screen sizes: `godot-ui`. Running on a phone:
`godot-export`.
