// RouteMath.cpp, in the CourierRun module's Private folder.
#include "RouteMath.h"

double FRouteMath::RouteLength(const TArray<FVector>& Waypoints)
{
	double Length = 0.0;
	for (int32 Index = 1; Index < Waypoints.Num(); ++Index)
	{
		Length += (Waypoints[Index] - Waypoints[Index - 1]).Size();
	}
	return Length;
}
