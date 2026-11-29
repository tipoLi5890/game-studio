# Subsystems: services with an engine-managed lifetime

A subsystem is created and destroyed for you alongside the object it belongs to, so it is the
place for a service that would otherwise be a hand-made singleton. It is a `UObject`, not an
actor: it never replicates by itself.

## 1. The five kinds

| Base class | Include | Lives as long as | Get it from |
|---|---|---|---|
| `UEngineSubsystem` | | the engine (initialised after its module's startup) | `GEngine->GetEngineSubsystem<T>()` |
| `UEditorSubsystem` | | the editor (initialised after its module's startup, like an engine subsystem) | `GEditor->GetEditorSubsystem<T>()` |
| `UGameInstanceSubsystem` | `Subsystems/GameInstanceSubsystem.h` | the game instance: created after it, `Initialize` when it initialises, `Deinitialize` when it shuts down | `GameInstance->GetSubsystem<T>()` |
| `UWorldSubsystem` | `Subsystems/WorldSubsystem.h` | one `UWorld` | `GetWorld()->GetSubsystem<T>()` |
| `ULocalPlayerSubsystem` | | one local player | `LocalPlayer->GetSubsystem<T>()` |

Editor Python reaches the first two with `unreal.get_engine_subsystem(...)` and
`unreal.get_editor_subsystem(...)` (`unreal-editor-python` → `reference/unreal-module.md`).

Every subsystem overrides the same pair:

```cpp
virtual void Initialize(FSubsystemCollectionBase& Collection) override;
virtual void Deinitialize() override;
```

A world subsystem also has `ShouldCreateSubsystem(UObject* Outer) const` (return false to skip
creation), `DoesSupportWorldType(const EWorldType::Type WorldType) const` (which kinds of world
get one), `PostInitialize()` and `OnWorldBeginPlay(UWorld& InWorld)` (the world has begun play).
`UTickableWorldSubsystem` is the variant that ticks.

## 2. Choosing the kind

| The service | Kind | Courier example |
|---|---|---|
| belongs to the loaded map, rebuilt with each map | world | `URouteSubsystem`: the map's drop points |
| survives map changes on this machine | game instance | the chosen outfit, matchmaking choices |
| one per local player (split screen) | local player | Enhanced Input's own subsystem is one |
| global to the process, editor or game | engine | rarely needed in game code |
| editor tooling only | editor | lives in the editor module (`CourierRunEditor`) |

## 3. Subsystems and the network

Each machine creates its own instances. The server's `URouteSubsystem` and a client's are two
different objects that happen to read the same map. Anything one machine decides and others must
see goes through a replicated actor: the game mode decides, writes into the game state or a
player state, and every machine's subsystem reads from there. A replicated property or an RPC
declared on a subsystem does nothing; `scripts/framework_check.py` fails on one.

## 4. The template

`templates/RouteSubsystem.h/.cpp` is a world subsystem with a small registry. A drop point actor
calls `RegisterDropPoint(this)` in its `BeginPlay` and `UnregisterDropPoint(this)` in its
`EndPlay`:

```cpp
// in the drop point's BeginPlay, after Super::BeginPlay()
if (URouteSubsystem* Route = GetWorld()->GetSubsystem<URouteSubsystem>())
{
	Route->RegisterDropPoint(this);
}
```

The registry holds `TArray<TObjectPtr<AActor>>` as a `UPROPERTY`, so the garbage collector sees
the references and clears them if a drop point is destroyed without unregistering.

The game instance class itself is set by `GameInstanceClass` in
`[/Script/EngineSettings.GameMapsSettings]` (`reference/spawn-flow.md` §1); a game instance
subsystem needs no such setting and is often the better place for the same service.
