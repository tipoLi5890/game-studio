# Running automation tests from the command line

> Part of the `unreal-automation-tests` skill. The editor runs the tests; this file is the command
> line, the filters and the settings that change what runs. Starting the editor headless under a
> timeout is `unreal-editor-python` → `reference/headless-runs.md`; this skill never starts it.

## 1. The command

Build the editor target first (`unreal-compile-loop`): a test added since the last build does not
exist yet. Then run, with an absolute report folder:

```bash
UnrealEditor-Cmd.exe "C:/Work/CourierRun/CourierRun.uproject" \
  -ExecCmds="Automation RunTest CourierRun.RouteMath;Quit" \
  -ReportExportPath="C:/Work/CourierRun/Saved/TestReports/route" \
  -unattended -nullrhi -nosplash -stdout -FullStdOutLogOutput
```

On Linux the binary is `Engine/Binaries/Linux/UnrealEditor`; on other hosts find it under the
engine's `Engine/Binaries/<Platform>/` (the runner in `unreal-editor-python` does). Each flag has a
job:

| Flag | Why it is there |
|---|---|
| `-ExecCmds="Automation RunTest <filter>;Quit"` | runs the tests that match, then quits |
| `-ReportExportPath="<dir>"` | writes the JSON report there: the verdict's main source |
| `-unattended` | no dialog waits for a person |
| `-nullrhi` | no rendering device, so it runs on a build machine; drop it for `NonNullRHI` tests |
| `-stdout -FullStdOutLogOutput` | the whole log on standard output, where the runner keeps it |

Then judge the run, never by the process exit code alone:

```bash
python3 scripts/test_report.py --report "C:/Work/CourierRun/Saved/TestReports/route" \
    --log run.log --require CourierRun.RouteMath.Length
```

## 2. Filters

| `Automation RunTest ...` | Runs |
|---|---|
| `CourierRun.RouteMath.Length` | one test |
| `CourierRun.RouteMath.Length+CourierRun.RouteMath.Spec` | several, joined by `+` |
| `CourierRun.RouteMath` | every test under that part of the path (the simple test and the spec) |
| `Group:CourierRun` | the tests of a group defined in config (§3) |

A misspelt filter runs nothing, and only the count of tests shows it: `test_report.py` fails a
run in which zero tests ran.

## 3. Groups and exclusions in config

Groups and exclusions are lines in `DefaultEngine.ini` (or a platform's config file), in the
section the engine in use documents for its automation settings: find its name with the method in
`unreal-project` → `reference/api-lookup.md` before writing it, and see
`unreal-config-logs` → `reference/ini-stack.md` for how the files stack.

```ini
+Groups=(Name="CourierRun", Filters=((Contains="CourierRun.", MatchFromStart=true),(Contains=".RouteMath.")))
+ExcludeTest=(Test="CourierRun.RouteMath.Spec",Reason="waiting on the new route data",Warn=False)
```

- A filter is `Contains="..."`, matched anywhere in the path, or at its start with
  `MatchFromStart=true`; a group runs with `Automation RunTest Group:CourierRun`.
- `Test=` names a test or a whole section of the path; `RHIs=("Vulkan", "DirectX 11")` limits an
  exclusion to those rendering interfaces. An excluded test shows as `Skipped`, its reason attached
  as an info event. `test_report.py` reports a skipped test and does not count it as run, so a
  group that is all exclusions still fails as zero tests.

## 4. Resuming after a crash

`-ResumeRunTest` with the same `-ReportExportPath` starts from the first test the report has not
run. The test that was in progress when the process died counts as failed, so the crash is not
lost; read the crash folder for the cause (`unreal-config-logs` → `reference/crashes.md`).

## 5. In CI

1. Build the editor target and keep its log (`unreal-compile-loop`).
2. Run the tests through the editor runner with a wall-clock timeout
   (`unreal-editor-python` → `reference/headless-runs.md`); a hung latent test is ended by that
   clock, never by the engine.
3. `python3 scripts/test_report.py --report DIR --log LOG --json-out summary.json`, and branch on
   its exit code: 0 pass, 2 the tests failed or did not finish, 3 nothing could be read (no report,
   no automation lines: the editor never reached the tests), 1 a usage error.
4. Keep the report folder and the log as the job's artefacts.

Give the report a fresh folder per run. `test_report.py` reads the newest report under the folder
it is given, so a stale report from an earlier run in the same folder can stand in for a run that
wrote nothing; a fresh folder turns that case into exit 3.
