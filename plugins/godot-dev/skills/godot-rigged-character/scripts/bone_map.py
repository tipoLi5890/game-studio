#!/usr/bin/env python3
"""bone_map.py — a bone-names/1 file (engine "godot") to the BoneMap a Godot import retargets with,
and the `.import` entry that applies it, so a rigged humanoid comes out of the import on
SkeletonProfileHumanoid's bone names.

  python3 bone_map.py tres courier.bone-names.json --out models/courier.bone_map.tres
  python3 bone_map.py import-entry models/courier.glb.import --bone-map res://models/courier.bone_map.tres \\
      --import-script res://rig/retarget_post_import.gd
  python3 bone_map.py import-entry anims/courier_clips.glb.import --importer animation_library \\
      --bone-map res://models/courier.bone_map.tres --skeleton CourierRig/Skeleton3D
  blender -b --factory-startup --python-exit-code 1 -P bone_map.py -- --selftest

tres          reads the names file, refuses one that is not bone-names/1 for godot or names a bone
              the profile does not have (exit 1), fails when a required profile bone is unmapped
              (exit 2, nothing written), else writes the BoneMap `.tres` (every profile bone, `&""`
              when unmapped). The 17 required bones: Hips, Spine, Head, and per side Shoulder,
              UpperArm, LowerArm, Hand, UpperLeg, LowerLeg, Foot.
import-entry  merges `"retarget/bone_map": Resource("<res path>")` for the skeleton node into the
              `_subresources` of a `.import` file, keeping what is already there, and with
              --import-script sets `import_script/path`. The file Godot wrote after a first import is
              the one to edit; a missing file is created with only [remap] importer and [params] (the
              way to import a clips file as an AnimationLibrary: --importer animation_library before
              its first import). --skeleton is the skeleton's node path in the imported scene; `auto`
              (the default) reads it from the model beside the `.import`: the armature node above
              the skin's root joint, then `Skeleton3D`. --skeleton-name renames the skeleton node
              (Godot's default after a retarget is GeneralSkeleton); --remove-unmapped-tracks drops the
              tracks of bones the map leaves out.

Exit: 0 done; 2 a required profile bone unmapped (a verdict); 3 harness or IO error (an unreadable
file, no Godot for the selftest); 1 usage or refused input, or a failed selftest. Standard library
only; the selftest runs inside Blender (it builds the rig with bpy) and needs Godot (--godot PATH or
$GODOT_BIN).
"""
import argparse
import json
import os
import pathlib
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import time

HERE = pathlib.Path(__file__).resolve().parent
RESOURCES = HERE.parent / 'resources'
ANSI = re.compile(r'\x1b\[[0-9;]*m')

# SkeletonProfileHumanoid: (bone, required), in profile order.
PROFILE = [
    ('Root', False), ('Hips', True), ('Spine', True), ('Chest', False), ('UpperChest', False), ('Neck', False),
    ('Head', True), ('LeftEye', False), ('RightEye', False), ('Jaw', False),
    ('LeftShoulder', True), ('LeftUpperArm', True), ('LeftLowerArm', True), ('LeftHand', True),
    ('LeftThumbMetacarpal', False), ('LeftThumbProximal', False), ('LeftThumbDistal', False),
    ('LeftIndexProximal', False), ('LeftIndexIntermediate', False), ('LeftIndexDistal', False),
    ('LeftMiddleProximal', False), ('LeftMiddleIntermediate', False), ('LeftMiddleDistal', False),
    ('LeftRingProximal', False), ('LeftRingIntermediate', False), ('LeftRingDistal', False),
    ('LeftLittleProximal', False), ('LeftLittleIntermediate', False), ('LeftLittleDistal', False),
    ('RightShoulder', True), ('RightUpperArm', True), ('RightLowerArm', True), ('RightHand', True),
    ('RightThumbMetacarpal', False), ('RightThumbProximal', False), ('RightThumbDistal', False),
    ('RightIndexProximal', False), ('RightIndexIntermediate', False), ('RightIndexDistal', False),
    ('RightMiddleProximal', False), ('RightMiddleIntermediate', False), ('RightMiddleDistal', False),
    ('RightRingProximal', False), ('RightRingIntermediate', False), ('RightRingDistal', False),
    ('RightLittleProximal', False), ('RightLittleIntermediate', False), ('RightLittleDistal', False),
    ('LeftUpperLeg', True), ('LeftLowerLeg', True), ('LeftFoot', True), ('LeftToes', False),
    ('RightUpperLeg', True), ('RightLowerLeg', True), ('RightFoot', True), ('RightToes', False),
]
PROFILE_BONES = [b for b, _ in PROFILE]
REQUIRED = [b for b, r in PROFILE if r]


class UsageParser(argparse.ArgumentParser):
    def error(self, message):           # a usage error is exit 1; 2 is the verdict
        self.print_usage(sys.stderr)
        self.exit(1, f'{self.prog}: error: {message}\n')


class Refused(Exception):
    """Input this script will not read: exit 1."""


# ----------------------------------------------------------------------------- bone-names/1

def read_names(path):
    """{profile bone: source bone} from a bone-names/1 file for godot; Refused on anything else."""
    try:
        doc = json.loads(pathlib.Path(path).read_text(encoding='utf-8'))
    except json.JSONDecodeError as e:
        raise Refused(f'{path}: not JSON ({e})')
    if not isinstance(doc, dict) or doc.get('schema') != 'bone-names/1':
        raise Refused(f'{path}: schema is {doc.get("schema") if isinstance(doc, dict) else None!r}, not bone-names/1')
    for key in ('tool', 'engine', 'preset', 'names'):
        if key not in doc:
            raise Refused(f'{path}: bone-names/1 without {key!r} (a producer bug)')
    if doc['engine'] != 'godot':
        raise Refused(f'{path}: engine is {doc["engine"]!r}; this reads the godot column only')
    mapping, roles = {}, set()
    for i, entry in enumerate(doc['names']):
        if not isinstance(entry, dict) or not all(isinstance(entry.get(k), str) and entry.get(k)
                                                  for k in ('role', 'engine', 'bone')):
            raise Refused(f'{path}: names[{i}] needs non-empty role, engine and bone')
        if entry['engine'] not in PROFILE_BONES:
            raise Refused(f'{path}: names[{i}] engine {entry["engine"]!r} is not a SkeletonProfileHumanoid bone')
        if entry['engine'] in mapping or entry['role'] in roles:
            raise Refused(f'{path}: names[{i}] maps {entry["role"]} / {entry["engine"]} twice')
        if entry['bone'] in mapping.values():
            raise Refused(f'{path}: names[{i}] source bone {entry["bone"]!r} is mapped twice')
        mapping[entry['engine']] = entry['bone']
        roles.add(entry['role'])
    return mapping


def tres_text(mapping):
    lines = ['[gd_resource type="BoneMap" format=3]', '',
             '[sub_resource type="SkeletonProfileHumanoid" id="SkeletonProfileHumanoid_1"]', '',
             '[resource]', 'profile = SubResource("SkeletonProfileHumanoid_1")']
    lines += [f'bone_map/{b} = &{gd_string(mapping.get(b, ""))}' for b in PROFILE_BONES]
    return '\n'.join(lines) + '\n'


def cmd_tres(names, out):
    mapping = read_names(names)
    missing = [b for b in REQUIRED if b not in mapping]
    if missing:
        for b in missing:
            print(f'FAIL required profile bone {b} is not mapped')
        print(f'bone_map: FAIL {len(missing)} of {len(REQUIRED)} required profile bones unmapped; nothing written')
        return 2
    pathlib.Path(out).parent.mkdir(parents=True, exist_ok=True)
    pathlib.Path(out).write_text(tres_text(mapping), encoding='utf-8')
    print(f'bone_map: PASS {len(mapping)} of {len(PROFILE_BONES)} profile bones mapped, '
          f'{len(REQUIRED)} of {len(REQUIRED)} required; wrote {out}')
    return 0


# ----------------------------------------------------------------------------- Godot variant text

class Raw(str):
    """A value kept as written: a constructor (Resource(...), Vector3(...), Object(...)), a number,
    true/false/null, a StringName or NodePath."""


def gd_string(s):
    return '"' + s.replace('\\', '\\\\').replace('"', '\\"').replace('\n', '\\n').replace('\t', '\\t') + '"'


def _skip_ws(t, i):
    while i < len(t) and t[i] in ' \t\r\n':
        i += 1
    return i


def _read_string(t, i):
    """(python string, index after the closing quote) for t[i] == '"'."""
    out, i = [], i + 1
    while i < len(t):
        c = t[i]
        if c == '\\' and i + 1 < len(t):
            out.append({'n': '\n', 't': '\t', '"': '"', '\\': '\\'}.get(t[i + 1], t[i + 1]))
            i += 2
            continue
        if c == '"':
            return ''.join(out), i + 1
        out.append(c)
        i += 1
    raise ValueError('unterminated string')


def _read_raw(t, i):
    """A raw token: an identifier with an optional balanced (...) call, a number, &"..." or ^"..."."""
    start = i
    if t[i] in '&^' and i + 1 < len(t) and t[i + 1] == '"':
        _, i = _read_string(t, i + 1)
        return Raw(t[start:i]), i
    while i < len(t) and (t[i].isalnum() or t[i] in '_.-+'):
        i += 1
    if i < len(t) and t[i] == '(':
        depth = 0
        while i < len(t):
            if t[i] == '"':
                _, i = _read_string(t, i)
                continue
            depth += t[i] == '('
            depth -= t[i] == ')'
            i += 1
            if depth == 0:
                break
    if i == start:
        raise ValueError(f'unexpected {t[i]!r}')
    return Raw(t[start:i]), i


def parse_value(t, i=0):
    """(value, index after it): dict, list, str or Raw."""
    i = _skip_ws(t, i)
    if t[i] == '{':
        out, i = {}, _skip_ws(t, i + 1)
        while t[i] != '}':
            key, i = parse_value(t, i)
            i = _skip_ws(t, i)
            if t[i] != ':':
                raise ValueError('expected ":" in a dictionary')
            out[key], i = parse_value(t, i + 1)
            i = _skip_ws(t, i)
            if t[i] == ',':
                i = _skip_ws(t, i + 1)
        return out, i + 1
    if t[i] == '[':
        out, i = [], _skip_ws(t, i + 1)
        while t[i] != ']':
            v, i = parse_value(t, i)
            out.append(v)
            i = _skip_ws(t, i)
            if t[i] == ',':
                i = _skip_ws(t, i + 1)
        return out, i + 1
    if t[i] == '"':
        return _read_string(t, i)
    return _read_raw(t, i)


def write_value(v):
    if isinstance(v, Raw):
        return str(v)
    if isinstance(v, str):
        return gd_string(v)
    if isinstance(v, bool):
        return 'true' if v else 'false'
    if isinstance(v, (int, float)):
        return repr(v)
    if isinstance(v, list):
        return '[' + ', '.join(write_value(x) for x in v) + ']'
    if isinstance(v, dict):
        if not v:
            return '{}'
        return '{\n' + ',\n'.join(f'{write_value(k)}: {write_value(x)}' for k, x in v.items()) + '\n}'
    raise TypeError(type(v))


def params_value(text, key):
    """(start, end, parsed value) of `key=` in the [params] section, or None."""
    m = re.search(r'^\[params\]\s*$', text, re.M)
    if not m:
        return None
    k = re.compile(r'^' + re.escape(key) + r'=', re.M).search(text, m.end())
    nxt = re.compile(r'^\[', re.M).search(text, m.end())
    if not k or (nxt and k.start() > nxt.start()):
        return None
    value, end = parse_value(text, k.end())
    return k.start(), end, value


def set_param(text, key, value_text):
    """The .import text with `key=value_text` in [params], replaced or appended."""
    found = params_value(text, key)
    if found:
        start, end, _ = found
        return text[:start] + f'{key}={value_text}' + text[end:]
    if not re.search(r'^\[params\]\s*$', text, re.M):
        text = text.rstrip('\n') + '\n\n[params]\n'
    m = re.search(r'^\[params\]\s*$', text, re.M)
    nxt = re.compile(r'^\[', re.M).search(text, m.end())
    at = nxt.start() if nxt else len(text)
    body = text[:at].rstrip('\n') + f'\n{key}={value_text}\n'
    return body + ('\n' + text[at:] if nxt else '')


# ----------------------------------------------------------------------------- the skeleton's path

def glb_json(path):
    data = pathlib.Path(path).read_bytes()
    if data[:4] == b'glTF':
        length = struct.unpack_from('<I', data, 12)[0]
        return json.loads(data[20:20 + length])
    return json.loads(data)


def guess_skeleton_path(model):
    """`<armature node path>/Skeleton3D` from a glTF: the scene nodes down to the parent of the
    first skin's root joint. Refused when that parent is not a plain node."""
    doc = glb_json(model)
    nodes = doc.get('nodes', [])
    skins = doc.get('skins', [])
    if not skins:
        raise Refused(f'{model}: no skin, so no skeleton to retarget')
    joints = set(skins[0]['joints'])
    parent = {c: i for i, n in enumerate(nodes) for c in n.get('children', [])}
    roots = [j for j in joints if parent.get(j) not in joints]
    if len(roots) != 1 or roots[0] not in parent:
        raise Refused(f'{model}: cannot tell the skeleton node from the file; pass --skeleton PATH '
                      '(the path retarget_post_import.gd prints as "skeleton")')
    chain, at = [], parent[roots[0]]
    while True:
        chain.append(re.sub(r'[.:@/"%]', '_', nodes[at].get('name') or f'node_{at}'))
        if at not in parent:
            break
        at = parent[at]
    return '/'.join(reversed(chain)) + '/Skeleton3D'


def write_import(path, text):
    """Write a .import file so the next import sees it changed. Godot compares the file's
    modification time in whole seconds: an edit inside the second the importer wrote it in is
    never reimported, so the time moves on to the next second when it would be the same."""
    path = pathlib.Path(path)
    old = int(path.stat().st_mtime) if path.is_file() else None
    path.write_text(text, encoding='utf-8')
    if old is not None:
        t = max(time.time(), old + 1.0)
        os.utime(path, (t, t))


def cmd_import_entry(import_file, bone_map, skeleton='auto', import_script=None, importer='scene',
                     skeleton_name=None, remove_unmapped=False):
    imp = pathlib.Path(import_file)
    if not imp.name.endswith('.import'):
        raise Refused(f'{import_file}: not a .import file')
    if not bone_map.startswith('res://'):
        raise Refused(f'--bone-map {bone_map!r}: give the BoneMap\'s res:// path')
    if skeleton == 'auto':
        model = imp.with_name(imp.name[:-len('.import')])
        if model.suffix.lower() not in ('.glb', '.gltf'):
            raise Refused(f'{model.name}: --skeleton auto reads glTF only; pass --skeleton PATH')
        skeleton = guess_skeleton_path(model)
        print(f'skeleton (from {model.name}): {skeleton}')
    text = imp.read_text(encoding='utf-8') if imp.is_file() else f'[remap]\n\nimporter="{importer}"\n\n[params]\n'
    found = params_value(text, '_subresources')
    subres = found[2] if found else {}
    if not isinstance(subres, dict):
        raise Refused(f'{import_file}: _subresources is not a dictionary')
    node = subres.setdefault('nodes', {}).setdefault(f'PATH:{skeleton}', {})
    node['retarget/bone_map'] = Raw(f'Resource({gd_string(bone_map)})')
    if skeleton_name:
        node['retarget/bone_renamer/unique_node/skeleton_name'] = skeleton_name
    if remove_unmapped:
        node['retarget/remove_tracks/unmapped_bones'] = Raw('true')
    text = set_param(text, '_subresources', write_value(subres))
    if import_script:
        text = set_param(text, 'import_script/path', gd_string(import_script))
    write_import(imp, text)
    print(f'bone_map: wrote {imp}: PATH:{skeleton} retarget/bone_map {bone_map}'
          + (f', import_script {import_script}' if import_script else ''))
    return 0


# ----------------------------------------------------------------------------- selftest

def resolve_godot(flag):
    path = flag or os.environ.get('GODOT_BIN') or None
    if path and path.rstrip('/').endswith('.app') and os.path.isdir(path):
        path = os.path.join(path.rstrip('/'), 'Contents', 'MacOS', 'Godot')
    return path


def run_godot(godot, project, args, timeout=300):
    try:
        r = subprocess.run([godot, '--headless', '-l', 'en', '--path', str(project), *args],
                           capture_output=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as e:
        return None, f'{type(e).__name__}: {e}'
    return r.returncode, ANSI.sub('', r.stdout.decode('utf-8', 'replace') + '\n' + r.stderr.decode('utf-8', 'replace'))


# name, parent, head, tail (Blender armature space: metres, +Z up, facing -Y)
RIG = [
    ('Root', None, (0, 0, 0), (0, 0.2, 0)), ('Hips', 'Root', (0, 0, 0.95), (0, 0, 1.05)),
    ('Spine', 'Hips', (0, 0, 1.05), (0, 0, 1.2)), ('Chest', 'Spine', (0, 0, 1.2), (0, 0, 1.32)),
    ('UpperChest', 'Chest', (0, 0, 1.32), (0, 0, 1.45)), ('Neck', 'UpperChest', (0, 0, 1.45), (0, 0, 1.55)),
    ('Head', 'Neck', (0, 0, 1.55), (0, 0, 1.8)),
    ('cc_hood_01', 'Head', (0, 0.1, 1.7), (0, 0.16, 1.6)), ('cc_hood_02', 'cc_hood_01', (0, 0.16, 1.6), (0, 0.2, 1.5)),
    ('cc_hood_end', 'cc_hood_02', (0, 0.2, 1.5), (0, 0.22, 1.42)),
]
for _s, _x in (('L', 1), ('R', -1)):
    RIG += [
        (f'Shoulder.{_s}', 'UpperChest', (0.05 * _x, 0, 1.42), (0.18 * _x, 0, 1.42)),
        (f'UpperArm.{_s}', f'Shoulder.{_s}', (0.18 * _x, 0, 1.42), (0.38 * _x, 0, 1.22)),
        (f'LowerArm.{_s}', f'UpperArm.{_s}', (0.38 * _x, 0, 1.22), (0.56 * _x, 0, 1.04)),
        (f'Hand.{_s}', f'LowerArm.{_s}', (0.56 * _x, 0, 1.04), (0.63 * _x, 0, 0.97)),
        (f'UpperLeg.{_s}', 'Hips', (0.1 * _x, 0, 0.95), (0.1 * _x, 0, 0.5)),
        (f'LowerLeg.{_s}', f'UpperLeg.{_s}', (0.1 * _x, 0, 0.5), (0.1 * _x, 0, 0.08)),
        (f'Foot.{_s}', f'LowerLeg.{_s}', (0.1 * _x, 0, 0.08), (0.1 * _x, -0.12, 0.02)),
        (f'Toes.{_s}', f'Foot.{_s}', (0.1 * _x, -0.12, 0.02), (0.1 * _x, -0.18, 0.02)),
    ]
RIG.append(('Socket.R', 'Hand.R', (-0.62, -0.03, 0.98), (-0.62, -0.03, 0.9)))
ENGINE = {'Shoulder': 'Shoulder', 'UpperArm': 'UpperArm', 'LowerArm': 'LowerArm', 'Hand': 'Hand',
          'UpperLeg': 'UpperLeg', 'LowerLeg': 'LowerLeg', 'Foot': 'Foot', 'Toes': 'Toes'}


def blender_courier(path):
    """The courier rig: contract bone names, a socket, a hood chain, a skinned body, clips Idle and Run
    (Run moves Root 2 m along -Y, the facing, in 1 s). Exported with Blender's glTF exporter."""
    import math
    import bpy
    bpy.ops.wm.read_factory_settings(use_empty=True)
    data = bpy.data.armatures.new('CourierRig')
    arm = bpy.data.objects.new('CourierRig', data)
    bpy.context.scene.collection.objects.link(arm)
    bpy.context.view_layer.objects.active = arm
    bpy.ops.object.mode_set(mode='EDIT')
    edit = {}
    for name, parent, head, tail in RIG:
        b = data.edit_bones.new(name)
        b.head, b.tail = head, tail
        if parent:
            b.parent = edit[parent]
        edit[name] = b
    edit['Root'].use_deform = False
    bpy.ops.object.mode_set(mode='OBJECT')
    parts = []
    for name, _, head, tail in RIG[1:]:
        bpy.ops.mesh.primitive_cube_add(size=1.0, location=[(h + t) / 2 for h, t in zip(head, tail)])
        part = bpy.context.active_object
        part.scale = (0.06, 0.06, max(math.dist(head, tail), 0.04) / 2)
        part.vertex_groups.new(name=name).add(list(range(len(part.data.vertices))), 1.0, 'REPLACE')
        parts.append(part)
    bpy.ops.object.select_all(action='DESELECT')
    for part in parts:
        part.select_set(True)
    bpy.context.view_layer.objects.active = parts[0]
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    bpy.ops.object.join()
    body = bpy.context.active_object
    body.name = 'CourierBody'
    body.modifiers.new('Armature', 'ARMATURE').object = arm
    body.parent = arm
    arm.animation_data_create()
    clips = {
        'Idle': [('Spine', 'rotation_euler', [(1, (0, 0, 0)), (25, (0.05, 0, 0))])],
        'Run': [('Root', 'location', [(1, (0, 0, 0)), (25, (0, -2.0, 0))]),
                ('UpperLeg.L', 'rotation_euler', [(1, (0.4, 0, 0)), (13, (-0.4, 0, 0)), (25, (0.4, 0, 0))])],
    }
    for clip, keys in clips.items():
        action = bpy.data.actions.new(clip)
        arm.animation_data.action = action
        for bone, channel, frames in keys:
            pose = arm.pose.bones[bone]
            pose.rotation_mode = 'XYZ'
            for frame, value in frames:
                setattr(pose, channel, value)
                pose.keyframe_insert(channel, frame=frame)
        action.use_fake_user = True
        arm.animation_data.nla_tracks.new().strips.new(clip, 1, action)
    arm.animation_data.action = None
    bpy.context.scene.render.fps = 24
    bpy.context.scene.frame_end = 25
    bpy.ops.export_scene.gltf(filepath=str(path), export_format='GLB', export_animations=True,
                              export_animation_mode='ACTIONS')


def fixture_names(drop=()):
    names = []
    for name, _, _, _ in RIG:
        if name.startswith('cc_') or name.startswith('Socket'):
            continue
        if '.' in name:
            base, side = name.split('.')
            engine = ('Left' if side == 'L' else 'Right') + ENGINE[base]
        else:
            engine = name
        if engine not in drop:
            names.append({'role': name, 'engine': engine, 'bone': name})
    return {'schema': 'bone-names/1', 'tool': 'bone_map.py selftest', 'engine': 'godot', 'preset': 'contract',
            'names': names}


SECONDARY = {
    'schema': 'secondary/2', 'tool': 'bone_map.py selftest', 'character': 'courier', 'units': 'm', 'up': '+Z',
    'forward': '-Y',
    'chains': [{'name': 'hood', 'kind': 'hood', 'parent': 'Head', 'parent_role': 'Head',
                'bones': ['cc_hood_01', 'cc_hood_02', 'cc_hood_end'], 'stiffness': 0.6, 'drag': 0.3, 'gravity': 0.5,
                'max_angle_deg': 60, 'radius': 0.03, 'colliders': ['head', 'chest']}],
    'colliders': [{'name': 'head', 'shape': 'sphere', 'a': 'Head', 'a_role': 'Head', 'radius': 0.11,
                   'center': [0, 0, 1.65]},
                  {'name': 'chest', 'shape': 'capsule', 'a': 'Spine', 'b': 'Neck', 'a_role': 'Spine', 'b_role': 'Neck',
                   'radius': 0.12, 'inset': 0.1}],
}

CHECK_GD = '''extends SceneTree
## Loads the retargeted courier, adds the clip library, plays Run with root motion, holds a prop on
## Socket.R, shakes the character and watches the hood chain in skeleton_updated.

var scene: Node3D
var skeleton: Skeleton3D
var player: AnimationPlayer
var socket: BoneAttachment3D
var hood: int
var hood_rest: Quaternion
var frame: int = 0
var peak: float = 0.0
var last: float = 0.0
var report: Dictionary = {}


func _initialize() -> void:
	scene = (load("res://models/courier_rig.glb") as PackedScene).instantiate()
	root.add_child(scene)
	skeleton = scene.find_children("*", "Skeleton3D", true, false)[0]
	var names: PackedStringArray = []
	for i: int in skeleton.get_bone_count():
		names.append(skeleton.get_bone_name(i))
	report["skeleton"] = String(scene.get_path_to(skeleton))
	report["unique"] = skeleton.unique_name_in_owner
	report["bones"] = names
	report["meta"] = scene.get_meta(&"retarget_check", {})
	player = scene.find_children("*", "AnimationPlayer", true, false)[0]
	var lib: AnimationLibrary = load("res://anims/courier_clips.glb")
	report["library"] = lib.get_class() if lib else "null"
	player.add_animation_library(&"courier", lib)
	report["run_loop"] = player.get_animation(&"Run").loop_mode
	player.root_motion_track = NodePath("%" + skeleton.name + ":Root")
	player.callback_mode_process = AnimationMixer.ANIMATION_CALLBACK_MODE_PROCESS_MANUAL
	player.play(&"courier/Run")
	var moved: Vector3 = Vector3.ZERO
	for i: int in 12:
		player.advance(1.0 / 24.0)
		moved += player.get_root_motion_position()
	report["root_motion_half_s"] = _v(moved)
	var run: Animation = player.get_animation(&"courier/Run")
	var track: int = run.find_track(player.root_motion_track, Animation.TYPE_POSITION_3D)
	var keyed: Vector3 = run.position_track_interpolate(track, 0.5) - run.position_track_interpolate(track, 0.0)
	report["root_track_half_s"] = _v(keyed)
	report["motion_scale"] = skeleton.motion_scale
	player.stop()
	skeleton.reset_bone_poses()
	socket = BoneAttachment3D.new()
	socket.bone_name = "Socket.R"
	skeleton.add_child(socket)
	var springs: Node = (load("res://rig/secondary_springs.gd") as GDScript).new()
	springs.set("secondary_file", "res://models/courier_rig.secondary.json")
	springs.set("bone_names_file", "res://models/courier_rig.bone-names.json")
	scene.add_child(springs)
	hood = skeleton.find_bone("cc_hood_02")
	hood_rest = skeleton.get_bone_pose_rotation(hood)
	skeleton.skeleton_updated.connect(_on_skeleton_updated)


func _on_skeleton_updated() -> void:
	last = rad_to_deg(skeleton.get_bone_pose_rotation(hood).angle_to(hood_rest))
	peak = maxf(peak, last)


func _process(_delta: float) -> bool:
	frame += 1
	if frame <= 20:
		scene.position.x += 0.1
	if frame == 3:
		var sim: SpringBoneSimulator3D = scene.find_children("*", "Node", false, false)[-1].get("simulator")
		report["springs"] = sim != null
		if sim != null:
			report["spring_settings"] = sim.setting_count
			report["spring_root"] = sim.get_root_bone_name(0)
			report["spring_end"] = sim.get_end_bone_name(0)
			report["spring_stiffness"] = sim.get_stiffness(0)
			report["spring_collisions"] = sim.get_collision_count(0)
			var resolved: int = 0
			for k: int in sim.get_collision_count(0):
				resolved += int(sim.get_node_or_null(sim.get_collision_path(0, k)) is SpringBoneCollision3D)
			report["spring_collisions_resolved"] = resolved
			report["spring_dropped"] = sim.get_meta(&"spring_chains_dropped", PackedStringArray())
			report["head_collider_at"] = _v((sim.get_node("head") as Node3D).global_position - scene.global_position)
			var chest: Node3D = sim.get_node("chest")
			var spine: Vector3 = (skeleton.global_transform * skeleton.get_bone_global_pose(skeleton.find_bone("Spine"))).origin
			var neck: Vector3 = (skeleton.global_transform * skeleton.get_bone_global_pose(skeleton.find_bone("Neck"))).origin
			report["chest_centre_error"] = chest.global_position.distance_to((spine + neck) * 0.5)
			report["chest_axis_dot"] = chest.global_basis.y.normalized().dot((neck - spine).normalized())
		var bone_at: Vector3 = (skeleton.global_transform * skeleton.get_bone_global_pose(skeleton.find_bone("Socket.R"))).origin
		report["socket_error"] = socket.global_position.distance_to(bone_at)
	if frame == 200:
		report["hood_at_200_deg"] = last
	if frame == 240:
		report["hood_peak_deg"] = peak
		report["hood_final_deg"] = last
		print("RIG_CHECK ", JSON.stringify(report))
		print("RIG_CHECK_DONE")
		quit(0)
	return false


func _v(v: Vector3) -> Array:
	return [v.x, v.y, v.z]
'''


def selftest(godot):
    try:
        import bpy  # noqa: F401
    except ImportError:
        print('bone_map: UNVERIFIED the selftest builds its rig with bpy: run it inside Blender '
              '(blender -b --factory-startup --python-exit-code 1 -P bone_map.py -- --selftest)')
        return 3
    if not godot:
        print('bone_map: UNVERIFIED no Godot for the selftest: pass --godot PATH or set GODOT_BIN')
        return 3
    tmp = pathlib.Path(tempfile.mkdtemp(prefix='godot-bone-map-selftest-'))
    failed = []

    def check(name, cond, detail=''):
        if not cond:
            failed.append(f'{name} {detail}'.strip())
        print(f'{"ok  " if cond else "FAIL"} {name} {detail}'.rstrip())

    try:
        # --- the names file, offline
        good = tmp / 'courier_rig.bone-names.json'
        good.write_text(json.dumps(fixture_names(), indent=1), encoding='utf-8')
        cases = {
            'no_hand': fixture_names(drop=('LeftHand',)),
            'unity': dict(fixture_names(), engine='unity'),
            'old_schema': dict(fixture_names(), schema='bone-names/0'),
            'not_profile': dict(fixture_names(), names=fixture_names()['names'] + [
                {'role': 'Little1.L', 'engine': 'LeftPinkyProximal', 'bone': 'Little1.L'}]),
            'twice': dict(fixture_names(), names=fixture_names()['names'] + [
                {'role': 'Jaw', 'engine': 'Hips', 'bone': 'Jaw'}]),
        }
        want = {'no_hand': 2, 'unity': 1, 'old_schema': 1, 'not_profile': 1, 'twice': 1}
        for case, doc in cases.items():
            p = tmp / f'{case}.json'
            p.write_text(json.dumps(doc), encoding='utf-8')
            code = main(['tres', str(p), '--out', str(tmp / f'{case}.tres')])
            check(f'names file {case} exits {want[case]}', code == want[case] and not (tmp / f'{case}.tres').exists(),
                  f'exit {code}')
        code = main(['--no-such-flag'])
        check('an unknown flag exits 1', code == 1, f'exit {code}')

        # --- variant text: merge keeps what was there
        sample = ('[remap]\n\nimporter="scene"\n\n[params]\n\nimport_script/path=""\n_subresources={\n"animations": {\n'
                  '"Run": {\n"settings/loop_mode": 1\n}\n},\n"materials": {\n"Suit": {\n"use_external/path": "res://a \\"b\\".tres"\n'
                  '}\n}\n}\ngltf/naming_version=2\n')
        found = params_value(sample, '_subresources')
        check('parses a ConfigFile dictionary', found is not None and found[2]['animations']['Run']['settings/loop_mode'] == '1'
              and found[2]['materials']['Suit']['use_external/path'] == 'res://a "b".tres', str(found and found[2]))

        # --- Godot: retarget on import, the library, the springs
        proj = tmp / 'proj'
        for d in ('models', 'anims', 'rig'):
            (proj / d).mkdir(parents=True)
        (proj / 'project.godot').write_text('config_version=5\n\n[application]\n\nconfig/name="GodotBoneMapSelftest"\n',
                                           encoding='utf-8')
        for f in ('retarget_post_import.gd', 'spring_chains.gd', 'secondary_springs.gd'):
            shutil.copy2(RESOURCES / f, proj / 'rig' / f)
        blender_courier(proj / 'models' / 'courier_rig.glb')
        shutil.copy2(proj / 'models' / 'courier_rig.glb', proj / 'anims' / 'courier_clips.glb')
        shutil.copy2(proj / 'models' / 'courier_rig.glb', proj / 'models' / 'courier_plain.glb')
        shutil.copy2(good, proj / 'models' / 'courier_rig.bone-names.json')
        (proj / 'models' / 'courier_rig.secondary.json').write_text(json.dumps(SECONDARY, indent=1), encoding='utf-8')
        code = main(['tres', str(good), '--out', str(proj / 'models' / 'courier_rig.bone_map.tres')])
        check('tres from the names file', code == 0, f'exit {code}')
        code = main(['import-entry', str(proj / 'anims' / 'courier_clips.glb.import'), '--importer', 'animation_library',
                     '--bone-map', 'res://models/courier_rig.bone_map.tres'])
        check('a fresh .import for the clip library', code == 0, f'exit {code}')
        rc, out = run_godot(godot, proj, ['--import'])
        check('first import ran', rc is not None, out[-300:] if rc is None else '')
        imp = proj / 'models' / 'courier_rig.glb.import'
        text = imp.read_text(encoding='utf-8')
        text = set_param(text, '_subresources', '{\n"animations": {\n"Run": {\n"settings/loop_mode": 1\n}\n}\n}')
        write_import(imp, text)
        code = main(['import-entry', str(imp), '--bone-map', 'res://models/courier_rig.bone_map.tres',
                     '--import-script', 'res://rig/retarget_post_import.gd'])
        check('import-entry merges into the .import Godot wrote', code == 0, f'exit {code}')
        plain = proj / 'models' / 'courier_plain.glb.import'
        write_import(plain, set_param(plain.read_text(encoding='utf-8'), 'import_script/path',
                                      '"res://rig/retarget_post_import.gd"'))
        rc, out = run_godot(godot, proj, ['--import'])
        lines = dict((json.loads(m)['source'], json.loads(m)) for m in re.findall(r'^RETARGET_CHECK (\{.*\})\s*$', out, re.M))
        rig = lines.get('res://models/courier_rig.glb', {})
        check('the import script passed on the retargeted rig', rig.get('pass') is True and rig.get('missing') == [],
              str(rig.get('problems')))
        bad = lines.get('res://models/courier_plain.glb', {})
        check('without the BoneMap the check fails and logs an ERROR line',
              bad.get('pass') is False and 'LeftHand' in bad.get('missing', []) and 'Hips' not in bad.get('missing', [])
              and re.search(r'^ERROR: retarget_post_import: res://models/courier_plain.glb failed', out, re.M) is not None,
              str(bad.get('problems')))
        (proj / 'rig_check.gd').write_text(CHECK_GD, encoding='utf-8')
        rc, out = run_godot(godot, proj, ['--quit-after', '600', '-s', 'res://rig_check.gd'])
        m = re.search(r'^RIG_CHECK (\{.*\})\s*$', out, re.M)
        sentinel = re.search(r'^RIG_CHECK_DONE', out, re.M)
        markers = [ln for ln in out.splitlines() if re.match(r'^\s*(SCRIPT ERROR:|ERROR:)', ln)]
        check('the check run printed its sentinel and no error', bool(m and sentinel) and not markers,
              '; '.join(markers[:3]) or ('' if m else out[-400:]))
        r = json.loads(m.group(1)) if m else {}
        bones = set(r.get('bones', []))
        check('the skeleton is GeneralSkeleton, a unique name', r.get('skeleton') == 'CourierRig/GeneralSkeleton'
              and r.get('unique') is True, str(r.get('skeleton')))
        check('every mapped bone carries its profile name', {e['engine'] for e in fixture_names()['names']} <= bones,
              str(sorted(bones)[:8]))
        check('unmapped bones keep their names', {'Socket.R', 'cc_hood_01', 'cc_hood_02', 'cc_hood_end'} <= bones)
        check('no contract name is left on a mapped bone', not ({'Hand.L', 'UpperLeg.R'} & bones))
        check('the clip file imports as an AnimationLibrary', r.get('library') == 'AnimationLibrary')
        check('the merged animation setting applied (Run loops)', r.get('run_loop') == 1, str(r.get('run_loop')))
        z = (r.get('root_motion_half_s') or [0, 0, 0])[2]
        keyed = (r.get('root_track_half_s') or [0, 0, 0])[2] * r.get('motion_scale', 0)
        check('root motion goes forward on +Z: the Root track times motion_scale',
              z > 0.5 and abs(z - keyed) < 1e-3 and abs(r.get('motion_scale', 0) - 0.95) < 1e-3,
              f'{r.get("root_motion_half_s")} track {r.get("root_track_half_s")} scale {r.get("motion_scale")}')
        check('a BoneAttachment3D follows Socket.R', r.get('socket_error', 1) < 1e-4, str(r.get('socket_error')))
        check('secondary_springs.gd builds one chain from secondary/2', r.get('springs') is True
              and r.get('spring_settings') == 1 and r.get('spring_root') == 'cc_hood_01'
              and r.get('spring_end') == 'cc_hood_end' and abs(r.get('spring_stiffness', 0) - 0.6) < 1e-6)
        check('the chain collides with both colliders by path', r.get('spring_collisions') == 2
              and r.get('spring_collisions_resolved') == 2, f'{r.get("spring_collisions")}/{r.get("spring_collisions_resolved")}')
        check('max_angle_deg is reported as not carried', 'hood.max_angle_deg' in (r.get('spring_dropped') or []))
        check('the chest capsule spans Spine to Neck', r.get('chest_centre_error', 1) < 1e-3
              and r.get('chest_axis_dot', 0) > 0.999, f'{r.get("chest_centre_error")} {r.get("chest_axis_dot")}')
        head = r.get('head_collider_at') or [9, 9, 9]
        check('the head sphere sits at its secondary/2 centre, turned into Godot axes',
              abs(head[0]) < 1e-3 and abs(head[1] - 1.65) < 1e-3 and abs(head[2]) < 1e-3,
              f'{head} offset {r.get("head_offset")}')
        check('the hood swings when the courier moves and comes to rest after',
              r.get('hood_peak_deg', 0) > 2.0 and abs(r.get('hood_final_deg', 99) - r.get('hood_at_200_deg', 0)) < 0.1,
              f'peak {r.get("hood_peak_deg")} at 200 {r.get("hood_at_200_deg")} at 240 {r.get("hood_final_deg")}')
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print(json.dumps({'selftest': 'pass' if not failed else 'fail', 'failed': failed}))
    return 0 if not failed else 1


def main(argv=None):
    if argv is None:
        argv = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else sys.argv[1:]
    if argv[:1] == ['selftest']:
        argv = ['--selftest', *argv[1:]]
    ap = UsageParser(prog='bone_map.py', description=__doc__.split('\n')[0])
    ap.add_argument('--selftest', action='store_true')
    ap.add_argument('--godot', metavar='PATH', help='the Godot binary for the selftest (default $GODOT_BIN)')
    sub = ap.add_subparsers(dest='cmd')
    t = sub.add_parser('tres', help='bone-names/1 to a BoneMap .tres')
    t.add_argument('names')
    t.add_argument('--out', required=True)
    e = sub.add_parser('import-entry', help='the BoneMap into a .import file')
    e.add_argument('import_file')
    e.add_argument('--bone-map', required=True, metavar='RES_PATH')
    e.add_argument('--skeleton', default='auto', metavar='NODE_PATH')
    e.add_argument('--import-script', metavar='RES_PATH')
    e.add_argument('--importer', choices=('scene', 'animation_library'), default='scene')
    e.add_argument('--skeleton-name', metavar='NAME')
    e.add_argument('--remove-unmapped-tracks', action='store_true')
    try:
        a = ap.parse_args(argv)
    except SystemExit as exc:
        return exc.code
    if a.selftest:
        return selftest(resolve_godot(a.godot))
    try:
        if a.cmd == 'tres':
            return cmd_tres(a.names, a.out)
        if a.cmd == 'import-entry':
            return cmd_import_entry(a.import_file, a.bone_map, a.skeleton, a.import_script, a.importer,
                                    a.skeleton_name, a.remove_unmapped_tracks)
    except Refused as exc:
        print(f'bone_map: refused: {exc}')
        return 1
    except (OSError, ValueError) as exc:
        print(f'bone_map: UNVERIFIED {type(exc).__name__}: {exc}')
        return 3
    ap.print_usage(sys.stderr)
    return 1


if __name__ == '__main__':
    sys.exit(main())
