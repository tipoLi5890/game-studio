# Iris

Iris is an alternative replication system that runs beside the default one. It is
**experimental and opt-in**: a project gets the default system unless it switches Iris on in
four places. The courier uses the default system; everything else in this skill describes it.

## 1. When to consider it

- Stay on the default system unless the project has a reason it can name and test (a profile of
  replication cost, a feature that needs Iris). Experimental features can change between engine
  versions; the project's engine version is in its `.uproject`.
- Existing replicated properties and RPCs need only small changes, so the declarations,
  registrations and RPC rules in `reference/properties.md` and `reference/rpcs.md` still apply,
  and `scripts/rep_lint.py` reads them the same way.

## 2. Switching it on

| Where | What |
|---|---|
| The `.uproject` | enable the plugin `Iris` |
| The game module's Build.cs | `SetupIrisSupport(Target);` |
| The Target.cs | `bUseIris = true;` |
| `Config/DefaultEngine.ini`, `[SystemSettings]` | `net.SubObjects.DefaultUseSubObjectReplicationList=1` and `net.Iris.UseIrisReplication=1`, both required |

```ini
[SystemSettings]
net.SubObjects.DefaultUseSubObjectReplicationList=1
net.Iris.UseIrisReplication=1
```

Build.cs details: `unreal-modules-build` → `reference/build-cs.md`; Target.cs details:
`unreal-modules-build` → `reference/target-cs.md`; how the ini files layer:
`unreal-config-logs` → `reference/ini-stack.md`.

- The first setting concerns subobjects: a project that replicates subobjects
  (`reference/properties.md` §4) checks them first in the two-player run after switching (§3).
- A net driver uses Iris when its `IrisNetDriverConfigs` entry enables it.

## 3. Comparing the two systems

`-UseIrisReplication=1` and `-UseIrisReplication=0` on the command line choose the system for one
run, so the same two-player check (`reference/ownership-and-relevancy.md` §6) can run once with
each and the results be compared. A difference points at code that relied on behaviour of one
system; the declarations themselves are shared.

## 4. Iris mistakes by symptom

| Symptom | Cause | Fix |
|---|---|---|
| Nothing changed after the ini edit | one of the four pieces is missing (the plugin, Build.cs, Target.cs, the ini) | set all four (§2) |
| Replicated subobjects behave differently after the switch | subobject replication follows the subobject setting of §2 | compare with `-UseIrisReplication=0` (§3) |
| A behaviour differs only with Iris | code relying on the default system's behaviour | run both with `-UseIrisReplication` (§3) and narrow it down |
