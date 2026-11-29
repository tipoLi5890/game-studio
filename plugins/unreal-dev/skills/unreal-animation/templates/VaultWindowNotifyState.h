#pragma once

#include "Animation/AnimNotifies/AnimNotifyState.h"
#include "VaultWindowNotifyState.generated.h"

/** Spans the frames of AM_Vault in which the courier may chain into the next move. */
UCLASS()
class COURIERRUN_API UVaultWindowNotifyState : public UAnimNotifyState
{
	GENERATED_BODY()

public:
	virtual void NotifyBegin(USkeletalMeshComponent* MeshComp, UAnimSequenceBase* Animation,
		float TotalDuration, const FAnimNotifyEventReference& EventReference) override;

	virtual void NotifyEnd(USkeletalMeshComponent* MeshComp, UAnimSequenceBase* Animation,
		const FAnimNotifyEventReference& EventReference) override;
};
