# Module entries in `.uproject` and `.uplugin`

A module builds when a target or another module needs it. It loads only when a descriptor lists it:
the project's `.uproject` for modules under `Source/`, or a plugin's `.uplugin` for its own. This file
covers the `Modules` and `Plugins` keys. Reading the rest of a descriptor is `unreal-project`'s job
(`unreal-project` → `reference/project-layout.md`).

```json
"Modules": [
	{ "Name": "CourierRun", "Type": "Runtime", "LoadingPhase": "Default" },
	{ "Name": "CourierRunEditor", "Type": "Editor", "LoadingPhase": "Default" }
],
"Plugins": [
	{ "Name": "ParcelTools", "Enabled": true }
]
```

## 1. A module entry

| Key | Required | Values |
|---|---|---|
| `Name` | yes | the module's folder and Build.cs name |
| `Type` | yes | `Runtime` (game code), `Editor` (editor only), `RuntimeNoCommandlet`, `EditorNoCommandlet`, `RuntimeAndProgram`, `EditorAndProgram`, `CookedOnly`, `UncookedOnly`, `DeveloperTool`, `Developer` (deprecated), `Program`, `ServerOnly`, `ClientOnly`, `ClientOnlyNoCommandlet` |
| `LoadingPhase` | no | `Default`, or earlier: `EarliestPossible`, `PostConfigInit`, `PostSplashScreen`, `PreEarlyLoadingScreen`, `PreLoadingScreen`, `PreDefault`; or later: `PostDefault`, `PostEngineInit`; `None` |
| `PlatformAllowList`, `PlatformDenyList`, `TargetAllowList`, `TargetDenyList`, `TargetConfigurationAllowList`, `TargetConfigurationDenyList`, `ProgramAllowList`, `ProgramDenyList`, `GameTargetAllowList`, `GameTargetDenyList`, `PlatformArchitectureAllowList`, `PlatformArchitectureDenyList` | no | where and for which targets the module builds |
| `AdditionalDependencies` | no | discouraged: declare dependencies in Build.cs |

- The modules overview page still shows the older `Includelist...` and `Excludelist...` spellings.
  The API reference uses the AllowList and DenyList names above. `module_graph.py check` warns on the
  older ones.
- `PreDefault` loads a plugin module earlier. Use it when the editor cannot find that module's
  classes at start-up, because something loads before them.
- A project with game modules needs one primary game module: its `.cpp` carries
  `IMPLEMENT_PRIMARY_GAME_MODULE`, written by the engine when it created the project. Keep that line
  as generated. Other game modules use `IMPLEMENT_GAME_MODULE` or `IMPLEMENT_MODULE`. Any other module
  has `IMPLEMENT_MODULE(FDefaultModuleImpl, <Module>);` in one `.cpp`, after all includes, with
  `#include "Modules/ModuleManager.h"` (`templates/CourierRunEditorModule.cpp`). `FDefaultModuleImpl`
  does nothing at start-up or shut-down. A module that needs start-up code implements
  `IModuleInterface` itself and overrides `StartupModule` and `ShutdownModule`.

## 2. A project plugin

```
Plugins/ParcelTools/
  ParcelTools.uplugin                       templates/ParcelTools.uplugin
  Source/ParcelTools/ParcelTools.Build.cs   templates/ParcelTools.Build.cs
  Source/ParcelTools/Private/ParcelToolsModule.cpp
```

`.uplugin` keys: `FileVersion` (the only required one), `Version`, `VersionName`, `FriendlyName`,
`Description`, `Category`, `CreatedBy`, `CreatedByURL`, `DocsURL`, `MarketplaceURL`, `SupportURL`,
`EnabledByDefault`, `CanContainContent`, `IsBetaVersion`, `Installed`, `Modules`. A project module
depends on a plugin's module in two places: the plugin is enabled in the `.uproject`
(`{ "Name": "ParcelTools", "Enabled": true }`), and the module is listed in the project module's
Build.cs. `module_graph.py check` warns when the first is missing.

## 3. An engine plugin

Engine plugins live under the engine's `Engine/Plugins/`. Enhanced Input and the Gameplay Ability
System are two. Using one takes three things:

1. Its `.uproject` `Plugins` entry: `{ "Name": "<Plugin>", "Enabled": true }`. The name is the
   plugin's `.uplugin` file name: find it under the engine's `Engine/Plugins/`, never guess it.
2. Its module in the Build.cs of the module that uses it. The module is the folder above `Public/` in
   the header path the API page shows (`EnhancedInput`, `GameplayAbilities`).
3. Project files regenerated, then a build (`unreal-compile-loop`).

A plugin reference (`FPluginReferenceDescriptor`) also has optional, description, allow and deny
list and supported-platform members. In JSON a bool member drops its `b` (`bEnabled` is written
`Enabled`); copy any other key's spelling from a descriptor the editor wrote.

## 4. From symptom to cause

| Symptom | Cause | Fix |
|---|---|---|
| The editor says a module is missing or cannot be loaded at start-up | a descriptor names a module with no Build.cs, a misspelt `Name`, or a module never built for the editor target | `module_graph.py check`; build the editor target |
| A class from a plugin module is missing in the editor's class lists | the plugin is not enabled, or its module loads too late | enable it; try `"LoadingPhase": "PreDefault"` |
| A module's code builds but nothing in it runs | the module is in no descriptor, so it never loads on its own | add its entry |
| A packaged game fails on an editor module | an `Editor`-type module in a Game target, or a runtime module listing one | `module_graph.py check`'s `editor-only` rule |
