#include "CourierAnimInstance.h"

#include "Animation/AnimMontage.h"
#include "GameFramework/Character.h"
#include "GameFramework/CharacterMovementComponent.h"
#include "Templates/Casts.h"

void UCourierAnimInstance::NativeInitializeAnimation()
{
	Super::NativeInitializeAnimation();

	GroundSpeed = 0.f;
	bIsMoving = false;
	bIsFalling = false;
	bVaultWindowOpen = false;
	Velocity = FVector::ZeroVector;
}

void UCourierAnimInstance::NativeBeginPlay()
{
	Super::NativeBeginPlay();

	OnMontageEnded.AddDynamic(this, &UCourierAnimInstance::HandleMontageEnded);
}

void UCourierAnimInstance::NativeUpdateAnimation(float DeltaSeconds)
{
	Super::NativeUpdateAnimation(DeltaSeconds);

	// Gather only: read the pawn and its movement here, and nowhere else.
	APawn* Pawn = TryGetPawnOwner();
	if (!Pawn)
	{
		return;     // a mesh with no pawn: an editor preview, for one
	}
	Velocity = Pawn->GetVelocity();
	if (ACharacter* Character = Cast<ACharacter>(Pawn))
	{
		bIsFalling = Character->GetCharacterMovement()->IsFalling();
	}
}

void UCourierAnimInstance::NativeThreadSafeUpdateAnimation(float DeltaSeconds)
{
	Super::NativeThreadSafeUpdateAnimation(DeltaSeconds);

	// Runs on a worker thread: derive from the copies above, touch no actor or component.
	GroundSpeed = Velocity.Size2D();
	bIsMoving = GroundSpeed > MovingThreshold;
}

float UCourierAnimInstance::PlayVault()
{
	if (!VaultMontage)
	{
		return 0.f;
	}
	return Montage_Play(VaultMontage, 1.f, EMontagePlayReturnType::MontageLength, 0.f, true);
}

void UCourierAnimInstance::HandleParcelGrab()
{
	OnParcelGrabbed();
}

void UCourierAnimInstance::SetVaultWindowOpen(bool bOpen)
{
	bVaultWindowOpen = bOpen;
}

void UCourierAnimInstance::HandleMontageEnded(UAnimMontage* Montage, bool bInterrupted)
{
	if (Montage != VaultMontage)
	{
		return;
	}
	bVaultWindowOpen = false;     // an interrupted vault may end inside its window
	OnVaultEnded(bInterrupted);
}
