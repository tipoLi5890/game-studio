#include "ParcelComponent.h"

#include "GameFramework/Pawn.h"
#include "GameFramework/PlayerState.h"
#include "Net/UnrealNetwork.h"
#include "Templates/Casts.h"

UParcelComponent::UParcelComponent()
{
	// The owning actor must replicate too (a character does).
	SetIsReplicatedByDefault(true);
}

void UParcelComponent::AddParcel()
{
	if (GetOwnerRole() != ROLE_Authority)
	{
		return;
	}
	SetCarriedParcels(CarriedParcels + 1);
}

bool UParcelComponent::ServerDeliverParcel_Validate(int32 Count)
{
	// Only impossible input fails validation: returning false disconnects the caller.
	return Count > 0;
}

void UParcelComponent::ServerDeliverParcel_Implementation(int32 Count)
{
	// Runs on the server. Trust nothing the client could not know: deliver at most what it carries.
	const int32 Delivered = Count < CarriedParcels ? Count : CarriedParcels;
	if (Delivered <= 0)
	{
		return;
	}
	SetCarriedParcels(CarriedParcels - Delivered);

	// Credit the courier's player state: every client sees it, and it outlives the pawn.
	if (APawn* Courier = Cast<APawn>(GetOwner()))
	{
		if (APlayerState* Record = Courier->GetPlayerState())
		{
			Record->SetScore(Record->GetScore() + Delivered);
		}
	}
}

void UParcelComponent::SetCarriedParcels(int32 NewCount)
{
	const int32 OldCount = CarriedParcels;
	CarriedParcels = NewCount;

	// A repnotify runs on clients only; the server reacts here itself.
	OnCarriedParcelsChanged(OldCount, NewCount);
}

void UParcelComponent::OnRep_CarriedParcels(int32 OldCarriedParcels)
{
	OnCarriedParcelsChanged(OldCarriedParcels, CarriedParcels);
}

void UParcelComponent::GetLifetimeReplicatedProps(TArray<FLifetimeProperty>& OutLifetimeProps) const
{
	Super::GetLifetimeReplicatedProps(OutLifetimeProps);

	DOREPLIFETIME(UParcelComponent, CarriedParcels);
}
