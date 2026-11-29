#pragma once

#include "Subsystems/WorldSubsystem.h"
#include "RouteSubsystem.generated.h"

class AActor;

/**
 * Per-world route bookkeeping: the drop points of the map that is loaded.
 * There is one instance per world on every machine. It is not an actor, so it
 * never replicates, and a new world (a map change) starts with a new instance.
 * Access: GetWorld()->GetSubsystem<URouteSubsystem>().
 */
UCLASS()
class COURIERRUN_API URouteSubsystem : public UWorldSubsystem
{
	GENERATED_BODY()

public:
	virtual void Initialize(FSubsystemCollectionBase& Collection) override;
	virtual void Deinitialize() override;

	/** Drop points register in their BeginPlay and leave in their EndPlay. */
	void RegisterDropPoint(AActor* DropPoint);
	void UnregisterDropPoint(AActor* DropPoint);

	int32 NumDropPoints() const;

private:
	UPROPERTY()
	TArray<TObjectPtr<AActor>> DropPoints;
};
