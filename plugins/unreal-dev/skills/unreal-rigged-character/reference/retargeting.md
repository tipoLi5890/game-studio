# The IK Retargeter and batch retargeting

> Part of the `unreal-rigged-character` skill. An IK Retargeter maps the chains of one IK Rig (the
> source) onto another's (the target); a batch retarget turns the source's clips into new clips on
> the target. `templates/build_retargeter.py` does both from the chain plan. The courier's IK Rig
> comes first: `reference/role-map-to-ik-rig.md`.

## 1. Which way the clips go

| Case | `SIDE` (the courier's side) | Source rig | Target rig |
|---|---|---|---|
| Clips made on another skeleton play on the courier | `TARGET` | the other skeleton's IK Rig | `IK_Courier` |
| The courier's clips go onto another character | `SOURCE` | `IK_Courier` | the other character's IK Rig |

The courier's own clips from the asset side need no retargeter: they import onto `SK_Courier`
directly (`unreal-asset-import`). The other rig's path is the project's own: `OTHER` starts empty
and the template refuses to run until it names an IK Rig and a skeletal mesh on that skeleton.
A third-party rig with no IK Rig gets one first, by hand or with
`apply_auto_generated_retarget_definition()` on a new IK Rig for that mesh.

## 2. What the template does

1. **The asset.** `RTG_Courier` is loaded, or created with `AssetTools.create_asset(...,
   asset_class=unreal.IKRetargeter, factory=unreal.IKRetargetFactory())`.
2. **Both rigs.** `controller = unreal.IKRetargeterController.get_controller(asset)`, then
   `set_ik_rig(side, rig)` and `set_preview_mesh(side, mesh)` for
   `unreal.RetargetSourceOrTarget.SOURCE` and `.TARGET`.
3. **Ops.** A new retargeter gets `add_default_ops()`; every run calls
   `assign_ik_rig_to_all_ops(side, rig)` for both sides, so the ops follow a changed rig. The op
   classes on the Python page include `unreal.PinBoneOp`, `unreal.CurveRemapOp` and
   `unreal.RootMotionGeneratorOp`.
4. **Chains by name.** `auto_map_chains(unreal.AutoMapChainType.FUZZY, True)`: `FUZZY` matches
   similar names, `EXACT` only equal ones, `CLEAR` empties the mapping; the second argument forces a
   remap over an existing one.
5. **Chains by bone.** When the chain plan carries engine-side names (a `bone-names/1` file went into
   `role_map_chains.py`), each of the other rig's chains whose start bone
   (`get_retarget_chain_start_bone`) is a plan chain's engine start is mapped onto it with
   `set_source_chain(source_chain, target_chain)`.
6. **`PAIRS` last**, `{target chain: source chain}`: the person's word wins over both passes.
7. **The check.** `get_source_chain(target_chain)` for every chain of the target rig. A chain with
   no source is a warning line; one of `Spine`, `Head`, `LeftArm`, `RightArm`, `LeftLeg`,
   `RightLeg` with no source fails the run.
8. **The pose**, with `ALIGN`: `create_retarget_pose(POSE, TARGET)`,
   `set_current_retarget_pose(pose, TARGET)`, `auto_align_all_bones(TARGET)` (chain to chain,
   `unreal.RetargetAutoAlignMethod.CHAIN_TO_CHAIN`, by default).
9. **Save** with `EditorAssetLibrary.save_loaded_asset`: the controller saves nothing by itself.

It ends with `UNREAL_DEV_DONE build_retargeter ...` or `UNREAL_DEV_FAIL build_retargeter
<reason>` and writes `{tool, retargeter, new, courier_side, source_rig, target_rig, mapping,
unmapped, by_bone, clips, problems}` to the runner's `UNREAL_DEV_OUT` file.

## 3. Retarget poses

A target whose rest pose differs from the source's (an A-pose against a T-pose) may need a
retarget pose, so both sides start from the same shape. With `ALIGN` the template makes a pose of
its own (`POSE`) on the target, sets it current and aligns the target's bones to the source chain by
chain; a pose made by hand in the retargeter's editor is the other way, kept in the asset (leave
`ALIGN` off then).

## 4. Batch retargeting

```python
assets = [unreal.EditorAssetLibrary.find_asset_data(path) for path in CLIPS]
inputs = unreal.IKRetargetBatchOperationInputs(
    assets_to_retarget=assets, ik_retarget_asset=retargeter,
    source_mesh=source_mesh, target_mesh=target_mesh,
    target_path='/Game/CourierRun/Characters', use_source_path=False,
    include_referenced_assets=False, overwrite_existing_files=False, suffix='_Courier')
made = unreal.IKRetargetBatchOperation.run_batch_retarget(inputs)   # Array[AssetData]: the new clips
```

| Input | Holds |
|---|---|
| `assets_to_retarget` | the clips, as `AssetData` |
| `ik_retarget_asset`, `source_mesh`, `target_mesh` | the retargeter and a mesh of each skeleton |
| `target_path`, `use_source_path` | where the new clips land |
| `search`, `replace`, `prefix`, `suffix` | how each new clip's name is made from the old |
| `overwrite_existing_files` | replace a clip of the same name |
| `include_referenced_assets`, `retain_additive_flags`, `override_set_names` | what else is carried over |

`run_batch_retarget` is the call to use; `duplicate_and_retarget` is deprecated in its favour. The
template checks that one new asset came out per clip and saves the folder.

## 5. Root motion through a retarget

`build_ik_rig.py` sets the courier rig's root motion bone (the `Root` role's bone). Whether a clip
moves the character is decided per clip and per Animation Blueprint:
`unreal-animation` → `reference/montages.md`, root motion.

## 6. From the symptom

| You see | Cause | Fix |
|---|---|---|
| `target chain LeftHand has no source chain` | the two rigs name that chain differently | add it to `PAIRS`, or a `bone-names/1` file to the plan |
| `core chain LeftArm unmapped` | no name or bone match for an arm | `PAIRS`; check both rigs define the arm from the same bone to the same bone |
| `could not map A onto B` | `set_source_chain` returned false: a name that is not a chain of that rig | read the rig's chains (`get_retarget_chains()`) and use their names |
| The retargeted arms sit angled away from the body | the rest poses differ | a retarget pose (§3) |
| `N clips in, M new assets out` | the batch made fewer clips than it got | read the editor log; check every clip plays on the source mesh's skeleton |
| The retargeted run slides in place | root motion not carried or not applied | §5 |
