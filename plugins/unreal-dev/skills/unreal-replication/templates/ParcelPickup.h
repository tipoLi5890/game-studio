#pragma once

#include "GameFramework/Actor.h"
#include "ParcelPickup.generated.h"

class UParcelComponent;

/**
 * A parcel waiting on a rooftop. Spawned and collected on the server; clients
 * see it change through replication. The mesh (SM_Parcel) and the overlap
 * shape live in a Blueprint child.
 */
UCLASS()
class COURIERRUN_API AParcelPickup : public AActor
{
	GENERATED_BODY()

public:
	AParcelPickup();

	/** Server only: hand the parcel to a courier. False when it was already collected. */
	bool TryCollect(UParcelComponent* Courier);

	virtual void GetLifetimeReplicatedProps(TArray<FLifetimeProperty>& OutLifetimeProps) const override;

protected:
	/** State: a client that joins later still sees the parcel as collected. */
	UPROPERTY(ReplicatedUsing = OnRep_Collected, BlueprintReadOnly, Category = "Courier")
	bool bCollected = false;

	UFUNCTION()
	void OnRep_Collected();

	/** Hide the mesh: every machine, the server included. */
	UFUNCTION(BlueprintImplementableEvent, Category = "Courier")
	void OnCollectedChanged();

	/** A one-off cosmetic burst for the clients that see the pickup now. Unreliable: losing it is harmless. */
	UFUNCTION(NetMulticast, Unreliable)
	void MulticastCollectedBurst();
};
