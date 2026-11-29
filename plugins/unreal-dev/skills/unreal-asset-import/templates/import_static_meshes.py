"""import_static_meshes.py: import the static meshes of an import plan, with fixed options.

An editor script: the editor runs it (headless through the runner of unreal-editor-python, or with
File > Execute Python Script). It reads the plan that scripts/import_plan.py wrote, imports every
item of kind "static" into its /Game/ folder, checks each result, saves, and ends with one
UNREAL_DEV_DONE or UNREAL_DEV_FAIL line. A plan whose "pass" is false is refused.

glTF (.glb, .gltf) goes through Interchange with the project's pipeline stack (Project Settings >
Engine > Interchange) or the pipeline assets named in PIPELINES. FBX goes through an
AssetImportTask with legacy FbxImportUI options; the script prints whether the engine in use sends
FBX through Interchange instead, and checks the result either way.

Edit the constants below, then run it.
"""
import json
import os

import unreal

PLAN = 'C:/Work/CourierRun/ImportPlans/props.plan.json'   # the plan import_plan.py wrote
PIPELINES = []      # Interchange pipeline asset paths, e.g. '/Game/CourierRun/Import/PropPipeline'
REPLACE = True      # re-import over an asset of the same name
COLLISION = True    # FBX: a simple collision shape for each mesh
TOOL = 'import_static_meshes'


def fbx_goes_through_interchange():
    return unreal.SystemLibrary.get_console_variable_bool_value('Interchange.FeatureFlags.Import.FBX')


def import_with_interchange(item):
    params = unreal.ImportAssetParameters(
        is_automated=True, replace_existing=REPLACE, destination_name=item['destination_name'],
        override_pipelines=[unreal.SoftObjectPath(path) for path in PIPELINES])
    source = unreal.InterchangeManager.create_source_data(item['source'])
    manager = unreal.InterchangeManager.get_interchange_manager_scripted()
    objects = manager.import_asset(item['destination_path'], source, params) or []
    unreal.EditorAssetLibrary.save_directory(item['destination_path'])
    return [o for o in objects if o is not None]


def import_fbx(item):
    options = unreal.FbxImportUI()
    options.set_editor_property('import_mesh', True)
    options.set_editor_property('import_as_skeletal', False)
    options.set_editor_property('import_animations', False)
    options.set_editor_property('import_materials', True)
    options.set_editor_property('import_textures', True)
    options.set_editor_property('automated_import_should_detect_type', False)
    options.set_editor_property('mesh_type_to_import', unreal.FBXImportType.FBXIT_STATIC_MESH)
    mesh_data = options.get_editor_property('static_mesh_import_data')
    mesh_data.set_editor_property('combine_meshes', True)
    mesh_data.set_editor_property('auto_generate_collision', COLLISION)
    mesh_data.set_editor_property('convert_scene', True)
    mesh_data.set_editor_property('convert_scene_unit', True)   # the file's unit to centimetres

    task = unreal.AssetImportTask()
    task.set_editor_property('filename', item['source'])
    task.set_editor_property('destination_path', item['destination_path'])
    task.set_editor_property('destination_name', item['destination_name'])
    task.set_editor_property('replace_existing', REPLACE)
    task.set_editor_property('automated', True)
    task.set_editor_property('save', True)
    task.set_editor_property('options', options)
    unreal.AssetToolsHelpers.get_asset_tools().import_asset_tasks([task])
    return [o for o in task.get_objects() if o is not None]


def check(item, objects):
    """The imported static meshes and their triangle counts, or a reason it failed."""
    meshes = [o for o in objects if isinstance(o, unreal.StaticMesh)]
    if not meshes:
        return None, 'no StaticMesh among the imported objects ({} objects)'.format(len(objects))
    rows = []
    for mesh in meshes:
        rows.append({'asset': unreal.EditorAssetLibrary.get_path_name_for_loaded_asset(mesh),
                     'tris_lod0': mesh.get_num_triangles(0), 'lods': mesh.get_num_lods(),
                     'source_tris': item.get('counts', {}).get('tris')})
    return rows, None


def write_out(payload):
    out = os.environ.get('UNREAL_DEV_OUT')
    if out:
        with open(out, 'w', encoding='utf-8') as f:
            json.dump(payload, f, indent=2)


def main():
    with open(PLAN, encoding='utf-8') as f:
        plan = json.load(f)
    if not plan.get('pass'):
        return 'the plan did not pass import_plan.py; fix its FAIL lines first'
    items = [i for i in plan.get('items', []) if i.get('kind') == 'static']
    if not items:
        return 'the plan holds no static item'
    if any(i['format'] == 'fbx' for i in items):
        route = 'Interchange' if fbx_goes_through_interchange() else 'the legacy FBX importer'
        unreal.log('{}: FBX goes through {} in this engine'.format(TOOL, route))
    done, failed = [], []
    for item in items:
        if item['format'] in ('glb', 'gltf'):
            objects = import_with_interchange(item)
        else:
            objects = import_fbx(item)
        rows, why = check(item, objects)
        if why:
            failed.append({'source': item['source'], 'reason': why})
            unreal.log_error('{}: {}: {}'.format(TOOL, item['source'], why))
        else:
            done += rows
            for row in rows:
                unreal.log('{}: {} ({} triangles at LOD 0)'.format(TOOL, row['asset'], row['tris_lod0']))
    write_out({'tool': TOOL, 'imported': done, 'failed': failed})
    if failed:
        return '{} of {} sources failed'.format(len(failed), len(items))
    unreal.log('UNREAL_DEV_DONE {} {} meshes from {} sources'.format(TOOL, len(done), len(items)))
    return None


try:
    reason = main()
except Exception as error:  # an editor script reports every failure through its sentinel
    reason = 'error: {}'.format(error)
if reason:
    unreal.log_error('UNREAL_DEV_FAIL {} {}'.format(TOOL, reason))
