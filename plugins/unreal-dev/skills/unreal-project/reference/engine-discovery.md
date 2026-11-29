# Finding the engine in use, and saying what was found

No script in this plugin guesses where an engine is installed. The engine is named once, by the
reader, and every script reports what it found there.

## 1. What the descriptor says

`EngineAssociation` in the `.uproject` holds one of these:

| Value | Meaning | Where it resolves |
|---|---|---|
| `"<major>.<minor>"` | an installed (launcher) engine | that version, installed on the machine |
| `"{GUID}"` | a source-built editor | registered when that editor first starts: Windows registry `HKEY_CURRENT_USER\SOFTWARE\Epic Games\Unreal Engine\Builds`; on Mac in `Install.ini`; on Linux `~/.config/Epic/UnrealEngine/Install.ini` |
| `""` | no engine named | ask which engine the project uses |
| `{{ENGINE_ASSOCIATION}}` | this plugin's template, unfilled | fill it (below) |

A GUID is machine-local: a project associated with a source build on one machine names nothing on
another until that build has started there once.

Filling the template's placeholder: write the `<major>.<minor>` of the installed engine, or the
GUID the source build registered (read it from the registry key or `Install.ini` above).

## 2. Naming the engine root

| Where | Used by |
|---|---|
| `--engine PATH` | every script that reads or runs the engine |
| `$UE_ROOT` | the same scripts when `--engine` is absent (the variable the engine's Linux quickstart names) |
| `--editor PATH` | `unreal-editor-python`'s runner, for one explicit binary |

The root is the folder that holds `Engine/` (the scripts also accept `Engine/` itself). With none
of them, a script that runs the engine exits 3; `scripts/project_probe.py` reads the project alone
and prints that the engine in use is not known.

## 3. What an engine root holds

| Path | Holds |
|---|---|
| `Engine/Build/Build.version` | JSON: `MajorVersion`, `MinorVersion`, `PatchVersion`, `Changelist`, `CompatibleChangelist`, `BranchName`, `BuildId`, `IsLicenseeVersion`, `IsPromotedBuild` |
| `Engine/Binaries/<Platform>/` | the editor and tools: `Win64/UnrealEditor-Cmd.exe` (the command-line editor on Windows), `Linux/UnrealEditor`; on Mac, find the binary by listing `Mac/` |
| `Engine/Build/BatchFiles/` | `RunUAT.bat` / `RunUAT.sh`, `Build.bat` (`unreal-packaging`, `unreal-compile-loop`) |
| `Engine/Plugins/` | the engine's plugins (`<Plugin>/<Plugin>.uplugin`) |
| `Engine/Config/` | `Base.ini`, `Base<Category>.ini`: the bottom of the config stack (`unreal-config-logs`) |
| `Engine/Source/` | the engine's headers, the last word on a signature (`reference/api-lookup.md` §5) |

```bash
python3 scripts/project_probe.py CourierRun --engine "$UE_ROOT"
```

prints `engine: <major>.<minor>.<patch> at <root> (from --engine)` and warns when the association
names another version.

## 4. When the engine and the project disagree

- **A newer engine than the association.** Assets it saves cannot be read back by the older engine:
  assets saved by a newer engine do not show in an older one's Content Browser and references to
  them come back null. Work on a copy, or move the whole team.
- **Modules built by another engine.** The engine stamps its modules with its `BuildId` and treats a
  module without that value as incompatible: rebuild the project's modules with the engine in use
  (`unreal-compile-loop`); binaries built by another engine build do not carry over.
- **Several engines on one machine.** Name the one in use with `--engine` on every command; a
  script never picks one for you.

## 5. Saying what was found

Report in this order, and stop at the first unknown:

1. the project: `<Name>.uproject`, `EngineAssociation` and its kind;
2. the engine root and where it came from (`--engine`, `UE_ROOT`), or "not known";
3. the version from `Build.version`, and whether it is the associated one;
4. the editor binary a run will use (`unreal-editor-python` → `reference/headless-runs.md` §1).

"The engine in use is not known" is an answer; a path written from memory is not.
