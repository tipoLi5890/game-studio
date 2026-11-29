# Replicated properties

The server sends a replicated property's value to the clients; nothing travels the other way. A
property reaches the clients only when four pieces agree, and a missing piece is silent: the client
keeps its default value and no error names the cause.

## 1. The four pieces

| Piece | Where | The courier's parcel count (`templates/ParcelComponent.h/.cpp`) |
|---|---|---|
| The owner replicates | the constructor | a component: `SetIsReplicatedByDefault(true)`; an actor: `bReplicates = true` (`AParcelPickup`) |
| The specifier | the header | `UPROPERTY(ReplicatedUsing = OnRep_CarriedParcels, ...)`, or `UPROPERTY(Replicated, ...)` with no repnotify |
| The registration | `GetLifetimeReplicatedProps` | `Super::GetLifetimeReplicatedProps(OutLifetimeProps);` first, then `DOREPLIFETIME(UParcelComponent, CarriedParcels);` |
| The macros | the `.cpp` | `#include "Net/UnrealNetwork.h"` |

```cpp
// ParcelComponent.h
UPROPERTY(ReplicatedUsing = OnRep_CarriedParcels, BlueprintReadOnly, Category = "Courier")
int32 CarriedParcels = 0;

virtual void GetLifetimeReplicatedProps(TArray<FLifetimeProperty>& OutLifetimeProps) const override;

UFUNCTION()
void OnRep_CarriedParcels(int32 OldCarriedParcels);

// ParcelComponent.cpp
void UParcelComponent::GetLifetimeReplicatedProps(TArray<FLifetimeProperty>& OutLifetimeProps) const
{
	Super::GetLifetimeReplicatedProps(OutLifetimeProps);
	DOREPLIFETIME(UParcelComponent, CarriedParcels);
}
```

- The first argument of the macro is the class that declares the property, the second the
  property. A subclass registers only its own properties and leaves the rest to `Super::`.
- Put a replicated component on an actor that replicates too (a character does).
- A property registered for replication cannot be unregistered at run time: to stop sending it to
  some clients, choose a condition (§2).

## 2. Conditions

`DOREPLIFETIME_CONDITION(UParcelComponent, CarriedParcels, COND_OwnerOnly)` sends the property
only where the condition holds. `DOREPLIFETIME_WITH_PARAMS` takes the same choices in one
`FDoRepLifetimeParams` struct.

| Condition | Sent to |
|---|---|
| `COND_None` | every client the actor replicates to, whenever it changes (the plain `DOREPLIFETIME`) |
| `COND_InitialOnly` | only with the initial bunch, the first update a client receives for the actor |
| `COND_OwnerOnly` | only the actor's owner (`reference/ownership-and-relevancy.md` §2) |
| `COND_SkipOwner` | every connection except the actor's owner |
| `COND_SimulatedOnly` | simulated actors (simulated proxies) |
| `COND_AutonomousOnly` | only autonomous actors (the autonomous proxy) |
| `COND_SimulatedOrPhysics` | simulated actors, or actors that replicate physics |
| `COND_InitialOrOwner` | the initial bunch, or the actor's owner |
| `COND_ReplayOrOwner`, `COND_ReplayOnly`, `COND_SkipReplay` | the replay connection or the owner; the replay connection only; everyone but the replay connection |
| `COND_Never` | nobody |
| `COND_Custom` | no condition, but it can be toggled on or off |
| `COND_Dynamic` | always, until game code overrides the condition at run time |

Courier choices: the carried count goes to everyone (other couriers see a full bag); a private
route hint that only its courier reads is `COND_OwnerOnly`; a pickup's spawn variant that never
changes is `COND_InitialOnly`.

## 3. RepNotify

- Named `OnRep_` plus a name, declared with `UFUNCTION()`, and named in
  `ReplicatedUsing = OnRep_CarriedParcels`. It takes no parameter, or one of the property's type
  (by value or const reference) that holds the previous value.
- It runs on a client when a new value arrives. **It does not run on the server**, and a
  listen-server host is the server. So the server calls its own reaction after it writes: the
  template's `SetCarriedParcels` writes the value and calls `OnCarriedParcelsChanged`, and
  `OnRep_CarriedParcels` calls the same event on clients.
- Blueprint differs: a Blueprint `Set` node on a replicated variable calls that variable's
  Blueprint RepNotify on the machine that sets it.
- `DOREPLIFETIME_CONDITION_NOTIFY(..., COND_None, REPNOTIFY_Always)` runs the repnotify on every
  replication of the property; `REPNOTIFY_OnChanged` only when the property changes. The
  ability system's attributes use `REPNOTIFY_Always` (`unreal-gas` → `reference/attributes.md`).
- Read replicated state in the repnotify, not in `BeginPlay`: on a client, values and references
  can arrive after `BeginPlay` (`unreal-gameplay-framework` → `reference/actor-lifecycle.md`).

## 4. Components and other objects

- A `UActorComponent` sets `SetIsReplicatedByDefault(true)` in its constructor, or
  `SetIsReplicated(true)` at run time; `GetIsReplicated()` reads it back. Its properties and RPCs
  use the same four pieces as an actor's.
- A plain `UObject` replicates only as a replicated subobject of an actor (`ReplicateSubobjects`
  on the component or actor that carries it). Before writing one, prefer a component.
- `SetNetAddressable` marks a component as stably named: use it only when the component is
  named the same on the server and the clients. Components added in a C++ constructor are
  stably named already.

## 5. Writing on a client

A client that assigns a replicated property changes only its own copy: the server never learns
of it, and the next value the server sends replaces it. A change a player causes goes to the
server as a Server RPC (`reference/rpcs.md`), the server writes the property, and replication
brings it back to everyone, the caller included. Guard writes with `HasAuthority()` (an actor) or
`GetOwnerRole() == ROLE_Authority` (a component), as `AddParcel` does.

## 6. Property mistakes by symptom

| Symptom | Cause | Fix |
|---|---|---|
| Clients always show the default value; the server's is right | the property is not registered, has no specifier, or its actor or component does not replicate | §1; `scripts/rep_lint.py` reports `unregistered`, `not-replicated` and `not-replicating` |
| A compile error at the `DOREPLIFETIME` line | `Net/UnrealNetwork.h` not included in that `.cpp` | include it (`no-include`) |
| The base class's properties stopped replicating after an override | `Super::GetLifetimeReplicatedProps` not called | call it first (`no-super`) |
| The repnotify never runs on clients | it is not a `UFUNCTION()`, or `ReplicatedUsing` names another function | `repnotify-not-ufunction`, `repnotify-missing` |
| The host of a listen server sees no change; clients do | repnotifies do not run on the server | call the reaction where the server writes (§3) |
| A value arrives for one client and not another | the condition excludes the second (`COND_OwnerOnly` for a non-owner) | §2 |
| A client's own change appears, then reverts or never reaches the others | the client wrote the property | a Server RPC; the server writes (§5) |
| A value read in `BeginPlay` on a client is the default | it had not arrived yet | react in the repnotify (§3) |
| A replicated `UObject` member is always null on clients | a plain object does not replicate on its own | a component, or a replicated subobject (§4) |
