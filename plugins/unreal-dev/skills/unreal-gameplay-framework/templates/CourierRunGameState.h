#pragma once

#include "GameFramework/GameStateBase.h"
#include "CourierRunGameState.generated.h"

/**
 * What every machine knows about the route. The server writes it (through the
 * game mode); it replicates to all clients.
 */
UCLASS()
class COURIERRUN_API ACourierRunGameState : public AGameStateBase
{
	GENERATED_BODY()

public:
	/** Parcels still waiting at the depot; the HUD of every courier shows it. */
	UPROPERTY(ReplicatedUsing = OnRep_ParcelsOnRoute, BlueprintReadOnly, Category = "Courier")
	int32 ParcelsOnRoute = 0;

	/** Server only. Never below zero. */
	void SetParcelsOnRoute(int32 NewCount);

	virtual void GetLifetimeReplicatedProps(TArray<FLifetimeProperty>& OutLifetimeProps) const override;

protected:
	UFUNCTION()
	void OnRep_ParcelsOnRoute();

	/** Runs on every machine when the count changes, the server included. */
	UFUNCTION(BlueprintImplementableEvent, Category = "Courier")
	void OnParcelsOnRouteChanged();
};
