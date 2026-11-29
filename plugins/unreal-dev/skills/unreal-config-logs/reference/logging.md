# Logging: categories, verbosity, where the lines go, and reading them back

## 1. A category of the project's own

`templates/CourierRunLog.h` goes in `Source/CourierRun/Public/`, `templates/CourierRunLog.cpp` in
`Source/CourierRun/Private/`:

```cpp
// CourierRunLog.h
#pragma once

#include "Logging/LogMacros.h"

DECLARE_LOG_CATEGORY_EXTERN(LogCourierRun, Log, All);
```

```cpp
// CourierRunLog.cpp
#include "CourierRunLog.h"

DEFINE_LOG_CATEGORY(LogCourierRun);
```

The declaration goes below the header's includes, the definition below the `.cpp`'s, once. The
second argument is the category's verbosity, one of the levels in §3. `LogTemp` exists everywhere for quick lines;
a category of the project's own can be filtered and silenced on its own.

## 2. Writing a line

```cpp
#include "CourierRunLog.h"

UE_LOG(LogCourierRun, Warning, TEXT("Parcel %d has no destination"), ParcelId);
UE_LOG(LogCourierRun, Display, TEXT("Courier %s reached the depot"), *Courier->GetName());
```

- `TEXT("...")` around the format; `%s` takes a `TCHAR*`, so an `FString` goes in with a leading
  `*`; `%d` for integers, `%f` for floats.
- Structured: `UE_LOGFMT` with `#include "Logging/StructuredLog.h"`; fields by position
  (`"Parcel {Id} at {Stop}"`, then the values) or by name (`("Id", ParcelId)`), not both in one line.

## 3. Verbosity

| Verbosity | Goes to | Note |
|---|---|---|
| `Fatal` | console and log file | then crashes, even with logging off |
| `Error` | console and log file | commandlets and the editor collect them; **an Error line makes a commandlet fail** |
| `Warning` | console and log file | collected and reported |
| `Display` | console and log file | |
| `Log` | log file only | not on the console |
| `Verbose`, `VeryVerbose` | log file, when enabled for the category | |

Change a category's verbosity while running with `log LogCourierRun Verbose` in the console, or
for a whole run with `-LogCmds="LogCourierRun Verbose"` (it takes several categories, and `all`
for every category).

## 4. Where the lines go

| Where | How |
|---|---|
| `<Project>/Saved/Logs/` | the project's logs; the documentation names no file, so take the newest |
| a file you name | `-ABSLOG=<absolute path>` (the runner of `unreal-editor-python` always passes one), `-log=<file>` |
| standard output | `-stdout` (this plugin's runs add `-FullStdOutLogOutput` beside it) |
| the editor | Window > Output Log |

Since `Log` lines reach only the file, judge a headless run by its log file, not by what reached
the console.

## 5. Asserts in the log

| Macro | When false | In Shipping and Test |
|---|---|---|
| `check(x)`, `checkf(x, fmt, ...)` | halts (`checkf` logs the message) | off by default (`USE_CHECKS_IN_SHIPPING` turns them on) |
| `verify(x)`, `verifyf(...)` | halts | the expression still runs; nothing halts |
| `ensure(x)`, `ensureMsgf(...)` | reports to the crash reporter and **carries on** | evaluated in every build |
| `ensureAlways(...)`, `ensureAlwaysMsgf(...)` | the same, every time | |
| `checkNoEntry()`, `unimplemented()` | halts when the line is reached | |

An `ensure` reports only the first time it fails in a session: one line in the log may stand for
many failures. A bug a `check` catches in Development passes silently in Shipping. The macros
live in `Misc/AssertionMacros.h`. The engine's own wording for a failed assert is not documented,
so the scanner below keys on verbosity; give your engine's text with `--pattern` once seen.

## 6. Reading a log back

```bash
python3 scripts/log_scan.py --project CourierRun              # the newest log, and Saved/Crashes
python3 scripts/log_scan.py /tmp/run/editor.log --require-sentinel
python3 scripts/log_scan.py editor.log --ignore-category LogCourierRun --pattern 'route audit failed'
```

```
log: editor.log
first: line 2 error LogTemp
  | LogTemp: Error: courier_asset_report: no folder /Game/CourierRun/Props
  | LogTemp: Error: courier_asset_report: no folder /Game/CourierRun/Characters
error   LogTemp: 2 line(s), 2 distinct
             1 x courier_asset_report: no folder /Game/CourierRun/Props
             1 x courier_asset_report: no folder /Game/CourierRun/Characters
error   LogCourierRun: 2 line(s), 1 distinct
             2 x parcel # not found
exit: sentinel=UNREAL_DEV_FAIL courier_asset_report root missing tests_exit=none last_line='...'
log_scan: FAIL fatal=0 errors=4 warnings=0 blocks=2 sentinel=FAIL lines=6 (4 Error line(s); the script printed UNREAL_DEV_FAIL)
```

- **A marker line** is a category token followed by `Fatal:`, `Error:` or `Warning:`; the rest
  of the line's layout is not documented, so the prefix before the category may be anything.
- **A block** is a run of marker lines in one category plus the lines after them that carry no
  category (a call stack, a wrapped message). **The first error** is the earliest Fatal or Error
  block; fix it first, since the blocks after it are often its consequences.
- Repeats are folded (numbers become `#`, quoted names `'_'`), so a cascade shows as one message.
- `--ignore-category CAT` and `--ignore REGEX` drop known noise; `--pattern REGEX` counts extra
  lines as errors; `--fail-on-warning` fails on warnings; `--json PATH` keeps the summary.

| Exit | Verdict | Meaning |
|---|---|---|
| 0 | `PASS` | no Fatal or Error line, no `UNREAL_DEV_FAIL`, an automation exit code of 0 if any, no crash folder from the run |
| 2 | `FAIL` | one of those, each counted on the verdict line |
| 3 | `UNVERIFIED` | no log, an empty log, or `--require-sentinel` and no `UNREAL_DEV_DONE` |
| 1 | usage | a bad flag, no input |

`PASS lines=0`, or a pass on a file with no engine lines at all, means the wrong file was read.

## Symptom → cause → fix

| Symptom | Cause | Fix |
|---|---|---|
| A commandlet "failed" with no crash | an Error line was logged | `log_scan.py` on its log: the first error is the cause |
| `UE_LOG` lines missing from the console | verbosity `Log` goes to the file only | read the file; or log at `Display` |
| A `Verbose` line never appears | the category's verbosity is lower | `-LogCmds="LogCourierRun Verbose"` |
| `%s` prints garbage | an `FString` passed without `*` | `*Name` |
| An ensure fired once, the bug happens every time | `ensure` reports once per session | `ensureAlways` while hunting it |
| A call inside `check(...)` never runs in Shipping | checks are off there, expression included | `verify(...)` when the expression must run in every build |
