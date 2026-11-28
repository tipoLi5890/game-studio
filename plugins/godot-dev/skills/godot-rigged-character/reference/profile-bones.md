# SkeletonProfileHumanoid — the 56 bones a BoneMap targets

> Part of the `godot-rigged-character` skill. The table is what the engine reports
> (a new `SkeletonProfileHumanoid`: `bone_size`, `get_bone_name`, `get_bone_parent`, `get_group`,
> `is_required`). Which contract role goes to which of these is the asset side's Godot column,
> delivered as `bone-names/1`; this file is the target's shape, not that mapping.

## The bones

`root_bone` is Root and `scale_base_bone` is Hips (the bone whose height becomes
`Skeleton3D.motion_scale` after a retarget). Four groups: Body, Face, LeftHand, RightHand.
**Required** marks the 17 bones `bone_map.py` and `retarget_post_import.gd` insist on.

| Bone | Parent | Group | Required |
|---|---|---|---|
| Root | — | Body | |
| Hips | Root | Body | required |
| Spine | Hips | Body | required |
| Chest | Spine | Body | |
| UpperChest | Chest | Body | |
| Neck | UpperChest | Body | |
| Head | Neck | Body | required |
| LeftEye, RightEye, Jaw | Head | Face | |
| LeftShoulder | UpperChest | Body | required |
| LeftUpperArm | LeftShoulder | Body | required |
| LeftLowerArm | LeftUpperArm | Body | required |
| LeftHand | LeftLowerArm | Body | required |
| LeftThumbMetacarpal > LeftThumbProximal > LeftThumbDistal | LeftHand, then the previous | LeftHand | |
| LeftIndexProximal > LeftIndexIntermediate > LeftIndexDistal | LeftHand, then the previous | LeftHand | |
| LeftMiddle…, LeftRing…, LeftLittle… (Proximal > Intermediate > Distal) | LeftHand, then the previous | LeftHand | |
| LeftUpperLeg | Hips | Body | required |
| LeftLowerLeg | LeftUpperLeg | Body | required |
| LeftFoot | LeftLowerLeg | Body | required |
| LeftToes | LeftFoot | Body | |

Every Left row has its Right twin (RightShoulder, RightThumbMetacarpal, …), in group RightHand
for the fingers. Order in the profile: Root, the spine to Head, the face, the left arm and hand,
the right arm and hand, the left leg, the right leg.

## Names that trip a map

- **Left and Right are prefixes, with no space**: LeftUpperArm, not Left UpperArm or UpperArm.L.
- **Little, never Pinky**: a name the profile does not have is refused by `bone_map.py`.
- **The thumb's joints are Metacarpal, Proximal, Distal**; every other finger's are Proximal,
  Intermediate, Distal. Which contract thumb role lands on which is the Godot column's choice;
  which joint of a four-joint source thumb sits at the palm is the role map's question
  (`blender-retarget` → `reference/humanoid-contract.md`).
- **Chest and UpperChest are optional**: a two-bone spine leaves one of them empty. With a shorter
  spine, read the RETARGET_CHECK line's `missing` and look at the arms in a windowed run before
  importing the clip library.
- **Root is optional but worth mapping**: it is where ground-plane root motion lives, and the clip's
  `root_motion_track` names it (`%GeneralSkeleton:Root`).
- **Bones outside the profile keep their names** (props sockets, `cc_` spring chains, a tail), so
  a game script can still find them by the exported name.

## Reading it in code

```gdscript
var profile: SkeletonProfileHumanoid = SkeletonProfileHumanoid.new()
for i: int in profile.bone_size:
	if profile.is_required(i) and skeleton.find_bone(profile.get_bone_name(i)) < 0:
		push_error("not retargeted: %s missing" % profile.get_bone_name(i))
```

`BoneMap.get_skeleton_bone_name` answers which source bone a loaded map gives a profile bone, and
`BoneMap.find_profile_bone_name` the reverse.
