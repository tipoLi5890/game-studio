# Everyday commands: install, editors, projects, diagnosis, configuration

> Part of the `unity-cli` skill. Exit codes and the envelope are in `SKILL.md`.
> `unity <command> --help` is the authority on flags.

## 0. Installing and updating the CLI

| Install | Updates through |
|---|---|
| Unity Hub (installs the CLI and updates it; the Hub's updates cannot be switched off) | the Hub |
| `curl -fsSL https://unity.com/install.sh \| bash` (macOS, Linux; `UNITY_CLI_HOME` moves it to `<dir>/bin`) | `unity self-update` |
| `brew install --cask unity-cli` | `brew upgrade unity-cli` |
| `winget install Unity.CLI` (an MSIX package, stable releases only) | Windows in the background, and `unity self-update` |
| The `unity-cli` package from Unity's apt or dnf repository (setup on docs.unity.com → Unity CLI → *Use the Unity CLI*; the `stable` suite carries releases, `unstable` betas) | `apt upgrade unity-cli` · `dnf upgrade unity-cli` |

```bash
unity self-update --check
unity self-update --changelog
unity self-update --target 1.1.0          # pin; plain `unity self-update` returns to the newest
unity self-update --rollback              # the previous binary (not for MSIX installs)
unity changelog --target 1.1.0
unity diagnose update                     # why this install is or is not updating
unity config update-check off             # silences the notice only; the Hub still updates
```

The CLI needs macOS 14, Windows 10 21H1, or Linux with glibc 2.31 (Ubuntu 20.04, Debian 11,
RHEL 9). After any install, `unity version` and a new shell if `unity` is not on `PATH`.

## 1. Editors and modules

```bash
unity releases --stream lts --limit 5 --format json
unity install <version> --module android --module ios --yes --accept-eula
unity install <version> --list-modules            # module ids and their accepted aliases
unity install <version> --dry-run
unity install <version> --resume                  # finish an interrupted install
unity install-modules --editor-version <version> --module android --retries 3
unity editors --installed --format json           # did it land?
unity editors path <version> --format json        # data.path: the install directory
unity editors info <version>
unity editors upgrade --all --dry-run             # newest patch in each release line
unity editors prune                               # report editors no registered project uses
unity editors verify <version>                    # files and modules present on disk
unity terms status <version>                      # Editor Software Terms accepted?
```

`--module` takes several ids at once or repeated. **One failed module does not abort the batch**:
read each item's status in the output, not only the exit code. Another install in progress is exit
`9`; `--no-wait` fails at once instead of queueing and `--timeout <s>` bounds the wait.
`UNITY_INSTALL_MAX_CONCURRENT_DOWNLOADS` (`1` to `16`) sets parallel downloads. A version not
installed is exit `11` `EDITOR_NOT_INSTALLED`. On macOS the binary is
`<data.path>/Unity.app/Contents/MacOS/Unity`; `scripts/unity_run.py which --project .` prints it
for a project.

## 2. Projects and templates

```bash
unity templates --editor-version <version> --format json    # real template ids; never guess one
unity projects create CourierRun --output-dir ~/Unity --editor-version <version> --template 2d --no-cloud --non-interactive --format json
unity projects create CourierBare --output-dir ~/Unity --editor-version <version> --template 2d --bare --no-cloud
unity projects info . --format json
unity projects require . --yes            # install the Editor the project needs, if missing
unity projects upgrade . --to <version> --yes
unity projects remove ~/Unity/CourierBare # deregister from the Hub; files stay
```

**`projects create` adds `com.unity.pipeline` by default** and reports it in `data.pipeline`
(`requested`, `installed`, `version`); `data.steps[]` lists each scaffolding step with its
status. `--bare` creates the project from the template alone: no Pipeline package, the other
scaffolding steps `skipped` with reason `BARE`, no `pipeline` key. `--template 2d` and `3d` resolve
to that Editor's URP templates. A signed-in run links the project to a new Unity Cloud project
unless `--no-cloud` (or `UNITY_NO_CLOUD`); `--install-editor` installs a missing Editor first.
`--output-dir` is the **parent** directory; its old spelling `--path` still works with a warning.
Every create registers the project in the Hub.

Creating with version control in one step, the token on stdin:

```bash
unity projects create CourierRun --output-dir ~/Unity --vcs github --git-namespace courier-org --git-repo courier-run --git-visibility private --git-token-from-stdin --git-lfs --no-initial-commit
unity projects create CourierRun --output-dir ~/Unity --vcs uvcs --vcs-region <region>
```

`--no-initial-commit` matters: a commit taken before packages resolve and `.meta` files exist is
one you amend at once. A token in argv or expanded from a variable is visible in the process list.

**`unity projects audit --project-path .` opens Project Auditor in the project's running Editor,
ready for a person to run an analysis; it does not run the analysis or return findings.** It
installs the package if needed (`--timeout` bounds that), needs Unity 6 or later, refuses while the
project has compile errors, and takes `--workflow <page>` or `--report <file.projectauditor>`.

`unity projects verify . --strict` checks the asset tree without an Editor: `reference/ci-preflight.md`
§4. `unity projects clean . --dry-run` and `unity projects size .` report disk use.

## 3. Diagnosing the tool

```bash
unity doctor --format json                # auth, editors, recent errors, proxy, PATH
unity license status --format json        # data.active, data.signedIn, data.licenses[]
unity auth status --format json           # data.loggedIn, data.sessionState
unity env --format json                   # Hub paths and version
unity diagnose proxy
unity diagnose accelerator
unity logs --tail 50                      # the Hub's own log
unity logs --console --project-path .     # the running Editor's console
unity bug --title "Depot gate test hangs" --steps "unity test . --mode EditMode" --share-project .
```

> **`unity logs` reads the Hub log** unless `--console` is given. Neither is the log of a batch
> run: `unity test` and `unity run` without `--log-file` leave it in the Editor's default log
> (`~/Library/Logs/Unity/Editor.log` on macOS); `unity build` writes `Logs/build-*.log`.

## 4. Conventions and configuration

| | |
|---|---|
| Output | `--format human\|json\|tsv\|ndjson\|github` (`--json` = `json`). Redirected output defaults to `tsv` |
| Scripts | `--non-interactive --no-banner`; `--yes` is per command, not global |
| Env | `UNITY_`-prefixed (`UNITY_FORMAT`, `UNITY_NON_INTERACTIVE`, `UNITY_PROJECT_PATH`, `UNITY_EDITOR_VERSION`, `UNITY_RUN_TIMEOUT`, `UNITY_TEST_TIMEOUT`, `UNITY_BUILD_TIMEOUT`, `UNITY_NO_UPDATE_CHECK`). **A flag beats an env var** |
| Language | `unity language --set <code>` changes every message, error messages included |
| Agent hints | `UNITY_NO_AGENT_HINTS` stops the once-a-day skill suggestion |

```bash
unity config path                          # where settings live
unity config get <key>
unity config set build.target StandaloneOSX
unity config resolve build.target .        # the value a build would use, and its source layer
unity config accelerator <host:port>
unity context save courier                 # account, org, project, Editor and install path as a set
unity context use courier
unity context current
```

`config resolve` answers "why did this build pick that target": `data.value` and `data.source`
(`default` when no layer set it). A context switches several of those defaults at once; check
`unity context current` before blaming a project for a CI difference.

## 5. Plugins and the surface left to `--help`

```bash
unity plugin --versions                    # every managed external tool and where it resolves
unity plugin changelog <id>
```

`unity plugin` also adds, upgrades and removes these tools (`--dry-run` shows the licence terms
first); see its `--help`. A plugin is a Unity tool the CLI downloads and runs as `unity <id>`; a `unity-<name>` executable on
`PATH` is run the same way. Not covered here, `--help` instead: `unity assets` (export, import and
inspect a `.unitypackage`), `unity cloud`, `unity collaboration`, `unity docs`, `unity hub install`,
`unity editors install-path`, the `create`, `pack` and `edit` verbs of `unity templates`, the
`clone`, `link`, `unlink`, `pin`, `export` and `import` verbs of `unity projects`, `unity analytics`,
`unity completion`, the account verbs of `unity auth`, `unity pipeline cloud-build` and
`unity pipeline automation`.
