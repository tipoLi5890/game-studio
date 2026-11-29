# The `unreal` module: what a headless script uses most

Editor Python runs inside the editor process, against the engine in use. Look a member up for
that engine before relying on it (`unreal-project` → `reference/api-lookup.md` §4): a headless
script that writes `dir(unreal.EditorAssetLibrary)` to its JSON file answers exactly.

## 1. Log lines

| Call | Use |
|---|---|
| `unreal.log(msg)` | information, and the sentinel line |
| `unreal.log_warning(msg)` | a problem the run survives |
| `unreal.log_error(msg)` | a problem that stops the script doing its job; it fails the run in the runner |

`print` output reaches the Output Log too, but a result belongs in the JSON file, not in a line
(`reference/headless-runs.md` §4).

## 2. Assets: `unreal.EditorAssetLibrary`

| Classmethod | Returns |
|---|---|
| `list_assets(directory_path, recursive=True, include_folder=False)` | asset paths under a folder |
| `does_directory_exist(directory_path)`, `does_asset_exist(asset_path)` | bool |
| `find_asset_data(asset_path)` | `unreal.AssetData` |
| `load_asset(asset_path)` | the object, loaded |
| `save_asset(asset_to_save, only_if_is_dirty=True)`, `save_directory(directory_path, only_if_is_dirty=True, recursive=True)` | bool |
| `make_directory`, `duplicate_asset`, `rename_asset`, `delete_asset` | bool, or the new object for `duplicate_asset` |

`unreal.AssetData` carries `asset_name`, `package_name` (`/Game/CourierRun/Props/SM_Parcel`),
`package_path` (`/Game/CourierRun/Props`) and `asset_class_path` (`asset_class` is deprecated);
`get_full_name()` gives `"<Class> <ObjectPath>"`, `is_valid()`, `is_redirector()` tells a
redirector apart, and `get_asset()` loads the asset if it is not loaded (`is_asset_loaded()`), so
a report that reads only the `AssetData` fields does not load every asset.

`unreal.load_asset(path)` loads one asset; `unreal.AssetToolsHelpers.get_asset_tools()` returns
`unreal.AssetTools` (`create_asset`, `duplicate_asset`, `rename_assets`, `export_assets`, and
`import_asset_tasks` for `unreal-asset-import`).

## 3. Subsystems and levels

```python
import unreal

levels = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
if not levels.load_level("/Game/CourierRun/Maps/Rooftops"):
    unreal.log("UNREAL_DEV_FAIL rooftops_check cannot load /Game/CourierRun/Maps/Rooftops")
```

`unreal.get_editor_subsystem(...)` and `unreal.get_engine_subsystem(...)` return a subsystem;
`LevelEditorSubsystem` has `load_level(asset_path)`, `save_current_level()`,
`save_all_dirty_levels()`, `new_level(asset_path, is_partitioned_world=False)`,
`get_current_level()`. The commandlet loads no level until the script loads one.

## 4. Undo and progress

```python
import unreal

paths = unreal.EditorAssetLibrary.list_assets("/Game/CourierRun/Props", recursive=True, include_folder=False)
with unreal.ScopedSlowTask(len(paths), "Checking parcels") as task:
    task.make_dialog(can_cancel=True)
    for path in paths:
        if task.should_cancel():
            break
        task.enter_progress_frame(1, path)
        with unreal.ScopedEditorTransaction("Tag parcel"):
            pass        # the edits to one asset, undoable as one step in the editor
```

`ScopedSlowTask(work, desc='', enabled=True)` shows progress and keeps an interactive editor
from looking frozen (the UI is blocked while a script runs); `ScopedEditorTransaction(desc)`
groups edits into one undo step, `cancel()` drops it.

## 5. Start-up scripts and paths

- `init_unreal.py` in a `Content/Python` folder of the project or of an enabled plugin runs at
  every editor start, headless runs included.
- `sys.path` holds the project's, the engine's and each enabled plugin's `Content/Python`, and
  `Documents/UnrealEngine/Python`; add more with `UE_PYTHONPATH` or Project Settings > Plugins >
  Python > Additional Paths.
- In the open editor: the `py` console command, the Output Log's Python mode, File > Execute
  Python Script.

## Traps

| Symptom | Cause | Fix |
|---|---|---|
| `AttributeError` on a member that a page or an answer named | another engine line's API | look it up for the engine in use; `dir()` into the JSON file |
| `save_asset` wrote nothing | `only_if_is_dirty=True` (the default) and the asset had no changes | pass `only_if_is_dirty=False` to write it anyway |
| A report loads every asset of a big folder | `load_asset` on every path | `find_asset_data`, and read the `AssetData` fields |
| Every headless run is slow or fails at start | `init_unreal.py` does heavy work or raises | keep it small; guard it with `try` |
