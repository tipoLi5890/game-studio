# Input actions and mapping contexts

An input action says *what* the player wants (move, jump, vault) and what kind of value that
carries; a mapping context says *which keys* produce it on this machine right now. Both are
assets, so a designer can rebind and retune without touching C++.

## 1. The input action (`UInputAction`)

`UInputAction` derives from `UDataAsset` (`#include "InputAction.h"`, module `EnhancedInput`).
The settings that matter on every action:

| Property | What it decides | Courier example |
|---|---|---|
| `ValueType` | Digital (bool), Axis1D (float), Axis2D (Vector2D) or Axis3D (Vector) | `IA_Move` Axis2D; `IA_Jump`, `IA_Vault` Digital |
| `Triggers` | when the action counts as triggered (section 3) | `IA_Vault`: a Hold trigger, so a tap does not vault |
| `Modifiers` | how the raw value is reshaped before the triggers see it (section 4) | none on the action; per key in the context |
| `bConsumeInput` | whether the action consumes the input it maps (read it together with context priority, section 2) | default |
| `bTriggerWhenPaused` | whether it still fires while the game is paused | on only for a pause-menu action |

The value type is a contract with the handler: a handler that reads `Get<FVector2D>()` on a
Digital action reads nothing useful. Choose it first, then write the handler for it.

## 2. The mapping context (`UInputMappingContext`)

`UInputMappingContext` also derives from `UDataAsset` (`#include "InputMappingContext.h"`). It
holds key mappings (`FEnhancedActionKeyMapping`): one action, one key, and optional per-mapping
triggers and modifiers. In C++ a context can be built or patched with `MapKey(Action, Key)`,
`UnmapKey`, `UnmapAll` and read with `GetMappings()`; usually it is authored as an asset
(`IMC_Courier`).

A context does nothing until it is added to a local player's
`UEnhancedInputLocalPlayerSubsystem` with a priority:

```cpp
Subsystem->AddMappingContext(InputConfig->DefaultMappingContext, 0);
```

Priority: when several active contexts map the input an action needs, the context with the
highest priority is considered and the others are ignored. So a vault-only context added at a
higher priority while the courier hangs on a ledge overrides `IMC_Courier` for the keys both map,
and removing it (`RemoveMappingContext`) restores the walk mappings. Contexts are per local
player: split-screen players each have their own subsystem and their own stack.

Where and when to add a context is the classic source of "nothing fires": `reference/binding.md` §1.

## 3. Triggers

A trigger turns the stream of values into the trigger events a handler binds to
(`ETriggerEvent`, `#include "InputTriggers.h"`): `Started` (evaluation began; fires before
`Triggered` when both happen in one frame), `Ongoing`, `Triggered`, `Completed` (went from
Triggered to None this frame) and `Canceled`.

Trigger classes in the plugin: `UInputTriggerDown`, `UInputTriggerPressed`,
`UInputTriggerReleased`, `UInputTriggerHold`, `UInputTriggerHoldAndRelease`, `UInputTriggerTap`,
`UInputTriggerRepeatedTap`, `UInputTriggerPulse`, `UInputTriggerChordAction`,
`UInputTriggerChordBlocker` (timed ones derive from `UInputTriggerTimedBase`).

Each trigger is one of three kinds, and they combine:

| Kind | Rule |
|---|---|
| Explicit | the input succeeds if this trigger succeeds |
| Implicit | the input succeeds only if this trigger and every other implicit trigger succeed |
| Blocker | the input fails if this trigger succeeds |

Chorded Action is the trigger that fires only while another action is active: "Vault only while
Sprint is held" is a chord on `IA_Vault` naming the sprint action.

Choose the trigger on the asset, then bind the event that matches it:

| Intent | Trigger on the action or mapping | Bind |
|---|---|---|
| move while the stick is pushed | none, or Down | `Triggered` |
| jump on press, cut the jump on release | Pressed (or none) | `Started` to `Jump`, `Completed` to `StopJumping` |
| vault only after a short hold | Hold | `Triggered` |
| a charge that shows progress | Hold | `Ongoing` for the meter, `Triggered` for the release |

## 4. Modifiers

Modifiers reshape the raw value per mapping or per action before triggers run. Classes in the
plugin include `UInputModifierDeadZone`, `UInputModifierNegate`, `UInputModifierSwizzleAxis`
("Swizzle Input Axis Values" in the editor), `UInputModifierScalar`,
`UInputModifierResponseCurveExponential`, `UInputModifierSmooth`,
`UInputModifierScaleByDeltaTime` and `UInputModifierToWorldSpace`. A custom one derives from
`UInputModifier` and overrides `ModifyRaw_Implementation`.

The WASD layout for one Axis2D action, as mappings in `IMC_Courier`:

| Key | Modifiers | Value reaching `IA_Move` |
|---|---|---|
| D | none | +X (right) |
| A | Negate | -X (left) |
| W | Swizzle Input Axis Values | +Y (forward) |
| S | Swizzle Input Axis Values, Negate | -Y (back) |
| gamepad left stick (2D) | Dead Zone | X and Y together |

A key alone gives a one-dimensional value; without the swizzle, W and D push the same axis and
the courier strafes when it should run forward.

## 5. Keep the assets together

The courier's actions and its default context live in one data asset of class
`UCourierInputConfig` (`templates/CourierInputConfig.h`), so the character holds one reference
and a missing asset is reported once by `IsReady()`. Content layout used in the examples:
`/Game/CourierRun/Input/` with `IA_Move`, `IA_Jump`, `IA_Vault` and `IMC_Courier` (this plugin's
names, not an Epic rule).
