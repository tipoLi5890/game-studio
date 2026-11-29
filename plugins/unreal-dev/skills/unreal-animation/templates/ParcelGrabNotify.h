#pragma once

#include "Animation/AnimNotifies/AnimNotify.h"
#include "ParcelGrabNotify.generated.h"

/** On the grab frame of a pick-up clip or montage: tells the courier's anim instance. */
UCLASS()
class COURIERRUN_API UParcelGrabNotify : public UAnimNotify
{
	GENERATED_BODY()

public:
	virtual void Notify(USkeletalMeshComponent* MeshComp, UAnimSequenceBase* Animation,
		const FAnimNotifyEventReference& EventReference) override;
};
