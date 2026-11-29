"""test_arp_export_engines.py — brt_arp's `export` and `pipeline` ops and their `engine` param, against stub exporters, in Blender.

    Blender --background --factory-startup --python tests/test_arp_export_engines.py [-- <scratch dir>]

Needs no Auto-Rig Pro: the test registers stand-ins for `arp.arp_export_fbx_panel` and
`arp.arp_export_gltf_panel` that record the add-on's scene settings they saw and write the selection
with Blender's own FBX or glTF exporter, and those scene properties, each logging the order it is set
in. The glTF stand-in, like the add-on, stores the export path in the scene's arp_ge_fp (a file path
setting) and writes the scene's settings as glTF extras. A small rig skins a cube. Prints
`PASS <name>` or `FAIL <name>: <why>` per case and exits 1 when any case fails. Covers: the rows
(unity first and the default, godot second); without `engine` the export still sees Unity, humanoid,
master trajectory and units x100, set in the same order, sets none of the godot row's settings, and
the result names no engine; `engine: "unity"` given gives the same settings in the same order, the
same FBX bytes (the exporter's clock pinned; sizes only when it cannot be), the same skeleton file
and the same result, plus `export.engine` (and the param in the record); `engine: "godot"` with
`glb` runs the glTF stand-in alone with Godot, humanoid, master trajectory, Rename for Godot off,
glTF units x100 off (on with `units_x100`) and the library bake (every action, Actions, first slot,
each action's own range from frame 0, one GLB, no actions list or name filter), puts every setting
back, writes a .glb whose scene extras keep the other settings but not the export path
(`export.extras_removed`), reads it back with the glTF importer into a skeleton file without adding
a custom property to the scene, limits to 4 weights and points `next` at --godot-out; two stamped
actions arrive as clips listed in `export.clips` with their lengths, their brt_clip kept and their
brt_source_file gone; the GLB rewrite itself removes only the keys named, from the arrays named,
pads the JSON chunk to 4 bytes, keeps the binary chunk byte for byte, leaves a file with nothing to
remove untouched and refuses a file that is not a binary glTF; godot without `glb` refuses export_path_missing naming
it; an engine with no row (a wrong case, another name, None, a list) refuses engine_unknown before
anything is written, set or limited; with the FBX exporter unregistered a unity and an unreal
export refuse operator_missing ahead of a missing armature, and with the glTF one unregistered a
godot export does, while the other engine still exports; a scene setting the godot or the unreal
row needs and the add-on lacks refuses export_setting_missing; op pipeline needs the default engine's
FBX exporter as before, refuses an unknown engine first, changing nothing, asks godot for its `glb`
and unreal for its `fbx`. Unreal: `engine: "unreal"` with `fbx` runs the FBX stand-in with Unreal,
humanoid, master trajectory, Rename for UE, UE4, IK bones and Root Motion off, Mannequin Axes on,
units x100 on (off with `units_x100` False) and the library bake with each take named as its action
alone, in that order, puts every setting back, and the unity export still sets none of them; it
writes <stem>.unreal.skeleton.json, limits to 4 weights and adds no names flag to `next`; a saved
.blend and an embedded texture leave no machine path in the file (`export.paths_removed`), the file
keeping its length and every byte outside the paths, and two actions arrive as takes listed in
`export.clips` with their lengths; one stem's Unity FBX, Godot GLB and Unreal FBX keep three
skeleton files; the FBX path rewrite itself, on hand-built 32-bit and 64-bit binary FBX files, changes
only absolute paths that name a folder (the root's "/foobar.fbx", a bare drive and relative paths
stay), to a relative path of the same length under the file's folder or the file name, Windows
paths with their own separator, leaves a file with nothing to change untouched, lists the takes,
and refuses a file that is not a binary FBX or whose records do not nest.
"""
import shutil
import datetime
import json
import os
import struct
import sys
import tempfile
import types

import bpy

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import brt_arp as B  # noqa: E402

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
TMP = argv[0] if argv else tempfile.mkdtemp(prefix="brt_arp_engines_")
os.makedirs(TMP, exist_ok=True)
RESULTS: list[bool] = []
SEEN: list = []
SEEN_GLTF: list = []
SETS: list = []
SETTINGS = ("arp_engine_type", "arp_export_rig_type", "arp_ge_master_traj", "arp_units_x100")
# the godot row's library bake: every action as its own clip, from frame 0, in one GLB
LIBRARY = {"arp_bake_anim": True, "arp_bake_type": "ACTIONS", "arp_bake_only_active": False,
           "arp_bake_only_active_slot": True, "arp_frame_range_type": "FULL", "arp_ge_gltf_anim_start_zero": True,
           "arp_export_use_actlist": False, "arp_export_name_string": "", "arp_export_separate_fbx": False,
           "arp_ge_gltf_format": "GLB"}
GLTF_SETTINGS = SETTINGS + ("arp_rename_for_godot", "arp_ge_gltf_unitsx100", *LIBRARY)
UNITY = {"arp_engine_type": "UNITY", "arp_export_rig_type": "HUMANOID", "arp_ge_master_traj": True,
         "arp_units_x100": True}
# the stand-in scene properties' defaults: each one the godot row changes starts elsewhere
DEFAULTS = {"arp_engine_type": "GODOT", "arp_export_rig_type": "UNIVERSAL", "arp_ge_master_traj": False,
            "arp_units_x100": False, "arp_rename_for_godot": True, "arp_ge_gltf_unitsx100": True,
            "arp_bake_anim": False, "arp_bake_type": "NLA", "arp_bake_only_active": True,
            "arp_bake_only_active_slot": False, "arp_frame_range_type": "SCENE",
            "arp_ge_gltf_anim_start_zero": False, "arp_export_use_actlist": True,
            "arp_export_name_string": "courier", "arp_export_separate_fbx": True,
            "arp_ge_gltf_format": "GLTF_SEPARATE",
            # the unreal row's own settings, each starting elsewhere than the row puts it
            "arp_rename_for_ue": True, "arp_ue4": True, "arp_ue_ik": True, "arp_mannequin_axes": False,
            "arp_ue_root_motion": True, "arp_export_act_name": "DEFAULT"}
GODOT_ONLY = (set(LIBRARY) | {"arp_rename_for_godot", "arp_ge_gltf_unitsx100"}) - set(SETTINGS)
# the unreal row, written out again here: Unreal, humanoid, c_traj root, names kept, no IK bones or
# root motion, the add-on's mannequin axes, then the FBX library bake with plain take names
UNREAL_SCENE = {"arp_engine_type": "UNREAL", "arp_export_rig_type": "HUMANOID", "arp_ge_master_traj": True,
                "arp_rename_for_ue": False, "arp_ue4": False, "arp_ue_ik": False, "arp_mannequin_axes": True,
                "arp_ue_root_motion": False,
                "arp_bake_anim": True, "arp_bake_type": "ACTIONS", "arp_bake_only_active": False,
                "arp_bake_only_active_slot": True, "arp_frame_range_type": "FULL",
                "arp_export_use_actlist": False, "arp_export_name_string": "", "arp_export_separate_fbx": False,
                "arp_export_act_name": "NONE"}
UNREAL_ONLY = {"arp_rename_for_ue", "arp_ue4", "arp_ue_ik", "arp_mannequin_axes", "arp_ue_root_motion",
               "arp_export_act_name"}
UE_SETTINGS = tuple(UNREAL_SCENE) + ("arp_units_x100",)
SEEN_UE: list = []
FBX_OPTS: dict = {}       # extra options of the FBX stand-in's export (a case sets and clears them)
OLD_PIPELINE_OPS = ("arp.append_arp", "arp.show_limb_params", "arp.match_to_rig", "arp.bind_to_rig",
                    "arp.arp_export_fbx_panel")
KTIME = 46186158000       # FBX time units per second


def check(name, fn):
    try:
        note = fn()
    except Exception as exc:          # a failed assert or anything else: report and go on
        print(f"FAIL {name}: {type(exc).__name__}: {exc}", flush=True)
        RESULTS.append(False)
    else:
        print(f"PASS {name}{f' ({note})' if note else ''}", flush=True)
        RESULTS.append(True)


class ARP_OT_arp_export_fbx_panel(bpy.types.Operator):
    bl_idname, bl_label = "arp.arp_export_fbx_panel", "stub"
    filepath: bpy.props.StringProperty()

    def execute(self, context):
        SEEN.append({k: getattr(context.scene, k) for k in SETTINGS})
        SEEN_UE.append({k: getattr(context.scene, k, None) for k in UE_SETTINGS})   # a case may remove one
        SETS.append("export")
        bpy.ops.export_scene.fbx(filepath=self.filepath, use_selection=True, add_leaf_bones=False,
                                 object_types={'ARMATURE', 'MESH'}, **FBX_OPTS)
        return {'FINISHED'}


class ARP_OT_arp_export_gltf_panel(bpy.types.Operator):
    bl_idname, bl_label = "arp.arp_export_gltf_panel", "stub"
    filepath: bpy.props.StringProperty()

    def execute(self, context):
        SEEN_GLTF.append({k: getattr(context.scene, k) for k in GLTF_SETTINGS})
        SETS.append("export_gltf")
        context.scene.arp_ge_fp = self.filepath        # as the add-on does: the export's own path
        gltf_with_extras(self.filepath)
        return {'FINISHED'}


def gltf_with_extras(path):
    """The selection as a GLB with the scene's settings in its extras, as the add-on's exporter writes it."""
    bpy.ops.export_scene.gltf(filepath=path, use_selection=True, export_format='GLB',
                              export_extras=True)


def _logged(name):
    return lambda self, context: SETS.append(name)


def register_props(names=tuple(DEFAULTS)):
    for name in names:
        value = DEFAULTS[name]
        prop = bpy.props.StringProperty if isinstance(value, str) else bpy.props.BoolProperty
        setattr(bpy.types.Scene, name, prop(default=value, update=_logged(name)))


def register():
    register_props()
    bpy.types.Scene.arp_ge_fp = bpy.props.StringProperty(subtype='FILE_PATH')
    bpy.utils.register_class(ARP_OT_arp_export_fbx_panel)
    bpy.utils.register_class(ARP_OT_arp_export_gltf_panel)


def glb_parts(path):
    """(header length, JSON chunk length, JSON document, the bytes after the JSON chunk) of a .glb."""
    data = read(path)
    magic, version, length = struct.unpack_from("<4sII", data, 0)
    size, kind = struct.unpack_from("<I4s", data, 12)
    assert (magic, version, kind) == (b"glTF", 2, b"JSON"), (magic, version, kind)
    assert length == len(data), f"header length {length} != file size {len(data)}"
    return length, size, json.loads(data[20:20 + size].decode("utf-8")), data[20 + size:]


def pin_fbx_clock() -> bool:
    """Blender's FBX exporter stamps datetime.now() into the file header; pin it so two exports of
    one scene compare byte for byte. False when this Blender's exporter keeps its clock elsewhere."""
    try:
        from io_scene_fbx import export_fbx_bin
    except ImportError:
        return False
    if not isinstance(getattr(export_fbx_bin, "datetime", None), types.ModuleType):
        return False

    class Fixed(datetime.datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2026, 1, 1)

    export_fbx_bin.datetime = types.SimpleNamespace(datetime=Fixed)
    return True


BONES = ["root.x", "spine_01.x", "spine_02.x", "spine_03.x", "neck.x"]


def scene():
    bpy.ops.wm.read_homefile(use_factory_startup=True)
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj)
    data = bpy.data.armatures.new("RunnerRig")
    rig = bpy.data.objects.new("RunnerRig", data)
    bpy.context.scene.collection.objects.link(rig)
    bpy.context.view_layer.objects.active = rig
    bpy.ops.object.mode_set(mode='EDIT')
    for i, name in enumerate(BONES):
        eb = data.edit_bones.new(name)
        eb.head, eb.tail = (0, 0, 0.2 * i), (0, 0, 0.2 * (i + 1))
        if i:
            eb.parent = data.edit_bones[BONES[i - 1]]
    bpy.ops.object.mode_set(mode='OBJECT')
    bpy.ops.mesh.primitive_cube_add(size=0.4, location=(0, 0, 0.5))
    mesh = bpy.context.object
    mesh.name = "Runner"
    groups = [mesh.vertex_groups.new(name=n) for n in BONES]
    for v in mesh.data.vertices:
        for g in groups if v.index % 2 == 0 else groups[:2]:   # five weights on half the vertices
            g.add([v.index], 0.2, 'REPLACE')
    mod = mesh.modifiers.new("Armature", 'ARMATURE')
    mod.object = rig
    SEEN.clear()
    SEEN_GLTF.clear()
    SEEN_UE.clear()
    SETS.clear()
    FBX_OPTS.clear()
    return rig, mesh


def export(**extra):
    return B._export({"op": "export", "armature": "RunnerRig", **extra}, B._probe())


def read(path):
    with open(path, "rb") as handle:
        return handle.read()


def failing(out):
    return [g for g in out.get("gates", []) if not g["pass"]] or out.get("reason")


PINNED = pin_fbx_clock()


def case_rows():
    assert list(B._ENGINE_EXPORT) == ["unity", "godot", "unreal"], list(B._ENGINE_EXPORT)
    unity, godot, unreal = (B._ENGINE_EXPORT[e] for e in ("unity", "godot", "unreal"))
    assert unreal["scene"] is B._UNREAL_SCENE and unreal["scene"] == UNREAL_SCENE, unreal["scene"]
    assert list(unreal["scene"]) == list(UNREAL_SCENE), list(unreal["scene"])
    assert (unreal["operator"], unreal["units"], unreal["file"], unreal["skeleton"], unreal["strip_fbx_paths"]) == (
        "arp.arp_export_fbx_panel", ("arp_units_x100", True), ("fbx", ".fbx"), ".unreal.skeleton.json", True), unreal
    assert not unreal.get("names_out") and not unreal.get("strip_paths"), unreal
    assert not godot.get("strip_fbx_paths") and not unity.get("strip_fbx_paths"), (unity, godot)
    assert len({row["skeleton"] for row in B._ENGINE_EXPORT.values()}) == 3, "two rows share a skeleton suffix"
    assert unity["scene"] is B._EXPORT_SCENE, "the unity row is not _EXPORT_SCENE itself"
    assert (unity["operator"], unity["units"], unity["file"], unity["skeleton"]) == (
        "arp.arp_export_fbx_panel", ("arp_units_x100", True), ("fbx", ".fbx"), ".skeleton.json"), unity
    assert not unity.get("names_out") and not unity.get("strip_paths"), unity
    assert godot["scene"] == {"arp_engine_type": "GODOT", "arp_export_rig_type": "HUMANOID",
                              "arp_ge_master_traj": True, "arp_rename_for_godot": False, **LIBRARY}, godot["scene"]
    order = list(godot["scene"])
    assert order.index("arp_bake_type") < order.index("arp_frame_range_type"), order
    assert (godot["operator"], godot["units"], godot["file"], godot["skeleton"], godot["names_out"],
            godot["strip_paths"]) == (
        "arp.arp_export_gltf_panel", ("arp_ge_gltf_unitsx100", False), ("glb", ".glb"), ".glb.skeleton.json",
        "--godot-out", True), godot
    assert all(row["operator"] in B.OPERATORS for row in B._ENGINE_EXPORT.values()), B.OPERATORS


def case_default_is_unity():
    scene()
    out = export(fbx=os.path.join(TMP, "default.fbx"))
    assert out["pass"], failing(out)
    assert SEEN == [UNITY] and not SEEN_GLTF, (SEEN, SEEN_GLTF)
    assert list(out["export"]["scene_settings"]) == [*B._EXPORT_SCENE, "arp_units_x100"], out["export"]
    assert list(out["export"]) == ["fbx", "bytes", "scene_settings"], list(out["export"])
    assert "engine" not in out["record"]["params"], out["record"]["params"]
    assert "--godot-out" not in out["next"], out["next"]
    assert not GODOT_ONLY & set(SETS), SETS
    assert {k: getattr(bpy.context.scene, k) for k in GODOT_ONLY} == {k: DEFAULTS[k] for k in GODOT_ONLY}
    assert not UNREAL_ONLY & set(SETS), SETS
    assert {k: getattr(bpy.context.scene, k) for k in UNREAL_ONLY} == {k: DEFAULTS[k] for k in UNREAL_ONLY}


def case_explicit_unity_is_the_default_plus_engine():
    fbx = os.path.join(TMP, "runner.fbx")
    runs = {}
    for label, extra in (("absent", {}), ("unity", {"engine": "unity"})):
        scene()
        out = export(fbx=fbx, **extra)
        assert out["pass"], (label, failing(out))
        runs[label] = (out, list(SEEN), list(SETS), read(fbx), read(out["skeleton"]))
    (d, d_seen, d_sets, d_fbx, d_skel), (u, u_seen, u_sets, u_fbx, u_skel) = runs["absent"], runs["unity"]
    assert d_seen == u_seen == [UNITY], (d_seen, u_seen)
    want = [*B._EXPORT_SCENE, "arp_units_x100", "export"]
    assert d_sets == u_sets and d_sets[:len(want)] == want, (d_sets, u_sets)
    assert u["export"].pop("engine") == "unity" and u["record"]["params"].pop("engine") == "unity"
    assert json.dumps(d) == json.dumps(u), "the results differ beyond export.engine and the param"
    assert d_skel == u_skel, "the skeleton files differ"
    if PINNED:
        assert d_fbx == u_fbx, "the FBX files differ with the exporter's clock pinned"
        return "FBX bytes equal, clock pinned"
    assert len(d_fbx) == len(u_fbx), (len(d_fbx), len(u_fbx))
    return "FBX sizes equal; the exporter's clock could not be pinned"


def case_godot_exports_a_glb():
    _, mesh = scene()
    glb = os.path.join(TMP, "runner.glb")
    out = export(engine="godot", glb=glb)
    assert out["pass"], failing(out)
    assert not SEEN, f"the FBX exporter ran: {SEEN}"
    assert SEEN_GLTF == [{"arp_engine_type": "GODOT", "arp_export_rig_type": "HUMANOID", "arp_ge_master_traj": True,
                          "arp_units_x100": DEFAULTS["arp_units_x100"], "arp_rename_for_godot": False,
                          "arp_ge_gltf_unitsx100": False, **LIBRARY}], SEEN_GLTF
    want = [*B._GODOT_SCENE, "arp_ge_gltf_unitsx100"]
    assert SETS[:len(want) + 1] == [*want, "export_gltf"], SETS
    assert {k: getattr(bpy.context.scene, k) for k in DEFAULTS} == DEFAULTS, "a scene setting was not put back"
    assert list(out["export"]) == ["glb", "bytes", "scene_settings", "extras_removed", "clips", "engine"], \
        list(out["export"])
    assert out["export"]["glb"] == glb and out["export"]["engine"] == "godot", out["export"]
    assert list(out["export"]["scene_settings"]) == want, out["export"]["scene_settings"]
    assert out["export"]["extras_removed"] == ["arp_ge_fp"] and out["export"]["clips"] == {}, out["export"]
    assert bpy.context.scene.arp_ge_fp == glb, "the stand-in did not store the export path"
    length, size, doc, _ = glb_parts(glb)
    assert out["export"]["bytes"] == length and size % 4 == 0, (out["export"]["bytes"], length, size)
    extras = doc["scenes"][0].get("extras") or {}
    assert "arp_ge_fp" not in extras and extras.get("arp_engine_type") == "GODOT", sorted(extras)
    for text in (TMP, os.path.realpath(TMP), os.path.expanduser("~")):
        assert text.encode() not in read(glb), f"{text} is still in the GLB"
    skel = json.loads(read(out["skeleton"]))
    assert out["skeleton"] == os.path.join(TMP, "runner.glb.skeleton.json"), out["skeleton"]
    assert skel["source"] == "auto-rig-pro export (glTF re-import)", skel["source"]
    assert sorted(b["name"] for b in skel["bones"]) == sorted(BONES), [b["name"] for b in skel["bones"]]
    spine = next(b for b in skel["bones"] if b["name"] == "spine_01.x")
    assert abs(spine["head"][2] - 0.2) < 1e-4, f"glTF read back at another scale or up axis: {spine['head']}"
    assert next(g for g in out["gates"] if g["name"] == "arp.export_max_influences")["value"] <= 4, out["gates"]
    assert max(len(v.groups) for v in mesh.data.vertices) == 4, "the weights were not limited to 4"
    assert out["next"].endswith(f"--godot-out {os.path.join(TMP, 'runner')}.bone-names.json"), out["next"]
    assert out["record"]["licence"]["source"] == "auto-rig-pro", out["record"]
    scene()
    out = export(engine="godot", glb=os.path.join(TMP, "runner_x100.glb"), units_x100=True)
    assert out["pass"] and SEEN_GLTF[0]["arp_ge_gltf_unitsx100"] is True, (failing(out), SEEN_GLTF)
    return f"{out['export']['bytes']} bytes, {len(skel['bones'])} bones read back"


def case_godot_readback_adds_no_scene_property():
    scene()
    bpy.context.scene["courier_route"] = "rooftop"
    before = sorted(bpy.context.scene.keys())
    out = export(engine="godot", glb=os.path.join(TMP, "keys.glb"))
    assert out["pass"], failing(out)
    _, _, doc, _ = glb_parts(os.path.join(TMP, "keys.glb"))
    extras = doc["scenes"][0].get("extras") or {}
    assert {"courier_route", "arp_engine_type"} <= set(extras), ("the extras the read-back would copy", sorted(extras))
    assert sorted(bpy.context.scene.keys()) == before, ("the read-back added custom properties", before,
                                                        sorted(bpy.context.scene.keys()))
    assert B._gltf_import_options() == {"import_scene_extras": False}, B._gltf_import_options()


def key_action(rig, name, frames, source=None):
    """An action on the stub rig turning spine_01.x over `frames`, stamped as retarget stamps a clip."""
    rig.animation_data_create()
    action = bpy.data.actions.new(name)
    rig.animation_data.action = action
    pb = rig.pose.bones["spine_01.x"]
    pb.rotation_mode = 'XYZ'
    for frame, angle in ((0, 0.0), (frames, 0.4)):
        pb.rotation_euler = (angle, 0, 0)
        pb.keyframe_insert("rotation_euler", frame=frame)
    action["brt_clip"] = name
    action["brt_source_file"] = source or os.path.join(TMP, "clips", name + ".fbx")
    return action


def case_strip_extras():
    rig, _ = scene()
    key_action(rig, "courier_wave", 40)
    bpy.context.scene.arp_ge_fp = os.path.join(TMP, "courier_route.glb")
    bpy.context.scene.arp_export_name_string = "courier"
    bpy.ops.object.select_all(action='SELECT')
    glb = os.path.join(TMP, "strip.glb")
    gltf_with_extras(glb)
    raw = read(glb)
    length, size, doc, rest = glb_parts(glb)
    assert TMP.encode() in raw and "arp_ge_fp" in doc["scenes"][0]["extras"], "the fixture holds no scene path"
    assert doc["animations"][0]["extras"]["brt_source_file"].startswith(TMP), doc["animations"][0].get("extras")
    paths = B._path_settings(bpy.context.scene)
    assert "arp_ge_fp" in paths and "arp_export_name_string" not in paths, paths
    assert B._PATH_EXTRAS == {"animations": ("brt_source_file",)}, B._PATH_EXTRAS
    removed = B.strip_extras(glb, {"scenes": paths, **B._PATH_EXTRAS})
    assert removed == ["arp_ge_fp", "brt_source_file"], removed
    length2, size2, doc2, rest2 = glb_parts(glb)
    assert TMP.encode() not in read(glb) and size2 % 4 == 0 and length2 == 20 + size2 + len(rest2), (length2, size2)
    assert rest2 == rest, "the binary chunk changed"
    assert doc2["scenes"][0]["extras"] == {k: v for k, v in doc["scenes"][0]["extras"].items() if k != "arp_ge_fp"}
    assert doc2["animations"][0]["extras"] == {"brt_clip": "courier_wave"}, doc2["animations"][0]["extras"]
    for kind in set(doc) - {"scenes", "animations"}:
        assert doc2[kind] == doc[kind], f"{kind} changed"
    assert not os.path.exists(glb + ".tmp"), "the temporary file was left"
    stripped, stamp = read(glb), os.stat(glb).st_mtime_ns
    assert B.strip_extras(glb, {"scenes": {"arp_ge_fp", "not_there"}, **B._PATH_EXTRAS}) == []
    assert read(glb) == stripped and os.stat(glb).st_mtime_ns == stamp, "a file with nothing to remove was written again"
    clips = B.glb_clips(glb)
    assert list(clips) == ["courier_wave"] and abs(clips["courier_wave"] - 40 / bpy.context.scene.render.fps) < 1e-3 \
        and isinstance(clips["courier_wave"], float), clips
    only = os.path.join(TMP, "only_path.glb")
    data = json.dumps({"asset": {"version": "2.0"}, "scenes": [{"extras": {"arp_ge_fp": TMP}}]}).encode()
    data += b" " * (-len(data) % 4)
    with open(only, "wb") as handle:
        handle.write(struct.pack("<4sII", b"glTF", 2, 20 + len(data)) + struct.pack("<I4s", len(data), b"JSON") + data)
    assert B.strip_extras(only, {"scenes": ["arp_ge_fp"]}) == ["arp_ge_fp"]
    assert glb_parts(only)[2] == {"asset": {"version": "2.0"}, "scenes": [{}]}, glb_parts(only)[2]
    assert B.glb_clips(only) == {}, B.glb_clips(only)
    bad = os.path.join(TMP, "not_a.glb")
    for content in (b"FBX binary", raw[:20], raw[:12] + struct.pack("<I4s", 8, b"BIN\x00") + raw[20:]):
        with open(bad, "wb") as handle:
            handle.write(content)
        for call in (lambda: B.strip_extras(bad, {"scenes": ["arp_ge_fp"]}), lambda: B.glb_clips(bad)):
            try:
                call()
            except ValueError:
                continue
            raise AssertionError(f"no ValueError for {content[:24]!r}")
    return f"{size} -> {size2} JSON bytes"


def case_godot_lists_clips_without_source_paths():
    rig, _ = scene()
    fps = bpy.context.scene.render.fps / bpy.context.scene.render.fps_base
    key_action(rig, "courier_idle", 24)
    key_action(rig, "courier_wave", 40, source="/Users/courier/clips/courier_wave.fbx")
    glb = os.path.join(TMP, "clips.glb")
    out = export(engine="godot", glb=glb)
    assert out["pass"], failing(out)
    clips = out["export"]["clips"]
    assert sorted(clips) == ["courier_idle", "courier_wave"] and abs(clips["courier_idle"] - 24 / fps) < 1e-3 \
        and abs(clips["courier_wave"] - 40 / fps) < 1e-3, clips
    assert out["export"]["extras_removed"] == ["arp_ge_fp", "brt_source_file"], out["export"]["extras_removed"]
    _, _, doc, _ = glb_parts(glb)
    assert {a["name"]: a.get("extras") for a in doc["animations"]} == {
        "courier_idle": {"brt_clip": "courier_idle"}, "courier_wave": {"brt_clip": "courier_wave"}}, doc["animations"]
    for text in (TMP, "/Users/courier"):
        assert text.encode() not in read(glb), f"{text} is still in the GLB"
    return f"{len(out['export']['clips'])} clips"


def case_one_stem_two_skeletons():
    scene()
    unity = export(fbx=os.path.join(TMP, "stem.fbx"))
    fbx_skel = read(unity["skeleton"])
    godot = export(engine="godot", glb=os.path.join(TMP, "stem.glb"))
    assert unity["pass"] and godot["pass"], (failing(unity), failing(godot))
    assert unity["skeleton"] == os.path.join(TMP, "stem.skeleton.json"), unity["skeleton"]
    assert godot["skeleton"] == os.path.join(TMP, "stem.glb.skeleton.json"), godot["skeleton"]
    assert read(unity["skeleton"]) == fbx_skel, "the GLB's read-back overwrote the FBX's skeleton file"
    assert json.loads(read(godot["skeleton"]))["source"].endswith("(glTF re-import)")


def case_godot_needs_glb():
    _, mesh = scene()
    out = export(engine="godot", fbx=os.path.join(TMP, "godot.fbx"))
    assert out.get("reason") == "export_path_missing" and "`glb`" in out["message"], (out.get("reason"),
                                                                                     out.get("message"))
    assert not SEEN and not SEEN_GLTF and not SETS, (SEEN, SEEN_GLTF, SETS)
    assert max(len(v.groups) for v in mesh.data.vertices) == 5, "the weights were limited before the refusal"


def case_unknown_engine_refuses():
    for engine in ("Unreal", "unreal5", "Unity", "Godot", None, ["unity"]):
        _, mesh = scene()
        fbx = os.path.join(TMP, f"refused_{engine!s}.fbx")
        out = export(fbx=fbx, glb=fbx[:-4] + ".glb", engine=engine)
        assert not out["pass"] and out.get("reason") == "engine_unknown", (engine, out.get("reason"))
        assert all(e in out["message"] for e in ("unity", "godot", "unreal")), out["message"]
        assert not os.path.exists(fbx) and not os.path.exists(fbx[:-4] + ".glb"), engine
        assert not SEEN and not SEEN_GLTF and not SETS, (engine, SEEN, SEEN_GLTF, SETS)
        most = max(len(v.groups) for v in mesh.data.vertices)
        assert most == 5, f"{engine!r}: the weights were limited before the refusal ({most})"


def case_missing_exporter_refuses_first():
    for cls, engine, other in ((ARP_OT_arp_export_fbx_panel, "unity", "godot"),
                               (ARP_OT_arp_export_fbx_panel, "unreal", "godot"),
                               (ARP_OT_arp_export_gltf_panel, "godot", "unity")):
        scene()
        bpy.utils.unregister_class(cls)
        try:
            info = B._probe()
            assert info["operators"][cls.bl_idname] is False, info["operators"]
            for params in ({"fbx": os.path.join(TMP, "x.fbx"), "glb": os.path.join(TMP, "x.glb"), "engine": engine},
                           {"armature": "Nope", "engine": engine}):
                if engine == "unity":
                    params.pop("engine")       # the default is the FBX exporter's engine
                out = B._export({"op": "export", "armature": "RunnerRig", **params}, info)
                assert out.get("reason") == "operator_missing", (engine, params, out.get("reason"))
                assert f"['{cls.bl_idname}']" in out["message"], out["message"]
            file_key = B._ENGINE_EXPORT[other]["file"]
            out = B._export({"op": "export", "armature": "RunnerRig", "engine": other,
                             file_key[0]: os.path.join(TMP, "other" + file_key[1])}, info)
            assert out["pass"], (other, failing(out))
        finally:
            bpy.utils.register_class(cls)


def case_godot_setting_missing():
    for name in ("arp_rename_for_godot", "arp_bake_only_active"):
        scene()
        delattr(bpy.types.Scene, name)
        try:
            out = export(engine="godot", glb=os.path.join(TMP, "nosetting.glb"))
            assert out.get("reason") == "export_setting_missing" and name in out["message"], (
                out.get("reason"), out.get("message"))
            assert not SEEN_GLTF and not os.path.exists(os.path.join(TMP, "nosetting.glb")), SEEN_GLTF
            out = export(fbx=os.path.join(TMP, "still.fbx"))
            assert out["pass"], ("unity needs no Godot setting", name, failing(out))
        finally:
            register_props((name,))


def case_pipeline_engine():
    assert B._OPS["pipeline"][1] + B._engine_operator({}) == OLD_PIPELINE_OPS, B._OPS["pipeline"]
    assert B._OPS["pipeline"][1] + B._engine_operator({"engine": "unity"}) == OLD_PIPELINE_OPS
    assert B._engine_operator({"engine": "godot"}) == ("arp.arp_export_gltf_panel",)
    assert B._engine_operator({"engine": "unreal"}) == ("arp.arp_export_fbx_panel",)
    assert B._engine_operator({"engine": "cryengine"}) == () == B._engine_operator({"engine": ["unity"]})
    scene()       # the cube is bound already: each refusal below comes before already_bound
    refs ={name: {"head": [0.0, 0.0, 0.1 * i], "tail": [0.0, 0.0, 0.1 * i + 0.05]}
            for i, name in enumerate(B._REQUIRED_REFS)}
    before = {kind: len(getattr(bpy.data, kind)) for kind in ("objects", "armatures", "meshes", "actions")}
    info = B._probe()
    base = {"op": "pipeline", "mesh": "Runner", "markers": {"arp_refs": refs}}
    out = B._pipeline({**base, "engine": "cryengine", "fbx": os.path.join(TMP, "p.fbx"),
                       "glb": os.path.join(TMP, "p.glb")}, info, B.C.Tracker())
    assert out.get("reason") == "engine_unknown", out.get("reason")
    out = B._pipeline({**base, "engine": "cryengine", "mesh": "Nope"}, info, B.C.Tracker())
    assert out.get("reason") == "engine_unknown", ("engine first, before the mesh", out.get("reason"))
    out = B._pipeline({**base, "engine": "unreal", "glb": os.path.join(TMP, "p.glb")}, info, B.C.Tracker())
    assert out.get("reason") == "export_path_missing" and out["message"] == \
        "`fbx` names the FBX file the export writes", (out.get("reason"), out.get("message"))
    out = B._pipeline({**base, "engine": "godot", "fbx": os.path.join(TMP, "p.fbx")}, info, B.C.Tracker())
    assert out.get("reason") == "export_path_missing" and "`glb`" in out["message"], (out.get("reason"),
                                                                                     out.get("message"))
    out = B._pipeline({**base, "fbx": os.path.join(TMP, "p.glb")}, info, B.C.Tracker())
    assert out.get("reason") == "export_path_missing" and out["message"] == \
        "`fbx` names the FBX file the export writes", out.get("message")
    after = {kind: len(getattr(bpy.data, kind)) for kind in before}
    assert before == after and not SEEN and not SEEN_GLTF and not SETS, (before, after, SETS)


def case_unreal_exports_an_fbx():
    _, mesh = scene()
    os.makedirs(os.path.join(TMP, "unreal"), exist_ok=True)
    fbx = os.path.join(TMP, "unreal", "runner.fbx")
    out = export(engine="unreal", fbx=fbx)
    assert out["pass"], failing(out)
    assert not SEEN_GLTF and SEEN_UE == [dict(UNREAL_SCENE, arp_units_x100=True)], (SEEN_GLTF, SEEN_UE)
    want = [*UNREAL_SCENE, "arp_units_x100"]
    assert SETS[:len(want) + 1] == [*want, "export"], SETS
    assert {k: getattr(bpy.context.scene, k) for k in DEFAULTS} == DEFAULTS, "a scene setting was not put back"
    assert list(out["export"]) == ["fbx", "bytes", "scene_settings", "paths_removed", "clips", "engine"], \
        list(out["export"])
    assert out["export"]["fbx"] == fbx and out["export"]["engine"] == "unreal", out["export"]
    assert list(out["export"]["scene_settings"]) == want, out["export"]["scene_settings"]
    assert out["export"]["clips"] == B.fbx_takes(fbx) and out["export"]["bytes"] == len(read(fbx)), out["export"]
    for text in (TMP, os.path.realpath(TMP)):
        assert text.encode() not in read(fbx), f"{text} is still in the FBX"
    skel = json.loads(read(out["skeleton"]))
    assert out["skeleton"] == os.path.join(TMP, "unreal", "runner.unreal.skeleton.json"), out["skeleton"]
    assert skel["source"] == "auto-rig-pro export (FBX re-import)", skel["source"]
    assert sorted(b["name"] for b in skel["bones"]) == sorted(BONES), [b["name"] for b in skel["bones"]]
    spine = next(b for b in skel["bones"] if b["name"] == "spine_01.x")
    assert abs(spine["head"][2] - 0.2) < 1e-4, f"read back at another scale or up axis: {spine['head']}"
    assert next(g for g in out["gates"] if g["name"] == "arp.export_max_influences")["value"] <= 4, out["gates"]
    assert max(len(v.groups) for v in mesh.data.vertices) == 4, "the weights were not limited to 4"
    assert out["next"].endswith("--require contract --min-fingers 30") and "--godot-out" not in out["next"] \
        and "--unreal-out" not in out["next"], out["next"]
    assert out["record"]["licence"]["source"] == "auto-rig-pro", out["record"]
    scene()
    out = export(engine="unreal", fbx=os.path.join(TMP, "unreal", "runner_m.fbx"), units_x100=False)
    assert out["pass"] and SEEN_UE[0]["arp_units_x100"] is False, (failing(out), SEEN_UE)
    return f"{out['export']['bytes']} bytes, {len(skel['bones'])} bones read back"


def textured(mesh, folder):
    """A material on `mesh` whose base colour is an image saved at folder/parcel_albedo.png."""
    os.makedirs(folder, exist_ok=True)
    img = bpy.data.images.new("parcel_albedo", 4, 4)
    img.filepath_raw = os.path.join(folder, "parcel_albedo.png")
    img.file_format = 'PNG'
    img.save()
    mat = bpy.data.materials.new("CourierSuit")
    mat.use_nodes = True
    tree = mat.node_tree
    bsdf = next((n for n in tree.nodes if n.type == 'BSDF_PRINCIPLED'), None) or tree.nodes.new("ShaderNodeBsdfPrincipled")
    node = tree.nodes.new("ShaderNodeTexImage")
    node.image = img
    tree.links.new(node.outputs["Color"], bsdf.inputs["Base Color"])
    mesh.data.materials.append(mat)


def case_unreal_overwrites_machine_paths():
    rig, mesh = scene()
    key_action(rig, "courier_wave", 40)
    textured(mesh, os.path.join(TMP, "tex"))
    bpy.ops.wm.save_as_mainfile(filepath=os.path.join(TMP, "courier_route.blend"))
    FBX_OPTS.update(path_mode='COPY', embed_textures=True)
    os.makedirs(os.path.join(TMP, "unreal"), exist_ok=True)
    fbx = os.path.join(TMP, "unreal", "paths.fbx")
    original = B.strip_fbx_paths

    def keep_copy(path):
        shutil.copyfile(path, path + ".before")
        return original(path)
    B.strip_fbx_paths = keep_copy
    try:
        out = export(engine="unreal", fbx=fbx)
    finally:
        B.strip_fbx_paths = original
    assert out["pass"], failing(out)
    before, after = read(fbx + ".before"), read(fbx)
    assert TMP.encode() in before, "the fixture holds no machine path"
    for text in (TMP, os.path.realpath(TMP), os.path.expanduser("~")):
        assert text.encode() not in after, f"{text} is still in the FBX"
    removed = out["export"]["paths_removed"]
    assert {"SceneInfo.Original|ApplicationNativeFile", "Texture.FileName", "Video.Filename"} <= set(removed), removed
    assert len(before) == len(after) == out["export"]["bytes"], (len(before), len(after))
    spans = [(o, o + len(raw)) for label, o, raw in B._fbx_strings(B._fbx_nodes(before)) if label in removed]
    moved = [i for i in range(len(after)) if before[i] != after[i]]
    assert moved and all(any(a <= i < b for a, b in spans) for i in moved), "a byte outside the paths changed"
    assert out["skeleton"] and json.loads(read(out["skeleton"]))["bones"], "the rewritten file was not read back"
    os.remove(fbx + ".before")
    unity = export(fbx=os.path.join(TMP, "paths_unity.fbx"))
    assert unity["pass"] and list(unity["export"]) == ["fbx", "bytes", "scene_settings"], list(unity["export"])
    return f"{len(moved)} bytes rewritten in {len(removed)} fields"


def case_unreal_lists_takes():
    rig, _ = scene()
    fps = bpy.context.scene.render.fps / bpy.context.scene.render.fps_base
    key_action(rig, "courier_idle", 24)
    key_action(rig, "courier_wave", 40)
    out = export(engine="unreal", fbx=os.path.join(TMP, "unreal", "takes.fbx"))
    assert out["pass"], failing(out)
    clips = {name.rpartition("|")[2]: seconds for name, seconds in out["export"]["clips"].items()}
    assert sorted(clips) == ["courier_idle", "courier_wave"] and abs(clips["courier_idle"] - 24 / fps) <= 0.5 / fps \
        and abs(clips["courier_wave"] - 40 / fps) <= 0.5 / fps, out["export"]["clips"]
    assert (TMP + os.sep + "clips").encode() not in read(os.path.join(TMP, "unreal", "takes.fbx"))
    return f"{len(clips)} takes"


def case_one_stem_three_skeletons():
    scene()
    unity = export(fbx=os.path.join(TMP, "stem3.fbx"))
    godot = export(engine="godot", glb=os.path.join(TMP, "stem3.glb"))
    kept = {path: read(path) for path in (unity["skeleton"], godot["skeleton"])}
    unreal = export(engine="unreal", fbx=os.path.join(TMP, "stem3.fbx"))
    assert unity["pass"] and godot["pass"] and unreal["pass"], (failing(unity), failing(godot), failing(unreal))
    assert [unity["skeleton"], godot["skeleton"], unreal["skeleton"]] == [
        os.path.join(TMP, name) for name in ("stem3.skeleton.json", "stem3.glb.skeleton.json",
                                             "stem3.unreal.skeleton.json")], unreal["skeleton"]
    assert all(read(path) == data for path, data in kept.items()), "the Unreal read-back overwrote another's skeleton"


def case_unreal_setting_missing():
    for name in ("arp_rename_for_ue", "arp_export_act_name"):
        scene()
        delattr(bpy.types.Scene, name)
        try:
            path = os.path.join(TMP, "unreal", "nosetting.fbx")
            out = export(engine="unreal", fbx=path)
            assert out.get("reason") == "export_setting_missing" and name in out["message"], (
                out.get("reason"), out.get("message"))
            assert not SEEN_UE and not os.path.exists(path), SEEN_UE
            out = export(fbx=os.path.join(TMP, "still.fbx"))
            assert out["pass"], ("unity needs no Unreal setting", name, failing(out))
            out = export(engine="godot", glb=os.path.join(TMP, "still.glb"))
            assert out["pass"], ("godot needs no Unreal setting", name, failing(out))
        finally:
            register_props((name,))


def fbx_file(nodes, version=7400) -> bytes:
    """A binary FBX of `nodes`, each (name, props, kids): a str prop is written as S, bytes as R, an int as
    L, a list of floats as a d array; then the closing record and a tail standing for the footer."""
    head = "<QQQB" if version >= 7500 else "<IIIB"
    end_fmt = "<Q" if version >= 7500 else "<I"
    null = bytes(struct.calcsize(head))
    out = bytearray(b"Kaydara FBX Binary  \x00\x1a\x00" + struct.pack("<I", version))

    def prop(p):
        if isinstance(p, str):
            raw = p.encode("utf-8")
            return b"S" + struct.pack("<I", len(raw)) + raw
        if isinstance(p, bytes):
            return b"R" + struct.pack("<I", len(p)) + p
        if isinstance(p, list):
            raw = struct.pack(f"<{len(p)}d", *p)
            return b"d" + struct.pack("<III", len(p), 0, len(raw)) + raw
        return b"L" + struct.pack("<q", p)

    def node(name, props, kids=()):
        start = len(out)
        body = b"".join(prop(p) for p in props)
        out.extend(struct.pack(head, 0, len(props), len(body), len(name)) + name.encode("ascii") + body)
        for kid in kids:
            node(*kid)
        if kids:
            out.extend(null)
        struct.pack_into(end_fmt, out, start, len(out))
    for n in nodes:
        node(*n)
    return bytes(out + null + b"courier-route-tail" + bytes(14))


def case_fbx_path_rewrite():
    folder = os.path.join(TMP, "handmade")
    os.makedirs(folder, exist_ok=True)
    blend, under = "/Users/courier/route/rooftops.blend", folder + "/route.fbm/parcel_albedo.png"
    win, bare, wide = "C:\\Users\\courier\\route\\parcel.png", "C:\\parcel.png", "/Users/courier/路線/parcel.png"
    nodes = [("FBXHeaderExtension", [], [("SceneInfo", ["GlobalInfo\x00\x01SceneInfo", "UserData"], [
                 ("Properties70", [], [("P", ["DocumentUrl", "KString", "Url", "", "/foobar.fbx"]),
                                       ("P", ["Original|ApplicationNativeFile", "KString", "", "", blend])])])]),
             ("Objects", [], [
                 ("Texture", [7, "parcel\x00\x01Texture", ""], [("FileName", [under]),
                                                                ("RelativeFilename", ["route.fbm/parcel_albedo.png"])]),
                 ("Video", [8, "parcel\x00\x01Video", "Clip"], [
                     ("Filename", [win]), ("RelativeFilename", [bare]), ("Content", [b"\x89PNG courier"]),
                     ("Properties70", [], [("P", ["Path", "KString", "Url", "", wide])])]),
                 ("Geometry", [9, "parcel\x00\x01Geometry", "Mesh"], [("Vertices", [[0.0, 1.0, 2.0]])])]),
             ("Takes", [], [("Current", [""]),
                            ("Take", ["courier_idle"], [("LocalTime", [0, KTIME]), ("ReferenceTime", [0, KTIME])]),
                            ("Take", ["courier_wave"], [("ReferenceTime", [KTIME, 3 * KTIME])])])]
    want = ["SceneInfo.Original|ApplicationNativeFile", "Texture.FileName", "Video.Filename", "Video.Path"]
    for version in (7400, 7500):
        path = os.path.join(folder, f"route_{version}.fbx")
        data = fbx_file(nodes, version)
        with open(path, "wb") as handle:
            handle.write(data)
        assert B.fbx_takes(path) == {"courier_idle": 1.0, "courier_wave": 2.0}, (version, B.fbx_takes(path))
        assert B.strip_fbx_paths(path) == want, (version, "the fields changed")
        after = read(path)
        assert len(after) == len(data) and after.endswith(b"courier-route-tail" + bytes(14)), version
        values = {label: raw.decode("utf-8") for label, _, raw in B._fbx_strings(B._fbx_nodes(after))}
        news = {label: values[label] for label in want}
        assert os.path.normpath(news["SceneInfo.Original|ApplicationNativeFile"]) == "rooftops.blend", news
        assert os.path.normpath(news["Texture.FileName"]) == os.path.join("route.fbm", "parcel_albedo.png"), news
        assert "/" not in news["Video.Filename"] and news["Video.Filename"].startswith(".\\") \
            and news["Video.Filename"].replace("\\", "/").split("/")[-1] == "parcel.png", news
        assert os.path.normpath(news["Video.Path"]) == "parcel.png", news
        assert all(len(news[k].encode()) == len(v.encode()) for k, v in
                   zip(want, (blend, under, win, wide))), "a field changed its length"
        assert values["SceneInfo.DocumentUrl"] == "/foobar.fbx" and values["Video.RelativeFilename"] == bare \
            and values["Texture.RelativeFilename"] == "route.fbm/parcel_albedo.png", values
        for text in ("/Users/courier", "C:\\Users", folder):
            assert text.encode() not in after, (version, text)
        stamp = os.stat(path).st_mtime_ns
        assert B.strip_fbx_paths(path) == [] and read(path) == after and os.stat(path).st_mtime_ns == stamp, \
            "a file with nothing to change was written again"
        assert not os.path.exists(path + ".tmp"), "the temporary file was left"
    assert B._relative_twin("/abc/x.png", ()) == "././/x.png" and B._relative_twin("/ab/x.png", ()) == "././x.png"
    assert all(B._relative_twin(v, ()) is None for v in ("/foobar.fbx", "route/x.png", "C:\\x.png", "", "/")), "kept"
    bad = os.path.join(folder, "not_binary.fbx")
    short = fbx_file(nodes)
    clipped = bytearray(short)
    struct.pack_into("<I", clipped, 27, 31)          # the first record ends inside its own header
    for content in (b"; FBX 7.4.0 project file\n", short[:60], bytes(clipped)):
        with open(bad, "wb") as handle:
            handle.write(content)
        for call in (lambda: B.strip_fbx_paths(bad), lambda: B.fbx_takes(bad)):
            try:
                call()
            except ValueError:
                continue
            raise AssertionError(f"no ValueError for {content[:24]!r}")
    return "7400 and 7500"


register()
for name, fn in (("rows_unity_godot_unreal", case_rows),
                 ("default_export_is_unity", case_default_is_unity),
                 ("explicit_unity_is_the_default_plus_engine", case_explicit_unity_is_the_default_plus_engine),
                 ("godot_exports_a_glb", case_godot_exports_a_glb),
                 ("godot_readback_adds_no_scene_property", case_godot_readback_adds_no_scene_property),
                 ("strip_extras", case_strip_extras),
                 ("godot_lists_clips_without_source_paths", case_godot_lists_clips_without_source_paths),
                 ("one_stem_two_skeletons", case_one_stem_two_skeletons),
                 ("godot_needs_glb", case_godot_needs_glb),
                 ("unknown_engine_refuses", case_unknown_engine_refuses),
                 ("missing_exporter_refuses_first", case_missing_exporter_refuses_first),
                 ("godot_setting_missing", case_godot_setting_missing),
                 ("pipeline_engine", case_pipeline_engine),
                 ("unreal_exports_an_fbx", case_unreal_exports_an_fbx),
                 ("unreal_overwrites_machine_paths", case_unreal_overwrites_machine_paths),
                 ("unreal_lists_takes", case_unreal_lists_takes),
                 ("one_stem_three_skeletons", case_one_stem_three_skeletons),
                 ("unreal_setting_missing", case_unreal_setting_missing),
                 ("fbx_path_rewrite", case_fbx_path_rewrite)):
    check(name, fn)

print(f"{sum(RESULTS)}/{len(RESULTS)} passed", flush=True)
sys.exit(0 if all(RESULTS) else 1)
