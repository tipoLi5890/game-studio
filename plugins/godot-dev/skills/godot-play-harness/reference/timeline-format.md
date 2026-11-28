# The timeline file

> Part of `godot-play-harness`. One JSONL file per journey run, written by
> `resources/journey_recorder.gd` and read by `scripts/timeline_report.py`. The contract is
> `timeline/1` (`schemas/timeline-1.json` in the plugin repository), shared with every engine
> plugin of the marketplace, so one report reads a Godot run and a Unity run alike.

## Layout on disk

```
<journey root>/                 --journey-out=DIR, default user://journeys
└── approach-gate/              one folder per journey id; open() deletes the previous run's files
    ├── timeline.jsonl
    └── 01_arrival.png          NN_<label>.png, windowed runs only (reference/frames.md)
```

`user://` is `~/Library/Application Support/Godot/app_userdata/<config/name>/` on macOS; pass an
absolute `--journey-out` to keep runs where a script can find them. The recorder prints the full
path as `[JOURNEY] OPEN <journey> <path>` before the first sample, so a run that hangs still
says where its file is.

## Three kinds of line

A three-line run, exactly as the recorder writes it (one sample shortened out):

```jsonl
{"meta":true,"schema":"timeline/1","journey":"approach-gate","situation":"gate-approach","params":{"seed":"7"},"startedUtc":"2026-01-01T00:00:00Z","batch":true,"engine":{"name":"godot","version":"<major>.<minor>.<patch>.<status>"}}
{"n":0,"frame":6,"t":0.1,"ut":0.0674,"dt":0.0167,"timeScale":1.0,"scene":"rooftop_route","situation":"gate-approach","state":"approach","cam":"Camera","pos":[283.3333,-16.0747,0.0],"vel":[200.0,0.0,0.0],"speed":200.0,"ready":{"route":true,"courier":true,"courier_grounded":true,"gate":true,"gate_shape":true},"allReady":true,"counts":{"parcels":3},"custom":{"gateDist":116.6667},"milestone":null}
{"n":1,"frame":38,"t":0.6333,"ut":0.072,"dt":0.0167,"timeScale":1.0,"scene":"rooftop_route","situation":"gate-approach","state":"passed","cam":"Camera","pos":[390.0009,-43.9923,0.0],"vel":[200.0,-238.3333,0.0],"speed":311.1314,"ready":{"route":true,"courier":true,"courier_grounded":false,"gate":true,"gate_shape":true},"allReady":false,"counts":{"parcels":3},"custom":{"gateDist":9.9991},"milestone":"arrival"}
{"end":true,"samples":2,"milestones":["arrival"]}
```

**Meta**, written by `open()` before anything can go wrong: the journey, the situation, `params`
(strings only; the seed lands here), `batch` (true when `DisplayServer.get_name()` is `headless`)
and `engine` (`name` `godot`, `version` from `Engine.get_version_info()`). `engine` is an optional
key of `timeline/1`; a Unity run carries `unity` instead, and both read the same.

**Samples**, one per sampled frame, in order, `n` counting from 0. The top level is closed:
game values go in `custom`, `counts` and `ready`, so a misspelt top-level key is an error rather
than a field nobody reads. A sample with a `milestone` string is the tagged frame.

**End**, written by `close()` (the Situations autoload's `finish_journey()` calls it). **A missing end line means
the run did not finish**: the backstop ended it, a script error stopped the journey's coroutine,
or the engine crashed. Every line is flushed as it is written, so the lines before the stop are
all there.

## What the Godot values mean

| Key | Meaning in a Godot run |
|---|---|
| `frame` | `Engine.get_process_frames()`: process frames since the engine started, not since the situation |
| `t`, `dt` | the sum of process deltas, and the last one (scaled by `Engine.time_scale`; paused frames do not count) |
| `ut` | wall-clock seconds since the probe was created. Under `--fixed-fps` it bears no relation to `t`; never assert on it |
| `pos`, `vel` | three numbers: a 2D game writes `[x, y, 0]` in Godot's 2D frame, **y down** (the courier's `pos.y` falls as it jumps) |
| `speed` | the length of `vel` |
| `scene` | the current scene's file name without extension |
| `cam` | the name of the viewport's current camera; null means nothing is drawn through a camera |

Floats are rounded to 0.0001, and a NaN or infinity is written as null (a vector holding one
becomes null whole): `JSON.stringify()` would otherwise print a `WARNING:` line for NaN and
`1e99999` for an infinity.

## Reading it by hand

```bash
head -1 timeline.jsonl                               # what run was this
tail -1 timeline.jsonl                               # did it finish, how many samples
python3 -c "import json,sys;[print(json.loads(l).get('state')) for l in open(sys.argv[1]) if '\"n\"' in l]" timeline.jsonl | uniq -c
```

The last is the cheapest useful view: the state sequence with run lengths (`32 approach`,
`21 passed`). A state that appears twice, or lasts two frames, shows there and in no screenshot.

## The report

```bash
python3 scripts/timeline_report.py /tmp/journeys/approach-gate/timeline.jsonl \
    --max vel.x:260 --milestone arrival --monotonic state:approach,passed \
    --ready-before arrival --together gate,gate_shape --no-null cam
```

| Flag | Asserts |
|---|---|
| `--max KEY:V` · `--min KEY:V` | a bound on every sample; `KEY:V@EXPR` narrows that bound to samples where `EXPR` holds (`speed:150@gateDist<40`) |
| `--window EXPR` | the same narrowing for every `--max`, `--min` and `--ready-before` |
| `--monotonic KEY:A,B,C` | the key only moves forward through the list; a value outside it fails |
| `--ready-before NAME` | every readiness member true on every sample up to the milestone |
| `--together A,B` | two members first turn true on the same sample: the readiness-set rule, checked |
| `--no-null KEY` | never null: a camera that vanished, a state that went blank |
| `--milestone NAME` | the run reached it |
| `--min-samples N` | at least N samples (default 1) |
| `--allow-unfinished` | a missing end line is not a failure |

A key that resolves to nothing is a violation, never a skipped check. Keys resolve in one order:
`pos.x|y|z` and `vel.x|y|z`, then a dotted path (`custom.gateDist`, `ready.gate`), then
`custom.<k>`, `counts.<k>`, `ready.<k>`, then a top-level field.

```
[REPORT] violations=1 samples=53 journey=approach-gate situation=gate-approach end=ok engine=godot ...
  params: seed=7
FAIL ready-before arrival  n=27 frame=33 t=0.55  not ready: courier_grounded
  key                  median        p95        max        min     n
  vel.x               200.000    200.000    200.000    200.000    53
  custom.gateDist      30.000    106.667    116.667    -56.668    53
timeline_report: FAIL 1 violations in 53 samples (7 rules)
```

That violation is real: the courier is mid-jump before the gate, so `courier_grounded` is false.
`--ready-before` is the rule for members that must stay true; one that legitimately flips during
play belongs in the situation's set, not in this rule.

Exit 0 every rule held, 2 a rule broke (or the run did not finish, or the file breaks the
contract), 3 the file is missing or unreadable, 1 a usage error.

## Two runs, one table

```bash
python3 scripts/timeline_report.py after/approach-gate/timeline.jsonl \
    --before before/approach-gate/timeline.jsonl --max vel.x:260
```

adds a median and max column per numeric key both runs have, with the delta. Compare the same
journey from the same situation with the same seed: the report refuses (exit 1) two timelines whose
`journey` or `situation` differ. The meta line carries the seed; check it matches before reading
the deltas as the change's effect.
