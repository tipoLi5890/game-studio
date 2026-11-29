#include "ParcelGrabNotify.h"

#include "Components/SkeletalMeshComponent.h"
#include "CourierAnimInstance.h"
#include "Templates/Casts.h"

void UParcelGrabNotify::Notify(USkeletalMeshComponent* MeshComp, UAnimSequenceBase* Animation,
	const FAnimNotifyEventReference& EventReference)
{
	Super::Notify(MeshComp, Animation, EventReference);

	if (!MeshComp)
	{
		return;
	}
	// Any other anim instance (an editor preview, another character) fails the cast quietly.
	if (UCourierAnimInstance* Courier = Cast<UCourierAnimInstance>(MeshComp->GetAnimInstance()))
	{
		Courier->HandleParcelGrab();
	}
}
