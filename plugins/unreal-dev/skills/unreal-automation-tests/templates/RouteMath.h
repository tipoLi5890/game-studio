// RouteMath.h, in the CourierRun module's Public folder: route arithmetic for the rooftop run.
// Plain functions on plain data, no UObject, so a test needs no world and no map.
#pragma once

#include "Containers/Array.h"
#include "Math/Vector.h"

struct COURIERRUN_API FRouteMath
{
	/** The sum of the straight legs between consecutive waypoints, in engine units; 0 for fewer than two. */
	static double RouteLength(const TArray<FVector>& Waypoints);
};
