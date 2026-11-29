# The project on disk: descriptor, folders, and what is regenerated

## 1. The tree

```
CourierRun/
  CourierRun.uproject        the project descriptor (JSON)
  Config/                    Default<Category>.ini, <Platform>/<Platform><Category>.ini
  Content/                   the assets; content paths start /Game/ (/Game/CourierRun/Props/SM_Parcel)
    Python/                  editor Python on sys.path; init_unreal.py here runs at editor start
  Source/
    CourierRun/              a module: CourierRun.Build.cs, Public/ (headers other modules include),
                             Private/ (other headers and every .cpp)
    CourierRunEditor/        an editor module, same shape
  Plugins/
    ParcelTools/             ParcelTools.uplugin, Source/ParcelTools/ (a project plugin)
  Binaries/ Intermediate/ Saved/ DerivedDataCache/    written by the engine and the build
```

The target files (`CourierRun.Target.cs`, `CourierRunEditor.Target.cs`) are found by
`scripts/project_probe.py` wherever they sit and listed with their class and `TargetType`;
`unreal-modules-build` writes them. `Public/` and `Private/` say who may include a header, not
C++ access.

## 2. What may be deleted

| Folder | Holds | May be deleted |
|---|---|---|
| `Intermediate/` | intermediate build files, the IDE project files among them | yes: rebuilt; regenerate the project files afterwards (`unreal-compile-loop`) |
| `Saved/` | autosaves, the editor's saved `.ini` files, `Logs/`, `Crashes/` | yes: rebuilt, and the logs and crash folders of earlier runs go with it |
| `Binaries/`, `DerivedDataCache/` | what the build and the engine write | not on the documented list: leave them to the build |
| `Source/`, `Content/`, `Config/`, `Plugins/`, the `.uproject` | the project | never |

`Saved/Config/<Platform>Editor/EditorPerProjectUserSettings.ini` holds the editor's per-project
settings, the editor MCP's among them (`unreal-mcp`): delete `Saved/` and they reset.

## 3. The descriptor's keys

| Key | Holds |
|---|---|
| `FileVersion` | the descriptor format: 3 |
| `EngineAssociation` | the engine (`reference/engine-discovery.md` §1) |
| `Category`, `Description` | text |
| `Modules` | one entry per module: `Name`, `Type`, `LoadingPhase` |
| `Plugins` | one entry per plugin reference: `Name`, `Enabled` |
| `TargetPlatforms` | the platforms the project targets |

`FProjectDescriptor` also holds `PreBuildSteps`, `PostBuildSteps`, `bIsEnterpriseProject`,
`bDisableEnginePluginsByDefault`, and a plugin reference (`FPluginReferenceDescriptor`) holds
`bOptional`, `PlatformAllowList`, `PlatformDenyList`, `TargetAllowList`, `TargetDenyList` and
more. The JSON drops the `b` of a bool in the one documented case (`bEnabled` is written
`Enabled`); before writing any other of these keys, copy its spelling from a descriptor the
editor wrote.

Module `Type` values (`EHostType`): `Runtime`, `RuntimeNoCommandlet`, `RuntimeAndProgram`,
`CookedOnly`, `UncookedOnly`, `Developer` (deprecated), `DeveloperTool`, `Editor`,
`EditorNoCommandlet`, `EditorAndProgram`, `Program`, `ServerOnly`, `ClientOnly`,
`ClientOnlyNoCommandlet`. `LoadingPhase` values (`ELoadingPhase`): `EarliestPossible`,
`PostConfigInit`, `PostSplashScreen`, `PreEarlyLoadingScreen`, `PreLoadingScreen`, `PreDefault`,
`Default`, `PostDefault`, `PostEngineInit`, `None`. Which to choose, and the module entries'
platform and target lists: `unreal-modules-build`.

`templates/CourierRun.uproject` is a starting descriptor: the two modules and the project plugin
`unreal-modules-build` ships, and `{{ENGINE_ASSOCIATION}}` to fill. Drop an entry whose files you
do not add: a module entry without its `Build.cs`, or an enabled plugin the project does not
hold, is a broken project.

## 4. Plugins

- A plugin lives in `Engine/Plugins/<Plugin>/` or `<Project>/Plugins/<Plugin>/`, described by its
  `<Plugin>.uplugin` (`FileVersion` is its one required key).
- A project module that uses a plugin's module needs both: the plugin enabled in the `.uproject`
  and the module listed in its `Build.cs`.
- The probe lists the project's own plugins with their modules, and with `--engine` warns about an
  enabled plugin it finds in neither `Plugins/` folder.

## 5. Reading a project without the editor

```bash
python3 scripts/project_probe.py CourierRun --json probe.json
```

The fingerprint (`probe.json`) holds the descriptor's fields, each module with its `Build.cs`
and whether `Public/` and `Private/` exist, the targets, the enabled and disabled plugins, the
project plugins, every `Build.cs` dependency list, the config files, which generated folders
exist, the `.py` files under `Content/Python`, the test sources, and the MCP findings. Read it
instead of opening files one by one, and quote it when saying what the project is.
