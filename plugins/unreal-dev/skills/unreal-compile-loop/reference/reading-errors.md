# Reading a build log

A build runs in phases. An error stops its own phase and every later one, so the first error in the
log is the one to fix. The last lines are a summary that counts the errors above them.

| Phase | What runs | How its errors look | Owner of the fix |
|---|---|---|---|
| 1. Rules | the build tool compiles every `.Build.cs` and `.Target.cs` | a C# error, `error CS<nnnn>`, in a rules file | `unreal-modules-build` |
| 2. Target checks | the build tool resolves modules, plugins and settings | a line that starts with `ERROR:` or `Error:`, naming a module, a plugin or a setting | `unreal-modules-build` → `reference/target-cs.md`, `reference/descriptors.md` |
| 3. Header tool | the header tool parses every header with reflection macros | a header path and line, and a message about a macro, a specifier or a `.generated.h` | `unreal-cpp-reflection` |
| 4. Compiler | MSVC or Clang on each `.cpp` | `error C<nnnn>` (MSVC) or `file:line:col: error:` (Clang); "cannot open include file" or "file not found" for a header | the code; `unreal-modules-build` → `reference/link-errors.md` for headers |
| 5. Linker | each module, then the target | `error LNK<nnnn>` / "unresolved external symbol" (MSVC), "undefined symbol" or "Undefined symbols for architecture" (Clang linkers) | `unreal-modules-build` → `reference/link-errors.md` |

The header tool runs before the compiler. A header-tool error means no `.cpp` was compiled, and the
compiler errors a stale build might show are not real yet.

## 1. The loop

```bash
python3 scripts/build_run.py run --engine "$UE_ROOT" --target CourierRunEditor --platform Win64 \
    --configuration Development --project CourierRun/CourierRun.uproject --log-out build.log
python3 scripts/build_run.py log build.log                       # judge a saved log again
```

1. Run the build with the log kept.
2. Read the first `ERROR <kind> line <n>` line and the `HINT` under it.
3. Fix that one cause. Ten errors from one missing include are one error.
4. For an include or link error, ask which module, macro or body is missing:
   `unreal-modules-build`'s `module_graph.py classify build.log --project CourierRun`.
5. For a header-tool error, lint the header: `unreal-cpp-reflection`'s `reflection_lint.py`.
6. Rebuild. Stop when the verdict is `build-run: PASS`, then run the tests
   (`unreal-automation-tests` → `reference/running-tests.md`).

## 2. What build_run.py prints

- `command:` the command it ran; `build script:` and `found build script:` when it searched the engine.
- `log:` where the whole output went.
- Up to `--max-errors` (default 10) lines of `ERROR <kind> line <n>: <text>`. The kinds are
  `header-tool`, `include`, `link`, `rules`, `compile` and `build-tool`. They are a heuristic: the
  build tool's line layout is not documented, so read the log around any `compile` or `build-tool` line.
- `HINT the first error is <kind>: ...`, naming the skill that owns it.
- The verdict: `build-run: PASS exit 0, 0 error lines, ...`, `FAIL ...` (an error line, or a non-zero
  exit with none), or `UNVERIFIED ...` (no engine, no build script, a timeout, no output). Exit 0, 2, 3.

A `log` verdict of PASS says only that no error line matched. A log cut off halfway also passes, so
look for the build tool's own closing lines before calling it a success.

## 3. Classic symptoms

| What you see | Cause | Fix |
|---|---|---|
| The log ends with an error count and a failed result, and the last error looks unrelated | later errors are consequences | fix the first error only, rebuild |
| Exit 0, yet an error line in the log | a wrapper swallowed the code, or the error was in a step that did not fail the run | treat it as a failure; `build_run.py` does |
| Errors only in a unity build, or only outside one | a missing include hidden by a neighbouring file | build once non-unity (`reference/build-commands.md` §5) |
| "cannot open include file" for a `.generated.h` | header tool produced nothing for that name | `unreal-cpp-reflection` |
| The build is refused because the editor target changes the shared build environment | a Target.cs setting | `unreal-modules-build` → `reference/target-cs.md` §3 |
| A build fails while the editor is open, or the editor keeps old code after a command-line build | the running editor holds the modules the build replaces | close the editor and rebuild, or use Live Coding (`reference/live-coding.md`) |
| The editor offers to rebuild modules when it opens the project | its binaries are older than the sources, or were built by another engine | close it; build the editor target here, where the errors are readable |
| Many errors after an engine upgrade | deprecated or renamed APIs, or the generated target settings of the old engine | read the first error; `unreal-modules-build` → `reference/target-cs.md` §2 |

Engine and editor logs after the build (start-up, crashes, a commandlet's output) are
`unreal-config-logs` → `reference/logging.md`.
