# Adding contexts and binding actions in C++

Two separate jobs, on two separate schedules: **adding a mapping context** to a local player (so
keys produce actions) and **binding handlers** on the pawn's input component (so actions run
code). Either one missing gives the same symptom: nothing happens.

## 1. Add the context where a local player exists

`AddMappingContext` is a member of the local player's `UEnhancedInputLocalPlayerSubsystem`
(`#include "EnhancedInputSubsystems.h"`; it comes from `IEnhancedInputSubsystemInterface`).
The subsystem exists only for a `ULocalPlayer` (`#include "Engine/LocalPlayer.h"`), and
`APlayerController::GetLocalPlayer()` returns null when the controller has none: on a server, a
remote client's controller has no local player. So the call belongs in code that runs on the
owning machine after the controller is known.

| Place | Runs on | Use it for |
|---|---|---|
| `APawn::NotifyControllerChanged` | the server and the owning client, on every controller change | contexts that belong to this body (`IMC_Courier`); survives respawn and re-possession |
| `APlayerController::BeginPlay` with `IsLocalController()` | each machine; the check keeps the local one | contexts that belong to the player, not the body (menus, photo mode) |
| `APawn::PawnClientRestart` | the owning client when the pawn restarts | an alternative to the first row |
| not `APawn::PossessedBy` | the server only (or standalone) | a context added here reaches only the host |
| not a constructor | builds the class default object; no player exists | a constructor sets defaults and subobjects only |

The courier adds its body's context when its controller changes:

```cpp
// CourierCharacter.h, inside the class
	virtual void NotifyControllerChanged() override;

// CourierCharacter.cpp
#include "EnhancedInputSubsystems.h"
#include "Engine/LocalPlayer.h"
#include "GameFramework/PlayerController.h"
#include "CourierInputConfig.h"

void ACourierCharacter::NotifyControllerChanged()
{
	Super::NotifyControllerChanged();

	APlayerController* PC = GetController<APlayerController>();
	ULocalPlayer* LocalPlayer = PC ? PC->GetLocalPlayer() : nullptr;
	if (!LocalPlayer || !InputConfig || !InputConfig->IsReady())
	{
		return; // a remote client's pawn on the server, or an unset config
	}
	if (UEnhancedInputLocalPlayerSubsystem* Subsystem =
			LocalPlayer->GetSubsystem<UEnhancedInputLocalPlayerSubsystem>())
	{
		if (!Subsystem->HasMappingContext(InputConfig->DefaultMappingContext))
		{
			Subsystem->AddMappingContext(InputConfig->DefaultMappingContext, 0);
		}
	}
}
```

`InputConfig` is a `UPROPERTY(EditDefaultsOnly, Category = "Input") TObjectPtr<UCourierInputConfig>`
on the character, set in `BP_CourierCharacter`. To swap layouts at runtime (a ledge-hang
context over the walk context), add the second context at a higher priority and remove it with
`RemoveMappingContext` when the state ends; `ClearAllMappings` empties the stack.

## 2. Bind in `SetupPlayerInputComponent`

A PlayerController calls `APawn::SetupPlayerInputComponent(UInputComponent*)` when it possesses
the pawn, with the component made by `CreatePlayerInputComponent()`. With Enhanced Input that
component is a `UEnhancedInputComponent` (`#include "EnhancedInputComponent.h"`), so cast and
bind:

```cpp
// CourierCharacter.h, inside the class (it already declares SetupPlayerInputComponent: add the handlers)
	void HandleMove(const FInputActionInstance& Instance);
	void HandleJumpStarted(const FInputActionInstance& Instance);
	void HandleJumpCompleted(const FInputActionInstance& Instance);
	void HandleVault(const FInputActionInstance& Instance);

// CourierCharacter.cpp
#include "EnhancedInputComponent.h"
#include "InputAction.h"
#include "InputActionValue.h"

void ACourierCharacter::SetupPlayerInputComponent(UInputComponent* PlayerInputComponent)
{
	Super::SetupPlayerInputComponent(PlayerInputComponent);

	UEnhancedInputComponent* Input = Cast<UEnhancedInputComponent>(PlayerInputComponent);
	if (!Input || !InputConfig || !InputConfig->IsReady())
	{
		UE_LOG(LogTemp, Error, TEXT("Courier input not bound: no enhanced input component or no input config"));
		return;
	}
	Input->BindAction(InputConfig->MoveAction, ETriggerEvent::Triggered, this, &ACourierCharacter::HandleMove);
	Input->BindAction(InputConfig->JumpAction, ETriggerEvent::Started, this, &ACourierCharacter::HandleJumpStarted);
	Input->BindAction(InputConfig->JumpAction, ETriggerEvent::Completed, this, &ACourierCharacter::HandleJumpCompleted);
	Input->BindAction(InputConfig->VaultAction, ETriggerEvent::Triggered, this, &ACourierCharacter::HandleVault);
}

void ACourierCharacter::HandleMove(const FInputActionInstance& Instance)
{
	const FVector2D Axis = Instance.GetValue().Get<FVector2D>();
	MoveOnRoute(Axis.Y, Axis.X); // forward, right
}

void ACourierCharacter::HandleJumpStarted(const FInputActionInstance& Instance)
{
	Jump();
}

void ACourierCharacter::HandleJumpCompleted(const FInputActionInstance& Instance)
{
	StopJumping();
}
```

`MoveOnRoute` is the movement entry of the courier's character class
(`unreal-gameplay-framework`); `HandleVault` activates the vault ability
(`unreal-gas` → `reference/abilities-and-effects.md`). `FInputActionInstance` (`InputAction.h`)
also carries `GetTriggerEvent()`, `GetElapsedTime()` and `GetTriggeredTime()` for charge-style
handlers; `FInputActionValue` (`InputActionValue.h`) offers `Get<bool>()`, `Get<float>()`,
`Get<FVector2D>()`, `Get<FVector>()`, `GetMagnitude()` and `IsNonZero()`.

Rules that keep binding predictable:

- **Bind each event once.** A handler on both `Started` and `Triggered` of a Pressed action runs
  twice per press.
- **The cast can fail.** `Cast` returns null when the input component is not an enhanced one,
  which happens when the project's default input component class is something else (section 4).
  Log it, as above; a silent `return` hides the cause.
- **Each possession binds again.** A new pawn, or the same pawn possessed again, gets its own
  `SetupPlayerInputComponent` call. `RemoveBinding` and `ClearActionBindings` exist for the rare
  case of changing bindings while possessed.
- **Name-based `BindAction("Jump", ...)` and `BindAxis(...)` are the legacy system.** Those
  `UInputComponent` members bind to Action and Axis mappings in the project settings, not to
  `UInputAction` assets; mixing the two gives handlers that never fire.

## 3. The module and the plugin

The types live in the `EnhancedInput` module of the Enhanced Input plugin (its headers sit under
`Engine/Plugins/EnhancedInput/`). The plugin is enabled by default. A module that includes any of
its headers lists it in its Build.cs (the forms are `unreal-modules-build` →
`reference/build-cs.md`):

```csharp
PrivateDependencyModuleNames.AddRange(new string[] { "EnhancedInput" });
```

Use `PublicDependencyModuleNames` instead when a public header of the module includes an
Enhanced Input header (a forward declaration such as `class UInputAction;` needs neither).
Without the dependency the compile or the link fails on the first Enhanced Input symbol.

## 4. The default input classes

`UInputSettings` (`#include "GameFramework/InputSettings.h"`, `Config=Input`) carries
`DefaultPlayerInputClass` and `DefaultInputComponentClass` in its Default Classes category. For the
cast in section 2 to succeed, `DefaultInputComponentClass` must name `UEnhancedInputComponent` or a
subclass of it. A project carried over from the legacy system can still name other classes in
`Config/DefaultInput.ini`; then the cast returns null for every pawn.
`scripts/input_lint.py` reads that key.

## 5. What must be true on the owning machine

1. The pawn is possessed by a PlayerController (the GameMode's spawn flow,
   `unreal-gameplay-framework` → `reference/spawn-flow.md`), so `SetupPlayerInputComponent` ran
   and the cast succeeded: handlers bound.
2. The context was added on the machine that owns the local player: `HasMappingContext` is true
   there.
3. A key in the active context maps to the action, no higher-priority context claims the same
   key, and the action's value type matches what the handler reads.

Each of these can fail while the code still reads correctly:
`reference/debugging-input.md`.
