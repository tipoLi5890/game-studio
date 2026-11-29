---
name: unreal-blueprint-boundary
description: >-
  Split Unreal work between C++ and Blueprint: BlueprintCallable, BlueprintNativeEvent,
  BlueprintImplementableEvent, exposed properties, data assets, soft references.
---

# unreal-blueprint-boundary — what C++ owns, what a designer tunes

Rules and state live in a C++ base class. A Blueprint child of it holds tuning values, presentation and
level wiring, and per-type data lives in data assets. A Blueprint refers to C++ by name, and assets are
binary, so the exposed surface is a contract you keep small and change on purpose.

## Load what the situation needs

| The situation | Read |
|---|---|
| Whether a piece of work goes in C++, a Blueprint or a data asset | *The split* below; `reference/boundary.md` §1 |
| A change to a Blueprint, a level or a data asset (binary files) | *Assets are binary* below; `reference/boundary.md` §2 |
| Exposing a function, an event or a property; the native event pattern | *Exposing C++* below; `reference/exposed-surface.md` |
| A rename that would break Blueprints, core redirects | `reference/boundary.md` §4 |
| Per-type data, soft references, `_C` class paths | `reference/data-assets.md` |
| Something in a Blueprint silently does nothing | *Silent failures* below |
| A review of what a header exposes | *Check the surface* below; `scripts/bp_surface.py` |
| Every specifier, metadata syntax, garbage collection | `unreal-cpp-reflection` |
| The gameplay classes the boundary sits on | `unreal-gameplay-framework` |
| Animation Blueprints | `unreal-animation` |
| Creating or editing assets from a script | `unreal-editor-python` |

## The split

| Work | Goes in |
|---|---|
| Rules: when a sighting raises the alarm, when a parcel counts as delivered | C++ |
| State that replicates, saves or is tested; per-frame work | C++ |
| A value a designer tunes per variant: `AlarmThreshold` | a C++ property (`EditDefaultsOnly`), its value in the Blueprint child |
| Presentation: lights, sound, effects, widgets | a `BlueprintImplementableEvent`, implemented in the Blueprint child |
| A default reaction a designer may replace | a `BlueprintNativeEvent` with a C++ `_Implementation` |
| Wiring in one level: this sentry watches that gate | an `EditInstanceOnly` property, set on the placed instance |
| Data per type with no behaviour: reward, weight, mesh | a data asset (`UParcelData`) |

The templates show the pattern: `templates/Sentry.h` and `templates/Sentry.cpp` (`ASentry`, a C++ base
with a callable action, a pure query, a native and an implementable event), `templates/ParcelData.h`
(a data asset with a soft mesh reference). A designer then makes `BP_Sentry` from `ASentry` and
`DA_ParcelStandard` from `UParcelData`.

## Assets are binary

A Blueprint, a data asset or a level is a `.uasset` or `.umap` package. Never edit one as text, never
write one from scratch, never merge two by hand. To change one: move the logic into C++ and expose it;
edit assets in batches through editor Python (`unreal-editor-python`); use a configured editor MCP server
(`unreal-mcp`); or describe a graph change for the person to make in the editor. Commit an asset with
the C++ change it depends on.

## Exposing C++

| Want | Write |
|---|---|
| An action a graph calls | `UFUNCTION(BlueprintCallable, Category = "Sentry")` |
| A query with no side effects | `UFUNCTION(BlueprintPure, Category = "Sentry")` on a `const` function |
| An event a Blueprint implements | `UFUNCTION(BlueprintImplementableEvent, ...)`: no C++ body |
| An event a Blueprint may override | `UFUNCTION(BlueprintNativeEvent, ...)`: body in `<Name>_Implementation` |
| A tuned value graphs may read | `UPROPERTY(EditDefaultsOnly, BlueprintReadOnly, Category = "Sentry")` |
| State shown on a placed instance | `UPROPERTY(VisibleInstanceOnly, BlueprintReadOnly, ...)` |
| A class a Blueprint may subclass | `UCLASS(Blueprintable)`; `BlueprintType` to hold it in a variable |

- C++ calls a native event by its own name, `OnCourierSpotted(Courier)`, so a Blueprint override
  runs. Calling `OnCourierSpotted_Implementation` directly runs the C++ body only.
- Never define an event under its own name in the `.cpp`: that name is left to the generated code.
- A `const` `BlueprintCallable` function shows as pure; `BlueprintPure=false` keeps it on the execution line.
- `BlueprintAuthorityOnly` filters calls from Blueprint code; C++ checks `HasAuthority()` itself.
  `BlueprintCosmetic` keeps a function off dedicated servers.
- Prefer `BlueprintReadOnly` and `EditDefaultsOnly`. Expose only what a designer needs today.

## Silent failures

Names connect Blueprints to C++, and a broken name often fails without an error.

| What you see | Cause | Fix |
|---|---|---|
| A tuned value is back to the C++ default after a rename | values were saved under the old property name | a `PropertyRedirects` line in `[CoreRedirects]` (`reference/boundary.md` §4) |
| A Blueprint fails to compile after a C++ change, or a node shows an error | a function was renamed, removed or changed signature | a `FunctionRedirects` line, or fix the node; load and compile the Blueprints after every surface change |
| An event "never fires" | a `BlueprintImplementableEvent` no Blueprint implements: the call is ignored | implement it, or make it a native event with a C++ default |
| A Blueprint override is ignored | C++ calls `<Name>_Implementation` directly | call the event by its own name |
| A changed C++ default does not show in a Blueprint child | the child saved its own value | reset the property in the child's class defaults |
| A pure node gives two different values in one graph | pure results are not cached; it ran twice | make it `BlueprintCallable` and store the result |
| A class load returns null | the path lacks `_C`, so it names the Blueprint asset, not its class | add `_C`, or use a `TSubclassOf` property (`reference/data-assets.md` §3) |
| A typed asset path gives null at run time | a typo, or the asset moved; no build checks a path string | use a property set in the editor; log the path when null |
| A spawned actor ignores its Blueprint's tuning | the C++ class was spawned, not the Blueprint child | spawn the class a `TSubclassOf` property holds |
| A `meta` option has no effect | metadata exists only in the editor, or the key is misspelt | `unreal-cpp-reflection`'s `reflection_lint.py` warns on a key outside the lists it carries |
| A data asset loads every mesh it names | hard object references inside it | `TSoftObjectPtr` and load on demand |

A C++ build that passes proves nothing about Blueprints. Open the editor, load and compile the
Blueprints that use a changed member, and check a saved value, before calling a surface change done.

## Check the surface

```bash
python3 scripts/bp_surface.py Source/CourierRun                        # headers and .cpp files below it
python3 scripts/bp_surface.py Source/CourierRun --json surface.json --strict
python3 scripts/bp_surface.py --selftest
```

It prints one `SURFACE` line per exposed member, then rule findings, then
`bp-surface: PASS|FAIL|UNVERIFIED`. FAIL: a native event with no `_Implementation` in the `.cpp` files
read (`native-event-body`), an event defined under its own name (`generated-defines`). WARN: a pure
function that is not `const`, a `const` callable, an exposed `private` member, a hard reference in a
data asset, Blueprint events on a class no Blueprint may subclass, an authority or cosmetic flag no
Blueprint can reach. Exit 0, 2 (a FAIL, or a WARN with `--strict`), 3 (nothing read), 1 usage. Diff the
JSON between commits to review a surface change.

## Related skills

- `unreal-cpp-reflection` → `reference/specifiers.md`: every specifier and its meaning.
- `unreal-gameplay-framework` → `reference/framework-map.md`: which class a C++ base extends.
- `unreal-editor-python` → `reference/headless-runs.md`: create and edit assets from a script.
- `unreal-mcp` → `reference/mcp-or-cli.md`: changes in an open editor.
- `unreal-replication` → `reference/ownership-and-relevancy.md`: authority, roles, where a call runs.
