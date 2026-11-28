# Jitter: causes, and how to see it without a screen

A body moved in `_physics_process` advances only on physics ticks (60 per second by default,
`physics/common/physics_ticks_per_second`). Rendered frames come at their own rate. When the two
differ, some frames hold two ticks and some none, and anything that reads the body per frame sees
uneven steps. Jitter is what happens when two things the eye compares (the character and the
screen, the character and the level) step on different clocks.

## Causes, in the order to suspect them

| Cause | What the numbers show headless | Fix |
|---|---|---|
| A smoothed `Camera2D` on the idle tick (the default `process_callback`) following a body moved on ticks | the target's offset from the camera centre reverses direction most frames (about 50 reversals in 60 frames at 144 fps) | `process_callback = CAMERA2D_PROCESS_PHYSICS`, or `follow_camera_2d.gd` |
| The camera follows on the right tick, interpolation off | offset steady, but the camera's own per-frame step is `10, 0, 0, 10 ...` at 144 fps: the whole view stutters | `physics/common/physics_interpolation` on; in 3D read `get_global_transform_interpolated()` |
| A 3D camera moved in `_process` from the body's `global_position` | the camera's steps are uneven like the body's | read `Node3D.get_global_transform_interpolated` and set the rig's `physics_interpolation_mode` off |
| A `Camera2D` on the idle tick with interpolation on | `WARNING: Camera2D overridden to physics process mode due to use of physics interpolation.` | `process_callback = 0` in the scene or in `_init` |
| Two writers of the camera position (a follow script and an `AnimationPlayer`, a script and a moving parent) | — | one owner per property |
| The target moved in `_process` while the level's bodies move on ticks | — | move everything that collides on the physics tick |
| A teleport with interpolation on | — | `Node.reset_physics_interpolation` after moving; `Camera2D.reset_smoothing` |

The selftest reproduces the rows with numbers; the last three are the usual remaining suspects,
which it does not reproduce: log the same two numbers (below) to see them.

What a headless run cannot show: frame pacing, vsync, the monitor's refresh, and how the
interpolated bodies are drawn in 2D (the renderer does that). Check those by eye in a windowed run.

Two project settings are often reached for and rarely the cause. `physics/common/physics_jitter_fix`
(0.5) lets the tick clock drift from real time to smooth out uneven frames; the class reference
recommends 0 for a custom interpolation or a network game. `physics/common/max_physics_steps_per_frame`
(8) caps the ticks one frame may run: below `physics_ticks_per_second / 8` frames per second the
game appears to slow down rather than jitter. Leave both at their defaults until the table above is
ruled out.

## The probe

Run the moment at a frame rate above the tick rate (`--fixed-fps 144`) and at one below
(`--fixed-fps 30`, two ticks per frame), with a node that samples after everything moved:

```gdscript
extends Node
## Per rendered frame: the target's offset from the camera centre. Add it last, with a high
## process_priority so it runs after the camera.

@export var target: Node2D
@export var camera: Camera2D
var offsets: Array[float] = []


func _ready() -> void:
	process_priority = 100


func _process(_delta: float) -> void:
	offsets.append(target.global_position.x - camera.get_screen_center_position().x)


## How often the per-frame change turns round: 0 for steady motion, high for jitter.
func reversals(from_frame: int = 30) -> int:
	var count := 0
	var last_sign := 0
	for i in range(from_frame + 1, offsets.size()):
		var d := offsets[i] - offsets[i - 1]
		if absf(d) < 0.01:
			continue
		var s := 1 if d > 0.0 else -1
		if last_sign != 0 and s != last_sign:
			count += 1
		last_sign = s
	return count
```

Skip the first frames (the camera is still catching up) and sample steady running. A journey
(`godot-play-harness`) can write the offsets into its timeline and assert `reversals() == 0`; the
camera's own step per frame (`get_screen_center_position()` difference, or the 3D rig's
`global_position` difference) is the second number to log, and with interpolation on it should be
constant while the target's speed is.

`scripts/camera_check.py --selftest` takes the same measurement for the three 2D set-ups of the
table and the 2D and 3D follow with interpolation on and off.
