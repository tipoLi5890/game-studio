# The Editor binary as a CLI: exit codes, guards, and the runner around them

> Part of the `unity-cli` skill. **The exit-code table in `SKILL.md` is the `unity` CLI's own. It
> does not apply here.** `Unity.app/Contents/MacOS/Unity` is a different program with a different,
> undocumented set, and reading one against the other is how a run that never happened gets
> reported green.

Reach for the binary only for what `unity test`, `unity build` and `unity run` cannot do: windowed
PlayMode (screenshots need frames), async Editor work that must not get `-quit` (a bake, a UPM
install, a package import), an entry point whose own exit code you need. Drive it through
`scripts/unity_run.py raw` (§8) rather than by hand.

---

## 1. The codes, and what each one means

| Exit | Cause | Results XML | Log length |
|---|---|---|---|
| `0` | Real success, **and also**: another Editor holds the project lock (or `1`); `-quit` given to an async `-executeMethod`; a bad argument | absent when nothing ran | tens of lines when nothing ran |
| `1` | A compile error in **any** assembly: batchmode EditMode `-runTests`, and `-executeMethod`; also a project another Editor holds | none written | several hundred lines; tens for a held project |
| `2` | Tests ran and some failed | **written**, `failed` > 0 | full length |
| `3` | Windowed PlayMode `-runTests` that never started (a compile error, which batchmode reports as `1`) | none written | several hundred lines |
| `198` | No valid Editor licence (`No valid Unity Editor license` in the log) | none | tens of lines |

- **The same fault gives different codes depending on how the run was launched.** `1` and `3`
  both mean *nothing ran*.
- **`2` is a verdict, not a crash.** `exit=2` beside `total="70" passed="69" failed="1"` is the
  harness working. Do not retry it (`unity-debug` → `reference/harness-trust.md`).
- `unity run` and `unity test` translate these into the CLI's set (an Editor `Exit(3)` becomes `6`),
  which is why an entry point that reports through its own exit code needs the raw binary.

## 2. The verdict lives in the results file, not in `$?`

A stale XML reads as a pass, a missing one means the run did not happen, and the cause is in the
log:

```bash
grep -E "error CS|Aborting batchmode|No valid Unity Editor license" Logs/play.log | sort -u
grep -o 'total="[0-9]*" passed="[0-9]*"[^>]*failed="[0-9]*"' Logs/play.xml | head -1
```

For example, an `exit 3` traces to
`Assets/Games/<Project>/<Project>Game.cs(31,145): error CS1026: ) expected`: a scripted edit put a
`//` comment into the middle of a multi-line argument list and commented out the closing `);`.

> **Log length separates "never started" from "started", and nothing finer.** A run blocked by a
> held project leaves tens of lines; a compile failure several hundred; a real EditMode run can
> leave fewer than that, and a full PlayMode run thousands. Use the XML for the verdict and
> calibrate the bands on your own project before anything branches on them.

## 3. `198` is an account session, not a project problem

Every headless invocation starts failing at once with a short log saying `No valid Unity Editor
license`; nothing about the project changed, the CLI's sign-in went stale.

```bash
unity license status --format json
```

```json
{"success":true,"data":{"active":true,"signedIn":true,"authMode":"oauth",
 "licenses":[{"product":"Unity Personal","type":"Assigned","organization":"…","expires":"…"}]}}
```

**Branch on `data.active`**, not on the exit code. `active:false` → `unity auth login`, or open
Unity Hub once. A wrapper with no JSON parser:

```bash
unity license status --format json | grep -q '"active":[[:space:]]*true' \
  || { echo "no active licence: run unity auth login" >&2; exit 4; }
```

## 4. `-executeMethod` is blocked by *any* assembly's compile error

Unity compiles every assembly before it invokes anything, so a broken **test** file stops an Editor
method that has nothing to do with tests. A font-building entry point returned `exit=1` and never
ran; the cause was `Assets/Tests/EditMode/CoreTests.cs(98,90): error CS0103: The name
'SystemLanguage' does not exist in the current context`, one test file missing
`using UnityEngine;`. **`grep -E 'error CS' <log> | sort -u` before you blame your method**: the
first `error CS` line is usually in a file you were not thinking about.

## 5. Which entry points must not be given `-quit`

| Entry point shape | `-quit`? | Why |
|---|---|---|
| Synchronous method ending in `EditorApplication.Exit(code)` | Safe | Nothing is pending when it returns |
| Anything that starts **async** Editor work | **Never** | The Editor quits before deferred work runs; exit `0`, nothing done |
| `-runTests` | **Never** | The test framework exits by itself; `-quit` can kill it before the report is written |

`unity run` always injects `-quit`. Under it an `EditorApplication.delayCall` scheduled by the
method never ran and the run still exited `0`; an awaited `Task.Delay` did finish. Do not reason
about which kind survives: run async work through `raw` without `-quit`, have it call
`EditorApplication.Exit` itself, and log a sentinel as its last act. The UPM client
(`Client.AddAndRemove`) and `AssetDatabase.ImportPackage` are the two common cases; the worked
installer is `unity-new-project` → `reference/package-bootstrap.md`. **Verify the artifact**: grep
the manifest, stat the generated asset.

## 6. One Editor per project, and how to tell one is open

A headless run against a project an Editor already has open dies with a localized
`Aborting batchmode due to fatal error: …` line (grep `Aborting batchmode`, not the sentence) and
no results file. Refuse to start instead:

```bash
unity editors running --format json     # data.instances[]: pid, projectPath, hasPipeline, reachable
```

`editors running` lists every Editor process with the project it holds, including Editors with no
Pipeline package and Editors that do not answer; `unity status` lists only the reachable ones
(`reference/live-editor.md` §2). Compare `projectPath` with yours. On a machine **without the CLI**
there is one fallback:

```bash
pgrep -f '([C]ontents/MacOS/Unity|/[E]ditor/Unity)( -|$)' >/dev/null && echo "an Editor is running"
```

It matches a bare and a Hub-launched Editor (the macOS bundle path, or an `Editor/Unity` binary
elsewhere) and not the Hub, its helpers, the licensing client or the compiler server; the brackets
stop it matching its own command line. **It is a presence check, not a count**: an Editor's worker
processes share its binary path, so one Editor matches several times; to count, keep only the hits
whose parent is not itself an Editor. The plugin's shell scripts use this same pattern.

**Refuse, do not fight the lock.** A run that goes ahead against a held project reports nothing
useful and can let a change ship with its suite silently unrun. With no Editor running and
`Temp/UnityLockfile` present, the lockfile is a corpse (`unity-debug` →
`reference/harness-trust.md`); a leftover one from a force-killed Editor did not stop the next
`unity build`.

**Per project is not per machine.** Memory decides how many Editors fit at once: three Editors on
a 16 GB machine shared by several agents made a watchdog time out. Count them with
`data.count` from `unity editors running` before starting another (`unity-debug` →
`reference/parallel-runs.md`).

**The Editor install also ships a .NET runtime and a C# compiler**
(`Scripting/NetCoreRuntime/dotnet`, `Scripting/DotNetSdkRoslyn/csc.dll`). With the NUnit build in
`Library/PackageCache`, they run a project's engine-free tests with no Editor at all:
`unity-new-project` → `reference/pure-test-lane.md`.

## 7. Wrappers written in bash 3.2

macOS ships **bash 3.2.57**, and `#!/usr/bin/env bash` finds it first. Two traps that stop Unity
from ever being invoked:

| Written | What happens |
|---|---|
| `"${1,,}"` (lowercase expansion, bash 4) | `bad substitution` at expansion time, while `bash -n` calls the script fine |
| `"${arr[@]}"` on an **empty** array under `set -u` | bash 3.2 treats it as unbound and aborts |

Replacements: `lower="$(printf %s "$1" | tr '[:upper:]' '[:lower:]')"` and
`${arr[@]+"${arr[@]}"}`.

## 8. The runner: `unity_run.py raw`

```bash
python3 scripts/unity_run.py which --project .
python3 scripts/unity_run.py raw . --results Logs/play.xml --timeout 1800 \
  -- -runTests -testPlatform PlayMode -testResults Logs/play.xml
python3 scripts/unity_run.py raw . --sentinel "[PackageInstaller] resolved" --timeout 900 \
  -- -batchmode -executeMethod ProjectBootstrap.PackageInstaller.Install
```

`raw` launches the Editor that `unity editors path` names for the project's
`ProjectVersion.txt` version (`--editor PATH` or `$UNITY` names another), adds `-projectPath` and
`-logFile` unless you pass them, and kills the process group at the wall clock. Everything after
`--` goes to Unity unchanged: add `-batchmode` for a headless run and leave it off for windowed
PlayMode; never add `-quit` to `-runTests` or async work (§5). `--results` names the file the
verdict requires, so give the same path to `-testResults`; `--sentinel` names the log line that
proves the work finished. A sentinel must start a log line, and one that the command line contains is refused (exit 1),
because the log repeats every argument. The verdict reads the log as well as the exit, in this
order:

1. The wall clock ran out: FAIL if the log already has an `error CS` line or the results list a
   failed test, else UNVERIFIED.
2. Editor exit `198`: UNVERIFIED (the licence, §3).
3. `unity editors running` listed the project before the run (§6): UNVERIFIED at any exit, unless
   the log or results already show a failure.
4. An `error CS` line, a failed test, or an Editor exit other than `0`: FAIL.
5. Exit `0`: UNVERIFIED without a log, without `--results` or `--sentinel`, with a results file
   that is missing or has no passed test, or without the sentinel line; otherwise PASS.

Run the licence check (§3) before it.

## Porting

- **Re-derive each Editor exit code on a new Unity version, platform or CI image** with one
  deliberately broken run per code; Unity publishes no contract for them.
- **Check Linux and Windows process names before porting the fallback pattern**; it is written
  for macOS. Where the CLI is installed, use `unity editors running` instead.
