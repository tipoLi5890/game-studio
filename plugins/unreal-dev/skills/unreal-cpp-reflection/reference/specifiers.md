# Specifiers: the reference other skills point at

Every reflection macro takes a comma-separated list: bare specifiers, `Key=Value` specifiers, and one
`meta=(...)` block.

```cpp
UPROPERTY(EditDefaultsOnly, BlueprintReadOnly, Category = "Parcel|Reward", meta = (ClampMin = "0"))
int32 Reward = 0;
```

- The header tool reads the list before the compiler runs. A specifier it does not know stops the
  build at that step, so a typo is loud.
- A metadata key it does not know is kept as text and does nothing, so a typo in `meta=(...)` is
  silent. Metadata exists only in the editor: game code never reads it.
- Epic's pages write some specifiers in two cases (`Config=` and `config=`). `scripts/reflection_lint.py`
  compares without case and warns on any name outside the lists below.
- `Category` nests with `|`.

## 1. UCLASS

| Specifier | Effect |
|---|---|
| `Blueprintable` / `NotBlueprintable` | A Blueprint may (or may not) use the class as its parent. `NotBlueprintable` is the default and is inherited. |
| `BlueprintType` | Blueprints may use the class as a variable type. |
| `Abstract` | A base only: no instance is placed in a level. |
| `MinimalAPI` | Exports the type information only (enough to cast), not the functions: other modules cannot call them. |
| `Config=<Category>` | The class reads and writes `UPROPERTY(Config)` members in that ini category (`unreal-config-logs`). |
| `Transient` | Objects of the class are never saved. Inherited. |
| `Within=<OuterClass>` | An instance needs an outer of that class. |
| `EditInlineNew`, `DefaultToInstanced` | Objects can be created inline in a property window; instances are duplicated on construction. |
| `HideCategories=(...)`, `ShowCategories=(...)` | Hide inherited property categories, or show them again. |
| `ClassGroup=<Name>` | Groups the class in the editor's class lists. |
| `Const`, `Deprecated`, `Placeable`, `NotPlaceable`, `PerObjectConfig` | As their names say; `Deprecated` objects are not saved. |

Also on the class page: `AdvancedClassDisplay`, `AutoCollapseCategories`, `AutoExpandCategories`,
`CollapseCategories`, `ConversionRoot`, `CustomConstructor`, `Intrinsic` and `NoExport` (avoid the
last two on new classes). Class metadata: `BlueprintSpawnableComponent` (a component a Blueprint can
add), `IsBlueprintBase`, `DisplayName`, `ToolTip`, `ShortToolTip`, `BlueprintThreadSafe`,
`ChildCanTick`, `ChildCannotTick`, `DeprecationMessage`, `RestrictedToClasses`.

## 2. USTRUCT and UENUM

| Macro | Specifiers | Notes |
|---|---|---|
| `USTRUCT` | `BlueprintType`, `Atomic` (serialised as one unit), `NoExport` | `GENERATED_BODY()` is the first line of the body. A `BlueprintType` struct gets a Make node; a Break node needs at least one `BlueprintReadOnly` or `BlueprintReadWrite` member. |
| `UENUM` | none listed in this skill | `UENUM()` above `enum class EName : uint8`; per value `UMETA(DisplayName = "...")`, `UMETA(Hidden)`, `UMETA(ToolTip = "...")`. |

`templates/ParcelKind.h` and `templates/ParcelRecord.h` are both shapes. The record keeps its
`EParcelKind` member editor-only. Before you expose an enum property to Blueprint, look up the
enum specifier that needs on the reflection pages with `unreal-project` → `reference/api-lookup.md`.

## 3. UPROPERTY

Where the value can be edited or seen:

| Specifier | Class defaults (C++ or Blueprint) | Placed instance |
|---|---|---|
| `EditAnywhere` | edit | edit |
| `EditDefaultsOnly` | edit | hidden |
| `EditInstanceOnly` | hidden | edit |
| `VisibleAnywhere` | read-only | read-only |
| `VisibleDefaultsOnly` | read-only | hidden |
| `VisibleInstanceOnly` | hidden | read-only |

Blueprint graph access is separate from editing: `BlueprintReadOnly`, `BlueprintReadWrite`,
`BlueprintGetter=<Function>`, `BlueprintSetter=<Function>`; on a multicast delegate
`BlueprintAssignable` (bind in a graph) and `BlueprintCallable` (call it); and `BlueprintAuthorityOnly`.

| Group | Specifiers |
|---|---|
| Saving | `Transient` (never saved), `DuplicateTransient`, `NonPIEDuplicateTransient`, `TextExportTransient`, `SkipSerialization`, `SaveGame` (marks it for save-game serialisation) |
| Config | `Config`, `GlobalConfig` (the class needs `Config=`) |
| Network | `Replicated`, `ReplicatedUsing=OnRep_<Name>`, `NotReplicated`, `RepRetry`. The rules are in `unreal-replication` → `reference/properties.md` |
| Subobjects | `Instanced`, `Export`, `NoClear` |
| Display | `Category`, `AdvancedDisplay`, `SimpleDisplay`, `EditFixedSize`, `Interp`, `AssetRegistrySearchable` |
| Other | `Localized`, `Native`, `NoExport`, `NonTransactional` |

Property metadata used most: `ClampMin`, `ClampMax`, `EditCondition`, `InlineEditConditionToggle`,
`DisplayName`, `ToolTip`, `ExposeOnSpawn` (a pin on the spawn node), `MakeEditWidget`,
`AllowedClasses`, `ExactClass`, `AllowAbstract`, `ArrayClamp`, `DisplayAfter`, `DisplayPriority`,
`GetByRef`, `NoGetter`, `ContentDir`, `LongPackageName`, `FilePathFilter`, `AssetBundles`.

## 4. UFUNCTION

| Specifier | Effect |
|---|---|
| `BlueprintCallable` | A node on the execution line. A `const` function is exposed as pure by default; `BlueprintPure=false` keeps it on the execution line. |
| `BlueprintPure` | A node off the execution line, for a function that changes nothing. Pure nodes do not cache their result: each node that reads one runs it again. |
| `BlueprintImplementableEvent` | A Blueprint implements it. C++ declares it and calls it, with no C++ implementation; with no Blueprint implementation the call is ignored. |
| `BlueprintNativeEvent` | A Blueprint may override it. C++ writes the default body in `<Name>_Implementation`, and the generated code calls that when no Blueprint overrides it. |
| `BlueprintAuthorityOnly` | From Blueprint, runs only where the machine has network authority. |
| `BlueprintCosmetic` | Cosmetic: a dedicated server skips it. |
| `CallInEditor` | A button in the Details panel on selected instances. |
| `SealedEvent` | Subclasses cannot override this event. |
| `Exec` | Callable from the in-game console, in the classes that support it. |
| `Server`, `Client`, `NetMulticast`, `Reliable`, `Unreliable`, `WithValidation` | Remote procedure calls; the body goes in `<Name>_Implementation`, and validation in a `bool <Name>_Validate`. Rules: `unreal-replication` → `reference/rpcs.md` |
| `CustomThunk`, `ServiceRequest`, `ServiceResponse` | Rare; read the function specifier page first. |

Function metadata used most: `DefaultToSelf`, `WorldContext`, `HidePin`, `ExpandEnumAsExecs`,
`DisplayName`, `KeyWords`, `CompactNodeTitle`, `AutoCreateRefTerm`, `AdvancedDisplay`,
`BlueprintProtected`, `DeprecatedFunction`, `DeprecationMessage`, `UnsafeDuringActorConstruction`,
`BlueprintInternalUseOnly`, `Latent`, `LatentInfo`, `DeterminesOutputType`.

## 5. When a specifier seems to do nothing

| Symptom | Cause | Fix |
|---|---|---|
| A property is missing from the Details panel | no `Edit*` or `Visible*` specifier, or the class hides its category | add one; check `HideCategories` on the class and its parents |
| A Blueprint variable of the struct cannot be split into pins | no member is `BlueprintReadOnly` or `BlueprintReadWrite` | expose at least one member |
| A clamp or a condition is ignored | a misspelt metadata key, which is silently kept | compare it with the lists above |
| A const getter shows as a pure node where an execution-line node was wanted | const functions are pure by default | `BlueprintPure=false` |
| A value set in the editor is gone after a reload | `Transient` on the property or its class | remove it, or keep the value somewhere saved |
