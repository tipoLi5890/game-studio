# Export templates

> Part of `godot-export`. A release or debug export copies a prebuilt engine binary, the export
> template, and packs the project beside it. The templates must match the engine's exact version
> and status; nothing else in the export works without them, except `--export-pack` and
> `--export-patch`.

## Where the engine looks

In a folder named after the engine's version and status, the first fields of `godot --version`
(`<major>.<minor>.<patch>.<status>`), under the editor's data folder:

| OS | Folder |
|---|---|
| macOS | `~/Library/Application Support/Godot/export_templates/<major>.<minor>.<patch>.<status>/` |
| Linux, Windows | the editor data folder of that OS (the engine's own error names the path) |

`export_check.py templates` asks the engine instead of guessing: it runs `--export-debug PRESET`
into a temp folder and prints every path the engine says it looks for.

```bash
python3 scripts/export_check.py templates . --preset Linux
```

```
MISSING ~/Library/Application Support/Godot/export_templates/<version>/linux_debug.x86_64
MISSING ~/Library/Application Support/Godot/export_templates/<version>/linux_release.x86_64
FAIL 2 export templates missing; the engine looks in ~/Library/Application Support/Godot/export_templates/<version>
export_check: FAIL --export-debug 'Linux' cannot run here without the export templates of this exact engine version
```

The file names the engine asks for, per preset of `templates/export_presets.cfg`:

| Preset | Template files |
|---|---|
| Linux (x86_64) | `linux_debug.x86_64`, `linux_release.x86_64` |
| Windows (x86_64) | `windows_debug_x86_64.exe`, `windows_release_x86_64.exe` |
| macOS | `macos.zip` |
| Web (no threads) | `web_nothreads_debug.zip`, `web_nothreads_release.zip` |
| Android | `android_debug.apk`, `android_release.apk` |
| iOS | `ios.zip` |

With the templates installed the same command exports into the temp folder, deletes it, and
passes. Two parts of this section are guidance: the Linux and Windows folders, and that passing
run, which needs the templates installed.

## What an export needs, and what fails without it

| Command | Without templates |
|---|---|
| `--export-release PRESET PATH`, `--export-debug PRESET PATH` | exit 1, `ERROR: Cannot export project with preset "Linux" due to configuration errors:` then each `No export template found at the expected path:` |
| `--export-pack PRESET PATH.pck` (or `.zip`) | works: the project's data only, no engine binary |
| `--export-patch PRESET PATH.pck --patches base.pck` | works: only the files that changed since the packs listed |
| an unknown preset name | exit 1, `ERROR: Invalid export preset name: X.` and the list of presets found |

Exports are the commands whose exit code does mean something: a configuration error gives exit 1.
They still exit 0 with ERROR lines for a broken resource or a preset missing a key, so judge them
by the markers as well (`export_check.py pack` does). A macOS release export also refuses a project
without ETC2/ASTC VRAM compression enabled for a universal or arm64 build.

`PATH` is relative to the project folder; its folder must exist (the engine's own help says so).
A failed `--export-release` leaves `.recovery_mode_lock` in the project's `app_userdata` folder; the
next clean `--import` removes it without entering recovery mode.

## Getting templates (guidance)

- In the editor: Editor → Manage Export Templates downloads the set for the running version.
- From the engine's release page: the `export_templates.tpz` file of the same version, a zip whose
  `templates/` folder becomes the version folder above.
- Custom templates (a self-built engine, an encryption key compiled in): name them in
  `custom_template/debug` and `custom_template/release` of the preset's options.

Whatever the source, the folder name has to match the editor's version and status exactly; a
template set from a neighbouring patch release is not found.
