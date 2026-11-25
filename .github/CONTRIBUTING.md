# Contributing to game-studio

The layout, the checks CI runs, and the rules that keep the manifests honest.

## Layout

One marketplace, `game-studio`, with one directory per plugin:

```
.claude-plugin/marketplace.json     the marketplace: one entry per plugin (name, description, source, ...)
plugins/<name>/.claude-plugin/plugin.json   the plugin's manifest and version
plugins/<name>/skills/<skill>/      the skills (SKILL.md, reference/, scripts/, templates/)
plugins/<name>/.codex-plugin/plugin.json    generated
plugins/<name>/LICENSE, THIRD_PARTY_NOTICES.md   generated copies of the root files
.agents/plugins/marketplace.json    generated
schemas/ evals/ tools/ VERSIONS.md CHANGELOG.md LICENSE THIRD_PARTY_NOTICES.md   shared, at the root
```

Today there are two plugins: `game-assets` (engine-neutral art, character and motion work) and
`unity-dev` (everything that lives in a Unity project). Each installs and works on its own.

- **Skill names are unique across the whole repo.** A tool fails on a duplicate. Tools address a
  file as `<skill>/<path>` and find the plugin through [`tools/plugins.py`](../tools/plugins.py)
  (`python3 tools/plugins.py` lists the plugins and their skill counts; `python3 tools/plugins.py find NAME`
  prints a skill's directory). No tool names a plugin or a `skills/` path of its own.
- **No code crosses a plugin.** A cross-skill dependency (a script building a path into another
  skill, an import, a subprocess path) has to stay inside one plugin, and so does a filesystem path
  in a skill's docs. A document points at a skill in another plugin in the arrow form
  `` `skill` → `reference/x.md` ``, which the gates resolve in any plugin of the marketplace.
- **A hand-off to an engine goes in one section.** A `game-assets` skill gathers its pointers into
  an engine plugin under `## Hand-off to an engine`, and names the plugin once, at the first
  mention of the sibling skill (`unity-rigged-character` (`unity-dev` plugin)); later mentions stay bare.
  No skill tells the reader to install a plugin.
- **Adding a plugin** (a later `godot-dev`, say): create `plugins/<name>/skills/` with its skills and
  `plugins/<name>/.claude-plugin/plugin.json`, add its entry to `.claude-plugin/marketplace.json`, then run
  `python3 tools/sync-codex-manifests.py`. The tools read the marketplace, so none of them needs an edit.

## Working on this repo

```bash
python3 tools/lint-skills.py            # frontmatter + name/dir match + size budgets + one listing budget per plugin + executable syntax
python3 tools/run-selftests.py          # every script's selftest this machine can run (SKIP on a missing dep)
python3 tools/check-csharp.py           # C# rules: class = file name, UnityEditor only in Editor code, no new global types
python3 tools/check-consistency.py      # manifests agree, each plugin's version is in the CHANGELOG, routes declared
python3 tools/check-registry.py         # asset registry selftests and fixtures, the budget table in one place
python3 tools/check-contracts.py        # schemas, documented flags and -executeMethod entries, cross-skill paths, version tokens
python3 tools/sync-codex-manifests.py   # regenerate the Codex manifests and each plugin's licence copies
python3 tools/plugins.py                # the plugins and their skill counts (the marketplace and the directories agree)
claude plugin validate .                # the marketplace
claude plugin validate plugins/<name>   # one plugin's manifest and skills
```

Run them from the repository root. CI runs them on Python 3.10 and 3.12 with numpy, Pillow,
SciPy, jsonschema and ffmpeg installed. Rows that need Blender, torch or OpenCV are skipped there: run them locally
before a release, Blender ones with `python3 tools/run-selftests.py --blender /path/to/blender`.
Before a release, also compile the shipped C# in a scratch Unity project with
`tools/unity-compile-check.sh` (one Editor at a time).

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
gate script's report), `timeline/1` (one line of a journey's `timeline.jsonl`), `secondary/1` (a
rigged character's `<name>.secondary.json`), `parts/1` (a character's parts plan
`<c>.parts.json`), `rig2d/1` (a layered 2D character's `rig2d.json`), `exam/1` (the rig exam's
truth, reference, fault and report files), `bench/1` (one version's rig readings, for `rig_exam.py compare`), `review/1` (a pre-review of a
review sheet), `skeleton/1` (a rest skeleton) and `motion-samples/1` (one clip's joint positions).
The producer stamps the file with `"schema": "<name>/<major>"`. [`schemas/README.md`](../schemas/README.md)
says what each field means and who reads it.

- **Changing a contract.** Adding an optional key keeps the major. Anything that would make an
  old reader misread the file is a new major and a new schema file. Readers then accept the old
  dialect for one release, printing one `WARN` per file that names the old key, and the release
  after removes it. Only an unstamped file gets that grace: a stamped file that misses a required
  key is a producer bug, and the reader fails on it.
- **Producers prove it.** A producer's selftest writes a sample of each shape it emits to
  `$UNITY_DEV_CONTRACT_OUT` (a fixed temp folder when unset) as `<script>__<case>.<frames|gate>.json`
  or `.timeline.jsonl`, and prints `selftest-output: PATH`. Skills never import a validator; each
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
each plugin's `plugins/<name>/.claude-plugin/plugin.json` (its description, author, homepage, licence
and version appear in both, and `tools/check-consistency.py` fails when they differ), plus the root
[`LICENSE`](../LICENSE) and [`THIRD_PARTY_NOTICES.md`](../THIRD_PARTY_NOTICES.md). These are **generated — never
hand-edit them:** each `plugins/<name>/.codex-plugin/plugin.json`, each plugin's `LICENSE` and
`THIRD_PARTY_NOTICES.md`, and [`.agents/plugins/marketplace.json`](../.agents/plugins/marketplace.json).
Run `python3 tools/sync-codex-manifests.py` after a change and commit what it writes.

A release bumps every plugin's version together, and the top `## ` heading of
[CHANGELOG.md](../CHANGELOG.md) names it.

Routing between the plugins of this marketplace is legal. Routing to a plugin outside it is a
declared dependency: add it to `COMPANIONS` in
[`tools/check-consistency.py`](../tools/check-consistency.py), with the reason. An undeclared one
fails the gate.

What this release contains: [CHANGELOG.md](../CHANGELOG.md).
