# Attribute sets and attributes

An attribute is a float with two values: the **base value**, which an effect's execution
(instant or periodic) changes for good, and the **current value**, which also counts the timed
effects active right now.
Attributes live in an attribute set (`UAttributeSet`, `#include "AttributeSet.h"`), and an
attribute set belongs to one ability system component.

## 1. Declaring an attribute

Each attribute is an `FGameplayAttributeData` that is a `UPROPERTY` (without it the ability system
cannot find the attribute), with four accessor macros written out:

```cpp
UPROPERTY(BlueprintReadOnly, ReplicatedUsing = OnRep_Stamina, Category = "Courier")
FGameplayAttributeData Stamina;
GAMEPLAYATTRIBUTE_PROPERTY_GETTER(UCourierAttributeSet, Stamina)   // GetStaminaAttribute()
GAMEPLAYATTRIBUTE_VALUE_GETTER(Stamina)                            // GetStamina()
GAMEPLAYATTRIBUTE_VALUE_SETTER(Stamina)                            // SetStamina(float)
GAMEPLAYATTRIBUTE_VALUE_INITTER(Stamina)                           // InitStamina(float)
```

The template (`templates/CourierAttributeSet.h/.cpp`) declares `Stamina` and `MaxStamina` this
way. Projects often wrap the four macros in one helper macro of their own; write it under the
project's own name, not a name borrowed from elsewhere.

## 2. Replicating an attribute

Three pieces, all required for each replicated attribute:

```cpp
// header
UFUNCTION()
virtual void OnRep_Stamina(const FGameplayAttributeData& OldStamina);

// .cpp
void UCourierAttributeSet::OnRep_Stamina(const FGameplayAttributeData& OldStamina)
{
	GAMEPLAYATTRIBUTE_REPNOTIFY(UCourierAttributeSet, Stamina, OldStamina);
}

void UCourierAttributeSet::GetLifetimeReplicatedProps(TArray<FLifetimeProperty>& OutLifetimeProps) const
{
	Super::GetLifetimeReplicatedProps(OutLifetimeProps);
	DOREPLIFETIME_CONDITION_NOTIFY(UCourierAttributeSet, Stamina, COND_None, REPNOTIFY_Always);
}
```

- The repnotify is a `UFUNCTION()` taking the old value, and its body calls
  `GAMEPLAYATTRIBUTE_REPNOTIFY` with the class, the attribute and that old value, so the
  component on the client learns of the change.
- `REPNOTIFY_Always` runs the repnotify on every update, not only when the value differs.
- The general property-replication rules (registration, conditions, repnotify on clients only)
  are `unreal-replication` → `reference/properties.md`; `scripts/gas_check.py` checks the three
  pieces for every attribute.

## 3. Clamping: two hooks for two values

| Hook | Called | Use |
|---|---|---|
| `PreAttributeChange(const FGameplayAttribute& Attribute, float& NewValue)` | just before any change to an attribute | clamp `NewValue` (Stamina to [0, MaxStamina]); no side effects here |
| `PostGameplayEffectExecute(const FGameplayEffectModCallbackData& Data)` (`#include "GameplayEffectExtension.h"`) | just after an effect **executes** and changes a base value; not when a timed effect is merely applied | clamp the base value with the setter; react to the final value (out of stamina) |

Inside `PostGameplayEffectExecute`, `Data.EvaluatedData.Attribute` names the attribute that
changed (compare it with `GetStaminaAttribute()`), `Data.EffectSpec` is the effect's spec and
`Data.Target` the component it applied to. Clamping is not built in: a data table's Min and Max
columns do not clamp.

## 4. Initial values

- `InitStamina(100.f)` (from `GAMEPLAYATTRIBUTE_VALUE_INITTER`) in the set's or the owner's
  constructor, for a fixed start.
- A data table whose row type is "AttributeMetaData", rows named `<SetName>.<Attribute>` (for
  this set, `CourierAttributeSet.Stamina`) with a base value, read through
  `InitFromMetaDataTable` or the component's `InitStats(SetClass, Table)`.
- An instant "initialise" gameplay effect applied once on the server: the route designers tune it
  in an asset, and it goes through the same clamping hooks.

## 5. Registering the set with the component

The component finds its attribute sets on its owner. Three ways, pick one:

1. **Create it in the owner's constructor** (`CreateDefaultSubobject<UCourierAttributeSet>`),
   after the component, in the actor whose `GetAbilitySystemComponent()` returns that component.
   It registers itself. With the component on `ACourierPlayerState`, the set is created there,
   not on the character (`reference/asc-setup.md` §3).
2. **List it in the component's Default Starting Data** in the owner's Blueprint.
3. **Ask for it**: `ASC->GetSet<UCourierAttributeSet>()` returns the registered set;
   `AddAttributeSetSubobject` and `GetSpawnedAttributes` add and list sets at runtime.

## 6. Reading and watching values

- `ASC->GetNumericAttribute(UCourierAttributeSet::GetStaminaAttribute())` reads the current value.
- `ASC->SetNumericAttributeBase(Attribute, Value)` writes the base value directly (server only,
  outside an effect; prefer an effect so prediction and clamping apply).
- `ASC->GetGameplayAttributeValueChangeDelegate(UCourierAttributeSet::GetStaminaAttribute())`
  returns the delegate a HUD binds to, instead of polling every frame.

## 7. Attribute mistakes by symptom

| Symptom | Cause | Fix |
|---|---|---|
| An effect meant for Stamina does nothing, and `GetStaminaAttribute()` names no property | `FGameplayAttributeData` without `UPROPERTY` | add the `UPROPERTY` |
| The server's value is right, clients see the start value | no `DOREPLIFETIME_CONDITION_NOTIFY` line, or no `ReplicatedUsing` | §2 |
| On clients the value arrives but the attribute's change delegate stays silent | the repnotify does not call `GAMEPLAYATTRIBUTE_REPNOTIFY` | §2 |
| Stamina goes below zero for a moment, or above MaxStamina | clamped in only one hook | clamp in `PreAttributeChange` and `PostGameplayEffectExecute` (§3) |
| `GetSet<UCourierAttributeSet>()` returns null | created on the wrong actor or never created | §5 |
| A side effect (a sound, a death) fires during prediction or several times | logic in `PreAttributeChange` | move it to `PostGameplayEffectExecute` |
