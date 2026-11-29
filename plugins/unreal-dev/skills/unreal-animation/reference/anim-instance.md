# The anim instance: C++ under the Animation Blueprint

> Part of the `unreal-animation` skill. An Animation Blueprint is a graph on top of a
> `UAnimInstance`. `templates/CourierAnimInstance.h/.cpp` is the courier's: C++ gathers and derives
> the values, `ABP_Courier` draws the poses from them.

## 1. Who is what

| Piece | Here |
|---|---|
| `UCourierAnimInstance` (`Animation/AnimInstance.h`) | the C++ parent class: the update code and the values the graph reads |
| `ABP_Courier` | an Animation Blueprint whose Parent Class is `UCourierAnimInstance`: the AnimGraph (poses, blends, the montage slot) and the EventGraph (Blueprint reactions) |
| `SKM_Courier` on `ACourierCharacter`'s mesh component | its Anim Class is `ABP_Courier` |
| Template Animation Blueprints, Animation Blueprint Linking (Linked Anim Instances) | the engine's other forms of Animation Blueprint; the courier uses neither |

The courier character itself is `unreal-gameplay-framework`'s; the module's build file (it lists
`Engine`) is `unreal-modules-build`'s. Copy the six template files into `Source/CourierRun/`
together: the notifies include `CourierAnimInstance.h` by name.

## 2. The update points

| Override | When | The courier's |
|---|---|---|
| `NativeInitializeAnimation()` | the instance is set up | resets every value |
| `NativeBeginPlay()` | play begins | binds `OnMontageEnded` once |
| `NativeUpdateAnimation(float DeltaSeconds)` | each update; the place to gather data | copies the pawn's velocity and whether it is falling |
| `NativeThreadSafeUpdateAnimation(float DeltaSeconds)` | each update, on a worker thread, just before the graph update; the place for the bulk of the work | derives ground speed and moving from the copies |
| `NativeUninitializeAnimation()` | the instance is torn down | nothing to undo |

Each override calls `Super::` first. The Blueprint counterparts are the events
`BlueprintInitializeAnimation`, `BlueprintThreadSafeUpdateAnimation` and `BlueprintBeginPlay`.

## 3. Gather, then derive

```cpp
void UCourierAnimInstance::NativeUpdateAnimation(float DeltaSeconds)
{
	Super::NativeUpdateAnimation(DeltaSeconds);
	APawn* Pawn = TryGetPawnOwner();
	if (!Pawn)
	{
		return;
	}
	Velocity = Pawn->GetVelocity();                 // a copy, for the worker thread
	if (ACharacter* Character = Cast<ACharacter>(Pawn))
	{
		bIsFalling = Character->GetCharacterMovement()->IsFalling();
	}
}

void UCourierAnimInstance::NativeThreadSafeUpdateAnimation(float DeltaSeconds)
{
	Super::NativeThreadSafeUpdateAnimation(DeltaSeconds);
	GroundSpeed = Velocity.Size2D();
	bIsMoving = GroundSpeed > MovingThreshold;
}
```

- **Read the pawn only in `NativeUpdateAnimation`.** The thread-safe update runs on a worker
  thread: it reads the plain copies the gather step made, never an actor, a component or a
  `TObjectPtr` member (object pointers are not for worker threads unless the object is rooted).
- **`TryGetPawnOwner()` can be null**: a mesh with no pawn, the clip editor's preview among them.
  Every read guards it.
- **The graph reads values, not functions with side effects.** `GroundSpeed`, `bIsMoving`,
  `bIsFalling` and `IsVaultWindowOpen()` are `BlueprintReadOnly` / `BlueprintPure`, so the
  AnimGraph's blend spaces and transitions read the same value the C++ computed this update.
- **Tuning stays in the Blueprint.** `MovingThreshold` and `VaultMontage` are `EditDefaultsOnly`:
  set in `ABP_Courier`'s class defaults, never typed into the C++.

## 4. What else the graph holds

- The montage slot: a Slot node in the AnimGraph (`reference/montages.md`).
- Physics-based secondary motion for the hood and bag: AnimDynamics or RigidBody nodes, one per
  spring chain (`unreal-rigged-character` → `reference/secondary-motion.md`).
- Root Motion Mode, in the class defaults (`reference/montages.md`, root motion).

## 5. From the symptom

| You see | Cause | Fix |
|---|---|---|
| The graph's values never change in game | the mesh's Anim Class is not `ABP_Courier`, or `ABP_Courier`'s Parent Class is not `UCourierAnimInstance` | set both; compile the Blueprint |
| `bIsFalling` never turns true | the pawn is not an `ACharacter`, so the cast fails | the courier derives from `ACharacter` (`unreal-gameplay-framework`) |
| Values that are wrong now and then, or a crash in the animation update | the thread-safe update read an actor or component | move the read into `NativeUpdateAnimation` and copy the value |
| The clip editor crashes on the courier's clips | an override assumed a pawn | guard `TryGetPawnOwner()` |
