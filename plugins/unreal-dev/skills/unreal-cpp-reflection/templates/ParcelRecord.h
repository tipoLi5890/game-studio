// Copy to Source/CourierRun/Public/ParcelRecord.h, beside ParcelKind.h. A reflected struct:
// plain data copied by value, never garbage collected itself.
#pragma once

#include "CoreTypes.h"
#include "UObject/NameTypes.h"
#include "Internationalization/Text.h"
#include "ParcelKind.h"
#include "ParcelRecord.generated.h"

/** One line of a courier's delivery sheet. */
USTRUCT(BlueprintType)
struct COURIERRUN_API FParcelRecord
{
	GENERATED_BODY()

	/** Stable id the route and the save data use. */
	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Parcel")
	FName ParcelId;

	/** Shown on the delivery sheet. */
	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Parcel")
	FText Recipient;

	/** Edited in the editor only: a plain UENUM() is kept off the Blueprint pins here. */
	UPROPERTY(EditAnywhere, Category = "Parcel")
	EParcelKind Kind = EParcelKind::Standard;

	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Parcel", meta = (ClampMin = "0"))
	int32 Reward = 0;
};
