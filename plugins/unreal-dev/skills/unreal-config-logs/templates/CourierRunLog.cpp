#include "CourierRunLog.h"

#include "HAL/IConsoleManager.h"

DEFINE_LOG_CATEGORY(LogCourierRun);

// CourierRun.ShowRoute: 0 hides the route overlay, 1 draws it. Set it in the console
// ("CourierRun.ShowRoute 1"), in DefaultEngine.ini under [ConsoleVariables], or on the command
// line with -ExecCmds="CourierRun.ShowRoute 1". Code elsewhere reads it through
// IConsoleManager::Get().FindConsoleVariable(TEXT("CourierRun.ShowRoute")).
static TAutoConsoleVariable<int32> CVarCourierRunShowRoute(
	TEXT("CourierRun.ShowRoute"),
	0,
	TEXT("Draw the courier's route over the rooftops: 0 off, 1 on."),
	ECVF_Cheat);
