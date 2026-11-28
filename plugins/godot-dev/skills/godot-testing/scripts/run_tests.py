#!/usr/bin/env python3
"""run_tests.py — run a project's GDScript unit tests headless and turn the output into a verdict.

The tests run through resources/run_tests.gd (copied into the project, by default as
res://tests/run_tests.gd beside resources/test_case.gd). Godot's exit code is not the verdict:
the runner must print its TESTS_DONE line, and every TEST line and marker line is read.

  run_tests.py PROJECT                              # res://tests, the runner at res://tests/run_tests.gd
  run_tests.py PROJECT --dir res://tests/route --match parcels
  run_tests.py PROJECT --runner res://test/run_tests.gd --timeout 120 --frames 900
  run_tests.py PROJECT --import always              # auto (default): import only when class_name needs it
  run_tests.py --selftest                           # needs GODOT_BIN (or --godot PATH)

The binary is --godot PATH, else $GODOT_BIN (a macOS Godot.app is taken to Contents/MacOS/Godot);
with neither the verdict is UNVERIFIED. Every run is --headless -l en under a wall clock, with
--fixed-fps (one physics tick per frame, no real-time wait) and a --quit-after backstop.

--import auto runs `--import` first when a script under the project declares class_name and
.godot/global_script_class_cache.cfg is missing: without that cache every class_name is "not
found". The import writes .godot/ and .uid files into the project, as the editor does.

Verdict: PASS when TESTS_DONE says every test passed and at least one ran, and no marker line
appeared outside a test; FAIL (each problem on a FAIL line) on a failed or erroring test, a test
file that does not load, zero tests, or a marker outside any test (an autoload at startup, an
object leaked at exit); UNVERIFIED when the run timed out (the last TEST START names the test that
hung), printed no TESTS_DONE, or its counts disagree with its TEST lines.
The last line is `run_tests: PASS|FAIL|UNVERIFIED <summary>`.
Exit codes: 0 PASS, 2 FAIL, 3 UNVERIFIED, 1 usage or refused input. Standard library only.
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

TOOL = 'run_tests'
HERE = pathlib.Path(__file__).resolve().parent
SKILL = HERE.parent
MARKER = re.compile(r'^\s*(SCRIPT ERROR:|SHADER ERROR:|ERROR:|WARNING:)|handle_crash:|Program crashed with signal')
WARNING_LINE = re.compile(r'^\s*WARNING:')
ANSI = re.compile(r'\x1b\[[0-9;]*[A-Za-z]')
VERSION = re.compile(r'^\d+\.\d+(?:\.\d+)?\.\w+')
CLASS_NAME = re.compile(r'^\s*(?:@\w+(?:\([^)]*\))?\s+)*class_name\s+[A-Za-z_]\w*', re.M)
DONE = re.compile(r'^TESTS_DONE passed=(\d+) failed=(\d+) errors=(\d+) tests=(\d+) files=(\d+)\s*$', re.M)
RESULT = re.compile(r'^TEST (PASS|FAIL|ERROR) (\S+)(?: :: (.*))?$', re.M)
START = re.compile(r'^TEST START (\S+)\s*$', re.M)


class UsageParser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        self.exit(1, f'{self.prog}: error: {message}\n')


def resolve_godot(flag):
    path = flag or os.environ.get('GODOT_BIN') or None
    if path and path.rstrip('/').endswith('.app') and os.path.isdir(path):
        path = os.path.join(path.rstrip('/'), 'Contents', 'MacOS', 'Godot')
    return path


def strip(raw):
    return ANSI.sub('', (raw or b'').decode('utf-8', 'replace'))


def run(cmd, cwd, timeout):
    """(exit code or None after a timeout, stdout, stderr, seconds)."""
    t0 = time.monotonic()
    try:
        r = subprocess.run(cmd, cwd=cwd, capture_output=True, timeout=timeout)
        return r.returncode, strip(r.stdout), strip(r.stderr), time.monotonic() - t0
    except subprocess.TimeoutExpired as e:
        return None, strip(e.stdout), strip(e.stderr), time.monotonic() - t0


def markers(text):
    lines, found = text.splitlines(), []
    for i, line in enumerate(lines):
        if MARKER.search(line):
            nxt = lines[i + 1].strip() if i + 1 < len(lines) else ''
            item = line.strip() + (f' ({nxt})' if nxt.startswith('at:') else '')
            if item not in found:
                found.append(item)
    return found


def needs_import(project):
    if (project / '.godot' / 'global_script_class_cache.cfg').is_file():
        return False
    for f in project.rglob('*.gd'):
        if '.godot' in f.parts:
            continue
        if CLASS_NAME.search(f.read_text(encoding='utf-8', errors='replace')):
            return True
    return False


def verdict(word, text, code):
    print(f'{TOOL}: {word} {text}')
    return code


def run_tests(a):
    godot = resolve_godot(a.godot)
    if not godot:
        return verdict('UNVERIFIED', 'no Godot binary: pass --godot PATH or set GODOT_BIN', 3)
    if not (os.path.isfile(godot) or shutil.which(godot)):
        return verdict('UNVERIFIED', f'{godot} is not an executable', 3)
    project = pathlib.Path(a.project).resolve()
    if not (project / 'project.godot').is_file():
        print(f'{TOOL}: refused: {project} has no project.godot')
        return 1
    runner_file = project / a.runner[len('res://'):] if a.runner.startswith('res://') else None
    if runner_file is None or not runner_file.is_file():
        print(f'{TOOL}: refused: no runner at {a.runner} (copy resources/run_tests.gd and test_case.gd there)')
        return 1
    scratch = tempfile.mkdtemp(prefix='run-tests-')
    try:
        code, out, err, took = run([godot, '--version'], scratch, 60)
        version = out.strip().splitlines()[-1].strip() if out.strip() else ''
        if code != 0 or not VERSION.match(version):
            return verdict('UNVERIFIED', f'{godot} --version printed {version[:80]!r} (exit {code}), not a Godot version', 3)
        base = [godot, '--headless', '-l', 'en', '--path', str(project)]
        problems, notes = [], []
        if a.import_mode == 'always' or (a.import_mode == 'auto' and needs_import(project)):
            code, out, err, took = run(base + ['--import'], scratch, a.timeout)
            print(f'run import: {"timed out" if code is None else f"exit {code}"}, {took:.1f}s')
            if code is None:
                return verdict('UNVERIFIED', f'--import timed out after {a.timeout}s', 3)
            problems += [f'import: {m}' for m in markers(err + '\n' + out)]
        cmd = base + ['--quit-after', str(a.backstop)]
        if a.fixed_fps > 0:
            cmd += ['--fixed-fps', str(a.fixed_fps)]
        cmd += ['-s', a.runner, '--', a.dir, '--frames', str(a.frames)]
        if a.match:
            cmd += ['--match', a.match]
        code, out, err, took = run(cmd, scratch, a.timeout)
        print(f'run tests: {"timed out" if code is None else f"exit {code}"}, {took:.1f}s')
    finally:
        shutil.rmtree(scratch, ignore_errors=True)

    results = RESULT.findall(out)
    for word, test_id, why in results:
        if word != 'PASS':
            problems.append(f'{test_id}: {word} {why.strip()}' if why else f'{test_id}: {word}')
    claimed = '\n'.join(why for _, _, why in results if why)
    outside = [m for m in markers(err + '\n' + out) if m.split(' (at: ')[0] not in claimed]
    if a.runner in '\n'.join(outside) and not results:
        return verdict('UNVERIFIED', f'the runner itself failed: {outside[0]}', 3)
    for m in outside:
        if a.allow_warnings and WARNING_LINE.match(m):
            notes.append(f'outside any test: {m}')
        else:
            problems.append(f'outside any test: {m}')
    for n in notes:
        print(f'NOTE {n}')

    done = DONE.search(out)
    if code is None or not done:
        started = START.findall(out)
        finished = {test_id for _, test_id, _ in results}
        hung = [s for s in started if s not in finished]
        where = f' in {hung[-1]} (the last test started)' if hung else ''
        why = f'timed out after {a.timeout}s{where}' if code is None else f'no TESTS_DONE line (exit {code}){where}'
        if problems:        # failures seen before the run stopped are real; a retry will not change them
            for p in problems + [why]:
                print(f'FAIL {p}')
            return verdict('FAIL', f'{len(problems)} problem{"s" if len(problems) != 1 else ""} before the run '
                           f'stopped; {len(results)} results', 2)
        return verdict('UNVERIFIED', f'{why}; {len(results)} results before it', 3)
    passed, failed, errors, tests, files = (int(x) for x in done.groups())
    counted = {w: sum(1 for r in results if r[0] == w) for w in ('PASS', 'FAIL', 'ERROR')}
    if (counted['PASS'], counted['FAIL'], counted['ERROR']) != (passed, failed, errors):
        return verdict('UNVERIFIED', f'TESTS_DONE counts {passed}/{failed}/{errors} disagree with the TEST lines '
                       f'{counted["PASS"]}/{counted["FAIL"]}/{counted["ERROR"]}', 3)
    summary = f'{passed} passed, {failed} failed, {errors} errors; {tests} tests in {files} files'
    if tests == 0:
        problems.append(f'0 tests ran (no test_*.gd with a test_ method under {a.dir}'
                        + (f' matching {a.match!r}' if a.match else '') + ')')
    for p in problems:
        print(f'FAIL {p}')
    if problems:
        return verdict('FAIL', f'{len(problems)} problem{"s" if len(problems) != 1 else ""}; {summary}', 2)
    if code != 0:
        return verdict('UNVERIFIED', f'every test passed but Godot exited {code}; {summary}', 3)
    return verdict('PASS', summary, 0)


# ---------------------------------------------------------------------------------- selftest

PROJECT = 'config_version=5\n\n[application]\n\nconfig/name="RunTestsSelftest"\n'

FAILING = '''extends RefCounted


func test_bag_capacity(t: RefCounted) -> void:
\tt.check_eq(2 + 2, 5, "deliberately wrong")
'''

RUNTIME = '''extends RefCounted


func test_sentry_lookup(t: RefCounted) -> void:
\tvar sentry: Node = null
\tsentry.get_name()
\tt.check(true, "never reached")


func test_gate_assert(_t: RefCounted) -> void:
\tassert(false, "the gate must be open")


func test_push_error(_t: RefCounted) -> void:
\tpush_error("route table missing")
'''

LEAK = '''extends RefCounted


func test_courier_never_freed(t: RefCounted) -> void:
\tvar courier: Node2D = Node2D.new()
\tt.check(courier != null, "made a courier")
'''

PARSE = 'extends RefCounted\n\n\nfunc test_broken(t: RefCounted) -> void:\n\tvar parcels: int = \n'

ASYNC = '''extends RefCounted


func test_waits_for_frames(t: RefCounted) -> void:
\tvar before: int = Engine.get_process_frames()
\tawait t.frames(3)
\tt.check(Engine.get_process_frames() > before, "frames passed while the test waited")


func test_courier_node_enters_tree(t: RefCounted) -> void:
\tvar courier: Node2D = t.add(Node2D.new())
\tawait t.frames(1)
\tt.check(courier.is_inside_tree(), "the courier is in the tree")


func test_waits_for_a_signal_that_never_comes(t: RefCounted) -> void:
\tawait t.tree.create_timer(100000.0).timeout
'''

BUSY = '''extends RefCounted


func test_route_never_ends(t: RefCounted) -> void:
\tvar stops: int = 1
\twhile stops > 0:
\t\tOS.delay_msec(5)
\tt.check(true)
'''

CLASS_CODE = '''class_name ParcelScale
extends RefCounted


static func kilos(grams: int) -> float:
\treturn grams / 1000.0
'''

CLASS_TEST = '''extends RefCounted


func test_grams_to_kilos(t: RefCounted) -> void:
\tt.check_near(ParcelScale.kilos(1500), 1.5, 0.0001, "1500 g")
'''

STARTUP_ERROR = '''extends Node


func _ready() -> void:
\tpush_error("route table missing")
'''


STRICT_TEST = '''extends RefCounted

const Checker = preload("test_case.gd")
const RouteMath = preload("route_math.gd")


func test_typed_checker(t: Checker) -> void:
\tt.check_eq(RouteMath.eta_seconds(8.0, 2.0), 4.0, "8 m at 2 m/s")
\tawait t.frames(2)
\tt.check(true)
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


def make_project(root, tests, extra_files=None, autoload=None):
    root.mkdir(parents=True)
    text = PROJECT + (f'\n[autoload]\n\n{autoload}\n' if autoload else '')
    (root / 'project.godot').write_text(text, encoding='utf-8')
    t = root / 'tests'
    t.mkdir()
    for name in ('run_tests.gd', 'test_case.gd'):
        shutil.copyfile(SKILL / 'resources' / name, t / name)
    for name, src in tests.items():
        if src is None:
            shutil.copyfile(SKILL / 'templates' / name, t / name)
        else:
            (t / name).write_text(src, encoding='utf-8')
    for name, src in (extra_files or {}).items():
        (root / name).write_text(src, encoding='utf-8')
    return root


def fake_binary(root, body):
    p = root / 'fake-godot'
    p.write_text(f'#!{sys.executable}\nimport sys\nif sys.argv[1:] == ["--version"]:\n'
                 f'    print("4.7.2.stable.official.fake")\n    sys.exit(0)\n{body}\nsys.exit(0)\n', encoding='utf-8')
    p.chmod(p.stat().st_mode | stat.S_IXUSR)
    return str(p)


def selftest(argv):
    godot = resolve_godot(next((argv[i + 1] for i, x in enumerate(argv[:-1]) if x == '--godot'), None))
    if not godot:
        print('selftest: no Godot binary (set GODOT_BIN or pass --godot PATH)')
        return 3
    me = [sys.executable, str(pathlib.Path(__file__).resolve())]
    root = pathlib.Path(tempfile.mkdtemp(prefix='run-tests-selftest-'))
    failures = []

    def check(label, project, extra, want_code, want_text=(), binary=godot):
        try:
            r = subprocess.run(me + [str(project), '--godot', binary] + extra, capture_output=True, text=True, timeout=240)
            out, code = r.stdout + r.stderr, r.returncode
        except subprocess.TimeoutExpired:
            out, code = '', 'timeout'
        last = out.strip().splitlines()[-1] if out.strip() else ''
        ok = code == want_code and last.startswith(f'{TOOL}: ') and all(t in out for t in want_text)
        print(f'{"ok  " if ok else "FAIL"} {label}: exit {code}, {last}')
        if not ok:
            failures.append(label)
            print('     ' + '\n     '.join(out.strip().splitlines()[-12:]))

    try:
        tpl = {'test_route_math.gd': None, 'route_math.gd': None}
        check('template passes', make_project(root / 'pass', tpl), [], 0,
              ['run_tests: PASS 4 passed, 0 failed, 0 errors; 4 tests in 1 files'])
        check('failed check', make_project(root / 'fail', {**tpl, 'test_bag.gd': FAILING}), [], 2,
              ['test_bag.gd::test_bag_capacity: FAIL deliberately wrong: got 4, want 5', '4 passed, 1 failed'])
        check('runtime error and assert inside tests', make_project(root / 'runtime', {**tpl, 'test_sentry.gd': RUNTIME}),
              [], 2, ["test_sentry_lookup: ERROR SCRIPT ERROR: Cannot call method 'get_name' on a null value",
                      'test_gate_assert: ERROR SCRIPT ERROR: Assertion failed: the gate must be open',
                      'test_push_error: ERROR ERROR: route table missing', '3 errors'])
        check('a node a test never freed', make_project(root / 'leak', {**tpl, 'test_leak.gd': LEAK}), [], 2,
              ['outside any test: WARNING: 1 ObjectDB instance was leaked at exit', '5 passed'])
        check('test file that does not parse', make_project(root / 'parse', {**tpl, 'test_broken.gd': PARSE}), [], 2,
              ['test_broken.gd: ERROR does not load', 'Parse Error'])
        check('async tests and one that never resumes', make_project(root / 'async', {'test_waits.gd': ASYNC}),
              ['--frames', '120'], 2,
              ['test_waits_for_a_signal_that_never_comes: ERROR did not finish within 120 frames', '2 passed, 0 failed, 1 errors'])
        check('a test that hangs', make_project(root / 'busy', {**tpl, 'test_zz_busy.gd': BUSY}), ['--timeout', '8'], 3,
              ['timed out after 8s in res://tests/test_zz_busy.gd::test_route_never_ends (the last test started)'])
        check('zero tests', make_project(root / 'empty', {}), [], 2, ['0 tests ran'])
        check('--match selects', make_project(root / 'match', {**tpl, 'test_bag.gd': FAILING}), ['--match', 'route_math'],
              0, ['4 passed, 0 failed'])
        cls = {'parcel_scale.gd': CLASS_CODE}
        check('class_name, import auto', make_project(root / 'cls-auto', {'test_scale.gd': CLASS_TEST}, cls), [], 0,
              ['run import: exit 0', '1 passed'])
        check('class_name, import never', make_project(root / 'cls-never', {'test_scale.gd': CLASS_TEST}, cls),
              ['--import', 'never'], 2, ['test_scale.gd: ERROR does not load'])
        check('error outside any test', make_project(root / 'startup', tpl, {'route_table.gd': STARTUP_ERROR},
                                                     'RouteTable="*res://route_table.gd"'), [], 2,
              ['outside any test: ERROR: route table missing'])
        strict = make_project(root / 'strict', {'test_strict.gd': STRICT_TEST, 'route_math.gd': None})
        n = make_strict(godot, strict)
        if n < 10:
            failures.append('strict project')
            print(f'FAIL strict project: only {n} warning settings raised')
        else:
            check(f'every GDScript warning an error ({n}), checker typed', strict, [], 0, ['1 passed, 0 failed'])
        fake = fake_binary(root, 'pass')
        check('fake binary: exit 0, no output', make_project(root / 'fake', tpl), [], 3, ['no TESTS_DONE line'], fake)
        check('no runner in the project', make_project(root / 'norunner', tpl), ['--runner', 'res://nowhere/run_tests.gd'],
              1, ['no runner at'])
        r = subprocess.run(me + ['--no-such-flag'], capture_output=True, text=True, timeout=60)
        print(f'{"ok  " if r.returncode == 1 else "FAIL"} usage error: exit {r.returncode}')
        if r.returncode != 1:
            failures.append('usage error')
    finally:
        shutil.rmtree(root, ignore_errors=True)
    print(f'selftest: {"FAIL " + ", ".join(failures) if failures else "all cases passed"}')
    return 1 if failures else 0


def main(argv):
    if argv and argv[0] in ('selftest', '--selftest'):
        return selftest(argv[1:])
    ap = UsageParser(prog='run_tests.py', description=__doc__.split('\n')[0])
    ap.add_argument('project', help='a folder holding project.godot')
    ap.add_argument('--godot', metavar='PATH', help='the Godot executable (default $GODOT_BIN)')
    ap.add_argument('--runner', default='res://tests/run_tests.gd', help='res:// path of run_tests.gd in the project')
    ap.add_argument('--dir', default='res://tests', help='the folder searched for test_*.gd (default res://tests)')
    ap.add_argument('--match', default='', help='only tests whose path::name contains this text')
    ap.add_argument('--frames', type=int, default=600, help='frames each test may take to finish (default 600)')
    ap.add_argument('--fixed-fps', type=int, default=60, help='--fixed-fps for the run (default 60; 0 real time)')
    ap.add_argument('--backstop', type=int, default=100000, help='--quit-after iterations (default 100000)')
    ap.add_argument('--timeout', type=int, default=300, help='wall-clock seconds per Godot run (default 300)')
    ap.add_argument('--import', dest='import_mode', choices=('auto', 'always', 'never'), default='auto',
                    help='run --import first: auto (when class_name needs the cache), always, never')
    ap.add_argument('--allow-warnings', action='store_true', help='WARNING: lines outside tests are NOTE, not FAIL')
    a = ap.parse_args(argv)
    if a.frames < 1 or a.timeout < 1 or a.backstop < 1 or a.fixed_fps < 0:
        ap.error('--frames, --timeout and --backstop must be positive, --fixed-fps 0 or more')
    return run_tests(a)


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
