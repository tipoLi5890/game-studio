# Headless editor runs: the command line, the data, the bound, the verdict

## 1. The binary

```bash
export UE_ROOT=/path/to/the/engine            # the folder that holds Engine/
python3 scripts/editor_run.py which
```

```
found: <UE_ROOT>/Engine/Binaries/Win64/UnrealEditor-Cmd.exe
found: <UE_ROOT>/Engine/Binaries/Win64/UnrealEditor.exe
editor: <UE_ROOT>/Engine/Binaries/Win64/UnrealEditor-Cmd.exe (from UE_ROOT)
editor_run: PASS <UE_ROOT>/Engine/Binaries/Win64/UnrealEditor-Cmd.exe
```

| Platform | The editor for command-line runs |
|---|---|
| Windows | `Engine/Binaries/Win64/UnrealEditor-Cmd.exe` |
| Linux | `Engine/Binaries/Linux/UnrealEditor` |
| Mac | listed by `which` under `Engine/Binaries/Mac/`; pass the one to use with `--editor PATH` |

`which` prints every `UnrealEditor*` it finds and picks `UnrealEditor-Cmd` first; `--editor PATH`
overrides the choice. With no `--engine`, `UE_ROOT` or `--editor`, nothing runs (exit 3).

## 2. Two ways to run a Python script

| | Commandlet | Full editor |
|---|---|---|
| Arguments | `-run=pythonscript -script="<script.py>"` | `-ExecutePythonScript="<script.py>"` |
| `editor_run.py python` | default | `--full-editor` |
| A level | none is loaded: load one first with `unreal.get_editor_subsystem(unreal.LevelEditorSubsystem).load_level("/Game/CourierRun/Maps/Rooftops")` | the startup level is loaded before the script runs |
| Use for | asset work: list, create, import, save | work on the level the project opens with |

The editor shuts down when the script ends, in both. Script arguments go after the script's name
inside the quoted value (`-script="<script.py> <arg> <arg>"`, `--script-arg` in the runner); the
runner's own channel for data is the environment (§4). The plugin "Python Editor Script Plugin"
must be enabled in the project (and "Editor Scripting Utilities" is recommended).

## 3. The flags every headless run carries

| Flag | Effect |
|---|---|
| `-unattended` | no dialogs, no waiting for input |
| `-nullrhi` | no rendering hardware: a step that needs rendering (thumbnails, screenshots) has none |
| `-nosplash` | no splash screen |
| `-stdout`, `-FullStdOutLogOutput` | the log on standard output too |
| `-ABSLOG=<absolute path>` | the log file at a path the runner chose, so it never has to guess a file name |

Others that help: `-NoShaderCompile` (a commandlet compiles no shaders), `-deterministic` (fixed
time step and seed), `-ExecCmds="<cmd>;<cmd>"` (console commands), `-LogCmds="<Category> <Verbosity>"`.
Arguments are case-insensitive; a custom argument does nothing unless the project's code parses it.

## 4. Getting data back out

Never scrape standard output for results: it carries the whole log, interleaved, and `print`
output goes to the Output Log like any other line. Instead:

1. **Inputs** go in environment variables: `--env COURIER_ROOT=/Game/CourierRun/Props`.
2. **Results** go in a JSON file whose path the runner sets in `UNREAL_DEV_OUT` (`--out PATH`,
   default a file in the run folder). The script writes it with plain `json.dump`.
3. **The verdict** goes in one log line, the script's last act (§5).

```python
import json, os
import unreal

rows = [str(p) for p in unreal.EditorAssetLibrary.list_assets("/Game/CourierRun", recursive=True, include_folder=False)]
with open(os.environ["UNREAL_DEV_OUT"], "w", encoding="utf-8") as f:
    json.dump({"assets": rows}, f)
unreal.log(f"UNREAL_DEV_DONE courier_list assets={len(rows)}")
```

The runner reads the JSON back and FAILs a run whose sentinel came without a valid file.

## 5. The sentinel

- The last thing a script does is `unreal.log("UNREAL_DEV_DONE <tool> <summary>")`; on a known
  failure, `unreal.log("UNREAL_DEV_FAIL <tool> <reason>")` and return.
- Wrap the work in `try`/`except Exception`, log the error with `unreal.log_error`, then the
  `UNREAL_DEV_FAIL` line: a script that dies without a sentinel leaves only "it never got there".
- No sentinel means UNVERIFIED, whatever the exit code: an exit code does not say whether the
  script reached its end.

## 6. Bounding the run

- **A wall clock on every run** (`--timeout`, default 1800 s). On timeout the runner ends the
  whole process group (on Windows the process tree), so no child process is left running.
  A timeout is UNVERIFIED, never PASS. macOS has no `timeout` command: bound runs from the script.
- **One editor at a time per project.** Two processes writing one project's files (a headless run
  beside an open editor) can each overwrite what the other saved; close the editor, or run on a
  copy.
- `init_unreal.py` runs at every start, headless runs included: a slow or failing one slows or
  breaks every run.

## 7. The verdict

```bash
python3 scripts/editor_run.py python --project CourierRun/CourierRun.uproject \
    --script CourierRun/Content/Python/courier_asset_report.py --out report.json \
    --env COURIER_ROOT=/Game/CourierRun/Props
```

```
editor: <UE_ROOT>/Engine/Binaries/Win64/UnrealEditor-Cmd.exe (from UE_ROOT)
command: <editor> <project>/CourierRun.uproject -run=pythonscript -script=<project>/Content/Python/courier_asset_report.py -unattended -nullrhi -nosplash -stdout -FullStdOutLogOutput -ABSLOG=<run>/editor.log
log: <run>/editor.log
stdout: <run>/stdout.txt
judged: <run>/editor.log
sentinel: line <n> UNREAL_DEV_DONE courier_asset_report assets=2
out: report.json
editor_run: PASS exit=0 wall=<s>s fatal=0 errors=0 warnings=0 sentinel=DONE
```

| Exit | Verdict | Meaning |
|---|---|---|
| 0 | `PASS` | the exit code `--expect` names (default 0), no Fatal or Error line, `UNREAL_DEV_DONE`, and for `python` a valid `--out` file |
| 2 | `FAIL` | a Fatal or Error line (each on a `MARKER` line), `UNREAL_DEV_FAIL`, a non-zero automation exit code, another exit code, a sentinel with no JSON file |
| 3 | `UNVERIFIED` | no binary, a timeout, no output, no sentinel, `--dry-run` |
| 1 | refused / usage | no `.uproject`, no script, a bad `--env`, a bad flag |

The marker rule is the one `unreal-config-logs` → `reference/logging.md` §6 describes, from the
same shared block; scan the kept log with that skill's `log_scan.py` for the first error and the
blocks. `--dry-run` prints the command without running it; `--echo` prints the judged log.

## 8. Other runs through the same bound

`run` passes everything after `--` to the editor and judges the run the same way:

```bash
python3 scripts/editor_run.py run --project CourierRun/CourierRun.uproject -- -ExecCmds="Automation RunTest CourierRun;Quit"
```

A project commandlet goes the same way, with `--sentinel` and its run name after the `--`
(`reference/commandlets.md` §4). Automation tests and their JSON report:
`unreal-automation-tests`. Cooking: `unreal-packaging`.

## Symptom → cause → fix

| Symptom | Cause | Fix |
|---|---|---|
| `UNVERIFIED ... no UNREAL_DEV_DONE line` | the script raised before its end, or never ran | the `MARKER` lines and `log_scan.py`; wrap the work as in §5 |
| `FAIL ... the sentinel came but ... is not a JSON file` | the script did not write `UNREAL_DEV_OUT` | write the file before the sentinel |
| The script finds no actors, no level | the commandlet loads no level | `load_level(...)` first, or `--full-editor` |
| `UNVERIFIED ... timeout after N s` | a dialog, a hang, or a run longer than the bound | `-unattended` is there; raise `--timeout`; read the kept log |
| The editor runs but the Python is never executed | the Python plugin is not enabled in the project | enable "Python Editor Script Plugin" |
| A path with a space breaks the run | an unquoted value | the runner quotes a value with a space (`-script="..."`); keep paths simple |
| Results differ from a run in the open editor | the open editor had unsaved changes, or both wrote the project | save and close the editor first |
