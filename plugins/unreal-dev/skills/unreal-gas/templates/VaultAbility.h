#pragma once

#include "Abilities/GameplayAbility.h"
#include "VaultAbility.generated.h"

/**
 * The courier's vault. Grant it on the server; activate it with
 * TryActivateAbilitiesByTag (Courier.Ability.Vault) or TryActivateAbilityByClass.
 * In the Blueprint child GA_Vault set Instancing Policy to Instanced Per Actor,
 * Net Execution Policy to Local Predicted, and the cost effect to
 * GE_StaminaDrain; CommitAbility applies that cost.
 */
UCLASS()
class COURIERRUN_API UVaultAbility : public UGameplayAbility
{
	GENERATED_BODY()

public:
	UVaultAbility();

protected:
	virtual void ActivateAbility(const FGameplayAbilitySpecHandle Handle, const FGameplayAbilityActorInfo* ActorInfo,
		const FGameplayAbilityActivationInfo ActivationInfo, const FGameplayEventData* TriggerEventData) override;
};
