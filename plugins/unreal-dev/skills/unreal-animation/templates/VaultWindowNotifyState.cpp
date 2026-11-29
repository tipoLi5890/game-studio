#include "VaultWindowNotifyState.h"

#include "Components/SkeletalMeshComponent.h"
#include "CourierAnimInstance.h"
#include "Templates/Casts.h"

namespace
{
	void SetCourierVaultWindow(USkeletalMeshComponent* MeshComp, bool bOpen)
	{
		if (!MeshComp)
		{
			return;
		}
		if (UCourierAnimInstance* Courier = Cast<UCourierAnimInstance>(MeshComp->GetAnimInstance()))
		{
			Courier->SetVaultWindowOpen(bOpen);
		}
	}
}

void UVaultWindowNotifyState::NotifyBegin(USkeletalMeshComponent* MeshComp, UAnimSequenceBase* Animation,
	float TotalDuration, const FAnimNotifyEventReference& EventReference)
{
	Super::NotifyBegin(MeshComp, Animation, TotalDuration, EventReference);
	SetCourierVaultWindow(MeshComp, true);
}

void UVaultWindowNotifyState::NotifyEnd(USkeletalMeshComponent* MeshComp, UAnimSequenceBase* Animation,
	const FAnimNotifyEventReference& EventReference)
{
	Super::NotifyEnd(MeshComp, Animation, EventReference);
	SetCourierVaultWindow(MeshComp, false);
}
