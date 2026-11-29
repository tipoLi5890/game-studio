"""courier_asset_report.py: list the assets under a content folder of CourierRun as JSON.

An editor Python script: it runs inside the editor (it imports `unreal`), never under a plain
python3. Copy it into the project (CourierRun/Content/Python/ is on the editor's sys.path) and run
it headless through the commandlet, which loads no level and needs none here, with the runner of
the unreal-editor-python skill (from that skill's folder):

  python3 scripts/editor_run.py python \
      --project CourierRun/CourierRun.uproject \
      --script CourierRun/Content/Python/courier_asset_report.py \
      --out report.json --env COURIER_ROOT=/Game/CourierRun/Props

Input:  COURIER_ROOT, the content folder (default /Game/CourierRun).
Output: the JSON file named by UNREAL_DEV_OUT, which the runner sets:
        {"root": ..., "count": N, "assets": [{"path", "name", "folder", "class"}, ...]}
Last log line: UNREAL_DEV_DONE courier_asset_report assets=N, or UNREAL_DEV_FAIL with the reason.
"""
import json
import os

import unreal

TOOL = 'courier_asset_report'


def report(root):
    rows = []
    for path in unreal.EditorAssetLibrary.list_assets(root, recursive=True, include_folder=False):
        data = unreal.EditorAssetLibrary.find_asset_data(path)
        if not data.is_valid():
            continue
        # get_full_name() is "Class ObjectPath": the class is its first word.
        rows.append({'path': str(path), 'name': str(data.asset_name), 'folder': str(data.package_path),
                     'class': data.get_full_name().split(' ', 1)[0]})
    return rows


def main():
    root = os.environ.get('COURIER_ROOT', '/Game/CourierRun')
    out = os.environ.get('UNREAL_DEV_OUT')
    if not out:
        unreal.log(f'UNREAL_DEV_FAIL {TOOL} UNREAL_DEV_OUT is not set: run it through editor_run.py')
        return
    if not unreal.EditorAssetLibrary.does_directory_exist(root):
        unreal.log(f'UNREAL_DEV_FAIL {TOOL} no content folder {root}')
        return
    rows = report(root)
    with open(out, 'w', encoding='utf-8') as f:
        json.dump({'root': root, 'count': len(rows), 'assets': rows}, f, indent=2)
    unreal.log(f'UNREAL_DEV_DONE {TOOL} assets={len(rows)}')


try:
    main()
except Exception as e:      # the sentinel must say why, whatever went wrong
    unreal.log_error(f'{TOOL}: {type(e).__name__}: {e}')
    unreal.log(f'UNREAL_DEV_FAIL {TOOL} {type(e).__name__}')
