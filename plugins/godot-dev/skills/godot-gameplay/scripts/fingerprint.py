#!/usr/bin/env python3
"""fingerprint.py — read a Godot project's dimension, view and movement model off its files.

Reads project.godot (application, rendering, physics, display, autoloads, the [input] actions),
every .tscn (node types, the root type of each scene, a few properties that decide the view:
CharacterBody2D motion_mode, y_sort_enabled, Camera3D projection, SpringArm3D, NavigationAgent,
TileMapLayer and GridMap) and every .gd (what it extends, and calls such as move_and_slide,
is_on_floor, get_vector, local_to_map). Prints ONE JSON object. Every verdict carries the counts it
was derived from, so a reader can overrule it. Godot is not started and nothing is written.

The verdicts are hints for godot-gameplay's routing (`reference/genre-*.md`): read the object as a
whole. `.godot/` and `addons/` are skipped.

  fingerprint.py /path/to/project
  fingerprint.py . --indent 2
  fingerprint.py . | python3 -c "import json,sys; d=json.load(sys.stdin); print(d['dimension']['value'], d['view']['value'])"
  fingerprint.py --selftest

Exit codes: 0 the fingerprint was printed (also when a verdict is "unknown") · 3 the folder has no
project.godot or cannot be read · 1 usage error or a failed selftest. A fingerprint has no pass
or fail, so there is no exit 2.
"""
import argparse
import json
import pathlib
import re
import shutil
import sys
import tempfile

TYPES_2D = {
    'Node2D', 'Sprite2D', 'AnimatedSprite2D', 'CharacterBody2D', 'RigidBody2D', 'StaticBody2D',
    'AnimatableBody2D', 'Area2D', 'CollisionShape2D', 'CollisionPolygon2D', 'TileMapLayer', 'TileMap',
    'Camera2D', 'Polygon2D', 'Skeleton2D', 'Bone2D', 'Parallax2D', 'PointLight2D', 'DirectionalLight2D',
    'LightOccluder2D', 'Marker2D', 'Path2D', 'PathFollow2D', 'RayCast2D', 'ShapeCast2D',
    'NavigationRegion2D', 'NavigationAgent2D', 'GPUParticles2D', 'CPUParticles2D', 'Line2D',
    'AudioStreamPlayer2D', 'VisibleOnScreenNotifier2D', 'RemoteTransform2D', 'TouchScreenButton',
}
TYPES_3D = {
    'Node3D', 'MeshInstance3D', 'CharacterBody3D', 'RigidBody3D', 'StaticBody3D', 'AnimatableBody3D',
    'Area3D', 'CollisionShape3D', 'CollisionPolygon3D', 'Camera3D', 'SpringArm3D', 'DirectionalLight3D',
    'OmniLight3D', 'SpotLight3D', 'WorldEnvironment', 'GridMap', 'CSGBox3D', 'CSGCombiner3D',
    'CSGCylinder3D', 'CSGMesh3D', 'CSGPolygon3D', 'CSGSphere3D', 'NavigationRegion3D',
    'NavigationAgent3D', 'Skeleton3D', 'BoneAttachment3D', 'Marker3D', 'Path3D', 'PathFollow3D',
    'RayCast3D', 'ShapeCast3D', 'GPUParticles3D', 'CPUParticles3D', 'AudioStreamPlayer3D',
    'VehicleBody3D', 'MultiMeshInstance3D', 'Decal', 'ReflectionProbe', 'LightmapGI', 'VoxelGI',
}
SCRIPT_PATTERNS = {
    'move_and_slide': r'\bmove_and_slide\(',
    'is_on_floor': r'\bis_on_floor\(',
    'gravity': r'\bget_gravity\(|\bdefault_gravity\b|\bgravity\b',
    'get_vector': r'\bget_vector\(',
    'cell_api': r'\b(local_to_map|map_to_local|get_cell_source_id|set_cell)\(',
    'lane': r'\blanes?\b|\blane_\w+',
    'navigation': r'\bNavigationAgent[23]D\b|\btarget_position\b',
    'mouse_captured': r'MOUSE_MODE_CAPTURED',
    'rigid_forces': r'\bapply_(central_)?(impulse|force)\(',
    'root_motion': r'\bget_root_motion_(position|rotation)\(',
    'interpolated_transform': r'\bget_global_transform_interpolated\(',
}
SCRIPT_RE = {k: re.compile(v) for k, v in SCRIPT_PATTERNS.items()}
NODE_RE = re.compile(r'^\[node\s+(.*)\]\s*$')
EXT_RE = re.compile(r'^\[ext_resource\s+(.*)\]\s*$', re.M)
ATTR_RE = re.compile(r'(\w+)="([^"]*)"')
EXTENDS_RE = re.compile(r'^\s*extends\s+(\w+)', re.M)


class UsageParser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        self.exit(1, f'{self.prog}: error: {message}\n')


def parse_project(text):
    """{section: {key: raw value}} from project.godot; multi-line values ({...}, [...]) joined."""
    out, section, key, buf = {}, '', None, []
    for line in text.splitlines():
        if key is None:
            if not line.strip() or line.lstrip().startswith(';'):
                continue
            m = re.match(r'^\[([^\]]+)\]\s*$', line)
            if m:
                section = m.group(1)
                out.setdefault(section, {})
                continue
            m = re.match(r'^([^=]+?)=(.*)$', line)
            if not m:
                continue
            key, buf = m.group(1).strip(), [m.group(2)]
        else:
            buf.append(line)
        value = '\n'.join(buf)
        if value.count('{') + value.count('[') <= value.count('}') + value.count(']'):
            out.setdefault(section, {})[key] = value.strip()
            key = None
    return out


def unquote(value):
    if value is None:
        return None
    value = value.strip()
    return value[1:-1] if len(value) >= 2 and value[0] == value[-1] == '"' else value


def parse_scene(text):
    """[(path, type, {prop: value})] for the [node] entries of a .tscn."""
    nodes, current = [], None
    for line in text.splitlines():
        m = NODE_RE.match(line)
        if m:
            attrs = dict(ATTR_RE.findall(m.group(1)))
            parent = attrs.get('parent')
            name = attrs.get('name', '')
            path = '.' if parent is None else (name if parent == '.' else f'{parent}/{name}')
            current = (path, attrs.get('type', ''), {})
            nodes.append(current)
        elif line.startswith('['):
            current = None
        elif current is not None and ' = ' in line:
            k, _, v = line.partition(' = ')
            current[2][k.strip()] = v.strip()
    return nodes


def resolve(root, base, ref):
    """An ext_resource or autoload path (res:// or relative to the scene) as an absolute path."""
    if ref.startswith('res://'):
        return (root / ref[len('res://'):]).resolve()
    return (base / ref).resolve()


def files(root, suffix):
    for path in sorted(root.rglob(f'*{suffix}')):
        rel = path.relative_to(root)
        if path.is_file() and not any(p.startswith('.') for p in rel.parts) and rel.parts[0] != 'addons':
            yield path


def fingerprint(root):
    project = parse_project((root / 'project.godot').read_text(encoding='utf-8', errors='replace'))
    app, physics = project.get('application', {}), project.get('physics', {})
    rendering, display = project.get('rendering', {}), project.get('display', {})

    node_counts, root_types, used_scripts = {}, {}, set()
    scenes = 0
    camera3d_under_body = spring_arms = ortho_cameras = 0
    floating_2d = grounded_2d = y_sorted = 0
    tile_sizes = set()
    for path in files(root, '.tscn'):
        scenes += 1
        text = path.read_text(encoding='utf-8', errors='replace')
        for m in re.finditer(r'tile_size = Vector2i\((\d+), (\d+)\)', text):
            tile_sizes.add(f'{m.group(1)}x{m.group(2)}')
        for m in EXT_RE.finditer(text):
            attrs = dict(ATTR_RE.findall(m.group(1)))
            if attrs.get('type') == 'Script' and attrs.get('path', '').endswith('.gd'):
                used_scripts.add(resolve(root, path.parent, attrs['path']))
        nodes = parse_scene(text)
        types = {p: t for p, t, _ in nodes}
        for node_path, kind, p in nodes:
            if not kind:
                continue
            node_counts[kind] = node_counts.get(kind, 0) + 1
            if node_path == '.':
                root_types[kind] = root_types.get(kind, 0) + 1
            if kind == 'CharacterBody2D':
                if p.get('motion_mode') == '1':
                    floating_2d += 1
                else:
                    grounded_2d += 1
            if p.get('y_sort_enabled') == 'true':
                y_sorted += 1
            if kind == 'SpringArm3D':
                spring_arms += 1
            if kind == 'Camera3D':
                if p.get('projection') == '1':
                    ortho_cameras += 1
                parts = node_path.split('/')
                ancestors = ['.'] + ['/'.join(parts[:i]) for i in range(1, len(parts))]
                if any(types.get(a) == 'CharacterBody3D' for a in ancestors) and \
                        not any(types.get(a) == 'SpringArm3D' for a in ancestors):
                    camera3d_under_body += 1
    for path in files(root, '.tres'):
        for m in re.finditer(r'tile_size = Vector2i\((\d+), (\d+)\)', path.read_text(encoding='utf-8', errors='replace')):
            tile_sizes.add(f'{m.group(1)}x{m.group(2)}')

    autoloads = {k: unquote(v).lstrip('*') for k, v in project.get('autoload', {}).items()}
    used_scripts.update(resolve(root, root, p) for p in autoloads.values() if p.endswith('.gd'))
    # Calls are counted in the scripts a scene or an autoload uses; a project whose scenes use no
    # script (or a folder of loose scripts) falls back to every script.
    all_counts = {k: 0 for k in SCRIPT_PATTERNS}
    used_counts = {k: 0 for k in SCRIPT_PATTERNS}
    extends, scripts, used = {}, 0, 0
    for path in files(root, '.gd'):
        scripts += 1
        text = path.read_text(encoding='utf-8', errors='replace')
        is_used = path.resolve() in used_scripts
        used += is_used
        m = EXTENDS_RE.search(text)
        if m and (is_used or not used_scripts):
            extends[m.group(1)] = extends.get(m.group(1), 0) + 1
        for k, rx in SCRIPT_RE.items():
            n = len(rx.findall(text))
            all_counts[k] += n
            used_counts[k] += n if is_used else 0
    script_counts = used_counts if used else all_counts

    def score(type_set):
        return (sum(n for t, n in node_counts.items() if t in type_set)
                + 2 * sum(n for t, n in root_types.items() if t in type_set)
                + sum(n for t, n in extends.items() if t in type_set))
    s2, s3 = score(TYPES_2D), score(TYPES_3D)
    if s2 == 0 and s3 == 0:
        dimension = 'unknown'
    elif s2 > 2 * s3:
        dimension = '2d'
    elif s3 > 2 * s2:
        dimension = '3d'
    else:
        dimension = 'mixed'

    tiles = node_counts.get('TileMapLayer', 0) + node_counts.get('TileMap', 0)
    side = grounded_2d * 2 + script_counts['is_on_floor'] + (1 if script_counts['gravity'] else 0)
    top = floating_2d * 2 + y_sorted + (2 if script_counts['get_vector'] and not script_counts['is_on_floor'] else 0)
    cell = script_counts['cell_api'] if tiles else 0
    view = 'unknown'
    if dimension in ('2d', 'mixed') and (side or top):
        view = 'side' if side > top else ('top-down' if top > side else 'unknown')
    if dimension in ('3d', 'mixed') and dimension != '2d':
        if spring_arms:
            view = 'behind' if dimension == '3d' or view == 'unknown' else view
        elif ortho_cameras:
            view = 'overhead (orthographic)'
        elif camera3d_under_body or script_counts['mouse_captured']:
            view = 'first-person'
        elif node_counts.get('Camera3D') and view == 'unknown':
            view = 'fixed or scripted camera'
    if node_counts.get('NavigationAgent3D') or node_counts.get('NavigationAgent2D'):
        movement = 'navigation agent'
    elif cell >= 2:
        movement = 'cell'
    elif script_counts['lane'] >= 2:
        movement = 'lane'
    elif script_counts['move_and_slide'] or script_counts['rigid_forces']:
        movement = 'free'
    else:
        movement = 'unknown'
    owners = []
    if script_counts['move_and_slide']:
        owners.append('character body (move_and_slide)')
    if script_counts['rigid_forces']:
        owners.append('rigid body (forces)')
    if node_counts.get('NavigationAgent3D') or node_counts.get('NavigationAgent2D'):
        owners.append('navigation agent')
    if script_counts['root_motion']:
        owners.append('root motion')
    if node_counts.get('GridMap'):
        unit = 'grid cell (GridMap)'
    elif tiles:
        # A TileSet saved with the default tile_size (16x16) does not write the line.
        unit = 'tile ' + ('/'.join(sorted(tile_sizes)) if tile_sizes else '16x16 (the TileSet default)')
    else:
        unit = 'free (no tiles or grid)'

    actions = sorted(k for k in project.get('input', {}))
    return {
        'project': {
            'name': unquote(app.get('config/name')),
            'config_version': project.get('', {}).get('config_version'),
            'features': app.get('config/features'),
            'main_scene': unquote(app.get('run/main_scene')),
        },
        'dimension': {'value': dimension, 'evidence': {'score_2d': s2, 'score_3d': s3,
                      'scene_roots': root_types}},
        'projection': {'value': 'orthographic' if dimension == '2d' or ortho_cameras else
                       ('perspective' if node_counts.get('Camera3D') else 'unknown')},
        'view': {'value': view, 'evidence': {
            'character_body_2d_grounded': grounded_2d, 'character_body_2d_floating': floating_2d,
            'y_sorted_nodes': y_sorted, 'spring_arms': spring_arms, 'orthographic_cameras_3d': ortho_cameras,
            'camera3d_on_body': camera3d_under_body, 'is_on_floor_calls': script_counts['is_on_floor'],
            'gravity_mentions': script_counts['gravity'], 'get_vector_calls': script_counts['get_vector']}},
        'movement_model': {'value': movement, 'evidence': {
            'cell_api_calls': script_counts['cell_api'], 'lane_mentions': script_counts['lane'],
            'navigation_agents': node_counts.get('NavigationAgent3D', 0) + node_counts.get('NavigationAgent2D', 0)}},
        'transform_owner_hints': owners,
        'level_unit': unit,
        'physics': {
            'ticks_per_second': int(physics.get('common/physics_ticks_per_second', '60')),
            'interpolation': physics.get('common/physics_interpolation', 'false') == 'true',
            'engine_3d': unquote(physics.get('3d/physics_engine', '"DEFAULT"')),
        },
        'renderer': unquote(rendering.get('renderer/rendering_method', '"forward_plus"')),
        'stretch_mode': unquote(display.get('window/stretch/mode', '"disabled"')),
        'input_actions': actions,
        'autoloads': autoloads,
        'counts': {'scenes': scenes, 'scripts': scripts, 'scripts_in_use': used,
                   'calls_counted_in': 'scripts in use' if used else 'every script',
                   'nodes': dict(sorted(node_counts.items())),
                   'extends': dict(sorted(extends.items())), 'calls': script_counts},
    }


# ----------------------------------------------------------------------------------- selftest

KEY = ('Object(InputEventKey,"resource_local_to_scene":false,"resource_name":"","device":-1,'
       '"window_id":0,"alt_pressed":false,"shift_pressed":false,"ctrl_pressed":false,'
       '"meta_pressed":false,"pressed":false,"keycode":0,"physical_keycode":32,"key_label":0,'
       '"unicode":0,"location":0,"echo":false,"script":null)')


def project_text(name, extra=''):
    return ('; Engine configuration file.\n\nconfig_version=5\n\n[application]\n\n'
            f'config/name="{name}"\nrun/main_scene="res://rooftop_route.tscn"\n'
            'config/features=PackedStringArray("4.7")\n\n'
            '[autoload]\n\nGameState="*res://flow/game_state.gd"\n\n'
            '[input]\n\njump={\n"deadzone": 0.2,\n"events": [' + KEY + '\n]\n}\n' + extra)


SIDE_SCENE = '''[gd_scene format=3]

[ext_resource type="Script" path="res://courier.gd" id="1"]

[sub_resource type="TileSet" id="tiles"]
tile_size = Vector2i(32, 32)

[node name="Route" type="Node2D"]

[node name="Rooftop" type="TileMapLayer" parent="."]
tile_set = SubResource("tiles")

[node name="Courier" type="CharacterBody2D" parent="."]
script = ExtResource("1")

[node name="Shape" type="CollisionShape2D" parent="Courier"]

[node name="Camera" type="Camera2D" parent="Courier"]
'''
SIDE_GD = '''extends CharacterBody2D

func _physics_process(delta: float) -> void:
\tif not is_on_floor():
\t\tvelocity += get_gravity() * delta
\tmove_and_slide()
'''
UNUSED_GD = '''extends Node3D

# A lane runner nobody uses: three lanes, lane_width, shift_lane(). Not counted while a scene
# uses another script.
var lane := 1
var lane_width := 2.0
'''
TOP_SCENE = '''[gd_scene format=3]

[sub_resource type="TileSet" id="tiles"]

[node name="Depot" type="Node2D"]
y_sort_enabled = true

[node name="Floor" type="TileMapLayer" parent="."]
tile_set = SubResource("tiles")

[node name="Courier" type="CharacterBody2D" parent="."]
motion_mode = 1

[node name="Sentry" type="CharacterBody2D" parent="."]
motion_mode = 1
'''
TOP_GD = '''extends CharacterBody2D

func _physics_process(_delta: float) -> void:
\tvelocity = Input.get_vector("move_left", "move_right", "move_up", "move_down") * 120.0
\tmove_and_slide()
'''
BEHIND_SCENE = '''[gd_scene format=3]

[node name="Rooftop" type="Node3D"]

[node name="Courier" type="CharacterBody3D" parent="."]

[node name="Mesh" type="MeshInstance3D" parent="Courier"]

[node name="OrbitCamera" type="Node3D" parent="."]

[node name="SpringArm3D" type="SpringArm3D" parent="OrbitCamera"]

[node name="Camera3D" type="Camera3D" parent="OrbitCamera/SpringArm3D"]

[node name="Agent" type="NavigationAgent3D" parent="Courier"]
'''
FIRST_SCENE = '''[gd_scene format=3]

[node name="Rooftop" type="Node3D"]

[node name="Courier" type="CharacterBody3D" parent="."]

[node name="Head" type="Node3D" parent="Courier"]

[node name="Camera3D" type="Camera3D" parent="Courier/Head"]
'''


def selftest():
    tmp = pathlib.Path(tempfile.mkdtemp(prefix='godot-fingerprint-'))
    failures = []
    try:
        cases = {
            'side': (project_text('Side'), {'rooftop_route.tscn': SIDE_SCENE, 'courier.gd': SIDE_GD,
                                            'lane_runner.gd': UNUSED_GD}),
            'topdown': (project_text('Top'), {'depot.tscn': TOP_SCENE, 'courier.gd': TOP_GD}),
            'behind': (project_text('Behind', '\n[physics]\n\n3d/physics_engine="Jolt Physics"\n'
                                    'common/physics_interpolation=true\n\n[rendering]\n\n'
                                    'renderer/rendering_method="mobile"\n'), {'rooftop.tscn': BEHIND_SCENE}),
            'first': (project_text('First'), {'rooftop.tscn': FIRST_SCENE}),
            'empty': ('', {}),
        }
        expect = {
            'side': {'dimension': '2d', 'view': 'side', 'movement_model': 'free', 'level_unit': 'tile 32x32',
                     'scripts_in_use': 1},
            'topdown': {'dimension': '2d', 'view': 'top-down', 'movement_model': 'free',
                        'level_unit': 'tile 16x16 (the TileSet default)'},
            'behind': {'dimension': '3d', 'view': 'behind', 'movement_model': 'navigation agent',
                       'renderer': 'mobile', 'engine_3d': 'Jolt Physics', 'interpolation': True},
            'first': {'dimension': '3d', 'view': 'first-person', 'projection': 'perspective'},
            'empty': {'dimension': 'unknown', 'view': 'unknown', 'renderer': 'forward_plus'},
        }
        for name, (proj, extra) in cases.items():
            d = tmp / name
            d.mkdir()
            (d / 'project.godot').write_text(proj, encoding='utf-8')
            for rel, text in extra.items():
                (d / rel).write_text(text, encoding='utf-8')
            (d / 'addons' / 'vendor').mkdir(parents=True)
            (d / 'addons' / 'vendor' / 'big.tscn').write_text('[gd_scene format=3]\n\n[node name="X" type="MeshInstance3D"]\n' * 1)
            r = fingerprint(d)
            got = {'dimension': r['dimension']['value'], 'view': r['view']['value'],
                   'movement_model': r['movement_model']['value'], 'level_unit': r['level_unit'],
                   'renderer': r['renderer'], 'engine_3d': r['physics']['engine_3d'],
                   'interpolation': r['physics']['interpolation'], 'projection': r['projection']['value'],
                   'scripts_in_use': r['counts']['scripts_in_use']}
            bad = {k: (got[k], v) for k, v in expect[name].items() if got[k] != v}
            if name != 'empty':
                if r['input_actions'] != ['jump'] or r['autoloads'] != {'GameState': 'res://flow/game_state.gd'}:
                    bad['project'] = (r['input_actions'], r['autoloads'])
                if r['project']['main_scene'] != 'res://rooftop_route.tscn':
                    bad['main_scene'] = r['project']['main_scene']
            print(f'{"ok" if not bad else "FAIL"}: {name}: {got["dimension"]} / {got["view"]} / {got["movement_model"]}'
                  + (f'  wrong: {bad}' if bad else ''))
            if bad:
                failures.append(name)
        for label, argv, want in [('not a project', [str(tmp)], 3), ('bad flag', ['--no-such-flag'], 1),
                                  ('cli', [str(tmp / 'side'), '--indent', '2'], 0)]:
            import subprocess
            r = subprocess.run([sys.executable, '-B', __file__] + argv, capture_output=True, text=True, timeout=60)
            ok = r.returncode == want and (want != 0 or json.loads(r.stdout)['view']['value'] == 'side')
            print(f'{"ok" if ok else "FAIL"}: {label}: exit {r.returncode} (want {want})')
            if not ok:
                failures.append(label)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    if failures:
        print(f'fingerprint: FAIL selftest: {", ".join(failures)}')
        return 1
    print('fingerprint: PASS selftest: 5 projects, 3 command lines')
    return 0


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] == 'selftest':
        argv = ['--selftest'] + argv[1:]
    ap = UsageParser(description=__doc__.split('\n')[0])
    ap.add_argument('project', nargs='?', help='a Godot project folder (holds project.godot)')
    ap.add_argument('--indent', type=int, default=None, help='indent the JSON')
    ap.add_argument('--selftest', action='store_true', help='fingerprint five fixture projects')
    a = ap.parse_args(argv)
    if a.selftest:
        return selftest()
    if not a.project:
        ap.error('a project folder is required (or --selftest)')
    root = pathlib.Path(a.project).resolve()
    if not (root / 'project.godot').is_file():
        print(f'fingerprint: UNVERIFIED {root} has no project.godot')
        return 3
    try:
        result = fingerprint(root)
    except OSError as e:
        print(f'fingerprint: UNVERIFIED cannot read {root}: {e}')
        return 3
    print(json.dumps(result, indent=a.indent))
    return 0


if __name__ == '__main__':
    sys.exit(main())
