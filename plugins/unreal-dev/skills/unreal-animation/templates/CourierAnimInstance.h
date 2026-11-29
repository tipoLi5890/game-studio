#pragma once

#include "Animation/AnimInstance.h"
#include "CourierAnimInstance.generated.h"

class UAnimMontage;

/**
 * The courier's anim instance, the parent class of ABP_Courier. NativeUpdateAnimation copies what
 * the graph needs from the pawn; NativeThreadSafeUpdateAnimation, on a worker thread, derives the
 * rest from those copies; the AnimGraph reads only the UPROPERTY values below.
 */
UCLASS()
class COURIERRUN_API UCourierAnimInstance : public UAnimInstance
{
	GENERATED_BODY()

public:
	/** Plays VaultMontage; the montage's length in seconds, 0 when it did not play. */
	UFUNCTION(BlueprintCallable, Category = "Courier|Animation")
	float PlayVault();

	/** Called by UParcelGrabNotify on the grab frame. */
	void HandleParcelGrab();

	/** Called by UVaultWindowNotifyState as its window opens and closes. */
	void SetVaultWindowOpen(bool bOpen);

	/** True between the vault window's begin and end. */
	UFUNCTION(BlueprintPure, Category = "Courier|Animation")
	bool IsVaultWindowOpen() const { return bVaultWindowOpen; }

protected:
	virtual void NativeInitializeAnimation() override;
	virtual void NativeBeginPlay() override;
	virtual void NativeUpdateAnimation(float DeltaSeconds) override;
	virtual void NativeThreadSafeUpdateAnimation(float DeltaSeconds) override;

	/** The Blueprint's reaction to the grab (a sound, the attach call); C++ decides when. */
	UFUNCTION(BlueprintImplementableEvent, Category = "Courier|Animation")
	void OnParcelGrabbed();

	/** The Blueprint's reaction to the vault ending, finished or interrupted. */
	UFUNCTION(BlueprintImplementableEvent, Category = "Courier|Animation")
	void OnVaultEnded(bool bInterrupted);

	/** AM_Vault, set in ABP_Courier's class defaults. */
	UPROPERTY(EditDefaultsOnly, BlueprintReadOnly, Category = "Courier|Animation")
	TObjectPtr<UAnimMontage> VaultMontage;

	/** Below this ground speed (units per second) the courier counts as standing. */
	UPROPERTY(EditDefaultsOnly, BlueprintReadOnly, Category = "Courier|Animation")
	float MovingThreshold = 3.f;

	UPROPERTY(BlueprintReadOnly, Category = "Courier|Animation")
	float GroundSpeed = 0.f;

	UPROPERTY(BlueprintReadOnly, Category = "Courier|Animation")
	bool bIsMoving = false;

	UPROPERTY(BlueprintReadOnly, Category = "Courier|Animation")
	bool bIsFalling = false;

private:
	/** Bound to OnMontageEnded; a dynamic delegate finds it by name, so it is a UFUNCTION. */
	UFUNCTION()
	void HandleMontageEnded(UAnimMontage* Montage, bool bInterrupted);

	/** Written in NativeUpdateAnimation, read in NativeThreadSafeUpdateAnimation. */
	FVector Velocity = FVector::ZeroVector;

	bool bVaultWindowOpen = false;
};
