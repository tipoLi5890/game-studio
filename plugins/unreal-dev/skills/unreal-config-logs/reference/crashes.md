# Crash folders: where they are and how to read one

## 1. Where

| What crashed | Folder |
|---|---|
| the editor, an editor run, a commandlet | `<Project>/Saved/Crashes/` |
| a packaged game on Windows | `%LOCALAPPDATA%\<Project>\Saved\Crashes\` |

Each crash gets its own folder, with `CrashContext.runtime-xml` (the crash's context file) and
whatever else the crash reporter, `CrashReportClient`, gathered.

## 2. After a run that ended badly

1. **Scan the log with the crash folders:**

   ```bash
   python3 scripts/log_scan.py --project CourierRun
   ```

   It reads the newest file in `Saved/Logs`, lists every folder in `Saved/Crashes` newest first,
   and marks `CRASH:` (a FAIL) for one written within `--crash-window` seconds (default 600) of
   the log's last write that holds `CrashContext.runtime-xml`; older ones are `crash-folder:`
   lines.
2. **Read the fatal block** the scan prints (`first:` or `fatal:`): the marker line and the call
   stack lines after it.
3. **Read `CrashContext.runtime-xml`** in the marked folder, and scan any log file in the folder
   the same way (`scripts/log_scan.py <folder>/<file>`).
4. **Tell a crash from an ensure.** An `ensure` reports to the crash reporter and the run carries
   on; a `check`, a `verify` or a `Fatal` line ends it (`reference/logging.md` §5).
5. **No crash folder and no sentinel:** the process was ended from outside (the runner's
   timeout) or hung; the runner's verdict says which (`unreal-editor-python`).

## 3. Settings that touch crash reports

- `[CrashReportClient]` keys: `DataRouterUrl`, `bSendUnattendedBugReports`, `bAgreeToCrashUpload`.
- Whether a packaged game carries the crash reporter is a packaging setting (`unreal-packaging`).
- Game code adds its own data to the crash context with `FPlatformCrashContext::SetGameData`
  (the current route and parcel make a crash on the rooftops easier to place).

## Symptom → cause → fix

| Symptom | Cause | Fix |
|---|---|---|
| `log_scan` prints `CRASH:` | the run crashed | the fatal block, then `CrashContext.runtime-xml` |
| `CRASH:` but no fatal block in the scanned log | the scan read another run's log | scan the run's own `-ABSLOG` file, or the log files in the crash folder |
| Many crash folders, which one | they are listed newest first | the one marked `CRASH:`, or the newest after the run started |
| An error report but the run went on | an `ensure` | find the condition; `ensureAlways` while hunting it |
