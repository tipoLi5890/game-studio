# Montages, sections and root motion

> Part of the `unreal-animation` skill. A one-off action (the vault, a parcel grab) plays as an
> Animation Montage through a slot of the AnimGraph; `UCourierAnimInstance::PlayVault` plays
> `AM_Vault` and hears when it ends. Root motion, which decides whether a clip moves the courier,
> is the second half of this file.

## 1. The montage and its slot

- **A montage plays only through a slot.** The AnimGraph of `ABP_Courier` needs a Slot node for
  the montage's slot, placed where the montage's pose should override the locomotion pose. Every
  skeleton starts with the slot `DefaultSlot` in the group `DefaultGroup`.
- **Slot groups.** One montage may play on several slots of one group; a montage started on a slot
  of a group already running one stops the running one. Keep an upper-body grab and a full-body
  vault in slots of the groups that should interrupt each other.
- **Sections.** A montage's sections play in any order, set in the Montage Sections panel or jumped
  to at runtime (`Montage_JumpToSection`). The vault might be `Start`, `Loop` over a wide gap,
  `Land`.

## 2. Playing one from C++

```cpp
float UCourierAnimInstance::PlayVault()
{
	if (!VaultMontage)
	{
		return 0.f;
	}
	return Montage_Play(VaultMontage, 1.f, EMontagePlayReturnType::MontageLength, 0.f, true);
}
```

| Call | Signature, in brief |
|---|---|
| `UAnimInstance::Montage_Play` | `(UAnimMontage* MontageToPlay, float InPlayRate, EMontagePlayReturnType ReturnValueType, float InTimeToStartMontageAt, bool bStopAllMontages)`; the length in seconds, `0.f` when it did not play |
| `EMontagePlayReturnType` | `MontageLength`, or `Duration` (the length divided by the play rate) |
| `UAnimInstance::Montage_Stop` | `(float InBlendOutTime, const UAnimMontage* Montage)` |
| `UAnimInstance::Montage_JumpToSection` | `(FName SectionName, const UAnimMontage* Montage)` |
| `UAnimInstance::Montage_IsPlaying` | `(const UAnimMontage* Montage) const` |
| `ACharacter::PlayAnimMontage` | `(class UAnimMontage* AnimMontage, float InPlayRate, FName StartSectionName)`; the length, `0.f` when it fails |

Pass every argument: the pages show no defaults. A return of `0.f` is a montage that did not play;
treat it as the failure it is. `UAnimMontage` is in `Animation/AnimMontage.h`; `HasRootMotion()`
and `GetNumSections()` read the asset.

A montage played from a gameplay ability (the vault as `GA_Vault`): `unreal-gas`.

## 3. Hearing the end

```cpp
void UCourierAnimInstance::NativeBeginPlay()
{
	Super::NativeBeginPlay();
	OnMontageEnded.AddDynamic(this, &UCourierAnimInstance::HandleMontageEnded);
}

void UCourierAnimInstance::HandleMontageEnded(UAnimMontage* Montage, bool bInterrupted)  // a UFUNCTION()
{
	if (Montage != VaultMontage)
	{
		return;
	}
	bVaultWindowOpen = false;
	OnVaultEnded(bInterrupted);
}
```

- `OnMontageEnded` (`FOnMontageEndedMCDelegate`) fires when a montage ends, finished or
  interrupted. Its neighbours on the anim instance are `OnMontageBlendingOut`
  (`FOnMontageBlendingOutStartedMCDelegate`) and `OnMontageStarted` (`FOnMontageStartedMCDelegate`).
- They are dynamic multicast delegates: `AddDynamic(this, &Class::Function)` finds the handler by
  name, so it must be a `UFUNCTION()` with the delegate's parameters, `(UAnimMontage* Montage, bool
  bInterrupted)`. Bind once (`NativeBeginPlay`), not on every update; `RemoveDynamic` unbinds.
- The delegate fires for every montage on the instance: compare the montage before acting.
- An interrupted montage may end inside a notify window: reset the window's flag on the end as well.

## 4. Root motion

Root motion is the travel on the skeleton's root bone, applied to the character instead of played
in place. The asset side's Unreal export keeps a vault's travel on its root (the trajectory bone,
the role map's `Root`) and leaves the switch to the engine (the FBX for Unreal in
`blender-retarget` (`game-assets` plugin) → `reference/engine-handoff.md`): check which bone the
imported skeleton's root is before relying on it.

| Where | Setting | Values |
|---|---|---|
| each Animation Sequence (Asset Details) | Enable Root Motion | on for a clip that should move the courier |
| | Root Motion Root Lock | Ref Pose, Anim First Frame, Zero |
| | Force Root Lock, Use Normalized Root Motion Scale | |
| `ABP_Courier`'s class defaults | Root Motion Mode (`RootMotionMode`, `ERootMotionMode::Type`) | see below |

| `ERootMotionMode::Type` (`Animation/AnimEnums.h`) | Means |
|---|---|
| `NoRootMotionExtraction` | the root's motion stays in the animation |
| `IgnoreRootMotion` | extracted, not applied |
| `RootMotionFromEverything` | from every animation that contributes; not for network multiplayer |
| `RootMotionFromMontagesOnly` | from montages only; suitable for network multiplayer |

For a networked courier keep root motion in montages: root motion replicates through montages,
while the Play Montage node itself is replicated by hand with an RPC (`unreal-replication`). While
the character walks or falls the vertical part of root motion is ignored and gravity applies;
flying applies all of it.

Setting the clip flag by script, after the clips are imported:

```python
import unreal

for path in ['/Game/CourierRun/Characters/vault']:
    clip = unreal.load_asset(path)
    clip.set_editor_property('enable_root_motion', True)
    unreal.EditorAssetLibrary.save_loaded_asset(clip, False)
```

The Python names are `enable_root_motion`, `root_motion_root_lock`, `force_root_lock` and
`use_normalized_root_motion_scale` on `unreal.AnimSequence`.

## 5. From the symptom

| You see | Cause | Fix |
|---|---|---|
| `PlayVault` returns 0 | no `VaultMontage` set, or the montage could not play | set it in `ABP_Courier`'s class defaults; check its skeleton is `SK_Courier` |
| `PlayVault` returns a length and the courier's pose does not change | no Slot node for the montage's slot in the AnimGraph | add the Slot node on the path to the output |
| The vault plays and the courier leaves the capsule, then snaps back | root motion is in the clip but not applied | Enable Root Motion on the clip, and a Root Motion Mode that takes it |
| The vault's climb does not rise while it walks | the vertical part is ignored while walking or falling | a flying movement mode for that section, or the climb's height from the movement code |
| The grab stops the vault | both montages are in one slot group | separate groups when they should overlap |
| The end handler runs for the wrong montage | it does not compare the montage | §3 |
