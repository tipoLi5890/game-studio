# The config stack: files, sections, array operators, overrides

## 1. Categories and files

A setting lives in one category's files. The categories the engine knows:

| Kind | Categories |
|---|---|
| General | `Engine`, `Game`, `Input`, `DeviceProfiles`, `GameUserSettings`, `Scalability`, `RuntimeOptions`, `InstallBundle`, `Hardware`, `GameplayTags` |
| Editor only | `Editor`, `EditorPerProjectUserSettings`, `EditorSettings`, `EditorKeyBindings`, `EditorLayout` |
| Desktop only | `Compat`, `Lightmass` |

A project writes `Config/Default<Category>.ini` (`DefaultEngine.ini`, `DefaultGame.ini`). A
misspelt name (`DefaultEngnie.ini`) matches no row of the load order below.

## 2. The load order (later wins)

| Row | File |
|---|---|
| 1 | `Engine/Config/Base.ini` |
| 2 | `Engine/Config/Base<Category>.ini` |
| 3 | `Engine/Config/<Platform>/Base<Platform><Category>.ini` |
| 4 | `Engine/Platforms/<Platform>/Config/Base<Platform><Category>.ini` |
| 5 | `<Project>/Config/Default<Category>.ini` |
| 6 | `Engine/Config/<Platform>/<Platform><Category>.ini` |
| 7 | `Engine/Platforms/<Platform>/Config/<Platform><Category>.ini` |
| 8 | `<Project>/Config/<Platform>/<Platform><Category>.ini` |
| 9 | `<Project>/Platforms/<Platform>/Config/<Platform><Category>.ini` |
| 10 | `<LOCAL_APP_DATA>/Unreal Engine/Engine/Config/User<Category>.ini` |
| 11 | `<MY_DOCUMENTS>/Unreal Engine/Engine/Config/User<Category>.ini` |
| 12 | `<Project>/Config/User<Category>.ini` |

So a project's platform file (row 8) beats its `Default` file (row 5), and a user file on one
machine (rows 10 to 12) beats both: a setting that differs between two machines can be a user
file. The editor also keeps per-project settings under
`Saved/Config/<Platform>Editor/` (`EditorPerProjectUserSettings.ini`).

## 3. Syntax

```ini
; CourierRun/Config/DefaultGame.ini
[/Script/CourierRun.CourierRunGameMode]
RouteName=Rooftops
SpawnPoint=(Stop="Depot",Height=2)
```

- Every `KEY=VALUE` belongs to a `[SECTION]`; the value may be empty; `;` starts a comment.
- A class declared `UCLASS(config=Game)` reads its `UPROPERTY(Config)` members from
  `[/Script/<Module>.<Class>]` in the Game files, the class named **without its `U` or `A`
  prefix**: `ACourierRunGameMode` in module `CourierRun` reads `[/Script/CourierRun.CourierRunGameMode]`.
  The keys above stand for config properties of your own.
- A struct value is `(Member=Value,Member=Value)`.
- Other sections are plain names: `[ConsoleVariables]`, `[SystemSettings]`, `[TextureStreaming]`.
- A misspelt section is just another section that no class reads: nothing applies it.

## 4. Arrays: `!`, `+`, `-`, `.`

| Line | Effect |
|---|---|
| `!RouteStops=ClearArray` | empties the array (the value is ignored; write something that says what it does) |
| `+RouteStops=Depot` | adds `Depot` if it is not there yet |
| `.RouteStops=Depot` | adds `Depot` even when it is there |
| `-RouteStops=Roof` | removes `Roof` (an exact match) |

`DefaultGame.ini` sets `RouteStops=Old`; the Windows file then runs
`!RouteStops=ClearArray`, `+RouteStops=Depot`, `+RouteStops=Ledge`, `+RouteStops=Roof`,
`+RouteStops=Depot` (already there: no change), `.RouteStops=Depot`, `-RouteStops=Roof`. The
array is `[Depot, Ledge, Depot]`.

A plain `RouteStops=Depot` in a later file replaces what earlier files built; `+RouteStops=Depot`
adds to it. Repeating a plain key inside one file is not documented behaviour: use the operators.

## 5. Overrides on the command line

| Argument | Effect |
|---|---|
| `-ini:<Category>:[<Section>]:<Key>=<Value>,[<Section>]:<Key>=<Value>` | sets single values; it does not work with arrays |
| `-Def<Category>Ini=<File>` | reads `<File>` in place of `Default<Category>.ini` |
| `-<Category>Ini=<File>` | replaces every file of the category |
| `-iniFile=<Path>` | a file whose path ends in the engine's config folder layout |
| `-IniBootstrap=<File>` | replaces every config file read (read-only) |

```bash
-ini:Game:[/Script/CourierRun.CourierRunGameMode]:RouteName=Ledge
-ini:Game:[/Script/CourierRun.CourierRunGameMode]:RouteName=Ledge,[/Script/CourierRun.CourierRunGameMode]:ParcelLimit=12
```

## 6. From code

`UCLASS(config=Game)` with `UPROPERTY(Config)` reads the stack; `SaveConfig` writes the current
values back (`SaveConfig(CPF_Config, *PathToConfigFile)` names the file). `GConfig` reads any key
(`GConfig->GetInt(...)`, with `GGameIni`, `GEngineIni` naming the category's files).

## 7. Checking without the engine

```bash
python3 scripts/ini_resolve.py lint CourierRun
python3 scripts/ini_resolve.py resolve CourierRun --category Game \
    --section /Script/CourierRun.CourierRunGameMode --key RouteStops --platform Windows
```

```
file:  5 CourierRun/Config/DefaultGame.ini
  line    2 RouteStops=Old  -> ['Old'] (set)
file:  8 CourierRun/Config/Windows/WindowsGame.ini
  line    2 !RouteStops=ClearArray  -> [] (cleared)
  line    3 +RouteStops=Depot  -> ['Depot'] (added)
  ...
  line    8 -RouteStops=Roof  -> ['Depot', 'Ledge', 'Depot'] (removed 1 copy)
file:  9 CourierRun/Platforms/Windows/Config/WindowsGame.ini (absent)
file: 12 CourierRun/Config/UserGame.ini (absent)
value: ['Depot', 'Ledge', 'Depot']
ini_resolve: PASS [/Script/CourierRun.CourierRunGameMode] RouteStops = ['Depot', 'Ledge', 'Depot'] (3 value(s), set in 2 of 2 file(s) read)
```

`--engine "$UE_ROOT"` adds the Base and engine platform rows; `--local-app-data` and
`--my-documents` add rows 10 and 11; `--cmdline=-ini:...` applies an override last; `--expect V`
turns the trace into a check (exit 2 when the value differs). `lint` FAILs on a key outside a
section, a line of no form, an operator with no key, a missing leading `/`, a known section written
with its class prefix (`[/Script/Engine.URendererSettings]`) and a near-miss of a known section
(`[/Script/Engine.RenderSettings]`). It warns on a project class section that keeps its prefix
(`[/Script/CourierRun.ACourierRunGameMode]`: it cannot tell a prefix from a class name that starts
with `U` or `A`), on repeats and on `#` lines; `--strict` fails on warnings too.

## Symptom → cause → fix

| Symptom | Cause | Fix |
|---|---|---|
| A config property keeps its C++ default | the section keeps the class prefix (`[/Script/CourierRun.ACourierRunGameMode]`), lacks the leading `/`, or is misspelt | `[/Script/<Module>.<Class>]`, prefix dropped; `lint` names it |
| The engine's base entries of an array are gone | a plain `Key=` in the project file replaced them | `+Key=` to add, `-Key=` to remove one |
| An array has an entry twice | `.Key=` where `+Key=` was meant | `+Key=` adds only when absent |
| A value differs on one machine | a user file (rows 10 to 12) or `Saved/Config` | `resolve` with the user folders; read `Saved/Config/<Platform>Editor/` |
| `-ini:` changed nothing for an array | overrides do not work with arrays | a file in the stack, or `-Def<Category>Ini=` |
| A platform build behaves differently | the platform file (rows 8, 9) overrides `Default` | `resolve --platform <Platform>` |
