# Driving a live Editor — loop 0

> Part of the `unity-debug` skill. The other three loops in `SKILL.md` all pay for a cold start.
> This one does not. Read it when you are about to run `-batchmode` more than twice in a row.
>
> The `unity` CLI's full surface — editors, licences, templates, CI, MCP, the exit-code table and
> `scripts/unity_run.py` — is the `unity-cli` skill. What follows is only the part a debugging loop
> needs, plus the traps that cost real time.

## Why this loop exists

`-batchmode` is ~20 s warm because every invocation boots an Editor, reloads the domain and
throws it away. A **live** Editor with the Pipeline package installed accepts commands over a
local socket and answers without recompiling or reloading the domain — the same work, minus
the boot. For an iteration loop that is the difference between "run it once and hope" and
"actually poke at it".

**Expect a first call around a second, then sub-second warm round trips** — against ~20 s for a
warm `-batchmode` round trip. Time it on your own machine before designing a loop around it — the
point of this skill is not believing an instrument you have not checked.

## The mechanism

The project carries `com.unity.pipeline` (a UPM package). Inside a running Editor it opens a
local server that the CLI finds by project; `--project-path`, `--port` or `--pid` pick one when
several Editors run. Nothing is exposed off the machine.

`unity projects create` adds the package unless you pass `--bare`. For an existing project,
`unity pipeline install` adds it, and `unity pipeline list-versions` shows what the registry has.
Both `pipeline install` and `pipeline upgrade` refuse on Unity 6000.5.0 to 6000.5.2, where the
package cannot start — move that Editor to a later patch.

```bash
unity pipeline install [--project-path <p>] [--force] [--version <v>]
unity pipeline editors --format json     # every Editor instance + its package status
unity editors running --format json      # every running Editor, reachable or not
unity status --format json               # only Editors whose Pipeline answers: port / PID / state
unity command                            # the command groups THIS Editor exposes
unity command --detail compact --format json   # every command, one line each
unity command --query <term> --format json     # search, with each match's full detail
unity command script eval 'return Application.unityVersion;' --format json --result-only
unity command capture game_view --output-path Screenshots/shot.png --width 1920 --height 1080
```

Pipeline commands are `unity command <group> <name> --<param> <value>`. A bare name works while it
is unique across groups (`eval` reaches `script eval`); an ambiguous or unknown one exits 13.

`unity pipeline install` edits `Packages/manifest.json`. On a clean tree that is trivially
revertible (`git checkout -- Packages/`), but **check the tree is clean before running it** so
you can tell your change from someone else's.

## Three ways to get a drivable Editor — and one that looks like a fourth

| Want | Do |
|---|---|
| Headless, stays up, no window | `unity open <p> --batchmode --until-ready --format json`, then `unity close <p>` |
| A window you can also screenshot | `unity open <p> --until-ready --format json` |
| One command in CI, then exit | `unity run <p> --command "<group> <name>" --format json -- --<param> <value>` |

`--until-ready` waits for the Pipeline server and fails on a dialog; `--timeout` (default 300 s)
needs it. `unity close` exits without saving (`--if-saved` refuses while a scene is dirty).
`unity run --command` reuses an Editor that already has the project open
(`data.reusedRunningEditor: true`) and launches a headless one otherwise.

> **Bare `unity run <project>` is not a way to get a persistent Editor.** It injects `-quit`, runs
> and exits. Reaching for it in a loop just reintroduces the cold start you were escaping.

Two things about the headless route:

- It **holds a licence seat until it exits.** If a second machine or a CI job suddenly cannot get
  a licence, look for the Editor you left running (`unity editors running`).
- **Readiness has a failure shape of its own.** An open that never sees the server exits 10
  (`OPEN_READY_TIMEOUT`, `data.ready.lastSeen: "noServer"`) and **leaves the Editor running** — a
  project without the package, or one that does not compile. `unity close <p> --force` ends it.

> `unity status` lists a batch-mode Editor with `batchmode: true`; a windowed one has no
> `batchmode` key at all. It lists only Editors whose Pipeline answers — `unity editors running`
> is the one that sees every Editor, with `reachable` and `hasPipeline` per instance.

## `script eval` runs a script, not a project file

What you hand it is a C# script, not a class file: loose statements may sit beside `using` lines,
helper methods and small types, and it may `await`. Whatever the script returns (or its last bare
expression) is the answer. A handful of namespaces come pre-imported — the common `System` ones,
`UnityEngine` and `UnityEditor` — so bare `Application` resolves. Qualify when a name is
genuinely ambiguous (`Debug` exists in both `UnityEngine` and `System.Diagnostics` — that one is
`CS0104`). `--auto-import true` adds the one `using` a missing name needs.

```bash
unity command script eval 'return Application.unityVersion;' --format json --result-only
unity command script eval --file Tools/eval/route_check.cs --format json --result-only
unity command script eval --code 'return Probe.Json();' --dry-run true   # compile only
```

A relative `--file` resolves against the project root; keep such files outside `Assets/` so
writing them triggers no import. The default timeout is 30 s (`--timeout`).

## Extending the catalogue from inside the project

The command list is defined by the Editor, not by the CLI, so a project can add its own without
anyone upgrading anything. Put this in an **Editor** assembly:

```csharp
using System.Collections.Generic;
using Unity.Pipeline.Commands;
using UnityEngine;

static class CourierTools
{
    [CliCommand("courier.tools", "spawn_light", "Create a GameObject with a Light")]
    internal static ExitCode SpawnLight(CommandContext cmd,
        [CliArg("name", "GameObject name")] string name = "Lamp")
    {
        var go = new GameObject(name, typeof(Light));
        cmd.Result.Write(new Dictionary<string, object> { { "name", go.name } });
        return ExitCode.Success;
    }
}
```

```bash
unity command courier.tools spawn_light --name DepotLamp --format json --result-only
```

Must be `static`. `MainThreadRequired` defaults to true — leave it on for anything that touches
engine state. A method that returns `ExitCode.Failed` or throws comes back as exit 6; an unknown
`--param` as exit 2. After editing: `unity recompile <p> --format json` (it waits, and lists the
compile errors in `data.errors[]` with exit 6) → `unity command --query spawn_light --format json`
to confirm it registered. **Never assume the name you wrote is the name that registered** — list it.

Same rule for built-in commands: the listing is the catalogue. Do not cite a command name from
memory. When it is long, `--query`, `--tag`, `--detail compact`, `--group-by`, `--limit` and
`--offset` trim it.

## A compile error at startup cuts the line; one after startup does not

A C# compile error **in an Editor that is already up** leaves the Pipeline answering:
`unity recompile` exits 6 with the errors as data, `unity status` still says `ready`, and you can
fix and recompile without a restart.

An Editor that **starts** with a compile error never brings its Pipeline server up, so
`unity command` (12 `PIPELINE_UNREACHABLE`), `unity status` (12 `STATUS_NO_INSTANCES`) and the MCP
server all stop answering — **because of the very errors you were going to use them to fix.**
Work it in this order:

1. `unity editors running --format json` → this project's instance with `reachable: false` and no
   `port`. `unity pipeline editors --format json` → `data.summary.instancesInSafeMode` counts the
   Editors it sees in Safe Mode.
2. `grep -iE 'error CS[0-9]{4}|Scripts have compiler errors' <log> | tail -40`
3. **Fix the file by hand.** This is the one situation where hand-editing is correct — everywhere
   else, drive the Editor.
4. Restart: `unity close <p> --force` (a plain close exits 6 `PROJECTS_CLOSE_UNREACHABLE` because
   nothing answers), then open it again.

> **Never `pkill -f Unity` or `killall Unity`.** They match on name, and they will take down every
> Editor on the machine — including other projects with unsaved scenes. `unity close --force`
> ends only the Editor that has this project open.

> **A killed Editor can leave `Temp/UnityLockfile` behind.** The CLI's own launches are not
> blocked by it; a raw Editor run is where the stale-lockfile trap bites
> (`reference/harness-trust.md`). Delete it only when `unity editors running --format json` lists
> no Editor for this project.

> **It can also leave the build backend wedged**, which looks like a compile failure and is not.
> The symptom: a test run fails as if the scripts did not compile (`unity test` exit 6
> `TEST_RUN_ERROR`) while the Editor log says *"Internal build system error … The backend process
> appears to still be running"* and contains **no `error CS` line at all**. That absence is the
> tell — `grep -c 'error CS' <log>` returning 0 next to a "compiler errors" abort means the
> compiler never ran. `rm -rf Temp/` and re-run; `Temp/` is rebuildable and holds no project state.

## What `unity command` prints, and what to trust

`unity command <group> <name>` does **not** wrap its answer in the CLI's envelope:

| | stdout | stderr |
|---|---|---|
| exit 0, `--format json` | the result value as compact JSON; a list result is one record per line | empty |
| exit 0, `--format json --result-only` | the result value as one JSON document (a list is an array) | empty |
| exit ≠ 0, `--format json` | empty | `error: <text>` |
| exit ≠ 0, `--format json --result-only` | the envelope, `errors[0].code` | empty |

**Use `--result-only` in anything that parses.** It is the one mode whose stdout is always a
single JSON document. A script that returns a string comes back as a JSON string literal, so a
probe that returns JSON text needs two `json.loads`. Run `unity command` with a pipe rather than a
bare pty: a terminal width of 0 makes it exit 2.

The exit code is the class: 0 done, 2 bad parameters, 6 the command or the script failed (a
compile error in an `eval` snippet is 6 too), 12 no reachable Editor, 13 no such command, 14 the
command outran `--timeout` and may still be running. Branch on it and on `errors[].code` — the
message text is localized.

> **Exit 0 means the command ran. For anything that produces an artefact, check the artefact.**
> A capture answers with `savedPath`; assert the file is there and non-empty, not that the call
> returned.

**Commands that change the project refuse without `--confirm true`**, and package operations are
asynchronous unless asked to wait:

```bash
unity command package add --name com.unity.2d.sprite --confirm true --wait true --format json --result-only
unity command package status --format json --result-only     # the last add/remove/resolve
```

`--dry-run true` previews the plan. Without `--wait true` the add answers `in_progress`; poll
`package status` until `completed` or `failed`. An add triggers a domain reload that can drop a
synchronous reply, so **verify by resolving a type you expect**, not by the reply alone.

Two practical notes on captures: `capture game_view` renders the Game view (overlay UI included)
and works in batch mode too; `capture editor_window` and `capture scene_view --source screen` need
a drawn window and do not. A relative `--output-path` lands under the project root. For
before/after pairs outside a test run — aiming the Scene view at a chosen pivot and angle, writing
each PNG to its own temp path — there is a drop-in script at `unity-urp-migration` →
`resources/Editor/SceneCapture.cs`.

## Reading the envelope, not the exit line

Every CLI-native command (`status`, `editors`, `open`, `close`, `test`, `run`, `build`,
`recompile` …) prints one envelope under `--format json`, and a failure is still a complete
document on **stdout** — there is no need to scrape stderr:

```json
{ "success": false, "command": "status",
  "data": { "count": 0, "instances": [] },
  "errors": [ { "code": "STATUS_NO_INSTANCES", "message": "…" } ],
  "warnings": [] }
```

> **Branch on `success`, never on `data`.** The example above is real output: `success` is false
> while `data` is present and well-formed. Code that tests for the presence of `data` reads that
> as a healthy Editor with zero instances.

`errors[0].code` is the stable identifier; the message is localized. `--format` accepts
`human | json | tsv | ndjson | github`, and in CI pair `--non-interactive` with `--yes` where a
command asks. A `notifications` array can ride along on the envelope; ignore it, and never run a
remediation it suggests without a person's say-so.

## Two names that mean the wrong thing

| Looks like | Actually is |
|---|---|
| `unity logs` | The **Hub** log. Not `Editor.log`, not your game's output. `unity logs --console` reads the running Editor's console instead. |
| `unity status` | Only the Editors whose Pipeline answers. An Editor without the package, or one stuck at startup, is missing from it — `unity editors running` lists every Editor. |

## Installing the package is a project change

`unity pipeline install` adds `com.unity.pipeline` to `Packages/manifest.json` and pulls its
dependencies. On a project that already uses `com.unity.collections`, the import logs:

```
Duplicate assembly 'System.Runtime.CompilerServices.Unsafe.dll' with different versions detected
```

Harmless — the Editor resolves it and the pipeline works. Worth knowing before you attribute an
unrelated compile problem to it.

If you installed it only to debug, revert deliberately:

```bash
git checkout -- Packages/manifest.json Packages/packages-lock.json
```

## Re-measure before you quote

```bash
unity open <p> --batchmode --until-ready --format json
for i in 1 2 3 4 5; do /usr/bin/time -p \
  unity command script eval 'return Application.unityVersion;' --format json --result-only >/dev/null; done
unity close <p> --format json
```

| Loop | Cost per iteration |
|---|---|
| `-batchmode` | ~20 s warm (`reference/cli-harness.md`) |
| live Editor `script eval` | **sub-second warm** (a first call around a second) |
