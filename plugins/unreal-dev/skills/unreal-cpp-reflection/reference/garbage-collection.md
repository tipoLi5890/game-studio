# Garbage collection: what keeps an object alive

The collector keeps every object it can reach from the root set through references it can see, and
destroys the rest. It sees only reflected references. A pointer it cannot see does not keep its
target alive. It is also not nulled when the target goes, so it dangles.

## 1. Which reference does what

| Held as | Seen by the collector | Keeps the target alive | When the target is destroyed |
|---|---|---|---|
| `UPROPERTY()` `TObjectPtr<UParcelData>` member | yes | yes | an actor or component target leaves the member null |
| `UPROPERTY()` raw `UParcelData*` member | yes | yes | as above; `TObjectPtr` is preferred for members |
| `UPROPERTY()` `TArray<TObjectPtr<UParcelData>>` (or another engine container) | yes | yes, each element | as above |
| raw `UParcelData*` member without `UPROPERTY` | **no** | **no** | dangles: not nulled, still non-null |
| `TObjectPtr<UParcelData>` member without `UPROPERTY` | **no** | **no** | dangles: `TObjectPtr` is GC-safe only as a `UPROPERTY` |
| `TWeakObjectPtr<UParcelData>` | as a weak reference | no | reads as null; `IsValid()`, `Get()`, `Pin()` |
| `TSoftObjectPtr<UParcelData>` | as a path | no | the path stays; load it again when needed |
| `TStrongObjectPtr<UParcelData>` in a plain C++ owner | yes | yes | only for owners that are not objects; never a `UPROPERTY` |
| raw `T*` local or parameter | no | no | fine for the length of a call |

So the rule `scripts/reflection_lint.py` enforces is short. Every object pointer member of a `UCLASS` or
`USTRUCT` carries `UPROPERTY()`, or is a weak or soft pointer on purpose. A member that must stay
raw gets the comment `reflection-lint: allow` on its line, and a reason.

## 2. Choosing the pointer

| The member... | Use |
|---|---|
| owns the target, or must keep it loaded | `UPROPERTY()` `TObjectPtr<T>` |
| watches something another object owns (the courier a sentry is chasing) | `TWeakObjectPtr<T>`; test it before each use |
| names an asset that need not be in memory yet (a parcel mesh) | `UPROPERTY()` `TSoftObjectPtr<T>`; `unreal-blueprint-boundary` → `reference/data-assets.md` |
| names a class a designer picks | `UPROPERTY()` `TSubclassOf<T>` (a hard class reference), or `TSoftClassPtr<T>` to defer loading |
| holds an object from a plain C++ class | `TStrongObjectPtr<T>` |
| is a function parameter or a local | raw `T*` |

- `TWeakObjectPtr` is not a `TMap` key or a `TSet` element: use `TObjectKey`.
- Do not touch a `TObjectPtr` from a worker thread unless the object is rooted.

## 3. Structs

A `USTRUCT` is not collected itself: it is a value. Its `UPROPERTY` object members count as
references while the struct sits in a `UPROPERTY` of an object. A struct kept in a local or in an
unreflected member keeps nothing alive, whatever its members say.

## 4. Actors and components

- `Destroy()` removes an actor. `UPROPERTY` references to an actor or a component are nulled when it
  is destroyed. The object itself is collected only once nothing references it any more.
- `IsValid(Object)` is false for null and for an object marked as garbage. Test it on any pointer
  that may outlive its target.
- `Obj->MarkAsGarbage()` replaces the old `MarkPendingKill()`; it is now mostly for tracking stale
  objects, not a way to free memory.
- Clearing a pointer when the target's end-of-play event fires replaces most `IsValid` polling
  (`unreal-gameplay-framework` → `reference/actor-lifecycle.md`).

## 5. From symptom to cause

| Symptom | Likely cause | Check |
|---|---|---|
| A crash or garbage values a little while after start, in code that worked at first | a raw or `TObjectPtr` member without `UPROPERTY`, read after its target was collected | `reflection_lint.py` on the header; the `object-pointer` rule |
| An object that should be gone stays in memory | a strong reference still holds it: a `UPROPERTY` chain, a container, a `TStrongObjectPtr` | find the holder; make observers weak |
| A weak pointer is always null after a level load | nothing strong held the object, so it was collected at once | give it an owner with a `UPROPERTY` |
| A soft pointer is valid in the editor and null in a game | the asset was loaded by the editor, not by the game | load it explicitly (`unreal-blueprint-boundary` → `reference/data-assets.md`) |
| An object created with `new` misbehaves or crashes | objects are created with `NewObject` or `CreateDefaultSubobject`, never `new` | `reference/object-creation.md` |
