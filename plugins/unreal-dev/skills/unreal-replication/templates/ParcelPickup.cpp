#include "ParcelPickup.h"

#include "Net/UnrealNetwork.h"
#include "ParcelComponent.h"

AParcelPickup::AParcelPickup()
{
	bReplicates = true;
}

bool AParcelPickup::TryCollect(UParcelComponent* Courier)
{
	if (!HasAuthority() || bCollected || !Courier)
	{
		return false;
	}
	bCollected = true;
	Courier->AddParcel();

	OnCollectedChanged();       // the server's own reaction; clients run it from OnRep_Collected
	MulticastCollectedBurst();  // the server and every client the pickup is relevant to
	return true;
}

void AParcelPickup::OnRep_Collected()
{
	OnCollectedChanged();
}

void AParcelPickup::MulticastCollectedBurst_Implementation()
{
	// Spawn the burst effect here (cosmetic only: never change state in a multicast).
}

void AParcelPickup::GetLifetimeReplicatedProps(TArray<FLifetimeProperty>& OutLifetimeProps) const
{
	Super::GetLifetimeReplicatedProps(OutLifetimeProps);

	DOREPLIFETIME(AParcelPickup, bCollected);
}
