# `<Module>.Build.cs`: a module's rules

A module is a folder, `Source/<Module>/` (or `Plugins/<Plugin>/Source/<Module>/`). It holds
`<Module>.Build.cs` at its root, `Public/` for the headers other modules include, and `Private/` for
the other headers and every `.cpp`. The rules file is C# that the build tool compiles before anything
else. A C# error there stops the whole build.

```csharp
using UnrealBuildTool;

public class CourierRun : ModuleRules                      // the class name is the module name
{
	public CourierRun(ReadOnlyTargetRules Target) : base(Target)
	{
		PCHUsage = PCHUsageMode.UseExplicitOrSharedPCHs;
		PublicDependencyModuleNames.AddRange(new string[] { "Core", "CoreUObject", "Engine", "InputCore" });
		PrivateDependencyModuleNames.AddRange(new string[] { "EnhancedInput" });

		if (Target.Type == TargetType.Editor)
		{
			PrivateDependencyModuleNames.Add("UnrealEd");      // only inside an editor guard
		}
	}
}
```

## 1. Public or private

| The other module's types appear in... | List it in |
|---|---|
| a header under this module's `Public/` (a base class, a member, a parameter) | `PublicDependencyModuleNames` |
| only `.cpp` files and `Private/` headers | `PrivateDependencyModuleNames` (the default choice: it keeps dependents' builds smaller) |
| headers only, without linking to it | `PublicIncludePathModuleNames` / `PrivateIncludePathModuleNames` |
| nothing at build time; the module is loaded while running | `DynamicallyLoadedModuleNames` |

A public dependency reaches every module that depends on this one. That is why a type in a `Public/`
header needs it, and why everything else should stay private. `PublicIncludePaths` is rarely needed:
the `Public/` folder is found without it.

## 2. Which module a header belongs to

The API reference names it. An API page's address carries the module after `API/Runtime/`,
`API/Editor/` or `API/Plugins/`, and the page gives the include path. Some of the names this
plugin's templates use:

| Include | Module | Note |
|---|---|---|
| `CoreTypes.h`, `UObject/NameTypes.h`, `Internationalization/Text.h`, `Modules/ModuleManager.h`, `Logging/LogMacros.h`, `HAL/IConsoleManager.h`, `Misc/AssertionMacros.h` | `Core` | |
| `UObject/Object.h`, `UObject/UObjectGlobals.h`, `UObject/SoftObjectPtr.h`, `UObject/SoftObjectPath.h`, `UObject/Class.h`, `AssetRegistry/AssetData.h` | `CoreUObject` | |
| `AssetRegistry/IAssetRegistry.h` | `AssetRegistry` | |
| `GameFramework/Actor.h`, `GameFramework/Pawn.h`, `GameFramework/Character.h`, `GameFramework/PlayerController.h`, `GameFramework/PlayerState.h`, `GameFramework/GameModeBase.h`, `GameFramework/GameStateBase.h`, `Engine/GameInstance.h`, `Engine/DataAsset.h`, `Engine/StaticMesh.h`, `Components/ActorComponent.h`, `Subsystems/WorldSubsystem.h`, `Animation/AnimInstance.h`, `Commandlets/Commandlet.h`, `Kismet/KismetSystemLibrary.h` | `Engine` | |
| `InputCoreTypes.h` | `InputCore` | |
| `InputAction.h`, `EnhancedInputComponent.h` | `EnhancedInput` | an engine plugin: enable it too |
| `AbilitySystemComponent.h`, `Abilities/GameplayAbility.h`, `AbilitySystemInterface.h` | `GameplayAbilities` | an engine plugin: enable it too |
| `GameplayTagContainer.h` | `GameplayTags` | |
| `Commandlets/ResavePackagesCommandlet.h` | `UnrealEd` | editor-only |

`scripts/module_graph.py` carries this table and fails on an include whose module the Build.cs does
not list. For a header outside it, the method above finds the module.

## 3. Editor modules in runtime code

`UnrealEd` and any project module of type `Editor` exist only in editor builds. A runtime module lists
one only inside a guard on the target: `Target.Type == TargetType.Editor` (or `Target.bBuildEditor`,
`Target.bCompileAgainstEditor`, `Target.bBuildWithEditorOnlyData`). The code that calls it must be
compiled out of non-editor builds too. Unguarded, the editor builds and the Game target or a package
fails. Better: move the editor code into an editor module (`CourierRunEditor`), which lists it freely.

## 4. Other settings

| Setting | Use |
|---|---|
| `PCHUsage = PCHUsageMode.UseExplicitOrSharedPCHs` | include-what-you-use on; `PCHUsageMode.UseSharedPCHs` turns it off |
| `PrivatePCHHeaderFile`, `SharedPCHHeaderFile` | an explicit private precompiled header (which disables the shared one), or a shared one this module provides |
| `bEnforceIWYU`, `IWYUSupport` | enforce the IWYU rules; let the IWYU tool edit the source |
| `bUseUnity` | override unity builds for this module (a non-unity build shows missing includes) |
| `PublicDefinitions`, `PrivateDefinitions` | preprocessor definitions |
| `PublicAdditionalLibraries`, `PublicSystemLibraries`, `PublicFrameworks` (Mac and iOS), `PublicDelayLoadDLLs`, `RuntimeDependencies` | third-party libraries and files staged with the build |
| `CircularlyReferencedDependentModules` | a legacy list that lets two modules depend on each other; avoid it in new code |
| `bRequiresImplementModule` | whether the module needs an implementation macro |
| `OptimizeCode`, `bUseRTTI`, `bEnableExceptions`, `bWarningsAsErrors`, `ShadowVariableWarningLevel`, `CppStandard` | compiler behaviour for this module only |
| `IncludeOrderVersion`, `DefaultBuildSettings` | per-module overrides of the target's settings (`reference/target-cs.md`) |

Read-only values for paths: `ModuleDirectory`, `PluginDirectory`, `EngineDirectory`, `IsPlugin`.

## 5. Two modules that need each other

`module_graph.py check` fails a cycle among project modules. Break it, do not list it as circular:

1. Find the types each side uses from the other.
2. Move the shared ones down into the module that needs nothing back (often the game module), or into
   a new small module both depend on.
3. Where one side only needs to call the other, keep the call behind an interface or a delegate
   declared in the lower module.
