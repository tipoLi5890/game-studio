#include "CourierPlayerState.h"

#include "Net/UnrealNetwork.h"
#include "Templates/Casts.h"

void ACourierPlayerState::AddDeliveries(int32 Count)
{
	if (!HasAuthority() || Count <= 0)
	{
		return;
	}
	ParcelsDelivered += Count;
	OnParcelsDeliveredChanged();
}

void ACourierPlayerState::SeamlessTravelTo(APlayerState* NewPlayerState)
{
	Super::SeamlessTravelTo(NewPlayerState);

	if (ACourierPlayerState* Next = Cast<ACourierPlayerState>(NewPlayerState))
	{
		Next->ParcelsDelivered = ParcelsDelivered;
	}
}

void ACourierPlayerState::CopyProperties(APlayerState* PlayerState)
{
	Super::CopyProperties(PlayerState);

	if (ACourierPlayerState* Copy = Cast<ACourierPlayerState>(PlayerState))
	{
		Copy->ParcelsDelivered = ParcelsDelivered;
	}
}

void ACourierPlayerState::OnRep_ParcelsDelivered()
{
	OnParcelsDeliveredChanged();
}

void ACourierPlayerState::GetLifetimeReplicatedProps(TArray<FLifetimeProperty>& OutLifetimeProps) const
{
	Super::GetLifetimeReplicatedProps(OutLifetimeProps);

	DOREPLIFETIME(ACourierPlayerState, ParcelsDelivered);
}
