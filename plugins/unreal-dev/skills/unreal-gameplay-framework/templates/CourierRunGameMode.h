#pragma once

#include "GameFramework/GameModeBase.h"
#include "CourierRunGameMode.generated.h"

class APawn;

/**
 * The route's rules. A game mode exists on the server only and is never
 * replicated, so every number a client must see is written into
 * ACourierRunGameState (the whole route) or ACourierPlayerState (one courier).
 */
UCLASS()
class COURIERRUN_API ACourierRunGameMode : public AGameModeBase
{
	GENERATED_BODY()

public:
	ACourierRunGameMode();

	virtual void StartPlay() override;

	/** Server only: the courier controlling CourierPawn handed Count parcels in at the depot. */
	void RecordDelivery(APawn* CourierPawn, int32 Count);

protected:
	/** Parcels waiting at the depot when the route opens. */
	UPROPERTY(EditDefaultsOnly, Category = "Courier", meta = (ClampMin = "1"))
	int32 ParcelsPerRoute = 12;
};
