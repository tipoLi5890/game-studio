# Data assets, soft references and Blueprint classes

## 1. A data asset class

A data asset is an asset that holds one instance of a C++ class: data with no behaviour, authored in
the editor. `UParcelData` (`templates/ParcelData.h`) holds what differs between parcel types: title,
reward, weight, mesh.

| Base | Header, module | Choose it when |
|---|---|---|
| `UDataAsset` | `Engine/DataAsset.h`, `Engine` | the default: something else holds a reference to the data asset and loads it |
| `UPrimaryDataAsset` | a child of `UDataAsset` | the Asset Manager loads and unloads it by hand: it adds a Primary Asset Id (`GetPrimaryAssetId`, which a class may override) and asset bundles |

- The class is `UCLASS(BlueprintType)`, so a Blueprint can hold it in a variable. Members are
  `EditDefaultsOnly, BlueprintReadOnly`: a designer sets them in the asset, and graphs only read them.
- A data asset has no per-instance state. A parcel being carried is an actor or a struct that points
  at its `UParcelData`.
- For a hierarchy of types that share and override values, the engine's data assets page recommends
  Data Only Blueprint classes instead.
- With `UPrimaryDataAsset`, the primary asset type is the first native class up the hierarchy, or the
  highest Blueprint class.

Making instances: build the C++ class, then in the Content Browser right-click > Miscellaneous > Data
Asset, pick `ParcelData`, and name the asset (`DA_ParcelStandard`, `DA_ParcelFragile`). Many at once,
or from a table: editor Python (`unreal-editor-python` → `reference/headless-runs.md`). Never write or
edit the `.uasset` as text.

Using one from C++:

```cpp
// in the class body of an actor that carries one parcel type
UPROPERTY(EditDefaultsOnly, BlueprintReadOnly, Category = "Parcel")
TObjectPtr<UParcelData> ParcelData;
```

A hard reference to a data asset is fine: it is small. The heavy references inside it are soft.

## 2. Hard and soft references

| Reference | Written | Loading the owner | Use it for |
|---|---|---|---|
| hard | `UPROPERTY() TObjectPtr<UStaticMesh> Mesh;` | loads the mesh too | something always needed with its owner |
| soft | `UPROPERTY() TSoftObjectPtr<UStaticMesh> Mesh;` | loads a path only | an asset needed later, or for some instances only |
| soft class | `UPROPERTY() TSoftClassPtr<ASentry> SentryClass;` | loads a path only | a class spawned later |
| class | `UPROPERTY() TSubclassOf<ASentry> SentryClass;` | loads the class | a class spawned while the owner is in use |

A data asset with hard mesh, sound and effect references loads all of them the moment anything
references the data asset: one table of parcel types can pull every parcel mesh into memory.
`bp_surface.py` warns on an object pointer in a data asset (`hard-reference`).

Loading a soft reference:

- `Mesh.Get()` returns the object when it is already loaded, null otherwise. `Mesh.IsPending()` says
  the path is set and the object is not loaded.
- `Mesh.LoadSynchronous()` loads it now, and stalls the frame while it does. Use it in tools, at
  start-up or behind a loading screen.
- In the background: the path a soft pointer holds is an `FSoftObjectPath`, and `FSoftObjectPath`
  has `LoadAsync`. The Asset Manager loads whole primary assets and their bundles.
- A soft pointer does not keep its object alive. Once loaded, hold it in a `UPROPERTY` hard pointer for
  as long as it is in use, or garbage collection may free it
  (`unreal-cpp-reflection` → `reference/garbage-collection.md`).
- Valid in the editor and null in a game means the editor had the asset loaded already and the game
  did not. Load it explicitly.

## 3. Blueprint classes and `_C`

A Blueprint asset and the class it generates are two objects in one package. A class reference names
the generated class (`UBlueprintGeneratedClass`), whose object name usually ends in `_C`:

| Path | Names |
|---|---|
| `/Game/CourierRun/Characters/BP_Sentry.BP_Sentry` | the Blueprint asset: an editor object, not something to spawn |
| `/Game/CourierRun/Characters/BP_Sentry.BP_Sentry_C` | the class it generates: what a class load, a `TSubclassOf` or a `TSoftClassPtr` holds |

- Prefer a property to a path string. `TSubclassOf<ASentry>` or `TSoftClassPtr<ASentry>`, set in a
  Blueprint or a data asset, lists only classes derived from `ASentry` in the editor, and survives
  moves of the asset. A path string typed in C++ breaks on the first move, silently.
- Assigning a `TSubclassOf` of another type fails to compile. A plain `UClass*` is checked at run time
  and gives null on a mismatch.
- A path typed in C++ (`LoadObject`, `LoadClass`, `ConstructorHelpers::FObjectFinder`) that is wrong
  gives null and no build error. Check the result and log the path when it is null
  (`unreal-config-logs` → `reference/logging.md`). `FindObject` only finds what is already loaded.
- Spawning `ASentry::StaticClass()` spawns the C++ base, without any of `BP_Sentry`'s tuning,
  components or graph. Spawn the class a property holds.

## 4. Symptoms

| What you see | Cause | Fix |
|---|---|---|
| Opening one level or menu loads far more than it shows | hard references in a data asset or a Blueprint | `TSoftObjectPtr` and `TSoftClassPtr`; load on demand |
| A soft mesh is set, yet nothing appears | it was never loaded, or it was collected after loading | load it; keep a `UPROPERTY` hard pointer while it is in use |
| A class load returns null for a path that exists | the path names the Blueprint asset, not its `_C` class | add `_C` to the object name, or use a class property |
| A spawned sentry ignores its Blueprint tuning | the C++ class was spawned, not the Blueprint child | spawn the class from a `TSubclassOf` property |
| A data asset is missing from the class list in the editor | the C++ class was not built yet, or it is `Abstract` | build; pick a concrete child |
| A value edited in a data asset never reaches the game | the game reads a different asset, or a copy in C++ | log the asset's path where it is read |
