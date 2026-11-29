# Creating objects, components and classes

Objects are never created with `new`, and their constructors take no arguments. Every class needs a
default constructor, because the engine runs it to build the class default object.

## 1. The four ways in

| Where | Call | Notes |
|---|---|---|
| a constructor, for a component or subobject | `CreateDefaultSubobject<T>(TEXT("Name"))` | the subobject exists in every instance; the name is unique within the owner |
| anywhere at run time | `NewObject<T>(Outer)` | no outer gives the transient package, no name a unique one; longer overloads take a `const UClass*`, an `FName`, `EObjectFlags` and a template object |
| loading an asset by path | `LoadObject<T>(...)`, `FindObject<T>(...)` (only if already loaded), `LoadClass<T>(...)`, `StaticLoadObject(...)` | paths look like `/Game/CourierRun/Props/SM_Parcel.SM_Parcel` (package, then object) |
| an actor in a world | spawned through the world, not `NewObject` | `unreal-gameplay-framework` → `reference/actor-lifecycle.md` |

Giving the courier a parcel component: `unreal-gameplay-framework` ships `ACourierCharacter` with no
constructor and no such member, so a project that wants one adds both to the class. In the header, a
public `ACourierCharacter();` and the member `UPROPERTY(VisibleAnywhere, Category = "Courier")
TObjectPtr<UParcelComponent> Parcels;`, so the collector sees it (`reference/garbage-collection.md`);
in the `.cpp`:

```cpp
ACourierCharacter::ACourierCharacter()
{
	Parcels = CreateDefaultSubobject<UParcelComponent>(TEXT("Parcels"));
}

// Anywhere later, a plain object owned by the courier:
UParcelData* Spare = NewObject<UParcelData>(this);
```

## 2. What a constructor may do

- Set default values, and create subobjects with `CreateDefaultSubobject`. Nothing else.
- Do not read the world, other actors, the game mode or save data there. Actors and components
  start their real work in `BeginPlay()`.
- `ConstructorHelpers::FObjectFinder<T>` finds an asset by path during construction and leaves the
  result null when the path is wrong. Test it: a wrong path fails silently.
- The constructor's output is the class default object (the CDO): a template that every new
  instance copies, never changed afterwards. `GetClass()` returns the class of an instance.

`scripts/reflection_lint.py` fails on `new UX` or `new AX` in a `.cpp`. It warns on a
`CreateDefaultSubobject` call outside the class's constructor.

## 3. Classes as values

`UPROPERTY(EditDefaultsOnly, Category = "Route") TSubclassOf<AParcelPickup> PickupClass;` lets a
designer pick a class, and the editor lists only `AParcelPickup` and its children. Assigning an
unrelated `TSubclassOf` fails to compile. Assigning a plain `UClass*` is checked at run time and
gives null on a mismatch. A Blueprint class is a class like any other. Its path names the generated
class, which usually ends in `_C` (`unreal-blueprint-boundary` → `reference/data-assets.md`).

## 4. Defaults that do not show up

| Symptom | Cause | Fix |
|---|---|---|
| A new constructor default does not reach objects already in the level | a constructor change reaches new instances only, and Live Coding does not rerun it for existing ones | close the editor, rebuild, reopen (`unreal-compile-loop` → `reference/live-coding.md`) |
| A Blueprint child keeps its old value after the C++ default changed | the property was changed in the Blueprint, which saves its own value over the C++ default | reset the property in the Blueprint's class defaults |
| A component is missing from a Blueprint child's component list | it was created outside the constructor | create it in the constructor with `CreateDefaultSubobject` |
