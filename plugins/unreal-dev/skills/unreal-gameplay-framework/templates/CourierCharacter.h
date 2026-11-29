#pragma once

#include "GameFramework/Character.h"
#include "CourierCharacter.generated.h"

class AController;
class UInputComponent;

/**
 * The courier's body: movement, capsule and mesh from ACharacter. State that
 * must outlive a fall belongs on ACourierPlayerState, not here.
 */
UCLASS()
class COURIERRUN_API ACourierCharacter : public ACharacter
{
	GENERATED_BODY()

public:
	/** Movement from any source (input, an AI, a test), relative to the courier's facing. */
	UFUNCTION(BlueprintCallable, Category = "Courier")
	void MoveOnRoute(float Forward, float Right);

	/** Turns the controller's view (local player controllers only). */
	UFUNCTION(BlueprintCallable, Category = "Courier")
	void LookAround(float Yaw, float Pitch);

protected:
	/** Server (and standalone) only: a controller has just possessed this pawn. */
	virtual void PossessedBy(AController* NewController) override;

	/** Clients: this pawn's player state has arrived by replication. */
	virtual void OnRep_PlayerState() override;

	/** Called by the possessing player controller; input bindings go here. */
	virtual void SetupPlayerInputComponent(UInputComponent* PlayerInputComponent) override;
};
