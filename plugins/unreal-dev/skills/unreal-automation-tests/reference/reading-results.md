# Reading the results: the report, the log, the verdict

> Part of the `unreal-automation-tests` skill. What a run leaves behind and how
> `scripts/test_report.py` turns it into one verdict line.

## 1. Three outputs, one verdict

| Output | Where | What it proves |
|---|---|---|
| The JSON report | a `.json` file under the `-ReportExportPath` folder (HTML files beside it) | every test that matched, its state and its events |
| The log lines | the run's standard output and the log in `Saved/Logs` | the order: each test started, each completed, the run's own end |
| The process exit code | the shell | almost nothing on its own: a crash before the tests and a clean run can both look normal |

A run is judged on the report and the log together. The report says what ran; the log says the run
reached its end. A crash mid-run leaves a log that stops inside a test and a report, when one is
written, with a test still in progress.

## 2. The report's keys

Top level: `devices`, `reportCreatedOn`, `succeeded`, `succeededWithWarnings`, `failed`, `notRun`,
`inProcess`, `totalDuration`, `comparisonExported`, `comparisonExportDirectory`, `tests`.

Per test in `tests`: `testDisplayName` (the short name), `fullTestPath` (the dot path),
`state` (`Success` for a pass, `Skipped` for an excluded test), `deviceInstance`, `duration`,
`dateTime`, `warnings`, `errors`, `artifacts`, and `entries`, each with an `event` (`type`,
`message`, `context`, `artifact`), `filename`, `lineNumber` and `timestamp`.

The file name of the report is not fixed: `test_report.py` takes the newest `*.json` under the
folder that carries a `tests` list, and prints which one it read.

## 3. The log lines

```
Test Started. Name={<short name>} Path={<full path>}
Test Completed. Result={<status>}. Name={<short name>} Path={<full path>}
**** TEST COMPLETE. EXIT CODE: <n> ****
```

Each line sits after the log's own prefix (time, frame, category, verbosity), which is not part of
the documented format; the parser finds the lines wherever the prefix ends. `EXIT CODE: 0` means no
test failed. `test_report.py` reads a `Fatal` line as the end of the run, wherever it sits.

The documented format leaves the status word open. `test_report.py` counts a log status of
`Success` (the report's word for a pass) as a pass, `Skipped` as not run, and any other word as a
failure, so give it `--report` whenever a report exists: the report's `state` is the documented
field, and a log whose status words differ shows up as a disagreement with it, never as a silent
pass.

## 4. The verdict

```bash
python3 scripts/test_report.py --report Saved/TestReports/route --log run.log \
    --require CourierRun.RouteMath.Length --json-out summary.json
```

```
FAIL CourierRun.RouteMath.Spec.RouteLength: started at log line 912 and never completed (a crash, a hang or a kill)
FAIL log: no TEST COMPLETE. EXIT CODE line: the run did not finish
test_report: FAIL 2 problems; 1 passed, 0 failed, 0 skipped; report ..., log run.log
```

| Exit | Verdict | When |
|---|---|---|
| 0 | `PASS` | at least `--min-tests` (default 1) tests ran, every one with state `Success`, the log (when given) reached `EXIT CODE: 0`, and every `--require` test passed |
| 2 | `FAIL` | a test in any state but `Success` or `Skipped`; zero tests ran; a test started and never completed; `inProcess` or `notRun` above zero; no `EXIT CODE` line after tests started; a non-zero `EXIT CODE`; a `Fatal` line; counters that disagree with the test list; the report and the log disagreeing on a test; a required test absent or failed |
| 3 | `UNVERIFIED` | nothing could be read: no report under the folder and no usable log, or a log with no automation line at all (the editor never reached the tests) |
| 1 | usage | neither `--report` nor `--log`, a bad flag |

| Flag | Effect |
|---|---|
| `--report DIR\|FILE` | the `-ReportExportPath` folder, or one report file |
| `--log FILE` | the captured standard output or the log file |
| `--min-tests N` | fewest tests that must run (default 1; never 0) |
| `--require PATH` | a full test path that must run and pass (repeatable) |
| `--json-out FILE` | a summary JSON: `pass`, `counts`, `problems`, `warnings`, the files read |

Each problem is a `FAIL` line above the verdict, with the test's path and, from the report, its
first non-`Info` event message, so the line names the broken rule.

## 5. When the verdict surprises you

| The verdict says | Look at |
|---|---|
| `zero tests ran` | the filter's spelling; whether the editor target was built after the test was added; the test's context flags (`reference/writing-tests.md` §6) |
| `started ... and never completed` | the log's last lines before the end, then the crash folder (`unreal-config-logs` → `reference/crashes.md`); a latent case that never finished |
| `the report says passed, the log says failed` | two runs writing to one report folder: give each run a fresh folder |
| `counters ... disagree` | a report edited or merged by hand, or cut off while it was written |
| `UNVERIFIED ... no automation lines` | the editor failed before the tests: read the same log for its errors (`unreal-config-logs` → `reference/logging.md`) |
