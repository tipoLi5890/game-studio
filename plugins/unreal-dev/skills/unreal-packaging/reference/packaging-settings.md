# Packaging settings: configuration, maps, crash reporter, containers

> Part of the `unreal-packaging` skill. The project settings a build reads, as Project Settings
> pages and as the ini lines they write. How the ini files stack:
> `unreal-config-logs` → `reference/ini-stack.md`.

## 1. Which configuration to package

| Configuration | For | Note |
|---|---|---|
| `Development` | daily builds, playtests | the editor's default |
| `Test` | performance passes near release | `Shipping` with some console commands, stats and profiling kept |
| `Shipping` | what players get | no console commands, no stats, no profiling |
| `DebugGame` | a crash in game code | game code unoptimised |
| `Debug` | a debugger session | a Debug build; run it with `-debug` |

Pass it as `-clientconfig=` on the command line (`reference/buildcookrun.md`); the editor's own
route reads Project Settings > Packaging > Build Configuration (`BuildConfiguration` in
`[/Script/UnrealEd.ProjectPackagingSettings]`, Development by default). Package `Shipping` in CI
at least once before a milestone: code that compiles only with console commands or stats
present fails there first.

## 2. Maps: which one starts, which ones are cooked

```ini
; DefaultGame.ini
[/Script/UnrealEd.ProjectPackagingSettings]
+MapsToCook=(FilePath="/Game/CourierRun/Maps/Rooftops")
```

- `GameDefaultMap` (Project Settings > Maps & Modes > Game Default Map, in
  `[/Script/EngineSettings.GameMapsSettings]`) is the map a packaged game opens first; set it in
  Project Settings, which writes the value in the form the engine reads; `EditorStartupMap`, `ServerDefaultMap`, `TransitionMap` and `GlobalDefaultGameMode`
  sit beside it. The settings class is `Config=Engine`, so the lines go in `DefaultEngine.ini`.
- `MapsToCook` lists every map the cook starts from (`reference/cooking.md` §2). A map the game
  opens by name that is in neither list is missing from the package.
- Set both through Project Settings once and commit the ini files it writes, or write the lines by
  hand and confirm them in Project Settings: a key in the wrong file or section is ignored without
  a word.

## 3. The crash reporter

```ini
; DefaultGame.ini
[/Script/UnrealEd.ProjectPackagingSettings]
IncludeCrashReporter=True
```

Project Settings > Packaging > Include Crash Reporter adds `CrashReportClient` to the package, so a
packaged game that crashes leaves a report a person can send. A packaged Windows game writes its
crash folders under `%LOCALAPPDATA%\<Project>\Saved\Crashes`; reading them is `unreal-config-logs`
→ `reference/crashes.md`. Where reports are sent, and whether a report goes out unattended, are
keys of `[CrashReportClient]` (`DataRouterUrl`, `bSendUnattendedBugReports`,
`bAgreeToCrashUpload`); set them deliberately, never by copying another project's values.

## 4. Containers and distribution

The packaging settings class (`UProjectPackagingSettings`, `Settings/ProjectPackagingSettings.h`,
`Config=Game`, `defaultconfig`) also holds:

| Key | Effect |
|---|---|
| `bUsePakFile` | the content packed into pak archives rather than left as loose files (`<Project>/Content/Paks` in the build) |
| `bUseIoStore` | `.utoc` / `.ucas` container files for the staged and packaged data instead of paks |
| `bGenerateChunks` | split the pak files into chunks |
| `bCompressed` | compressed cooked packages: a smaller build to deploy |
| `bShareMaterialShaderCode` | shader code stored once in files of its own instead of inside each material asset: a smaller package, possibly longer loads |
| `ForDistribution` | a distribution build, in the Shipping configuration |
| `IncludePrerequisites` | an installer for the packaged game's prerequisites |
| `FullRebuild` | a full rebuild on every package, not only what changed |
| `bRetainStagedDirectory` | on platforms whose packaging edits the I/O store containers in place, keep a copy made before the edit |

Change one at a time and package again: each changes the output's layout, and a size or load-time
comparison is only fair between builds that differ in one key.

## 5. Installed builds of the engine

A team that builds the engine from source can make an installed build for others with
BuildGraph:

```bash
RunUAT.bat BuildGraph -target="Make Installed Build Win64" \
    -script="Engine/Build/InstalledEngineBuild.xml" -clean -set:HostPlatformOnly=true -set:WithDDC=false
```

The result lands under `LocalBuilds/Engine/`. Which engine a project opens with is its
`.uproject`'s `EngineAssociation` (`unreal-project` → `reference/engine-discovery.md`).

## 6. From the symptom

| You see | Cause | Fix |
|---|---|---|
| The packaged game opens an empty level | no `GameDefaultMap`, or it names a map that was not cooked | §2, both lists |
| A packaged crash leaves no report | `IncludeCrashReporter` off | §3 |
| A setting in the ini has no effect | wrong file (`DefaultGame.ini` against `DefaultEngine.ini`) or section | the class's `Config=` decides the file; the section is `[/Script/<Module>.<Class>]` |
| `Shipping` fails to build, `Development` builds | code that needs console commands, stats or a development-only module | guard or move that code (`unreal-compile-loop` → `reference/reading-errors.md`) |
