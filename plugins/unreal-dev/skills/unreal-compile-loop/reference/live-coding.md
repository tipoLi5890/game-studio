# Live Coding, Hot Reload, or a closed-editor rebuild

Live Coding recompiles C++ while the editor (or a game in Play In Editor) keeps running, and patches
the running process. It is quick, and it is the right tool for a narrow kind of change. Everything
else gets a rebuild with the editor closed, where the build output is complete and the process starts
clean.

## 1. Which change needs which

| Change | Live Coding | Close the editor and build |
|---|---|---|
| A function body; a constant inside a function | yes | not needed |
| A default value set in a constructor in the `.cpp` | compiles, but objects that already exist keep the old value | yes, then reopen the level |
| A new function, new member variables, a refactor | only with reinstancing on, and it can still crash | yes |
| A reflected header change: a new or renamed `UPROPERTY` or `UFUNCTION`, a specifier, a new `UCLASS`, `USTRUCT` or `UENUM` | not trusted: this skill's rule is a rebuild | yes |
| A new class file, a new module, a Build.cs, Target.cs or descriptor change | no | yes, after regenerating project files |

The rule is short. When a header's layout or its reflection macros change, close the editor and
rebuild. Live Coding is for bodies.

## 2. In the editor

- Start a compile with `Ctrl+Alt+F11`, in the editor or in the IDE. Work can go on while it runs.
  Its output appears in the Live Coding console.
- Settings: Editor Preferences > General > Live Coding: Enable Live Coding, Startup, Enable
  Reinstancing (on by default), Automatically Compile Newly Added C++ Classes. The module lists
  (Engine Modules, Engine Plugin Modules, Project Modules, Project Plugin Modules, Preload Named
  Modules) choose which modules it patches.
- With Live Coding off, the editor falls back to Hot Reload: slower and less flexible, and more
  tolerant of code that dereferences reinstanced objects carelessly.
- It works in the editor, in Play In Editor, and with a packaged desktop build attached to the
  editor. It is not available on consoles or mobile devices. Which desktop hosts support it depends on
  the engine in use: on Mac and Linux, plan for a closed-editor rebuild and do not count on it.
- A target can build without Live Coding support: `bWithLiveCoding` in Target.cs
  (`unreal-modules-build` → `reference/target-cs.md`).
- Through an editor MCP server, the official plugin's MCP skill can start a Live Coding compile. When
  to use it, and how to check the result from the command line, is `unreal-mcp` →
  `reference/mcp-or-cli.md`.

## 3. Reinstancing

With reinstancing on, existing objects of a changed `UCLASS`, `USTRUCT`, `UENUM`, `UFUNCTION` or
`UDELEGATE` type are replaced by new ones, Blueprint nodes included. Code that cached a pointer to a
replaced object must refresh it. Bind to `ReloadReinstancingCompleteDelegate` or
`ReloadCompleteDelegate` and clear caches there. Shutting the editor down after a reinstancing session
can crash, because old and new destructors meet. Save first.

## 4. The closed-editor rebuild

1. Save in the editor and close it. Check that no editor process for this project is left.
2. Build the editor target (`reference/build-commands.md`), with the log kept.
3. Read the first error (`reference/reading-errors.md`). Rebuild until `build-run: PASS`.
4. Reopen the project. New constructor defaults reach newly created objects; placed instances and
   Blueprint children keep values they saved (`unreal-cpp-reflection` → `reference/object-creation.md` §4).

## 5. Symptoms

| What you see | Cause | Fix |
|---|---|---|
| A change "did nothing" after Live Coding | the change was in a constructor default or a header, or in a module Live Coding does not patch | rebuild with the editor closed |
| The editor crashes right after a Live Coding compile | a layout change without reinstancing, or a cached pointer to a replaced object | rebuild closed; refresh caches in the reload delegates |
| The editor crashes on exit after Live Coding | old and new destructors after reinstancing | save before you quit; restart after layout changes |
| A command-line build fails or changes nothing while the editor is open | the editor holds the module binaries | close it, then build |
