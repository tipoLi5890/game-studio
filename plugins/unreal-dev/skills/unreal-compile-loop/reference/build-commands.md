# Build commands

The build tool (UnrealBuildTool) builds one target at a time. A target is named by a triple:
`<Target> <Platform> <Configuration>`, plus the project.

## 1. The triple

| Part | Values | Where the name comes from |
|---|---|---|
| Target | `CourierRunEditor` (editor), `CourierRun` (game), `CourierRunClient`, `CourierRunServer` | the project's `<Name>.Target.cs` files (`unreal-modules-build` → `reference/target-cs.md`) |
| Platform | `Win64`, `Mac`, `Linux` | the host or the target device |
| Configuration | `Debug`, `DebugGame`, `Development`, `Shipping`, `Test` | below |

| Configuration | Engine code | Game code | Console commands, stats, profiling |
|---|---|---|---|
| `Debug` | unoptimised | unoptimised | yes |
| `DebugGame` | optimised | unoptimised | yes |
| `Development` | optimised | optimised | yes (the editor's default) |
| `Test` | optimised | optimised | some: Shipping with a few tools kept |
| `Shipping` | optimised | optimised | none |

An IDE names a solution configuration `[Configuration][Target type]`: `DevelopmentEditor` is
`Development` with the editor target, and plain `Development` is the game target. On the command line
the triple is written out instead. To run a build: an uncooked game starts with the editor binary and
`-game`; a `Debug` build needs `-debug`.

## 2. The command

The Windows form, from the engine root:

```bat
Engine\Build\BatchFiles\Build.bat -Target="CourierRunEditor Win64 Development" -Project="C:\Work\CourierRun\CourierRun.uproject"
Engine\Build\BatchFiles\Build.bat -Target="CourierRunEditor Win64 Development" -Module="CourierRun" -Project="C:\Work\CourierRun\CourierRun.uproject"
```

`-Module=` builds one module of the target, which is quicker while you work on it. On Mac and Linux,
`scripts/build_run.py` searches the platform folders under `Engine/Build/BatchFiles/` for a `Build.*`
script, prints each path it finds, and passes the same arguments; when it finds none, or several,
name the script with `--build-script`. The argument form above is the Windows script's: read the
found script's own usage once before trusting it on another host. The packaging route builds too:
`RunUAT BuildCookRun -Build` (`unreal-packaging` → `reference/buildcookrun.md`).

```bash
python3 scripts/build_run.py run --engine "$UE_ROOT" --target CourierRunEditor --platform Mac \
    --configuration Development --project ~/Work/CourierRun/CourierRun.uproject --log-out build.log
python3 scripts/build_run.py run --build-script /path/to/the/build/script --target CourierRun \
    --platform Linux --configuration DebugGame --project CourierRun/CourierRun.uproject --module CourierRun
python3 scripts/build_run.py run --print-only --engine "$UE_ROOT" --target CourierRunEditor \
    --platform Win64 --configuration Development --project CourierRun/CourierRun.uproject
```

The engine root comes from `--engine` or `$UE_ROOT`. Arguments after `--` go to the build script
unchanged. `--timeout` (default 3600 s) bounds the run: a timeout is UNVERIFIED, never a pass.

## 3. The header tool alone

The header tool runs inside every build, first. Its page gives the form that runs only it, through
the build tool's script, which is a quick reflection check:

```
RunUBT -Mode=UnrealHeaderTool "-Target=CourierRunEditor Win64 Development -Project=\"C:\Work\CourierRun\CourierRun.uproject\""
```

It takes `-Verbose`, `-VeryVerbose`, `-Timestamps`, `-WarningsAsErrors` (on by default for this tool)
and `-FailIfGeneratedCodeChanges`, and writes its log under `Engine/Programs/UnrealHeaderTool/Saved/Logs`.
Look for the `RunUBT` script under `Engine/Build/BatchFiles/` first. If the engine in use has none,
run the normal build instead: it runs the header tool before anything else.

## 4. Project files

The build itself never reads IDE files: they are for editing. Regenerate them after adding or
removing a source file, a module or a plugin, or after deleting `Intermediate`:

| Host | How |
|---|---|
| Windows | right-click the `.uproject` > Generate Visual Studio project files (gives `CourierRun.sln`), or `GenerateProjectFiles.bat` at the engine root (`-Game`, `-CurrentPlatform`, `-NoIntelliSense`, `-OnlyPublic`, `-NoShippingConfigs`, `-Platforms=A+B`) |
| Mac | right-click the `.uproject` > Generate Xcode Files (gives `CourierRun.xcodeproj`) |
| Linux | `GenerateProjectFiles.sh -vscode -project=<path to .uproject>` |

`Intermediate` and `Saved` may be deleted and are rebuilt. Deleting `Intermediate` is the reset for
stale generated code, at the cost of a full rebuild.

## 5. BuildConfiguration.xml

User and project build settings live in `BuildConfiguration.xml`, read from these folders:

| Host | Folders |
|---|---|
| Windows | `Engine/Saved/UnrealBuildTool/`, `<USER>/AppData/Roaming/Unreal Engine/UnrealBuildTool/`, `My Documents/Unreal Engine/UnrealBuildTool/`, `<PROJECT>/Saved/UnrealBuildTool/` |
| Mac | `~/.config/Unreal Engine/UnrealBuildTool/`, `<PROJECT>/Saved/UnrealBuildTool/` |
| Linux | `~/.config/Unreal Engine/UnrealBuildTool/`, `~/Documents/Unreal Engine/UnrealBuildTool/`, `<PROJECT>/Saved/UnrealBuildTool/` |

Settings in the `BuildConfiguration` section: `bUseUnityBuild`, `bUseAdaptiveUnityBuild`,
`MaxParallelActions`, `bUseUBTMakefiles`, `bAllowXGE`, `bAllowUBAExecutor`, `bAllowFASTBuild`,
`bAllowSNDBS`. `ProcessorCountMultiplier` is in the `ParallelExecutor` section. Build tool flags on
that page: `-NoDebugInfo`, `-NoShippingConfigs`, `-NoDebugConfigs`.

To prove each file includes what it uses, build once with `bUseUnityBuild` off and precompiled headers
off. Unity builds hide a missing include behind a neighbour's.

## 6. Rules for an agent

1. Build one target at a time per project: each build writes the project's `Intermediate`.
2. Before a command-line build of the editor target, close the editor running this project. Its
   loaded module binaries are the ones the build replaces. With the editor open, use Live Coding
   instead (`reference/live-coding.md`).
3. Keep the whole log (`--log-out`) and read the first error, not the last line
   (`reference/reading-errors.md`).
4. Exit 0 with an error line in the log is a failure. `build_run.py` judges both.
