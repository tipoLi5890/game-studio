#include "CourierPlayerController.h"

void ACourierPlayerController::BeginPlay()
{
	Super::BeginPlay();

	// BeginPlay runs on the server for every controller and on the owning
	// client for its own; only the local one has a screen and a local player.
	if (IsLocalController())
	{
		OnLocalPlayerReady();
	}
}

void ACourierPlayerController::AcknowledgePossession(APawn* P)
{
	Super::AcknowledgePossession(P);

	// Client-side set-up for the new pawn (camera, prompts) goes here.
}
