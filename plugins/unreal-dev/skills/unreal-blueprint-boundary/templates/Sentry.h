// Copy to Source/CourierRun/Public/Sentry.h. C++ owns the rule (when a sighting raises the alarm);
// a Blueprint child owns the presentation (lights, sounds, the alert widget) and the tuning.
#pragma once

#include "CoreTypes.h"
#include "GameFramework/Actor.h"
#include "Sentry.generated.h"

class APawn;

UCLASS(Blueprintable)
class COURIERRUN_API ASentry : public AActor
{
	GENERATED_BODY()

public:
	/** The entry point gameplay code and Blueprints call when a courier is seen. */
	UFUNCTION(BlueprintCallable, BlueprintAuthorityOnly, Category = "Sentry")
	void ReportCourier(APawn* Courier);

	/** Const and side-effect free: a pure node with no exec pins. */
	UFUNCTION(BlueprintPure, Category = "Sentry")
	bool IsAlerted() const;

	/** C++ gives the default reaction; a Blueprint child may override it and call the parent. */
	UFUNCTION(BlueprintNativeEvent, Category = "Sentry")
	void OnCourierSpotted(APawn* Courier);

	/** Presentation only: no C++ body; a Blueprint child implements it. */
	UFUNCTION(BlueprintImplementableEvent, Category = "Sentry")
	void OnAlertRaised(int32 NewAlertLevel);

protected:
	virtual void OnCourierSpotted_Implementation(APawn* Courier);

	/** Tuned per Blueprint child; read-only to graphs. */
	UPROPERTY(EditDefaultsOnly, BlueprintReadOnly, Category = "Sentry", meta = (ClampMin = "1"))
	int32 AlarmThreshold = 3;

	/** Server state: visible on a placed sentry, never edited. */
	UPROPERTY(VisibleInstanceOnly, BlueprintReadOnly, Category = "Sentry")
	int32 AlertLevel = 0;
};
