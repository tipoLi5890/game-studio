# Execution path and report wording

Moved out of SKILL.md §4–§5; same numbering. The phases themselves: [`reference/migration-phases.md`](migration-phases.md).

## 4. Execution path

Getting to a connected Editor, the command catalog, and telling an absent Editor from one stuck
at startup is `unity-debug` → `reference/editor-control.md`. Every script here goes under `Assets/Editor/`, compiles, and is then
called with one line:

```bash
unity command script eval --code 'return UnityDev.UrpMigration.MigrationAudit.Run();' --format json --result-only
```

Exit 0 prints the returned line; a script that throws exits 6, with the envelope on stdout.
`script eval` defaults to a 30-second timeout, and past it the call exits 14 while the work may
still be running. A package install or a bake outrunning it is a
**phase boundary**, not a reason to raise the timeout. Each script returns a single `[URP-MIG]`
line assembled from re-read saved state, and logs the same line so it also lands in the console.

> **Version trap.** An Editor the `com.unity.pipeline` package cannot run on starts without its
> server, so it reads as a CLI problem: `unity status` exits 12 (`STATUS_NO_INSTANCES`) while
> `unity editors running` lists the Editor with `reachable: false`. The check is the Editor log:
>
> ```bash
> grep -E 'error CS[0-9]{4}' <Editor.log> | grep -c 'com.unity.pipeline'
> ```
>
> Hits there are an Editor outside the package's range, not a broken CLI. `unity pipeline install`
> and `upgrade` refuse Unity 6000.5.0 to 6000.5.2 outright; for any other line, read the package
> changelog. **This bites here more than anywhere else**: a project still on the built-in
> pipeline is often on an older Editor by the same history.

## 5. Report wording

- **`Complete`** only when every Phase 4 gate is true. Not one of them, not most of them.
- **`Partial migration`** when the pipeline and materials landed but post-processing
  persistence, legacy disablement, the bake, the probes or a saved-state check is still open.
- **`Manual follow-up`** names the items precisely: the old stack's screen-space reflections, a
  specific custom shader, a `GrabPass`, a replacement shader, a package-owned shader.

> **A report whose next steps include "rebake lighting" or "refresh probes" is partial by
> definition.** Those are the phase, not a suggestion after it. Do not pair them with
> "complete", and do not open the answer with "successfully migrated" while any gate is false.
