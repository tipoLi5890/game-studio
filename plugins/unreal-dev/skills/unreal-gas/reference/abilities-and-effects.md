# Abilities and effects

An ability (`UGameplayAbility`, `#include "Abilities/GameplayAbility.h"`) is *what the courier
does*; an effect (`UGameplayEffect`, `#include "GameplayEffect.h"`) is *what changes the numbers
and tags*. An ability pays its cost and starts its cooldown through effects, and ends itself.

## 1. Granting (server only)

Only the server gives or revokes abilities. Give with a spec:

```cpp
// #include "GameplayAbilitySpec.h"
FGameplayAbilitySpecHandle Vault =
	Abilities->GiveAbility(FGameplayAbilitySpec(UVaultAbility::StaticClass(), /*Level*/ 1, /*InputID*/ -1, /*SourceObject*/ this));
```

`FGameplayAbilitySpec(TSubclassOf<UGameplayAbility> InAbilityClass, int32 InLevel, int32 InInputID, UObject* InSourceObject)`
carries the class, its level, an optional input id and the object that granted it.
`FindAbilitySpecFromClass` and `GetActivatableAbilities` look grants up; `ClearAbility`,
`SetRemoveAbilityOnEnd` and `ClearAllAbilities` revoke; `GiveAbilityAndActivateOnce` grants and
tries one activation (and grants nothing if it cannot run). Where to call it:
`reference/asc-setup.md` §3.

## 2. Activating, committing, ending

```
TryActivateAbility  ->  CanActivateAbility (the checks)  ->  CallActivateAbility  ->  ActivateAbility (your code)
                                                                                     ->  CommitAbility (cost, cooldown)
                                                                                     ->  EndAbility (always)
```

- Start from the component: `TryActivateAbility(SpecHandle, bAllowRemoteActivation)`,
  `TryActivateAbilityByClass(UVaultAbility::StaticClass(), true)` or
  `TryActivateAbilitiesByTag(Container, true)`. From the courier's input handler:
  ```cpp
  void ACourierCharacter::HandleVault(const FInputActionInstance& Instance)
  {
  	ACourierPlayerState* Courier = GetPlayerState<ACourierPlayerState>();
  	if (UAbilitySystemComponent* Abilities = Courier ? Courier->GetAbilitySystemComponent() : nullptr)
  	{
  		FGameplayTagContainer Wanted;
  		Wanted.AddTag(Courier_Ability_Vault);
  		Abilities->TryActivateAbilitiesByTag(Wanted, true);
  	}
  }
  ```
  (the binding is `unreal-enhanced-input` → `reference/binding.md` §2.) An ability can also start from a gameplay event (Send Gameplay
  Event To Actor; the ability's Activate Ability From Event).
- `ActivateAbility(Handle, ActorInfo, ActivationInfo, TriggerEventData)` is protected and
  virtual; override it. `CanActivateAbility` runs the checks without running the ability (grey out
  a button with it).
- `CommitAbility(Handle, ActorInfo, ActivationInfo, nullptr)` applies the cost and the cooldown
  (`GetCostGameplayEffect`, `GetCooldownGameplayEffect`, set in the class defaults). It returns
  false when the courier cannot pay: end the ability then.
- `EndAbility(Handle, ActorInfo, ActivationInfo, bReplicateEndAbility, bWasCancelled)` must run
  on every path. An ability that never ends stays running and can block other abilities.
  `CancelAbility` ends it from outside (an ability can refuse through `CanBeCanceled`); a cancel
  runs the normal end path.
- An ability does its long work through **ability tasks** (`UAbilityTask`), which run
  asynchronously and report through delegates; abilities do not tick. A vault that plays `AM_Vault`
  uses the montage task `UAbilityTask_PlayMontageAndWait` and ends the ability from its completion
  delegate (montages: `unreal-animation` → `reference/montages.md`).

## 3. Policies (set in the class defaults of `GA_Vault`)

| Setting | Choices | Courier choice |
|---|---|---|
| Instancing Policy | Instanced Per Execution (a new object each run), Instanced Per Actor (one object reused; reset members between runs), Non-Instanced (the class default object; C++ only; no state, no replication) | Instanced Per Actor |
| Net Execution Policy | Local Predicted (runs at once on the client; the server can override), Local Only, Server Initiated (runs on the server, then the client), Server Only | Local Predicted |
| Ability tags | Cancel Abilities With Tag, Block Abilities With Tag, Activation Owned Tags (on the owner while it runs), Activation Required Tags, Activation Blocked Tags, and the target pair | Activation Owned: a "vaulting" state tag; Blocked: `Courier.State.Carrying` if a courier with parcels may not vault |

The template sets its asset tags in C++ (`SetAssetTags` with `Courier.Ability.Vault`, read back
with `GetAssetTags()`); the policies stay in the Blueprint child so a designer can change them.

## 4. Prediction in one paragraph

A Local Predicted ability runs on the owning client at once, so the vault starts without waiting
for the round trip, and the server runs it too. If the server rejects the activation, the client's
local changes are undone; some effects roll back with it, but instant changes such as damage do
not. So keep instant, irreversible results (handing in a parcel, scoring) on the server's side of
the ability, and let the predicted part be movement, animation and cosmetic cues. Remote
activation requires the component's actor to be owned by a locally controlled player.

## 5. Effects

A `UGameplayEffect` is a data asset of rules: its `DurationPolicy` (Instant, Infinite, Has
Duration with `DurationMagnitude`), its `Modifiers` (which attribute, how, by how much),
`Period` for repeated execution, `StackingType` for stacks, and `Executions` for custom
calculations. Components such as `UTargetTagsGameplayEffectComponent` (grants tags to the target)
add behaviour. An **instant** or **periodic** effect executes and changes base values; a **timed**
effect is applied for its duration without executing, so `PostGameplayEffectExecute` does not run
for it.

| Courier effect | Duration | What it does |
|---|---|---|
| `GE_StaminaDrain` | Instant | the vault's cost: subtracts Stamina (set as the ability's cost effect) |
| a regeneration effect | Infinite, with a period | adds a little Stamina each period |
| a "winded" effect | Has Duration | lowers MaxStamina for a few seconds after three vaults |

Applying one in C++ goes through a spec, the runtime form of an effect:

```cpp
// #include "GameplayEffectTypes.h"
FGameplayEffectContextHandle Context = Abilities->MakeEffectContext();
FGameplayEffectSpecHandle Spec = Abilities->MakeOutgoingSpec(RegenEffectClass, /*Level*/ 1.f, Context);
if (Spec.IsValid())
{
	Abilities->ApplyGameplayEffectSpecToSelf(*Spec.Data, FPredictionKey());
}
```

`RegenEffectClass` is a `UPROPERTY(EditDefaultsOnly) TSubclassOf<UGameplayEffect>` set in the
Blueprint. Apply lasting effects on the server.

Gameplay cues (cosmetic feedback triggered by effects and abilities) do not use reliable
replication: use them for looks and sound only, never for state.

## 6. Ability mistakes by symptom

| Symptom | Cause | Fix |
|---|---|---|
| The vault works once, then never again | `EndAbility` missing on some path | end on every path, including the failed commit |
| The vault runs but costs nothing | no cost effect in the class defaults, or `CommitAbility` never called | set `GE_StaminaDrain` as the cost; commit before acting |
| The vault runs with zero stamina | the action happened before `CommitAbility`, or its result was ignored | commit first and end when it returns false |
| `TryActivateAbilitiesByTag` does nothing | the ability's asset tags lack the tag, or the ability was never granted on the server | `SetAssetTags` in the constructor; grant in `PossessedBy` |
| Score or parcels change on the client and then revert | an irreversible result in the predicted part | do it on the server (`HasAuthority()` inside the ability, or an effect applied by the server) |
