# The CI surface: test, build, run, fan-out, reserved flags

> Part of the `unity-cli` skill. Exit codes, the envelope and the runner are in `SKILL.md`; a
> kept-open Editor is `reference/live-editor.md`; the workflow file and preflight are
> `reference/ci-preflight.md`.

`scripts/unity_run.py` wraps every command on this page with a wall clock and a verdict. What
follows is what the CLI itself does underneath, for reading a verdict and for the flags the runner
passes through after `--`.

---

## 1. The exit codes a CI step branches on

| Exit | For the step | Examples |
|---|---|---|
| `2` | **The command line is wrong.** Fix the script | unknown option (`--testFilter`: the flag is `--filter`), a value outside its choices |
| `11` | **What it names does not exist** | `NOT_A_PROJECT` (no `ProjectSettings/ProjectVersion.txt`), `EDITOR_NOT_INSTALLED` |
| `6` | **It ran and failed, or refused** | compile error, failed build, a reserved Editor flag after `--` (§8), the project open in another Editor |
| `8` | **`unity test` only: a red suite.** A verdict, never retried | some tests failed |
| `14` | **Out of time** (`TEST_TIMED_OUT`, `BATCH_TIMEOUT`) | the CLI's `--timeout` fired |

A retry rule of "non-zero and not 2" re-runs a red suite until it flakes green. Match `8` and stop
(`unity-debug` → `reference/harness-trust.md`). `6` is not retryable either: read
`errors[0].code` and fix the cause. The project path is checked before the reserved flags, so a
nonexistent path is `11` whatever follows `--`.

`--format github` turns a failure into an `::error::` annotation for GitHub Actions and carries
the **localized** message; pin the runner's `unity language` if anyone reads it.

## 2. `unity test`: the report

`unity test` launches the Editor with `-batchmode -runTests -projectPath <p> -testResults <abs>
-testPlatform <mode>`, **no `-quit`** (the runner exits by itself once the report is written) and no
`-logFile` (the Editor writes its default log; on macOS `~/Library/Logs/Unity/Editor.log`).
`unity test` has no `--log-file`.

```bash
unity test . --mode EditMode --output Logs/edit.xml --timeout 900 --format json
unity test . --mode PlayMode --report-format nunit,junit --output Logs/play.xml --junit-output Logs/play-junit.xml
```

- `--output` defaults to `test-results.xml` **in the working directory**, not the project; missing
  parent folders are created.
- **A timed-out run leaves an old file at `--output` in place.** Delete it before the run, or
  compare its mtime, or a stale pass is read as this run's.
- On success `data` is `{projectPath, output, reports: {nunit, junit}, coverage: {requested,
  enabled, output}}`. On `6`, `8` and `14`, `data` is `null`: read the report from the path you
  passed.
- `--report-format nunit|junit|nunit,junit`. With `junit` alone, `--output` is the JUnit file;
  `--junit-output` applies only when both are produced. Name it then; do not guess its path.
- The verdict is the XML's `<test-run … result total passed failed skipped>`, not the exit code
  alone: `0` with `total="0"` ran nothing.

## 3. Coverage

```bash
unity test . --coverage --coverage-output Logs/coverage --coverage-options "generateHtmlReport"
```

`--coverage` needs the Code Coverage package in the project. `--coverage-output` defaults to
`CodeCoverage` in the working directory; `--coverage-options` is a semicolon-separated string for
the package. Gate on `data.coverage.enabled` and on a non-empty coverage folder: a green suite
with `requested: true, enabled: false` collected nothing.

## 4. Sharding, retries and reruns

| Flag | Reading |
|---|---|
| `--shard <n/m>` | Run slice `n` of `m`, so parallel jobs split one suite |
| `--shard-inventory <path>` | The full-run report the slices are computed from; defaults to the unsharded `--output` |
| `--retries <n>` | `0`–`10` extra runs of a failing test; one that passes on a retry is reported **flaky** |
| `--rerun-failed` | Only the tests that failed in the previous report |
| `--affected` · `--since <ref>` | Only the tests a change can reach through the GUID graph (`reference/version-control.md` §7); the whole suite when it cannot tell |
| `--affected-compare` | Run everything and report what `--affected` would have skipped, and how many of those failed |

> `--retries` reports a flake; it does not launder one. The verdict a suite gives is its first,
> and a flake label is a bug report (`unity-debug` → `reference/harness-trust.md`).

`unity watch test . --mode EditMode --timeout 600` re-runs the affected tests each time a project
file changes: a developer loop, not a CI step.

**Splitting on one machine is a different job.** `--shard` slices a suite across CI jobs, each with
its own checkout. Test lanes run several Editors on **one** checkout, each in a project folder
whose `Assets` and `ProjectSettings` link back to the repo; you choose the split (EditMode beside
PlayMode, or by category or assembly) and the merge is yours: `unity-debug` →
`scripts/merge_results.py` refuses a stale shard and a test that ran twice, and, given a full
unsplit NUnit report as its inventory, a test that ran nowhere. `unity-debug` →
`reference/parallel-runs.md`.

## 5. `unity build`

Exactly one strategy:

| Strategy | Flags | Notes |
|---|---|---|
| Build profile (Unity 6) | `--profile "<name or .asset path>"` + `--output` | The profile fixes the target; the supported route for partner platforms. `--list-profiles`, `--create-profile <target>` |
| Built-in player build | `--target <target>` + `--output` (required) | `--list-targets` prints the valid names |
| Your own method | `--target <target>` + `--execute-method Builder.PerformBuild` [+ `--output`] | `--output` reaches your method as `-buildOutput`; **the method has to honour it** |

```bash
unity build . --target StandaloneOSX --output Builds/Courier.app --timeout 3600 --no-tail --format json
unity build . --profile "Android Release" --output Builds/courier.aab --android-export-type aab --timeout 3600
```

What it does: launches `-batchmode -nographics -quit -projectPath <p> -buildTarget <t>` plus the
target's output flag, `-logFile <project>/Logs/build-<target>-<timestamp>.log` (or `--log-file`),
and anything in `--args` (shell-split, §8). Under `--format json`, stderr carries NDJSON progress
lines and stdout the envelope. A second `unity build` of the same project refuses to start while
the first runs.

On success `data` is `{target, logFile, version, editorErrors[], provenance, outputPath}`.
**A failed build (exit `6`) still reports `outputPath`**, with nothing there: verify the artifact
exists, never the field. Compile errors are on stderr and in the log.

**Provenance.** A manifest is written with every build, its path in `data.provenance`: inside the
output for a macOS `.app` (`unity-build.provenance.json`), beside the output for a failed build,
beside the log file when there is no `--output`. It holds the schema version, the generator and its version,
outcome, exit code, start and end times, Editor version, changeset and architecture, build target
and log file, and every package version from `packages-lock.json`. Keep it; it answers "which
packages went into this build". `--provenance-path` moves it, `--no-provenance` drops it.

**Other flags.** `--versioning-strategy semantic|tag|custom|none` (default `none`;
`--build-version` only under `custom`; on a `--profile` build `semantic` and `tag` read git and
stop on an uncommitted tree or outside a repository). `--allow-dirty-build` skips the uncommitted-changes guard; leave it off. `--timeout`
(env `UNITY_BUILD_TIMEOUT`) is off by default. `--allow-install` installs a missing Editor.
`unity build run .` launches the last successful build without rebuilding.

### Android

`--android-export-type apk|aab|android-studio-project` (default `apk`),
`--android-version-code <N>`, `--android-target-sdk-version <N>`,
`--android-symbol-type none|public|debugging`, the keystore set (`--android-keystore-base64` with
`--android-keystore-password` and `--android-key-alias`, optionally
`--android-key-alias-password`), and `--android-debug-key`, which signs with Unity's debug key and
cannot be combined with the keystore set. A `--profile` build applies the export type and version
code too.

> **Argv is readable by every process on the machine.** A keystore password in a flag is in `ps`
> and in shell history. Use a committed build script that reads a gitignored env file:
> `unity-android-release`.

### Building through an open Editor

`unity build` starts its own Editor. With the project already open (`reference/live-editor.md`),
build inside it with the Pipeline's `unity command build run`, whose parameters come from
`unity command build run --help` on the connected Editor.

## 6. `unity projects exec`: fan-out across the Hub registry

```bash
unity projects exec --filter "name:Courier*" --parallel 2 --continue-on-error --dry-run --format json -- ./tools/check.sh
```

`--filter` is repeatable and AND-ed: `name:<glob>` (the default for a bare glob; path-aware, so
`name:**/work/*` selects by location), `version:<glob>`, `pinned[:<bool>]`. `--parallel` defaults
to `1`. The tail after `--` is **not run through a shell**: `&&`, `|` and `>` are plain arguments,
so put a chain in a script. Each run gets `UNITY_PROJECT_PATH` and `UNITY_EDITOR_VERSION`.

> **A filter that matches nothing exits `0`**, with `data.summary.total: 0` and a warning. Run
> `--dry-run --format json` first and assert the count of `data.projects[]` (`name`, `path`,
> `version` each).

## 7. `unity run`: a batch run, or one Editor command

```bash
unity run . --timeout 600 --log-file Logs/run.log --no-tail -- -executeMethod Builder.Build
unity run . --command "courier.probe dispatch" --timeout 300 --format json -- --route market
```

**`-executeMethod` runs.** The CLI launches `-batchmode -quit -projectPath <p>` and your arguments.
`-logFile` is added **only when `--log-file` is given**, and that log streams to stderr unless
`--no-tail`; without it Unity writes its default log. Success is `{projectPath}` and nothing about
your method: an exception, a missing method and `EditorApplication.Exit(3)` are all `6`, and
`--timeout` is `14` `BATCH_TIMEOUT` with no Editor left behind.

> **`-quit` means deferred work can be skipped and still exit `0`.** An `EditorApplication.delayCall`
> scheduled by the method never ran, and the run reported success. Only a sentinel line your
> method logs as its last act proves the work finished; `unity_run.py run --sentinel` checks for
> it. For long async work use `unity_run.py raw` without `-quit` (`reference/editor-binary.md` §5).

**`--command` runs.** The args after `--` are parsed against the Editor command's own schema, not
forwarded to Unity. The Editor gets `-batchmode -automated -projectPath <p> -logFile`, no `-quit`,
and an Editor already holding the project is reused. `data` is `{projectPath, command, parameters,
result, reusedRunningEditor, success}` (plus `logFileApplied` with `--log-file`). An unknown name
(`13`) and an unknown parameter (`2`) are found only after the Editor starts, so they cost a
launch. The project needs `com.unity.pipeline`.

## 8. Reserved flags: the one list

Each command manages some Editor flags itself and refuses them in what you forward: after `--` for
`run` and `test`, inside `--args` for `build` and `open`. The refusal is exit `6` `COMMAND_FAILED`
before launch. Matching ignores case and accepts `-x`, `--x` and `-x=value`.

| Command | Refused | Passed through, for example |
|---|---|---|
| `run -- …` | `-batchmode -quit -projectPath -useHub -hubIPC -EnableCacheServer -cacheServerEndpoint`, and `-logFile` when `--log-file` is given (always, through `unity_run.py run`, which passes `--log-file`) | `-executeMethod -buildTarget -runTests -nographics -logFile` (without `--log-file`) |
| `test -- …` | `-batchmode -quit -projectPath -runTests -testPlatform -testResults -testFilter -useHub -hubIPC -enableCodeCoverage -coverageResultsPath -coverageOptions -EnableCacheServer -cacheServerEndpoint` | `-logFile -testCategory -assemblyNames -nographics` |
| `build --args` | `-batchmode -quit -projectPath -useHub -hubIPC -buildTarget -buildTargetGroup -buildOutput -logFile -executeMethod -activeBuildProfile -build -EnableCacheServer` | flags Unity does not reserve, such as your method's own |
| `open --args` | `-projectPath -useHub -hubIPC` | `-batchmode -quit -logFile -buildTarget -skipUpgradeDialogs` |

Use the CLI's flag instead of the refused one: `--mode` for `-testPlatform`, `--filter` for
`-testFilter`, `--coverage*` for the coverage trio, `--target` and `--output` for the build pair,
`--accelerator` for the cache server, `--log-file` for `-logFile` on `run` and `build`.

## 9. The Pipeline package

```bash
unity pipeline editors --format json                 # every Editor and its package state
unity pipeline list-versions --format json           # data.latest, data.versions[]
unity pipeline install --project-path . --version 1.0.1
unity pipeline upgrade --project-path .
```

`--version` on `pipeline install` pins the package version. `--force` re-resolves to the latest
even when installed. Both commands refuse Unity 6000.5.0 to 6000.5.2, where the package cannot
start (exit `6`, `PIPELINE_EDITOR_UNSUPPORTED`, before `Packages/manifest.json` is touched); update
the Editor rather than forcing it. Each also writes or refreshes the `unity-pipeline` agent skill
in the calling agent and in any client where a Unity skill is already installed; pass
`--no-skill` whenever an agent or a script runs them (`reference/mcp-and-shell.md` §3).
