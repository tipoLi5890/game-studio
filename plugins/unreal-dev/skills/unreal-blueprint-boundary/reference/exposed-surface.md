# The exposed surface

The Blueprint-facing part of the reflection specifiers. The full lists, with the editor-only and
network specifiers, are `unreal-cpp-reflection` → `reference/specifiers.md`.

## 1. Functions

| Specifier | What a Blueprint gets | Where the body is | Use it for |
|---|---|---|---|
| `BlueprintCallable` | a node on the execution line: nodes run in order | the `.cpp` | an action: `ReportCourier` |
| `BlueprintPure` | a node off the execution line, run for the data it feeds; its result is not cached, so it runs again each time a node reads it | the `.cpp`, on a `const` function | a cheap query: `IsAlerted` |
| `BlueprintImplementableEvent` | an event a Blueprint may implement | none: it has no C++ implementation | presentation: `OnAlertRaised` |
| `BlueprintNativeEvent` | an event a Blueprint may override, with a C++ default | `<Name>_Implementation` in the `.cpp` | a default reaction: `OnCourierSpotted` |
| `CallInEditor` | a button in the Details panel, on the selected instances | the `.cpp` | editor helpers on a placed actor |

- A `const` function marked `BlueprintCallable` is exposed as pure. Add `BlueprintPure=false` when
  it should stay on the execution line.
- A pure node runs again for every read of its output. Keep pure functions cheap and free of side effects.
  Anything random or expensive is a `BlueprintCallable` function whose result a graph stores.
- `SealedEvent` stops subclasses overriding an event. `BlueprintInternalUseOnly` keeps a function out
  of every graph.
- `Category = "Sentry"` groups the node. `|` nests: `Category = "Sentry|Alarm"`.

### A native event, start to end

```cpp
// Sentry.h, in the class body
UFUNCTION(BlueprintNativeEvent, Category = "Sentry")
void OnCourierSpotted(APawn* Courier);

protected:
virtual void OnCourierSpotted_Implementation(APawn* Courier);
```

```cpp
// Sentry.cpp
void ASentry::OnCourierSpotted_Implementation(APawn* Courier)
{
    ++AlertLevel;
    OnAlertRaised(AlertLevel);
}
```

- C++ calls the event by its own name, `OnCourierSpotted(Courier)`. The generated code then runs the
  Blueprint override, or `_Implementation` when no Blueprint overrides it. A direct call to
  `OnCourierSpotted_Implementation` is a plain C++ call: it runs the C++ body only.
- A C++ subclass overrides `OnCourierSpotted_Implementation` and calls
  `Super::OnCourierSpotted_Implementation(Courier)` to keep the default.
- A Blueprint override that should keep the C++ reaction calls its parent from the graph.
- Never define `OnCourierSpotted` or `OnAlertRaised` themselves in the `.cpp`. The native body goes in
  `_Implementation`, the implementable one in a Blueprint, and the event's own name is left to the
  generated code (`bp_surface.py` rule `generated-defines`).

### Implementable events

`OnAlertRaised` has no C++ implementation. When no Blueprint implements it, the call is ignored and
nothing reports it. So an implementable event carries presentation only: lights, sounds, widgets. A rule that
must run goes in C++, or in a native event with a C++ default.

### Authority and cosmetic events

| Specifier | Effect |
|---|---|
| `BlueprintAuthorityOnly` | a call from Blueprint code runs only on a machine with network authority: a server or a single-player game |
| `BlueprintCosmetic` | the function does not run on a dedicated server |

`BlueprintAuthorityOnly` filters calls from Blueprint code. Do not rely on it for a call from C++:
`ASentry::ReportCourier` checks `HasAuthority()` itself. Replicated state and server functions are `unreal-replication`.

## 2. Properties

Two independent choices: where the editor shows the property, and what graphs may do with it.

| Editor | Class defaults (a Blueprint child) | A placed instance |
|---|---|---|
| `EditAnywhere` | edit | edit |
| `EditDefaultsOnly` | edit | hidden |
| `EditInstanceOnly` | hidden | edit |
| `VisibleAnywhere` | read-only | read-only |
| `VisibleDefaultsOnly` | read-only | hidden |
| `VisibleInstanceOnly` | hidden | read-only |

| Graphs | A Blueprint may |
|---|---|
| (neither) | not see it |
| `BlueprintReadOnly` | read it (a Get node) |
| `BlueprintReadWrite` | read and write it (Get and Set nodes) |
| `BlueprintGetter=Fn`, `BlueprintSetter=Fn` | read or write it through the named functions |

The sentry's choices:

| Member | Specifiers | Why |
|---|---|---|
| `AlarmThreshold` | `EditDefaultsOnly, BlueprintReadOnly` | tuned once per Blueprint child; graphs may read it, never change it |
| `AlertLevel` | `VisibleInstanceOnly, BlueprintReadOnly` | state: shown on the placed sentry for debugging, written only by C++ |
| `WatchedGate` (an actor the placed sentry watches) | `EditInstanceOnly, BlueprintReadOnly` | level wiring, set per instance |
| a component created in the constructor | `VisibleAnywhere, BlueprintReadOnly` | the pointer stays fixed; the component's own properties stay editable |

- `meta = (ClampMin = "1")` and `ClampMax` bound the value in the editor only. Metadata exists only in
  the editor, so C++ that needs the bound checks it too.
- `meta = (EditCondition = "bUseAlarm")` greys a property out unless the named bool is true.
- `meta = (ExposeOnSpawn)` adds the property as a pin on the node that spawns the class.
- `BlueprintAssignable` exposes a dynamic multicast delegate for graphs to bind to: an event other
  objects listen for.
- Prefer `BlueprintReadOnly`. A value graphs may write is a value C++ cannot reason about, and a
  property with no Blueprint access at all is the smallest surface.

## 3. Classes, structs and enums

| Specifier | Effect |
|---|---|
| `Blueprintable` | a Blueprint may subclass it. `NotBlueprintable` is the default for a class with no specifier, and is inherited |
| `BlueprintType` | a Blueprint may hold it in a variable |
| `Abstract` | no instance of the class itself: only children are placed or created |
| `meta = (BlueprintSpawnableComponent)` | a component class appears in a Blueprint's list of components to add |
| `USTRUCT(BlueprintType)` | Make and Break nodes; a member appears on Break when it is `BlueprintReadOnly` or `BlueprintReadWrite` |

Mark every C++ base that Blueprints extend `Blueprintable`, as `ASentry` is. `bp_surface.py` rule
`not-blueprintable` flags `NotBlueprintable` and a direct `UObject` child without `Blueprintable`; it
does not follow longer chains of bases. This skill's templates
keep enums off the Blueprint surface. To expose one, find the form the engine's own headers use
(`unreal-project` → `reference/api-lookup.md`).

## 4. Report the surface

```bash
python3 scripts/bp_surface.py Source/CourierRun                 # every .h and .cpp below it
python3 scripts/bp_surface.py Source/CourierRun/Public/Sentry.h Source/CourierRun/Private/Sentry.cpp --json surface.json
python3 scripts/bp_surface.py Source/CourierRun --strict        # a WARN fails too
python3 scripts/bp_surface.py --selftest
```

Each exposed member prints as one line, `SURFACE <Class>::<Member> <function|property> <access> <specifiers>`:

```
SURFACE ASentry::IsAlerted function public BlueprintPure, Category = "Sentry"
SURFACE ASentry::AlarmThreshold property protected EditDefaultsOnly, BlueprintReadOnly, Category = "Sentry", meta = (ClampMin = "1")
bp-surface: PASS 2 classes, 4 functions and 6 properties exposed, 0 failures, 0 warnings
```

Pass the `.cpp` files too: the event rules look for out-of-line definitions there, and without one the
verdict line says they were not checked.

| Rule | Level | What it catches |
|---|---|---|
| `native-event-body` | FAIL | a `BlueprintNativeEvent` with no `<Name>_Implementation` defined in the `.cpp` files read |
| `generated-defines` | FAIL | a native or implementable event defined under its own name in a `.cpp` |
| `pure-not-const` | WARN | a `BlueprintPure` function that is not `const` |
| `callable-const` | WARN | a `const` `BlueprintCallable` function, which shows as pure |
| `private-exposed` | WARN | a Blueprint-exposed member in a `private` section (this skill's rule) |
| `hard-reference` | WARN | a data asset property that holds an object pointer: loading the data asset loads it |
| `not-blueprintable` | WARN | Blueprint events on a class no Blueprint may subclass |
| `blueprint-only-flag` | WARN | `BlueprintAuthorityOnly` or `BlueprintCosmetic` on a function no Blueprint calls or implements |

The last line is `bp-surface: PASS|FAIL|UNVERIFIED <counts>`. Exit 0 pass, 2 a FAIL (or a WARN with
`--strict`), 3 nothing read, 1 usage. Diff the `--json` output between two commits to review a surface
change.
