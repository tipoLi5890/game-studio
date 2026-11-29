# From the role map to an IK Rig

> Part of the `unreal-rigged-character` skill. What the asset side hands over for a rigged humanoid,
> the chain plan `scripts/role_map_chains.py` writes from it with no engine, and the IK Rig
> `templates/build_ik_rig.py` builds from that plan in the editor.

## 1. What arrives

| File | Contract | Read here as |
|---|---|---|
| `<stem>.fbx`, the Unreal export | the humanoid contract: deform bones, one root above the hips, centimetres | the skeletal mesh; imported by `unreal-asset-import` |
| `<stem>.unreal.skeleton.json` | `skeleton/1`: every exported bone and its parent | the bones the chains are checked against, before any engine runs |
| the role map | `role-map/1`: contract role → source bone | the chains: each starts and ends on a source bone it names |
| a bone-names file, when there is one | `bone-names/1` with `"engine": "unreal"` | each chain's engine-side start and end names, used to map chains by bone |
| `<stem>.secondary.json` | `secondary/2` | spring chains and body colliders: `reference/secondary-motion.md` |

The role map comes from `contract_map.py map <stem>.unreal.skeleton.json --map arp ... --map-out`
(`blender-retarget` (`game-assets` plugin) → `reference/engine-handoff.md`, the FBX for Unreal). It
is the contract; nothing here edits it. A map that `suggest` wrote carries `"review": true` and is
refused until a person has read every row and dropped the flag.

**The engine-name column is empty for this engine.** `contract_map.py --unreal-out` refuses
(`engine_names_missing`) because no table of the engine's mannequin bones stands behind it. So the
IK Rig is built on the **source** bone names the role map lists, and the other rig's names are read
from that rig's own asset, never from a table here. A `bone-names/1` file is optional input: when
one is given it must say `unreal` and agree with the role map role by role, or the plan fails.

## 2. The chain plan

```bash
python3 scripts/role_map_chains.py --role-map courier.role-map.json \
    --skeleton Courier.unreal.skeleton.json --out ImportPlans/courier.chains.json
```

```
chain Spine: spine_01.x .. spine_03.x
chain Neck: neck.x .. neck.x
chain Head: head.x .. head.x
chain LeftClavicle: shoulder.l .. shoulder.l
chain LeftArm: arm_stretch.l .. hand.l
chain LeftLeg: thigh_stretch.l .. foot.l
...
role_map_chains: PASS 21 chains, root root.x, 0 spring chains, 0 colliders, ... roles mapped; plan ImportPlans/courier.chains.json
```

| Chain | From role | To role |
|---|---|---|
| `Spine` | `Spine` | the highest of `UpperChest`, `Chest`, `Spine` the map has |
| `Neck`, `Head` | `Neck`, `Head` | the same role (a one-bone chain) |
| `LeftClavicle`, `RightClavicle` | `Shoulder.L`, `Shoulder.R` | the same role |
| `LeftArm`, `RightArm` | `UpperArm.L`, `UpperArm.R` | `Hand.L`, `Hand.R` |
| `LeftLeg`, `RightLeg` | `UpperLeg.L`, `UpperLeg.R` | `Foot.L`, `Foot.R` |
| `LeftToes`, `RightToes` | `Toes.L`, `Toes.R` | the same role |
| `LeftThumb` … `LeftLittle`, and the right hand | `Thumb1.L` … `Little1.L` | the last of that finger's joints the map has |

The chain names are this plugin's own. `Spine`, `LeftArm` and `LeftLeg` are the words the engine's
retargeting pages use for those chains, so fuzzy chain mapping finds them on a rig that uses them
too; any other pair is mapped by bone or by hand (`reference/retargeting.md`).

(The bone names are those of the asset side's `arp` preset.) The plan's gates, all from the two
files and no engine:

- every required role (`Hips`, `Spine`, `Head`, both arms' and legs' three bones) resolves to a
  bone of the skeleton; a list of candidates takes the first present, a namespace is ignored;
- each chain's end is its start or below it in the parent chain, and `LowerArm` / `LowerLeg` lie
  between their chain's ends (a map with the left hand on the right arm fails here);
- the retarget root is the `Hips` bone, the root motion bone the `Root` bone when the map has one
  (the Unreal export's root is the non-deform trajectory bone above the hips).

`--no-fingers` leaves the finger chains out, for a target rig that has none.

## 3. The IK Rig in the editor

`templates/build_ik_rig.py` reads the plan (`PLAN`), the imported mesh (`MESH`,
`/Game/CourierRun/Characters/SKM_Courier`) and the rig path (`RIG`,
`/Game/CourierRun/Characters/IK_Courier`). Run it headless through
`unreal-editor-python` → `reference/headless-runs.md`, after the character's import passed. In order it:

1. reads the mesh's bones (`unreal.SkeletonModifier`, `get_all_bone_names()`) and fails when a plan
   bone is not one of them: an export that dropped a bone stops here, not as a silent chain;
2. creates the asset with `AssetTools.create_asset(asset_name=..., package_path=...,
   asset_class=unreal.IKRigDefinition, factory=unreal.IKRigDefinitionFactory())`, or loads the one at
   `RIG`;
3. takes `unreal.IKRigController.get_controller(rig)` and calls `set_skeletal_mesh(mesh)`,
   `set_retarget_root(...)` and, with `ROOTMOTION`, `set_root_motion_bone(...)`;
4. adds each chain with `add_retarget_chain(name, start, end, '')`: the empty goal name is a chain
   with no IK goal. A chain already on the rig is compared through `get_retarget_chain_start_bone`
   and `get_retarget_chain_end_bone`: the same bones keep it, other bones fail the run;
5. saves the rig (`EditorAssetLibrary.save_loaded_asset`): the controller saves nothing by itself.

It ends with `UNREAL_DEV_DONE build_ik_rig ...` or `UNREAL_DEV_FAIL build_ik_rig <reason>` and
writes `{tool, rig, new, mesh, retarget_root, added, kept, failed, chains}` to the runner's
`UNREAL_DEV_OUT` file.

**Goals and solvers** are not part of the plan. A rig that needs IK on the hands and feet adds goals
with `add_new_goal(goal_name, bone_name)`, a solver with `add_solver(...)` (the solver classes on
the IK Rig Python page: `unreal.IKRigFBIKSolver`, `unreal.IKRig_LimbSolver` and others) and
`connect_goal_to_solver`; `set_retarget_chain_goal` then names a chain's goal.

**The automatic definition.** `apply_auto_generated_retarget_definition()` and `apply_auto_fbik()`
build chains and a solver automatically for well-known biped skeletons. For the courier the plan is the
better source: it is built from the contract the asset side already checked, and it fails loudly
where the automatic pass would guess. Use the automatic pass for a third-party rig with no role map,
then read its chains back (`get_retarget_chains()`) before mapping them.

## 4. From the symptom

| You see | Cause | Fix |
|---|---|---|
| `FAIL role Hand.L: its bone ... is not in the skeleton` | the role map was made for another export, or the export dropped the bone | rebuild the map from this export's `skeleton/1` file |
| `FAIL role map: "review" is true` | a suggested map nobody read | read every row against the skeleton, then drop the flag |
| `FAIL bone-names: the file is for engine 'godot'` | another engine's names file | give no `--bone-names`, or one for `unreal` |
| `build_ik_rig: ... plan bones are not bones of SKM_Courier` | the import dropped bones, or its bone names differ from the `skeleton/1` file's | the message lists some of the mesh's own names: when the names differ, rebuild the role map and plan from those names; when bones are missing, fix the export |
| `chain LeftArm: on the rig as ..., the plan says ...` | the rig was built from an older plan | delete `IK_Courier` and run the template again |
| The target's arm follows the wrong bone | the two rigs' arm chains start on different bones (the clavicle on one, the upper arm on the other) | define the chains alike on both rigs: the clavicle in a chain of its own (`LeftClavicle`) |
