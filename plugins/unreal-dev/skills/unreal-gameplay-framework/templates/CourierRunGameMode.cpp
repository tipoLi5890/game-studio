#include "CourierRunGameMode.h"

#include "CourierCharacter.h"
#include "CourierPlayerController.h"
#include "CourierPlayerState.h"
#include "CourierRunGameState.h"
#include "Engine/World.h"
#include "GameFramework/Pawn.h"

ACourierRunGameMode::ACourierRunGameMode()
{
	// The four classes every player gets. A Blueprint child of this game mode can
	// override them without code; a map can override the game mode itself.
	DefaultPawnClass = ACourierCharacter::StaticClass();
	PlayerControllerClass = ACourierPlayerController::StaticClass();
	PlayerStateClass = ACourierPlayerState::StaticClass();
	GameStateClass = ACourierRunGameState::StaticClass();

	// Keep the connections and the controllers when the next route loads.
	bUseSeamlessTravel = true;
}

void ACourierRunGameMode::StartPlay()
{
	Super::StartPlay();

	if (ACourierRunGameState* Route = GetWorld()->GetGameState<ACourierRunGameState>())
	{
		Route->SetParcelsOnRoute(ParcelsPerRoute);
	}
}

void ACourierRunGameMode::RecordDelivery(APawn* CourierPawn, int32 Count)
{
	if (!CourierPawn || Count <= 0)
	{
		return;
	}
	if (ACourierPlayerState* Courier = CourierPawn->GetPlayerState<ACourierPlayerState>())
	{
		Courier->AddDeliveries(Count);
	}
	if (ACourierRunGameState* Route = GetWorld()->GetGameState<ACourierRunGameState>())
	{
		Route->SetParcelsOnRoute(Route->ParcelsOnRoute - Count);
	}
}
