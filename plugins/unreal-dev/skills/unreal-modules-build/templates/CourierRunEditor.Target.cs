// CourierRunEditor.Target.cs, beside CourierRun.Target.cs: the Editor target. Merge into the
// generated file and keep its DefaultBuildSettings and IncludeOrderVersion lines, as for the Game target.
using UnrealBuildTool;
using System.Collections.Generic;

public class CourierRunEditorTarget : TargetRules
{
	public CourierRunEditorTarget(TargetInfo Target) : base(Target)
	{
		Type = TargetType.Editor;

		ExtraModuleNames.AddRange(new string[] { "CourierRun", "CourierRunEditor" });
	}
}
