#!/usr/bin/env python3
"""godot_verify.py — the headless gate for a Godot project: import, load everything, run scenes.

Godot exits 0 after parse errors, runtime errors, broken shaders, missing resources and failed
autoloads, so this gate never reads Godot's exit code as a verdict. Each run must print its own
sentinel line and no marker line (SCRIPT ERROR:, SHADER ERROR:, ERROR:, WARNING:, a crash banner).

  godot_verify.py PROJECT                         # import, load every file, run the main scene 60 frames
  godot_verify.py PROJECT --scene res://depot.tscn --scene res://rooftop_route.tscn --frames 120
  godot_verify.py PROJECT --copy                  # verify a throwaway copy; the project is not touched
  godot_verify.py PROJECT --allow-warnings        # WARNING: lines are reported, not failed
  godot_verify.py PROJECT --exclude res://addons/ --timeout 600
  godot_verify.py --selftest                      # needs GODOT_BIN (or --godot PATH)

The binary is --godot PATH, else $GODOT_BIN (a macOS Godot.app is taken to Contents/MacOS/Godot);
with neither the verdict is UNVERIFIED. It is never guessed.

Gate order, every run headless with -l en, a wall-clock --timeout and a --quit-after backstop:
  1. --version must print a version.
  2. --import once: writes .godot/ and the class cache class_name needs; in place it also writes
     the .uid and .import files the editor would (use --copy to keep the folder untouched).
  3. resources/verify_loader.gd by -s: every .gd .tscn .scn .tres .res .gdshader under res://
     (not .godot/, dot-folders, folders with .gdignore or their own project.godot) loaded in the
     project context, scenes instantiated and freed, shaders compiled; one line per file.
  4. resources/scene_runner.gd by -s: each scene (the main scene by default) as the current
     scene for --frames frames at --fixed-fps.
The two .gd files are copied to a temp folder and run from there, never written into the project.

Precedence per run: a marker from the project is FAIL (even with no sentinel, even after a
timeout); a marker in this tool's own loader or runner is UNVERIFIED; else a timeout or a missing
sentinel is UNVERIFIED; else the run passed. Headless runs render nothing: pixels, the GPU shader
back-end and audio output are never checked, and the NOTE line before the verdict says so.

The last line is `godot-verify: PASS|FAIL|UNVERIFIED <summary>`.
Exit codes: 0 PASS, 2 FAIL (each problem on a FAIL line above), 3 UNVERIFIED (no binary, a
binary that does not run, a timeout, a missing sentinel), 1 a usage error or refused input (the
folder has no project.godot). Standard library only.
"""
import argparse
import os
import pathlib
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time

HERE = pathlib.Path(__file__).resolve().parent
RESOURCES = HERE.parent / 'resources'
TOOL = 'godot-verify'
LOADABLE = ('.gd', '.tscn', '.scn', '.tres', '.res', '.gdshader')
MARKER = re.compile(r'^\s*(SCRIPT ERROR:|SHADER ERROR:|ERROR:|WARNING:)|handle_crash:|Program crashed with signal')
WARNING_LINE = re.compile(r'^\s*WARNING:')
ANSI = re.compile(r'\x1b\[[0-9;]*[A-Za-z]')
VERSION = re.compile(r'^(\d+)\.(\d+)(?:\.\d+)?\.\w+')


class UsageParser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        self.exit(1, f'{self.prog}: error: {message}\n')


class Verdict(Exception):
    def __init__(self, word, text, code):
        super().__init__(text)
        self.word, self.text, self.code = word, text, code


def resolve_godot(flag):
    path = flag or os.environ.get('GODOT_BIN') or None
    if path and path.rstrip('/').endswith('.app') and os.path.isdir(path):
        path = os.path.join(path.rstrip('/'), 'Contents', 'MacOS', 'Godot')
    return path


def strip(raw):
    return ANSI.sub('', (raw or b'').decode('utf-8', 'replace'))


class Run:
    """One Godot process: exit code (None after a timeout), both streams, wall time."""

    def __init__(self, cmd, cwd, timeout):
        t0 = time.monotonic()
        self.timed_out = False
        try:
            r = subprocess.run(cmd, cwd=cwd, capture_output=True, timeout=timeout)
            self.code, self.out, self.err = r.returncode, strip(r.stdout), strip(r.stderr)
        except subprocess.TimeoutExpired as e:
            self.code, self.out, self.err, self.timed_out = None, strip(e.stdout), strip(e.stderr), True
        except OSError as e:
            raise Verdict('UNVERIFIED', f'{cmd[0]} did not start: {e}', 3)
        self.took = time.monotonic() - t0

    def markers(self):
        """Marker lines from both streams, each with the `at:` line after it, in order, once."""
        found = []
        for text in (self.err, self.out):
            lines = text.splitlines()
            for i, line in enumerate(lines):
                if MARKER.search(line):
                    nxt = lines[i + 1].strip() if i + 1 < len(lines) else ''
                    item = line.strip() + (f' ({nxt})' if nxt.startswith('at:') else '')
                    if item not in found:
                        found.append(item)
        return found


class Gate:
    def __init__(self, godot, project, args, tool_dir):
        self.godot, self.project, self.a, self.tool_dir = godot, project, args, tool_dir
        self.problems, self.notes, self.unverified = [], [], []
        self.seen = set()

    def say(self, msg):
        print(msg, flush=True)

    def run(self, extra, label):
        cmd = [self.godot, '--headless', '-l', 'en', '--path', str(self.project)] + extra
        r = Run(cmd, self.tool_dir, self.a.timeout)
        state = 'timed out' if r.timed_out else f'exit {r.code}'
        self.say(f'run {label}: {state}, {r.took:.1f}s, {len(r.markers())} marker lines')
        return r

    def judge(self, r, label, sentinel=None, claimed=''):
        """Apply the precedence to one run. Returns the sentinel match (True when the run has no
        sentinel of its own, as --import), or None. A marker whose text is in `claimed` (the
        loader's per-file lines) is already reported there and is not repeated."""
        ours, theirs = [], []
        for m in r.markers():
            if str(self.tool_dir) in m:
                ours.append(m)
            elif not (claimed and m.split(' (at: ')[0] in claimed):
                theirs.append(m)
        if self.a.allow_warnings:
            for m in [m for m in theirs if WARNING_LINE.match(m)]:
                theirs.remove(m)
                self.notes.append(f'{label}: {m}')
        for m in theirs:
            if m not in self.seen:
                self.seen.add(m)
                self.problems.append(f'{label}: {m}')
        done = re.search(sentinel, r.out, re.M) if sentinel else True
        if theirs:
            if r.timed_out:
                self.problems.append(f'{label}: also timed out after {self.a.timeout}s')
            return done
        if ours:
            self.unverified.append(f'{label}: the gate\'s own script failed: {ours[0]}')
        elif r.timed_out:
            self.unverified.append(f'{label}: timed out after {self.a.timeout}s (a hang, or raise --timeout)')
        elif not done:
            self.unverified.append(f'{label}: exit {r.code} without the sentinel line; nothing was verified')
        return done if not ours else None


def project_files(project, excludes):
    """res:// paths of every loadable file, skipping what the editor's own scan skips."""
    out = []
    for dirpath, dirnames, filenames in os.walk(project):
        here = pathlib.Path(dirpath)
        keep = []
        for d in sorted(dirnames):
            sub = here / d
            if d.startswith('.') or (sub / '.gdignore').exists() or (sub / 'project.godot').exists():
                continue
            keep.append(d)
        dirnames[:] = keep
        for f in sorted(filenames):
            if f.startswith('.') or not f.endswith(LOADABLE):
                continue
            res = 'res://' + (here / f).relative_to(project).as_posix()
            if not any(res.startswith(x) for x in excludes):
                out.append(res)
    return out


def main_scene(project):
    """run/main_scene from project.godot's [application] section, or None."""
    section = None
    for line in (project / 'project.godot').read_text(encoding='utf-8', errors='replace').splitlines():
        s = line.strip()
        if s.startswith('[') and s.endswith(']'):
            section = s[1:-1]
        elif section == 'application' and s.startswith('run/main_scene='):
            value = s.split('=', 1)[1].strip().strip('"')
            return value or None
    return None


def as_res(project, value):
    if value.startswith(('res://', 'uid://')):
        return value
    p = pathlib.Path(value)
    p = p if p.is_absolute() else project / p
    try:
        return 'res://' + p.resolve().relative_to(project.resolve()).as_posix()
    except ValueError:
        raise Verdict('REFUSED', f'--scene {value} is not inside {project}', 1)


def verify(a):
    godot = resolve_godot(a.godot)
    if not godot:
        raise Verdict('UNVERIFIED', 'no Godot binary: pass --godot PATH or set GODOT_BIN', 3)
    if not (os.path.isfile(godot) or shutil.which(godot)):
        raise Verdict('UNVERIFIED', f'{godot} is not an executable', 3)
    source = pathlib.Path(a.project).resolve()
    if not (source / 'project.godot').is_file():
        raise Verdict('REFUSED', f'{source} has no project.godot', 1)

    tool_dir = pathlib.Path(tempfile.mkdtemp(prefix='godot-verify-')).resolve()
    try:
        r = Run([godot, '--version'], tool_dir, 60)
        lines = r.out.strip().splitlines()
        version = lines[-1].strip() if lines else ''
        if r.timed_out or r.code != 0 or not VERSION.match(version):
            raise Verdict('UNVERIFIED', f'{godot} --version printed {version[:80]!r} (exit {r.code}), '
                          'not a Godot version', 3)
        for name in ('verify_loader.gd', 'scene_runner.gd'):
            shutil.copyfile(RESOURCES / name, tool_dir / name)
        project = source
        if a.copy:
            project = tool_dir / 'project'
            shutil.copytree(source, project, ignore=shutil.ignore_patterns('.godot'))
        gate = Gate(godot, project, a, tool_dir)
        gate.say(f'{TOOL}: Godot {version}; project {source}' + (f' (verified as a copy in {project})' if a.copy else ''))
        try:
            return run_stages(gate, source, project)
        finally:
            for n in gate.notes:
                gate.say(f'NOTE {n}')
    finally:
        shutil.rmtree(tool_dir, ignore_errors=True)


def run_stages(gate, source, project):
    a = gate.a
    excludes = [as_res(source, x) if x.endswith(LOADABLE) else as_res(source, x).rstrip('/') + '/'
                for x in a.exclude]
    stages = []

    # import
    r = gate.run(['--import'], 'import')
    gate.judge(r, 'import')                # --import prints no sentinel of its own; it must exit by itself
    if not r.timed_out and r.code not in (0, None) and not gate.problems:
        gate.unverified.append(f'import: exit {r.code}')
    if not r.timed_out and not (project / '.godot').is_dir():
        gate.unverified.append('import: no .godot/ folder afterwards; the editor did not scan the project')
    if gate.unverified:
        return finish(gate, 'import', stages)
    stages.append('import')

    # load
    files = project_files(project, excludes)
    listing = gate.tool_dir / 'load.txt'
    listing.write_text('\n'.join(files) + '\n', encoding='utf-8')
    r = gate.run(['--quit-after', '300', '-s', str(gate.tool_dir / 'verify_loader.gd'), '--', str(listing)], 'load')
    reported = re.findall(r'^GODOT_VERIFY_LOAD (OK|BAD) (\S+)', r.out, re.M)
    bad = re.findall(r'^GODOT_VERIFY_LOAD BAD (\S+) :: (.*)$', r.out, re.M)
    for path, why in bad:
        gate.problems.append(f'load {path}: {why.strip()}')
    done = gate.judge(r, 'load', r'^GODOT_VERIFY_DONE stage=load status=ran files=(\d+) bad=(\d+)\s*$',
                      claimed='\n'.join(why for _, why in bad))
    if done and (int(done.group(1)) != len(files) or len(reported) != len(files)):
        gate.unverified.append(f'load: {len(reported)} of {len(files)} files reported')
    counts = {}
    for f in files:
        ext = pathlib.PurePosixPath(f).suffix
        counts[ext] = counts.get(ext, 0) + 1
    gate.loaded = f'{len(files)} files loaded ({", ".join(f"{n} {t}" for t, n in sorted(counts.items())) or "none"})'
    if gate.unverified:
        return finish(gate, 'load', stages)
    stages.append('load')

    # scenes
    scenes = [as_res(source, s) for s in a.scene]
    if not scenes and not a.no_main_scene:
        main = main_scene(project)
        if main:
            scenes = [main]
        else:
            gate.notes.append('no scene run: project.godot names no run/main_scene; pass --scene')
    gate.ran = []
    backstop = a.frames + 300
    for scene in scenes:
        extra = ['--quit-after', str(backstop)]
        if a.fixed_fps > 0:
            extra += ['--fixed-fps', str(a.fixed_fps)]
        extra += ['-s', str(gate.tool_dir / 'scene_runner.gd'), '--', scene, str(a.frames)]
        label = f'scene {scene}'
        r = gate.run(extra, label)
        done = gate.judge(r, label, r'^GODOT_VERIFY_DONE stage=scene status=(\S+) frames=(\d+)/(\d+) path=(.*)$')
        if done:
            status, seen = done.group(1), int(done.group(2))
            if status == 'ran' and seen == a.frames:
                gate.ran.append(scene)
            elif status == 'quit-early':
                gate.problems.append(f'{label}: the scene quit the tree after {seen} of {a.frames} frames '
                                     '(run fewer --frames, or verify a scene that does not quit)')
            elif status in ('not-a-scene', 'not-instantiated'):
                gate.problems.append(f'{label}: {status.replace("-", " ")}')
            else:
                gate.unverified.append(f'{label}: the runner reported {status}')
        if gate.unverified:
            return finish(gate, f'scene {scene}', stages)
    if scenes:
        stages.append('scenes')
    return finish(gate, None, stages)


def finish(gate, stopped, stages):
    loaded = getattr(gate, 'loaded', 'nothing loaded')
    ran = getattr(gate, 'ran', [])
    gate.say('NOTE headless renders nothing: pixels, the GPU shader back-end and audio output were not checked')
    summary = (f'{loaded}, {len(ran)} scene{"s" if len(ran) != 1 else ""} run {gate.a.frames} frames; '
               f'stages {"+".join(stages) or "none"}')
    if gate.problems:
        for p in gate.problems:
            gate.say(f'FAIL {p}')
        n = len(gate.problems)
        raise Verdict('FAIL', f'{n} problem{"s" if n != 1 else ""}; {summary}' +
                      (f'; stopped at {stopped}' if stopped else ''), 2)
    if gate.unverified:
        for u in gate.unverified:
            gate.say(f'UNVERIFIED {u}')
        raise Verdict('UNVERIFIED', f'{gate.unverified[0]}; {summary}', 3)
    raise Verdict('PASS', summary, 0)


# ---------------------------------------------------------------------------------- selftest

PROJECT = '''config_version=5

[application]

config/name="GodotVerifySelftest"
run/main_scene="res://depot.tscn"
{extra}'''

DEPOT_TSCN = '''[gd_scene format=3]

[ext_resource type="Script" path="res://courier.gd" id="1"]
[ext_resource type="Shader" path="res://parcel_glow.gdshader" id="2"]

[sub_resource type="ShaderMaterial" id="3"]
shader = ExtResource("2")

[node name="Depot" type="Node2D"]

[node name="Courier" type="Node2D" parent="."]
material = SubResource("3")
script = ExtResource("1")
'''

COURIER_GD = '''extends Node2D

const RouteMath = preload("route_math.gd")

var parcels: int = 0


func _ready() -> void:
\tparcels = RouteMath.parcels_for(3)
\tGameState.deliveries += 1
\tprint("COURIER_READY ", parcels)
'''

ROUTE_MATH_GD = '''class_name RouteMathSelftest
extends RefCounted


static func parcels_for(stops: int) -> int:
\treturn stops * 2
'''

USES_CLASS_GD = '''extends RefCounted


func total() -> int:
\treturn RouteMathSelftest.parcels_for(1)
'''

GAME_STATE_GD = '''extends Node

var deliveries: int = 0
'''

GOOD_SHADER = '''shader_type canvas_item;

void fragment() {
\tCOLOR = vec4(1.0, 0.8, 0.2, 1.0);
}
'''

BAD_SHADER = '''shader_type canvas_item;

void fragment() {
\tCOLOR = vec4(1.0) + no_such_function();
}
'''

PARCEL_TRES = '''[gd_resource type="Curve" format=3]

[resource]
'''


def write(root, files):
    for rel, text in files.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding='utf-8')


def good_files(autoload=True):
    extra = '\n[autoload]\n\nGameState="*res://game_state.gd"\n' if autoload else ''
    return {
        'project.godot': PROJECT.format(extra=extra),
        'depot.tscn': DEPOT_TSCN,
        'courier.gd': COURIER_GD,
        'route_math.gd': ROUTE_MATH_GD,
        'uses_class.gd': USES_CLASS_GD,
        'game_state.gd': GAME_STATE_GD,
        'parcel_glow.gdshader': GOOD_SHADER,
        'data/parcel_curve.tres': PARCEL_TRES,
        'ignored/.gdignore': '',
        'ignored/broken.gd': 'extends Node\nvar x: int = \n',
    }


def case_files(name):
    f = good_files()
    if name == 'parse-error':
        f['uses_class.gd'] = 'extends RefCounted\n\nfunc total() -> int:\n\tvar x: int = \n\treturn x\n'
    elif name == 'runtime-error':
        f['courier.gd'] = COURIER_GD.replace('\tprint("COURIER_READY ", parcels)',
                                             '\tvar sentry: Node = null\n\tsentry.get_name()')
    elif name == 'missing-resource':
        f['depot.tscn'] = DEPOT_TSCN.replace(
            '[ext_resource type="Shader" path="res://parcel_glow.gdshader" id="2"]',
            '[ext_resource type="Shader" path="res://parcel_glow.gdshader" id="2"]\n'
            '[ext_resource type="Texture2D" path="res://missing_parcel.png" id="4"]').replace(
            'script = ExtResource("1")', 'script = ExtResource("1")\n\n[node name="Parcel" type="Sprite2D" '
            'parent="."]\ntexture = ExtResource("4")')
    elif name == 'broken-shader':
        f['gate_glow.gdshader'] = BAD_SHADER        # used by no scene: only the loader compiles it
    elif name == 'missing-autoload':
        f['project.godot'] = PROJECT.format(extra='\n[autoload]\n\nGameState="*res://game_state.gd"\n'
                                                  'RouteState="*res://route_state.gd"\n')
    elif name == 'hang':
        f['courier.gd'] = COURIER_GD.replace('\tprint("COURIER_READY ", parcels)',
                                             '\twhile parcels > 0:\n\t\tOS.delay_msec(5)')
    elif name == 'warning':
        f['courier.gd'] = COURIER_GD.replace('\tprint("COURIER_READY ", parcels)',
                                             '\tpush_warning("parcel count is low")')
    elif name == 'quits-early':
        f['courier.gd'] = COURIER_GD.replace('\tprint("COURIER_READY ", parcels)', '\tget_tree().quit()')
    return f


FAKE = '''#!{python}
import os, sys
args = sys.argv[1:]
if args == ['--version']:
    print({version!r})
    sys.exit(0)
if '--import' in args:
    os.makedirs(os.path.join(args[args.index('--path') + 1], '.godot'), exist_ok=True)
{body}
sys.exit(0)
'''


STRICT_GD = '''extends SceneTree

func _initialize() -> void:
\tvar n: int = 0
\tfor p: Dictionary in ProjectSettings.get_property_list():
\t\tvar name: String = p["name"]
\t\tif name.begins_with("debug/gdscript/warnings/") and p["type"] == TYPE_INT:
\t\t\tProjectSettings.set_setting(name, 2)
\t\t\tn += 1
\tProjectSettings.save()
\tprint("STRICT_DONE ", n)
\tquit(0)
'''


def make_strict(godot, project):
    """Raise every GDScript warning to an error in project.godot, using the engine's own list."""
    (project / 'make_strict.gd').write_text(STRICT_GD, encoding='utf-8')
    r = subprocess.run([godot, '--headless', '-l', 'en', '--path', str(project), '--quit-after', '30',
                        '-s', 'res://make_strict.gd'], capture_output=True, text=True, timeout=120, cwd=project)
    (project / 'make_strict.gd').unlink()
    m = re.search(r'^STRICT_DONE (\d+)', r.stdout, re.M)
    return int(m.group(1)) if m else 0


def fake_binary(root, name, version='4.7.2.stable.official.fake', body=''):
    p = root / name
    p.write_text(FAKE.format(python=sys.executable, version=version, body=body), encoding='utf-8')
    p.chmod(p.stat().st_mode | stat.S_IXUSR)
    return str(p)


def selftest(argv):
    godot = resolve_godot(next((argv[i + 1] for i, x in enumerate(argv[:-1]) if x == '--godot'), None))
    if not godot:
        print('selftest: no Godot binary (set GODOT_BIN or pass --godot PATH)')
        return 3
    me = [sys.executable, str(pathlib.Path(__file__).resolve())]
    root = pathlib.Path(tempfile.mkdtemp(prefix='godot-verify-selftest-'))
    failures = []

    def check(label, project, extra, want_code, want_text=(), env_godot=godot):
        cmd = me + [str(project)] + extra + ['--godot', env_godot]
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=240)
            out = r.stdout + r.stderr
            code = r.returncode
        except subprocess.TimeoutExpired:
            out, code = '', 'timeout'
        last = out.strip().splitlines()[-1] if out.strip() else ''
        ok = code == want_code and last.startswith(f'{TOOL}: ') and all(t in out for t in want_text)
        print(f'{"ok  " if ok else "FAIL"} {label}: exit {code}, {last}')
        if not ok:
            failures.append(label)
            print('     ' + '\n     '.join(out.strip().splitlines()[-14:]))
        return out

    try:
        cases = [
            ('good', [], 0, ['PASS', '7 files loaded', '1 scene run', 'run import: exit 0']),
            ('parse-error', [], 2, ['FAIL load res://uses_class.gd', 'Parse Error', 'run load: exit 0']),
            ('runtime-error', [], 2, ["FAIL scene res://depot.tscn: SCRIPT ERROR: Cannot call method 'get_name'",
                                      'run scene res://depot.tscn: exit 0']),
            ('missing-resource', [], 2, ['missing_parcel.png']),
            ('broken-shader', [], 2, ['FAIL load res://gate_glow.gdshader', 'SHADER ERROR']),
            ('missing-autoload', [], 2, ['route_state.gd']),
            ('warning', [], 2, ['WARNING: parcel count is low']),
            ('warning', ['--allow-warnings'], 0, ['NOTE scene res://depot.tscn: WARNING: parcel count is low', 'PASS']),
            ('quits-early', [], 2, ['the scene quit the tree after']),
            ('hang', ['--timeout', '12'], 3, ['UNVERIFIED scene res://depot.tscn: timed out after 12s']),
        ]
        for i, (name, extra, want, texts) in enumerate(cases):
            project = root / f'{i:02d}-{name}'
            write(project, case_files(name))
            check(f'{name} {" ".join(extra)}'.strip(), project, extra, want, texts)

        # the gate's own scripts compile under the project's settings: every warning raised to an error
        project = root / 'strict'
        write(project, {'project.godot': PROJECT.format(extra=''),
                        'depot.tscn': '[gd_scene format=3]\n\n[node name="Depot" type="Node2D"]\n'})
        n = make_strict(godot, project)
        if n < 10:
            failures.append('strict project')
            print(f'FAIL strict project: only {n} warning settings raised')
        else:
            check(f'every GDScript warning an error ({n})', project, [], 0, ['PASS 1 files loaded'])

        # --copy leaves the source untouched; the class_name case needs the import, which --copy also runs
        project = root / 'copy'
        write(project, good_files())
        check('good --copy', project, ['--copy'], 0, ['PASS', 'verified as a copy'])
        if (project / '.godot').exists() or list(project.glob('*.uid')):
            failures.append('good --copy wrote into the source project')
            print('FAIL good --copy: the source project gained .godot/ or .uid files')

        # precedence with fake binaries: the exit code never decides
        project = root / 'fake'
        write(project, good_files())
        silent = fake_binary(root, 'silent-godot')
        check('fake: exits 0, prints nothing', project, [], 3, ['without the sentinel'], silent)
        noisy = fake_binary(root, 'noisy-godot', body="sys.stderr.write('SCRIPT ERROR: Parse Error: x\\n')")
        check('fake: markers, no sentinel', project, [], 2, ['FAIL import: SCRIPT ERROR'], noisy)
        self_fail = fake_binary(root, 'selffail-godot', body=(
            "if '-s' in args:\n"
            "    sys.stderr.write('SCRIPT ERROR: Parse Error: y\\n   at: GDScript::reload (' + args[args.index('-s') + 1] + ':3)\\n')"))
        check("fake: the gate's own loader fails", project, [], 3, ["the gate's own script failed"], self_fail)
        noversion = fake_binary(root, 'noversion-godot', version='hello')
        check('fake: no version', project, [], 3, ['not a Godot version'], noversion)

        # refused input and usage
        empty = root / 'not-a-project'
        empty.mkdir()
        check('no project.godot', empty, [], 1, ['has no project.godot'])
        r = subprocess.run(me + ['--no-such-flag'], capture_output=True, text=True, timeout=60)
        ok = r.returncode == 1
        print(f'{"ok  " if ok else "FAIL"} usage error: exit {r.returncode}')
        if not ok:
            failures.append('usage error')
    finally:
        shutil.rmtree(root, ignore_errors=True)
    print(f'selftest: {"FAIL " + ", ".join(failures) if failures else "all cases passed"}')
    return 1 if failures else 0


def main(argv):
    if argv and argv[0] in ('selftest', '--selftest'):
        return selftest(argv[1:])
    ap = UsageParser(prog='godot_verify.py', description=__doc__.split('\n')[0])
    ap.add_argument('project', help='a folder holding project.godot')
    ap.add_argument('--godot', metavar='PATH', help='the Godot executable (default $GODOT_BIN)')
    ap.add_argument('--scene', action='append', default=[], metavar='PATH',
                    help='a scene to run (res://, uid:// or a path in the project); repeatable; '
                         'default the main scene')
    ap.add_argument('--no-main-scene', action='store_true', help='run no scene unless --scene names one')
    ap.add_argument('--frames', type=int, default=60, help='frames per scene (default 60)')
    ap.add_argument('--fixed-fps', type=int, default=60,
                    help='--fixed-fps for scene runs: one physics tick per frame, no real-time wait '
                         '(default 60; 0 runs in real time)')
    ap.add_argument('--timeout', type=int, default=300, help='wall-clock seconds per Godot run (default 300)')
    ap.add_argument('--exclude', action='append', default=[], metavar='PATH',
                    help='a res:// folder or file not to load; repeatable')
    ap.add_argument('--allow-warnings', action='store_true', help='report WARNING: lines as NOTE, not FAIL')
    ap.add_argument('--copy', action='store_true',
                    help='verify a temp copy (without .godot/); the project folder is not written to')
    a = ap.parse_args(argv)
    if a.frames < 1 or a.timeout < 1 or a.fixed_fps < 0:
        ap.error('--frames and --timeout must be positive, --fixed-fps 0 or more')
    try:
        verify(a)
    except Verdict as v:
        if v.word == 'REFUSED':
            print(f'{TOOL}: refused: {v.text}')
            return 1
        print(f'{TOOL}: {v.word} {v.text}')
        return v.code
    return 3


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
