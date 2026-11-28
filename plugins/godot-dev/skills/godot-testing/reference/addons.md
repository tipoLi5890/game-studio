# Optional add-ons: GUT and gdUnit4

Two community add-ons give Godot a fuller test framework. Neither is needed for unit tests: the
runner in this skill covers tests, checks, errors caught per test, async tests and CI exit codes
with nothing added to the project. Everything below is guidance about the add-ons as their projects
describe them: this skill's scripts run neither, so check their commands, class names and flags
against the version a project actually vendors.

## What they add over the plain runner

| Need | Plain runner | Add-on |
|---|---|---|
| Assertions, failures listed per test | yes | yes, with many more assertion forms |
| Runtime errors caught per test, run goes on | yes (a `Logger`) | yes |
| JUnit-style XML for a CI dashboard | no (parse the `TEST` lines) | both can write a report file |
| Doubles, stubs, spies of scripts and scenes | no | yes |
| Parameterised tests, before and after hooks | no (write a loop; set up in the test) | yes |
| Simulated input and a scene runner inside tests | `t.add` and `await t.frames` only | gdUnit4 especially |
| An editor panel to run and rerun tests | no | yes |

## The shape of each, as described by their projects

- **GUT** (Godot Unit Test): test scripts extend the add-on's test base class, methods named
  `test_*`, assertions such as `assert_eq` and `assert_true`. A command-line entry script under the
  add-on's folder runs a test folder headless, with an option to exit when done.
- **gdUnit4**: test suites extend the add-on's suite base class and use fluent assertions
  (`assert_that(value)` and a comparison). A shell or batch launcher reads the binary from an
  environment variable and writes a report folder.

## Using one without losing what the gate needs

- **Vendor it in the repository** (`res://addons/<name>/`), pinned to a release that names the
  engine version in use, and commit it. An add-on fetched at CI time is a moving dependency.
- **Enable it** in `project.godot` if its runner needs the editor plugin active, and `--import`
  once so its `class_name` base classes resolve; without that every test file fails to load.
- **Judge the run by its output, not only its exit code.** Godot exits 0 after script errors; an
  add-on's command line may set its own code, but a test file that never parsed, or a runner that
  died before writing its summary, can still end with 0. Require the add-on's summary line or its
  report file, and scan for the markers in `godot-verify` → `reference/markers.md`.
- **Keep the wall clock and the backstop** (`godot-verify` → `reference/timeouts.md`): an add-on
  cannot end a test that never yields any more than this runner can.
- **Mind the verify gate.** `godot-verify` loads every script in the project, the add-on's
  included. Editor-only scripts load in a plain `-s` run of the editor binary; if an add-on's
  do not, exclude its folder there (`--exclude res://addons/<name>/`) rather than weakening the
  gate for the whole project.
- **Plain tests still run.** The no-add-on runner and an add-on can live side by side: keep the
  rules tests on the plain runner, which has no dependency to break when the engine moves, and
  use the add-on for doubles and scene tests.
