#!/usr/bin/env python3
"""renderer_check.py — load Environments, materials and spatial shaders under each renderer a game
targets, headless, and report what each renderer refuses or drops.

  python3 renderer_check.py templates/courier_environment.tres --renderer mobile
  python3 renderer_check.py env/rooftop_day.tres shaders/toon.gdshader --renderer forward_plus \\
      --renderer mobile --renderer gl_compatibility
  python3 renderer_check.py --selftest

For each renderer (rendering/renderer/rendering_method: forward_plus, mobile, gl_compatibility;
default all three) the files are copied into a new temp project set to it, loaded, and put to use:
an Environment on a WorldEnvironment, a Shader on a ShaderMaterial on a mesh, a Material on a mesh.
A `Logger` collects every error and warning per file. The dummy renderer of a headless run still
compiles the shader language and still warns when an Environment enables an effect the renderer
does not have (SSAO on Mobile; SSIL, SSR, SDFGI, volumetric fog off Forward+). It draws nothing:
pixels, GPU pipeline compilation and frame cost are not checked here.

Godot: --godot PATH, else $GODOT_BIN (a macOS Godot.app is taken to Contents/MacOS/Godot). Every
run has a wall-clock timeout and --quit-after; the verdict comes from the sentinel and the collected
lines, never from Godot's exit code.
Exit: 0 every file loaded clean under every renderer; 2 a file failed to load, or printed an error
or warning under a renderer (each on a FAIL line); 3 harness (no Godot, no sentinel, a timeout, a
missing file); 1 usage, or a failed selftest. Standard library only.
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

HERE = pathlib.Path(__file__).resolve().parent
SKILL = HERE.parent
RENDERERS = ('forward_plus', 'mobile', 'gl_compatibility')
EXTS = ('.tres', '.res', '.gdshader')
ANSI = re.compile(r'\x1b\[[0-9;]*m')

RUNNER = '''extends SceneTree


class ErrorTap extends Logger:
	var lines: PackedStringArray = []
	var mutex: Mutex = Mutex.new()

	func _log_error(_function: String, file: String, line: int, code: String, rationale: String,
			_editor_notify: bool, error_type: int, _backtraces: Array[ScriptBacktrace]) -> void:
		mutex.lock()
		lines.append("%s %s" % [["ERROR", "WARNING", "SCRIPT ERROR", "SHADER ERROR"][clampi(error_type, 0, 3)],
			rationale if rationale else code])
		mutex.unlock()


func _initialize() -> void:
	var tap: ErrorTap = ErrorTap.new()
	OS.add_logger(tap)
	print("RENDERER ", RenderingServer.get_current_rendering_method())
	for path: String in OS.get_cmdline_user_args():
		tap.lines.clear()
		var res: Resource = load(path)
		var kind: String = res.get_class() if res != null else "null"
		if res is Environment:
			var world: WorldEnvironment = WorldEnvironment.new()
			world.environment = res
			root.add_child(world)
			world.free()
		elif res is Shader or res is Material:
			var mat: Material = res if res is Material else ShaderMaterial.new()
			if res is Shader:
				(mat as ShaderMaterial).shader = res
			var mesh: MeshInstance3D = MeshInstance3D.new()
			mesh.mesh = BoxMesh.new()
			mesh.material_override = mat
			root.add_child(mesh)
			mesh.free()
		print("CHECKED ", JSON.stringify({"path": path, "class": kind, "lines": tap.lines}))
	OS.remove_logger(tap)
	print("RENDERER_CHECK_DONE")
	quit(0)
'''


class UsageParser(argparse.ArgumentParser):
    def error(self, message):           # a usage error is exit 1; 2 is the verdict
        self.print_usage(sys.stderr)
        self.exit(1, f'{self.prog}: error: {message}\n')


def resolve_godot(flag):
    path = flag or os.environ.get('GODOT_BIN') or None
    if path and path.rstrip('/').endswith('.app') and os.path.isdir(path):
        path = os.path.join(path.rstrip('/'), 'Contents', 'MacOS', 'Godot')
    return path


def check_one(godot, files, renderer, timeout):
    """{path: {'class', 'lines'}} for one renderer; raises RuntimeError when nothing was verified."""
    proj = pathlib.Path(tempfile.mkdtemp(prefix=f'godot-renderer-check-{renderer}-'))
    try:
        (proj / 'project.godot').write_text(
            'config_version=5\n\n[application]\n\nconfig/name="GodotRendererCheck"\n\n'
            f'[rendering]\n\nrenderer/rendering_method="{renderer}"\n', encoding='utf-8')
        (proj / 'renderer_check_run.gd').write_text(RUNNER, encoding='utf-8')
        res_paths = {}
        for i, f in enumerate(files):
            dest = proj / 'files' / f'{i:03d}'
            dest.mkdir(parents=True)
            shutil.copy2(f, dest / f.name)
            res_paths[f'res://files/{i:03d}/{f.name}'] = f
        try:
            r = subprocess.run([godot, '--headless', '-l', 'en', '--path', str(proj), '--quit-after', '300',
                                '-s', 'res://renderer_check_run.gd', '--', *res_paths], capture_output=True,
                               timeout=timeout)
        except subprocess.TimeoutExpired:
            raise RuntimeError(f'{renderer}: Godot timed out after {timeout}s')
        except OSError as e:
            raise RuntimeError(f'Godot did not start: {e}')
        out = ANSI.sub('', r.stdout.decode('utf-8', 'replace') + '\n' + r.stderr.decode('utf-8', 'replace'))
    finally:
        shutil.rmtree(proj, ignore_errors=True)
    m = re.search(r'^RENDERER (\S+)', out, re.M)
    if not re.search(r'^RENDERER_CHECK_DONE', out, re.M) or not m:
        raise RuntimeError(f'{renderer}: no RENDERER_CHECK_DONE sentinel:\n' + '\n'.join(out.strip().splitlines()[-8:]))
    if m.group(1) != renderer:
        raise RuntimeError(f'asked for {renderer}, Godot ran {m.group(1)}')
    found = {}
    for line in re.findall(r'^CHECKED (\{.*\})\s*$', out, re.M):
        row = json.loads(line)
        found[str(res_paths[row['path']])] = {'class': row['class'], 'lines': row['lines']}
    return found


def check(files, renderers, godot, timeout=300, json_out=None):
    """The whole command; returns (exit code, report or None)."""
    if not godot:
        print('renderer_check: UNVERIFIED no Godot: pass --godot PATH or set GODOT_BIN')
        return 3, None
    paths = []
    for f in files:
        p = pathlib.Path(f)
        if not p.is_file():
            print(f'renderer_check: UNVERIFIED no such file: {f}')
            return 3, None
        if p.suffix.lower() not in EXTS:
            print(f'renderer_check: refused: {f} is not a .tres, .res or .gdshader')
            return 1, None
        paths.append(p)
    report, fails = {}, []
    try:
        for renderer in renderers:
            found = check_one(godot, paths, renderer, timeout)
            report[renderer] = found
            for p in paths:
                row = found.get(str(p))
                if row is None or row['class'] == 'null':
                    fails.append(f'{renderer}: {p} did not load')
                    continue
                for line in row['lines']:
                    fails.append(f'{renderer}: {p}: {line}')
    except RuntimeError as e:
        print(f'renderer_check: UNVERIFIED {e}')
        return 3, None
    for renderer in renderers:
        clean = sum(1 for p in paths if report[renderer].get(str(p), {}).get('lines') == []
                    and report[renderer].get(str(p), {}).get('class') not in (None, 'null'))
        print(f'{renderer}: {clean} of {len(paths)} files clean')
    for f in fails:
        print(f'FAIL {f}')
    if json_out:
        pathlib.Path(json_out).write_text(json.dumps({'renderers': report, 'fails': fails}, indent=1) + '\n',
                                          encoding='utf-8')
    print(f'renderer_check: {"FAIL" if fails else "PASS"} {len(paths)} files x {len(renderers)} renderers, '
          f'{len(fails)} problems')
    return (2 if fails else 0), report


# ----------------------------------------------------------------------------- selftest

BROKEN_SHADER = '''shader_type spatial;

void fragment() {
	ALBEDO = vec3(1.0) + vec2(0.5);
}
'''

SDFGI_ENV = '''[gd_resource type="Environment" format=3]

[resource]
sdfgi_enabled = true
'''


def selftest(godot):
    if not godot:
        print('renderer_check: UNVERIFIED no Godot for the selftest: pass --godot PATH or set GODOT_BIN')
        return 3
    tmp = pathlib.Path(tempfile.mkdtemp(prefix='godot-renderer-check-selftest-'))
    failed = []

    def ok(name, cond, detail=''):
        if not cond:
            failed.append(f'{name} {detail}'.strip())
        print(f'{"ok  " if cond else "FAIL"} {name} {detail}'.rstrip())

    try:
        env = SKILL / 'templates' / 'courier_environment.tres'
        toon = SKILL / 'resources' / 'toon.gdshader'
        (tmp / 'broken.gdshader').write_text(BROKEN_SHADER, encoding='utf-8')
        (tmp / 'sdfgi_env.tres').write_text(SDFGI_ENV, encoding='utf-8')
        (tmp / 'notes.txt').write_text('x', encoding='utf-8')
        code, rep = check([str(env), str(toon)], ['forward_plus'], godot)
        ok('the courier environment and the toon shader are clean on Forward+', code == 0, f'exit {code}')
        code, rep = check([str(env)], ['mobile'], godot)
        lines = rep['mobile'][str(env)]['lines'] if rep else []
        ok('Mobile drops the environment\'s SSAO (exit 2)', code == 2 and any('SSAO' in ln for ln in lines), str(lines))
        code, rep = check([str(toon)], list(RENDERERS), godot)
        ok('the toon shader compiles under all three renderers', code == 0, f'exit {code}')
        code, rep = check([str(tmp / 'sdfgi_env.tres')], ['gl_compatibility'], godot)
        lines = rep['gl_compatibility'][str(tmp / 'sdfgi_env.tres')]['lines'] if rep else []
        ok('Compatibility drops SDFGI (exit 2)', code == 2 and any('SDFGI' in ln for ln in lines), str(lines))
        code, rep = check([str(tmp / 'broken.gdshader')], ['forward_plus'], godot)
        lines = rep['forward_plus'][str(tmp / 'broken.gdshader')]['lines'] if rep else []
        ok('a shader error is caught headless (exit 2)', code == 2 and any('SHADER ERROR' in ln for ln in lines),
           str(lines))
        code, _ = check([str(tmp / 'missing.tres')], ['forward_plus'], godot)
        ok('a missing file is a harness error', code == 3, f'exit {code}')
        code, _ = check([str(tmp / 'notes.txt')], ['forward_plus'], godot)
        ok('a file of another kind is refused', code == 1, f'exit {code}')
        code, _ = check([str(env)], ['forward_plus'], None)
        ok('no Godot is a harness error', code == 3, f'exit {code}')
        try:
            main(['--no-such-flag'])
            usage = 0
        except SystemExit as e:
            usage = e.code
        ok('an unknown flag exits 1', usage == 1, f'exit {usage}')
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print(json.dumps({'selftest': 'pass' if not failed else 'fail', 'failed': failed}))
    return 0 if not failed else 1


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ['selftest']:
        argv = ['--selftest', *argv[1:]]
    ap = UsageParser(prog='renderer_check.py', description=__doc__.split('\n')[0])
    ap.add_argument('files', nargs='*', help='.tres/.res Environments or materials, .gdshader files')
    ap.add_argument('--renderer', action='append', choices=RENDERERS,
                    help='a rendering method to check under (repeat; default all three)')
    ap.add_argument('--json-out', metavar='FILE')
    ap.add_argument('--timeout', type=int, default=300, help='seconds per Godot run (default 300)')
    ap.add_argument('--godot', metavar='PATH', help='the Godot binary (default $GODOT_BIN)')
    ap.add_argument('--selftest', action='store_true')
    a = ap.parse_args(argv)
    godot = resolve_godot(a.godot)
    if a.selftest:
        return selftest(godot)
    if not a.files:
        ap.error('give at least one file')
    code, _ = check(a.files, a.renderer or list(RENDERERS), godot, a.timeout, a.json_out)
    return code


if __name__ == '__main__':
    sys.exit(main())
