# Include and link errors: which module, which macro, which body

Most errors after "it compiled in my head" come from one of four places. The header lives in a module
the Build.cs does not list. A class is not exported from its module. A function was declared and never
defined. Or the module itself is not built. `scripts/module_graph.py classify` reads a build log and
names the likely one for each error line:

```bash
python3 scripts/module_graph.py classify Saved/build.log --project CourierRun
python3 scripts/module_graph.py classify - < build.log         # from standard input
```

Each error becomes `CLASS <kind> line <n>: <excerpt> -> <fix>`. The kinds are `missing-module`,
`missing-export`, `missing-body`, `generated-include`, `private-header`, `rules-file`, `header-tool`,
and, when nothing matched, `unknown-symbol`, `unknown-header` or `other`. `--project` adds the
project's own classes and headers to the engine table. Exit 0 means no error line, 2 means error
lines were classified, 3 means the log could not be read or was empty.

## 1. How the toolchains say it

| Toolchain | Header not found | Symbol not found |
|---|---|---|
| MSVC (Windows) | `fatal error C1083: Cannot open include file: '<file>': No such file or directory` | `error LNK2019: unresolved external symbol "<symbol>" referenced in function ...`, `error LNK2001: unresolved external symbol ...`, then `fatal error LNK1120` with the count |
| Clang (Mac, Linux) | `fatal error: '<file>' file not found` | the linker's `undefined symbol: <symbol>`; Apple's linker prints `Undefined symbols for architecture <arch>:` and one `"<symbol>", referenced from:` line per symbol |

Fix the first one. `LNK1120` and the linker's summary only count the errors above them.

## 2. Header not found

| The header | Cause | Fix |
|---|---|---|
| an engine or plugin header (`EnhancedInputComponent.h`) | its module is not in this module's Build.cs | add the module (`reference/build-cs.md` §2): public when a `Public/` header includes it, private otherwise; for a plugin module, enable the plugin too (`reference/descriptors.md` §3) |
| another project module's `Public/` header | that module is not listed | list it; if it lists this module back, break the cycle (`reference/build-cs.md` §5) |
| another module's `Private/` header | private headers stay inside their module | move the header to that module's `Public/`, or stop including it |
| `<Name>.generated.h` | the header declares no reflected type, the include is not named after the header's file, or the header-tool step failed earlier | `unreal-cpp-reflection` (run `reflection_lint.py` on the header); fix the first error in the log |
| a header that exists, at a path that does not match | the include path is relative to the wrong folder | write it as the API page gives it, relative to the module's `Public/` |

## 3. Symbol not found

| The symbol | Cause | Fix |
|---|---|---|
| a member of an engine or plugin class (`UAbilitySystemComponent::...`) | the module is not linked: not in Build.cs | add the module, as above |
| a member of a class in another project module | the class has no `<MODULE>_API`, or only `MinimalAPI` (type information, no callable functions), or the module is not listed | add `COURIERRUN_API` (the owner module's macro) to the class, and list the module |
| `<Class>::<Name>_Implementation` | a `BlueprintNativeEvent`, `Server` or `Client` function without its body | define `<Name>_Implementation` in the `.cpp` |
| `<Class>::<Name>_Validate` | `WithValidation` without its `bool` function | define it, with the same parameters |
| `<Class>::GetLifetimeReplicatedProps` | declared, never defined | define it (`unreal-replication` → `reference/properties.md`) |
| `<Class>::StaticClass` of a project class, from another module | the class is not exported, or its module is not linked | the API macro and the dependency, as above |
| a function of your own class | declared and never defined, defined with a different signature or in another class, or in a `.cpp` of a module the target does not build | match the definition to the declaration; check `ExtraModuleNames` and the descriptor |

The module API macro exists because modules are separate DLLs in a modular build. Without
`__declspec( dllexport )` on the class, the module that compiled it does not export the symbol, and
the module that uses it cannot import it. A monolithic build has no DLLs and the macro expands to
nothing. So a missing macro can link in a monolithic build and still fail in the editor's modular
one: build the editor target before you trust the export.

## 4. Linked, then refused at start

| Symptom | Cause | Fix |
|---|---|---|
| The editor reports a module it cannot load | the module is in a descriptor but not built for this target, or a `Name` does not match the folder | `module_graph.py check`; build the editor target |
| A game build fails on `UnrealEd` | a runtime module lists it outside an editor guard | `reference/build-cs.md` §3 |
| A plugin module's classes are missing in the editor | the plugin is not enabled, or loads too late | `reference/descriptors.md` §3, `PreDefault` |
