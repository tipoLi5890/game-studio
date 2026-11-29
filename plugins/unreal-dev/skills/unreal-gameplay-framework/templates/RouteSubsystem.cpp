#include "RouteSubsystem.h"

#include "GameFramework/Actor.h"

void URouteSubsystem::Initialize(FSubsystemCollectionBase& Collection)
{
	Super::Initialize(Collection);
	DropPoints.Reset();
}

void URouteSubsystem::Deinitialize()
{
	DropPoints.Reset();
	Super::Deinitialize();
}

void URouteSubsystem::RegisterDropPoint(AActor* DropPoint)
{
	if (DropPoint)
	{
		DropPoints.AddUnique(DropPoint);
	}
}

void URouteSubsystem::UnregisterDropPoint(AActor* DropPoint)
{
	DropPoints.Remove(DropPoint);
}

int32 URouteSubsystem::NumDropPoints() const
{
	return DropPoints.Num();
}
