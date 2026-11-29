# The ability system component: module set-up, placement, initialisation

The component (`UAbilitySystemComponent`, `#include "AbilitySystemComponent.h"`, a
`UGameplayTasksComponent`) holds a character's abilities, attributes, active effects and tags,
and replicates them on its own terms. Three decisions come first: the build set-up, which actor
owns the component, and where `InitAbilityActorInfo` runs on each machine.

## 1. Build set-up

- **The plugin.** The ability system ships in the plugin under
  `Engine/Plugins/Runtime/GameplayAbilities/`; enable it in the `.uproject`:
  ```json
  "Plugins": [ { "Name": "GameplayAbilities", "Enabled": true } ]
  ```
- **The modules.** `GameplayAbilities` (the component, attribute sets, abilities, effects),
  `GameplayTags` (`FGameplayTag`, `FGameplayTagContainer`, native tags) and `GameplayTasks`
  (`UGameplayTasksComponent`, the component's base class):
  ```csharp
  PublicDependencyModuleNames.AddRange(new string[] { "GameplayAbilities", "GameplayTags", "GameplayTasks" });
  ```
  Public, because the courier's public headers include `AbilitySystemInterface.h` and
  `AttributeSet.h`; a module that uses them only in `.cpp` files lists them as private. The
  Build.cs forms are `unreal-modules-build` → `reference/build-cs.md`.
- A missing module shows as a compile error on the first ability-system header or a link error
  on the first ability-system symbol. `scripts/gas_check.py` reads includes against Build.cs.

## 2. Owner and avatar

`InitAbilityActorInfo(AActor* InOwnerActor, AActor* InAvatarActor)` tells the component who it
belongs to and what it acts on. The **owner** is the actor that logically owns the component; the
**avatar** is the physical actor in the world, usually a pawn, and may be the owner itself.
`GetOwnerActor()` and `GetAvatarActor()` read them back; an ability reads the avatar with
`GetAvatarActorFromActorInfo()`.

| | On the player state | On the pawn |
|---|---|---|
| owner / avatar | `ACourierPlayerState` / `ACourierCharacter` | the pawn / the pawn |
| survives a respawn | yes: attributes, granted abilities and lasting effects stay | no: a new pawn starts empty |
| replicates to | every client (a player state replicates to all) | the clients the pawn is relevant to |
| suits | player couriers whose stamina and abilities outlive a fall | sentries, pickups, anything that resets with its body |
| first initialisation, server | `ACourierCharacter::PossessedBy` (server or standalone only) | `PossessedBy`, or `BeginPlay` with `HasAuthority()` for a pawn no player possesses |
| first initialisation, client | `ACourierCharacter::OnRep_PlayerState` | where the avatar becomes known on that machine: `PawnClientRestart` or `OnRep_Controller` on the owning client |
| after a respawn | call it again with the new pawn as avatar (the owner is unchanged) | the new pawn initialises its own component |

Rule: call `InitAbilityActorInfo` on **every machine** whenever the owner or the avatar changes,
before an ability or an effect touches the avatar there. The pages do not pick a placement for
you; the table is the trade.

Any actor that the ability system must find (an effect's target, an ability's avatar) exposes the
component through `IAbilitySystemInterface` (`#include "AbilitySystemInterface.h"`):
`UAbilitySystemComponent* GetAbilitySystemComponent() const`. With the component on the player
state, implement it on both the player state (returns its own) and the character (returns the
player state's), so lookups from either actor succeed.

## 3. The player-state version, in code

Lines to add to the courier's classes (the classes themselves are `unreal-gameplay-framework`'s
templates; these are additions, not second copies):

```cpp
// CourierPlayerState.h: add IAbilitySystemInterface to the bases
#include "AbilitySystemInterface.h"
class UAbilitySystemComponent;
class UCourierAttributeSet;

class COURIERRUN_API ACourierPlayerState : public APlayerState, public IAbilitySystemInterface
{
	// ... existing members ...
public:
	ACourierPlayerState();
	virtual UAbilitySystemComponent* GetAbilitySystemComponent() const override { return AbilitySystem; }

protected:
	UPROPERTY(VisibleAnywhere, Category = "Courier")
	TObjectPtr<UAbilitySystemComponent> AbilitySystem;

	UPROPERTY()
	TObjectPtr<UCourierAttributeSet> Attributes;
};

// CourierPlayerState.cpp
#include "AbilitySystemComponent.h"
#include "CourierAttributeSet.h"

ACourierPlayerState::ACourierPlayerState()
{
	AbilitySystem = CreateDefaultSubobject<UAbilitySystemComponent>(TEXT("AbilitySystem"));
	AbilitySystem->SetIsReplicated(true);
	AbilitySystem->SetReplicationMode(EGameplayEffectReplicationMode::Mixed);

	// Created here, while GetAbilitySystemComponent() already returns the component: it registers itself.
	Attributes = CreateDefaultSubobject<UCourierAttributeSet>(TEXT("Attributes"));
}
```

```cpp
// CourierCharacter.cpp
#include "AbilitySystemComponent.h"
#include "CourierPlayerState.h"
#include "GameplayAbilitySpec.h"
#include "VaultAbility.h"

void ACourierCharacter::PossessedBy(AController* NewController)
{
	Super::PossessedBy(NewController);

	if (ACourierPlayerState* Courier = GetPlayerState<ACourierPlayerState>())
	{
		UAbilitySystemComponent* Abilities = Courier->GetAbilitySystemComponent();
		Abilities->InitAbilityActorInfo(Courier, this);
		if (!Abilities->FindAbilitySpecFromClass(UVaultAbility::StaticClass()))
		{
			Abilities->GiveAbility(FGameplayAbilitySpec(UVaultAbility::StaticClass(), 1, -1, this));
		}
	}
}

void ACourierCharacter::OnRep_PlayerState()
{
	Super::OnRep_PlayerState();

	if (ACourierPlayerState* Courier = GetPlayerState<ACourierPlayerState>())
	{
		Courier->GetAbilitySystemComponent()->InitAbilityActorInfo(Courier, this);
	}
}
```

Granting is in `PossessedBy` because only the server gives abilities; the `FindAbilitySpecFromClass`
test keeps a respawn from granting the vault twice to the same player-state component. In
`BP_CourierCharacter`, grant through a list (`TArray<TSubclassOf<UGameplayAbility>>`) instead of
naming each class in C++.

## 4. Replication mode

`SetReplicationMode(EGameplayEffectReplicationMode)` decides how much effect information travels:

| Mode | Sends | Use for |
|---|---|---|
| `Minimal` | minimal gameplay effect info to everyone | components no player owns: sentries, AI |
| `Mixed` | minimal to simulated proxies, full to the owner and autonomous proxies | player-controlled couriers |
| `Full` | full info to every client | small games where every client must see every effect in detail |

The attributes and tags that effects change replicate; the abilities and effects themselves do
not go to every client. For a component on a player state, Mixed sends the full effect
information to the player's own connection and keeps it minimal for everyone else.

Set the mode in the constructor. The component's actor must replicate (a player state and a
character do); a component on a custom actor needs `SetIsReplicated(true)` on the component and
`bReplicates = true` on the actor (`unreal-replication` → `reference/properties.md`).

## 5. Initialisation failures by symptom

| Symptom | Cause | Fix |
|---|---|---|
| `TryActivateAbility` returns false on the owning client and works on the server | the client never ran `InitAbilityActorInfo` (no `OnRep_PlayerState` call), so it has no avatar | add the client-side call (§3) |
| Works for the listen-server host only | the same, or the abilities were given on a client (only the server gives them) | init on both sides; give in `PossessedBy` |
| An ability crashes or returns early reading the avatar after a respawn | the component still points at the old pawn | call `InitAbilityActorInfo` again with the new pawn |
| `GetSet<UCourierAttributeSet>()` is null, or attributes read 0 | the set was created on another actor than the one whose `GetAbilitySystemComponent` returns the component, or created before the component existed | create it in the owner's constructor after the component (§3) |
| The owning client shows less about the effects on its own courier than the server knows | `Minimal` on a player's component | `Mixed` |
| Remote activation from the client never reaches the server | the component's actor is not owned by a locally controlled player, or `bAllowRemoteActivation` is false | keep the component on the player state or the possessed pawn; pass true |
| Every second activation fails | the ability never calls `EndAbility` and stays active | end it on every path (`reference/abilities-and-effects.md` §2) |
| Compile or link errors on `UAbilitySystemComponent`, `FGameplayTag` or `UGameplayTasksComponent` | a module missing from Build.cs, or the plugin disabled | §1; `scripts/gas_check.py` |
| Tags edited in `DefaultGameplayTags.ini` by hand are not found | the editor has not reloaded them | restart the editor (`reference/tags.md` §1) |
