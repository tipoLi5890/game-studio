#pragma once

#include "Commandlets/Commandlet.h"

#include "RouteAuditCommandlet.generated.h"

/**
 * Audits the layout of a CourierRun content folder: every asset under -Root= (default
 * /Game/CourierRun) belongs in one of its subfolders (Characters, Props, Input, Maps), never in
 * the folder itself. Each stray asset is a Warning line; the last line is the sentinel,
 * "UNREAL_DEV_DONE route_audit assets=N loose=0" or "UNREAL_DEV_FAIL route_audit assets=N loose=M".
 * Main returns 0 or 1 to match.
 *
 * Lives in the CourierRunEditor module (Source/CourierRunEditor/Public/), whose Build.cs lists
 * Core, CoreUObject, Engine and AssetRegistry.
 */
UCLASS()
class COURIERRUNEDITOR_API URouteAuditCommandlet : public UCommandlet
{
	GENERATED_BODY()

public:
	URouteAuditCommandlet();

	virtual int32 Main(const FString& Params) override;
};
