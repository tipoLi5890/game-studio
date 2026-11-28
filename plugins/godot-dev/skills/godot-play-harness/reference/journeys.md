# Journeys

> Part of `godot-play-harness`. A journey boots the game into one situation, drives the
> player's own actions, samples every frame into `timeline.jsonl`, checks invariants, and quits
> with a sentinel line. `scripts/journey_run.py` runs one and gives the verdict.

## How a journey boots

A journey is a **normal run of the game**, not a `-s` script:

```bash
godot --headless -l en --path . --fixed-fps 60 --quit-after 3600 -- \
    --journey=res://journeys/approach_gate_journey.gd --journey-out=/tmp/journeys --seed=7
```

The Situations autoload (`resources/situations.gd`) reads the arguments after `--`, loads the
journey's Node script, and adds it as its own child. Two reasons it is not a `SceneTree` script
run with `-s`:

- A `-s` script is compiled before autoloads are registered: naming Situations in it fails with
  `SCRIPT ERROR: Compile Error: Identifier not found: Situations`.
- In a `-s` script's `_initialize()` the autoload node exists but its `_ready()` has not run.

Under the autoload, the journey survives `change_scene_to_file()` (an autoload's children are not
part of the current scene), runs while the tree is paused (Situations sets
`PROCESS_MODE_ALWAYS`), and can name Situations with static types.

The same autoload serves a person: `godot --path . -- --situation=gate-approach` starts the game
and enters that moment, for play or for a screenshot. A journey run passes no `--situation`; the
journey enters its own.

## Wiring a project

1. Copy `resources/situations.gd`, `resources/game_probe.gd` and `resources/journey_recorder.gd`
   into one folder (say `res://harness/`): `situations.gd` preloads the other two by relative path.
2. Register `situations.gd` as the autoload Situations: in `project.godot`'s `[autoload]`
   section, `Situations="*res://harness/situations.gd"` (the `*` makes it a global name).
3. Copy `templates/courier_situations.gd`, change it to the game's own nodes and transitions, and
   name it in `project.godot`:

   ```ini
   [harness]

   situations_script="res://journeys/courier_situations.gd"
   ```

   Situations creates that object once at startup and calls its `register()`.
4. Copy `templates/approach_gate_journey.gd` for the first journey.

Everything shipped here is statically typed and loads with
`debug/gdscript/warnings/untyped_declaration=2`, the setting `godot-new-project` writes.

## Situations: enter through the game's own transition

`Situations.add(id, enter, members, timeout_s)` declares a moment. `enter` is a Callable that may
`await`; it performs the game's own transition (`change_scene_to_file()`, then the route's
`start_at("GateApproach")`). Assigning `phase = "approach"` by hand gives the right label with none
of the work done, and readiness then passes on an empty moment.

`members` are probe readiness members. `enter()` waits until every one is true and prints one of:

```
[SITUATION] READY gate-approach frames=5
[SITUATION] TIMEOUT gate-approach not ready after 600 frames (0.0s): gate_shape
```

The timeout is `timeout_s` of wall clock **or** `timeout_s` x `Engine.physics_ticks_per_second`
frames, whichever comes first. Under `--fixed-fps 60` a headless run is not throttled: thousands of
frames pass per wall-clock second, so a wait on the clock alone outlasts the `--quit-after`
backstop and the run ends with no message at all. The frame count keeps the timeout in game
time.

Readiness is a **set**, re-evaluated on every poll: the visible gate, its collision shape and the
courier on the ledge must all be true in the same pass. A member is a predicate that looks the node
up each time (`_node("Gate/Shape")`), never a bool set during a load that may have been cancelled
or a reference to a node that a scene change freed. An empty set reads as not ready.

## Driving input

| Call | Reaches | Use it for |
|---|---|---|
| `Input.parse_input_event()` with an `InputEventAction` | `_input`, `_unhandled_input`, `Input.is_action_pressed`, `Input.is_action_just_pressed` | the default: a press as the game's input code sees a player's |
| `Input.parse_input_event()` with an `InputEventKey` (`physical_keycode` = `KEY_D`) | the same, through the project's input map | testing the binding itself |
| `Input.action_press()` / `Input.action_release()` | polling only (`is_action_pressed`, `get_axis`) | never for a game that reads presses in `_unhandled_input` |

Three jump presses, one of each kind, count three in `_physics_process` polling and two in
`_unhandled_input`: the one `Input.action_press()` sends never reaches it. A
journey that drives with `action_press()` passes on a game whose real players cannot jump.

Hold a press across frames by sending `pressed = true` once and `pressed = false` later; release
every action before `finish_journey()`.

## Fixed step, seeds and replay

- `--fixed-fps 60` gives every frame a delta of 1/60 s and drops real-time sync: physics and
  `_process` advance exactly as at 60 fps, as fast as the machine runs. Size `--quit-after` above
  the journey's frame budget (situation timeout + `MAX_FRAMES` + slack).
- A journey that varies its input draws from a `RandomNumberGenerator` seeded from `--seed`
  (`Situations.arg("seed", "1")`), and the recorder writes the seed into the meta line's `params`.
  Two runs of the template with the same seed give identical samples apart from `ut` (the wall
  clock), and another seed gives other samples. Replaying a red run is then one command. Replay on
  another machine or another engine build is guidance: compare the two timelines before trusting it.
- `t` and `frame` are the clocks to assert on; `ut` is wall clock and differs on every run.

## Invariants worth asserting

Assert **transitions and bounds**, never exact values: `vel.x <= 260` over the run survives the
next tuning pass, `pos.x == 456.668` does not. The template checks two per sample (the run speed
bound, `state` never null) and one per run (the courier passed the gate within `MAX_FRAMES`);
`journey_run.py` adds rules over the whole timeline:

```bash
python3 scripts/journey_run.py --project . --journey res://journeys/approach_gate_journey.gd \
    --out /tmp/journeys --seed 7 --max vel.x:260 --milestone arrival \
    --monotonic state:approach,passed --no-null cam --together gate,gate_shape
```

- **Count samples first.** `samples=0` makes every per-sample rule pass over an empty list;
  `--min-samples` (default 1) fails it.
- **A milestone is the game's own event**, read through the probe (`state` turning `passed`), not
  a position threshold the journey guessed. Filter physics events by body: unfiltered, the gate's
  `body_entered` fires for the ledge on frame 2.
- **Delete the journey folder per run.** `open()` removes the previous `timeline.jsonl` and
  `NN_*.png` of that journey, so one folder never mixes two runs.

## The verdict

`journey_run.py` turns what Godot prints into an exit code, because Godot exits 0 after script
errors (`godot-verify` → `reference/traps.md`):

| Outcome | Exit |
|---|---|
| `JOURNEY_DONE ...`, no marker line, no violation, every rule held | 0 |
| any `SCRIPT ERROR:`, `SHADER ERROR:`, `ERROR:` or `WARNING:` line; a crash; a journey violation; a broken rule; a timeline that breaks timeline/1 | 2 |
| no binary, a wall-clock timeout, or no `JOURNEY_DONE` (the backstop ended an unfinished run) | 3 |
| a usage error; `--movie` or `--capture` without `--windowed` | 1 |

A run whose exit code is negative counts as a crash even after the sentinel: a lambda left
registered as a custom monitor can print the sentinel and no marker line, then exit -6 at quit
(`godot-profiling`). A probe value that errors prints `SCRIPT ERROR:` and the journey carries on,
so the marker, not the journey, catches it.

## The probe, in one screen

| Key | Godot source |
|---|---|
| `frame`, `t`, `dt`, `ut`, `timeScale` | `Engine.get_process_frames()`; the sum of process deltas; the last delta; wall seconds since the probe started; `Engine.time_scale` |
| `scene`, `situation`, `state`, `cam` | the current scene's file name; the situation entered; `set_state()`; the viewport's current `Camera2D` or `Camera3D` |
| `pos`, `vel`, `speed` | the player's `global_position` (2D as `[x, y, 0]`); `set_player(node, velocity_source)`, else `CharacterBody2D.velocity`, `RigidBody2D.linear_velocity` and the 3D twins, else the position delta |
| `ready{}`, `allReady` | every `ready_member()` predicate, evaluated now |
| `counts{}`, `custom{}` | `count()` and `register()` |

The probe reads and never writes. `state` comes from the game's own state machine; a probe that
keeps its own copy starts lying the day the two diverge. A frame-time value belongs in `custom`
only as a number the journey measures itself; the engine's time monitors refresh once a second
(`godot-profiling`).
