# The runner: how it finds, calls and judges tests

`resources/run_tests.gd` is a `SceneTree` script. It runs from `-s`, so it needs no scene, no
autoload of its own, no `class_name` and no add-on. `resources/test_case.gd` is the checker each
test receives. Both stay clean with every GDScript warning raised to an error, so a strict project
can run them as they are.

## Layout and command

```
res://tests/run_tests.gd        copied from resources/
res://tests/test_case.gd        copied from resources/ (run_tests.gd preloads it from its own folder)
res://tests/test_route_math.gd  your tests: any test_*.gd under the folder, sub-folders included
```

```bash
"$GODOT_BIN" --headless -l en --path . --fixed-fps 60 --quit-after 100000 \
    -s res://tests/run_tests.gd -- res://tests --match route_math --frames 600
```

Arguments after `--` (read with `OS.get_cmdline_user_args`): the folder (default `res://tests`),
`--match TEXT` (only tests whose `path::name` contains it), `--frames N` (each test's budget,
default 600). The runner skips itself and the checker by path, so they may sit in the folder.

## What counts as a test

A method whose name starts with `test_`, in a `test_*.gd` file, taking either no argument or one
(the checker). A fresh instance of the file's script per test: no state leaks between tests
through member variables. Other methods are helpers and are not called.

```gdscript
extends RefCounted

const RouteMath = preload("route_math.gd")


func test_eta_divides_distance_by_speed(t: RefCounted) -> void:
	t.check_eq(RouteMath.eta_seconds(100.0, 4.0), 25.0, "100 m at 4 m/s")
```

## The checker

| Call | Records a failure when |
|---|---|
| `t.check(condition, message)` | `condition` is false |
| `t.check_eq(got, want, message)` | the values differ, or their types do (an int and a float, a `String` and a `StringName`, compare by value) |
| `t.check_near(got, want, tolerance, message)` | `absf(got - want) > tolerance` (default 0.0001) |
| `t.fail(message)` | always |
| `await t.frames(n)` | never; waits for `n` `SceneTree.process_frame` signals |
| `t.add(node)` | never; adds `node` under the root and frees it when the test ends |
| `t.tree` | the `SceneTree`, for timers and signals |

Checks record and return, so one test reports every broken expectation, not only the first.
`t: RefCounted` keeps a test file free of any path to the checker, which is what lets the
template load anywhere. A project that raises `debug/gdscript/warnings/unsafe_method_access` to
an error rejects calls on a `RefCounted`; type the argument through the checker instead:

```gdscript
const Checker = preload("test_case.gd")     # relative to this test file


func test_eta_divides_distance_by_speed(t: Checker) -> void:
	t.check_eq(RouteMath.eta_seconds(8.0, 2.0), 4.0, "8 m at 2 m/s")
```

## How a test is judged

| Outcome | When | Line |
|---|---|---|
| PASS | it returned, no check failed, no error was raised | `TEST PASS res://tests/test_route_math.gd::test_eta_divides_distance_by_speed` |
| FAIL | a check failed | `TEST FAIL ...::test_bag_capacity :: deliberately wrong: got 4, want 5` |
| ERROR | an error was raised while it ran: a call on null, a failed `assert()`, `push_error()` | `TEST ERROR ...::test_sentry_lookup :: SCRIPT ERROR: Cannot call method 'get_name' on a null value. (...)` |
| ERROR | it did not finish within its frame budget (it awaits something that never comes) | `TEST ERROR ...::test_waits_for_a_signal_that_never_comes :: did not finish within 120 frames` |
| ERROR | the file does not load (a parse error, a missing preload) | `TEST ERROR res://tests/test_broken.gd :: does not load :: SCRIPT ERROR: Parse Error: ...` |

Errors are caught by a `Logger` registered with `OS.add_logger` for the whole run: a runtime
error inside a test aborts that function and returns control to the runner, which goes on to the
next test. The run ends with one line, then `quit(0)` only if every test passed and at least one
ran, else `quit(1)`:

```
TESTS_DONE passed=4 failed=1 errors=2 tests=7 files=3
```

A `TEST START <id>` line goes out before each test, so a run killed by a wall clock still says
which test it was in: the lines printed before a hang survive the kill.

## Two ways a test can hang

- **It awaits something that never happens** (a timer of a day, a signal nobody emits). The
  runner starts each test without awaiting it and waits at most `--frames` frames for it to
  finish; past that the test is an ERROR and the run goes on.
- **It never yields** (`while` with no exit). No frame passes, so no budget can end it; only the
  wall clock outside Godot can. `scripts/run_tests.py` reports that as UNVERIFIED, naming the test
  from its `TEST START` line.

And a third that is not the test's fault: an error in an `-s` script's `_initialize` before it
calls `quit()` leaves the tree running forever. `assert(false)` there hangs the run; inside a test
it is only that test's ERROR. Always pass `--quit-after` so such a run ends, and still require
`TESTS_DONE`, because the backstop ends it with exit 0.

## Testing without nodes

Most rules worth a unit test need no scene: put them in a `RefCounted` script with static
functions (`route_math.gd` in `templates/`) or a `Resource` holding data, and test those.
`preload("route_math.gd")` by relative path needs no import. A `class_name` used by a test needs
the global class cache: run `--import` once first, or the test file fails to load with
`Could not find type`; `scripts/run_tests.py` does this by itself (`--import auto`).

Tests that need the tree use `t.add(node)` and `await t.frames(n)`. Keep them few and small;
a moment of the game played through input belongs in a journey (`godot-play-harness`).

## In CI

```bash
python3 scripts/run_tests.py . --godot "$GODOT_BIN" --timeout 300
```

Branch on its exit code: 0 PASS, 2 FAIL, 3 UNVERIFIED (not green: nothing was proven), 1 usage.
It runs `--headless -l en --fixed-fps 60` with a `--quit-after` backstop and a wall clock, imports
first when a `class_name` needs it, and fails on any marker outside a test: an autoload that errors
at startup, or a node a test created and never freed (`WARNING: 1 ObjectDB instance was leaked at
exit`). Free what you make, or make it with `t.add`. `--allow-warnings` turns warnings outside
tests into `NOTE` lines.
