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
it; an engine with no row (unreal, a wrong case, None, a list) refuses engine_unknown before
anything is written, set or limited; with the FBX exporter unregistered a unity export refuses
operator_missing ahead of a missing armature, and with the glTF one unregistered a godot export
does, while the other engine still exports; a scene setting the godot row needs and the add-on lacks
refuses export_setting_missing; op pipeline needs the default engine's FBX exporter as before,
refuses an unknown engine first, changing nothing, and asks godot for its `glb`.
"""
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
            "arp_ge_gltf_format": "GLTF_SEPARATE"}
GODOT_ONLY = (set(LIBRARY) | {"arp_rename_for_godot", "arp_ge_gltf_unitsx100"}) - set(SETTINGS)
OLD_PIPELINE_OPS = ("arp.append_arp", "arp.show_limb_params", "arp.match_to_rig", "arp.bind_to_rig",
                    "arp.arp_export_fbx_panel")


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
        SETS.append("export")
        bpy.ops.export_scene.fbx(filepath=self.filepath, use_selection=True, add_leaf_bones=False,
                                 object_types={'ARMATURE', 'MESH'})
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
    SETS.clear()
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
    assert list(B._ENGINE_EXPORT) == ["unity", "godot"], list(B._ENGINE_EXPORT)
    unity, godot = B._ENGINE_EXPORT["unity"], B._ENGINE_EXPORT["godot"]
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
    for engine in ("unreal", "Unity", "Godot", None, ["unity"]):
        _, mesh = scene()
        fbx = os.path.join(TMP, f"refused_{engine!s}.fbx")
        out = export(fbx=fbx, glb=fbx[:-4] + ".glb", engine=engine)
        assert not out["pass"] and out.get("reason") == "engine_unknown", (engine, out.get("reason"))
        assert "unity" in out["message"] and "godot" in out["message"], out["message"]
        assert not os.path.exists(fbx) and not os.path.exists(fbx[:-4] + ".glb"), engine
        assert not SEEN and not SEEN_GLTF and not SETS, (engine, SEEN, SEEN_GLTF, SETS)
        most = max(len(v.groups) for v in mesh.data.vertices)
        assert most == 5, f"{engine!r}: the weights were limited before the refusal ({most})"


def case_missing_exporter_refuses_first():
    for cls, engine, other in ((ARP_OT_arp_export_fbx_panel, "unity", "godot"),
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
    assert B._engine_operator({"engine": "unreal"}) == () == B._engine_operator({"engine": ["unity"]})
    scene()       # the cube is bound already: each refusal below comes before already_bound
    refs ={name: {"head": [0.0, 0.0, 0.1 * i], "tail": [0.0, 0.0, 0.1 * i + 0.05]}
            for i, name in enumerate(B._REQUIRED_REFS)}
    before = {kind: len(getattr(bpy.data, kind)) for kind in ("objects", "armatures", "meshes", "actions")}
    info = B._probe()
    base = {"op": "pipeline", "mesh": "Runner", "markers": {"arp_refs": refs}}
    out = B._pipeline({**base, "engine": "unreal", "fbx": os.path.join(TMP, "p.fbx"), "glb": os.path.join(TMP, "p.glb")},
                      info, B.C.Tracker())
    assert out.get("reason") == "engine_unknown", out.get("reason")
    out = B._pipeline({**base, "engine": "unreal", "mesh": "Nope"}, info, B.C.Tracker())
    assert out.get("reason") == "engine_unknown", ("engine first, before the mesh", out.get("reason"))
    out = B._pipeline({**base, "engine": "godot", "fbx": os.path.join(TMP, "p.fbx")}, info, B.C.Tracker())
    assert out.get("reason") == "export_path_missing" and "`glb`" in out["message"], (out.get("reason"),
                                                                                     out.get("message"))
    out = B._pipeline({**base, "fbx": os.path.join(TMP, "p.glb")}, info, B.C.Tracker())
    assert out.get("reason") == "export_path_missing" and out["message"] == \
        "`fbx` names the FBX file the export writes", out.get("message")
    after = {kind: len(getattr(bpy.data, kind)) for kind in before}
    assert before == after and not SEEN and not SEEN_GLTF and not SETS, (before, after, SETS)


register()
for name, fn in (("rows_unity_then_godot", case_rows),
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
                 ("pipeline_engine", case_pipeline_engine)):
    check(name, fn)

print(f"{sum(RESULTS)}/{len(RESULTS)} passed", flush=True)
sys.exit(0 if all(RESULTS) else 1)
