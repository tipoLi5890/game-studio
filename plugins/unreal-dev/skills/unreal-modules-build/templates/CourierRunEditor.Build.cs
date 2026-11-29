// Copy to Source/CourierRunEditor/CourierRunEditor.Build.cs: an editor-only module. List it in the
// .uproject with "Type": "Editor" and only in the editor target's ExtraModuleNames.
using UnrealBuildTool;

public class CourierRunEditor : ModuleRules
{
	public CourierRunEditor(ReadOnlyTargetRules Target) : base(Target)
	{
		PCHUsage = PCHUsageMode.UseExplicitOrSharedPCHs;

		// Modules whose types appear in this module's Public headers (a commandlet's UCommandlet base).
		PublicDependencyModuleNames.AddRange(new string[] { "Core", "CoreUObject", "Engine" });

		// AssetRegistry for asset queries in .cpp files. UnrealEd is an editor module: only an
		// editor-type module may list it unconditionally.
		PrivateDependencyModuleNames.AddRange(new string[] { "AssetRegistry", "UnrealEd", "CourierRun" });
	}
}
