#include "VaultAbility.h"

#include "CourierGameplayTags.h"
#include "GameFramework/Character.h"
#include "GameplayTagContainer.h"
#include "Templates/Casts.h"

UVaultAbility::UVaultAbility()
{
	FGameplayTagContainer Tags;
	Tags.AddTag(Courier_Ability_Vault);
	SetAssetTags(Tags);
}

void UVaultAbility::ActivateAbility(const FGameplayAbilitySpecHandle Handle, const FGameplayAbilityActorInfo* ActorInfo,
	const FGameplayAbilityActivationInfo ActivationInfo, const FGameplayEventData* TriggerEventData)
{
	// Pay first: CommitAbility applies the cost and the cooldown, and fails when the courier cannot pay.
	if (!CommitAbility(Handle, ActorInfo, ActivationInfo, nullptr))
	{
		EndAbility(Handle, ActorInfo, ActivationInfo, true, true);
		return;
	}

	// The avatar is the body the ability acts on (the courier's character).
	// A full vault plays AM_Vault through a montage ability task and ends when it
	// finishes; this starting point only launches the jump.
	if (ACharacter* Courier = Cast<ACharacter>(GetAvatarActorFromActorInfo()))
	{
		Courier->Jump();
	}

	// Every path ends the ability, or it stays active and blocks the next vault.
	EndAbility(Handle, ActorInfo, ActivationInfo, true, false);
}
