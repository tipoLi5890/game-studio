#pragma once

#include "AbilitySystemComponent.h"
#include "AttributeSet.h"
#include "CourierAttributeSet.generated.h"

/**
 * The courier's stamina. Create it with CreateDefaultSubobject in the
 * constructor of the actor whose GetAbilitySystemComponent() returns the
 * component (the player state or the character); the component then registers
 * it. Vaulting spends Stamina through the cost effect GE_StaminaDrain.
 */
UCLASS()
class COURIERRUN_API UCourierAttributeSet : public UAttributeSet
{
	GENERATED_BODY()

public:
	UPROPERTY(BlueprintReadOnly, ReplicatedUsing = OnRep_Stamina, Category = "Courier")
	FGameplayAttributeData Stamina;
	GAMEPLAYATTRIBUTE_PROPERTY_GETTER(UCourierAttributeSet, Stamina)
	GAMEPLAYATTRIBUTE_VALUE_GETTER(Stamina)
	GAMEPLAYATTRIBUTE_VALUE_SETTER(Stamina)
	GAMEPLAYATTRIBUTE_VALUE_INITTER(Stamina)

	UPROPERTY(BlueprintReadOnly, ReplicatedUsing = OnRep_MaxStamina, Category = "Courier")
	FGameplayAttributeData MaxStamina;
	GAMEPLAYATTRIBUTE_PROPERTY_GETTER(UCourierAttributeSet, MaxStamina)
	GAMEPLAYATTRIBUTE_VALUE_GETTER(MaxStamina)
	GAMEPLAYATTRIBUTE_VALUE_SETTER(MaxStamina)
	GAMEPLAYATTRIBUTE_VALUE_INITTER(MaxStamina)

	/** Clamps every change before it lands: Stamina stays in [0, MaxStamina]. No side effects here. */
	virtual void PreAttributeChange(const FGameplayAttribute& Attribute, float& NewValue) override;

	/** After an instant or periodic effect changed a base value: clamp the base value too. */
	virtual void PostGameplayEffectExecute(const struct FGameplayEffectModCallbackData& Data) override;

	virtual void GetLifetimeReplicatedProps(TArray<FLifetimeProperty>& OutLifetimeProps) const override;

protected:
	UFUNCTION()
	virtual void OnRep_Stamina(const FGameplayAttributeData& OldStamina);

	UFUNCTION()
	virtual void OnRep_MaxStamina(const FGameplayAttributeData& OldMaxStamina);
};
