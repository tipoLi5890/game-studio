// Copy to Plugins/ParcelTools/Source/ParcelTools/ParcelTools.Build.cs: the plugin's one module.
using UnrealBuildTool;

public class ParcelTools : ModuleRules
{
	public ParcelTools(ReadOnlyTargetRules Target) : base(Target)
	{
		PCHUsage = PCHUsageMode.UseExplicitOrSharedPCHs;

		PrivateDependencyModuleNames.AddRange(new string[] { "Core", "CoreUObject", "Engine" });
	}
}
