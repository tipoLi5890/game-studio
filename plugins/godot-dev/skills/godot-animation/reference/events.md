# Events — method tracks, the bridge's signal, and when a call lands

> Part of the `godot-animation` skill. The numbers below are for clips built in code and run
> headless: a 1 s looping run with `foot_left` at 0.25 s and `foot_right` at 0.75 s, at 60
> updates a second.

## 1. A method track

A `TYPE_METHOD` track calls a method on the node its path names, relative to the mixer's root node
(`AnimationMixer.root_node`, the player's or tree's parent by default):

```gdscript
var calls: int = clip.add_track(Animation.TYPE_METHOD)
clip.track_set_path(calls, NodePath("AnimationBridge"))
clip.track_insert_key(calls, 0.25, {"method": "anim_event", "args": [&"foot_left"]})
clip.track_insert_key(calls, 0.75, {"method": "anim_event", "args": [&"foot_right"]})
```

Point every clip's events at one node, `resources/animation_bridge.gd`, and key one method,
`anim_event(name)`. The bridge re-emits it as `animation_event(event)`; footstep sounds, hit
windows and the parcel hand-off connect to that signal, and no clip names a gameplay method.

When the target has no such method, nothing stops: each key prints
`ERROR: Error calling deferred method: 'Node3D::on_step': Method not found.` and play goes on. A
gate that scans for `ERROR:` lines catches a renamed method; the game does not.

## 2. When the call lands

| Behaviour | Consequence |
|---|---|
| Calls are deferred by default (`callback_mode_method` 0): none has run right after `advance()`, both have by the next frame | do not read an event's effect in the same line that advanced the mixer; wait a frame |
| One update of 0.9 s fires both keys it crosses | a long frame does not skip an event |
| In the state machine, keys at 0.25 and 0.75 s of a state entered at update 1 fire at updates 16 and 46, then 76 and 106 | two per loop, at the key's time after the state's first update |

A clip that is blending out may still be playing its keys; an event that must happen once (a hit,
the parcel changing hands) is safer checked against `current_state()` as well.

## 3. Testing them

`scripts/tree_probe.py --bridge <path to the bridge>` records every `animation_event` with its
frame, and `--expect-events N` fails the run when the count differs:

```bash
python3 scripts/tree_probe.py --project . --scene res://courier_3d.tscn --tree Courier/AnimationTree \
    --bridge Courier/AnimationBridge --set 1:parameters/Locomotion/blend_position=2 \
    --frames 120 --expect-events 4
```

In the game's own tests, connect to the bridge's `animation_event` and advance the tree by hand
(Manual process mode); the deferred calls arrive on the following frame, so let a frame pass before
counting (`godot-testing` → `reference/runner.md`).

## 4. Signals the mixer already has

`AnimationMixer.animation_finished(anim_name)` fires when a clip that does not loop reaches its
end, and `AnimationMixer.animation_started`; a looping clip never finishes. A state machine's own
transitions are better read through the bridge's `state_changed(previous, current)`, which
compares `get_current_node()` after each update.
