#include "RouteAuditCommandlet.h"

#include "AssetRegistry/AssetData.h"
#include "AssetRegistry/IAssetRegistry.h"
#include "CoreGlobals.h"
#include "Logging/LogMacros.h"

URouteAuditCommandlet::URouteAuditCommandlet()
{
	HelpDescription = TEXT("Reports CourierRun assets that sit in a content folder itself rather than in a subfolder.");
	HelpUsage = TEXT("-Root=/Game/CourierRun");
	HelpParamNames.Add(TEXT("Root"));
	HelpParamDescriptions.Add(TEXT("The content folder to audit (default /Game/CourierRun)."));
}

int32 URouteAuditCommandlet::Main(const FString& Params)
{
	TArray<FString> Tokens;
	TArray<FString> Switches;
	TMap<FString, FString> ParamValues;
	ParseCommandLine(*Params, Tokens, Switches, ParamValues);

	const FString* RootValue = ParamValues.Find(TEXT("Root"));
	const FString Root = RootValue ? *RootValue : FString(TEXT("/Game/CourierRun"));
	const FName RootPath(*Root);

	// A commandlet can start before the registry knows every asset on disk: search synchronously.
	IAssetRegistry& Registry = IAssetRegistry::GetChecked();
	Registry.SearchAllAssets(true);

	TArray<FAssetData> Assets;
	Registry.GetAssetsByPath(RootPath, Assets, true, true);

	int32 Loose = 0;
	for (const FAssetData& Asset : Assets)
	{
		if (Asset.PackagePath == RootPath)
		{
			++Loose;
			UE_LOG(LogTemp, Warning, TEXT("route_audit: %s sits in %s itself, not in a subfolder"),
				*Asset.GetObjectPathString(), *Root);
		}
	}

	if (Loose > 0)
	{
		UE_LOG(LogTemp, Display, TEXT("UNREAL_DEV_FAIL route_audit assets=%d loose=%d"), Assets.Num(), Loose);
		return 1;
	}
	UE_LOG(LogTemp, Display, TEXT("UNREAL_DEV_DONE route_audit assets=%d loose=0"), Assets.Num());
	return 0;
}
