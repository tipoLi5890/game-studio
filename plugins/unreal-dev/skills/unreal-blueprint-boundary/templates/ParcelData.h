// Copy to Source/CourierRun/Public/ParcelData.h. One parcel type as data: a designer makes
// DA_ParcelStandard and its siblings from it in the editor, with no code change.
#pragma once

#include "CoreTypes.h"
#include "Engine/DataAsset.h"
#include "Internationalization/Text.h"
#include "UObject/SoftObjectPtr.h"
#include "ParcelData.generated.h"

class UStaticMesh;

UCLASS(BlueprintType)
class COURIERRUN_API UParcelData : public UDataAsset
{
	GENERATED_BODY()

public:
	UPROPERTY(EditDefaultsOnly, BlueprintReadOnly, Category = "Parcel")
	FText Title;

	UPROPERTY(EditDefaultsOnly, BlueprintReadOnly, Category = "Parcel", meta = (ClampMin = "0"))
	int32 Reward = 10;

	UPROPERTY(EditDefaultsOnly, BlueprintReadOnly, Category = "Parcel", meta = (ClampMin = "0.0"))
	float WeightKg = 1.0f;

	/** Soft: naming the mesh here does not load it when the data asset loads. */
	UPROPERTY(EditDefaultsOnly, BlueprintReadOnly, Category = "Parcel")
	TSoftObjectPtr<UStaticMesh> Mesh;
};
