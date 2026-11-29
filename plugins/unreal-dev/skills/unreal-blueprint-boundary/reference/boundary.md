# The boundary: what C++ owns, what a Blueprint tunes

One C++ base class per gameplay concept, one Blueprint child per variant. The C++ class holds the
rules and the state. The Blueprint child holds tuning values, presentation and level wiring. Data that
designers author per type lives in data assets.

## 1. Where a piece of work goes

| The work | C++ base | Blueprint child | Data asset |
|---|---|---|---|
| Rules: when a sighting raises the alarm, when a parcel counts as delivered | yes | | |
| State that replicates, saves or is tested | yes | | |
| Anything an automation test checks | yes (`unreal-automation-tests`) | | |
| Per-frame or many-instance work | yes | | |
| Tuning a designer changes often: thresholds, speeds, timings | the property, `EditDefaultsOnly` | its value | or here, when shared across classes |
| Presentation: lights, sound, effects, widgets, camera shakes | the event, `BlueprintImplementableEvent` | the implementation | |
| A default reaction a designer may replace | `BlueprintNativeEvent` and its `_Implementation` | an override that may call the parent | |
| Which mesh, which sound, which class to spawn | the property (`TSoftObjectPtr`, `TSubclassOf`) | the asset or class picked | per type: `DA_ParcelStandard` |
| Level-specific wiring: this sentry watches that gate | | the placed instance (`EditInstanceOnly`) | |
| Per-type data with no behaviour: reward, weight, display name | | | `UParcelData` |

`ASentry` (`templates/Sentry.h`, `templates/Sentry.cpp`) is the pattern. `ReportCourier` applies the
rule in C++. `OnCourierSpotted` is the replaceable default reaction. `OnAlertRaised` is pure
presentation, which a `BP_Sentry` child implements. `AlarmThreshold` is tuned per child.
`UParcelData` (`templates/ParcelData.h`) is the data side: `DA_ParcelStandard` and its siblings are
instances a designer creates, with no code change.

## 2. Assets are binary

A Blueprint, a data asset, a level and every other asset is a `.uasset` or `.umap` package: a binary
file. An agent never edits one as text, never writes one from scratch, and never merges two by hand. A
text diff of one means nothing, and a corrupt one may not load at all. To change an asset:

| Route | When |
|---|---|
| Move the logic into C++ and expose a property or an event | the change is logic: it then has a diff, a review and a test |
| Editor Python, run headless (`unreal-editor-python` → `reference/headless-runs.md`) | batch creation or edits of assets: data assets, imports, property values |
| The editor through its MCP server (`unreal-mcp` → `reference/mcp-or-cli.md`) | an editor is open and configured for it |
| Ask the person | a graph change in a Blueprint: an agent describes it, the person makes it in the editor |

Commit an asset together with the C++ change that it depends on. A Blueprint compiled against the old
class layout breaks quietly when the C++ side changes under it.

## 3. Keep the surface small

Every exposed member is a contract with assets you cannot diff. Each one is hard to rename or remove
later.

1. Expose what a designer needs, nothing speculative. `bp_surface.py` lists the surface for review.
2. Prefer `BlueprintReadOnly` over `BlueprintReadWrite`, and `EditDefaultsOnly` over `EditAnywhere`.
   A value graphs may write is a value C++ cannot reason about.
3. One entry point per action: `ReportCourier`, not three helpers a graph must call in order.
4. Events tell Blueprints what happened. They do not ask Blueprints to decide rules.
5. Keep exposed members `public` or `protected` (`bp_surface.py` warns on `private`).

## 4. Renaming is a migration

A Blueprint refers to C++ by name: the class, each property, each function, each event. A rename in C++
breaks every asset that uses the old name:

- A renamed property loses the values assets saved under the old name, with no error.
- A renamed class leaves the assets that use it unrecognised when they load.
- A renamed or removed function, or a changed signature, leaves nodes that no longer match the C++.
  Nothing at C++ build time reports it: the Blueprint shows it when the editor compiles it.

A core redirect maps the old name to the new one while assets load. A project's redirects go in
`Config/DefaultEngine.ini`, a plugin's in its own `Default<PluginName>.ini`, under `[CoreRedirects]`.
Renaming `AlarmLimit` to `AlarmThreshold` on `ASentry`:

```ini
[CoreRedirects]
+PropertyRedirects=(OldName="Sentry.AlarmLimit",NewName="Sentry.AlarmThreshold")
```

The class name drops its prefix letter (`Sentry`, not `ASentry`). The same form covers
`ClassRedirects`, `FunctionRedirects`, `StructRedirects`, `EnumRedirects` and `PackageRedirects`.
`MatchSubstring` slows start-up: use it only for a short time. `-DebugCoreRedirects` on the editor
command line logs redirect problems, typos included.

1. Rename in C++ and add the redirect in the same change.
2. Build, open the editor, load and compile every Blueprint that uses the member (an editor run, or
   `unreal-editor-python` → `reference/headless-runs.md`), and check a saved value survived.
3. Keep the redirect while any saved asset may still use the old name.

So a C++ build that passes proves nothing about Blueprints. After any surface change, load and compile
the Blueprints that use it before calling the change done.
