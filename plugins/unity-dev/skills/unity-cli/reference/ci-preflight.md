# CI preflight: the workflow file, the gate, and the cache key

> Part of the `unity-cli` skill. Exit codes and the envelope are in `SKILL.md`; test and build
> grammar is in `reference/ci-surface.md`.

Three commands stand in front of a pipeline: `unity ci init` writes the workflow,
`unity doctor --ci` refuses to start a long step on a machine that cannot finish it (there is no
separate `preflight` command; this is it), and `unity cache key` keys the `Library/` cache.

---

## 1. `unity ci init`: write the workflow instead of assembling it

```bash
unity ci init --dry-run --format json                     # data.content holds the file; nothing written
unity ci init                                             # GitHub Actions: .github/workflows/unity.yml
unity ci init --provider gitlab                           # .gitlab-ci.yml
unity ci init --project-path ./CourierRun --target Android --shards 4 --overwrite
```

`--project-path` is a **flag** here, defaulting to the working directory, unlike `build`, `test`
and `cache key`, which take the project as an operand. The templates are inside the binary, so no
network is involved and the file matches the CLI that wrote it.

**What the generated GitHub workflow does, in order:** mask the credentials · install the CLI ·
restore the download cache and `Library/` under a `unity cache key` key · install the Editor's
runtime libraries and the project's Editor (`unity install <version> --yes --accept-eula`, with the
target's module) · `unity license activate` from a serial · `unity doctor --ci` · the tests with
NUnit and JUnit reports · the build · upload the reports and the build · **`unity license return
--yes` under `if: always()`**, so a failed or cancelled job still hands the seat back. That last
step is the one a hand-written workflow forgets. With `--shards` the tests become a matrix with a
cached test inventory, and the build moves to a job of its own so it does not run once per shard.

**Derived from the project:** the Editor version from `ProjectSettings/ProjectVersion.txt` and,
where the target names one, the module (`Android` → `android`). Desktop targets get no module,
because each has several variants; name the install step's `--module` yourself.

**Secrets are referenced by name only:** `UNITY_SERVICE_ACCOUNT_ID`,
`UNITY_SERVICE_ACCOUNT_SECRET` and `UNITY_LICENSE_SERIAL`. A service account covers Unity
services, not an Editor licence, so the licence comes from the serial; the floating-server and
offline `.ulf` activations ship beside it as commented alternatives.

**Scripted runs.** Under `--non-interactive`, a machine `--format` or redirected stdout nothing is
asked: unpassed choices fall to their defaults, and an existing workflow without `--overwrite` is
exit `2`. Exit `2` also covers an unknown `--provider`, an invalid `--target` and `--shards 1`
(sharding takes `2` to `64`; leave the flag off for one job). Exit `11` means the directory is not
a Unity project. `data` is `{provider, paths[], editorVersion, buildTarget, module, shards, dryRun}`
plus `content` on a dry run.

**Sharding.** `--shard N/M` splits an NUnit report from an earlier run, because listing the tests
means running them. The generated matrix handles both hard cases:

- **No inventory yet:** shard 1 runs the whole suite to lay one down and the others exit at once,
  so the first run is green at the price of one unsharded suite.
- **A stale inventory** would leave a new test in no shard, green because it ran nowhere. The
  stored inventory is keyed on a hash of the repository's `.cs`, `.asmdef`, `.asmref` and
  `packages-lock.json` files, so a code change re-seeds it. (`unity cache key` ignores script
  edits by design, which is right for `Library/` and wrong here.)

## 2. `unity doctor --ci`: a verdict, not a report

```bash
unity doctor --ci --format json
unity doctor --ci --skip-license          # a runner that gets its licence another way
```

`data` is `{platform, arch, cliVersion, verdict, checks[]}`; each check carries `id`, `status`
(`pass`, `warn`, `fail`, `info`), a stable `code` (`LICENSE_OK`, `DISK_SPACE_OK`,
`EDITOR_NO_PROJECT`, …), `blocking` and a localized `message`. It asks whether this machine could
finish a build or a test: a licence, the Editor the project needs (run it from the project),
disk headroom and Unity's services. The exit is non-zero when a blocking check fails; a `7` means
a service could not be reached and is worth one retry, anything else is a provisioning fix. Read
the failing rows from `data.checks[]` by `code`.

`--ci` is never inferred from `CI=true`: without it you get the human diagnostic report.

## 3. `unity cache key`: one hash for the runner's cache step

```bash
unity cache key . --target Android --format json
unity cache key . --target Android --format human     # the bare key, one line
unity cache key . --component editor --format human
```

A hash over what invalidates a project's `Library/`: the Editor version, the resolved package set
(`Packages/packages-lock.json`, else `manifest.json`) and optionally `--target`. Scenes, scripts
and assets do not move it, and it is the same on every machine. `--format json` returns `key`,
`compositeKey`, `algorithm` and each component's value and hash in `components`;
`--component editor|packages|target` prints one component, for the restore-keys ladder.
**`--format human` prints the bare key**; piped output without it is a `tsv` table like every
other command, so name the format inside a substitution:

```yaml
- id: librarykey
  run: printf 'hash=%s\n' "$(unity cache key CourierRun --target Android --format human)" >> "$GITHUB_OUTPUT"
- uses: actions/cache@v4
  with:
    key: Library-${{ steps.librarykey.outputs.hash }}
    restore-keys: Library-
    path: CourierRun/Library
```

Exit `2` for an unknown `--target` or `--component` (a typo would key a cache nothing matches);
exit `11` when the directory is not a Unity project.

## 4. A pipeline, in order

```bash
set -euo pipefail
unity doctor --ci                                # environment gate
unity license status --format json               # branch on data.active
unity projects require . --yes --timeout 1800    # install the project's Editor if absent
unity projects verify . --strict                 # no Editor launched
unity vcs merge-setup --check                    # exits 4 while the merge driver is not wired
python3 scripts/unity_run.py test . --mode EditMode --results Logs/edit.xml --timeout 900
python3 scripts/unity_run.py build . --profile "Android Release" --output Builds/courier.aab --timeout 3600
```

`unity projects verify` reads the asset tree from disk: `--check` takes `META_MISSING`,
`META_ORPHAN`, `GUID_DUPLICATE`, `CONFLICT_MARKERS`, `MANIFEST_INVALID`, `EDITOR_VERSION_DRIFT`
(with `--expect-editor <version>`), and `--strict` makes warnings errors. It is the cheapest gate
in the list and the only one that catches a conflict marker inside a `.unity` file before a build
spends twenty minutes on it. `unity projects clean . --dry-run` lists the regenerable folders with
their sizes and deletes nothing.
