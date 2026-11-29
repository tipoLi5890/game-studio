// Copy to Source/CourierRun/CourierRun.Build.cs: the rules of the primary game module.
// The class name is the module name and the file name.
using UnrealBuildTool;

public class CourierRun : ModuleRules
{
	public CourierRun(ReadOnlyTargetRules Target) : base(Target)
	{
		// Include what you use: each file includes the headers it needs.
		PCHUsage = PCHUsageMode.UseExplicitOrSharedPCHs;

		// Modules whose types appear in this module's Public headers.
		PublicDependencyModuleNames.AddRange(new string[] { "Core", "CoreUObject", "Engine", "InputCore" });

		// Modules used only by .cpp files and Private headers. Prefer this list.
		PrivateDependencyModuleNames.AddRange(new string[] { });
	}
}
