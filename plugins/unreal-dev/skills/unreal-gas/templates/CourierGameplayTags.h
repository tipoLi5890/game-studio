#pragma once

#include "NativeGameplayTags.h"

// The courier's gameplay tags, declared in C++ so a typo is a compile error,
// not a tag that silently matches nothing. They register when the module loads.
UE_DECLARE_GAMEPLAY_TAG_EXTERN(Courier_Ability_Vault);
UE_DECLARE_GAMEPLAY_TAG_EXTERN(Courier_State_Carrying);
