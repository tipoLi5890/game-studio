#pragma once

#include "GameFramework/PlayerState.h"
#include "CourierPlayerState.generated.h"

/**
 * One courier's public record. It outlives the pawn (a fall from a rooftop
 * spawns a new pawn, not a new player state), replicates to every client and
 * is copied into the next player state on seamless travel.
 */
UCLASS()
class COURIERRUN_API ACourierPlayerState : public APlayerState
{
	GENERATED_BODY()

public:
	UPROPERTY(ReplicatedUsing = OnRep_ParcelsDelivered, BlueprintReadOnly, Category = "Courier")
	int32 ParcelsDelivered = 0;

	/** Server only. */
	void AddDeliveries(int32 Count);

	/** Seamless travel: carry what should persist into the new player state. */
	virtual void SeamlessTravelTo(APlayerState* NewPlayerState) override;

	virtual void GetLifetimeReplicatedProps(TArray<FLifetimeProperty>& OutLifetimeProps) const override;

protected:
	/** Copies the members an inactive player state keeps (a courier who drops and rejoins). */
	virtual void CopyProperties(APlayerState* PlayerState) override;

	UFUNCTION()
	void OnRep_ParcelsDelivered();

	/** Runs on every machine when the count changes, the server included. */
	UFUNCTION(BlueprintImplementableEvent, Category = "Courier")
	void OnParcelsDeliveredChanged();
};
