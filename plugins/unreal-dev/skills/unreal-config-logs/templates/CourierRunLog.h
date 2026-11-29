#pragma once

#include "Logging/LogMacros.h"

// The CourierRun module's own log category, at verbosity Log.
// Use: UE_LOG(LogCourierRun, Warning, TEXT("Parcel %d has no destination"), ParcelId);
DECLARE_LOG_CATEGORY_EXTERN(LogCourierRun, Log, All);
