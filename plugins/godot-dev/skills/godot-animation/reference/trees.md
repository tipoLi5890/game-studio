# Trees — AnimationPlayer, libraries, AnimationTree state machines and blend spaces

> Part of the `godot-animation` skill. The examples are clips and trees built in code and run
> headless (`scripts/tree_probe.py --selftest` builds the courier's).

## 1. AnimationPlayer and its libraries

Clips live in `AnimationLibrary` resources; a player holds several, keyed by name. The import puts
a model's clips in the library `""`, so they are played by their own name (Run); a library added
under a name prefixes its clips (`courier/Run`):

```gdscript
var player: AnimationPlayer = $Courier/AnimationPlayer
player.add_animation_library(&"courier", load("res://anims/courier_clips.glb"))   # imported as AnimationLibrary
player.play(&"courier/Run")
```

Building a library in code (tests, procedural clips):

```gdscript
var clip: Animation = Animation.new()
clip.length = 1.0
clip.loop_mode = Animation.LOOP_LINEAR
var track: int = clip.add_track(Animation.TYPE_POSITION_3D)
clip.track_set_path(track, NodePath("Skeleton3D:Root"))
clip.position_track_insert_key(track, 0.0, Vector3.ZERO)
clip.position_track_insert_key(track, 1.0, Vector3(0, 0, 2))
var lib: AnimationLibrary = AnimationLibrary.new()
lib.add_animation(&"run", clip)
player.add_animation_library(&"", lib)
```

### A value that sticks after a clip change

Clip `wave` keys `Flag:position:x` to 1, clip `idle` has no track for it. After `play(&"wave")`
then `play(&"idle")`, x **stays at 1**: a clip without a track leaves the property where the last
clip put it. A RESET clip alone changes nothing; with `AnimationMixer.deterministic` on and a
`RESET` clip keying x to 0, x goes back to 0. Either key the property in every clip that must
set it, or keep a RESET clip and turn `deterministic` on (it is off by default). An import makes a
RESET clip from the rest pose with `animation/import_rest_as_RESET=true` (seven tracks on the
courier). `reset_on_save` (on by default) is the editor's: it applies RESET before saving a scene.

## 2. AnimationTree: the state machine

A tree reads its clips from a player (`AnimationTree.anim_player`) and its graph from
`AnimationTree.tree_root`. Gameplay sets parameters; the machine moves between states.

```gdscript
var machine: AnimationNodeStateMachine = AnimationNodeStateMachine.new()
machine.add_node(&"Locomotion", locomotion)      # a blend space, section 3
machine.add_node(&"Jump", jump)                  # an AnimationNodeAnimation
var start: AnimationNodeStateMachineTransition = AnimationNodeStateMachineTransition.new()
start.advance_mode = AnimationNodeStateMachineTransition.ADVANCE_MODE_AUTO
machine.add_transition(&"Start", &"Locomotion", start)
machine.add_transition(&"Locomotion", &"Jump", AnimationNodeStateMachineTransition.new())
var back: AnimationNodeStateMachineTransition = AnimationNodeStateMachineTransition.new()
back.switch_mode = AnimationNodeStateMachineTransition.SWITCH_MODE_AT_END
back.advance_mode = AnimationNodeStateMachineTransition.ADVANCE_MODE_AUTO
machine.add_transition(&"Jump", &"Locomotion", back)
```

| Transition setting | Default | What it does |
|---|---|---|
| `advance_mode` | 1, Enabled | Enabled: taken only by `travel()`. Auto: taken by itself once its condition and expression hold. Disabled: never |
| `switch_mode` | 0, Immediate | Immediate, Sync, or At End (wait for the current clip to end) |
| `advance_condition` | `&""` | a name; `parameters/conditions/<name>` turns it on and off |
| `advance_expression` | `""` | an expression evaluated on `AnimationTree.advance_expression_base_node` |

Reading and steering, through the playback object:

```gdscript
var playback: AnimationNodeStateMachinePlayback = tree.get("parameters/playback")
playback.travel(&"Jump")                         # the shortest path of Enabled or Auto transitions
var now: StringName = playback.get_current_node()
tree.set("parameters/conditions/moving", true)
```

### States that never leave

Both are silent (no warning, the state just stays):

- **Stuck in Start.** A transition made in code is Enabled by default; out of Start it is never
  travelled, so the machine sits in Start and plays nothing. The transition out of Start must be
  Auto.
- **At End from a looping clip.** A looping clip never reaches its end, so an Auto, At End
  transition out of a looping state (Sprint, playing the looping run) never fires in 200 frames.
  Leave a looping state on a condition or by `travel()`; keep At End for clips that play once
  (Jump leaves at its end, 0.5 s after entering).

A one-shot (Jump) entered by `travel()` at frame 30 is the current state in that frame's update
and is back in Locomotion at frame 61: 30 frames of a 0.5 s clip at 60 updates a second, plus the
update that entered it.

## 3. Blend spaces

`AnimationNodeBlendSpace1D` blends clips placed on one axis; `AnimationNodeBlendSpace2D` on a
plane. Put each clip at the speed it moves (from its root motion, or its stride for an in-place
clip), and the parameter is the character's speed in m/s:

```gdscript
var locomotion: AnimationNodeBlendSpace1D = AnimationNodeBlendSpace1D.new()
for point: Array in [[&"idle", 0.0], [&"walk", 1.0], [&"run", 2.0]]:
	var node: AnimationNodeAnimation = AnimationNodeAnimation.new()
	node.animation = point[0]
	locomotion.add_blend_point(node, point[1], -1, point[0])
locomotion.max_space = 2.0
tree.set("parameters/Locomotion/blend_position", 1.5)
```

- **Name every point.** `add_blend_point` without its name argument prints a deprecation
  `WARNING:` per point, which fails any gate that counts warnings.
- At 1.5 between walk (1 m/s) and run (2 m/s) the blended root motion is 1.5 m/s.
- The parameter path is `parameters/<state>/blend_position`: the state's name in the machine,
  then the blend space's own parameter.

## 4. Testing a tree headless

Set the tree's `callback_mode_process` to Manual and call `advance(1.0 / 60.0)` yourself: every
run is then the same, frame for frame, on any machine, with no window. `scripts/tree_probe.py`
does exactly that from outside the project and prints which state the machine was in at each frame:

```bash
python3 scripts/tree_probe.py --project . --scene res://courier_3d.tscn --tree Courier/AnimationTree \
    --set 1:parameters/Locomotion/blend_position=0 --travel 30:Jump \
    --expect 31:Jump --expect 70:Locomotion --frames 90
```

Exit 0 every expectation held, 2 one failed (each on a `FAIL` line), 3 the scene or tree did not
load or the probe's sentinel is missing, 1 usage. It writes nothing into the project, which must
already be imported.

A scene added to the tree from a SceneTree script's `_initialize` gets its `_ready` on the first
frame, not during `add_child`: look nodes up in the first `_process`, as the probe does.

## 5. Gameplay to the tree: the bridge

`resources/animation_bridge.gd` is one node beside the tree that gameplay talks to:
`set_speed(m_per_s)`, `set_condition(&"grounded", true)`, `travel(&"Jump")`, `current_state()`,
the `state_changed(previous, current)` signal, the `animation_event(event)` signal clips fire
(`reference/events.md`), and `root_motion_velocity(delta)` (`reference/root-motion.md`). Its
`speed_parameter` and `playback_parameter` default to `parameters/Locomotion/blend_position` and
`parameters/playback`; set them to the tree's own names.

Keep the tree's parameters written in one place. Two scripts setting the same blend position
fight frame by frame; one bridge reading gameplay state does not.
