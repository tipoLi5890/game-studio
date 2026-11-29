// Copy to Source/CourierRun/Public/ParcelKind.h. A reflected enum: the header tool sees it, the
// editor shows its values by display name.
#pragma once

#include "CoreTypes.h"
#include "ParcelKind.generated.h"

UENUM()
enum class EParcelKind : uint8
{
	Standard UMETA(DisplayName = "Standard"),
	Fragile UMETA(DisplayName = "Fragile"),
	Express UMETA(DisplayName = "Express")
};
