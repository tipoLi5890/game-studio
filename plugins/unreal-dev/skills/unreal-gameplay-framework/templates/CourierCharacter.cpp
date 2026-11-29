#include "CourierCharacter.h"

void ACourierCharacter::MoveOnRoute(float Forward, float Right)
{
	AddMovementInput(GetActorForwardVector(), Forward);
	AddMovementInput(GetActorRightVector(), Right);
}

void ACourierCharacter::LookAround(float Yaw, float Pitch)
{
	AddControllerYawInput(Yaw);
	AddControllerPitchInput(Pitch);
}

void ACourierCharacter::PossessedBy(AController* NewController)
{
	Super::PossessedBy(NewController);

	// Server-side set-up that needs the controller and the player state:
	// granting abilities, initialising an ability system that lives on the
	// player state (the unreal-gas skill shows both lines).
}

void ACourierCharacter::OnRep_PlayerState()
{
	Super::OnRep_PlayerState();

	// The client-side half of the set-up above; GetPlayerState() is valid here.
}

void ACourierCharacter::SetupPlayerInputComponent(UInputComponent* PlayerInputComponent)
{
	Super::SetupPlayerInputComponent(PlayerInputComponent);

	// Enhanced Input bindings (the unreal-enhanced-input skill) go here.
}
