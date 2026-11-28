# Monitors: what each number means, headless and windowed

> Part of `godot-profiling`. `resources/perf_sampler.gd` records the series below; this file says
> which of them carry information in which kind of run.

## The sampler's own clock

| Series | What it is |
|---|---|
| `frame_usec` | wall microseconds between two `process_frame` signals, from `Time.get_ticks_usec()`. Under `--fixed-fps` the loop is not throttled, so it is what one frame (physics, process, engine overhead) costs the CPU. In a real-time run it includes the wait for the next frame and measures the frame pacing, not the work |

A scene whose frames cost about 0.1 ms of CPU runs at roughly 140 frames per second headless in
real time, and at about ten thousand per second under `--fixed-fps 60`. Only the second makes
`frame_usec` a cost.

## Engine monitors (`Performance.get_monitor()`)

| Monitor | Headless | Notes |
|---|---|---|
| `TIME_FPS` | frames counted over the last wall-clock second | reads 1.0 until the first second has passed |
| `TIME_PROCESS` | the **slowest** frame's process time in the last wall-clock second, in seconds | reads 0.0 for the first second; one 20 ms frame among ten-microsecond ones makes it read 20.007 ms for the whole next second. A worst-case number, refreshed once a second, not a per-frame one |
| `TIME_PHYSICS_PROCESS` | the same, for physics | same refresh |
| `MEMORY_STATIC` | bytes allocated by the engine | grows while the sampler appends to its own series; compare windows of the same length |
| `OBJECT_COUNT`, `OBJECT_NODE_COUNT`, `OBJECT_RESOURCE_COUNT` | exact, every frame | the deterministic numbers: a change that adds nodes shows here on any machine |
| `OBJECT_ORPHAN_NODE_COUNT` | exact | nodes created and never added or freed: a leak that grows per spawn |
| `RENDER_TOTAL_DRAW_CALLS_IN_FRAME`, `RENDER_TOTAL_OBJECTS_IN_FRAME`, `RENDER_TOTAL_PRIMITIVES_IN_FRAME`, `RENDER_VIDEO_MEM_USED` | always 0 (the dummy renderer draws nothing) | windowed values are guidance |
| `PHYSICS_2D_ACTIVE_OBJECTS`, `PHYSICS_3D_ACTIVE_OBJECTS` | awake bodies | 0 when nothing simulates |

The time monitors in a window shorter than a few wall-clock seconds are stale, and under
`--fixed-fps` a 600-frame window lasts a fraction of a second. `compare_runs.py` refuses a
`time_*` rule from a window under 2 s of wall time; judge `frame_usec` instead, or sample long
enough for several refreshes.

## Custom monitors

```gdscript
func _ready() -> void:
	Performance.add_custom_monitor(&"courier/parcels_active", func() -> int: return get_child_count())


func _exit_tree() -> void:
	if Performance.has_custom_monitor(&"courier/parcels_active"):
		Performance.remove_custom_monitor(&"courier/parcels_active")
```

- The id's first segment is the category (`courier`); `perf_sampler.gd` records every registered
  id as `custom:<id>`, read with `Performance.get_custom_monitor()`. A Callable returning a number
  is what the sampler keeps; anything else is written as null.
- **Remove it in `_exit_tree()`.** A lambda left registered crashes the engine at quit: exit -6,
  either with `handle_crash: Program crashed with signal 11` or with only a `libc++abi: ...
  recursive_mutex lock failed` line, which is not a marker. The run has printed its sentinel by
  then, so a runner that trusts the sentinel passes it; `perf_run.py` fails any negative exit. A
  static function registered the same way quits cleanly.
- Adding an id twice prints an error (the method's own documentation); check with
  `Performance.has_custom_monitor()` first when a node can enter the tree twice.

## Command-line options

| Option | What it gives here |
|---|---|
| `--fixed-fps N` | a fixed delta of 1/N, no real-time sync: the condition that makes `frame_usec` a CPU cost |
| `--benchmark-file PATH` | an editor-build option; writes a JSON of startup stages (`[Startup] Main::Setup`, `[Startup] Load Game`, ...) in seconds, headless too. Start-up cost, not frame cost |
| `--print-fps` | prints nothing in a headless run, even one of several seconds; the sampler is the headless way |
| `--profiling` | enables the script profiler of the debugger; it needs a debugger session (the editor's) |
| `--gpu-profile`, `--gpu-validation` | GPU only, so windowed only |

The last two rows are guidance: they need the editor's debugger or a window.

## What only a window measures

GPU time, draw calls, pipeline compilations, video memory and frame pacing on a display all come
from a real renderer. Run the sampler without `--headless` on a desktop session to read them;
this section is guidance, since the skill's checks run headless. Rendering cost by feature
(lights, shadows, materials): `godot-rendering-3d`, `godot-2d-rendering`.
