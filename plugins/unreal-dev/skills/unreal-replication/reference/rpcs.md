# Remote procedure calls

An RPC is a function called on one machine and run on another. Use it for an event, not for
state: a client that joins later, or an actor that becomes relevant later, never receives an RPC
that was sent before (state goes in a replicated property, `reference/properties.md`).

## 1. Declaring one

```cpp
// ParcelComponent.h
UFUNCTION(Server, Reliable, WithValidation, BlueprintCallable, Category = "Courier")
void ServerDeliverParcel(int32 Count);

// ParcelComponent.cpp
bool UParcelComponent::ServerDeliverParcel_Validate(int32 Count)
{
	return Count > 0;
}

void UParcelComponent::ServerDeliverParcel_Implementation(int32 Count)
{
	// runs on the server
}
```

- The kind: `Server`, `Client` or `NetMulticast` (`Remote` also exists and is not available in
  Blueprint; the courier does not use it). Names start with `Server`, `Client` or `Multicast`, so
  a call site says where it runs.
- Callers call `ServerDeliverParcel(3)`. The `.cpp` defines `ServerDeliverParcel_Implementation`
  only: the generated code defines `ServerDeliverParcel` itself, and a hand-written definition of
  it collides with that one at build time.
- `WithValidation` adds `<Name>_Validate`: it returns `bool`, takes the same parameters, and runs
  on the server before the implementation. **Returning false disconnects the calling client.**
  Fail it only for input no honest client sends (a negative count); a rule that can fail in play
  (a courier hands in more than it carries) is handled in the implementation, as the template
  clamps to the carried count.
- The RPC is called from a replicating actor or component (`bReplicates = true`;
  `SetIsReplicatedByDefault(true)` for a component).

## 2. Where a call runs

| Kind | Called on the server | Called on the owning client | Called on any other client |
|---|---|---|---|
| `Server` | runs on the server | runs on the server | dropped |
| `Client` | runs on the owning client; on the server when no client owns the actor | runs on that client | runs on that client |
| `NetMulticast` | runs on the server and on every client the actor is relevant to | runs only on the caller | runs only on the caller |

"Owning" is the connection of the player controller at the top of the actor's owner chain
(`reference/ownership-and-relevancy.md` §2). A courier's client owns its player controller, the
pawn that controller possesses, and anything owned by those; it does not own a pickup in the
world, another courier's pawn, or the game state.

## 3. Reliability

| | `Unreliable` (the default when neither is written) | `Reliable` |
|---|---|---|
| Delivery | dropped when its packet is lost; no order | resent until acknowledged; later reliable calls wait; order kept |
| Cost | low | bandwidth, and a queue that can fill |
| Courier use | the collected burst, a footstep, anything repeated or cosmetic | handing parcels in, the "route complete" message |

A `Reliable` RPC bound to player input can overflow the queue when the key is pressed fast, and
one called every frame (from `Tick`) should be `Unreliable`. `scripts/rep_lint.py` warns on a
reliable RPC called from `Tick` or `TickComponent`, and notes every RPC that names no reliability.

## 4. The courier's calls

| Need | Call | Why this shape |
|---|---|---|
| The courier hands parcels in at the depot | `ServerDeliverParcel` on `UParcelComponent`, `Server, Reliable, WithValidation` | the component sits on the courier's pawn, so the courier's client owns it; it changes the score, so it must arrive |
| A parcel is collected | `AParcelPickup::TryCollect`, a plain function the server calls from its overlap | no client owns the pickup, so a client cannot call a Server RPC on it |
| Show the burst where the parcel was | `MulticastCollectedBurst`, `NetMulticast, Unreliable`, called by the server | cosmetic; a lost burst is harmless |
| Hide the collected parcel | the replicated `bCollected` and its repnotify | state: a client that joins later must see it gone |
| Tell one courier its route is complete | a `Client, Reliable` RPC on its player controller, called by the server (`ClientShowRouteComplete`, say) | one recipient, the controller's own client |

## 5. RPC mistakes by symptom

| Symptom | Cause | Fix |
|---|---|---|
| A Server RPC called on a client never runs on the server; no error | the calling client does not own the actor (a pickup, the game state, another courier) | route it through an owned actor: the pawn, a component on it, the player controller (`server-rpc-unowned` flags a game state) |
| The same, on an owned actor | the actor or the component does not replicate | `bReplicates = true`; `SetIsReplicatedByDefault(true)` (`not-replicating`) |
| A client is disconnected right after a call | `_Validate` returned false | validate impossible input only (§1) |
| Unresolved `_Implementation` or `_Validate` at link time | the definition is missing or misspelt | `rpc-no-implementation`, `rpc-no-validate` |
| A duplicate definition of the RPC itself | the `.cpp` defines `ServerDeliverParcel` | rename it to `ServerDeliverParcel_Implementation` (`rpc-body-defined`) |
| A multicast runs only on the machine that called it | it was called on a client | call it on the server |
| A multicast effect is missing for some players | unreliable and dropped, or the actor was not relevant to them | fine for cosmetics; use a property for anything that must be seen |
| A client RPC runs on the server | no client owns the actor | call it on an actor the target client owns |
| Rapid presses arrive late, or the reliable queue overflows | a reliable RPC per press or per frame | `Unreliable`, or send state instead of every press |
