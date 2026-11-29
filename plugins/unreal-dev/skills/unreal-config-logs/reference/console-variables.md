# Console variables: declare, read, set, and which setting wins

## 1. Declare one in C++

`templates/CourierRunLog.cpp` declares `CourierRun.ShowRoute`:

```cpp
#include "HAL/IConsoleManager.h"

static TAutoConsoleVariable<int32> CVarCourierRunShowRoute(
	TEXT("CourierRun.ShowRoute"),
	0,
	TEXT("Draw the courier's route over the rooftops: 0 off, 1 on."),
	ECVF_Cheat);
```

- The arguments are the name, the default, the help text and the flags; pass all four (the API
  page lists the flags argument without a default). Flags named on the page: `ECVF_Scalability`,
  `ECVF_RenderThreadSafe`, `ECVF_Cheat`; pick from the page's list for the variable's use.
- Name it with a dotted prefix of the project's own (`CourierRun.`), the way the engine's own use
  `r.` and `FX.`; keep it short, positive (`ShowRoute`, not `HideRouteDisable`), consistently cased.
- `FAutoConsoleVariableRef` binds an existing C++ variable instead; the page discourages it.
- `IConsoleManager::Get().RegisterConsoleVariable(...)` registers one at run time, with the same
  arguments.

## 2. Read it

| Where | How |
|---|---|
| the file that declares it | `CVarCourierRunShowRoute.GetValueOnGameThread()` |
| another `.cpp` | `extern TAutoConsoleVariable<int32> CVarCourierRunShowRoute;` (drop `static` in the declaring file first), or find it by name |
| by name, anywhere | `IConsoleManager::Get().FindConsoleVariable(TEXT("CourierRun.ShowRoute"))`, then `GetInt()` (or `GetFloat()`, `GetString()`); look it up once and keep the pointer |
| the render thread | `GetValueOnRenderThread()`, with `ECVF_RenderThreadSafe` on the variable |

The `Get...()` getters are slower than the typed `GetValueOnGameThread()`; use them where the
type is not known.

## 3. Set it

| Where | Form |
|---|---|
| the console | `CourierRun.ShowRoute 1`; `CourierRun.ShowRoute` prints it; `CourierRun.ShowRoute ?` prints its help |
| the command line | `-ExecCmds="CourierRun.ShowRoute 1"`; several: `-ExecCmds="CourierRun.ShowRoute 1,r.BloomQuality 4"` (comma-separated, **no `=`**) |
| the project's ini | `[ConsoleVariables]` in `Config/DefaultEngine.ini`: `CourierRun.ShowRoute=1` (`templates/DefaultEngine.fragment.ini`) |
| the engine's base ini | `[SystemSettings]`, `[SystemSettingsEditor]` |
| one developer's machine | `Engine/Config/ConsoleVariables.ini`, `[Startup]`: for local use only, never shipped settings |
| device profiles | `-DPCVars=` on the command line |
| rendering settings | `[/Script/Engine.RendererSettings]` (`r.`), streaming `[/Script/Engine.StreamingSettings]` (`s.`), garbage collection `[/Script/Engine.GarbageCollectionSettings]` (`gc.`), the cooker `[/Script/UnrealEd.CookerSettings]` (`cook.`) |

`DumpConsoleCommands` in the console lists the commands and variables of the running engine.

## 4. Which setting wins

Each way of setting a variable has a priority, and a lower one does not replace a value a higher
one set. From lowest to highest:

`ECVF_SetByConstructor` < `ECVF_SetByScalability` < `ECVF_SetByGameSetting` <
`ECVF_SetByProjectSetting` < `ECVF_SetByDeviceProfile` < `ECVF_SetBySystemSettingsIni` <
`ECVF_SetByConsoleVariablesIni` < `ECVF_SetByCommandline` < `ECVF_SetByCode` < `ECVF_SetByConsole`

So a value typed in the console beats the command line, which beats the ini files, which beat
the declared default.

## Symptom → cause → fix

| Symptom | Cause | Fix |
|---|---|---|
| `-ExecCmds="CourierRun.ShowRoute=1"` does nothing | the ini form on the command line | `-ExecCmds="CourierRun.ShowRoute 1"` |
| The ini value never shows | a higher-priority source set it (the command line, the console, a device profile) | §4; check what the run passes |
| Another file cannot see `CVarCourierRunShowRoute` | declared `static` | `FindConsoleVariable` by name, or drop `static` and declare it `extern` |
| A setting works on one machine only | `ConsoleVariables.ini` `[Startup]` on that machine | move it to `[ConsoleVariables]` in `DefaultEngine.ini` |
| The variable is unknown in the console | the module that declares it is not loaded, or the name differs | `CourierRun.ShowRoute ?`; `DumpConsoleCommands` |
