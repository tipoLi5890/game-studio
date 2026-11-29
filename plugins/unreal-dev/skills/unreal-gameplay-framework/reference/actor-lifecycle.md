# The actor lifecycle: what runs when, and what belongs in each step

An actor reaches `BeginPlay` by one of four paths, and leaves by one. Code that runs too early
reads nothing (no world, no components, no controller); code that runs on the wrong path never
runs at all for actors placed in the map.

## 1. The four ways in

**Spawned at runtime** (`UWorld::SpawnActor`):
`PostSpawnInitialize` → `PostActorCreated` → `ExecuteConstruction` → `OnConstruction` →
`PostActorConstruction` → `PreInitializeComponents` → `UActorComponent::InitializeComponent`
(each component) → `PostInitializeComponents` → `UWorld::OnActorSpawned` → `BeginPlay`.

**Spawned deferred** (`UWorld::SpawnActorDeferred`): the chain stops after `PostActorCreated`;
the caller sets properties, then `AActor::FinishSpawning` resumes it at `ExecuteConstruction`.
Use it when `OnConstruction` or `BeginPlay` must see a value the spawner decides (the parcel kind
of a pickup).

**Loaded with the map**: `PostLoad` → `UAISystemBase::InitializeActorsForPlay` →
`ULevel::RouteActorInitialize` → `PreInitializeComponents` → `InitializeComponent` →
`PostInitializeComponents` → `BeginPlay`.

**Play in Editor**: `UObject::PostDuplicate` (the editor world is duplicated) →
`InitializeActorsForPlay` → `RouteActorInitialize` → the same component and `BeginPlay` steps.

A map-placed actor never runs `PostActorCreated` or `OnConstruction` at load time in a game: put
nothing there that gameplay needs.

## 2. The way out

`AActor::Destroy` (or another end, below) → `EndPlay` → `OnDestroyed` (legacy) → the actor is
marked for removal; later the garbage collector runs `UObject::BeginDestroy`,
`IsReadyForFinishDestroy` and `FinishDestroy`. `EndPlay` runs for an explicit destroy, the end of
a Play in Editor session, a level transition, a streaming level unloading, an expired lifespan and
the application shutting down. So `EndPlay` is the one place for cleanup that must always happen
(leave the route subsystem, clear timers), and it must not assume the world will go on.

References held in a `UPROPERTY` to a destroyed actor are cleared; a raw pointer that is not a
`UPROPERTY` is not (`unreal-cpp-reflection` → `reference/garbage-collection.md`).

## 3. What belongs where

| Step | Use it for | Never |
|---|---|---|
| constructor | default values, `CreateDefaultSubobject` components, `bReplicates`, default classes | the world, other actors, the controller, a player; any `NewObject` of gameplay state |
| `OnConstruction` | shaping the actor from its properties when it is constructed (a ramp's length) | gameplay state, anything a client depends on |
| `PostInitializeComponents` | wiring between this actor's own components | other actors, which may not exist yet |
| `BeginPlay` | gameplay start: register with a subsystem, read the world, start timers | another actor's `BeginPlay` results; replicated values on a client (they may arrive later) |
| `Tick` | per-frame work that cannot be an event | anything that can wait for an event, an OnRep or a timer |
| `EndPlay` | unregister, stop timers, release what `BeginPlay` took | spawning new actors into a world that is going away |

A component has its own pair: `InitializeComponent` (only when `bWantsInitializeComponent` is
set) and `BeginPlay`.

## 4. Network timing on top of the lifecycle

On a client, a replicated actor is created when the server's copy reaches it and runs its own
`BeginPlay`; its replicated properties and references (its owner, its player state, its
controller) may arrive after that. So:

- read replicated state in its repnotify, not in `BeginPlay` (`unreal-replication` →
  `reference/properties.md`);
- a pawn's controller and player state come through `OnRep_Controller` and `OnRep_PlayerState`
  (`reference/spawn-flow.md` §4);
- `BeginPlay` runs on every machine where the actor exists; guard server-only work with
  `HasAuthority()`.

## 5. Courier examples

- A drop point registers with `URouteSubsystem` in `BeginPlay` and unregisters in `EndPlay`, so a
  streamed-out rooftop removes its drop points and a streamed-in one adds them again.
- A parcel pickup spawned by the depot uses `SpawnActorDeferred`, sets its parcel kind, then
  `FinishSpawning`, so its `BeginPlay` already knows what it is.
- The courier's carried-parcels component is created with `CreateDefaultSubobject` in the
  constructor and starts replicating there; it never looks for its owner's controller before
  `BeginPlay`.
