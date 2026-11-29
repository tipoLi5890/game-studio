# Commandlets: C++ that runs in the editor binary with no window

A commandlet is a `UCommandlet` subclass whose `Main` the editor binary runs instead of opening
the editor. It runs in a raw environment: no game or client code started, no level loaded, no
actors. The engine's own include the Python runner (`-run=pythonscript`) and the cooker
(`-run=cook`, `UCookCommandlet`; `unreal-packaging`).

## 1. Python or a commandlet

| Prefer | When |
|---|---|
| a Python script (`reference/headless-runs.md`) | the Python API covers the work: listing, creating, importing, saving assets |
| a C++ commandlet | the work needs C++ API that Python does not reach, or code the project already has in C++, or a project that does not enable the Python plugin |

## 2. Writing one

`templates/RouteAuditCommandlet.h` and `templates/RouteAuditCommandlet.cpp` go in the editor
module (`Source/CourierRunEditor/Public/` and `Private/`), whose `Build.cs` lists `Core`,
`CoreUObject`, `Engine` and `AssetRegistry` (`unreal-modules-build` writes it). The commandlet
audits a content folder: every asset under `-Root=` belongs in a subfolder.

```cpp
// RouteAuditCommandlet.h, without its comment
#pragma once

#include "Commandlets/Commandlet.h"

#include "RouteAuditCommandlet.generated.h"

UCLASS()
class COURIERRUNEDITOR_API URouteAuditCommandlet : public UCommandlet
{
	GENERATED_BODY()

public:
	URouteAuditCommandlet();

	virtual int32 Main(const FString& Params) override;
};
```

The pieces, from the `UCommandlet` reference:

| Member | Use |
|---|---|
| `virtual int32 Main(const FString& Params)` | the entry point; `Params` is the command line |
| `ParseCommandLine(*Params, Tokens, Switches)` | splits it into tokens and switches (switches start with `-` or `/`) |
| `ParseCommandLine(*Params, Tokens, Switches, ParamValues)` | also fills a `TMap<FString, FString>` with each `-Key=Value` |
| `HelpDescription`, `HelpUsage`, `HelpParamNames`, `HelpParamDescriptions`, `HelpWebLink` | what the commandlet says about itself; set them in the constructor |
| `LogToConsole`, `ShowErrorCount`, `ShowProgress` | the log on the console, the error and warning count on exit, progress on tick |
| `FastExit` | exit as soon as `Main` returns, skipping engine shutdown |
| `UseCommandletResultAsExitCode` | make `Main`'s result the exit code even when errors were logged |
| `IsServer`, `IsClient`, `IsEditor` | the context the commandlet loads objects for |

## 3. The traps of a raw environment

- **The asset registry may not know every asset yet.** In a commandlet, call
  `IAssetRegistry::GetChecked().SearchAllAssets(true)` (a synchronous search) before
  `GetAssetsByPath(...)`; `IsLoadingAssets()` is true while the registry still lacks some, and
  `WaitForCompletion()` waits for a scan; `ScanPathsSynchronous(...)` scans given paths now.
- **Pass every argument** where the API page shows no defaults:
  `GetAssetsByPath(RootPath, Assets, /*bRecursive*/ true, /*bIncludeOnlyOnDiskAssets*/ true)`.
- **No level, no actors.** A commandlet that needs a level loads it itself; for level work a
  Python script with `--full-editor` is simpler.
- **An Error line makes a commandlet fail**, and the editor reports collected errors and warnings:
  log findings the run survives as `Warning`, and give the result in the sentinel line.
- **`-NoShaderCompile`** turns shader compiling off for the run.

## 4. Running it

The engine's own commandlets run as `-run=<name>`: `-run=pythonscript`, `-run=cook`. The
`UCommandlet` reference says a commandlet name that is not found is tried again with `Commandlet`
appended. The pages this plugin cites do not spell out the run name of a project's own
commandlet: confirm the name your engine accepts for `URouteAuditCommandlet` before scripting it
(`unreal-project` → `reference/api-lookup.md`), then run it through `editor_run.py run` with
`--sentinel`, the run name and `-Root=` after the `--`.

The verdict comes from the log, not from the exit code: the template logs
`UNREAL_DEV_DONE route_audit assets=N loose=0` when the folder is clean and
`UNREAL_DEV_FAIL route_audit assets=N loose=M` otherwise, with a `route_audit:` warning line per
stray asset above it, so `editor_run.py` gives `PASS` or `FAIL` whatever `Main`'s return value
becomes. `UseCommandletResultAsExitCode` is the member that ties the process exit code to that
value.

## Symptom → cause → fix

| Symptom | Cause | Fix |
|---|---|---|
| `assets=0` for a folder that has assets | the registry had not finished discovering them | `SearchAllAssets(true)` first, as the template does |
| The run "fails" with only warnings expected | an Error line was logged somewhere | the first error in the log (`unreal-config-logs`) |
| Unresolved externals for `IAssetRegistry` | the editor module's `Build.cs` lacks `AssetRegistry` | add it (`unreal-modules-build`) |
| The commandlet is not found | the class is in a module that is not built or loaded, or the run name differs | build the editor target with the module; check the name |
