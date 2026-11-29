# After an MCP edit: the command-line checks that make it a verdict

An MCP call that reports success says the editor ran it. Whether the project is now right is
answered from the command line, by the same gates every other change goes through.

## 1. In the editor, before leaving it

1. **Read the change back** with a read-only call: the actor, asset or setting as it now is.
2. **Save** what the edit touched; the command-line checks see only what is on disk.
3. **Note the editor's log**: the newest file in `Saved/Logs` covers the session, its
   `LogModelContextProtocol` lines included.
4. **Close the editor** before any check that starts another editor process or rebuilds C++.

## 2. The gates, by what the edit touched

| The edit touched | Gate | Skill |
|---|---|---|
| C++ (files, or through Live Coding) | a build of the editor target with the editor closed; a header change always takes this path | `unreal-compile-loop` |
| Assets (created, renamed, moved, edited) | a headless script that reads them back and writes a JSON report, judged by its sentinel | `unreal-editor-python` |
| A level | the same, loading the level first (`load_level`) or with `--full-editor` | `unreal-editor-python` |
| Behaviour covered by tests | the automation tests, judged by the JSON report | `unreal-automation-tests` |
| Config (project settings) | `ini_resolve.py lint` and `resolve` on the changed key | `unreal-config-logs` |
| Anything | `log_scan.py --project` over the session's log: no Error line, no crash folder | `unreal-config-logs` |

## 3. One pass, end to end

```bash
python3 scripts/mcp_config_check.py CourierRun                    # the configuration still agrees
# ... the MCP edits, read back, saved; the editor closed ...
python3 <unreal-config-logs>/scripts/log_scan.py --project CourierRun
python3 <unreal-editor-python>/scripts/editor_run.py python --project CourierRun/CourierRun.uproject \
    --script CourierRun/Content/Python/courier_asset_report.py --out report.json
```

(`<skill>` stands for that skill's folder.) The edit is done when each gate prints `PASS`; a
`FAIL` sends the work back, an `UNVERIFIED` means the gate did not run and nothing is known yet.

## Symptom → cause → fix

| Symptom | Cause | Fix |
|---|---|---|
| The MCP said success, the headless check does not see the change | not saved | save in the editor, rerun the check |
| The headless run and the editor disagree about an asset | both had the project open | close the editor, rerun |
| A C++ change works in the editor, the closed-editor build fails or behaves differently | Live Coding took a change it cannot carry (a new member, a layout change) | the closed-editor build is the truth (`unreal-compile-loop`) |
| `log_scan` finds Error lines from the session | the session logged errors that the calls' results did not show | start from the first error in the log; redo the step it belongs to |
