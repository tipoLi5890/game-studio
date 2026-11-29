"""build_retargeter.py: an IK Retargeter between the courier's IK Rig and another rig, and an
optional batch retarget of clips through it.

An editor script, run like build_ik_rig.py and after it. The other rig is the IK Rig of the
skeleton the clips come from (or go to); its path is the project's own, so OTHER starts empty
and the script refuses to run until it is set.

It creates the retargeter (or opens the one already there), sets both IK Rigs and preview meshes,
adds the default ops to a new retargeter and points every op at the two rigs, maps chains by name
(fuzzy), then maps by bone the chains whose start bone the chain plan names in engine terms (from
a bone-names/1 file), then applies PAIRS. Each target chain without a source is listed; one of the
core chains (Spine, Head, LeftArm, RightArm, LeftLeg, RightLeg) left unmapped is a failure. With
ALIGN it creates a retarget pose on the target and aligns the target's bones to the source chain by
chain. With CLIPS it batch-retargets those clips and checks one new animation came out per clip.
It saves what it made and ends with one UNREAL_DEV_DONE or UNREAL_DEV_FAIL line.

Edit the constants below, then run it.
"""
import json
import os

import unreal

PLAN = 'C:/Work/CourierRun/ImportPlans/courier.chains.json'   # the plan role_map_chains.py wrote
RETARGETER = '/Game/CourierRun/Characters/RTG_Courier'
COURIER = {'rig': '/Game/CourierRun/Characters/IK_Courier',   # built by build_ik_rig.py
           'mesh': '/Game/CourierRun/Characters/SKM_Courier'}
OTHER = {'rig': '',     # the other skeleton's IK Rig asset path
         'mesh': ''}    # a skeletal mesh on the other skeleton
SIDE = 'TARGET'   # the courier's side. TARGET: clips made on the other skeleton play on the courier
PAIRS = {}            # target chain name -> source chain name, applied last
ALIGN = False         # create a retarget pose on the target and auto-align its bones
POSE = 'Aligned'      # the name of that retarget pose
CLIPS = []            # animation asset paths on the source skeleton to retarget
FOLDER = '/Game/CourierRun/Characters'   # where the retargeted clips land
SUFFIX = '_Courier'   # added to each new clip's name
OVERWRITE = False     # replace clips of the same name in FOLDER
CORE = ('Spine', 'Head', 'LeftArm', 'RightArm', 'LeftLeg', 'RightLeg')
TOOL = 'build_retargeter'


def load(path, cls, what):
    asset = unreal.load_asset(path) if path else None
    if not isinstance(asset, cls):
        raise ValueError('no {} at {!r}'.format(what, path))
    return asset


def open_retargeter():
    if unreal.EditorAssetLibrary.does_asset_exist(RETARGETER):
        return load(RETARGETER, unreal.IKRetargeter, 'IK Retargeter'), False
    package_path, asset_name = RETARGETER.rsplit('/', 1)
    asset = unreal.AssetToolsHelpers.get_asset_tools().create_asset(
        asset_name=asset_name, package_path=package_path,
        asset_class=unreal.IKRetargeter, factory=unreal.IKRetargetFactory())
    if asset is None:
        raise ValueError('could not create {}'.format(RETARGETER))
    return asset, True


def chain_names(rig):
    return [str(c.chain_name) for c in unreal.IKRigController.get_controller(rig).get_retarget_chains()]


def unmapped(value):
    return str(value) in ('', 'None')


def write_out(payload):
    out = os.environ.get('UNREAL_DEV_OUT')
    if out:
        with open(out, 'w', encoding='utf-8') as f:
            json.dump(payload, f, indent=2)


def main():
    if SIDE not in ('TARGET', 'SOURCE'):
        return 'SIDE is {!r}; set it to TARGET or SOURCE'.format(SIDE)
    if not (OTHER['rig'] and OTHER['mesh']):
        return 'set OTHER to the other skeleton\'s IK Rig and a mesh on it'
    with open(PLAN, encoding='utf-8') as f:
        plan = json.load(f)
    courier_rig = load(COURIER['rig'], unreal.IKRigDefinition, 'IK Rig')
    courier_mesh = load(COURIER['mesh'], unreal.SkeletalMesh, 'skeletal mesh')
    other_rig = load(OTHER['rig'], unreal.IKRigDefinition, 'IK Rig')
    other_mesh = load(OTHER['mesh'], unreal.SkeletalMesh, 'skeletal mesh')
    if SIDE == 'TARGET':
        source_rig, source_mesh, target_rig, target_mesh = other_rig, other_mesh, courier_rig, courier_mesh
    else:
        source_rig, source_mesh, target_rig, target_mesh = courier_rig, courier_mesh, other_rig, other_mesh
    SOURCE, TARGET = unreal.RetargetSourceOrTarget.SOURCE, unreal.RetargetSourceOrTarget.TARGET

    retargeter, new = open_retargeter()
    controller = unreal.IKRetargeterController.get_controller(retargeter)
    controller.set_ik_rig(SOURCE, source_rig)
    controller.set_ik_rig(TARGET, target_rig)
    controller.set_preview_mesh(SOURCE, source_mesh)
    controller.set_preview_mesh(TARGET, target_mesh)
    if new:
        controller.add_default_ops()
    controller.assign_ik_rig_to_all_ops(SOURCE, source_rig)
    controller.assign_ik_rig_to_all_ops(TARGET, target_rig)
    controller.auto_map_chains(unreal.AutoMapChainType.FUZZY, True)

    problems = []
    by_bone = []     # (source chain, target chain) pairs found through the plan's engine names
    other_controller = unreal.IKRigController.get_controller(other_rig)
    for other in chain_names(other_rig):
        start = str(other_controller.get_retarget_chain_start_bone(other))
        mine = next((c['name'] for c in plan['chains'] if c.get('engine_start') == start), None)
        if mine:
            by_bone.append((other, mine) if SIDE == 'TARGET' else (mine, other))
    for source_chain, target_chain in by_bone + [(s, t) for t, s in PAIRS.items()]:
        if not controller.set_source_chain(source_chain, target_chain):
            problems.append('could not map {} onto {}'.format(source_chain, target_chain))

    mapping = {t: str(controller.get_source_chain(t)) for t in chain_names(target_rig)}
    empty = sorted(t for t, s in mapping.items() if unmapped(s))
    for t in empty:
        line = '{}: target chain {} has no source chain'.format(TOOL, t)
        if t in CORE:
            problems.append('core chain {} unmapped: add it to PAIRS'.format(t))
            unreal.log_error(line)
        else:
            unreal.log_warning(line)

    if ALIGN and not problems:
        pose = controller.create_retarget_pose(POSE, TARGET)
        controller.set_current_retarget_pose(pose, TARGET)
        controller.auto_align_all_bones(TARGET)
    unreal.EditorAssetLibrary.save_loaded_asset(retargeter, False)

    made = []
    if CLIPS and not problems:
        assets = [unreal.EditorAssetLibrary.find_asset_data(p) for p in CLIPS]
        bad = [p for p, a in zip(CLIPS, assets) if not a.is_valid()]
        if bad:
            problems.append('no asset at {}'.format(', '.join(bad[:4])))
        else:
            inputs = unreal.IKRetargetBatchOperationInputs(
                assets_to_retarget=assets, ik_retarget_asset=retargeter,
                source_mesh=source_mesh, target_mesh=target_mesh,
                target_path=FOLDER, use_source_path=False, include_referenced_assets=False,
                overwrite_existing_files=OVERWRITE, suffix=SUFFIX)
            results = unreal.IKRetargetBatchOperation.run_batch_retarget(inputs)
            made = [str(a.package_name) for a in results]
            unreal.EditorAssetLibrary.save_directory(FOLDER)
            if len(made) < len(CLIPS):
                problems.append('{} clips in, {} new assets out'.format(len(CLIPS), len(made)))

    source, target = (OTHER, COURIER) if SIDE == 'TARGET' else (COURIER, OTHER)
    summary = {'tool': TOOL, 'retargeter': RETARGETER, 'new': new, 'courier_side': SIDE,
               'source_rig': source['rig'], 'target_rig': target['rig'],
               'mapping': mapping, 'unmapped': empty, 'by_bone': by_bone, 'clips': made,
               'problems': problems}
    write_out(summary)
    unreal.log('{}: {}'.format(TOOL, json.dumps(summary)))
    if problems:
        return '; '.join(problems[:4])
    unreal.log('UNREAL_DEV_DONE {} {} chains mapped, {} unmapped, {} clips'.format(
        TOOL, len(mapping) - len(empty), len(empty), len(made)))
    return None


try:
    reason = main()
except Exception as error:  # an editor script reports every failure through its sentinel
    reason = 'error: {}'.format(error)
if reason:
    unreal.log_error('UNREAL_DEV_FAIL {} {}'.format(TOOL, reason))
