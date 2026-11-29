# Notifies and notify states

> Part of the `unreal-animation` skill. A notify is an event on a frame of a clip or montage; a
> notify state spans frames, with a begin, a tick and an end. `UParcelGrabNotify` marks the frame
> the courier's hand closes on the parcel; `UVaultWindowNotifyState` the frames of the vault in
> which the next move may chain in.

## 1. The kinds

| Kind | Use |
|---|---|
| Notify, a C++ or Blueprint `UAnimNotify` | one event at a frame: the grab |
| Notify State, a `UAnimNotifyState` | begin once, tick throughout, end once: a window |
| Skeleton Notify | a named notify saved on the Skeleton asset, an event in the Animation Blueprint |
| Montage Notify, Montage Notify Window | in a montage: an event at its keyframe; Begin and End at the window's ends |
| Sound, Particle Effect, Timed Niagara Effect, Sync Marker, Disable Root Motion | the editor's other kinds; the courier's game logic uses none of them |

Game logic that C++ owns goes in a C++ class; a one-off reaction (a footstep sound) can stay a
built-in kind on the clip.

## 2. A notify in C++

```cpp
void UParcelGrabNotify::Notify(USkeletalMeshComponent* MeshComp, UAnimSequenceBase* Animation,
	const FAnimNotifyEventReference& EventReference)
{
	Super::Notify(MeshComp, Animation, EventReference);
	if (!MeshComp)
	{
		return;
	}
	if (UCourierAnimInstance* Courier = Cast<UCourierAnimInstance>(MeshComp->GetAnimInstance()))
	{
		Courier->HandleParcelGrab();
	}
}
```

- `virtual void Notify(USkeletalMeshComponent* MeshComp, UAnimSequenceBase* Animation, const
  FAnimNotifyEventReference& EventReference)` in `Animation/AnimNotifies/AnimNotify.h`; the
  Blueprint override is `Received_Notify`, and `GetNotifyName` names it in the editor.
- Reach the character through the mesh the call passes in (`GetAnimInstance()`, a `Cast`) and
  keep the state there, on the anim instance or the character.
- The grab itself (attaching `SM_Parcel` to the hand socket) is game code reached from
  `HandleParcelGrab`: the Blueprint event `OnParcelGrabbed` or the courier's own code
  (`unreal-rigged-character` → `reference/sockets.md`).

## 3. A notify state in C++

```cpp
void UVaultWindowNotifyState::NotifyBegin(USkeletalMeshComponent* MeshComp, UAnimSequenceBase* Animation,
	float TotalDuration, const FAnimNotifyEventReference& EventReference)
{
	Super::NotifyBegin(MeshComp, Animation, TotalDuration, EventReference);
	SetCourierVaultWindow(MeshComp, true);
}
```

`NotifyBegin(MeshComp, Animation, TotalDuration, EventReference)`,
`NotifyTick(MeshComp, Animation, FrameDeltaTime, EventReference)` and
`NotifyEnd(MeshComp, Animation, EventReference)`, in `Animation/AnimNotifies/AnimNotifyState.h`.
The window is a flag on the anim instance, set on begin and cleared on end; the instance clears it
again when the vault montage ends, interrupted or not (`reference/montages.md` §3). Input code asks
`IsVaultWindowOpen()` before it chains the next move.

## 4. Trigger settings on each notify

| Setting | Means |
|---|---|
| Notify Trigger Chance | 0 never fires, 1 always |
| Trigger Weight Threshold | the weight (0 to 1) the animation needs to fire it; only when it is blended with another |
| Montage Tick Type | Queued: less precise, asynchronous, cheaper. Branching Point: precise, synchronous, costlier |
| the preview setting | lets the notify fire while previewing in the editor, without changing gameplay |

Use Branching Point for a notify whose frame decides game state (the grab, a window that gates
input); Queued for cosmetic events.

## 5. Montage notifies

A montage also takes the Montage Notify and Montage Notify Window kinds, and the anim instance
carries `OnPlayMontageNotifyBegin` (`FPlayMontageAnimNotifyDelegate`), the delegate named for
montage notifies. The courier uses its own notify classes instead, so the same grab works on a
plain clip as on a montage.

## 6. From the symptom

| You see | Cause | Fix |
|---|---|---|
| The grab never happens | the clip blends in under the Trigger Weight Threshold, or Notify Trigger Chance is below 1 | lower the threshold for that notify; chance 1 |
| The grab fires a frame late, or after the montage moved on | Queued tick on a state-deciding notify | Branching Point |
| The vault window stays open after an interrupted vault | the window was cleared only by `NotifyEnd` | clear it on `OnMontageEnded` too (the template does) |
| The notify fires in the clip editor and touches nothing | another anim instance there: the cast fails | expected; the cast guard is the point |
