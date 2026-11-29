# BuildCookRun: one command, six stages

> Part of the `unreal-packaging` skill. The Automation Tool command that turns a project into a
> build, the flags this plugin names, and how `scripts/uat_run.py` runs and judges it. Compiling
> alone is `unreal-compile-loop`; the project's ini files are `unreal-config-logs`.

## 1. The Automation Tool

`RunUAT.bat` (Windows) and `RunUAT.sh` (Mac, Linux) sit in the engine's `Engine/Build/BatchFiles`.
`RunUAT COMMAND [-ARG ...] COMMAND2 [-ARG ...]` runs commands in order; `-Help` after a command
prints that command's own help, `-List` lists the commands. On Linux the engine's quickstart names
the engine root `$UE_ROOT`; `uat_run.py` reads the same variable.

```bash
"$UE_ROOT/Engine/Build/BatchFiles/RunUAT.sh" BuildCookRun -Help      # every flag the engine in use takes
```

## 2. The stages

| Switch | Stage | What it does |
|---|---|---|
| `-Build` | Build | compiles the executables for the platform |
| `-Cook` | Cook | runs the engine in a special mode that converts content for the platform |
| `-Stage` | Stage | copies the executables and the cooked content to a staging area outside the project folder |
| `-Package` | Package | turns the staged build into the platform's native distribution format |
| (Deploy) | Deploy | puts the build on a device |
| `-Run` | Run | starts the packaged project on the target platform |

The stages run in that order, each on what the one before produced. A stage left out does not run,
so the next one works on what an earlier run left: `-Stage -Package` without `-Cook` stages the last cook,
whatever it held.

## 3. The flags this plugin names

| Flag | Value |
|---|---|
| `-project=` | the `.uproject`, absolute |
| `-platform=` | the target platform: `Win64`, `Mac`, `Linux` |
| `-clientconfig=` | `Debug`, `DebugGame`, `Development`, `Test` or `Shipping` (`reference/packaging-settings.md` §1) |
| `-Build` `-Cook` `-Stage` `-Package` `-Run` | the stages above |
| `-ScriptsForProject=` | before `BuildCookRun`, the same `.uproject`: the form the Project Launcher writes, which `compose` copies |

Every other flag (an archive folder, pak or I/O store options, a distribution build, a server
configuration) is the engine in use's: read `RunUAT BuildCookRun -Help`, and keep what you add in
one place, the `--extra` arguments of `uat_run.py compose`, so a review sees them.

```bash
"$UE_ROOT/Engine/Build/BatchFiles/RunUAT.sh" -ScriptsForProject=/work/CourierRun/CourierRun.uproject \
  BuildCookRun -project=/work/CourierRun/CourierRun.uproject -platform=Linux \
  -clientconfig=Development -Build -Cook -Stage -Package
```

The cook commandlet's arguments (`-run=cook`, `-targetplatform=`, `-cookonthefly`, `-map=`) belong
to the editor binary, not to UAT (`reference/cooking.md`); `uat_run.py lint` fails a UAT line that
carries them, and warns on `-targetplatform=` in place of `-platform=`.

## 4. Run it under a clock

```bash
python3 scripts/uat_run.py run --engine "$UE_ROOT" --project /work/CourierRun/CourierRun.uproject \
    --platform Linux --config Development --stages build,cook,stage,package \
    --log-out build/uat.log --expect build/CourierRun-Linux --timeout 7200
```

`run` composes the line, lints it (a problem stops it before anything runs), finds `RunUAT` under
`--engine` or `$UE_ROOT` (or takes `--uat PATH`; it never guesses a path), runs it with a wall-clock
timeout, keeps the whole log in `--log-out`, then classifies it. `--expect` names an output that
must exist afterwards: the folder the packaged build is written to (named with the engine in use's
own flag in `--extra`), or `<Project>/Saved/Sandboxes/Cooked-<Platform>` for a cook alone.
`classify LOG --exit-code N --expect PATH` judges a log another job produced.

| Exit | Verdict | When |
|---|---|---|
| 0 | `PASS` | exit code 0, no `Error` or `Fatal` line, every `--expect` path present |
| 2 | `FAIL` | a lint problem (nothing ran), a non-zero exit, an `Error` or `Fatal` line, a missing `--expect` output |
| 3 | `UNVERIFIED` | no `RunUAT` found, a timeout, an empty or missing log |
| 1 | usage | a bad flag, an unknown stage |

The first `Error` line and its category are printed with the stages requested: the category names
the engine system that logged it (read it with `unreal-config-logs` → `reference/logging.md`). A run with
no `--expect` passes on the exit code and the log alone, and the output says so: name the output.

## 5. From the symptom

| You see | Cause | Fix |
|---|---|---|
| `lint: -clientconfig=Release: not one of ...` | a configuration name from another tool | `Development`, `Test` or `Shipping` |
| `lint: -run=cook: an argument of the cook commandlet` | a cook command line pasted into UAT | use `-Cook`, or run the commandlet on its own (`reference/cooking.md`) |
| `run: UNVERIFIED timeout` | a first cook of a large project, a shader compile, a prompt waiting for input | a longer `--timeout`; read the kept log's last lines for what it was doing |
| exit 0, `expected output missing` | the stages that write the output were not requested, or wrote elsewhere | request `-Stage -Package`; name the output folder with the engine's own flag (`-Help`) |
| `FAIL first error ..., category` of the compiler or build tool | the code does not build for that platform or configuration | rebuild that target alone and read the first error (`unreal-compile-loop`) |
| A packaged build starts on another map, or a level is missing | the map was not in the cook | `reference/packaging-settings.md` §2 |
| The game works in the editor and not packaged | content reached only by a path string, never referenced by cooked content | `reference/cooking.md` §2 |
