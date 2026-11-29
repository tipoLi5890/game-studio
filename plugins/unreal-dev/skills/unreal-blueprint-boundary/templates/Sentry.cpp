// Copy to Source/CourierRun/Private/Sentry.cpp.
#include "Sentry.h"

void ASentry::ReportCourier(APawn* Courier)
{
	// BlueprintAuthorityOnly filters Blueprint callers only; C++ callers meet the same rule here.
	if (Courier == nullptr || !HasAuthority())
	{
		return;
	}
	OnCourierSpotted(Courier);
}

bool ASentry::IsAlerted() const
{
	return AlertLevel >= AlarmThreshold;
}

// The generated code defines OnCourierSpotted and calls this body when no Blueprint overrides it.
// OnAlertRaised gets no definition here at all: the generated code provides it.
void ASentry::OnCourierSpotted_Implementation(APawn* Courier)
{
	if (Courier == nullptr)
	{
		return;
	}
	++AlertLevel;
	OnAlertRaised(AlertLevel);
}
