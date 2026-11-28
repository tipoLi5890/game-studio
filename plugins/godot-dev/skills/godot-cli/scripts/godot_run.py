#!/usr/bin/env python3
"""godot_run.py — run Godot once from a terminal or a script, bounded, and say what the run proved.

  godot_run.py which                                   # the binary in use, its version and build
  godot_run.py run --project . -- -s res://tools/bake_routes.gd -- --route rooftop
  godot_run.py run --project . --sentinel ROUTES_BAKED -- -s res://tools/bake_routes.gd
  godot_run.py run --project . --expect 3 -- -s res://tools/check_depot.gd
  godot_run.py run --project . --timeout 600 -- --import
  godot_run.py --selftest                              # needs GODOT_BIN (or --godot PATH)

The binary is --godot PATH (a path, or a name looked up on PATH such as godot4), else $GODOT_BIN;
a macOS Godot.app is taken to Contents/MacOS/Godot. With neither, nothing runs (exit 3): the
binary is never guessed.

run adds --headless (unless --no-headless) and -l en, and --path DIR when --project DIR is given
(without it there is no project: res:// is an empty temp folder). It runs from an empty temp
directory under a wall clock (--timeout), and adds --quit-after BACKSTOP to a run of game code
(-s, --script, --scene, --main-loop, or the project's main scene) whose arguments carry neither
--quit nor --quit-after. Everything after the first `--` goes to Godot as it is; a second `--`
(or `++`) starts the arguments a script reads with OS.get_cmdline_user_args(). -e/--editor and
-p/--project-manager are refused: they open the editor, not a run.

It prints the command, Godot's stdout and stderr, each marker line, then one verdict:
  godot_run: PASS|FAIL|UNVERIFIED exit=N wall=S markers=K sentinel=seen|missing|not-asked
PASS: the run ended by itself inside the timeout with the exit code --expect names (default 0),
no marker line, and the --sentinel line when one was asked for. FAIL: a marker line (SCRIPT
ERROR:, SHADER ERROR:, ERROR:, WARNING:, a crash banner, or the engine's own `Error: ` line on
stdout), or another exit code. UNVERIFIED: a timeout with no marker, or a sentinel that never
came. Godot's exit code is reported as data and never decides alone: it is 0 after most errors.

Exit codes: 0 PASS, 2 FAIL, 3 UNVERIFIED or no binary, 1 usage or refused. Standard library only.
"""
import argparse
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import time

TOOL = 'godot_run'
MARKER = re.compile(r'^\s*(SCRIPT ERROR:|SHADER ERROR:|ERROR:|WARNING:)|handle_crash:|Program crashed with signal'
                    r'|^Error: ')
WARNING_LINE = re.compile(r'^\s*WARNING:')
ANSI = re.compile(r'\x1b\[[0-9;]*[A-Za-z]')
VERSION = re.compile(r'^\d+\.\d+(?:\.\d+)?\.\w+')
# Commands that end by themselves: no backstop is added to them.
SELF_ENDING = ('--import', '--doctool', '--convert-3to4', '--validate-conversion-3to4', '--check-only',
               '--version', '--help', '-h', '--validate-extension-api')
SELF_ENDING_PREFIX = ('--export-', '--dump-')
EDITOR = ('-e', '--editor', '-p', '--project-manager')
BOUNDED = ('--quit', '--quit-after')


class UsageParser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        self.exit(1, f'{self.prog}: error: {message}\n')


def resolve_godot(flag):
    """(path or None, where it came from)."""
    path, source = (flag, '--godot') if flag else (os.environ.get('GODOT_BIN') or None, 'GODOT_BIN')
    if not path:
        return None, source
    if path.rstrip('/').endswith('.app') and os.path.isdir(path):
        path = os.path.join(path.rstrip('/'), 'Contents', 'MacOS', 'Godot')
    if os.sep not in path and not os.path.isfile(path):
        found = shutil.which(path)
        if found:
            path, source = found, f'{source} via PATH'
    return path, source


def runnable(path):
    return bool(path) and os.path.isfile(path) and os.access(path, os.X_OK)


def strip(raw):
    return ANSI.sub('', (raw or b'').decode('utf-8', 'replace'))


def markers(*texts):
    found = []
    for text in texts:
        lines = text.splitlines()
        for i, line in enumerate(lines):
            if MARKER.search(line):
                nxt = lines[i + 1].strip() if i + 1 < len(lines) else ''
                item = line.strip() + (f' ({nxt})' if nxt.startswith('at:') else '')
                if item not in found:
                    found.append(item)
    return found


def engine_args(godot_args):
    """The arguments Godot reads itself: everything before a user-argument separator."""
    for i, a in enumerate(godot_args):
        if a in ('--', '++'):
            return godot_args[:i]
    return godot_args


def needs_backstop(godot_args):
    own = engine_args(godot_args)
    if any(a in SELF_ENDING or a.startswith(SELF_ENDING_PREFIX) for a in own):
        return False
    return not any(a in BOUNDED for a in own)


def cmd_which(a):
    godot, source = resolve_godot(a.godot)
    if not runnable(godot):
        print(f'{TOOL}: UNVERIFIED no runnable Godot binary from {source} ({godot or "unset"}); '
              'pass --godot PATH or set GODOT_BIN')
        return 3
    tmp = tempfile.mkdtemp(prefix='godot-run-')
    try:
        v = subprocess.run([godot, '--version'], cwd=tmp, capture_output=True, timeout=60)
        h = subprocess.run([godot, '--help'], cwd=tmp, capture_output=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired) as e:
        print(f'{TOOL}: UNVERIFIED {godot} did not run: {e}')
        return 3
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    out = strip(v.stdout).strip().splitlines()
    version = out[-1] if out else ''
    if not VERSION.match(version):
        print(f'{TOOL}: UNVERIFIED {godot} --version printed {version[:80]!r}, not a Godot version')
        return 3
    build = re.search(r'this build = (\w+)', strip(h.stdout))
    print(f'binary: {godot}')
    print(f'from: {source}')
    print(f'version: {version}')
    print(f'build: {build.group(1) if build else "unknown"}')
    print(f'{TOOL}: PASS {version}')
    return 0


def cmd_run(a, godot_args):
    refused = [x for x in engine_args(godot_args) if x in EDITOR]
    if refused:
        print(f'{TOOL}: refused: {refused[0]} opens the editor, not a run; --import is the editor pass that ends')
        return 1
    godot, source = resolve_godot(a.godot)
    if not runnable(godot):
        print(f'{TOOL}: UNVERIFIED no runnable Godot binary from {source} ({godot or "unset"}); '
              'pass --godot PATH or set GODOT_BIN')
        return 3
    cmd = [godot] + ([] if a.no_headless else ['--headless']) + ['-l', 'en']
    if a.project:
        project = pathlib.Path(a.project).resolve()
        if not (project / 'project.godot').is_file():
            print(f'{TOOL}: refused: no project.godot in {project}')
            return 1
        cmd += ['--path', str(project)]
    added = ['--quit-after', str(a.backstop)] if a.backstop > 0 and needs_backstop(godot_args) else []
    cmd += added + godot_args
    tmp = tempfile.mkdtemp(prefix='godot-run-')
    t0 = time.monotonic()
    timed_out = False
    try:
        r = subprocess.run(cmd, cwd=tmp, capture_output=True, timeout=a.timeout)
        code, out, err = r.returncode, strip(r.stdout), strip(r.stderr)
    except subprocess.TimeoutExpired as e:
        code, out, err, timed_out = None, strip(e.stdout), strip(e.stderr), True
    except OSError as e:
        print(f'{TOOL}: UNVERIFIED {godot} did not start: {e}')
        return 3
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    took = time.monotonic() - t0
    if not a.no_echo:
        print('$ ' + ' '.join(cmd))
        print('--- stdout')
        print(out.rstrip())
        print('--- stderr')
        print(err.rstrip())
    found = markers(err, out)
    notes = [m for m in found if a.allow_warnings and WARNING_LINE.match(m)]
    found = [m for m in found if m not in notes]
    for m in found:
        print(f'MARKER {m}')
    for m in notes:
        print(f'NOTE {m}')
    if a.sentinel:
        seen = any(line.strip().startswith(a.sentinel) for line in out.splitlines())
        sentinel = 'seen' if seen else 'missing'
    else:
        seen, sentinel = True, 'not-asked'
    summary = (f'exit={"timeout" if timed_out else code} wall={took:.1f}s markers={len(found)} sentinel={sentinel}'
               + (f' (added {" ".join(added)})' if added else ''))
    if found:
        word, rc = 'FAIL', 2
    elif timed_out:
        word, rc = 'UNVERIFIED', 3
        summary += f'; no exit within {a.timeout}s'
    elif not seen:
        word, rc = 'UNVERIFIED', 3
        summary += '; the sentinel never came (the backstop ended a run that never quit, or --quiet hid stdout)'
    elif code != a.expect:
        word, rc = 'FAIL', 2
        summary += f'; expected exit {a.expect}'
    else:
        word, rc = 'PASS', 0
    print(f'{TOOL}: {word} {summary}')
    return rc


# ---------------------------------------------------------------------------------- selftest

SCRIPTS = {
    'echo_args.gd': '''extends SceneTree

func _initialize() -> void:
\tprint("ROUTE_ARGS ", " ".join(OS.get_cmdline_user_args()))
\tprint("ROUTE_DONE")
\tquit(0)
''',
    'parse_error.gd': 'extends SceneTree\n\nfunc _initialize() -> void:\n\tvar parcels: int = \n',
    'error_before_quit.gd': '''extends SceneTree

func _initialize() -> void:
\tvar sentry: Node = null
\tsentry.get_name()
\tprint("ROUTE_DONE")
\tquit(0)
''',
    'never_quits.gd': 'extends SceneTree\n\nfunc _initialize() -> void:\n\tprint("ROUTE_STARTED")\n',
    'busy.gd': 'extends SceneTree\n\nfunc _initialize() -> void:\n\tvar stops: int = 1\n\twhile stops > 0:\n\t\tOS.delay_msec(5)\n',
    'exit_three.gd': 'extends SceneTree\n\nfunc _initialize() -> void:\n\tprint("ROUTE_DONE")\n\tquit(3)\n',
    'warns.gd': 'extends SceneTree\n\nfunc _initialize() -> void:\n\tpush_warning("gate sensor stale")\n\tprint("ROUTE_DONE")\n\tquit(0)\n',
}


def selftest(argv):
    flag = next((argv[i + 1] for i, x in enumerate(argv[:-1]) if x == '--godot'), None)
    godot, _ = resolve_godot(flag)
    if not runnable(godot):
        print('selftest: no Godot binary (set GODOT_BIN or pass --godot PATH)')
        return 3
    me = [sys.executable, '-B', str(pathlib.Path(__file__).resolve())]
    root = pathlib.Path(tempfile.mkdtemp(prefix='godot-run-selftest-'))
    failures = []

    def check(label, args, want_code, want_text=(), env=None, reject=()):
        e = dict(os.environ, **(env or {}))
        try:
            r = subprocess.run(me + args, capture_output=True, text=True, timeout=120, env=e)
            out, code = r.stdout + r.stderr, r.returncode
        except subprocess.TimeoutExpired:
            out, code = '', 'timeout'
        last = out.strip().splitlines()[-1] if out.strip() else ''
        ok = (code == want_code and last.startswith(f'{TOOL}: ') and all(t in out for t in want_text)
              and not any(t in out for t in reject))
        print(f'{"ok  " if ok else "FAIL"} {label}: exit {code}, {last}')
        if not ok:
            failures.append(label)
            print('     ' + '\n     '.join(out.strip().splitlines()[-12:]))

    try:
        project = root / 'courier'
        project.mkdir()
        (project / 'project.godot').write_text('config_version=5\n\n[application]\n\nconfig/name="GodotRunSelftest"\n')
        for name, src in SCRIPTS.items():
            (project / name).write_text(src)
        g = ['--godot', godot]
        p = ['--project', str(project)]
        check('which', ['which'] + g, 0, ['version: ', 'build: editor', 'from: --godot'])
        check('which from GODOT_BIN', ['which'], 0, ['from: GODOT_BIN'], env={'GODOT_BIN': godot})
        if godot.endswith('/Contents/MacOS/Godot'):
            app = godot[:-len('/Contents/MacOS/Godot')]
            check('which with a Godot.app', ['which', '--godot', app], 0, [f'binary: {godot}'])
        bindir = root / 'bin'
        bindir.mkdir()
        (bindir / 'courier-godot').symlink_to(godot)
        check('which with a name on PATH', ['which', '--godot', 'courier-godot'], 0, ['from: --godot via PATH'],
              env={'PATH': f'{bindir}{os.pathsep}{os.environ.get("PATH", "")}'})
        check('a script with user arguments', ['run'] + g + p + ['--sentinel', 'ROUTE_DONE', '--', '-s',
              'res://echo_args.gd', '--', '--route', 'rooftop'], 0,
              ['ROUTE_ARGS --route rooftop', 'sentinel=seen', '(added --quit-after 600)'])
        check('++ also starts the user arguments', ['run'] + g + p + ['--', '-s', 'res://echo_args.gd', '++', 'rooftop'],
              0, ['ROUTE_ARGS rooftop'])
        check('a parse error, exit 0', ['run'] + g + p + ['--', '-s', 'res://parse_error.gd'], 2,
              ['MARKER SCRIPT ERROR: Parse Error', 'exit=0'])
        check('a missing script, exit 0', ['run'] + g + p + ['--', '-s', 'res://no_such_route.gd'], 2,
              ["MARKER ERROR: Can't load script: res://no_such_route.gd", 'exit=0'])
        check('an error before quit(): the backstop ends it', ['run'] + g + p + ['--backstop', '30', '--sentinel',
              'ROUTE_DONE', '--', '-s', 'res://error_before_quit.gd'], 2,
              ["MARKER SCRIPT ERROR: Cannot call method 'get_name' on a null value", 'exit=0'])
        check('no quit() and no marker: no sentinel', ['run'] + g + p + ['--backstop', '30', '--sentinel',
              'ROUTE_DONE', '--', '-s', 'res://never_quits.gd'], 3, ['ROUTE_STARTED', 'exit=0', 'sentinel=missing'])
        check('a busy loop: only the wall clock ends it', ['run'] + g + p + ['--timeout', '5', '--', '-s',
              'res://busy.gd'], 3, ['exit=timeout', 'no exit within 5s'])
        check('a warning fails', ['run'] + g + p + ['--sentinel', 'ROUTE_DONE', '--', '-s', 'res://warns.gd'], 2,
              ['MARKER WARNING: gate sensor stale'])
        check('--allow-warnings makes it a note', ['run'] + g + p + ['--allow-warnings', '--sentinel', 'ROUTE_DONE', '--',
              '-s', 'res://warns.gd'], 0, ['NOTE WARNING: gate sensor stale', 'markers=0', 'sentinel=seen'])
        check('--no-echo prints only markers and the verdict', ['run'] + g + p + ['--no-echo', '--', '-s',
              'res://parse_error.gd'], 2, ['MARKER SCRIPT ERROR: Parse Error'], reject=['--- stdout', '$ '])
        check('quit(3) expected', ['run'] + g + p + ['--expect', '3', '--', '-s', 'res://exit_three.gd'], 0, ['exit=3'])
        check('quit(3) not expected', ['run'] + g + p + ['--', '-s', 'res://exit_three.gd'], 2, ['expected exit 0'])
        check('--quiet hides the sentinel', ['run'] + g + p + ['--sentinel', 'ROUTE_DONE', '--', '--quiet', '-s',
              'res://echo_args.gd'], 3, ['sentinel=missing'])
        check('a project with no main scene', ['run'] + g + p + ['--timeout', '5'], 2,
              ["MARKER Error: Can't run project: no main scene defined in the project.", 'exit=timeout'])
        check('--import gets no backstop', ['run'] + g + p + ['--', '--import'], 0, ['exit=0'])
        check('the editor is refused', ['run'] + g + p + ['--', '-e'], 1, ['refused: -e'])
        check('no project.godot', ['run'] + g + ['--project', str(root)], 1, ['refused: no project.godot'])
        check('no binary', ['run', '--', '--version'], 3, ['no runnable Godot binary'], env={'GODOT_BIN': ''})
        r = subprocess.run(me + ['run', '--no-such-flag'], capture_output=True, text=True, timeout=60)
        print(f'{"ok  " if r.returncode == 1 else "FAIL"} usage error: exit {r.returncode}')
        if r.returncode != 1:
            failures.append('usage error')
        imported = (project / '.godot').is_dir()
        stray = [x.name for x in project.iterdir()
                 if x.name not in SCRIPTS and x.name not in ('project.godot', '.godot') and not x.name.endswith('.uid')]
        print(f'{"ok  " if imported and not stray else "FAIL"} only --import wrote into the project: '
              f'.godot {"present" if imported else "missing"}, other files {stray or "none"}')
        if stray or not imported:
            failures.append('project files')
    finally:
        shutil.rmtree(root, ignore_errors=True)
    print(f'selftest: {"FAIL " + ", ".join(failures) if failures else "all cases passed"}')
    return 1 if failures else 0


def main(argv):
    if argv and argv[0] in ('selftest', '--selftest'):
        return selftest(argv[1:])
    godot_args = []
    if '--' in argv:
        i = argv.index('--')
        argv, godot_args = argv[:i], argv[i + 1:]
    ap = UsageParser(prog='godot_run.py', description=__doc__.split('\n')[0])
    sub = ap.add_subparsers(dest='cmd', parser_class=UsageParser)
    w = sub.add_parser('which', help='the binary in use, where it came from, its version and build')
    w.add_argument('--godot', metavar='PATH', help='a path, a Godot.app, or a name on PATH (default $GODOT_BIN)')
    r = sub.add_parser('run', help='run Godot once; the arguments after -- go to Godot')
    r.add_argument('--godot', metavar='PATH', help='a path, a Godot.app, or a name on PATH (default $GODOT_BIN)')
    r.add_argument('--project', metavar='DIR', help='the project folder, passed as --path DIR')
    r.add_argument('--timeout', type=int, default=120, help='wall-clock seconds (default 120)')
    r.add_argument('--backstop', type=int, default=600,
                   help='--quit-after added to a run of game code that has none (default 600; 0 adds none)')
    r.add_argument('--sentinel', metavar='TEXT', help='a stdout line that must start with TEXT')
    r.add_argument('--expect', type=int, default=0, help='the exit code a pass needs (default 0)')
    r.add_argument('--no-headless', action='store_true', help='leave --headless out: a window opens (desktop only)')
    r.add_argument('--allow-warnings', action='store_true', help='WARNING: lines become NOTE lines, not a FAIL')
    r.add_argument('--no-echo', action='store_true', help='do not print the command and the two streams')
    a = ap.parse_args(argv)
    if a.cmd == 'which':
        if godot_args:
            ap.error('which takes no arguments after --')
        return cmd_which(a)
    if a.cmd == 'run':
        if a.timeout < 1 or a.backstop < 0:
            ap.error('--timeout must be 1 or more and --backstop 0 or more')
        return cmd_run(a, godot_args)
    ap.print_usage(sys.stderr)
    return 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
