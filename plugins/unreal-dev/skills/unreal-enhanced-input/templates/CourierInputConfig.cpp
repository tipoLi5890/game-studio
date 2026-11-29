#include "CourierInputConfig.h"

#include "InputAction.h"
#include "InputMappingContext.h"

bool UCourierInputConfig::IsReady() const
{
	bool bReady = true;
	if (!MoveAction)
	{
		UE_LOG(LogTemp, Error, TEXT("CourierInputConfig: MoveAction is not set"));
		bReady = false;
	}
	if (!JumpAction)
	{
		UE_LOG(LogTemp, Error, TEXT("CourierInputConfig: JumpAction is not set"));
		bReady = false;
	}
	if (!VaultAction)
	{
		UE_LOG(LogTemp, Error, TEXT("CourierInputConfig: VaultAction is not set"));
		bReady = false;
	}
	if (!DefaultMappingContext)
	{
		UE_LOG(LogTemp, Error, TEXT("CourierInputConfig: DefaultMappingContext is not set"));
		bReady = false;
	}
	return bReady;
}
