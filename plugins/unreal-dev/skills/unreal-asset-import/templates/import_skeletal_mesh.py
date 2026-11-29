"""import_skeletal_mesh.py: import the skeletal meshes and animations of an import plan.

An editor script, run like import_static_meshes.py. It reads the plan that scripts/import_plan.py
wrote and imports its items of kind "skeletal" (a rigged mesh, onto the plan's skeleton or a new
one, with a Physics Asset) and "animation" (clips onto the plan's skeleton). Then it checks each
result: a SkeletalMesh or AnimSequence came out, it sits on the skeleton the plan named, and the
imported skeleton has as many bones as the asset side's skeleton/1 file lists (an import that
drops bones fails here, before any IK Rig is built on it). It ends with one UNREAL_DEV_DONE or
UNREAL_DEV_FAIL line.

FBX goes through an AssetImportTask with FbxImportUI options; glTF through Interchange. A glTF onto
an existing skeleton needs a pipeline asset that names that skeleton: list it in PIPELINES.

Edit the constants below, then run it.
"""
import json
import os

import unreal

PLAN = 'C:/Work/CourierRun/ImportPlans/courier.plan.json'   # the plan import_plan.py wrote
PIPELINES = []      # Interchange pipeline asset paths, used for glTF items
REPLACE = True      # re-import over an asset of the same name
PHYSICS = True      # a skeletal mesh gets a Physics Asset made at import
MORPHS = True       # import shape keys as morph targets
CLIPS = True        # a skeletal FBX brings its clips along
TOOL = 'import_skeletal_mesh'


def package_of(path):
    """/Game/A/B.B and /Game/A/B both name the package /Game/A/B."""
    return path.split('.')[0] if path else path


def fbx_task(item, options):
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


def import_fbx(item, skeleton):
    options = unreal.FbxImportUI()
    options.set_editor_property('automated_import_should_detect_type', False)
    options.set_editor_property('import_materials', item['kind'] == 'skeletal')
    options.set_editor_property('import_textures', item['kind'] == 'skeletal')
    if skeleton is not None:
        options.set_editor_property('skeleton', skeleton)
    if item['kind'] == 'skeletal':
        options.set_editor_property('import_mesh', True)
        options.set_editor_property('import_as_skeletal', True)
        options.set_editor_property('mesh_type_to_import', unreal.FBXImportType.FBXIT_SKELETAL_MESH)
        options.set_editor_property('import_animations', CLIPS)
        options.set_editor_property('create_physics_asset', PHYSICS)
        data = options.get_editor_property('skeletal_mesh_import_data')
        data.set_editor_property('import_morph_targets', MORPHS)
        data.set_editor_property('use_t0_as_ref_pose', False)
        data.set_editor_property('convert_scene', True)
        data.set_editor_property('convert_scene_unit', True)   # the file's unit to centimetres
    else:
        options.set_editor_property('import_mesh', False)
        options.set_editor_property('import_animations', True)
        options.set_editor_property('mesh_type_to_import', unreal.FBXImportType.FBXIT_ANIMATION)
        data = options.get_editor_property('anim_sequence_import_data')
        data.set_editor_property('import_bone_tracks', True)
        data.set_editor_property('convert_scene', True)
    return fbx_task(item, options)


def import_gltf(item, skeleton):
    if skeleton is not None and not PIPELINES:
        raise ValueError('a glTF onto an existing skeleton needs a pipeline asset in PIPELINES')
    params = unreal.ImportAssetParameters(
        is_automated=True, replace_existing=REPLACE, destination_name=item['destination_name'],
        override_pipelines=[unreal.SoftObjectPath(path) for path in PIPELINES])
    source = unreal.InterchangeManager.create_source_data(item['source'])
    manager = unreal.InterchangeManager.get_interchange_manager_scripted()
    objects = manager.import_asset(item['destination_path'], source, params) or []
    unreal.EditorAssetLibrary.save_directory(item['destination_path'])
    return [o for o in objects if o is not None]


def expected_bones(item):
    """The deform bones the asset side's skeleton/1 file lists, or None without one."""
    path = item.get('skeleton_json')
    if not path or not os.path.isfile(path):
        return None
    with open(path, encoding='utf-8') as f:
        skeleton = json.load(f)
    return sorted(b['name'] for b in skeleton.get('bones', []) if b.get('deform', True))


def check(item, objects):
    """A summary row for the item, or a reason it failed."""
    want_skeleton = package_of(item.get('skeleton'))
    if item['kind'] == 'skeletal':
        meshes = [o for o in objects if isinstance(o, unreal.SkeletalMesh)]
        if not meshes:
            return None, 'no SkeletalMesh among {} imported objects'.format(len(objects))
        mesh = meshes[0]
        skeleton_path = unreal.EditorAssetLibrary.get_path_name_for_loaded_asset(mesh.get_editor_property('skeleton'))
        if want_skeleton and package_of(skeleton_path) != want_skeleton:
            return None, 'imported onto {}, not {}'.format(skeleton_path, want_skeleton)
        modifier = unreal.new_object(unreal.SkeletonModifier)
        modifier.set_skeletal_mesh(mesh)
        bones = [str(b) for b in modifier.get_all_bone_names()]
        wanted = expected_bones(item)
        if wanted is not None:
            missing = [b for b in wanted if b not in bones]
            if missing:
                return None, '{} deform bones of the skeleton/1 file are not in the import: {}; the import has, for example: {}'.format(
                    len(missing), ', '.join(missing[:6]), ', '.join(sorted(bones)[:8]))
        return {'asset': unreal.EditorAssetLibrary.get_path_name_for_loaded_asset(mesh),
                'skeleton': skeleton_path, 'bones': len(bones),
                'physics_asset': bool(mesh.get_editor_property('physics_asset'))}, None
    clips = [o for o in objects if isinstance(o, unreal.AnimSequence)]
    if not clips:
        return None, 'no AnimSequence among {} imported objects'.format(len(objects))
    for clip in clips:
        on = unreal.EditorAssetLibrary.get_path_name_for_loaded_asset(clip.get_editor_property('skeleton'))
        if want_skeleton and package_of(on) != want_skeleton:
            name = unreal.EditorAssetLibrary.get_path_name_for_loaded_asset(clip)
            return None, '{} plays on {}, not {}'.format(name, on, want_skeleton)
    return {'clips': [unreal.EditorAssetLibrary.get_path_name_for_loaded_asset(c) for c in clips],
            'skeleton': want_skeleton}, None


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
    items = [i for i in plan.get('items', []) if i.get('kind') in ('skeletal', 'animation')]
    items.sort(key=lambda i: i['kind'] != 'skeletal')      # meshes first: their skeletons exist for the clips
    if not items:
        return 'the plan holds no skeletal or animation item'
    done, failed = [], []
    for item in items:
        skeleton = unreal.load_asset(item['skeleton']) if item.get('skeleton') else None
        if item.get('skeleton') and skeleton is None:
            failed.append({'source': item['source'], 'reason': 'no skeleton asset at ' + item['skeleton']})
            continue
        try:
            if item['format'] == 'fbx':
                objects = import_fbx(item, skeleton)
            else:
                objects = import_gltf(item, skeleton)
            row, why = check(item, objects)
        except ValueError as error:
            row, why = None, str(error)
        if why:
            failed.append({'source': item['source'], 'reason': why})
            unreal.log_error('{}: {}: {}'.format(TOOL, item['source'], why))
        else:
            done.append(row)
            unreal.log('{}: {}'.format(TOOL, json.dumps(row)))
    write_out({'tool': TOOL, 'imported': done, 'failed': failed})
    if failed:
        return '{} of {} sources failed'.format(len(failed), len(items))
    unreal.log('UNREAL_DEV_DONE {} {} sources'.format(TOOL, len(done)))
    return None


try:
    reason = main()
except Exception as error:  # an editor script reports every failure through its sentinel
    reason = 'error: {}'.format(error)
if reason:
    unreal.log_error('UNREAL_DEV_FAIL {} {}'.format(TOOL, reason))
