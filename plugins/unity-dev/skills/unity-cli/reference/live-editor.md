# A live Editor: open, find, command, recompile, close

> Part of the `unity-cli` skill. Exit codes and the envelope are in `SKILL.md`. Every command here
> needs `com.unity.pipeline` in the project except `unity editors running` and `unity close --force`.

A batch run (`unity test`, `unity build`, `unity run -- -executeMethod`) starts an Editor and
stops it. The commands on this page work against an Editor that is **already open**, windowed or
headless, through the Pipeline package's local server.

---

## 1. Open and close a headless Editor

```bash
unity open . --batchmode --until-ready --timeout 300 --format json
unity close . --timeout 60 --format json
```

`--batchmode` starts the Editor with no window, and it keeps running until `unity close`.
`--until-ready` waits for the Pipeline server and fails if a dialog stops the Editor. On success
`data` carries `projectPath`, `editorVersion`, `editorPath`, `launchedPid` and
`ready: {outcome: "ready", elapsedSeconds}`. Without `--until-ready` the command returns at launch
with no `ready` key, and `--timeout` without `--until-ready` is exit `2`
(`OPEN_TIMEOUT_REQUIRES_UNTIL_READY`).

| `open --until-ready` result | Means |
|---|---|
| `0`, `ready.outcome: "ready"` | The Editor answers commands |
| `10` `OPEN_READY_TIMEOUT`, `ready.lastSeen: "noServer"` | It launched, no Pipeline server came up: the package is missing, or a compile error or dialog blocked startup (§7). **The Editor is still running**: close it |

Two dialogs stop an unattended open. `--accept-upgrades` skips the project-upgrade dialog (and
lets Unity rewrite obsolete API calls). The Editor Software Terms dialog goes away once a person
accepts the terms for that Editor: `unity terms status <version>`, then `unity terms accept
<version>` run by that person.

`unity close` quits **without saving** and names the unsaved scenes it discarded in
`data.unsaved`; `--if-saved` refuses instead. `data` is
`{project, pid, closed, method, reason, unsaved}`.

| `close` result | Means |
|---|---|
| `0`, `closed: true`, `method: "graceful"` | Closed |
| `0`, `closed: false`, `reason: "not_open"` | Nothing had it open |
| `6` `PROJECTS_CLOSE_UNREACHABLE` / `PROJECTS_CLOSE_PIPELINE_MISSING` | The Editor runs but its server does not answer, or the project has no Pipeline package |
| `11` `PROJECTS_CLOSE_NOT_A_PROJECT` | The path is not a Unity project |
| `18` `PROJECTS_CLOSE_BLOCKED_BY_DIALOG` | A dialog holds the Editor; dismiss it and close again |

`unity close --force` sends SIGTERM, then SIGKILL, and is the way out of every `6` above
(`method: "forced"`).

**One Editor per project.** While an Editor holds the project, `unity test` and
`unity run -- -executeMethod …` on it exit `6` within a second. `unity run --command` reuses the
open Editor instead (`data.reusedRunningEditor: true`), and so does everything below.

## 2. Which Editors are up

| Command | Sees | No Editor |
|---|---|---|
| `unity editors running --format json` | **every** Editor process, with or without the package | exit `0`, `count: 0` |
| `unity status --format json` | only Editors whose Pipeline server answers | exit `12`, `STATUS_NO_INSTANCES` |
| `unity pipeline editors --format json` | Editors and their package state; `data.summary.instancesInSafeMode` | exit `0` |

An `editors running` instance is `{pid, projectPath, projectName, unityVersion, editorVersion, port,
hasPipeline, reachable}`; `port` is absent when the server does not answer. A `status` instance is
`{port, project, projectPath, version, editorVersion, pid, state, role, instanceName, batchmode}`,
with `batchmode` present only for a headless Editor. **Use `editors running` for "is this project
held?"** and `status` for "can I send it a command?". `unity status --until-ready --timeout 120`
waits for a matching Editor; it stops on a dialog the Editor reports under `blockedBy`.

A machine with no CLI falls back to one process pattern: `reference/editor-binary.md` §6.

## 3. `unity command`: the catalogue and the output shapes

```bash
unity command --detail compact --format json        # bare {commands[], count, total, ...}
unity command --query bake --format json            # envelope; data.commands[] in full
unity command editor status --project-path . --format json --result-only
unity command script eval "return 40 + 2;" --project-path . --format json --result-only
```

Commands are `<group> <name>`: `editor status`, `script eval`, `test run`, `editor.playmode start`
(the group is one dotted word). A bare name works when it is unique across groups (`recompile`);
an ambiguous one (`status`) and a removed one (`eval_file`, `run_tests`, `editor_status`) exit
`13`. `script eval` takes the snippet or the command's own `--file <path.cs>` parameter (a relative
path is from the project root); `unity command script eval --help` lists the rest. Ask a group
for its commands with `unity command editor.playmode`. `--obsolete-command-names` fails with exit
`6` against package 1.0.1; do not run the remediation it prints.

**The output is not the usual envelope.** Read it with `--format json --result-only`:

| | without `--result-only` | with `--result-only` |
|---|---|---|
| success | stdout = the bare result, compact; a list result is one JSON line per item | stdout = the result, one JSON document (a list is an array) |
| failure | stdout empty, a text line on stderr, the exit code | stdout = the full envelope, `errors[0].code` |

A returned C# string arrives as a JSON string literal: decode it, then decode again if the string
holds JSON. Failure codes:

| Exit | Cause |
|---|---|
| `2` `INVALID_COMMAND_ARGS` | a missing or unknown parameter |
| `6` `COMMAND_FAILED` | the snippet threw or did not compile, the command returned failure, or the connection dropped mid-command (`EDITOR_CONNECTION_LOST`: it may have run) |
| `12` `EDITOR_NOT_RUNNING` / `PIPELINE_UNREACHABLE` | no Editor, or its server does not answer; `data.candidates[]` lists what was found |
| `13` `REMOTE_COMMAND_NOT_FOUND` | no command by that name |
| `14` | the command outlived `--timeout` and may still be running |
| `18` `EDITOR_BLOCKED_BY_DIALOG` | a modal dialog holds the Editor |

`unity command test run` runs tests inside the open Editor; a failing test is exit **`6`, not
`8`**, and its per-test records are on stdout only without `--result-only`. Run `unity command`
from a pipe, not a terminal with no columns (that is exit `2`).

**Building through an open Editor:** `unity command build run` is the Pipeline's own build
command; its parameters come from `unity command build run --help` on the connected Editor.

## 4. Which Editor a command lands on

`unity command`, `unity job` and `unity mcp` pick their target from
`--runtime` / `--runtime-path` (a Player build, consulted first), then `--project-path`, then
`--port`, `--pid` or `--instance` (a Multiplayer Play Mode player), then the project that encloses
the working directory. **Pass `--project-path` on every call**: from inside a project the CLI reads
that project's port and token directly, and a `--port`, `--pid` or `--instance` that matches none
of its Editors is exit `12` with the real ones in `data.candidates[]`. `unity recompile` takes
the project path only; `unity status` filters by `--project-path` or `--port`.

## 5. `unity recompile`

```bash
unity recompile . --format json --timeout 120
```

`data` is `{status, compiling, failed, compilationFailed, errors[], warnings[], summary}`; `status`
is `completed`, or `up_to_date` when nothing changed. A compile error is exit `6` with
`data.failed: true`, each error as `{type, file, line, column, code, message}`, and the top-level
`errors[0].code` set to the **compiler** code (`CS0029`), not a CLI code. `--strict` fails on
warnings too. No Editor is `12`. A compile error does not change `unity status` from `ready`.

## 6. Detached jobs

```bash
unity command lighting bake --project-path . --detach
unity job status <job-id> --project-path .
unity job wait <job-id> --project-path . --timeout 1800 --poll-interval 1000
unity job cancel <job-id> --project-path .
```

`--detach` returns a job id at once. **`unity job wait` waits forever by default** (`--timeout 0`):
always give it a real one, so a job that died never holds the runner.

## 7. Safe Mode, dialogs, a busy Editor

A windowed Editor that opens on a compile error stops before its Pipeline server starts (this is
where Unity offers Safe Mode), so the CLI sees an Editor it cannot talk to:

| Command | Answer |
|---|---|
| `unity open . --until-ready` | `10` `OPEN_READY_TIMEOUT`, `lastSeen: "noServer"` |
| `unity editors running` | the PID, `reachable: false`, no `port` |
| `unity status` | `12` `STATUS_NO_INSTANCES` |
| `unity command …` | `12` `PIPELINE_UNREACHABLE` |
| `unity close .` | `6` `PROJECTS_CLOSE_UNREACHABLE` |

Recovery: find the first `error CS` line in the Editor log (`~/Library/Logs/Unity/Editor.log` on
macOS), fix that file on disk, `unity close . --force`, then open again. A compile error that
appears **after** the Editor is ready does not do this; `unity recompile` reports it (§5).

`18` means a dialog waits for a person: ask them to dismiss it, or `unity close . --force` if the
work can be lost. `17` `EDITOR_BUSY` clears on its own; retry after a pause.
`unity logs --console --project-path .` reads the running Editor's console without a log file.
