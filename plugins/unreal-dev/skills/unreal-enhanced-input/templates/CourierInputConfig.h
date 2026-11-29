#pragma once

#include "Engine/DataAsset.h"
#include "CourierInputConfig.generated.h"

class UInputAction;
class UInputMappingContext;

/**
 * The courier's input assets in one place. Make a data asset of this class
 * in /Game/CourierRun/Input/, point its fields at IA_Move, IA_Jump, IA_Vault
 * and IMC_Courier, and give the character one reference to it instead of
 * four loose ones.
 */
UCLASS(BlueprintType)
class COURIERRUN_API UCourierInputConfig : public UDataAsset
{
	GENERATED_BODY()

public:
	/** Axis2D: X is right, Y is forward. */
	UPROPERTY(EditDefaultsOnly, BlueprintReadOnly, Category = "Input")
	TObjectPtr<UInputAction> MoveAction;

	/** Digital (bool). */
	UPROPERTY(EditDefaultsOnly, BlueprintReadOnly, Category = "Input")
	TObjectPtr<UInputAction> JumpAction;

	/** Digital (bool); its trigger decides whether a tap or a hold vaults. */
	UPROPERTY(EditDefaultsOnly, BlueprintReadOnly, Category = "Input")
	TObjectPtr<UInputAction> VaultAction;

	/** Maps keys and pad buttons to the three actions above. */
	UPROPERTY(EditDefaultsOnly, BlueprintReadOnly, Category = "Input")
	TObjectPtr<UInputMappingContext> DefaultMappingContext;

	/** True when every field is set; logs each empty one so a missing asset is visible. */
	bool IsReady() const;
};
