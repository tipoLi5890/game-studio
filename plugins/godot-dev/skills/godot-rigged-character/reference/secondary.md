# Secondary motion — secondary/2 chains on SpringBoneSimulator3D

> Part of the `godot-rigged-character` skill. A rigged character from `character-autorig` carries
> `<name>.secondary.json` (secondary/2): `cc_` bone chains (hood, bag, hem, hair) with stiffness,
> drag, gravity and radius, and sphere or capsule colliders on body bones. In Godot each chain is
> one setting of a `SpringBoneSimulator3D` under the skeleton, each collider a
> `SpringBoneCollision3D` child of it. `resources/spring_chains.gd` builds them;
> `resources/secondary_springs.gd` is the node that does it at runtime. How the chains are made:
> `character-autorig` → `reference/secondary-chains.md`.

## 1. Use it

Copy `secondary_springs.gd` and `spring_chains.gd` into one folder of the project, the JSON files
anywhere under `res://`, and add the node to the character's scene under the instanced model:

```
Courier (CharacterBody3D)
  courier_rig (the imported .glb)
    CourierRig/GeneralSkeleton
  SecondarySprings (Node, secondary_springs.gd)
      secondary_file   = "res://models/courier_rig.secondary.json"
      bone_names_file  = "res://models/courier_rig.bone-names.json"
```

On ready it finds the first Skeleton3D under its parent and adds a `SpringBoneSimulator3D` named
SecondarySprings to it. `simulator` holds the node afterwards.

## 2. What maps to what

| secondary/2 | SpringBoneSimulator3D | Note |
|---|---|---|
| a chain | one setting (`setting_count`) | |
| `bones[0]`, `bones[-1]` | `set_root_bone_name`, `set_end_bone_name` | the joints between come from the skeleton; the unweighted `cc_<name>_end` tip is the end bone |
| `stiffness`, `drag` | `set_stiffness`, `set_drag` | copied as they are |
| `gravity` | `set_gravity`, direction `Vector3.DOWN` | the simulator's gravity is a constant speed, not an acceleration, and any non-zero value leaves the chain hanging off its pose |
| `radius` | `set_radius` | metres |
| `colliders` on the chain | `set_collision_count` and `set_collision_path` per name | empty: every child collider (`set_enable_all_child_collisions`) |
| a `sphere` collider | `SpringBoneCollisionSphere3D` on bone `a` | `center` (skeleton/1 frame) becomes `position_offset` in bone space |
| a `capsule` collider | `SpringBoneCollisionCapsule3D` on bone `a`, reaching bone `b` | the capsule's own Y runs from `a` to `b`; `inset` trims each end; `height` includes the caps |
| `max_angle_deg`, `wind`, `inertia` | not carried | listed in the simulator's meta `spring_chains_dropped` |

Bones are resolved by name first, then through the bone-names file: a chain or collider bone the
retarget renamed (`Hand.L` became LeftHand) is found by its source name or its `*_role`. The
`cc_` bones themselves are never in the profile and keep their names.

The skeleton/1 frame is metres, +Z up, facing −Y; the imported skeleton is +Y up, facing +Z. A
point turns as (x, y, z) → (x, z, −y): the head sphere's centre `[0, 0, 1.65]` sits at
(0, 1.65, 0).

The two solvers are not the same model: secondary/2's numbers are per 1/60 s for the asset side's
own spring, and the simulator's are its own (its defaults: stiffness 1.0, drag 0.4, gravity 0,
radius 0.02). Carried over unchanged they are a start; tune by eye in a windowed run. What a hood
looks like in motion is guidance: a headless run cannot show it.

## 3. What the simulator does that bites

With the courier's three-bone hood as the example:

- **It runs headless.** Moving the courier 2 m in 20 frames swings the hood's second bone about
  100° from its pose; with gravity 0.5 it comes to rest about 3.5° off the pose and stays there.
- **The bones resolve a frame later.** Right after `set_root_bone_name` the root and end read −1
  and the joint list is empty; one frame later they are filled in. Do not read the joints in the
  same call that set them.
- **The modified pose is only readable inside `skeleton_updated`.** `get_bone_pose_rotation`
  from `_process` returns the animated pose (angle 0 throughout) while the springs swing;
  connected to `Skeleton3D.skeleton_updated`, the same call returns the simulated pose. A test of
  secondary motion reads in that signal. A `BoneAttachment3D` follows the final pose.
- **Collider offsets are in bone space** (`position_offset`, `rotation_offset`), and are not
  saved with the scene: built in an import script, the head sphere's offset reads 0 after the
  import; packed outside the scene tree, explicit collision paths come back empty. Build the
  simulator at runtime, as `secondary_springs.gd` does; an import script is the wrong place.

## 4. Checking it

`scripts/bone_map.py --selftest` (inside Blender) builds the courier, imports it with its BoneMap,
adds `secondary_springs.gd`, and checks: one setting from cc_hood_01 to cc_hood_end with the file's
stiffness, both colliders reached by path, the head sphere at its centre, the chest capsule on the
Spine–Neck line, the hood swinging when the courier moves and still once it stops. The same
reads (pose in `skeleton_updated`, collider `global_position`) work in a game's own test
(`godot-testing`).
