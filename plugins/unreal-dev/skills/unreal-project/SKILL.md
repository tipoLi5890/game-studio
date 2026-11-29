---
name: unreal-project
description: >-
  START HERE for Unreal Engine: read the .uproject, engine association, modules, plugins and
  targets, detect the editor MCP, route C++, build, test or import work.
---

# unreal-project — read the project first, then route

Every unreal-dev skill starts from what the project already is: its descriptor, its engine, its
modules and plugins, and whether an editor MCP server is configured beside it. Read that from the
files, name the engine in use, look each Unreal name up for that engine, then go to the skill
that does the work. The whole plugin works from a terminal; an editor MCP is used only when one is
configured.

This plugin's content is checked statically against Epic's documentation; none of it has been run in Unreal.

## Load what the situation needs

| The situation | Read |
|---|---|
| A project you have not read yet | *Read the project*, `scripts/project_probe.py` |
| Which engine, where it is, a version or a GUID in `EngineAssociation` | `reference/engine-discovery.md` |
| The folders, what may be deleted, the descriptor's keys | `reference/project-layout.md` |
| About to write an Unreal type, member, macro, flag or Python name | *Before writing a name*, `reference/api-lookup.md` |
| A descriptor for a new project | `templates/CourierRun.uproject`, then `unreal-modules-build` |
| An editor MCP is configured (an `unreal-mcp` entry in `.mcp.json`) | `unreal-mcp` |
| Build.cs, Target.cs, module entries, a module that will not load | `unreal-modules-build` |
| Compiling from a terminal, compiler errors, Live Coding | `unreal-compile-loop` |
| `UCLASS`, `UPROPERTY`, specifiers, garbage collection | `unreal-cpp-reflection` |
| What C++ owns and what Blueprint tunes | `unreal-blueprint-boundary` |
| GameMode, Character, controller, subsystems, the spawn flow | `unreal-gameplay-framework` |
| Input actions, mapping contexts, a key that does nothing | `unreal-enhanced-input` |
| Abilities, attributes, effects, gameplay tags | `unreal-gas` |
| Replicated properties, RPCs, ownership, relevancy | `unreal-replication` |
| Animation Blueprints, montages, notifies | `unreal-animation` |
| Importing meshes, textures and animation by script | `unreal-asset-import` |
| A rigged humanoid from `game-assets`: IK Rig, retargeting | `unreal-rigged-character` |
| Editor Python and commandlets run headless | `unreal-editor-python` |
| Automation tests and their report | `unreal-automation-tests` |
| ini files, console variables, logs, crash folders | `unreal-config-logs` |
| Cooking and packaging a build | `unreal-packaging` |

## Read the project

```bash
python3 scripts/project_probe.py CourierRun --json probe.json
python3 scripts/project_probe.py CourierRun --engine "$UE_ROOT"      # also the engine's Build.version
```

```
fingerprint: probe.json
engine: no --engine and no UE_ROOT: the engine in use is not known
route: unreal-project — the fingerprint and the API lookup method
route: unreal-modules-build — 2 module(s) in the descriptor, 2 Build.cs under Source/
route: unreal-compile-loop — 2 target file(s) to build
route: unreal-mcp — an editor MCP is configured: one read-only call before any edit through it
route: unreal-enhanced-input — depends on EnhancedInput
route: unreal-editor-python — depends on AssetRegistry (asset queries, commandlets)
route: unreal-config-logs — 1 config file(s); logs and crashes under Saved/
WARN .mcp.json has an unreal-mcp entry, but the descriptor does not enable ModelContextProtocol
project_probe: PASS CourierRun modules=2 targets=2 plugins=1 mcp=yes fails=0 warns=1
```

The fingerprint holds the descriptor, every module with its `Build.cs` and dependency lists, the
targets, the plugins, the config files, the generated folders, the Python and test sources, and
the MCP findings (`reference/project-layout.md` §5). Then, in order:

1. **Fix every `FAIL`** before building: each is a descriptor the engine cannot use as written.
2. **Name the engine in use** (`--engine` or `UE_ROOT`) and check it is the associated one
   (`reference/engine-discovery.md`). Without it, say "the engine in use is not known" and ask.
3. **Follow the `route:` lines**, top to bottom.
4. **An MCP finding is not a running server.** Files show a configuration; one read-only call
   proves a server (`unreal-mcp`).

| Exit | Verdict | Meaning |
|---|---|---|
| 0 | `PASS` | the descriptor and the files agree (warnings may remain) |
| 2 | `FAIL` | a descriptor mistake, each on a `FAIL` line |
| 3 | `UNVERIFIED` | no readable `.uproject` |
| 1 | usage | a bad flag, two `.uproject` files in one folder |

## Before writing a name

1. Find the line in use: `<major>.<minor>` from the probe's `engine:` line, else the association.
2. Fetch the page for that line (`reference/api-lookup.md` §2), never a remembered signature.
3. Copy its include path; the folder above `Public/` or `Classes/` is the module for `Build.cs`.
4. Pass every argument when the page shows no defaults; take the replacement of a deprecated member.
5. A type from a plugin needs the plugin enabled in the `.uproject` as well.
6. No page confirms it: write around it, or say so. Never guess a member.

## Descriptor mistakes, from what you see

| The probe prints | Cause | Fix |
|---|---|---|
| `EngineAssociation is still {{ENGINE_ASSOCIATION}}` | the template, unfilled | the engine's `<major>.<minor>`, or the source build's GUID (`reference/engine-discovery.md` §1) |
| `module X is in Modules but no X.Build.cs is under Source/` | an entry with no module behind it | add the module (`unreal-modules-build`) or drop the entry |
| `Type '...' is not a module type` | a made-up `Type` | one of the `EHostType` values (`reference/project-layout.md` §3) |
| `the JSON key is "Enabled", not "bEnabled"` | the C++ member's name written as the JSON key | `"Enabled": true` |
| `depends on X, a module of the project plugin P, which the descriptor disables` | a `Build.cs` dependency on a plugin turned off | enable `P`, or drop the dependency |
| `declares class Y; the target reference names it XTarget` | a target class not named after its file | rename the class to `<File>Target` |
| `ModelContextProtocol is enabled without AllToolsets` | the MCP plugin alone | enable `AllToolsets` too (`unreal-mcp`) |
| `the project is associated with A, the engine at R is B` | another engine than the descriptor names | work on a copy: what a newer engine saves an older one cannot read |
| `is not JSON: line N column M` | a hand edit: a trailing comma, a missing quote | fix that line; the descriptor is strict JSON |

## Discipline

- **Read before writing.** The probe is cheap; a descriptor written from memory is not.
- **Name the engine once** (`--engine` or `UE_ROOT`) and say where it came from; never guess a path.
- **Look the name up for the engine in use**, and quote the page when asked where a name came from.
- **Use the command line first.** Every skill here works without a running editor; the editor
  MCP is an addition, used through `unreal-mcp` when it is configured.
