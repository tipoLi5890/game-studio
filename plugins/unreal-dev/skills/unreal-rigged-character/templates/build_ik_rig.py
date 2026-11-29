"""build_ik_rig.py: the courier's IK Rig from the chain plan scripts/role_map_chains.py wrote.

An editor script. Run it headless through the runner of unreal-editor-python, or from File >
Execute Python Script, after the character is imported (unreal-asset-import). It reads the plan,
checks that every chain bone is a bone of the imported skeletal mesh, then creates the IK Rig (or
opens the one already there), sets its skeletal mesh, retarget root and root motion bone, and adds
one retarget chain per plan chain, with no IK goal. A chain already on the rig with the same start
and end is kept; one with other bones is a failure (delete the rig and run again). It saves the rig
and ends with one UNREAL_DEV_DONE or UNREAL_DEV_FAIL line.

Edit the constants below, then run it.
"""
import json
import os

import unreal

PLAN = 'C:/Work/CourierRun/ImportPlans/courier.chains.json'   # the plan role_map_chains.py wrote
MESH = '/Game/CourierRun/Characters/SKM_Courier'               # the imported skeletal mesh
RIG = '/Game/CourierRun/Characters/IK_Courier'                 # the IK Rig to create or update
ROOTMOTION = True     # set the plan's root motion bone (the Root role's bone) on the rig
TOOL = 'build_ik_rig'


def strip_ns(name):
    return name.rsplit(':', 1)[-1]


def mesh_bones(mesh):
    """Every bone of the mesh, by its name and by its name with the namespace stripped."""
    modifier = unreal.new_object(unreal.SkeletonModifier)
    modifier.set_skeletal_mesh(mesh)
    names = [str(b) for b in modifier.get_all_bone_names()]
    found = {n: n for n in names}
    for n in names:
        found.setdefault(strip_ns(n), n)
    return found


def open_rig():
    """The IK Rig asset at RIG, created when it does not exist; and whether it is new."""
    if unreal.EditorAssetLibrary.does_asset_exist(RIG):
        rig = unreal.load_asset(RIG)
        if not isinstance(rig, unreal.IKRigDefinition):
            raise ValueError('{} is not an IK Rig'.format(RIG))
        return rig, False
    package_path, asset_name = RIG.rsplit('/', 1)
    rig = unreal.AssetToolsHelpers.get_asset_tools().create_asset(
        asset_name=asset_name, package_path=package_path,
        asset_class=unreal.IKRigDefinition, factory=unreal.IKRigDefinitionFactory())
    if rig is None:
        raise ValueError('could not create {}'.format(RIG))
    return rig, True


def write_out(payload):
    out = os.environ.get('UNREAL_DEV_OUT')
    if out:
        with open(out, 'w', encoding='utf-8') as f:
            json.dump(payload, f, indent=2)


def main():
    with open(PLAN, encoding='utf-8') as f:
        plan = json.load(f)
    if not plan.get('pass'):
        return 'the chain plan did not pass role_map_chains.py; fix its FAIL lines first'
    mesh = unreal.load_asset(MESH)
    if not isinstance(mesh, unreal.SkeletalMesh):
        return 'no skeletal mesh at {}'.format(MESH)
    bones = mesh_bones(mesh)

    def bone(name):
        return bones.get(name) or bones.get(strip_ns(name or ''))

    wanted = [plan.get('retarget_root')] + [b for c in plan['chains'] for b in (c['start'], c['end'])]
    missing = sorted({b for b in wanted if b and not bone(b)})
    if missing:
        sample = sorted(set(bones.values()))[:8]
        return '{} plan bones are not bones of {}: {}; the mesh has, for example: {}'.format(
            len(missing), MESH, ', '.join(missing[:6]), ', '.join(sample))
    if not plan.get('retarget_root'):
        return 'the plan names no retarget root'

    rig, new = open_rig()
    controller = unreal.IKRigController.get_controller(rig)
    if not controller.set_skeletal_mesh(mesh):
        return 'the IK Rig refused {} as its skeletal mesh'.format(MESH)
    if not controller.set_retarget_root(bone(plan['retarget_root'])):
        return 'the IK Rig refused {} as its retarget root'.format(plan['retarget_root'])
    if ROOTMOTION and plan.get('root_motion_bone') and bone(plan['root_motion_bone']):
        controller.set_root_motion_bone(bone(plan['root_motion_bone']))

    existing = [str(c.chain_name) for c in controller.get_retarget_chains()]
    added, kept, failed = [], [], []
    for chain in plan['chains']:
        name, start, end = chain['name'], bone(chain['start']), bone(chain['end'])
        if name in existing:
            have = (str(controller.get_retarget_chain_start_bone(name)),
                    str(controller.get_retarget_chain_end_bone(name)))
            if have == (start, end):
                kept.append(name)
            else:
                failed.append({'chain': name, 'reason': 'on the rig as {} .. {}, the plan says {} .. {}'.format(
                    have[0], have[1], start, end)})
            continue
        made = str(controller.add_retarget_chain(name, start, end, ''))   # '' : a chain with no IK goal
        if made != name:
            failed.append({'chain': name, 'reason': 'the rig named the new chain {!r}'.format(made)})
        else:
            added.append(name)
    for row in failed:
        unreal.log_error('{}: chain {}: {}'.format(TOOL, row['chain'], row['reason']))
    unreal.EditorAssetLibrary.save_loaded_asset(rig, False)
    summary = {'tool': TOOL, 'rig': RIG, 'new': new, 'mesh': MESH,
               'retarget_root': str(controller.get_retarget_root()),
               'added': added, 'kept': kept, 'failed': failed,
               'chains': [{'name': str(c.chain_name),
                           'start': str(controller.get_retarget_chain_start_bone(c.chain_name)),
                           'end': str(controller.get_retarget_chain_end_bone(c.chain_name))}
                          for c in controller.get_retarget_chains()]}
    write_out(summary)
    unreal.log('{}: {}'.format(TOOL, json.dumps(summary)))
    if failed:
        return '{} of {} chains failed'.format(len(failed), len(plan['chains']))
    unreal.log('UNREAL_DEV_DONE {} {} chains ({} added, {} kept), root {}'.format(
        TOOL, len(added) + len(kept), len(added), len(kept), summary['retarget_root']))
    return None


try:
    reason = main()
except Exception as error:  # an editor script reports every failure through its sentinel
    reason = 'error: {}'.format(error)
if reason:
    unreal.log_error('UNREAL_DEV_FAIL {} {}'.format(TOOL, reason))
