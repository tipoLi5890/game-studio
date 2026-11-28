# 2D IK with SkeletonModificationStack2D

> Part of `godot-2d-rig`. The helper is `add_two_bone_ik()` in `resources/rig2d_builder.gd`.

## 1. Two-bone IK on a limb

A layered courier has two-bone chains with fixed names: `upperarm_<side>` > `forearm_<side>`
(the hand hangs off the forearm) and `thigh_<side>` > `shin_<side>` (the foot off the shin), with
sides `R`, `L` (front view) or `near`, `far` (side view). `SkeletonModification2DTwoBoneIK`
solves one chain by the law of cosines so the end of the second bone reaches a target node.

```gdscript
const Rig2D = preload("res://tools/rig2d_builder.gd")

func _ready() -> void:
	var skeleton: Skeleton2D = $Skeleton2D
	# a Marker2D named HandTarget beside the Skeleton2D; paths are relative to the skeleton
	Rig2D.add_two_bone_ik(skeleton, NodePath("hips/chest/upperarm_R"),
		NodePath("hips/chest/upperarm_R/forearm_R"), NodePath("../HandTarget"))
	Rig2D.add_two_bone_ik(skeleton, NodePath("hips/thigh_R"), NodePath("hips/thigh_R/shin_R"),
		NodePath("../FootTarget"), true)    # flip_bend when the chain folds the wrong way
```

What the helper does, in the engine's terms:

1. `Skeleton2D.get_modification_stack`, or a new `SkeletonModificationStack2D`.
2. A `SkeletonModification2DTwoBoneIK` with `target_nodepath`, `flip_bend_direction`, and both
   joints set twice: by node path (`set_joint_one_bone2d_node`) and by index
   (`set_joint_one_bone_idx`, from `Bone2D.get_index_in_skeleton`).
3. `SkeletonModificationStack2D.add_modification`, `enabled = true`,
   `Skeleton2D.set_modification_stack`.

Bone indices exist only while the skeleton is in the tree: outside it `Skeleton2D.get_bone_count`
prints an error and returns 0. Call the helper from `_ready`, or a frame after adding the scene.

The solver reads each bone's length and `bone_angle`; the converter sets both from head to tail,
so a chain whose bones point down at rest (`bone_angle` 90 degrees) solves as drawn. Headless,
with the courier's arm chain and a target in reach, the forearm's end lands on the target to
within half a pixel a few frames after the stack is set (the selftest asserts it).

`target_minimum_distance` and `target_maximum_distance` (0: no limit) solve a target nearer or
farther than them as if it stood at that distance; `SkeletonModificationStack2D.strength` (0 to 1) blends the solved pose with the
animated one.

## 2. In the scene file

A stack set in code and saved with `PackedScene.pack` comes out as sub-resources on the
`Skeleton2D`:

```
[sub_resource type="SkeletonModification2DTwoBoneIK" id="arm_R_ik"]
target_nodepath = NodePath("../HandTarget")
joint_one_bone_idx = 3
joint_one_bone2d_node = NodePath("hips/chest/upperarm_R")
joint_two_bone_idx = 4
joint_two_bone2d_node = NodePath("hips/chest/upperarm_R/forearm_R")

[sub_resource type="SkeletonModificationStack2D" id="ik_stack"]
enabled = true
modification_count = 1
modifications/0 = SubResource("arm_R_ik")

[node name="Skeleton2D" type="Skeleton2D" parent="."]
modification_stack = SubResource("ik_stack")
```

The indices are the bones' order in the skeleton, which follows the tree: re-parenting or adding
a bone shifts them. Setting the stack in code from paths, as the helper does, avoids stale indices.

## 3. IK and animation together

- Animate the **target**, not the bones the IK drives: an `AnimationPlayer` track on
  `HandTarget:position` moves the hand and the solver keeps the elbow sensible.
- Keep FK tracks (rotation keys) for bones outside the chains: the spine, the head, the sway.
- Blend IK in and out with the stack's `strength`, or turn one chain off with its own
  `SkeletonModification2D.enabled`.
- A foot planted on a board (`props[].contacts` in rig2d/1): the foot target follows a marker on
  the board bone.

## 4. Other modifications

The class reference also lists `SkeletonModification2DLookAt`, `SkeletonModification2DCCDIK`,
`SkeletonModification2DFABRIK`, `SkeletonModification2DJiggle` and
`SkeletonModification2DPhysicalBones`, on the same stack. The helper and its selftest cover the
two-bone solver only. A tail or a ponytail is usually better as the rig's own `sway` (a looping
rotation) than as a physics chain.

## 5. Status of the API

The class dump carries no deprecated or experimental markers, so it does not say whether the 2D
modification classes are flagged as experimental in the engine in use. Keep every IK setup in
one function (as the helper does), so a change to the API is a change in one place, and keep the
character playable with the stack disabled.
