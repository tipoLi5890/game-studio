# Which class owns what

Every gameplay class answers three questions differently: **on which machines does it exist,
does it replicate, and how long does it live**. Put a piece of state where all three answers fit,
and most "it works for the host only" and "it resets after respawn" bugs never happen.

## 1. The map

| Class (courier template) | Exists on | Replicates | Lives | Holds |
|---|---|---|---|---|
| `UGameInstance` (`#include "Engine/GameInstance.h"`) | each machine, one per running game | no | from game creation until the game instance shuts down, across level loads | settings, the chosen courier, session choices |
| `AGameModeBase` / `AGameMode` (`ACourierRunGameMode`) | the server only | no; clients cannot read its variables | one per loaded level | rules, spawn decisions, anything a client must not know |
| `AGameStateBase` / `AGameState` (`ACourierRunGameState`) | the server and every client | yes, to all clients | one per loaded level | what every machine knows about the match: `ParcelsOnRoute`, `PlayerArray` |
| `APlayerState` (`ACourierPlayerState`) | the server and every client | yes | one per player per level; outlives the pawn | one player's public record: `ParcelsDelivered`, name, score |
| `APlayerController` (`ACourierPlayerController`) | the server and that player's own machine | to its owning client | one per player connection | the link between a human and a pawn: possession, view, local UI |
| `APawn` / `ACharacter` (`ACourierCharacter`) | the server and the clients it is relevant to | yes (a `ACharacter` brings movement, capsule and mesh) | one per life: a respawn is a new pawn | the body: movement, what it carries right now |
| `UWorldSubsystem` (`URouteSubsystem`) | each machine, one per world | no | the lifetime of one `UWorld` | per-map bookkeeping each machine keeps for itself |
| `UGameInstanceSubsystem` | each machine | no | with the game instance | services that survive a map change |
| `ULocalPlayerSubsystem` | each machine, per local player | no | with that local player | per-player local services (Enhanced Input's subsystem is one) |

Notes that decide placement:

- The game mode is the rule-keeper and exists only on the server. `UWorld::GetAuthGameMode()`
  returns it there during play and null on a client. A client that needs a rule's result reads it
  from the game state or a player state.
- `APlayerState::GetPlayerController()` is null for remote players: a client has only its own
  controller. Anything other players must see about a player belongs on its player state.
- A subsystem is a `UObject`, not an actor; a `UObject` replicates only as a replicated
  subobject of an actor, so a subsystem never sends anything to another machine by itself.
- A game mode derived from `AGameMode` (match states, `StartMatch`, `EndMatch`) should be used
  with a game state derived from `AGameState`. The courier route needs no match states and uses
  `AGameModeBase` with `AGameStateBase`.

## 2. Where a piece of state lives

| The state | Home | Courier example |
|---|---|---|
| Every machine must see it and it is about the match | game state | parcels left at the depot |
| Other machines see it, it is about one player, it must survive the pawn dying | player state | parcels delivered |
| It is about the body and may reset on respawn | the pawn or a component on it | parcels carried right now (`unreal-replication` ships that component) |
| Only the server may know or decide it | game mode | how many parcels a route starts with, spawn choice |
| Only this machine needs it (HUD, camera, menu) | the local player controller, or a local player subsystem | the delivery prompt |
| It must survive a map change on this machine | the game instance or a game instance subsystem | the chosen courier outfit |
| It belongs to the loaded map and nobody else needs it | a world subsystem | the map's drop points |
| It must survive a seamless travel per player | the player state, copied on travel (`reference/spawn-flow.md` §5) | delivered count across routes |

A replicated value is written on the server. The game mode writes into the game state and the
player states; clients ask the server through an RPC on something they own (their controller,
their pawn or a component of it): `unreal-replication` → `reference/rpcs.md`.

## 3. Classic misplacements, by symptom

| Symptom | Cause | Fix |
|---|---|---|
| A client reads a game-mode variable as zero, or `GetAuthGameMode()` returns null in client code | the game mode exists on the server only | move the value to the game state (shared) or a player state (per player) and replicate it |
| The score resets when the courier falls off a roof | it lives on the pawn; a respawn is a new pawn | move it to the player state |
| The score is gone after the next route loads | a non-seamless travel started fresh player states, or the player state's members are not copied on seamless travel | turn on `bUseSeamlessTravel` and copy the members in `SeamlessTravelTo` and `CopyProperties` (the template does both), or keep it in the game instance |
| A value set on the game instance never reaches the other players | the game instance is not replicated | put shared values on the game state or a player state |
| On a client, another player's controller is null | a client has only its own controller | read the other player's player state (`PlayerArray` on the game state) |
| A Server RPC on the game state never runs | no client owns the game state, and a client's Server RPC on an actor it does not own is dropped | put the RPC on the player controller, the pawn or a component of either |
| A world subsystem shows different numbers on each machine | each machine has its own instance; it does not replicate | replicate through an actor (game state, player state) and let the subsystem read it |
| In a pawn's `BeginPlay` on a client, `GetPlayerState()` is null | the player state arrives by replication, at its own time | do player-state work in `OnRep_PlayerState` (client) and `PossessedBy` (server) |
| The project's default game mode is ignored on one map | the map's World Settings GameMode Override, a map prefix or `?game=` wins | follow the priority in `reference/spawn-flow.md` §1 |
| Match-state calls on an `AGameMode` misbehave | it is paired with an `AGameStateBase` game state | derive the game state from `AGameState` |
| A constructor that reads the world or another actor crashes or reads nothing | the constructor builds the class default object; no world exists | set defaults there, and read the world in `BeginPlay` (`reference/actor-lifecycle.md`) |

`scripts/framework_check.py` finds the misplacements that show in the code: replicated members or
RPCs on a game mode, a game instance or a subsystem; a default-class slot given a class of the
wrong kind; an `AGameMode` with a base game state; player-state members that nothing copies on
travel.
