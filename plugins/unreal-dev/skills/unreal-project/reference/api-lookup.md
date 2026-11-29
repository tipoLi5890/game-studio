# Looking an Unreal name up before writing it

Unreal's API moves between engine lines: members are renamed, deprecated and removed, and a
remembered signature is often an older line's. Every name an agent writes into a project (a type, a
member, a macro, a specifier, a module, a flag, an ini section, a Python class) is looked up first,
for the engine line the project uses.

## 1. Which line

The line is `<major>.<minor>` of the engine in use: the `engine:` line of `scripts/project_probe.py`
(read from `Engine/Build/Build.version`), else a version-shaped `EngineAssociation`
(`reference/engine-discovery.md`). Epic's site documents the newest line first, and a preview
line's page describes behaviour that is not yet current, so every fetch pins the line.

## 2. The page forms

| What | URL |
|---|---|
| A manual page | `https://dev.epicgames.com/documentation/en-us/unreal-engine/<slug>?application_version=<line>` |
| A C++ type | `https://dev.epicgames.com/documentation/en-us/unreal-engine/API/<Runtime\|Editor\|Plugins\|Developer>/<Module>/<Type>?application_version=<line>` |
| A C++ member | the type's URL with `/<Member>` before the `?` |
| A Python class | `https://dev.epicgames.com/documentation/en-us/unreal-engine/python-api/class/<Name>?application_version=<line>` |

- Without `/en-us/` and `application_version`, an API page can come back as a bare table of
  contents. Large class pages (`AActor`, `APlayerController`) are long: read them in parts.
- A manual page's slug is found by searching the site, then fetched in the pinned form.

## 3. What to read off a C++ API page

1. **The include line** (`#include "Commandlets/Commandlet.h"`): write exactly that path. Include
   what you use: a header includes its base class's header and its own `<File>.generated.h` last;
   a `.cpp` includes its own header first; precompiled headers are never included by hand.
2. **The header location** (`/Engine/Source/Runtime/AssetRegistry/Public/...`,
   `/Engine/Plugins/EnhancedInput/Source/EnhancedInput/Public/...`,
   `/Engine/Source/Runtime/Engine/Classes/Commandlets/...`): the folder just above `Public/` or
   `Classes/` is the module a `Build.cs` must list (`AssetRegistry`, `EnhancedInput`, `Engine`); a
   header under `Engine/Plugins/` also means the plugin must be enabled in the `.uproject`.
3. **The base class**, for `Super::` calls and for the base header.
4. **The exact signature.** Pages do not always show default arguments: when none are shown, pass
   every argument, or pick another documented call.
5. **Deprecation.** A deprecated member says what replaces it (`AssetData.asset_class` points at
   `asset_class_path`; `AssetImportTask.result` at `get_objects()`). Write the replacement.

## 4. Python names

The Python page lists a class's properties (with read-only or read-write) and methods with their
parameters and defaults. For the exact members of the engine in use, ask that engine: a headless
script (`unreal-editor-python`) that writes `dir(unreal.EditorAssetLibrary)` or `help(...)` output
to a file answers for the binary that will run the code.

## 5. The engine's own headers

With the engine on disk, its headers under `Engine/Source/` and `Engine/Plugins/` are the final word
for the engine in use: search them for the type to confirm the include path and the signature.
Read them; never copy engine code into a project, a skill or a message (the engine's licence
forbids redistributing it).

## 6. When nothing confirms a name

Say so and write around it: use a documented call, describe the step for the reader to finish in
the editor, or leave the name out. A guessed member compiles nowhere and wastes a build cycle.

## A checklist before writing a name

- [ ] the page is the line in use (`application_version=<line>`)
- [ ] the include path and the module are the page's, and the module is in `Build.cs`
- [ ] the signature matches, every argument passed when defaults are not shown
- [ ] not deprecated, or the replacement is used
- [ ] a plugin's type: the plugin is enabled in the `.uproject` (`scripts/project_probe.py` lists them)
