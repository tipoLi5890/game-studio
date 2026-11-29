# `<Name>.Target.cs`: what one build produces

A target file declares `class <Name>Target : TargetRules`. It sits under the project's root directory,
beside the target files the engine generated. One file is one target: what goes into a single
executable or editor build.

```csharp
using UnrealBuildTool;
using System.Collections.Generic;

public class CourierRunEditorTarget : TargetRules
{
	public CourierRunEditorTarget(TargetInfo Target) : base(Target)
	{
		Type = TargetType.Editor;
		ExtraModuleNames.AddRange(new string[] { "CourierRun", "CourierRunEditor" });
		// keep the DefaultBuildSettings and IncludeOrderVersion lines the engine generated here
	}
}
```

## 1. Types and the files they need

| `Type` | Builds | File | Run it |
|---|---|---|---|
| `TargetType.Editor` | the editor with the project's modules | `<Project>Editor.Target.cs` | the editor on the `.uproject` |
| `TargetType.Game` | a standalone game, client and server in one | `<Project>.Target.cs` | needs cooked content (`unreal-packaging`) |
| `TargetType.Client` | a game without server code | `<Project>Client.Target.cs` | |
| `TargetType.Server` | a dedicated server | `<Project>Server.Target.cs` | |
| `TargetType.Program` | a standalone tool | | |

`ExtraModuleNames` lists the modules compiled into the target. Runtime modules go in every target.
An editor module goes only in the editor target: `module_graph.py check` fails a Game, Client or
Server target that lists one.

## 2. Settings to keep, not write

`DefaultBuildSettings` (of type `BuildSettingsVersion`) keeps an older engine's default build settings
for compatibility. `IncludeOrderVersion` (of type `EngineIncludeOrderVersion`) fixes the include order
the code was written against. `ModuleRules.IncludeOrderVersion` overrides it per module, and
`-ForceIncludeOrder` on the command line overrides both. The engine's project template writes both
lines into new target files, with values for the engine in use. So:

- Merge the templates of this skill into the generated target files. Do not overwrite them.
- After an engine upgrade, update both lines to what a new project of that engine generates. Setting
  the latest values outright can break the build during an upgrade.

## 3. The shared build environment

A target can share its build environment with the engine's own build. A target file that changes a
setting of that shared environment (the target reference's example is an editor target that changes
definitions) violates it, and the build tool reports the violation. In order of preference:

1. Remove the change, or move it into a module's Build.cs (`PublicDefinitions`, `PrivateDefinitions`),
   where it does not touch the target's environment.
2. Only if the change must stay in the target: a build environment of its own through
   `BuildEnvironment` (`TargetBuildEnvironment`), or `bOverrideBuildEnvironment = true`, which ignores
   the violation.

## 4. Other properties

| Property | Effect |
|---|---|
| `LinkType` (`TargetLinkType.Monolithic`, `TargetLinkType.Modular`) | one executable, or a DLL per module |
| `bUseUnityBuild` | merge source files into larger units to build faster |
| `bWithLiveCoding` | Live Coding support in this target (`unreal-compile-loop` → `reference/live-coding.md`) |
| `bBuildDeveloperTools` | compile the developer tools |
| `bCompileAgainstEditor` (preferred over `bBuildEditor`), `bBuildWithEditorOnlyData` | the editor parts of a build; Build.cs files read them through `Target` |
| `bWithServerCode` | include server code |
| `GlobalDefinitions`, `ProjectDefinitions` | macros for the whole target, or for the project's modules |
| `LaunchModuleName` | the launch module: in a modular build, the one compiled into the executable |
| `bCompileAgainstEngine` | off only for programs that link `Core` alone |
| `Name`, `Platform` (`UnrealTargetPlatform`), `Configuration` (`UnrealTargetConfiguration`), `ProjectFile`, `bIsEngineInstalled` | read in Build.cs files through `Target` |

Iris support is switched on here too (`unreal-replication` → `reference/iris.md`).
