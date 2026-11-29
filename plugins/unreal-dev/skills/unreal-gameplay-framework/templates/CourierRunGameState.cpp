#include "CourierRunGameState.h"

#include "Net/UnrealNetwork.h"

void ACourierRunGameState::SetParcelsOnRoute(int32 NewCount)
{
	if (!HasAuthority())
	{
		return;
	}
	ParcelsOnRoute = NewCount < 0 ? 0 : NewCount;

	// A repnotify runs on clients only; the server reacts here itself.
	OnParcelsOnRouteChanged();
}

void ACourierRunGameState::OnRep_ParcelsOnRoute()
{
	OnParcelsOnRouteChanged();
}

void ACourierRunGameState::GetLifetimeReplicatedProps(TArray<FLifetimeProperty>& OutLifetimeProps) const
{
	Super::GetLifetimeReplicatedProps(OutLifetimeProps);

	DOREPLIFETIME(ACourierRunGameState, ParcelsOnRoute);
}
