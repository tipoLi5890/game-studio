# Contributing to game-studio

The layout, the checks CI runs, and the rules that keep the manifests honest.

## Layout

One marketplace, `game-studio`, with one directory per plugin:

```
.claude-plugin/marketplace.json     the marketplace: one entry per plugin (name, description, source, ...)
plugins/<name>/.claude-plugin/plugin.json   the plugin's manifest and version
plugins/<name>/KIND                 one line: what the plugin is (`assets`, or `engine <engine>`)
plugins/<name>/skills/<skill>/      the skills (SKILL.md, reference/, scripts/, templates/)
plugins/<name>/.codex-plugin/plugin.json    generated
plugins/<name>/LICENSE, THIRD_PARTY_NOTICES.md, VERSIONS.md, schemas/   generated copies of the root files
.agents/plugins/marketplace.json    generated
schemas/ evals/ tools/ VERSIONS.md CHANGELOG.md LICENSE THIRD_PARTY_NOTICES.md   shared, at the root
```

Today there are four plugins: `game-assets` (`KIND` `assets`: engine-neutral art, character and
motion work), `unity-dev` (`KIND` `engine unity`: everything that lives in a Unity project),
`godot-dev` (`KIND` `engine godot`: everything that lives in a Godot project) and `unreal-dev`
(`KIND` `engine unreal`: what lives in an Unreal project's files and runs from a terminal). Each
installs and works on its own.

- **Skill names are unique across the whole repo.** A tool fails on a duplicate. Tools address a
  file as `<skill>/<path>` and find the plugin through [`tools/plugins.py`](../tools/plugins.py)
  (`python3 tools/plugins.py` lists the plugins and their skill counts; `python3 tools/plugins.py find NAME`
  prints a skill's directory). A tool that treats plugins differently reads what they are from
  `KIND` (`Plugin.kind`, `Plugin.engine`), not from their names. `unity-compile-check.sh`, which
  compiles the Unity plugin's C# in Unity, takes that plugin by name (`UCC_PLUGIN`, default
  `unity-dev`), and `godot-check.sh` loads the files of `plugins/godot-dev`.
- **No code crosses a plugin.** A cross-skill dependency (a script building a path into another
  skill, an import, a subprocess path) has to stay inside one plugin, and so does a filesystem path
  in a skill's docs. A document points at a skill in another plugin in the arrow form
  `` `skill` → `reference/x.md` ``, which the gates resolve in any plugin of the marketplace.
- **A hand-off to an engine has one home.** An assets skill's `SKILL.md` reaches engine-plugin
  skills only through its `## Hand-off to an engine` section: about three lines saying the outputs
  are engine-neutral files that an engine plugin (`unity-dev`, `godot-dev`, `unreal-dev`) imports, and pointing at the skill's
  `reference/engine-handoff.md`. That file names the engine skills, in one table (artefact,
  contract, what the engine does, one column per engine plugin). In an assets reference file the first
  mention of an engine plugin's skill carries the plugin's tag (`unity-rigged-character`
  (`unity-dev` plugin)), or comes after the plugin's name in backticks (an `engine-handoff.md`
  names it in its opening sentence), and later mentions in that file stay bare.
  `check-consistency.py` enforces both rules and checks that a tag names the skill's real owner; an
  engine plugin names assets skills bare. No skill tells the reader to install a plugin.
- **The 3D budget defaults live on the asset side**, in `comfyui-asset-generation` →
  `reference/budgets.md`: the default class rows and the generation preset ladder, which every other
  file points at (`check-registry.py` fails on a copy). An engine plugin keeps only how it places
  the rungs in its game and checks an imported folder against a row.
- **Adding a plugin** (an engine plugin for web games, say) changes no tool's logic, but it is more
  than a directory and a marketplace entry, and it adds rows to `run-selftests.py` and `ci.yml`:
  - `plugins/<name>/skills/` with its skills, `plugins/<name>/.claude-plugin/plugin.json` at the
    version every other plugin carries (they release in lockstep), and `plugins/<name>/KIND`;
  - its entry in `.claude-plugin/marketplace.json`;
  - every skill named in backticks in all four READMEs (`README.md` and `.github/README.*.md`), which
    `check-links.py` checks;
  - a row in `SELFTESTS` in `tools/run-selftests.py` for each script with a selftest, and a row in
    the usage-probe table of `.github/workflows/ci.yml` for each script whose exit 2 is a verdict;
  - then `python3 tools/sync-codex-manifests.py`, and commit what it writes.

  `python3 tools/test-third-plugin.py` adds the mock engine plugin of `tools/fixtures/third-plugin/`
  to a temporary copy of the repository and runs the copy's own tools on it, so a tool that names
  a plugin, or breaks on a third one, fails before a real plugin lands.
- **Godot files** (`godot-dev`). A skill ships `.gd`, `.tscn`, `.tres` and `.gdshader` files
  under `resources/` and `templates/`; [`tools/godot-check.sh`](../tools/godot-check.sh) copies them
  all into one throwaway project that treats an untyped declaration as an error (what
  `godot-new-project` gives a new project), imports it, loads every file (a scene is also
  instantiated, a shader compiled), runs the files marked with a `godot-check:` directive (`autoload NAME`,
  `runnable [frames=N]`, `run-script [expect=N] [-- ARG...]`, `skip REASON`), and fails on any
  `SCRIPT ERROR:`, `SHADER ERROR:`, `ERROR:` or `WARNING:` line, a crash, or a missing sentinel.
  So shipped files reach each other by relative paths only, carry no `uid=` and no `.uid` or
  `.import` file, and every `class_name` and autoload name is unique across the plugin (prefer
  `preload()`). Godot exits 0 after script errors: a script that runs Godot judges the run by
  marker lines and its own sentinel line, never by the exit code, runs it headless with `-l en`
  under a wall-clock timeout and a `--quit-after` backstop, and builds its project in a temp
  directory, never inside the repository (Godot writes `.godot/`, `.uid` and `.import` files beside
  what it opens). A selftest that needs Godot reads the binary from `GODOT_BIN` (or `--godot PATH`),
  exits 3 without one and gets a `godot` row in `SELFTESTS`. The engine version lives in
  [`VERSIONS.md`](../VERSIONS.md), not in a skill's prose.
- **Unreal files** (`unreal-dev`). A skill ships C++ (`.h`, `.cpp`), the C# rules files
  (`<Name>.Build.cs`, `<Name>.Target.cs`), `.ini` fragments, `.uproject` and `.uplugin` descriptors
  and editor Python under `templates/`. No gate compiles or loads them: nothing here runs Unreal
  Engine, in CI or locally, and `check-csharp.py` reads only the Unity plugin's C#. So every Unreal
  name a file carries (a type, member, macro, specifier, module, command-line flag, commandlet,
  console command, ini section or key, Python API name) comes from Epic's documentation for the
  engine line in [`VERSIONS.md`](../VERSIONS.md) (the manual, the C++ and Python API reference) or
  the official plugin's README, and is looked up there again before it changes (the method:
  `unreal-project` → `reference/api-lookup.md`). Nothing is copied from the engine's source or from
  Epic's pages: examples are written fresh, in the courier-run setting, and only call public API. A
  template depends on no file of another skill and carries no path into the repository; keep it the
  smallest code that shows the method, so a reader can see that it is right. A script that starts
  the engine takes `--engine PATH` or `UE_ROOT` (never a guessed path), runs it under a wall-clock
  timeout, and judges the run by its log and the `UNREAL_DEV_DONE` / `UNREAL_DEV_FAIL` line an
  editor script prints last, never by exit 0 alone; its selftest drives a fake tool it writes, so
  every `unreal-dev` row in `SELFTESTS` is `stdlib`. Log markers are parsed by the
  `unreal_log_markers` and `unreal_log_judge` shared blocks. A skill names no engine version in
  prose ("the engine in use"), and the one statement that nothing in the plugin has run in Unreal
  stays in `unreal-project`'s `SKILL.md`, the README and the CHANGELOG.
- **Unity CLI calls** (`unity-dev`). Every `unity …` line in the Unity plugin, `tools/unity*.sh`
  and the Unity shared blocks (a fenced shell block, an inline code span, a comment, a docstring, a
  Python argv list) names a command and flags
  that the installed CLI knows: the `unity-cli` check of `check-contracts.py` reads them against
  [`tools/data/unity-cli-commands.json`](../tools/data/unity-cli-commands.json), the command
  manifest of the CLI release in [`VERSIONS.md`](../VERSIONS.md). After a CLI update, run
  `tools/refresh-unity-cli-manifest.py`, fix what the check then reports, and bump the version
  there. What follows `--` (Editor flags) and the name of a Pipeline command after `unity command`
  are not checked. The CLI's messages follow the machine's locale, so a script branches on the exit
  code, `success` and `errors[].code`, never on a message. A one-shot run goes through
  `unity-cli`'s `scripts/unity_run.py`, whose PASS needs evidence (a results file with a passed
  test, the build output, a sentinel or an output file), and shell code that looks for a running Editor pastes the
  `unity_editor_detect` shared block (`tools/shared-blocks/unity_editor_detect.sh`), as
  `unity_run.py` and `probe.py` paste `unity_cli_judge`. The unity rows of `run-selftests.py` need no
  Editor; no gate starts one except `tools/unity-compile-check.sh`.

## Working on this repo

```bash
python3 tools/lint-skills.py            # frontmatter + name/dir match + size budgets + the listing budget (below) + executable syntax
python3 tools/run-selftests.py          # every script's selftest this machine can run (SKIP on a missing dep)
python3 tools/run-selftests.py --godot /path/to/Godot   # also the godot rows (or GODOT_BIN=...; a canary runs first)
python3 tools/run-selftests.py --unity /path/to/unity   # the unity rows' CLI (default UNITY_CLI, else unity on PATH; needs 1.1.0+)
tools/godot-check.sh --godot /path/to/Godot             # load every shipped Godot file headless (or GODOT_BIN=...)
python3 tools/check-csharp.py           # C# rules in Unity plugins (KIND engine unity): class = file name, UnityEditor only in Editor code, no new global types
python3 tools/check-consistency.py      # manifests agree, each plugin's version is in the CHANGELOG, routes declared, plugin tags true, shared blocks equal
python3 tools/check-registry.py         # asset registry selftests and fixtures, the default 3D budget table in one place
python3 tools/check-contracts.py        # schemas, documented flags and -executeMethod entries, cross-skill paths, version tokens, unity CLI calls
python3 tools/refresh-unity-cli-manifest.py   # rewrite tools/data/unity-cli-commands.json from the installed unity CLI (--check: is it current?)
python3 tools/check-links.py            # the four READMEs name every skill; every `reference/` and arrow pointer resolves; no path crosses a plugin
python3 tools/test-third-plugin.py      # the tools against a temporary copy of the repo with a mock engine plugin added
python3 tools/sync-codex-manifests.py   # regenerate the Codex manifests and each plugin's copies of the root files
python3 tools/plugins.py                # the plugins, their KIND and skill counts (the marketplace and the directories agree)
claude plugin validate .                # the marketplace
claude plugin validate plugins/<name>   # one plugin's manifest and skills
```

Run them from the repository root. CI runs them on Python 3.10 and 3.12 with numpy, Pillow,
SciPy, jsonschema and ffmpeg installed. Rows that need Blender, torch or OpenCV are skipped there: run them locally
before a release, Blender ones with `python3 tools/run-selftests.py --blender /path/to/blender`.
No job installs the `unity` CLI, so the row that needs it (`unity_run.py --selftest --real`) runs
only locally, and so does `tools/refresh-unity-cli-manifest.py --check`.
A separate `godot` job downloads the official Linux build of the Godot release in
[`VERSIONS.md`](../VERSIONS.md), checks its SHA-256, and runs `godot-check.sh` and the godot rows
(`run-selftests.py --only godot-`); rows that need Blender and Godot run only locally, with both flags.
The `unreal-dev` rows need only the standard library and run in the main job; no job starts Unreal
Engine.
Before a release, also compile the shipped C# in a scratch Unity project with
`tools/unity-compile-check.sh` (one Editor at a time).

The skill listing (`- <plugin>:<name>: <description>` per skill) is budgeted at 8,000 characters
for each plugin on its own and for the assets plugin together with any one engine plugin, the sets
a person installs; two engine plugins are not budgeted together.

A script that has a selftest takes both `selftest` and `--selftest`, and gets a row in
`SELFTESTS` in [`tools/run-selftests.py`](../tools/run-selftests.py); a selftest with no row fails
the run. A selftest builds its inputs in a temp directory, covers a pass and a fail, and checks
the exit code.

## Exit codes

A gate's exit code is its verdict, so a caller can branch on it without reading the output.
New scripts use this table:

| Code | Meaning |
|---|---|
| 0 | pass: every check ran and held (or the selftest passed) |
| 2 | the check ran and failed — a verdict; retrying will not change it |
| 3 | harness or IO error: nothing was verified (a missing input, an unreadable file, a tool that did not start) |
| 1 | refused input or a usage error (a bad flag, a missing argument), or a failed selftest |

argparse exits 2 on a bad flag, which here reads as "the check failed". A script where 2 is a
verdict subclasses `argparse.ArgumentParser` and overrides `error()` to exit 1; CI runs those
scripts with `--no-such-flag` and requires exit 1.

Older scripts keep the convention their header documents; read it before branching on a code:

- **1 a verdict, 2 usage or IO error**: `level_validate`, `tiled_to_level`, `jump_report`,
  `level_metrics`, `fingerprint`, `journey_report`, `probe`, `inputactions_lint`, `save_check`,
  `camera_jitter`, `screen_smoothness`, `spectrum_check`, `check_instrumental`, `inspect_glb`,
  `audit_3d_source`, `audit_frames`, `rig_gate`, `frames_preview`, `video_motion`,
  `bakeoff_report`.
- **usage errors exit 3 (harness)**: `registry`, `merge_results`, `golden_diff`; `camera_gate`
  exits 64.
- **2 an invalid input or spec, which is also what a usage error gives**: `contact_sheet`,
  `overview_sheet`, `preview_compose`, `preview_reel`.
- **their own tables**, each in the script's header: `graph_diff` (1 the graphs differ),
  `assemble_segments`, `codex_generate`, `sheet_to_frames`, `pixel_snap`, `pick_key`,
  `audit_pixel`, `key_unmix`, `breathe`, `video_loop`, `video_frames`, `video_canvas`.

C# `-executeMethod` entries (`FramesJsonImporter`, `SheetToAnimationClip`, `BatchAudit`,
`ModelAudit.AuditBatch`) exit with the same table. The Editor's own exit 1 also means it never
reached the method: a compile error.

## Data contracts

A file that one skill writes and another reads is a contract, defined once in
[`schemas/`](../schemas/) as JSON Schema: `frames/1` (a frame set's `frames.json`), `gate/1` (a
gate script's report), `timeline/1` (one line of a journey's `timeline.jsonl`), `secondary/2` (a
rigged character's `<name>.secondary.json`, roles as contract bone names; `secondary/1` is still
read for one release), `parts/1` (a character's parts plan
`<c>.parts.json`), `rig2d/1` (a layered 2D character's `rig2d.json`), `exam/1` (the rig exam's
truth, reference, fault and report files), `bench/1` (one version's rig readings, for `rig_exam.py compare`), `review/1` (a pre-review of a
review sheet), `skeleton/1` (a rest skeleton), `role-map/1` (contract bone → source bone, the
skeleton contract), `unity-human-map/1` and `bone-names/1` (a rig's bones under an engine's names,
derived from a role map), `motion-samples/1` (one clip's joint positions) and `backends/1` (one
generation stage's backend). The producer stamps the file with `"schema": "<name>/<major>"`.
[`schemas/README.md`](../schemas/README.md) says what each field means and who reads it. A file an
engine plugin reads is written in the asset side's own frame and vocabulary; the engine plugin
converts it.

- **Changing a contract.** Adding an optional key keeps the major. Anything that would make an
  old reader misread the file is a new major and a new schema file. Readers then accept the old
  dialect for one release, printing one `WARN` per file that names the old key or stamp, and the
  release after removes it. That grace covers an unstamped file and a file stamped with the
  previous major (`secondary/1` beside `secondary/2`), nothing else: a file stamped with the current
  major that misses a required key is a producer bug, and the reader fails on it.
- **Producers prove it.** A producer's selftest writes a sample of each shape it emits to
  `$UNITY_DEV_CONTRACT_OUT` (a fixed temp folder when unset) as `<script>__<case>.<frames|gate>.json`
  or `.timeline.jsonl`, and prints `selftest-output: PATH`. `check-contracts.py` sets
  `GAME_STUDIO_CONTRACT_OUT` to the same folder beside the old `UNITY_DEV_CONTRACT_OUT`; the scripts
  still read the old name. Skills never import a validator; each
  selftest checks its own required keys by hand, so a skill stays copyable on its own.
- **`tools/check-contracts.py`** runs those selftests and validates every sample against the
  schema its stamp names. It also checks that each long flag in a documented `scripts/*.py`
  command is defined by that script, that each documented `-executeMethod Class.Method` is a
  static method in shipped C# (or in a doc's own C# block), that cross-skill paths are declared,
  and the version tokens below. Exit 0 pass, 2 a contract violated, 3 harness error, 1 usage.
  `--only outputs|flags|deps|versions` runs one check.
- **[`VERSIONS.md`](../VERSIONS.md)** holds the version facts, each with its source and the date
  it was checked. When a fact changes, change it there first. Its Token column lists the values a
  skill may carry for a key: a package pin (`pkg@1.2.3`), a floor (`pkg>=1.2.3`), or a setting
  (`targetSdkVersion=36`). The check covers only those forms: a manifest pin, a package-table row,
  `pkg` 1.2+, and a `targetSdkVersion` or `minSdkVersion` assignment. Other numbers in prose (an
  Editor version in an example, an API fork) are not checked. Keep them few and point at
  `VERSIONS.md`.
- **[`tools/cross-skill-deps.txt`](../tools/cross-skill-deps.txt)** lists every skill script that
  builds a path into another skill (`SOURCE -> TARGET | reason`, as `<skill>/<path>`). Declare a
  new one there rather than hide it. Both paths must exist, and both skills must be in the same
  plugin: an edge across plugins fails the gate.

The sources of truth are [`.claude-plugin/marketplace.json`](../.claude-plugin/marketplace.json) and
each plugin's `plugins/<name>/.claude-plugin/plugin.json` (its description, author, homepage and
licence appear in both, and `tools/check-consistency.py` fails when they differ; the version is in
the plugin's manifest), plus the root [`LICENSE`](../LICENSE),
[`THIRD_PARTY_NOTICES.md`](../THIRD_PARTY_NOTICES.md), [`VERSIONS.md`](../VERSIONS.md) and
[`schemas/`](../schemas/). These are **generated — never hand-edit them:** each
`plugins/<name>/.codex-plugin/plugin.json`, each plugin's `LICENSE`, `THIRD_PARTY_NOTICES.md`,
`VERSIONS.md` and `schemas/`, and [`.agents/plugins/marketplace.json`](../.agents/plugins/marketplace.json).
Run `python3 tools/sync-codex-manifests.py` after a change and commit what it writes; CI fails on
any generated file that differs or is untracked.

A release bumps every plugin's version together (lockstep: a new plugin starts at the current
version), and the top `## ` heading of [CHANGELOG.md](../CHANGELOG.md) names it.

Routing between the plugins of this marketplace is legal. Routing to a plugin outside it is a
declared dependency: add it to `COMPANIONS` in
[`tools/check-consistency.py`](../tools/check-consistency.py), with the reason. An undeclared one
fails the gate.

What this release contains: [CHANGELOG.md](../CHANGELOG.md).
