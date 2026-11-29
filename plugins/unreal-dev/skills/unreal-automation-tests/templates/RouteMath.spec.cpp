// RouteMath.spec.cpp, in the module's Private/Tests folder: the same rules as an Automation Spec.
// A spec file is named <Name>.spec.cpp, without "Test" in the name.
#include "Misc/AutomationTest.h"
#include "RouteMath.h"

BEGIN_DEFINE_SPEC(FRouteMathSpec, "CourierRun.RouteMath.Spec",
	EAutomationTestFlags::EditorContext | EAutomationTestFlags::ProductFilter)
	TArray<FVector> Route;
END_DEFINE_SPEC(FRouteMathSpec)

void FRouteMathSpec::Define()
{
	BeforeEach([this]()
	{
		Route = { FVector(0.0, 0.0, 0.0), FVector(0.0, 500.0, 0.0) };
	});

	Describe("RouteLength", [this]()
	{
		It("adds a single leg once", [this]()
		{
			TestNearlyEqual(TEXT("one leg of 500 units"), FRouteMath::RouteLength(Route), 500.0, 0.001);
		});

		It("gives zero for an empty route", [this]()
		{
			const TArray<FVector> Empty;
			TestNearlyEqual(TEXT("no waypoints"), FRouteMath::RouteLength(Empty), 0.0, 0.001);
		});

		It("grows when a waypoint is added", [this]()
		{
			Route.Add(FVector(0.0, 500.0, 200.0));
			TestTrue(TEXT("a third waypoint adds a leg"), FRouteMath::RouteLength(Route) > 500.0);
		});
	});
}
