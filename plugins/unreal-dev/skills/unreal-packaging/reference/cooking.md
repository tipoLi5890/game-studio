# Cooking: content converted for a platform

> Part of the `unreal-packaging` skill. The cook as a stage of `BuildCookRun`, the cook commandlet on
> its own, and the settings that decide what gets cooked.

## 1. Two ways to cook

| Route | Command | Output |
|---|---|---|
| A stage of the build | `RunUAT BuildCookRun ... -Cook` (`reference/buildcookrun.md`) | handed on to `-Stage` |
| The commandlet alone | `UnrealEditor-Cmd.exe "<abs>/CourierRun.uproject" -run=cook -targetplatform=Windows` | `<Project>/Saved/Sandboxes/Cooked-<Platform>` |

The commandlet needs both `-run=cook` and a platform to cook for. `-map=<Map>` names the map to
cook; `-cookonthefly` runs it as a cook server instead, which a running game asks for content. The commandlet takes the editor's
own flags too, so a cook on a build machine runs the same way as any headless editor run
(`unreal-editor-python` → `reference/headless-runs.md`), with `-unattended -nullrhi -stdout`:

```bash
UnrealEditor-Cmd.exe "C:/Work/CourierRun/CourierRun.uproject" -run=cook -targetplatform=Windows \
    -map=/Game/CourierRun/Maps/Rooftops -unattended -nullrhi -stdout -FullStdOutLogOutput > cook.log
python3 scripts/uat_run.py classify cook.log --exit-code 0 \
    --expect "C:/Work/CourierRun/Saved/Sandboxes/Cooked-Windows"
```

A cook alone is the quick check that content survives conversion, before a full package: a broken
asset fails here in minutes where the package step would fail after the build.

## 2. What gets cooked

The cook starts from a root set of assets and searches the graph of package references from there. Content nothing cooked refers to is left out, which is the
classic "works in the editor, missing in the package":

- an asset the game loads only by a path string built in code;
- a map opened by name at runtime but never listed for the cook;
- a data asset found by scanning a folder at runtime.

The settings, in `DefaultGame.ini` under `[/Script/UnrealEd.ProjectPackagingSettings]` (Project
Settings > Packaging):

| Key | Type | Effect |
|---|---|---|
| `MapsToCook` | array of `(FilePath="...")` | the maps the cook starts from when the command line names none |
| `DirectoriesToAlwaysCook` | array of `(Path="...")` | folders cooked whether or not anything references them |
| `DirectoriesToNeverCook` | array of `(Path="...")` | folders kept out |
| `bCookAll` | bool | cook every asset in the project |
| `bCookMapsOnly` | bool | with `bCookAll`, only maps |
| `bSkipEditorContent` | bool | leave the editor's own content out |
| `bTreatWarningsAsErrorsOnCook` | bool | a cook warning fails the cook |

```ini
[/Script/UnrealEd.ProjectPackagingSettings]
+MapsToCook=(FilePath="/Game/CourierRun/Maps/Rooftops")
+DirectoriesToAlwaysCook=(Path="/Game/CourierRun/Props")
bTreatWarningsAsErrorsOnCook=True
```

The `+` adds to the array without clearing what a lower ini file set;
`unreal-config-logs` → `reference/ini-stack.md` has the operators and the order the files stack in.

**Prefer references to lists.** A hard reference from a cooked asset, or a `TSoftObjectPtr` that is
a `UPROPERTY` of one, makes the cooker follow it; a folder in `DirectoriesToAlwaysCook` cooks
everything in it, used or not.
Keep the always-cook list to what really is reached by path at runtime.

## 3. Cook settings as console variables

Cvars starting `cook.` go in `[/Script/UnrealEd.CookerSettings]`; set them in an ini file, not in a
one-off command line, so every machine cooks alike
(`unreal-config-logs` → `reference/console-variables.md`).

## 4. From the symptom

| You see | Cause | Fix |
|---|---|---|
| Nothing is cooked | no platform, or `-run=cook` missing | give both |
| `expected output missing` after a commandlet cook | the platform name differs from the folder you expected (`Cooked-<Platform>`) | list `Saved/Sandboxes/` and take the folder the cook wrote |
| A level loads in the editor and fails packaged | the map is not in `MapsToCook` and nothing cooked opens it | add it to `MapsToCook` |
| An asset loads by path in the editor, returns nothing packaged | nothing cooked references it | a soft reference from cooked content, or its folder in `DirectoriesToAlwaysCook` |
| The package is far larger than the game | `bCookAll`, or a broad `DirectoriesToAlwaysCook` | cook from maps; list only what is reached by path |
| Warnings scroll past and the build passes | warnings are not failures by default | `bTreatWarningsAsErrorsOnCook=True` in CI |
