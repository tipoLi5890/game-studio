#pragma once

#include "GameFramework/PlayerController.h"
#include "CourierPlayerController.generated.h"

/**
 * One player's link to the game. It exists on the server and on that player's
 * own machine; other clients never have it, so nothing another player must
 * see lives here.
 */
UCLASS()
class COURIERRUN_API ACourierPlayerController : public APlayerController
{
	GENERATED_BODY()

protected:
	virtual void BeginPlay() override;

	/** Runs on the owning client after it possesses a pawn. */
	virtual void AcknowledgePossession(APawn* P) override;

	/** Local only: build the HUD and any menu input here (a Blueprint child implements it). */
	UFUNCTION(BlueprintImplementableEvent, Category = "Courier")
	void OnLocalPlayerReady();
};
