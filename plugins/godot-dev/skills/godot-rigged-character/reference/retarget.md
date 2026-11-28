# Retarget on import — bone-names/1 to a BoneMap, the `.import` entry, what comes out

> Part of the `godot-rigged-character` skill. `scripts/bone_map.py --selftest` runs this route
> headless on a Blender-made courier rig (contract bone names, a `Socket.R` under the right hand, a
> `cc_hood` chain, clips Idle and Run) in a throwaway project.

## 1. The route

```
blender-retarget's contract_map.py --godot-out  ->  courier_rig.bone-names.json   (bone-names/1, engine godot)
bone_map.py tres                                ->  courier_rig.bone_map.tres     (BoneMap over SkeletonProfileHumanoid)
first --import                                  ->  courier_rig.glb.import        (Godot's defaults)
bone_map.py import-entry                        ->  the BoneMap on the skeleton node, the import script
second --import                                 ->  the retargeted scene, RETARGET_CHECK in the log
```

The model is the asset side's Blender export as glTF (`.glb`). The skeleton contract, its roles and
their parent chain: `blender-retarget` → `reference/humanoid-contract.md`; what crosses the export:
`blender-retarget` → `reference/engine-handoff.md`. An FBX import is guidance: the selftest
imports glTF only.

## 2. The BoneMap

```bash
python3 scripts/bone_map.py tres models/courier_rig.bone-names.json --out models/courier_rig.bone_map.tres
```

- Reads `bone-names/1` with `"engine": "godot"`; each entry is `{role, engine, bone}` and `engine`
  must be one of the 56 `SkeletonProfileHumanoid` bones (`reference/profile-bones.md`). Another
  engine's file, an older stamp, an unknown profile name (LeftPinkyProximal: the profile says
  Little), a role or bone mapped twice: refused, exit 1.
- Every one of the 17 required profile bones must be mapped, or it prints a `FAIL` line per
  missing bone and exits 2 without writing.
- The `.tres` lists every profile bone, `&""` for the unmapped ones, the way Godot saves a BoneMap:

```
[gd_resource type="BoneMap" format=3]

[sub_resource type="SkeletonProfileHumanoid" id="SkeletonProfileHumanoid_1"]

[resource]
profile = SubResource("SkeletonProfileHumanoid_1")
bone_map/Root = &"Root"
bone_map/Hips = &"Hips"
bone_map/LeftUpperArm = &"UpperArm.L"
bone_map/LeftThumbMetacarpal = &""
```

The names file comes from the asset side: `blender-retarget`'s `contract_map.py map` on the rig's
skeleton file, with its `--map` preset or role map and `--godot-out`. Map with `--require
contract`: the core tier passes a rig without shoulders, the profile requires LeftShoulder and
RightShoulder, and `tres` then fails on both (exit 2, nothing written).

## 3. The `.import` entry

```bash
python3 scripts/bone_map.py import-entry models/courier_rig.glb.import \
    --bone-map res://models/courier_rig.bone_map.tres --import-script res://rig/retarget_post_import.gd
```

It merges into `_subresources`, keeping what is there (clip settings, material overrides):

```
import_script/path="res://rig/retarget_post_import.gd"
_subresources={
"animations": {
"Run": {
"settings/loop_mode": 1
}
},
"nodes": {
"PATH:CourierRig/Skeleton3D": {
"retarget/bone_map": Resource("res://models/courier_rig.bone_map.tres")
}
}
}
```

- **The node path** is the skeleton's path in the imported scene, root excluded. `--skeleton auto`
  (the default) reads it from the glTF: the armature node above the skin's root joint, then
  `Skeleton3D` (Blender's export of CourierRig gives `CourierRig/Skeleton3D`; the Auto-Rig Pro GLB
  that `blender-retarget`'s `brt_arp.py` writes for Godot gives `root/Skeleton3D`). A wrong path
  retargets nothing and prints nothing (`PATH:Courier/Skeleton3D` leaves every bone as exported);
  `retarget_post_import.gd` then fails with the missing bones and prints the skeleton path it
  found, which is the value for `--skeleton`.
- **Run it on the file Godot wrote** after a first import. A missing `.import` is created with
  only `[remap] importer=` and the entry; that is right for a clips file (section 5).
- **Re-import after the edit.** `import-entry` moves the file's time to a later second, because
  Godot does not re-import an `.import` edited inside the second it was written in
  (`godot-3d-models` → `reference/import-settings.md`).
- `--skeleton-name CourierSkeleton` sets `retarget/bone_renamer/unique_node/skeleton_name`;
  `--remove-unmapped-tracks` sets `retarget/remove_tracks/unmapped_bones` (with it the `cc_hood_01`
  track is gone from Run): leave it off when extra bones (a tail, ears, a keyed hood) animate.

## 4. What the import makes

| Before | After the retarget |
|---|---|
| `CourierRig/Skeleton3D`, 27 bones | `CourierRig/GeneralSkeleton`, a unique name (`%GeneralSkeleton`) |
| Hips, UpperArm.L, Hand.R, UpperLeg.L | the profile names Hips, LeftUpperArm, RightHand, LeftUpperLeg |
| `Socket.R`, `cc_hood_01` … `cc_hood_end` | the same names: unmapped bones are left alone |
| track paths `CourierRig/Skeleton3D:UpperLeg.L` | `%GeneralSkeleton:LeftUpperLeg` |
| `Skeleton3D.motion_scale` 1.0 | 0.95: the hips' height |
| bone rests as modelled | global rest positions kept; rest rotations rewritten (Root loses its −90° about X, the arms take the profile's axes) |

The import script runs after the retarget and sees the renamed skeleton, so checks belong there.

**Position tracks are stored divided by `motion_scale`.** The Root track of Run reads 0.921 m at
0.5 s where the clip moves 0.875 m; `get_root_motion_position()` gives back 0.875, multiplied again.
Read root motion through the mixer, not from the track's keys.

## 5. Clip files as an AnimationLibrary

A file of clips on the same skeleton becomes one `AnimationLibrary` when its `.import` says so
before the first import:

```bash
python3 scripts/bone_map.py import-entry anims/courier_clips.glb.import --importer animation_library \
    --bone-map res://models/courier_rig.bone_map.tres --skeleton CourierRig/Skeleton3D
```

With the same BoneMap its tracks are `%GeneralSkeleton:<bone>`, so they bind to the character:

```gdscript
var player: AnimationPlayer = $Courier/AnimationPlayer
player.add_animation_library(&"courier", load("res://anims/courier_clips.glb"))
player.play(&"courier/Run")
```

One library per source file keeps clips of different packs from colliding by name. Imported
without the BoneMap, a clip keeps the source's track paths (`CourierRig/Skeleton3D:UpperLeg.L`),
which the retargeted character does not have. Loop modes come
from a `-loop` suffix on the clip in the source or `settings/loop_mode` in `_subresources`.

## 6. The checks on every import

`resources/retarget_post_import.gd` prints, per import,

```
RETARGET_CHECK {"pass":true,"problems":[],"skeleton":"CourierRig/GeneralSkeleton","bones":27,"profile_bones_mapped":23,"missing":[],"motion_scale":0.95,"clips":["Idle","Run"],"source":"res://models/courier_rig.glb"}
```

and a `push_error` (an `ERROR:` line) when it fails. A model imported with the script but without
the BoneMap fails with the 14 limb bones missing (Hips, Spine and Head are named alike in both).

| Check | Fails when |
|---|---|
| required bones | any of the 17 is not in the skeleton after the import |
| upright | Head is not above Hips, or Hips not above LeftFoot |
| sides | LeftUpperArm is not at larger x than RightUpperArm: sides swapped, or the rig faces −Z |

A rig that passes faces +Z, which is `Vector3.MODEL_FRONT`, and its root motion runs along +Z.

## 7. A prop on a bone

```gdscript
var socket: BoneAttachment3D = BoneAttachment3D.new()
socket.bone_name = "Socket.R"        # unmapped, so it keeps the exported name
skeleton.add_child(socket)
socket.add_child(preload("res://props/parcel.tscn").instantiate())
```

The attachment follows the bone exactly (distance 0 while the courier moves). The
prop is its own scene; the grip offset read in Blender is the prop's transform under the socket.
Swapping and dropping are reparenting in game code.
