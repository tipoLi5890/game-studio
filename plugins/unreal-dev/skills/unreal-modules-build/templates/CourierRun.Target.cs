// CourierRun.Target.cs: the Game target. Merge into the target file the engine generated for the
// project rather than replace it, and keep that file's DefaultBuildSettings and IncludeOrderVersion
// lines: their values belong to the engine in use.
using UnrealBuildTool;
using System.Collections.Generic;

public class CourierRunTarget : TargetRules
{
	public CourierRunTarget(TargetInfo Target) : base(Target)
	{
		Type = TargetType.Game;

		// Runtime modules only: an editor module never goes into a Game target.
		ExtraModuleNames.Add("CourierRun");
	}
}
