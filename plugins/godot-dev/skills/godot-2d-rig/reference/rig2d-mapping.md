# rig2d/1 to Skeleton2D, Bone2D and Polygon2D

> Part of `godot-2d-rig`. The converter is `scripts/rig2d_to_scene.py`; the in-engine builder and
> helpers are `resources/rig2d_builder.gd`.

## 1. What each rig2d key becomes

`comfyui-asset-generation` (layer_split) writes `rig2d.json` beside one full-canvas PNG per
layer, `<layer>.png`, and a `manifest.json`.

| rig2d/1 | Godot | Note |
|---|---|---|
| `width`, `height` | the canvas every layer PNG must match | a layer of another size is refused |
| `bones[]` `{name, parent, hx, hy, tx, ty}` | a `Bone2D` per bone under `Skeleton2D`, nested by `parent` (`""` is a root) | section 2 |
| `parts[]` `{name, bones, verts, indices, bw}` | mesh: a `Polygon2D` under the Parts node; cutout: a `Sprite2D` under its heaviest bone | section 3 |
| `layers` (top to bottom) | the draw order: parts written bottom first; cutout `z_index` | section 4 |
| `swaps[]` `{category, labels, layers}` | the first state shown, the rest `visible = false`; paths in metadata `rig2d_swaps` | `manifest.json`'s `hidden` wins when present |
| `face`, `sway` | metadata `rig2d_face`, `rig2d_sway` on the root | section 6 |
| `view`, origin | metadata `rig2d_view`, `rig2d_origin` (the canvas point at the node's position) | |
| `joints`, `props`, `landmarks`, `sides` | not used by the scene | the asset side's gates read them |

A file stamped `rig2d/1` that misses a required key is refused (exit 1); an unstamped file is read
with one `WARN`; any other stamp is refused.

## 2. Coordinates and bones

rig2d/1 is canvas pixels with y down. Godot 2D is y down too, and its unit is the pixel, so
**nothing flips and nothing scales**. What changes is the origin and the frame each number is in:

- The scene's (0, 0) is a canvas point, `--origin`: `ground` (default) is the root bone's x and the
  lowest vertex of any part, so the feet stand on the node's position; `root` is the root bone's
  head; `X,Y` is any canvas point. Every position is canvas minus origin.
- A `Bone2D` sits at its head, relative to its parent's head (the root bone: relative to the
  origin), with **no rotation at rest**; `rest` is set to that transform. Rotating a bone turns its
  subtree about its head.
- Length and direction come from head to tail, with `auto_calculate_length_and_angle = false`
  (a leaf bone has no child to compute them from). In the `.tscn` text **`bone_angle` is in
  degrees**; the API (`Bone2D.set_bone_angle`, `Bone2D.get_bone_angle`) is in radians. A writer
  that puts radians in the text gets angles 57 times too small.
- A bone whose `rest` was never set keeps the default all-zero transform and every part skinned to
  it collapses; `check()` reports it.

```
[node name="hips" type="Bone2D" parent="Skeleton2D"]
position = Vector2(0, -36)
rest = Transform2D(1, 0, 0, 1, 0, -36)
auto_calculate_length_and_angle = false
length = 12
bone_angle = -90
```

With y down, a positive rotation turns a bone clockwise on screen.

## 3. Parts

**Mesh** (default): one `Polygon2D` per part with `verts` non-empty.

| Property | Value |
|---|---|
| `texture` | the layer PNG, by a path relative to the `.tscn` |
| `uv` | the part's `verts` as they are: texture pixels of the full-canvas layer |
| `polygon` | `verts` minus the origin |
| `polygons` | one `PackedInt32Array` per triangle of `indices` |
| `skeleton` | `NodePath("../../Skeleton2D")` from `Parts/<part>` |
| `bones` | per bone of the part: its path **relative to the Skeleton2D** (`"hips/chest"`) and a `PackedFloat32Array` with one weight per vertex |

rig2d's `bw` is sparse, `i0, w0, i1, w1` per vertex with indices into the part's own `bones`; the
converter adds each pair into the dense array of that bone. A part with three bones (a two-segment
fringe) still has two weights per vertex; the third bone's array is zero there.

```
bones = ["hips", PackedFloat32Array(0, 0, 0.5, 0.5), "hips/chest", PackedFloat32Array(1, 1, 0.5, 0.5)]
```

At rest every `polygon[i] + origin` equals `uv[i]`, so each layer pixel is drawn where it was in
the canvas. The deformation itself is computed where the part is drawn, so it is not observable
headless: the checks prove the data that drives it.

**Cutout** (`--mode cutout`): one `Sprite2D` per part, `region_enabled` on the bounding box of its
vertices, `centered = false`, parented to the bone carrying the most weight, positioned so that at
rest the region sits where the layer drew it. No skinning: a part bends only at its own bone.
When a part has the same name as a child bone of its bone, the sprite is named `<part>_part`; find
a cutout part by type, `find_children(name, "Sprite2D")`, because bones and parts share names
(`head` is both).

Pick mesh for anything that bends across a joint (sleeves, legs, a torso over the hips); pick
cutout for stiff pieces (a held prop, a visor) and a quick first look.

## 4. Draw order

`layers` runs from the top of the stack to the bottom. Godot draws later siblings over earlier
ones, so the converter writes Parts children bottom layer first: the last layer of `layers` is
the first child. In cutout mode the parts live under different bones, so tree order no longer
follows the stack: each sprite gets `z_index = len(layers) - 1 - position`. A `z_index` orders
everything on the same canvas layer, not just the character, so other nodes at z 0 to
`len(layers) - 1` can draw between the parts; keep the courier on its own `CanvasLayer` or the
world's sprites outside that range.

## 5. Swaps

The first state listed in each category is the rest state (eyes `open`, mouth `closed`); the
others start hidden. The root's `rig2d_swaps` metadata maps category → label → node path:

```gdscript
const Rig2D = preload("res://tools/rig2d_builder.gd")
Rig2D.set_swap(courier, "eyes", "closed")    # shows eyes_closed, hides the other eye states
Rig2D.set_swap(courier, "mouth", "open")
```

`set_swap` returns false for a category or label the rig does not have (a half state exists only
when its fill was usable on the asset side), so a blink driver can fall back to two states.

**Layer names are the contract.** A renamed layer has no part and no swap entry; convert again
after any rename on the asset side.

## 6. Face and sway, as data

The converter writes `face` and `sway` as metadata; the formulas come from the rig2d/1 schema.

| Entry | Drive it as |
|---|---|
| `face.parallax[] {bone, k}` | translate the bone from rest by `(angle / 30) * k * max_shift` px, along x for a head turn left and right, y for up and down |
| `face.gaze[] {bone, rx, ry}` | translate the pupil bone by `rx * eye_x`, `ry * eye_y` px, with eye_x, eye_y in -1 to 1 |
| `sway[] {bone, deg, period, phase}` | rotate the bone from rest by `deg * sin(2 pi (t / period + phase))` degrees |

`Rig2D.sway_idle(courier)` turns the sway list into a looping `Animation` of rotation tracks (16
keys per period, linear), with paths relative to the character root:

```gdscript
var lib := AnimationLibrary.new()
lib.add_animation(&"idle", Rig2D.sway_idle(courier))
var player := AnimationPlayer.new()      # directly under the character root
courier.add_child(player)
player.add_animation_library(&"", lib)
player.play(&"idle")
```

Headless, `AnimationPlayer.advance` of 0.5 s on a 4-degree, 2-second sway gives the head bone 4
degrees in radians, and 0 at 1 s. Pick periods that divide the loop's length, or that bone jumps
at the wrap.

## 7. Animating bones by hand

A cut-out or skinned character animates by rotating bones: value tracks on
`Skeleton2D/<bone path>:rotation`, relative to the `AnimationPlayer`'s root node (its parent, by
default). Rotations are offsets from a rest rotation of 0. Moving a bone's position stretches the
parts weighted to it; that is right for the face's parallax and wrong for limbs.

## 8. Failure modes

| Symptom | Cause | Check |
|---|---|---|
| Parts collapse to a point, or vanish when skinned | a `Bone2D` whose `rest` was never set | `check()`: "rest is not set" |
| A part does not follow its bone | a `bones` path relative to the wrong node (it is relative to the Skeleton2D), or `skeleton` pointing at nothing | `check()`: "is not a Bone2D" |
| A part tears or shrinks when a bone turns | weights that do not sum to 1 | `rig2d_to_scene.py --check-only`, `check()` |
| The arm draws behind the torso | `layers` written top first, or cutout parts without `z_index` | the order of Parts children |
| Two eye states show at once | swap states not hidden | `set_swap`, or `manifest.json`'s `hidden` |
| Bones point the wrong way in the editor | radians written as `bone_angle` text | `Bone2D.get_bone_angle` against the head-to-tail angle |
| `ERROR: ... referenced non-existent resource` | a layer PNG outside the project, renamed, or not imported | load the scene in a `-s` run and scan for `ERROR:` |
