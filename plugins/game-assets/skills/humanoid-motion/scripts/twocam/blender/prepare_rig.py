"""prepare_rig.py — make a rigged contract character ready for the two cameras: rig_info.json, limb paint, twocam.blend.

Replaces the rig-writing half of patch-gg/anymove's blender/build_rig.py (write_rig_info, paint_legs, the save),
commit 7a82a0a8fadffddd5c24fabf0697d9b6c814ce6e, Apache License 2.0. Upstream built the armature from a
hand-written rig.json; here the character is already rigged (character-autorig or the hand-built route) on the
humanoid contract, so this reads its armature: every body bone's rest matrix with its roll, parent, head and tail,
mapped to the contract by name or by a role map, and hands them to ../skeleton.py, which adds the keypoints, feet,
limits in each bone's anatomical frame, limb pairs and paint groups. The limbs are painted from the contract's
left and right arms and legs. Fingers are not solved and Root stays at rest.

usage:
    Blender -b --factory-startup -P prepare_rig.py -- RIGGED.blend OUT_DIR [--rig NAME] [--body NAME]
            [--map ROLE_MAP.json] [--character CHARACTER.json] [--height 1.7] [--prop OBJECT]
    Blender -b --factory-startup -P prepare_rig.py -- --selftest
Writes OUT_DIR/rig_info.json and OUT_DIR/twocam.blend (the painted copy the dataset, reference and capture renders
use; RIGGED.blend is not changed). The layout is the character.json "layout", else the 1376 x 768 humanoid frame
scaled to the mesh's height.
--prop OBJECT names a rigid mesh parented to a solved bone of the rig (the Mallet on Hand.R; anything else is refused,
exit 1) and adds rig_info twocam.prop = {object, bone, grip_local, axis_local, length}, read at rest in the bone's
armature-space frame (the frame solve.py's pose matrices use): grip_local is the object's origin, axis_local the unit
direction of the mesh's long axis, toward the end farther from the origin, length the reach along it from the origin.
The long axis follows the shaft: the principal axis of the faces by area (the vertices, on a mesh with none), then a line
through the medians of slices along it, so a dense or one-sided head does not tilt it. An origin far from that axis or
from the bone is refused, exit 1. Nothing else in rig_info changes.
Prints one line `TWOCAM_JSON {...}`. Gates: rig.at_origin (the armature object has an identity transform, so armature
space is world space), body.skinned (the mesh has an Armature modifier on the rig), rig.required_bones, rig.sides,
rig.upright (from skeleton.py), rig.paint (every limb has painted vertices).
Exit codes: 0 every gate passed (or the selftest passed), 2 a gate failed (nothing written), 1 an error.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile

if __name__ == "__main__" and globals().get("__file__"):
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bpy  # noqa: E402
import numpy as np  # noqa: E402

import bcommon as B  # noqa: E402
from layout import Layout  # noqa: E402
from skeleton import build_rig_info  # noqa: E402


def find_objects(rig_name=None, body_name=None):
    arms = [o for o in bpy.data.objects if o.type == "ARMATURE"]
    rig = bpy.data.objects.get(rig_name) if rig_name else (arms[0] if len(arms) == 1 else None)
    if rig is None or rig.type != "ARMATURE":
        raise ValueError(f"armature: name it with --rig (found {[o.name for o in arms]})")
    meshes = [o for o in bpy.data.objects if o.type == "MESH" and
              any(m.type == "ARMATURE" and m.object == rig for m in o.modifiers)]
    if body_name:
        body = bpy.data.objects.get(body_name)
    else:
        body = max(meshes, key=lambda o: len(o.data.vertices)) if meshes else None
    if body is None or body.type != "MESH":
        raise ValueError(f"body mesh: name it with --body (skinned to {rig.name}: {[o.name for o in meshes]})")
    return rig, body


# Between the shared:chain_tails markers: a copy of tools/shared-blocks/chain_tails.py (also in
# blender-retarget's brt_arp.py and character-autorig's deform_gate.py); check-consistency keeps them equal.
# >>> shared:chain_tails
def chain_free_tails(bones, prefix="cc_", tol=1e-4):
    """{name: tail} for bones [(name, parent, head, tail)] (armature space), each tail where Blender's
    FBX importer puts it when the file holds no `prefix` (secondary-chain) bones.

    The importer gives a bone the mean distance to its child bones' heads as its length (a child at the
    same point counts), its parent's length when it has none, at least 0.01, along the bone's own axis;
    it never turns a bone toward a child. So a chain hung under a contract bone (hair under the Head,
    shorts hems under a thigh) lengthens that bone and every childless bone below it, and nothing else.
    A rig whose lengths do not follow that rule (built in Blender, not imported) is returned unchanged,
    and so is every bone the chains do not reach. Chain bones keep their own tails."""
    info = {n: (p, tuple(map(float, h)), tuple(map(float, t))) for n, p, h, t in bones}
    kids = {}
    for n, (p, _, _) in info.items():
        if p in info:
            kids.setdefault(p, []).append(n)

    def dist(a, b):
        return sum((x - y) ** 2 for x, y in zip(a, b)) ** 0.5

    def sizes(skip):
        out = {}

        def walk(n, parent_size):
            h = info[n][1]
            ch = [c for c in kids.get(n, []) if not (skip and c.startswith(prefix))]
            own = sum(dist(info[c][1], h) for c in ch) / len(ch) if ch else parent_size
            out[n] = own
            for c in kids.get(n, []):
                walk(c, own)
        for n, (p, _, _) in info.items():
            if p not in info:
                walk(n, 1.0)
        return out

    tails = {n: t for n, (_, _, t) in info.items()}
    if not any(n.startswith(prefix) for n in info):
        return tails
    with_cc, without = sizes(False), sizes(True)
    near = lambda a, b: abs(a - b) <= tol * max(1.0, abs(a))
    if not all(near(max(0.01, with_cc[n]), dist(h, t)) for n, (_, h, t) in info.items()):
        return tails                       # not the importer's lengths: leave the rig as it is
    for n, (_, h, t) in info.items():
        if n.startswith(prefix) or near(with_cc[n], without[n]):
            continue
        length = dist(h, t)
        k = max(0.01, without[n]) / length if length > 0 else 0.0
        tails[n] = tuple(hh + (tt - hh) * k for hh, tt in zip(h, t))
    return tails
# <<< shared:chain_tails


def dump(rig) -> dict:
    """Every bone's rest data; a secondary-chain (cc_) bone under the Head or a thigh lengthens it on FBX
    import, so tails are read as without the chains (chain_free_tails) and the keypoints stay where they were."""
    tails = chain_free_tails([(b.name, b.parent.name if b.parent else None, tuple(b.head_local),
                               tuple(b.tail_local)) for b in rig.data.bones])
    return {b.name: {"parent": b.parent.name if b.parent else None, "head": np.array(b.head_local),
                     "tail": np.array(tails[b.name]), "matrix_local": [list(r) for r in b.matrix_local]}
            for b in rig.data.bones}


PROP_SLICES = 16                  # slices along the prop for the medial line
PROP_OFF_AXIS, PROP_OFF_AXIS_M = 0.25, 0.10   # the origin's distance from the axis: of the prop's span, and at least (m)
PROP_OFF_BONE_M, PROP_OFF_BONE_LENGTHS = 0.25, 3.0   # the origin's distance from the bone: m, or bone lengths if more


def principal(points: np.ndarray, weights=None) -> np.ndarray:
    """The unit direction of largest spread of N x 3 points (weighted)."""
    w = np.ones(len(points)) if weights is None else np.asarray(weights, float)
    c = (points * w[:, None]).sum(0) / w.sum()
    d = points - c
    return np.linalg.eigh((d * w[:, None]).T @ d)[1][:, -1]


def prop_axis(pts: np.ndarray, tris: np.ndarray) -> tuple:
    """(unit long axis, a point on it) of a mesh: N x 3 vertices, M x 3 triangle indices (may be empty)."""
    mid, w = pts, np.ones(len(pts))
    if len(tris):
        a, b, c = pts[tris[:, 0]], pts[tris[:, 1]], pts[tris[:, 2]]
        area = 0.5 * np.linalg.norm(np.cross(b - a, c - a), axis=1)
        if area.sum() > 1e-12:
            mid, w = ((a + b + c) / 3)[area > 0], area[area > 0]
    axis = principal(mid, w)
    centre = (mid * w[:, None]).sum(0) / w.sum()
    for _ in range(2):      # a head is a few slices of many: the medians of the slices lie on the shaft
        s = (mid - centre) @ axis
        cut = np.minimum(((s - s.min()) / max(float(np.ptp(s)), 1e-9) * PROP_SLICES).astype(int), PROP_SLICES - 1)
        slices = [mid[cut == k] for k in np.unique(cut)]
        med = np.array([np.median(x, axis=0) for x in slices])
        size = []
        for x, m in zip(slices, med):      # how wide each slice is about its median, off the axis
            off = x - m
            size.append(float(np.median(np.linalg.norm(off - (off @ axis)[:, None] * axis, axis=1))))
        size = np.array(size)
        med = med[size <= 2 * np.median(size) + 1e-6]   # the shaft's slices: a head's are wider
        if len(med) < 3:
            break
        new = principal(med)
        axis = new if new @ axis >= 0 else -new
        centre = med.mean(0)
    return axis, centre


def prop_block(rig, name: str, info: dict) -> dict:
    """twocam.prop for the mesh `name`, a child of a solved bone of `rig`. The child's matrix in the bone's frame is
    read from its parenting, so it holds whatever pose the rig was saved in. Raises ValueError (exit 1) otherwise."""
    obj = bpy.data.objects.get(name)
    if obj is None or obj.type != "MESH":
        raise ValueError(f"--prop {name}: no mesh object of that name")
    if obj.parent != rig or obj.parent_type != "BONE" or obj.parent_bone not in rig.data.bones:
        raise ValueError(f"--prop {name}: not parented to a bone of {rig.name}")
    if obj.parent_bone not in [b["name"] for b in info["bones"]]:
        raise ValueError(f"--prop {name}: its bone {obj.parent_bone} is not one of the solved bones")
    if not len(obj.data.vertices):
        raise ValueError(f"--prop {name}: the mesh has no vertices")
    bone = rig.data.bones[obj.parent_bone]
    child = np.array(obj.matrix_parent_inverse) @ np.array(obj.matrix_basis)
    if bone.use_relative_parent:             # follows the bone's deformation: rest bone x child = the child at rest
        M = np.linalg.inv(np.array(bone.matrix_local)) @ child
    else:                                    # Blender hangs a bone's child from the bone's tail
        tail = np.eye(4)
        tail[1, 3] = bone.length
        M = tail @ child
    co = np.empty(len(obj.data.vertices) * 3)
    obj.data.vertices.foreach_get("co", co)
    pts = (M[:3, :3] @ co.reshape(-1, 3).T + M[:3, 3:4]).T
    grip = M[:3, 3]
    if np.linalg.norm(pts - grip, axis=1).max() < 1e-4:
        raise ValueError(f"--prop {name}: every vertex sits on the object's origin")
    obj.data.calc_loop_triangles()
    tris = np.empty(len(obj.data.loop_triangles) * 3, dtype=np.int32)
    obj.data.loop_triangles.foreach_get("vertices", tris)
    axis, centre = prop_axis(pts, tris.reshape(-1, 3))
    along = (pts - grip) @ axis
    if -along.min() > along.max():      # toward the end farther from the origin
        axis, along = -axis, -along
    span = float(np.ptp(along))
    if span < 1e-4:
        raise ValueError(f"--prop {name}: the mesh has no extent along its axis")
    at = (grip - centre) @ axis
    ends = (pts - centre) @ axis
    off_axis = float(np.linalg.norm(grip - (centre + np.clip(at, ends.min(), ends.max()) * axis)))
    if off_axis > max(PROP_OFF_AXIS * span, PROP_OFF_AXIS_M):
        raise ValueError(f"--prop {name}: its origin is {off_axis:.3f} m from the prop's long axis (span {span:.3f} m): "
                         "put the origin on the grip")
    off_bone = float(np.linalg.norm(grip - np.array([0.0, np.clip(grip[1], 0.0, bone.length), 0.0])))
    if off_bone > max(PROP_OFF_BONE_M, PROP_OFF_BONE_LENGTHS * bone.length):
        raise ValueError(f"--prop {name}: its origin is {off_bone:.3f} m from bone {bone.name}: put the origin on the grip")
    return {"object": obj.name, "bone": bone.name, "grip_local": grip.round(7).tolist(),
            "axis_local": axis.round(7).tolist(), "length": round(float(along.max()), 6)}


def prepare(p: dict) -> tuple:
    if p.get("blend"):
        bpy.ops.wm.open_mainfile(filepath=p["blend"])
    rig, body = find_objects(p.get("rig"), p.get("body"))
    role = None
    if p.get("map"):
        with open(p["map"], encoding="utf-8") as f:
            role = json.load(f).get("bones")
    mw = np.array(rig.matrix_world)
    gates = [B.gate("rig.at_origin", float(np.abs(mw - np.eye(4)).max()), "identity within 1e-5",
                    np.abs(mw - np.eye(4)).max() < 1e-5),
             B.gate("body.skinned", body.name, f"Armature modifier on {rig.name}",
                    any(m.type == "ARMATURE" and m.object == rig for m in body.modifiers))]
    character = {}
    if p.get("character"):
        with open(p["character"], encoding="utf-8") as f:
            character = json.load(f)
    if "layout" in character:
        L = Layout.from_dict(character["layout"])
    else:
        top = p.get("height") or max((body.matrix_world @ v.co).z for v in body.data.vertices)
        L = Layout.humanoid(float(top))
    info, g2 = build_rig_info(dump(rig), role, L.as_dict())
    gates += g2
    out = {"rig": rig.name, "body": body.name, "layout": L.as_dict()}
    if info is None or not all(g["pass"] for g in gates):
        return B.report("prepare_rig.py", p, gates, **out), 2
    info["twocam"]["objects"] = {"rig": rig.name, "body": body.name}
    if p.get("prop"):
        info["twocam"]["prop"] = prop_block(rig, p["prop"], info)
        out["prop"] = info["twocam"]["prop"]
    painted = B.paint_limbs(body, info["twocam"]["paint"])
    gates.append(B.gate("rig.paint", painted, "> 0 vertices per limb", all(v > 0 for v in painted.values())))
    out.update({"painted": painted, "bones": len(info["bones"]), "keypoints": len(info["keypoints"])})
    if not all(g["pass"] for g in gates):
        return B.report("prepare_rig.py", p, gates, **out), 2
    os.makedirs(p["out_dir"], exist_ok=True)
    ri = os.path.join(p["out_dir"], "rig_info.json")
    with open(ri, "w", encoding="utf-8") as f:
        json.dump(info, f, indent=1)
    blend = os.path.join(p["out_dir"], "twocam.blend")
    bpy.ops.wm.save_as_mainfile(filepath=blend, copy=True)
    out.update({"rig_info": ri, "blend": blend})
    return B.report("prepare_rig.py", p, gates, **out), 0


def selftest() -> tuple:
    checks = []
    with tempfile.TemporaryDirectory() as td:
        rig, body = B.demo_scene()
        r, code = prepare({"out_dir": td})
        checks.append({"name": "demo contract character passes, exit 0", "pass": code == 0 and r["pass"] is True})
        checks.append({"name": "a passing gate/1 report", "pass": r.get("schema") == "gate/1" and r.get("pass") is True
                       and "ok" not in r and all("ok" not in g for g in r.get("gates", []))})
        B.contract_sample("prepare_rig", "demo", r)
        info = B.load_info(os.path.join(td, "rig_info.json")) if code == 0 else {"bones": []}
        bone_ok = True
        for bi in info["bones"]:   # the roll Blender stored is the one written
            bone_ok &= np.allclose(bi["matrix_local"], [list(x) for x in rig.data.bones[bi["name"]].matrix_local], atol=1e-6)
        checks.append({"name": "rest matrices read from Blender", "pass": bool(info["bones"]) and bone_ok})
        checks.append({"name": "every limb painted", "pass": code == 0 and all(v > 0 for v in r["painted"].values())})
        checks.append({"name": "twocam.blend written", "pass": os.path.exists(os.path.join(td, "twocam.blend"))})
        bpy.ops.mesh.primitive_cube_add(size=0.2)
        loose = bpy.context.object
        r, code = prepare({"out_dir": os.path.join(td, "s"), "body": loose.name})
        checks.append({"name": "a mesh without the Armature modifier fails body.skinned, exit 2",
                       "pass": code == 2 and not r["gates"][1]["pass"]})
        bpy.data.objects.remove(loose)
        rig.location.x = 0.5
        bpy.context.view_layer.update()
        r, code = prepare({"out_dir": os.path.join(td, "b")})
        checks.append({"name": "a moved armature object fails rig.at_origin, exit 2",
                       "pass": code == 2 and not r["gates"][0]["pass"]})
        rig.location.x = 0
        bpy.context.view_layer.objects.active = rig
        bpy.ops.object.mode_set(mode="EDIT")
        rig.data.edit_bones.remove(rig.data.edit_bones["Toes.L"])
        bpy.ops.object.mode_set(mode="OBJECT")
        r, code = prepare({"out_dir": os.path.join(td, "c")})
        checks.append({"name": "a missing Toes.L fails rig.required_bones, exit 2",
                       "pass": code == 2 and not next(g for g in r["gates"] if g["name"] == "rig.required_bones")["pass"]})
        B.demo_scene()
        for vg in list(bpy.data.objects["body"].vertex_groups):
            if vg.name.endswith(".R") and vg.name.startswith(("UpperLeg", "LowerLeg", "Foot", "Toes")):
                bpy.data.objects["body"].vertex_groups.remove(vg)
        r, code = prepare({"out_dir": os.path.join(td, "d")})
        checks.append({"name": "an unweighted right leg fails rig.paint, exit 2",
                       "pass": code == 2 and not next(g for g in r["gates"] if g["name"] == "rig.paint")["pass"]})
        # a prop: the courier's Mallet on the right hand
        rig, body = B.demo_scene()
        r, code = prepare({"out_dir": os.path.join(td, "plain")})
        plain = B.load_info(os.path.join(td, "plain", "rig_info.json"))
        me = bpy.data.meshes.new("Mallet")
        me.from_pydata([(0, 0, -0.08), (0.02, 0, 0), (0.01, 0.03, 0.62)], [], [])
        prop = bpy.data.objects.new("Mallet", me)
        bpy.context.scene.collection.objects.link(prop)
        prop.parent, prop.parent_type, prop.parent_bone = rig, "BONE", "Hand.R"
        prop.location, prop.rotation_euler, prop.scale = (0.01, -0.02, 0.03), (0.4, -0.3, 1.1), (1.2, 1.2, 1.2)
        bpy.context.view_layer.update()
        r, code = prepare({"out_dir": os.path.join(td, "prop"), "prop": "Mallet"})
        withp = B.load_info(os.path.join(td, "prop", "rig_info.json")) if code == 0 else {"twocam": {}}
        block = withp["twocam"].pop("prop", None)
        checks.append({"name": "--prop writes twocam.prop and leaves the rest of rig_info as it was",
                       "pass": code == 0 and block is not None and withp == plain
                       and set(block) == {"object", "bone", "grip_local", "axis_local", "length"}
                       and block["bone"] == "Hand.R"})
        ok_pose = False
        if block:
            pb = rig.pose.bones["Hand.R"]
            pb.rotation_mode = "QUATERNION"
            pb.rotation_quaternion = (0.8, 0.2, 0.4, 0.4)
            rig.pose.bones["LowerArm.R"].rotation_mode = "XYZ"
            rig.pose.bones["LowerArm.R"].rotation_euler = (-0.7, 0.5, 0.1)
            bpy.context.view_layer.update()
            pm = np.array(pb.matrix)
            world = np.array(prop.matrix_world)
            near, far = world @ np.r_[0, 0, -0.08, 1.0], world @ np.r_[0.01, 0.03, 0.62, 1.0]
            grip = np.r_[block["grip_local"], 1.0]
            shaft = (far - near)[:3] / np.linalg.norm((far - near)[:3])
            posed_axis = pm[:3, :3] @ np.array(block["axis_local"])
            reach = float((far - world[:, 3])[:3] @ posed_axis)
            ok_pose = np.allclose(pm @ grip, world[:, 3], atol=2e-5) and float(posed_axis @ shaft) > np.cos(np.radians(3)) \
                and abs(reach - block["length"]) < 2e-4
            r2, code2 = prepare({"out_dir": os.path.join(td, "posed"), "prop": "Mallet"})
            posed = B.load_info(os.path.join(td, "posed", "rig_info.json"))["twocam"]["prop"] if code2 == 0 else None
            checks.append({"name": "the block does not depend on the pose the rig is saved in", "pass": posed == block})
        checks.append({"name": "the pose matrix on grip_local and axis_local lands on the prop's origin, along its long axis, length its reach",
                       "pass": bool(ok_pose)})
        import bmesh
        from mathutils import Matrix

        def boxes_mesh(mesh_name, parts):
            """A mesh of boxes (centre, half sizes, cuts); cuts subdivide a box, so its faces outnumber the rest."""
            verts, faces = [], []
            for centre, half, cuts in parts:
                bm = bmesh.new()
                bmesh.ops.create_cube(bm, size=2.0)
                if cuts:
                    bmesh.ops.subdivide_edges(bm, edges=bm.edges[:], cuts=cuts, use_grid_fill=True)
                bm.verts.index_update()
                base = len(verts)
                verts += [tuple(c + h * x for c, h, x in zip(centre, half, v.co)) for v in bm.verts]
                faces += [[base + v.index for v in f.verts] for f in bm.faces]
                bm.free()
            mesh = bpy.data.meshes.new(mesh_name)
            mesh.from_pydata(verts, [], faces)
            mesh.update()
            return mesh

        def on_hand(parts, location=(0.0, 0.0, 0.0), move=None):
            B.demo_scene()              # clears the file's data, so the mesh is built after it
            rg = bpy.data.objects["rig"]
            mesh = boxes_mesh("Mallet", parts)
            if move is not None:
                mesh.transform(Matrix(move.tolist()))
            ob = bpy.data.objects.new("Mallet", mesh)
            bpy.context.scene.collection.objects.link(ob)
            ob.parent, ob.parent_type, ob.parent_bone = rg, "BONE", "Hand.R"
            ob.location = location
            bpy.context.view_layer.update()
            return rg

        def shaft_error(block_, rg):
            """Degrees between the block's axis and the object's own +Z (the shaft), in the bone's frame."""
            ob = bpy.data.objects["Mallet"]
            bone_ = rg.data.bones[ob.parent_bone]
            tail = np.eye(4)
            tail[1, 3] = bone_.length
            local = (tail @ np.array(ob.matrix_parent_inverse) @ np.array(ob.matrix_basis))[:3, :3] @ np.array([0.0, 0.0, 1.0])
            local /= np.linalg.norm(local)
            return float(np.degrees(np.arccos(np.clip(np.array(block_["axis_local"]) @ local, -1, 1))))

        shaft = ((0, 0, 0.3), (0.012, 0.012, 0.375), 0)
        for label, parts, limit in (
                ("a T head", [shaft, ((0, 0, 0.675), (0.12, 0.03, 0.03), 0)], 0.5),
                ("a wide T head", [shaft, ((0, 0, 0.675), (0.2, 0.03, 0.03), 0)], 0.5),
                ("a densely subdivided head", [shaft, ((0, 0, 0.675), (0.12, 0.03, 0.03), 14)], 0.5),
                ("a one-sided head", [shaft, ((0.08, 0, 0.675), (0.09, 0.03, 0.03), 6)], 3.0)):
            rg = on_hand(parts)
            r3, c3 = prepare({"out_dir": os.path.join(td, "head"), "prop": "Mallet"})
            err = shaft_error(r3["prop"], rg) if c3 == 0 else 180.0
            checks.append({"name": f"{label}: axis_local follows the shaft within {limit} deg, length reaches the far end",
                           "pass": c3 == 0 and err <= limit and abs(r3["prop"]["length"] - 0.705) < 0.03, "err_deg": round(err, 3)})
        side = np.eye(4)                        # the geometry 1 m to the side of its origin
        side[0, 3] = -1.0
        for label, loc, move in (("off the mesh", (0.0, 0.0, 0.0), side),
                                 ("far from the bone", (0.0, 0.0, -0.6), None)):
            on_hand([shaft, ((0, 0, 0.675), (0.12, 0.03, 0.03), 0)], loc, move)
            try:
                prepare({"out_dir": os.path.join(td, "far"), "prop": "Mallet"})
                raised = False
            except ValueError:
                raised = True
            checks.append({"name": f"--prop refuses an origin {label}", "pass": raised})
        refused = []
        for setup in ("missing", "no_parent", "object_parent", "unsolved_bone"):
            B.demo_scene()
            rg = bpy.data.objects["rig"]
            m2 = bpy.data.meshes.new("Mallet")
            m2.from_pydata([(0, 0, 0), (0, 0, 0.6)], [], [])
            o2 = bpy.data.objects.new("Mallet", m2)
            bpy.context.scene.collection.objects.link(o2)
            if setup == "object_parent":
                o2.parent = rg
            elif setup == "unsolved_bone":
                o2.parent, o2.parent_type, o2.parent_bone = rg, "BONE", "Root"
            try:
                prepare({"out_dir": os.path.join(td, setup), "prop": "Nothing" if setup == "missing" else "Mallet"})
                refused.append(False)
            except ValueError:
                refused.append(not os.path.exists(os.path.join(td, setup, "rig_info.json")))
        checks.append({"name": "--prop refuses a missing object, one with no parent, one on the armature object and one "
                               "on an unsolved bone, writing nothing", "pass": all(refused) and len(refused) == 4})
    ok = all(c["pass"] for c in checks)
    return {"tool": "prepare_rig.py", "selftest": "pass" if ok else "fail", "checks": len(checks),
            "failed": [c["name"] for c in checks if not c["pass"]]}, 0 if ok else 1


class UsageParser(argparse.ArgumentParser):
    """Usage errors exit 1 (refused), never 2: here 2 is a verdict."""

    def error(self, message):
        self.print_usage(sys.stderr)
        self.exit(1, f"{self.prog}: error: {message}\n")


def main():
    args = B.script_args()
    if "--selftest" in args or args[:1] == ["selftest"]:
        return selftest()
    ap = UsageParser(prog="prepare_rig.py")
    ap.add_argument("blend"); ap.add_argument("out_dir")
    ap.add_argument("--rig"); ap.add_argument("--body"); ap.add_argument("--map"); ap.add_argument("--character")
    ap.add_argument("--height", type=float); ap.add_argument("--prop", metavar="OBJECT")
    a = ap.parse_args(args)
    return prepare(vars(a))


if __name__ == "__main__":
    B.guarded(main)
