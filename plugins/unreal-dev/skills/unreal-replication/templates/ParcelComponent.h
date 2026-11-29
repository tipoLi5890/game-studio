#pragma once

#include "Components/ActorComponent.h"
#include "ParcelComponent.generated.h"

/**
 * The parcels a courier carries. It sits on the courier's character, so the
 * courier's connection owns it and its Server RPC is accepted from that client
 * only. The server changes CarriedParcels; every client receives it.
 */
UCLASS(ClassGroup = (Courier), meta = (BlueprintSpawnableComponent))
class COURIERRUN_API UParcelComponent : public UActorComponent
{
	GENERATED_BODY()

public:
	UParcelComponent();

	/** Parcels in the courier's bag. Written on the server only. */
	UPROPERTY(ReplicatedUsing = OnRep_CarriedParcels, BlueprintReadOnly, Category = "Courier")
	int32 CarriedParcels = 0;

	/** Server only: a pickup handed one parcel over. */
	void AddParcel();

	/** Client to server: hand Count parcels in at the depot. Reliable, because it changes the score. */
	UFUNCTION(Server, Reliable, WithValidation, BlueprintCallable, Category = "Courier")
	void ServerDeliverParcel(int32 Count);

	virtual void GetLifetimeReplicatedProps(TArray<FLifetimeProperty>& OutLifetimeProps) const override;

protected:
	UFUNCTION()
	void OnRep_CarriedParcels(int32 OldCarriedParcels);

	/** Runs on every machine when the count changes, the server included. */
	UFUNCTION(BlueprintImplementableEvent, Category = "Courier")
	void OnCarriedParcelsChanged(int32 OldCount, int32 NewCount);

private:
	void SetCarriedParcels(int32 NewCount);
};
