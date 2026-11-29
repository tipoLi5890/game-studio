# Gameplay tags

A gameplay tag is a hierarchical name (`Courier.Ability.Vault`) that the ability system uses as
its vocabulary: abilities carry tags, effects grant them, and checks ask for them. Tags live in
the `GameplayTags` module (`#include "GameplayTagContainer.h"`); a module that uses them in C++
lists `GameplayTags` in its Build.cs.

## 1. Where tags are defined

| Source | Where | Notes |
|---|---|---|
| Config | `Config/DefaultGameplayTags.ini` and any `.ini` in `Config/Tags` (Import Tags From Config, in the GameplayTags section of Project Settings) | a hand edit of the `.ini` needs an editor restart |
| Native (C++) | `UE_DECLARE_GAMEPLAY_TAG_EXTERN` in a header, `UE_DEFINE_GAMEPLAY_TAG_COMMENT` (or `UE_DEFINE_GAMEPLAY_TAG`, `UE_DEFINE_GAMEPLAY_TAG_STATIC`) in a `.cpp`, from `NativeGameplayTags.h` | registered when the module is statically constructed, unregistered when it unloads; a typo is a compile error |

The courier's two tags are native (`templates/CourierGameplayTags.h/.cpp`):

```cpp
// CourierGameplayTags.h
UE_DECLARE_GAMEPLAY_TAG_EXTERN(Courier_Ability_Vault);
UE_DECLARE_GAMEPLAY_TAG_EXTERN(Courier_State_Carrying);

// CourierGameplayTags.cpp
UE_DEFINE_GAMEPLAY_TAG_COMMENT(Courier_Ability_Vault, "Courier.Ability.Vault", "The courier's vault over a gap or a ledge");
UE_DEFINE_GAMEPLAY_TAG_COMMENT(Courier_State_Carrying, "Courier.State.Carrying", "The courier holds at least one parcel");
```

The variable (`FNativeGameplayTag`) converts to an `FGameplayTag` where one is needed (`GetTag()`
does it explicitly). Use native tags for the tags C++ names; keep tags that only designers use in
the config.

## 2. Looking a tag up by name

`FGameplayTag::RequestGameplayTag(FName("Courier.State.Carrying"), true)` returns the tag for a
name; with the second argument true a missing tag is an error. `IsValid()` is false for a tag
that is `NAME_None`. Prefer the native variable in C++: the string form fails only at run time.

## 3. Matching

| Call | "Courier.Ability.Vault" against "Courier.Ability" |
|---|---|
| `Tag.MatchesTag(Other)` | true: parents are expanded |
| `Tag.MatchesTagExact(Other)` | false: only the same tag |
| `Tag.MatchesAny(Container)` | true if any tag in the container matches, parents included |

`FGameplayTagContainer` holds several tags: `AddTag`, `RemoveTag`, `HasTag` and `HasTagExact`
(the same parent-or-exact distinction), `HasAny`, `HasAll`, `Num`, `IsEmpty`, `Reset`. `RequestDirectParent` on
`Courier.Ability.Vault` returns `Courier.Ability`.

Name tags from general to specific so the parent match is useful: a check for `Courier.State`
matches every state tag.

## 4. Tags on the ability system component

- `HasMatchingGameplayTag(Courier_State_Carrying)` asks whether the component carries the tag
  now (from effects, abilities or loose tags).
- `AddLooseGameplayTag(Tag, Count, TagRepState)` adds a tag no effect backs: game code then owns
  adding and removing it. Prefer an effect (granting the tag through
  `UTargetTagsGameplayEffectComponent`) when the tag must end with a rule (a duration, a removal).
- Abilities: asset tags (`SetAssetTags` in the constructor, `GetAssetTags()`; the older
  `AbilityTags` member is kept for backwards compatibility) and the activation tag settings
  (`reference/abilities-and-effects.md` §3). `TryActivateAbilitiesByTag` tries the granted
  abilities whose tags match the container.

## 5. Tag mistakes by symptom

| Symptom | Cause | Fix |
|---|---|---|
| `RequestGameplayTag` logs an error or returns an invalid tag | the name is not defined anywhere, or a hand edit of the `.ini` was not reloaded | define it natively, or restart the editor |
| A blocked-tag rule blocks too much | `HasTag` / `MatchesTag` expand parents | use the Exact variant, or a more specific tag |
| A tag added with `AddLooseGameplayTag` stays forever | nothing removes it | remove it where the state ends, or grant it with an effect |
| Link error on `FGameplayTag` or `FGameplayTagContainer` | `GameplayTags` missing from the module's Build.cs | add it (`scripts/gas_check.py` flags it) |
