# From map load to a possessed courier, and across travel

The game mode drives every step on the server; clients learn the result through replication.
Each hook below is a `virtual` on `AGameModeBase` (`#include "GameFramework/GameModeBase.h"`)
unless it names another class; override it, call `Super::` first, and keep server-only work there.

## 1. Which game mode runs

Lowest to highest priority, so a later row wins:

1. `GlobalDefaultGameMode` in `[/Script/EngineSettings.GameMapsSettings]` of
   `Config/DefaultEngine.ini` (its server counterpart `GlobalDefaultServerGameMode` sits beside
   it):
   ```ini
   [/Script/EngineSettings.GameMapsSettings]
   GlobalDefaultGameMode="/Script/CourierRun.CourierRunGameMode"
   ```
2. The map's World Settings, GameMode Override (`Rooftops` can name a Blueprint child of
   `ACourierRunGameMode` that changes `ParcelsPerRoute`).
3. The `?game=` option of the map URL.
4. `+GameModeMapPrefixes` and `+GameModeClassAliases` in the same section.

The same section names `GameInstanceClass`, `GameDefaultMap` and `TransitionMap`. How the ini
stack resolves the section is `unreal-config-logs` → `reference/ini-stack.md`.

## 2. The game mode's default classes

`DefaultPawnClass` (`TSubclassOf< APawn >`), `PlayerControllerClass`, `PlayerStateClass`,
`GameStateClass`, `HUDClass` and `SpectatorClass` decide what each player gets. Set them in the
game mode's constructor (`templates/CourierRunGameMode.cpp`):

```cpp
DefaultPawnClass = ACourierCharacter::StaticClass();
PlayerControllerClass = ACourierPlayerController::StaticClass();
PlayerStateClass = ACourierPlayerState::StaticClass();
GameStateClass = ACourierRunGameState::StaticClass();
```

A Blueprint child of the game mode overrides any of them in its class defaults (Default Pawn
Class, Player Controller Class, Player State Class, Game State Class, HUD Class, Spectator
Class). Point `DefaultPawnClass` at `BP_CourierCharacter` there, not at the C++ class, when the
Blueprint sets the mesh and the input config. `GetDefaultPawnClassForController` chooses a
different pawn per controller.

## 3. The level starts (server)

- `InitGame` initialises the game.
- `InitGameState` sets the game state actor up with its defaults.
- `StartPlay` is the step that calls `BeginPlay` on the actors. `ACourierRunGameMode::StartPlay`
  fills `ParcelsOnRoute` after `Super::StartPlay()`.

## 4. A player joins (server, then client)

The hooks a joining player passes through, in order:

| Hook | What it does | Courier use |
|---|---|---|
| `PreLogin` | accepts or rejects the player | refuse when the route is full |
| `Login` | creates the player controller; `InitNewPlayer` customises the incoming player from URL options | read the chosen outfit in `InitNewPlayer` |
| `PostLogin` | runs after a successful login; `OnPostLogin` is its last step before the player spawns | greet, assign a start depot |
| `HandleStartingNewPlayer` | signals that the player is ready to enter the game | start the route when enough couriers joined |
| `RestartPlayer` | tries to spawn the player's pawn at the start `FindPlayerStart` returns (`ChoosePlayerStart` picks one; `PlayerCanRestart` gates it) | the depot's start spots |
| `SpawnDefaultPawnFor` | spawns the pawn during `RestartPlayer` when a start spot is used (`SpawnDefaultPawnAtTransform` for a transform) | a different body per team |
| `APawn::PossessedBy` | the controller possesses the pawn; server (or standalone) only | grant abilities, server-side set-up |
| `APawn::SetupPlayerInputComponent` | the possessing player controller binds input | `unreal-enhanced-input` |

On the owning client the same possession arrives by replication:

| Hook | Where it runs |
|---|---|
| `APawn::OnRep_Controller` | when the controller reference replicates |
| `APawn::NotifyControllerChanged` | on the server and the owning client when the controller changes |
| `APlayerController::AcknowledgePossession` | on the client, local pawn set-up after possession |
| `APawn::PawnClientRestart` | on the owning client when the pawn restarts (calls `Restart`) |
| `APawn::OnRep_PlayerState` | when the pawn's player state reference replicates |
| `APlayerState::ClientInitialize` | called by the controller when its player state first replicates |

Rule: anything that needs the player state on a client waits for `OnRep_PlayerState`; anything
that must happen once per possession on the server goes in `PossessedBy`. Neither replaces the
other. `Logout` runs when a controller with a player state leaves.

A respawn is `RestartPlayer` again: a new pawn, the same controller and player state.

## 5. Travel to the next route

`UWorld::ServerTravel` (server only) moves the server to a new map and the connected clients
follow; `APlayerController::ClientTravel` moves one client. With
`AGameModeBase::bUseSeamlessTravel` true, the server loads the next map through the transition
map (`TransitionMap` in the maps settings; empty means an empty map) without disconnecting
anyone.

What survives a **seamless** travel: the game mode during the transition (a new game mode runs
the next map, and `PostSeamlessTravel` runs on that new one), the actors the game mode adds in
`GetSeamlessTravelActorList`, controllers that have a valid player state, all player
controllers on the server, local player controllers on each machine and the actors they add in
`APlayerController::GetSeamlessTravelActorList`. The game state and the pawns are not on that
list. `HandleSeamlessTravelPlayer` reinitialises each player who came through, and
`SwapPlayerControllers` swaps a connection's player controllers during seamless travel.

A player's data crosses through the player state's copy hooks: `SeamlessTravelTo(NewPlayerState)`
copies what should persist into the new player state, and `CopyProperties` copies what an
inactive player state keeps. `ACourierPlayerState` copies `ParcelsDelivered` in both.

A **non-seamless** travel happens on the first map load, on a client's first connection to a
server, and when a multiplayer game ends to start a new one; `UEngine::Browse` is always
non-seamless. Across it, the game instance (and its subsystems) is what carries data over.

Check travel in a standalone run with several processes, not only in the editor's play mode
(`unreal-replication` → `reference/ownership-and-relevancy.md` §6).
