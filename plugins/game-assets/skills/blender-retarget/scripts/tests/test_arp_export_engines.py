"""test_arp_export_engines.py — brt_arp's `export` op and its `engine` param, against a stub exporter, in Blender.

    Blender --background --factory-startup --python tests/test_arp_export_engines.py [-- <scratch dir>]

Needs no Auto-Rig Pro: the test registers a stand-in `arp.arp_export_fbx_panel` that records the
add-on's scene settings it saw and writes the selection with Blender's own FBX exporter, and those
scene properties, each logging the order it is set in. A small rig skins a cube. Prints `PASS <name>`
or `FAIL <name>: <why>` per case and exits 1 when any case fails. Covers: without `engine` the
export still sees Unity, humanoid, master trajectory and units x100, set in the same order, and the
result names no engine; `engine: "unity"` given gives the same settings in the same order, the same
FBX bytes (the exporter's clock pinned; sizes only when it cannot be), the same skeleton file and
the same result, plus `export.engine` (and the param in the record); an engine with no row (one
this release has not filled, None, a list) refuses engine_unknown before anything is written, set
or limited; with the exporter unregistered the export refuses operator_missing ahead of a missing
armature, as it did when the op's operator list was checked first.
"""
import datetime
import json
import os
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
SETS: list = []
SETTINGS = ("arp_engine_type", "arp_export_rig_type", "arp_ge_master_traj", "arp_units_x100")
UNITY = {"arp_engine_type": "UNITY", "arp_export_rig_type": "HUMANOID", "arp_ge_master_traj": True,
         "arp_units_x100": True}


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


def _logged(name):
    return lambda self, context: SETS.append(name)


def register():
    bpy.types.Scene.arp_engine_type = bpy.props.StringProperty(default="GODOT", update=_logged("arp_engine_type"))
    bpy.types.Scene.arp_export_rig_type = bpy.props.StringProperty(default="UNIVERSAL",
                                                                   update=_logged("arp_export_rig_type"))
    bpy.types.Scene.arp_ge_master_traj = bpy.props.BoolProperty(default=False, update=_logged("arp_ge_master_traj"))
    bpy.types.Scene.arp_units_x100 = bpy.props.BoolProperty(default=False, update=_logged("arp_units_x100"))
    bpy.utils.register_class(ARP_OT_arp_export_fbx_panel)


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


def scene():
    bpy.ops.wm.read_homefile(use_factory_startup=True)
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj)
    data = bpy.data.armatures.new("RunnerRig")
    rig = bpy.data.objects.new("RunnerRig", data)
    bpy.context.scene.collection.objects.link(rig)
    bpy.context.view_layer.objects.active = rig
    bpy.ops.object.mode_set(mode='EDIT')
    names = ["root.x", "spine_01.x", "spine_02.x", "spine_03.x", "neck.x"]
    for i, name in enumerate(names):
        eb = data.edit_bones.new(name)
        eb.head, eb.tail = (0, 0, 0.2 * i), (0, 0, 0.2 * (i + 1))
        if i:
            eb.parent = data.edit_bones[names[i - 1]]
    bpy.ops.object.mode_set(mode='OBJECT')
    bpy.ops.mesh.primitive_cube_add(size=0.4, location=(0, 0, 0.5))
    mesh = bpy.context.object
    mesh.name = "Runner"
    groups = [mesh.vertex_groups.new(name=n) for n in names]
    for v in mesh.data.vertices:
        for g in groups if v.index % 2 == 0 else groups[:2]:   # five weights on half the vertices
            g.add([v.index], 0.2, 'REPLACE')
    mod = mesh.modifiers.new("Armature", 'ARMATURE')
    mod.object = rig
    SEEN.clear()
    SETS.clear()
    return rig, mesh


def export(**extra):
    return B._export({"op": "export", "armature": "RunnerRig", **extra}, B._probe())


def read(path):
    with open(path, "rb") as handle:
        return handle.read()


PINNED = pin_fbx_clock()


def case_default_is_unity():
    assert list(B._ENGINE_EXPORT) == ["unity"], list(B._ENGINE_EXPORT)
    assert B._ENGINE_EXPORT["unity"]["scene"] is B._EXPORT_SCENE, "the unity row is not _EXPORT_SCENE itself"
    scene()
    out = export(fbx=os.path.join(TMP, "default.fbx"))
    assert out["pass"], [g for g in out["gates"] if not g["pass"]] or out.get("reason")
    assert SEEN == [UNITY], SEEN
    assert list(out["export"]["scene_settings"]) == [*B._EXPORT_SCENE, "arp_units_x100"], out["export"]
    assert list(out["export"]) == ["fbx", "bytes", "scene_settings"], list(out["export"])
    assert "engine" not in out["record"]["params"], out["record"]["params"]


def case_explicit_unity_is_the_default_plus_engine():
    fbx = os.path.join(TMP, "runner.fbx")
    runs = {}
    for label, extra in (("absent", {}), ("unity", {"engine": "unity"})):
        scene()
        out = export(fbx=fbx, **extra)
        assert out["pass"], (label, [g for g in out["gates"] if not g["pass"]] or out.get("reason"))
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


def case_unknown_engine_refuses():
    for engine in ("godot", "unreal", "Unity", None, ["unity"]):
        _, mesh = scene()
        fbx = os.path.join(TMP, f"refused_{engine!s}.fbx")
        out = export(fbx=fbx, engine=engine)
        assert not out["pass"] and out.get("reason") == "engine_unknown", (engine, out.get("reason"))
        assert "unity" in out["message"], out["message"]
        assert not os.path.exists(fbx) and not SEEN and not SETS, (engine, SEEN, SETS)
        most = max(len(v.groups) for v in mesh.data.vertices)
        assert most == 5, f"{engine!r}: the weights were limited before the refusal ({most})"


def case_missing_exporter_refuses_first():
    scene()
    bpy.utils.unregister_class(ARP_OT_arp_export_fbx_panel)
    try:
        info = B._probe()
        assert info["operators"]["arp.arp_export_fbx_panel"] is False, info["operators"]
        for params in ({"fbx": os.path.join(TMP, "x.fbx")},
                       {"fbx": os.path.join(TMP, "x.fbx"), "engine": "unity"},
                       {"armature": "Nope"}):
            out = B._export({"op": "export", "armature": "RunnerRig", **params}, info)
            assert out.get("reason") == "operator_missing", (params, out.get("reason"))
            assert "['arp.arp_export_fbx_panel']" in out["message"], out["message"]
        out = B._export({"op": "export", "armature": "RunnerRig", "engine": "godot"}, info)
        assert out.get("reason") == "engine_unknown", out.get("reason")
    finally:
        bpy.utils.register_class(ARP_OT_arp_export_fbx_panel)
    assert not SEEN


register()
for name, fn in (("default_export_is_unity", case_default_is_unity),
                 ("explicit_unity_is_the_default_plus_engine", case_explicit_unity_is_the_default_plus_engine),
                 ("unknown_engine_refuses", case_unknown_engine_refuses),
                 ("missing_exporter_refuses_first", case_missing_exporter_refuses_first)):
    check(name, fn)

print(f"{sum(RESULTS)}/{len(RESULTS)} passed", flush=True)
sys.exit(0 if all(RESULTS) else 1)
