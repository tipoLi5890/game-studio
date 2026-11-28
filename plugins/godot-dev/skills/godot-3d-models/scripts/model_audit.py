#!/usr/bin/env python3
"""model_audit.py — import glTF models in a throwaway Godot project, headless, count what Godot
built (triangles, materials, the largest texture side, bones, file size) and check each model
against one row of a 3D budget table, the row's numbers passed as arguments.

  python3 model_audit.py models/parcel_crate.glb --ceiling-tris 12000 --max-materials 2
  python3 model_audit.py models/ --target-tris 7900 --target-tex-px 1024 --json-out /tmp/audit.json
  python3 model_audit.py models/courier.glb                   # report only: no numbers, no budget gates
  blender -b --factory-startup --python-exit-code 1 -P model_audit.py -- --selftest

Arguments are files (.glb, .gltf with its buffers and images beside it) or folders (searched
recursively). The models are copied into a new temp project (never your project), imported once
with the importer's defaults, and counted by `resources/post_import_audit.gd` (its static
`audit()`), the same code that runs as an import script. Counts are as imported: triangles from
each surface's index count, `materials` distinct over the surfaces (`surfaces` is the slot count),
`tex_px` the longest side of the largest texture any of them uses, `bones` the largest skeleton.

The row's columns map to flags: --target-tris and --target-tex-px warn past target x 1.25 and never
fail; --ceiling-tris, --ceiling-tex-px, --max-materials, --max-bones and --max-mb fail when the value
is over the limit. A limit that is absent or 0 is not checked. Every model also has a `loaded` gate:
a model Godot could not import or load fails it, never passes quietly.

Godot: --godot PATH, else $GODOT_BIN (a macOS Godot.app is taken to Contents/MacOS/Godot); with
neither the script exits 3. Every Godot run has a wall-clock timeout and --quit-after, and its
verdict comes from a sentinel line, not from Godot's exit code (it exits 0 after errors).

Output: one line per model, FAIL lines, then `model_audit: PASS|FAIL|UNVERIFIED ...`. --json-out
writes a gate/1 report (`models` holds every count).
Exit: 0 every gate passed; 2 a gate failed (a verdict); 3 harness or IO error (no Godot, no
sentinel, a timeout, a missing file): nothing was verified; 1 usage or refused input, or a failed
selftest. Standard library only; the selftest runs inside Blender (it builds its models with bpy).
"""
import argparse
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import time

HERE = pathlib.Path(__file__).resolve().parent
AUDIT_GD = HERE.parent / 'resources' / 'post_import_audit.gd'
ANSI = re.compile(r'\x1b\[[0-9;]*m')
MARKER = re.compile(r'^\s*(SCRIPT ERROR:|SHADER ERROR:|ERROR:|WARNING:)|handle_crash:|Program crashed with signal')
EXTS = ('.glb', '.gltf')
LIMITS = ('target_tris', 'ceiling_tris', 'target_tex_px', 'ceiling_tex_px', 'max_materials', 'max_bones', 'max_mb')
GATED = (('ceiling_tris', 'tris'), ('ceiling_tex_px', 'tex_px'), ('max_materials', 'materials'),
         ('max_bones', 'bones'), ('max_mb', 'mb'))

RUNNER = '''extends SceneTree

const Audit = preload("res://post_import_audit.gd")


class ErrorTap extends Logger:
	var errors: PackedStringArray = []
	var mutex: Mutex = Mutex.new()

	func _log_error(_function: String, file: String, line: int, code: String, rationale: String,
			_editor_notify: bool, error_type: int, _backtraces: Array[ScriptBacktrace]) -> void:
		mutex.lock()
		errors.append("%d %s:%d %s" % [error_type, file, line, rationale if rationale else code])
		mutex.unlock()


func _initialize() -> void:
	var tap: ErrorTap = ErrorTap.new()
	OS.add_logger(tap)
	var paths: PackedStringArray = OS.get_cmdline_user_args()
	for i: int in paths.size():
		tap.errors.clear()
		var row: Dictionary = {"index": i, "loaded": false}
		var packed: PackedScene = load(paths[i]) as PackedScene
		if packed != null:
			var node: Node = packed.instantiate()
			if node != null:
				row.merge(Audit.audit(node))
				row["loaded"] = true
				node.free()
		row["errors"] = tap.errors.duplicate()
		print("AUDIT_ROW ", JSON.stringify(row))
	OS.remove_logger(tap)
	print("MODEL_AUDIT_DONE ", paths.size())
	quit(0)
'''


class UsageParser(argparse.ArgumentParser):
    def error(self, message):           # a usage error is exit 1; 2 is the verdict
        self.print_usage(sys.stderr)
        self.exit(1, f'{self.prog}: error: {message}\n')


class Harness(Exception):
    """Nothing was verified: exit 3."""


def resolve_godot(flag):
    path = flag or os.environ.get('GODOT_BIN') or None
    if path and path.rstrip('/').endswith('.app') and os.path.isdir(path):
        path = os.path.join(path.rstrip('/'), 'Contents', 'MacOS', 'Godot')
    return path


def run_godot(godot, project, args, timeout):
    """(exit code, output with ANSI stripped); a timeout or a binary that does not start is Harness."""
    cmd = [godot, '--headless', '-l', 'en', '--path', str(project), *args]
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise Harness(f'Godot timed out after {timeout}s: {" ".join(args)}')
    except OSError as e:
        raise Harness(f'Godot did not start: {e}')
    out = r.stdout.decode('utf-8', 'replace') + '\n' + r.stderr.decode('utf-8', 'replace')
    return r.returncode, ANSI.sub('', out)


def gltf_sidecars(path):
    """The relative files a .gltf names (buffers, images); data: URIs need none."""
    doc = json.loads(path.read_text(encoding='utf-8'))
    uris = [b.get('uri') for b in doc.get('buffers', [])] + [i.get('uri') for i in doc.get('images', [])]
    out = []
    for uri in uris:
        if not uri or uri.startswith('data:'):
            continue
        if '://' in uri or uri.startswith('/') or '..' in pathlib.PurePosixPath(uri).parts:
            raise ValueError(f'{path.name}: uri {uri!r} is not a plain relative path')
        out.append(uri)
    return out


def collect(inputs):
    models = []
    for arg in inputs:
        p = pathlib.Path(arg)
        if p.is_dir():
            models += sorted(f for f in p.rglob('*') if f.suffix.lower() in EXTS and f.is_file())
        elif p.is_file():
            if p.suffix.lower() not in EXTS:
                raise ValueError(f'{arg}: not a .glb or .gltf')
            models.append(p)
        else:
            raise FileNotFoundError(arg)
    if not models:
        raise ValueError('no .glb or .gltf found in ' + ' '.join(inputs))
    return models


def mib(path, sidecars):
    total = path.stat().st_size + sum((path.parent / s).stat().st_size for s in sidecars)
    return round(total / 2 ** 20, 3)


def measure(models, godot, timeout, keep=False):
    """Import every model in one temp project and count it. Returns (rows, godot version)."""
    if not godot:
        raise Harness('no Godot: pass --godot PATH or set GODOT_BIN')
    if not AUDIT_GD.is_file():
        raise Harness(f'{AUDIT_GD} is missing')
    try:
        v = subprocess.run([godot, '--version'], capture_output=True, timeout=60)
        version = v.stdout.decode('utf-8', 'replace').strip().splitlines()[-1:] or ['']
    except (OSError, subprocess.TimeoutExpired) as e:
        raise Harness(f'{godot} --version failed: {e}')
    if not re.match(r'^\d+\.\d+', version[0]):
        raise Harness(f'{godot} --version printed {version[0]!r}, not a Godot version')
    proj = pathlib.Path(tempfile.mkdtemp(prefix='godot-model-audit-'))
    try:
        (proj / 'project.godot').write_text('config_version=5\n\n[application]\n\n'
                                           'config/name="GodotModelAudit"\n', encoding='utf-8')
        shutil.copy2(AUDIT_GD, proj / 'post_import_audit.gd')
        (proj / 'audit_runner.gd').write_text(RUNNER, encoding='utf-8')
        rows, res_paths = [], []
        for i, m in enumerate(models):
            sidecars = gltf_sidecars(m) if m.suffix.lower() == '.gltf' else []
            dest = proj / 'models' / f'{i:03d}'
            dest.mkdir(parents=True)
            shutil.copy2(m, dest / m.name)
            for s in sidecars:
                (dest / s).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(m.parent / s, dest / s)
            res = f'res://models/{i:03d}/{m.name}'
            res_paths.append(res)
            rows.append({'path': str(m), 'res': res, 'mb': mib(m, sidecars), 'loaded': False})
        _, out = run_godot(godot, proj, ['--import'], timeout)
        for row in rows:
            row['import_errors'] = [ln.strip() for ln in out.splitlines()
                                    if MARKER.search(ln) and row['res'] in ln]
        _, out = run_godot(godot, proj, ['--quit-after', '600', '-s', 'res://audit_runner.gd', '--', *res_paths],
                           timeout)
        done = re.search(r'^MODEL_AUDIT_DONE (\d+)', out, re.M)
        if not done or int(done.group(1)) != len(rows):
            tail = '\n'.join(out.strip().splitlines()[-8:])
            raise Harness(f'the audit run printed no MODEL_AUDIT_DONE sentinel:\n{tail}')
        for line in re.findall(r'^AUDIT_ROW (\{.*\})\s*$', out, re.M):
            got = json.loads(line)
            row = rows[got.pop('index')]
            row.update(got)
        if keep:
            print(f'kept: {proj}')
        return rows, version[0]
    finally:
        if not keep:
            shutil.rmtree(proj, ignore_errors=True)


def judge(rows, limits):
    """Add gates, warnings and a verdict to each row; return the gate/1 report."""
    budget = {k: v for k, v in limits.items() if v}
    gates_all, warnings_all = [], []
    if not budget:
        warnings_all.append('no budget given: counts reported, only the loaded gate checked')
    for row in rows:
        gates = [{'name': 'loaded', 'value': row['loaded'], 'limit': True, 'pass': bool(row['loaded'])}]
        warnings = list(row.get('import_errors') or []) + list(row.get('errors') or [])
        for limit_key, value_key in GATED:
            limit = budget.get(limit_key)
            if not limit:
                continue
            value = row.get(value_key) if row['loaded'] or value_key == 'mb' else None
            gates.append({'name': limit_key, 'value': value, 'limit': limit,
                          'pass': value is not None and value <= limit})
        for target_key, value_key in (('target_tris', 'tris'), ('target_tex_px', 'tex_px')):
            target = budget.get(target_key)
            if target and row['loaded'] and row.get(value_key, 0) > target * 1.25:
                warnings.append(f'{value_key} {row[value_key]} is over target {target} x 1.25')
        if row.get('non_triangle_surfaces'):
            warnings.append(f'{row["non_triangle_surfaces"]} surfaces are not triangle lists: their triangles are not counted')
        row['gates'], row['warnings'] = gates, warnings
        row['verdict'] = 'green' if all(g['pass'] for g in gates) else 'failed'
        stem = pathlib.Path(row['path']).name
        gates_all += [dict(g, name=f'{stem}.{g["name"]}') for g in gates]
    ok = all(g['pass'] for g in gates_all) and bool(gates_all)
    return {'schema': 'gate/1', 'tool': 'model_audit.py', 'pass': ok, 'verdict': 'green' if ok else 'failed',
            'gates': gates_all, 'warnings': warnings_all, 'budget': budget, 'models': rows, 'count': len(rows)}


def print_report(report):
    for row in report['models']:
        if row['loaded']:
            print(f'{row["path"]}: tris={row["tris"]} surfaces={row["surfaces"]} materials={row["materials"]} '
                  f'tex_px={row["tex_px"]} bones={row["bones"]} mb={row["mb"]} collision_shapes={row["collision_shapes"]} '
                  f'clips={len(row["clips"])} root={row["root_type"]} {row["verdict"]}')
        else:
            print(f'{row["path"]}: not loaded {row["verdict"]}')
        for w in row['warnings']:
            print(f'  WARN {w}')
        for g in row['gates']:
            if not g['pass']:
                print(f'FAIL {row["path"]}: {g["name"]} {g["value"]} > {g["limit"]}' if g['name'] != 'loaded'
                      else f'FAIL {row["path"]}: Godot could not import or load it')
    for w in report['warnings']:
        print(f'WARN {w}')


def audit(inputs, limits, godot, timeout=300, json_out=None, keep=False):
    """The whole command; returns (exit code, report or None)."""
    try:
        models = collect(inputs)
    except FileNotFoundError as e:
        print(f'model_audit: UNVERIFIED no such file or folder: {e}')
        return 3, None
    except ValueError as e:
        print(f'model_audit: refused: {e}')
        return 1, None
    try:
        rows, version = measure(models, godot, timeout, keep)
    except Harness as e:
        print(f'model_audit: UNVERIFIED {e}')
        return 3, None
    report = judge(rows, limits)
    report['godot'] = version
    print_report(report)
    if json_out:
        pathlib.Path(json_out).write_text(json.dumps(report, indent=1) + '\n', encoding='utf-8')
    failed = sum(1 for r in report['models'] if r['verdict'] != 'green')
    word = 'PASS' if report['pass'] else 'FAIL'
    print(f'model_audit: {word} {len(rows)} models, {failed} failed, '
          f'{len(report["gates"])} gates, budget {",".join(report["budget"]) or "none"}')
    return (0 if report['pass'] else 2), report


# ----------------------------------------------------------------------------- selftest

def contract_out(report, case):
    folder = pathlib.Path(os.environ.get('GAME_STUDIO_CONTRACT_OUT') or os.environ.get('UNITY_DEV_CONTRACT_OUT')
                          or os.path.join(tempfile.gettempdir(), 'game-studio-contract-out'))
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f'model_audit__{case}.gate.json'
    path.write_text(json.dumps(report, indent=1) + '\n', encoding='utf-8')
    print(f'selftest-output: {path}')


def blender_fixtures(tmp):
    """A two-material sphere with a 256x128 texture, a five-bone skinned box; returns expected counts."""
    import bpy
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.mesh.primitive_uv_sphere_add(segments=16, ring_count=8, radius=0.5, location=(0, 0, 0.5))
    dome = bpy.context.active_object
    dome.name = 'ParcelDome'
    img = bpy.data.images.new('parcel_label', width=256, height=128)
    img.pixels = [0.9, 0.6, 0.2, 1.0] * (256 * 128)
    img.filepath_raw = str(tmp / 'parcel_label.png')
    img.file_format = 'PNG'
    img.save()
    label = bpy.data.materials.new('ParcelLabel')
    label.use_nodes = True
    node = label.node_tree.nodes.new('ShaderNodeTexImage')
    node.image = img
    label.node_tree.links.new(node.outputs['Color'], label.node_tree.nodes['Principled BSDF'].inputs['Base Color'])
    dome.data.materials.append(label)
    dome.data.materials.append(bpy.data.materials.new('ParcelTape'))
    for i, poly in enumerate(dome.data.polygons):
        poly.material_index = i % 2
    tris = sum(len(p.vertices) - 2 for p in dome.data.polygons)
    bpy.ops.export_scene.gltf(filepath=str(tmp / 'parcel_dome.glb'), export_format='GLB')

    bpy.ops.wm.read_factory_settings(use_empty=True)
    arm_data = bpy.data.armatures.new('SentryRig')
    arm = bpy.data.objects.new('SentryRig', arm_data)
    bpy.context.scene.collection.objects.link(arm)
    bpy.context.view_layer.objects.active = arm
    bpy.ops.object.mode_set(mode='EDIT')
    parent = None
    for i in range(5):
        b = arm_data.edit_bones.new(f'mast_{i}')
        b.head, b.tail = (0, 0, i * 0.3), (0, 0, i * 0.3 + 0.3)
        b.parent = parent
        parent = b
    bpy.ops.object.mode_set(mode='OBJECT')
    bpy.ops.mesh.primitive_cube_add(size=0.4, location=(0, 0, 0.75))
    box = bpy.context.active_object
    box.name = 'SentryMast'
    box.scale = (1, 1, 4)
    bpy.ops.object.transform_apply(scale=True)
    group = box.vertex_groups.new(name='mast_2')
    group.add(list(range(len(box.data.vertices))), 1.0, 'REPLACE')
    box.modifiers.new('Armature', 'ARMATURE').object = arm
    box.parent = arm
    bpy.ops.export_scene.gltf(filepath=str(tmp / 'sentry_mast.glb'), export_format='GLB')
    (tmp / 'broken.glb').write_bytes(b'glTF' + b'\x00' * 40)
    return {'dome_tris': tris, 'rig_bones': 5}


def selftest(godot):
    try:
        import bpy  # noqa: F401
    except ImportError:
        print('model_audit: UNVERIFIED the selftest builds its models with bpy: run it inside Blender '
              '(blender -b --factory-startup --python-exit-code 1 -P model_audit.py -- --selftest)')
        return 3
    if not godot:
        print('model_audit: UNVERIFIED no Godot for the selftest: pass --godot PATH or set GODOT_BIN')
        return 3
    tmp = pathlib.Path(tempfile.mkdtemp(prefix='godot-model-audit-selftest-'))
    checks, failed = [], []

    def check(name, cond, detail=''):
        checks.append(name)
        if not cond:
            failed.append(f'{name} {detail}'.strip())
        print(f'{"ok  " if cond else "FAIL"} {name} {detail}'.rstrip())

    try:
        want = blender_fixtures(tmp)
        dome, mast, broken = str(tmp / 'parcel_dome.glb'), str(tmp / 'sentry_mast.glb'), str(tmp / 'broken.glb')
        none = dict.fromkeys(LIMITS, 0)

        code, rep = audit([dome], none, godot)
        row = rep['models'][0] if rep else {}
        check('report only exits 0', code == 0, f'exit {code}')
        check('triangles as Blender counts them', row.get('tris') == want['dome_tris'],
              f'{row.get("tris")} vs {want["dome_tris"]}')
        check('two materials, two surfaces', row.get('materials') == 2 and row.get('surfaces') == 2,
              f'{row.get("materials")}/{row.get("surfaces")}')
        check('texture side read headless', row.get('tex_px') == 256, f'{row.get("tex_px")}')
        check('no budget is said', bool(rep) and any('no budget' in w for w in rep['warnings']))

        exact = dict(none, ceiling_tris=want['dome_tris'], ceiling_tex_px=256, max_materials=2, max_mb=1)
        code, rep = audit([dome], exact, godot)
        check('limits equal to the counts pass', code == 0 and rep['pass'], f'exit {code}')
        if rep:
            contract_out(rep, 'pass')

        tight = dict(none, ceiling_tris=want['dome_tris'] - 1, max_materials=1, target_tex_px=128)
        code, rep = audit([dome], tight, godot)
        names = {g['name'] for g in rep['models'][0]['gates'] if not g['pass']} if rep else set()
        check('over the ceiling and the material cap fails with 2', code == 2 and names == {'ceiling_tris', 'max_materials'},
              f'exit {code} {sorted(names)}')
        check('over target x 1.25 warns, never fails', bool(rep) and any('over target' in w for w in rep['models'][0]['warnings'])
              and 'target_tex_px' not in names)
        if rep:
            contract_out(rep, 'fail')

        code, rep = audit([mast], dict(none, max_bones=4), godot)
        row = rep['models'][0] if rep else {}
        check('bones counted from the skeleton, max_bones fails', code == 2 and row.get('bones') == want['rig_bones'],
              f'exit {code} bones {row.get("bones")}')

        code, rep = audit([broken], none, godot)
        check('a broken file fails the loaded gate', code == 2 and rep and rep['models'][0]['loaded'] is False,
              f'exit {code}')

        code, _ = audit([str(tmp / 'missing.glb')], none, godot)
        check('a missing file is a harness error', code == 3, f'exit {code}')
        code, _ = audit([str(tmp / 'parcel_label.png')], none, godot)
        check('a non-glTF file is refused', code == 1, f'exit {code}')
        code, _ = audit([dome], none, None)
        check('no Godot is a harness error', code == 3, f'exit {code}')
        try:
            main(['--no-such-flag'])
            usage = 0
        except SystemExit as e:
            usage = e.code
        check('an unknown flag exits 1', usage == 1, f'exit {usage}')

        # the same counts from an import that runs post_import_audit.gd as its import script
        proj = tmp / 'import_script'
        (proj / 'models').mkdir(parents=True)
        (proj / 'project.godot').write_text('config_version=5\n\n[application]\n\nconfig/name="GodotModelAuditImport"\n',
                                           encoding='utf-8')
        shutil.copy2(AUDIT_GD, proj / 'post_import_audit.gd')
        shutil.copy2(dome, proj / 'models' / 'parcel_dome.glb')
        run_godot(godot, proj, ['--import'], 300)
        imp = proj / 'models' / 'parcel_dome.glb.import'
        text = imp.read_text(encoding='utf-8') if imp.is_file() else ''
        old = int(imp.stat().st_mtime) if imp.is_file() else 0
        imp.write_text(text.replace('import_script/path=""', 'import_script/path="res://post_import_audit.gd"'),
                       encoding='utf-8')
        # Godot sees a changed .import by its modification time in whole seconds
        os.utime(imp, (max(time.time(), old + 1.0),) * 2)
        _, out = run_godot(godot, proj, ['--import'], 300)
        m = re.search(r'^IMPORT_AUDIT (\{.*\})\s*$', out, re.M)
        got = json.loads(m.group(1)) if m else {}
        check('as an import script it prints IMPORT_AUDIT with the same counts',
              got.get('tris') == want['dome_tris'] and got.get('materials') == 2
              and got.get('source') == 'res://models/parcel_dome.glb', f'{got or "no line"}')
    except Harness as e:
        check('harness', False, str(e))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print(json.dumps({'selftest': 'pass' if not failed else 'fail', 'checks': len(checks), 'failed': failed}))
    return 0 if not failed else 1


def main(argv=None):
    if argv is None:
        argv = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else sys.argv[1:]
    if argv[:1] == ['selftest']:
        argv = ['--selftest', *argv[1:]]
    ap = UsageParser(prog='model_audit.py', description=__doc__.split('\n')[0])
    ap.add_argument('inputs', nargs='*', help='.glb/.gltf files or folders')
    ap.add_argument('--godot', metavar='PATH', help='the Godot binary (default $GODOT_BIN)')
    for flag in ('--target-tris', '--ceiling-tris', '--target-tex-px', '--ceiling-tex-px', '--max-materials',
                 '--max-bones', '--max-mb'):
        key = flag[2:].replace('-', '_')
        ap.add_argument(flag, dest=key, type=float if key == 'max_mb' else int, default=0, metavar='N',
                        help=f'the row\'s {key}')
    ap.add_argument('--json-out', metavar='FILE', help='write the gate/1 report here')
    ap.add_argument('--timeout', type=int, default=300, help='seconds per Godot run (default 300)')
    ap.add_argument('--keep', action='store_true', help='keep the temp project and print its path')
    ap.add_argument('--selftest', action='store_true')
    a = ap.parse_args(argv)
    godot = resolve_godot(a.godot)
    if a.selftest:
        return selftest(godot)
    if not a.inputs:
        ap.error('give at least one .glb, .gltf or folder')
    limits = {k: getattr(a, k) for k in LIMITS}
    if any(v < 0 for v in limits.values()):
        ap.error('limits are 0 (not checked) or positive')
    code, _ = audit(a.inputs, limits, godot, a.timeout, a.json_out, a.keep)
    return code


if __name__ == '__main__':
    sys.exit(main())
