# Method: numbers before and after

> Part of `godot-profiling`. A change is faster when several windows of the same moment, before
> and after, say so beyond their own noise; not when a frame counter looks better once.

## 1. Fix the moment

Profile one scene, entered the same way every time. The sampler takes a scene path
(`--scene=res://rooftop_route.tscn`, default the main scene) and runs `--warmup` frames before it
samples: the first frames pay for loading, first allocations and caches, and belong to start-up,
not to the frame. For a moment deeper in play, give the game a scene that starts there, or measure
inside a journey (below).

## 2. Choose the clock

| Run | `frame_usec` measures | Use it for |
|---|---|---|
| `--headless --fixed-fps 60` | the CPU cost of a frame: physics, scripts, scene tree, engine overhead; no drawing | script and simulation changes; CI-safe |
| headless, real time | frame pacing (the loop waits between frames) | nothing about cost |
| windowed, real time | CPU and GPU together, capped by the display | rendering changes, on a desktop session only (guidance) |

Headless measures the CPU only. A change to shaders, lights or materials needs a window and the
GPU it ships on; the headless numbers will not move.

## 3. Take several windows per side

```bash
python3 scripts/perf_run.py --project . --scene res://rooftop_route.tscn --out /tmp/perf/before.json \
    --frames 600 --warmup 120 --repeat 3
# make the change
python3 scripts/perf_run.py --project . --scene res://rooftop_route.tscn --out /tmp/perf/after.json \
    --frames 600 --warmup 120 --repeat 3
python3 scripts/compare_runs.py --before /tmp/perf/before-1.json /tmp/perf/before-2.json /tmp/perf/before-3.json \
    --after /tmp/perf/after-1.json /tmp/perf/after-2.json /tmp/perf/after-3.json \
    --max-regress frame_usec:10 --max-regress object_node_count:0
```

`perf_run.py` copies nothing into the project: put `resources/perf_sampler.gd` at
`res://perf/perf_sampler.gd` (or pass `--sampler`). It writes `before-1.json` ... with
`--repeat`. Three windows per side is the least that shows a spread; the same machine, the same
power state, nothing else heavy running. Interleaving the runs (before, after, before, after)
spreads slow drift such as heat over both sides; that is guidance, not something the tools check.

## 4. Compare against the noise

`compare_runs.py` reduces each window to one number per monitor (`--stat`, default the median of
its frames), each side to the median of its windows, and the noise to the larger of the two
sides' spreads:

| Rule | Passes when |
|---|---|
| `--max-regress frame_usec:10` | after rose by at most 10%, or by more but within the noise (a `NOTE` says it is not shown to be a regression) |
| `--expect-drop frame_usec:20` | after fell by at least 20% **and** by more than the noise; refused with one window per side |
| `--budget frame_usec:2000` | each after window's p95 is at most 2000 us (`--budget-stat` picks another stat) |
| `--max-regress object_node_count:0` | the node count did not grow: deterministic, no noise |

It refuses windows of different scenes, frame counts, warm-ups, displays or fixed steps (two runs
of different moments produce a real-looking table about nothing; `--allow-mismatch` when the
difference is the point), and a `time_*` monitor from a window shorter than 2 s of wall time
(`reference/monitors.md`).

A light route (10 parcels) as before and a heavy one (3,000) as after, three windows each:

```
  monitor                  before        after        delta   delta%   spread b   spread a  (median of each window, median of windows)
  frame_usec                6.000      156.000     +150.000 +2500.0%      1.000     10.000
  object_node_count        12.000     3002.000    +2990.000 +24916.7%      0.000      0.000
FAIL max-regress frame_usec:10: frame_usec median 6.000 -> 156.000 (+150.000, allowed 0.600, noise 10.000)
FAIL max-regress object_node_count:0: object_node_count median 12.000 -> 3002.000 (+2990.000, allowed 0.000, noise 0.000)
compare_runs: FAIL 2 of 2 rules, 3 before and 3 after windows
```

## 5. Time one function

For a pure function, a `SceneTree` script with many calls per round and the median of several
rounds; no scene, no warm-up of the world:

```gdscript
extends SceneTree

const ROUNDS := 7
const CALLS := 20000


func _initialize() -> void:
	var rounds: Array[float] = []
	var sink: float = 0.0
	for r: int in ROUNDS:
		var start: int = Time.get_ticks_usec()
		for i: int in CALLS:
			sink += _gate_distance(Vector2(float(i), 0.0), Vector2(400.0, -40.0))
		rounds.append(float(Time.get_ticks_usec() - start) / CALLS)
	rounds.sort()
	print("BENCH gate_distance median_usec=%.4f sink=%d" % [rounds[ROUNDS / 2], int(sink) % 7])
	quit(0)


func _gate_distance(courier: Vector2, gate: Vector2) -> float:
	return courier.distance_to(gate)
```

Run it with `godot --headless -l en --path . --quit-after 100 -s res://bench_route_math.gd`. The
`sink` keeps the work from being optimised away and is printed so the loop has an observable
result.

## 6. Inside a journey

A journey already reaches the moment through the game's own transitions
(`godot-play-harness`). Measure the frame there with the same clock, and put it in the sample:

```gdscript
var _frame_usec: int = 0
var _last_usec: int = 0

# once, after the situation is ready:
Situations.probe.register("frame_usec", func() -> int: return _frame_usec)
_last_usec = Time.get_ticks_usec()
# each frame, right after `await get_tree().process_frame`:
var now: int = Time.get_ticks_usec()
_frame_usec = now - _last_usec
_last_usec = now
```

The lambda reads a member, not a local: a GDScript lambda copies the locals it uses when it is
created (a local changed afterwards still reads its old value; a member reads the new one).
`timeline_report.py --before` then prints the median and max of `custom.frame_usec` for both
runs. Do not put `TIME_PROCESS` there: it refreshes once a second.

## 7. Report

1. **One sentence with numbers**: "frame cost on the route, median of three windows,
   47.5 us -> 41.0 us (-14%), spread 1.0 us; node count unchanged".
2. **The table** `compare_runs.py` prints.
3. **What was not measured**: headless means no GPU number; say so when the change touches
   rendering.
