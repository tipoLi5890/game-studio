# The humanoid contract — one skeleton every motion source maps to

Every humanoid character in this pipeline ends on one fixed skeleton, and every motion source
reaches it through a role map: Mixamo, Auto-Rig Pro's export, a purchased clip pack, any other
dumped skeleton. A two-camera solve (`humanoid-motion`) is fitted onto the contract rig itself. A clip made for one character then plays on any other contract
character, and a character whose mesh is redone keeps every clip, because the bone names, the
hierarchy, the rest pose and the axes stay the same.

`scripts/contract_map.py` holds the tables below as code: it maps a skeleton onto the contract,
lists what is missing or extra, checks the parent chain, and gates.

## Rest, axes, units

| Property | Contract |
|---|---|
| Up, facing | +Z up, the character faces −Y; `.L` is the character's left, at +X |
| Origin | on the ground (z = 0) between the feet; `Root` sits there |
| Rest pose | A-pose: upper arm 45° below horizontal by default (30–60° accepted), palms down, legs straight, feet parallel |
| Units, scale | metres; armature and meshes at scale 1, rotations applied |
| Names | the names below, case-sensitive, Blender's `.L` / `.R` suffix |
| Root | `Root`, non-deform, parent of `Hips`; carries the ground-plane motion when a clip has root motion |

## The bones

53 bones. The 15 **core** bones — hips, spine, head, each arm to the hand, each leg to the foot —
are the least a humanoid maps (`--require core`); the rest complete the contract. Each bone's
parent is the row above it in its chain.

| Contract bone | Parent | Tier |
|---|---|---|
| `Root` | — | contract (non-deform) |
| `Hips` | `Root` | core |
| `Spine` | `Hips` | core |
| `Chest` | `Spine` | contract |
| `UpperChest` | `Chest` | contract |
| `Neck` | `UpperChest` | contract |
| `Head` | `Neck` | core |
| `Shoulder.L` | `UpperChest` | contract |
| `UpperArm.L` | `Shoulder.L` | core |
| `LowerArm.L` | `UpperArm.L` | core |
| `Hand.L` | `LowerArm.L` | core |
| `Thumb1.L` … `Thumb3.L` | `Hand.L`, then the previous | contract |
| `Index1.L` … `Index3.L` | `Hand.L`, then the previous | contract |
| `Middle1.L` … `Middle3.L` | `Hand.L`, then the previous | contract |
| `Ring1.L` … `Ring3.L` | `Hand.L`, then the previous | contract |
| `Little1.L` … `Little3.L` | `Hand.L`, then the previous | contract |
| `UpperLeg.L` | `Hips` | core |
| `LowerLeg.L` | `UpperLeg.L` | core |
| `Foot.L` | `LowerLeg.L` | core |
| `Toes.L` | `Foot.L` | contract |

The `.R` side mirrors every `.L` row. Twist, bend, helper and prop-socket bones are allowed beside
the contract (a `Socket.R` under `Hand.R` for the runner's pickup); they are reported as extra and
never fail a gate. So are secondary-motion chain bones, `cc_<chain>_<NN>` with an unweighted
`cc_<chain>_end` tip (`character-autorig` → `reference/secondary-chains.md`).

## Engine names

The role map is the contract; an engine's bone names are derived from it, one column per engine
(`ENGINE_NAMES` in `contract_map.py`): Unity's `HumanTrait.BoneName` and Godot's
`SkeletonProfileHumanoid`. Unreal has no column (below).

| Contract | Unity `HumanTrait.BoneName` | Godot `SkeletonProfileHumanoid` |
|---|---|---|
| `Root` | — (Unity names no root) | `Root` (the profile's root bone) |
| `Hips`, `Spine`, `Chest`, `UpperChest`, `Neck`, `Head` | the same names | the same names |
| `Shoulder.L` | `LeftShoulder` | `LeftShoulder` |
| `UpperArm.L` | `LeftUpperArm` | `LeftUpperArm` |
| `LowerArm.L` | `LeftLowerArm` | `LeftLowerArm` |
| `Hand.L` | `LeftHand` | `LeftHand` |
| `Thumb1.L` … `Thumb3.L` | `Left Thumb Proximal` / `Intermediate` / `Distal` | `LeftThumbMetacarpal` / `LeftThumbProximal` / `LeftThumbDistal` |
| `Index1.L` … `Index3.L` (and Middle, Ring) | `Left Index Proximal` / … | `LeftIndexProximal` / `LeftIndexIntermediate` / `LeftIndexDistal` |
| `Little1.L` … `Little3.L` | `Left Little Proximal` / … | `LeftLittleProximal` / … |
| `UpperLeg.L` | `LeftUpperLeg` | `LeftUpperLeg` |
| `LowerLeg.L` | `LeftLowerLeg` | `LeftLowerLeg` |
| `Foot.L` | `LeftFoot` | `LeftFoot` |
| `Toes.L` | `LeftToes` | `LeftToes` |
| `Jaw`, `Eye.L`, `Eye.R` (extra roles) | `Jaw`, `LeftEye`, `RightEye` | `Jaw`, `LeftEye`, `RightEye` |

`.R` takes `Right…` (`Right Thumb Proximal`, `RightThumbMetacarpal`, …). Unity's finger names say
**Little**, never Pinky: a map that says `Left Pinky Proximal` maps nothing, which is why
`unity-rigged-character` (`unity-dev` plugin) refuses any name not in `HumanTrait.BoneName`
(`CharacterHumanoidAvatar.cs`). `--unity-out` writes this column as `unity-human-map/1`,
`[{humanName, boneName}]`, the map that skill builds a Humanoid Avatar from
(`unity-rigged-character` → `reference/blender-handoff.md`).

**Godot.** The profile has 56 bones and the contract with its three extra roles has 56 roles, one
onto one, `Root` included: no role is left without a Godot name. Two differences from the Unity
column: no spaces (`LeftIndexProximal`), and the thumb has a metacarpal and no intermediate, so the
contract's first thumb joint is `ThumbMetacarpal`. The profile marks 17 bones required: the 15 core
bones and both shoulders, so a skeleton that passes `--require core` without `Shoulder.L` /
`Shoulder.R` leaves two required profile bones unmapped; map the shoulders, or gate the contract tier.
`--godot-out` writes this column as `bone-names/1`, `[{role, engine, bone}]` in contract order: read
as profile bone (`engine`) → skeleton bone (`bone`) it is a `BoneMap` over the humanoid profile
(`BoneMap.set_skeleton_bone_name`), which `godot-rigged-character` (`godot-dev` plugin) builds.

**Unreal.** No column: no table of the engine's mannequin bones ships here, so `--unreal-out`
refuses, exit 1 with `engine_names_missing`, and writes nothing. The Unreal side retargets through
IK Rig chains built on the source bone names this role map lists (`--map-out`, `role-map/1`), and
reads a target skeleton's bone names from the target asset (`reference/engine-handoff.md`, The FBX
for Unreal).

## Role maps

Contract bone → source bone. The built-in maps are `contract_map.py presets`; `--map auto` tries
each and keeps the one that maps the most core bones. A name also matches with its namespace
stripped, so `mixamorig1:Hips` answers to `Hips`.

| Contract | Mixamo (`mixamorig:` + …) | Auto-Rig Pro `arp` | Auto-Rig Pro `arp-ue` |
|---|---|---|---|
| `Root` | — | `c_traj` | `root` |
| `Hips` | `Hips` | `root.x` | `pelvis` |
| `Spine` | `Spine` | `spine_01.x` | `spine_01` |
| `Chest` | `Spine1` | `spine_02.x` | `spine_02` |
| `UpperChest` | `Spine2` | `spine_03.x` | `spine_03` |
| `Neck` | `Neck` | `neck.x` | `neck_01` |
| `Head` | `Head` | `head.x` | `head` |
| `Shoulder.L` | `LeftShoulder` | `shoulder.l` | `clavicle_l` |
| `UpperArm.L` | `LeftArm` | `arm_stretch.l` | `upperarm_l` |
| `LowerArm.L` | `LeftForeArm` | `forearm_stretch.l` | `lowerarm_l` |
| `Hand.L` | `LeftHand` | `hand.l` | `hand_l` |
| `Thumb1–3.L` | `LeftHandThumb1–3` | `c_thumb1–3.l` | `thumb_01–03_l` |
| `Index1–3.L` (and Middle, Ring) | `LeftHandIndex1–3` | `c_index1–3.l` | `index_01–03_l` |
| `Little1–3.L` | `LeftHandPinky1–3` | `c_pinky1–3.l` | `pinky_01–03_l` |
| `UpperLeg.L` | `LeftUpLeg` | `thigh_stretch.l` | `thigh_l` |
| `LowerLeg.L` | **`LeftLeg`** | `leg_stretch.l` | `calf_l` |
| `Foot.L` | `LeftFoot` | `foot.l` | `foot_l` |
| `Toes.L` | `LeftToeBase` | `toes_01.l` | `ball_l` |

`.R` takes `Right…` (Mixamo), `.r` (`arp`) or `_r` (`arp-ue`). End joints
(`…End`, `HeadTop_End`, `…4` on Mixamo fingers) are end sites, listed apart from extra bones.

**Mixamo.** `LeftUpLeg` is the thigh and **`LeftLeg` the lower leg**: a map written for a
skeleton whose `LeftLeg` is the thigh puts the shin under the hip, and the parent-chain gate fails
it. Some skeletons carry four joints per finger, the first at the palm (a metacarpal); map their
`2–4` to the contract's `1–3` in a role-map file, and confirm which joint sits at the palm by
dumping the skeleton and checking that its head is nearer the wrist than the knuckles.

**Auto-Rig Pro.** `arp` is the humanoid export without *Rename for UE*, the shape `blender-retarget`
→ `brt_arp` produces, as the FBX for Unity, the GLB for Godot and the FBX for Unreal alike (the
Unreal one adds the finger metacarpals, which the parent chain passes); `arp-ue` is the same
export with *Rename for UE* on (`root` exists only when the master trajectory is exported). Both
columns follow the add-on's rename code. For Godot `brt_arp` turns the add-on's *Rename for Godot*
off: it renames the body bones to the profile's names, but a face's bones come out as `c_jawbone`
and `Leftc_eye`, names outside the profile, and the file no longer reads as `arp`; with it off the
GLB carries the same names as the FBX and `--godot-out` derives the profile names.

- Confirm the spine count before trusting `Chest` and `UpperChest`: a two-bone spine exports
  `spine_01.x`, `spine_02.x` only, `UpperChest` comes back missing, and the rig passes the core
  tier but not the contract tier. Set the add-on's spine *Count* to 4 (it counts its root, so
  Count 4 gives `spine_01.x`–`spine_03.x`; Count 3 gives two), or accept a rig that is core-tier
  only. `brt_arp`'s `pipeline` op takes the count from the markers file, 4 by default.
- Twist bones (`thigh_twist.l`, `arm_twist.l`) sit inside the chains; the chain check walks past
  them, and they are reported as extra.
- A rig with a face exports `c_jawbone.x` under `head.x`; `arp` maps it to `Jaw`, an extra role
  outside the contract: it reaches `retarget_map`, `extra_roles` and the engine names (Unity's
  optional `Jaw`), never the contract tier or the bone count. With eyes it also exports `c_eye.l` /
  `c_eye.r` (under `c_eye_offset.*`), mapped the same way to the extra roles `Eye.L` / `Eye.R`
  (Unity's LeftEye / RightEye). Without a face nothing changes.

**A purchased clip pack, or any skeleton without a preset.** Many packs share `arp-ue`'s mannequin
names; try `--map auto` first. Otherwise build the map once per skeleton (per level of detail, for
a skeleton whose joint count changes with it):

1. Dump the skeleton (the rig FBX imported into Blender, the snippet below).
2. `contract_map.py suggest pack.json --out pack-map.json` proposes a map from the names.
3. Review every row against the dump — a suggestion is never a map until a person has read it —
   and run `contract_map.py map pack.json --map pack-map.json --min-fingers 30`.

A pack with no finger bones maps the body only; keep it on the core tier and pose the fingers with
a fixed hand shape.

## Dumping a skeleton

**Blender** (armature space; the format `contract_map.py` reads; a `bcr_fbx` snapshot also reads
as is). Blender's FBX importer marks every bone deform, `Root` included, so `deform` is taken from
the weights: a bone deforms when it is marked deform and some vertex carries its group.

```python
import bpy, json
rig = bpy.data.objects["RunnerRig"]
weighted = {m.vertex_groups[g.group].name for m in bpy.data.objects
            if m.type == 'MESH' and m.find_armature() == rig
            for v in m.data.vertices for g in v.groups if g.weight > 0}
bones = [{"name": b.name, "parent": b.parent.name if b.parent else None,
          "head": list(rig.matrix_world @ b.head_local), "tail": list(rig.matrix_world @ b.tail_local),
          "deform": b.use_deform and b.name in weighted} for b in rig.data.bones]
json.dump({"schema": "skeleton/1", "source": "blender", "up": "+Z", "forward": "-Y", "units": "m",
           "bones": bones}, open("/tmp/runner-skeleton.json", "w"), indent=1)
```

**BVH**: pass the file itself; `contract_map.py` reads the HIERARCHY (head = summed `OFFSET`s,
tail = the first child or the End Site) and converts Y-up to Z-up the way Blender's importer does.
`--scale 0.01` for a file in centimetres. `contract_map.py bvh clip.bvh --out clip-skeleton.json`
writes the skeleton JSON on its own, with each joint's `channels` (a root with position channels
carries translation that the retarget must keep).

## Mapping and gating

```bash
python3 scripts/contract_map.py map runner-skeleton.json --require contract --min-fingers 30
python3 scripts/contract_map.py map walk.bvh --scale 0.01 --map mixamo --map-out walk-map.json
python3 scripts/contract_map.py map pack.json --map auto --unity-out Assets/Models/Runner/runner.human.json
python3 scripts/contract_map.py map runner.glb.skeleton.json --map arp --require contract --godot-out runner.bone-names.json
```

| Gate | Fails when |
|---|---|
| `required` | any of the 15 core bones is unmapped (`--require core`, the default; `unity` is an older name for it) |
| `contract` (`--require contract`) | any contract bone is unmapped, `Root` deforms, `Root` is off the origin, the origin is not between the feet, or the upper arms are outside the A-pose range; a names-only skeleton (no heads) fails it too, since the rest cannot be checked |
| `fingers` (`--min-fingers N`) | fewer than N finger bones are mapped, both hands together |
| `unique` | one source bone is mapped to two contract bones |
| `parent_chain` | a mapped bone's nearest mapped source ancestor is not its nearest mapped contract ancestor: a leg under the wrong hip, a finger under the forearm, a map that takes a thigh for a shin |
| `sides` | an `.L` bone does not lie at larger x than its `.R` twin: left and right swapped, or the skeleton faces +Y |
| `axes` | Head not above Hips, Hips not above the feet (wrong up axis), or toes behind the foot (wrong facing) |

The report's `retarget_map` is `{contract_bone: source_bone}`, the orientation
`brt_retarget` takes for `map` (target: source); `--map-out` writes it as a role-map file
(`role-map/1`). `human` (and `--unity-out`) is `[{humanName, boneName}]` for Unity; `--godot-out`
and the other engine files are in [Engine names](#engine-names). Exit 0 every gate passed, 2 a gate
failed, 1 refused input.

## Acceptance — a character is on the contract when

1. `contract_map.py map <its dump> --map <its map> --require contract --min-fingers 30` exits 0
   (`contract` for a rig built with the contract's names, `arp` for an Auto-Rig Pro export):
   every bone present by name, chains, sides, axes, Root and the A-pose rest all pass. A character
   with mitten hands drops `--min-fingers` and keeps the finger bones unweighted, so every clip
   still binds.
2. Scale 1 and rotations applied on the armature and every mesh; the FBX is exported with *Only
   Deform Bones* off, or `Root` (non-deform) is left out of the file.
3. The body FBX carries the rest pose, not an action: an importer can take the first frame of an
   action in the file as the model's default pose (Unity does).
4. A source skeleton is accepted for retargeting when `map` exits 0 on the core tier with its role
   map, and a person has read `missing_optional` and `extra`.
