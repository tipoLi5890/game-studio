// RouteMathTest.cpp, in the module's Private/Tests folder: a simple automation test.
// Run it with the filter CourierRun.RouteMath (it also matches the spec beside it).
#include "Misc/AutomationTest.h"
#include "RouteMath.h"

IMPLEMENT_SIMPLE_AUTOMATION_TEST(FRouteMathTest, "CourierRun.RouteMath.Length",
	EAutomationTestFlags::EditorContext | EAutomationTestFlags::EngineFilter)

bool FRouteMathTest::RunTest(const FString& Parameters)
{
	const TArray<FVector> Rooftops = {
		FVector(0.0, 0.0, 0.0),
		FVector(300.0, 0.0, 0.0),
		FVector(300.0, 400.0, 0.0)
	};
	const TArray<FVector> DepotOnly = { FVector(0.0, 0.0, 0.0) };

	// Each check logs its own error; the return value carries every check, so the verdict
	// never depends on one line.
	const bool bTwoLegs = TestNearlyEqual(TEXT("two legs of 300 and 400 units"),
		FRouteMath::RouteLength(Rooftops), 700.0, 0.001);
	const bool bOnePoint = TestNearlyEqual(TEXT("a route of one waypoint has no length"),
		FRouteMath::RouteLength(DepotOnly), 0.0, 0.001);
	return bTwoLegs && bOnePoint;
}
