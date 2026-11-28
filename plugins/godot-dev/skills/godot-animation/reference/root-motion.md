# Root motion — the root track, reading it back into the body, and sliding feet

> Part of the `godot-animation` skill. The numbers below are for clips built in code
> (`scripts/tree_probe.py --selftest`) and the courier rig retargeted on import
> (`godot-rigged-character`), run headless.

## 1. The track

Root motion is one position track the mixer takes out of the pose and hands to you instead:

```gdscript
tree.root_motion_track = NodePath("Skeleton3D:Root")              # a skeleton bone
# after a retarget on import:  NodePath("%GeneralSkeleton:Root")
```

The track must be a `TYPE_POSITION_3D` track (a bone, or a Node3D's position); anything else gives
`Vector3.ZERO`. With it set, the bone stays at the origin in the pose (the courier's Root reads
(0, 0, 0) after half a second of Run) and each update's movement is returned by
`get_root_motion_position()`. Rotation comes the same way from `get_root_motion_rotation()`.

## 2. What one update returns

| Behaviour | Consequence |
|---|---|
| A 2 m/s looping clip gives 0.0333 m per update at 60 updates a second, the same at every loop seam | a looping clip wraps cleanly; no backward step at the seam |
| The update that enters a state returns 0 | 2 s of motion takes 121 updates: integrate from the second update, or compare over whole seconds plus one |
| At blend 1.5 between walk (1 m/s) and run (2 m/s), 1.5 m/s | root motion blends with the clips' weights |
| After a retarget, the Root track's keys are divided by `Skeleton3D.motion_scale` (0.921 m stored for 0.875 m moved) and `get_root_motion_position()` returns 0.875 | read root motion through the mixer, never from the track's keys |
| The Blender-made courier's Run moves along +Z | the model's front is +Z (`Vector3.MODEL_FRONT`) |

The value is in the character's own space: turn it by the character's rotation before using it as
a world velocity.

## 3. Into a CharacterBody3D

`resources/animation_bridge.gd` does it, with `apply_root_motion` on and `body` set:

```gdscript
func root_motion_velocity(delta: float) -> Vector3:
	var turn: Basis = body.global_basis.orthonormalized()
	return turn * tree.get_root_motion_position() / delta
```

With the courier turned 90° about +Y, 2 m along the clip's +Z becomes 2 m along world +X. Only the
horizontal part is written to the body; vertical velocity (gravity, jumps) stays gameplay's. The
tree's `callback_mode_process` defaults to Idle; when the body moves
in `_physics_process`, set the tree to Physics so the motion read there belongs to that step.

For a character that turns by root motion too, apply `get_root_motion_rotation()` to the body
first and use `get_root_motion_rotation_accumulator()` as the class reference shows for
`AnimationMixer.get_root_motion_position`; the selftest does not cover that path.

**Root motion or gameplay speed: choose per state, not per clip.** A run whose speed is set by
gameplay (most controllers: `godot-3d-controller`) uses in-place clips and sets the blend position
from the body's speed; a vault or a ledge climb whose distance must match the clip uses root
motion for that state.

## 4. Sliding feet

The planted foot moves over the ground when the body's speed is not the speed the clip was made
at. The causes, each with its check:

| Cause | Check |
|---|---|
| The blend parameter is not in m/s: points at 0, 0.5, 1 while gameplay passes 0 to 6 | place each point at its clip's speed (root motion per second, or stride length x steps per second for an in-place clip); then `set_speed(m_per_s)` drives it directly |
| A root-motion clip and a gameplay speed both move the body | one owner: either `apply_root_motion` or the controller's velocity |
| The clip plays at a different rate than it was made for (`AnimationNodeTimeScale`, a speed scale) | scale the expected speed by the same factor |
| Root motion turned by the wrong rotation (local read as world) | the yaw test: turn the character 90° and the motion must turn with it (`tree_probe.py --yaw 90`) |
| The retarget's `motion_scale` applied twice (keys read by hand, then scaled again) | read through `get_root_motion_position()` only |
| A loop whose last key does not match its first: the root jumps back once a loop | `tree_probe.py` counts frames that move against the run's direction (`backsteps`) |

What the feet look like is a windowed judgement; the numbers above are what can be held headless:

```bash
python3 scripts/tree_probe.py --project . --scene res://courier_3d.tscn --tree Courier/AnimationTree \
    --bridge Courier/AnimationBridge --set 1:parameters/Locomotion/blend_position=2 \
    --frames 121 --expect-moved 0,0,4 --tolerance 0.01
```
