# export_presets.cfg

> Part of `godot-export`. The file the Export dialog writes, read by every `--export-*` run.
> `templates/export_presets.cfg` holds one preset per platform; `scripts/export_check.py lint`
> checks a project's copy, and its selftest proves the engine reads every option of the template
> as written. One-click deploy, encryption, signing and store builds are guidance: a headless
> check cannot exercise them.

## Two sections per preset

```ini
[preset.0]

name="Linux"
platform="Linux"
runnable=true
dedicated_server=false
custom_features=""
export_filter="all_resources"
include_filter=""
exclude_filter="addons/*, tests/*"
export_path="build/linux/courier_run.x86_64"
encrypt_pck=false
encrypt_directory=false
script_export_mode=2

[preset.0.options]

binary_format/embed_pck=false
binary_format/architecture="x86_64"
texture_format/s3tc_bptc=true
texture_format/etc2_astc=false
```

`[preset.N]` holds what every platform has; `[preset.N.options]` holds the platform's own options,
the members of its `EditorExportPlatform*` class (`EditorExportPlatformLinuxBSD`,
`EditorExportPlatformWindows`, `EditorExportPlatformMacOS`, `EditorExportPlatformWeb`,
`EditorExportPlatformAndroid`, `EditorExportPlatformIOS`). An option left out takes the
platform's default (on Linux `debug/export_console_wrapper` reads 1, on macOS
`binary_format/architecture` reads `universal`).

## Keys and what goes wrong without them

| Key | Notes |
|---|---|
| `name` | what `--export-release NAME` matches; two presets with one name make the choice ambiguous |
| `platform` | `"Linux"`, `"Windows Desktop"`, `"macOS"`, `"Web"`, `"Android"`, `"iOS"` (and `"visionOS"`). A Godot 3 name such as `"HTML5"` drops the preset without a message: the export then fails with `Invalid export preset name` and lists the presets it did find |
| `export_filter` | `all_resources` (0), `scenes` (1), `resources` (2), `exclude` (3), `customized` (4). An unknown string is read as `all_resources` silently. `scenes`, `resources` and `exclude` need `export_files=PackedStringArray(...)`, or the export prints an ERROR |
| `include_filter` | comma-separated globs of **non-resource** files to add (`notes/*.txt`); without it a `.txt` or `.json` beside the scenes is not in the pack |
| `exclude_filter` | globs to leave out: `addons/*` keeps editor plugins' scripts out of the game (they are exported otherwise, as `.gdc` files) |
| `export_path` | where the editor's Export button writes; a command-line export takes its own path |
| `runnable` | marks the preset the editor's one-click deploy uses (an editor feature) |
| `custom_features` | extra feature tags, added to the export's feature list (`courier_demo` below) |
| `script_export_mode` | 2 (the default) exports scripts as compressed binary tokens (`main.gdc` plus a `main.gd.remap`) |
| `encrypt_pck`, `encrypt_directory` | encryption needs templates built with the key |

`export_filter`, `include_filter` and `exclude_filter` must be present even when empty: without
them every export prints `ERROR: Couldn't find the given section "preset.0" and key
"include_filter", and no default was given.` and still exits 0. An empty `[preset.N.options]`
section is dropped by `ConfigFile`, and the export prints `ERROR: Cannot get keys from nonexistent
section "preset.N.options".`, also with exit 0. `export_check.py lint` fails both before Godot runs.

## What a pack holds

`--export-pack` of the template's Linux preset on a small courier project gives:

```
res://main.gd.remap        res://main.gdc            res://main.tscn.remap
res://parcels/parcel.tres.remap                       res://project.binary
res://.godot/global_script_class_cache.cfg           res://.godot/uid_cache.bin
res://.godot/exported/<hash>/export-<hash>-main.scn  ...
```

Scenes and resources are converted to binary under `.godot/exported/` with a `.remap` at the old
path; `project.godot` becomes `project.binary`. `export_check.py pack --expect-file` and
`--forbid-file` take these `res://` paths.

## Feature tags per preset

An export prints its features to an `EditorExportPlugin`; for the template's presets they are:

| Preset | Features (beyond `template`, `release`, `template_release`, `single`) |
|---|---|
| Linux | `pc`, `linux`, `linuxbsd`, `s3tc`, `bptc`, `x86_64` |
| Windows | `pc`, `windows`, `s3tc`, `bptc`, `x86_64` |
| macOS | `pc`, `macos`, `universal`, `s3tc`, `bptc`, `x86_64`, `arm64` |
| Web | `web`, `nothreads`, `web_noextensions`, `wasm32`, `s3tc`, `bptc` |
| Android | `mobile`, `android`, `etc2`, `astc`, `arm64` |
| iOS | `mobile`, `ios`, `apple_embedded`, `etc2`, `astc`, `arm64` |

`custom_features="courier_demo"` adds `courier_demo` to the list. The game branches on these
with `OS.has_feature()`. A pack run with `--main-pack` on the editor binary reports `editor`, not
`template`: the content is the export's, the features are not.

## Secrets

A password typed into the Export dialog must not reach git. Leave `keystore/release_password`,
`codesign/password`, `codesign/certificate_password` and `notarization/apple_id_password` empty in the committed file (`lint` fails
any `*password` option with a value) and supply them in CI through the environment
(`reference/ci.md`). Where the editor stores what it is given instead is for the engine's
documentation to say.

## Mobile and desktop options worth setting first

| Platform | Options |
|---|---|
| Android | `package/unique_name`, `version/code` (raise it on every store upload), `version/name`, `architectures/arm64-v8a`, `keystore/release`, `keystore/release_user` |
| iOS | `application/bundle_identifier`, `application/app_store_team_id`, `application/short_version`, `application/version` |
| macOS | `application/bundle_identifier`, `binary_format/architecture`, the `codesign/*` and `notarization/*` groups |
| Windows | `binary_format/architecture`, `codesign/enable` and `codesign/identity` |
| Web | `variant/thread_support`, `variant/extensions_support`, `vram_texture_compression/for_mobile` (`reference/web.md`) |

The template sets placeholders (`com.example.courierrun`); a store build needs the team's own
identifiers, certificates and signing.
