#!/usr/bin/env python3
"""editor_run.py — run the Unreal editor once, headless and bounded, and say what the run proved.

  editor_run.py which                                              # the editor binaries under the engine root
  editor_run.py python --project CourierRun/CourierRun.uproject --script tools/courier_asset_report.py
  editor_run.py python --project CourierRun/CourierRun.uproject --script tools/courier_asset_report.py \\
      --out report.json --env COURIER_ROOT=/Game/CourierRun --timeout 1800
  editor_run.py python --project ... --script tools/rooftops_check.py --full-editor   # after the startup level loads
  editor_run.py run --project CourierRun/CourierRun.uproject --sentinel -- -ExecCmds="Automation RunTest CourierRun;Quit"
  editor_run.py python --project ... --script x.py --dry-run       # print the command, run nothing
  editor_run.py --selftest                                         # a fake editor; needs no engine

The engine root is --engine PATH, else $UE_ROOT (the folder that holds Engine/, or Engine/ itself);
an explicit binary is --editor PATH. With none of them nothing runs (exit 3): no path is guessed.
`which` lists every UnrealEditor* file under Engine/Binaries/<Platform>/ (and up to three folders
below it) and the one it picks: an UnrealEditor-Cmd binary first.

`python` runs a Python script through the commandlet (-run=pythonscript -script=...), which loads
no level, or with --full-editor through -ExecutePythonScript=..., which runs after the startup
level loads; the editor shuts down after the script in both. `run` passes everything after `--`
to the editor as it is (console commands with -ExecCmds, an engine commandlet with -run=).
Both add -unattended -nullrhi -nosplash -stdout -FullStdOutLogOutput and -ABSLOG=<file>, run under
a wall-clock timeout (the whole process group is ended on timeout), and set UNREAL_DEV_OUT to the
JSON file the script writes (--out, default a file in the run folder) plus each --env KEY=VALUE.

The verdict reads the -ABSLOG file (stdout when the file is missing) with the marker block that
log_scan.py of unreal-config-logs also carries:
  editor_run: PASS|FAIL|UNVERIFIED exit=N wall=S fatal=N errors=N warnings=N sentinel=DONE|FAIL|none
  PASS        the exit code --expect names (default 0), no Fatal or Error line, the UNREAL_DEV_DONE
              sentinel (always required for `python`, with --sentinel for `run`), and for `python`
              the --out file present and valid JSON
  FAIL        a Fatal or Error line, UNREAL_DEV_FAIL, an automation exit code other than 0,
              another exit code, a sentinel with no --out file, --fail-on-warning and a Warning
  UNVERIFIED  no binary, a timeout, no output at all, a required sentinel that never came, --dry-run
An exit code of 0 alone is never a PASS.

Exit codes: 0 PASS, 2 FAIL, 3 UNVERIFIED, 1 usage. Standard library only.
"""
import argparse
import json
import os
import pathlib
import re
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import time

TOOL = 'editor_run'
HEADLESS = ['-unattended', '-nullrhi', '-nosplash', '-stdout', '-FullStdOutLogOutput']
SENTINEL_WORD = {'DONE': 'UNREAL_DEV_DONE', 'FAIL': 'UNREAL_DEV_FAIL'}

# >>> shared:unreal_log_markers
import re as _unreal_re

# The engine documents its log categories and verbosity names, and the automation framework's
# result lines; it does not document the whole line layout, so a line counts when a category
# token is followed by a verbosity word, wherever the line's prefix ends. Heuristic by design.
UNREAL_LOG_LEVEL = _unreal_re.compile(
    r'(?:^|[\s\]])(?P<category>[A-Za-z][A-Za-z0-9_]*):\s+(?P<verbosity>Fatal|Error|Warning):\s')
UNREAL_TEST_DONE = _unreal_re.compile(
    r'Test Completed\. Result=\{(?P<result>[^}]*)\}\.?\s*Name=\{(?P<name>[^}]*)\}\s*Path=\{(?P<path>[^}]*)\}')
UNREAL_TESTS_EXIT = _unreal_re.compile(r'\*{4} TEST COMPLETE\. EXIT CODE: (?P<code>-?\d+) \*{4}')
UNREAL_DEV_SENTINEL = _unreal_re.compile(r'\bUNREAL_DEV_(?P<state>DONE|FAIL)\b\s*(?P<rest>.*)$')


def unreal_log_markers(text):
    """The marker lines of an engine log or captured stdout, as a dict of lists:
    'fatal', 'error', 'warning': (line number, category, line); 'tests': (line number, result,
    name, path); 'tests_exit': (line number, code); 'sentinel': (line number, 'DONE' or 'FAIL',
    rest of the line). ANSI colour codes are stripped first."""
    found = {'fatal': [], 'error': [], 'warning': [], 'tests': [], 'tests_exit': [], 'sentinel': []}
    for no, raw in enumerate(text.splitlines(), 1):
        line = _unreal_re.sub(r'\x1b\[[0-9;]*m', '', raw).rstrip()
        m = UNREAL_LOG_LEVEL.search(line)
        if m:
            found[m.group('verbosity').lower()].append((no, m.group('category'), line))
        m = UNREAL_TEST_DONE.search(line)
        if m:
            found['tests'].append((no, m.group('result'), m.group('name'), m.group('path')))
        m = UNREAL_TESTS_EXIT.search(line)
        if m:
            found['tests_exit'].append((no, int(m.group('code'))))
        m = UNREAL_DEV_SENTINEL.search(line)
        if m:
            found['sentinel'].append((no, m.group('state'), m.group('rest').strip()))
    return found
# <<< shared:unreal_log_markers


class UsageParser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        self.exit(1, f'{self.prog}: error: {message}\n')


# >>> shared:unreal_log_judge
def judge(found, fail_on_warning):
    """The reasons a set of markers fails: Fatal and Error lines, Warning lines when asked, a
    FAIL sentinel, a non-zero automation exit code."""
    reasons = []
    if found['fatal']:
        reasons.append(f'{len(found["fatal"])} Fatal line(s)')
    if found['error']:
        reasons.append(f'{len(found["error"])} Error line(s)')
    if fail_on_warning and found['warning']:
        reasons.append(f'{len(found["warning"])} Warning line(s)')
    if any(state == 'FAIL' for _, state, _ in found['sentinel']):
        reasons.append('the script printed UNREAL_DEV_FAIL')
    if any(code != 0 for _, code in found['tests_exit']):
        reasons.append('the automation run ended with a non-zero exit code')
    return reasons
# <<< shared:unreal_log_judge


# ------------------------------------------------------------------------------------ finding the editor

def engine_dir(root):
    """The Engine/ folder of an engine root given as the folder above Engine/ or Engine/ itself."""
    root = pathlib.Path(root).expanduser()
    if (root / 'Engine' / 'Binaries').is_dir():
        return root / 'Engine'
    if root.name == 'Engine' and (root / 'Binaries').is_dir():
        return root
    return None


def editor_candidates(engine):
    """Every UnrealEditor* file with no suffix or .exe under Engine/Binaries/<Platform>/, at the top of
    the platform folder or up to three folders below it (a platform may keep its editor inside a
    bundle folder); the layout is listed, never assumed."""
    found = []
    for platform in sorted(p for p in (engine / 'Binaries').glob('*') if p.is_dir()):
        for depth in range(4):
            for f in sorted(platform.glob('*/' * depth + 'UnrealEditor*')):
                if f.is_file() and f.suffix.lower() in ('', '.exe'):
                    found.append(f)
    return found


def pick(candidates):
    cmd = [c for c in candidates if c.name.startswith('UnrealEditor-Cmd')]
    return (cmd or candidates or [None])[0]


def resolve_editor(args):
    """(command prefix list or None, lines describing what was found)."""
    notes = []
    if getattr(args, 'editor_cmd', None):
        return shlex.split(args.editor_cmd), [f'editor: {args.editor_cmd} (from --editor-cmd)']
    if args.editor:
        path = pathlib.Path(args.editor).expanduser()
        if not path.is_file():
            return None, [f'editor: {path} is not a file (from --editor)']
        return [str(path)], [f'editor: {path} (from --editor)']
    root, source = (args.engine, '--engine') if args.engine else (os.environ.get('UE_ROOT'), 'UE_ROOT')
    if not root:
        return None, ['editor: none: pass --engine PATH, --editor PATH, or set UE_ROOT']
    engine = engine_dir(root)
    if engine is None:
        return None, [f'editor: none: {root} (from {source}) holds no Engine/Binaries folder']
    candidates = editor_candidates(engine)
    for c in candidates:
        notes.append(f'found: {c}')
    chosen = pick(candidates)
    if chosen is None:
        notes.append(f'editor: none: no UnrealEditor* file under {engine / "Binaries"}')
        return None, notes
    notes.append(f'editor: {chosen} (from {source})')
    return [str(chosen)], notes


# ------------------------------------------------------------------------------------ running

def quoted(flag, value):
    """<flag>=<value>, the value in double quotes when it holds a space (the documented form)."""
    return f'{flag}="{value}"' if re.search(r'\s', value) else f'{flag}={value}'


def build_command(prefix, args, log_path):
    project = str(pathlib.Path(args.project).expanduser().resolve())
    cmd = list(prefix) + [project]
    if args.mode == 'python':
        script = str(pathlib.Path(args.script).expanduser().resolve())
        value = ' '.join([script] + list(args.script_arg)) if args.script_arg else script
        if args.full_editor:
            cmd.append(quoted('-ExecutePythonScript', value))
        else:
            cmd += ['-run=pythonscript', quoted('-script', value)]
    cmd += HEADLESS + [quoted('-ABSLOG', str(log_path))]
    return cmd + list(args.engine_args)


def end_group(proc):
    try:
        if os.name == 'nt':
            subprocess.run(['taskkill', '/F', '/T', '/PID', str(proc.pid)], capture_output=True, timeout=30)
        else:
            os.killpg(proc.pid, signal.SIGKILL)
    except (OSError, subprocess.SubprocessError):
        proc.kill()


def run_bounded(cmd, env, timeout, cwd, stdout_path):
    """(exit code or None on timeout, wall seconds)."""
    if os.name == 'nt':
        kw = {'creationflags': subprocess.CREATE_NEW_PROCESS_GROUP}
    else:
        kw = {'start_new_session': True}
    start = time.monotonic()
    with open(stdout_path, 'wb') as out:
        try:
            proc = subprocess.Popen(cmd, stdout=out, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                    env=env, cwd=cwd, **kw)
        except OSError as e:
            raise RuntimeError(f'the editor did not start: {e}')
        try:
            code = proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            end_group(proc)
            proc.wait()
            code = None
    return code, time.monotonic() - start


def read(path):
    try:
        raw = pathlib.Path(path).read_bytes()
    except OSError:
        return ''
    if raw.startswith((b'\xff\xfe', b'\xfe\xff')):
        return raw.decode('utf-16', 'replace')
    return raw.decode('utf-8', 'replace').lstrip('﻿')


def cmd_which(args):
    prefix, notes = resolve_editor(args)
    for n in notes:
        print(n)
    if prefix is None:
        print(f'{TOOL}: UNVERIFIED no editor binary found')
        return 3
    print(f'{TOOL}: PASS {prefix[-1]}')
    return 0


def cmd_run(args):
    project = pathlib.Path(args.project).expanduser()
    if project.suffix != '.uproject' or not project.is_file():
        print(f'{TOOL}: refused: --project must name an existing .uproject file, not {project}', file=sys.stderr)
        return 1
    if args.mode == 'python' and not pathlib.Path(args.script).expanduser().is_file():
        print(f'{TOOL}: refused: no script at {args.script}', file=sys.stderr)
        return 1
    env_pairs = []
    for pair in args.env:
        if '=' not in pair or not pair.split('=', 1)[0]:
            print(f'{TOOL}: refused: --env takes KEY=VALUE, not {pair!r}', file=sys.stderr)
            return 1
        env_pairs.append(pair.split('=', 1))
    run_dir = pathlib.Path(tempfile.mkdtemp(prefix='editor-run-'))
    log_path = pathlib.Path(args.log).expanduser().resolve() if args.log else run_dir / 'editor.log'
    out_arg = getattr(args, 'out', None)
    out_path = pathlib.Path(out_arg).expanduser().resolve() if out_arg else run_dir / 'out.json'
    prefix, notes = resolve_editor(args)
    for n in notes:
        print(n)
    shown = build_command(prefix or ['<UnrealEditor-Cmd>'], args, log_path)
    print('command: ' + ' '.join(shlex.quote(c) for c in shown))
    if args.dry_run or prefix is None:
        run_dir.rmdir()             # nothing ran: leave no empty run folder behind
        if args.dry_run:
            print(f'{TOOL}: UNVERIFIED dry run: nothing ran')
        else:
            print(f'{TOOL}: UNVERIFIED no editor binary: pass --engine PATH, --editor PATH, or set UE_ROOT')
        return 3
    env = dict(os.environ)
    env['UNREAL_DEV_OUT'] = str(out_path)
    env.update({k: v for k, v in env_pairs})
    for stale in ([out_path] if args.mode == 'python' else []) + [log_path]:
        if stale.exists():
            stale.unlink()          # a file left by an earlier run must not be judged as this one
    stdout_path = run_dir / 'stdout.txt'
    try:
        code, wall = run_bounded(shown, env, args.timeout, str(run_dir), stdout_path)
    except RuntimeError as e:
        print(f'{TOOL}: UNVERIFIED {e}')
        return 3
    log_text, stdout_text = read(log_path), read(stdout_path)
    judged, source = (log_text, str(log_path)) if log_text.strip() else (stdout_text, str(stdout_path))
    print(f'log: {log_path}')
    print(f'stdout: {stdout_path}')
    print(f'judged: {source}')
    if args.echo:
        for line in judged.splitlines():
            print(f'  | {line}')
    found = unreal_log_markers(judged)
    # A sentinel may reach stdout before the log file is flushed: take it from either.
    if not found['sentinel']:
        found['sentinel'] = unreal_log_markers(stdout_text)['sentinel']
    for level in ('fatal', 'error'):
        for no, cat, line in found[level][:args.max_list]:
            print(f'MARKER {level} line {no}: {line[:240]}')
    for no, state, rest in found['sentinel']:
        word = SENTINEL_WORD[state]
        print(f'sentinel: line {no} {word} {rest}')
    want_sentinel = args.mode == 'python' or args.sentinel
    done = any(state == 'DONE' for _, state, _ in found['sentinel'])
    sentinel = found['sentinel'][-1][1] if found['sentinel'] else 'none'
    counts = (f'exit={code if code is not None else "timeout"} wall={wall:.1f}s fatal={len(found["fatal"])} '
              f'errors={len(found["error"])} warnings={len(found["warning"])} sentinel={sentinel}')
    reasons = judge(found, args.fail_on_warning)
    if code is None:
        print(f'{TOOL}: {"FAIL" if reasons else "UNVERIFIED"} {counts} (timeout after {args.timeout}s; '
              f'the process group was ended{"; " + "; ".join(reasons) if reasons else ""})')
        return 2 if reasons else 3
    if code != args.expect:
        reasons.append(f'exit code {code}, expected {args.expect}')
    if args.mode == 'python' and done and not reasons:
        try:
            json.loads(out_path.read_text(encoding='utf-8'))
            print(f'out: {out_path}')
        except (OSError, ValueError) as e:
            reasons.append(f'the sentinel came but {out_path} is not a JSON file ({e.__class__.__name__})')
    if reasons:
        print(f'{TOOL}: FAIL {counts} ({"; ".join(reasons)})')
        return 2
    if not judged.strip():
        print(f'{TOOL}: UNVERIFIED {counts} (no output at all: the log and stdout are empty)')
        return 3
    if want_sentinel and not done:
        print(f'{TOOL}: UNVERIFIED {counts} (no UNREAL_DEV_DONE line: the script never reached its end)')
        return 3
    print(f'{TOOL}: PASS {counts}')
    return 0


def main(argv=None):
    p = UsageParser(prog=TOOL, description='Run the Unreal editor once, headless and bounded.')
    p.add_argument('--selftest', action='store_true', help='run the built-in fixtures with a fake editor')
    sub = p.add_subparsers(dest='cmd', parser_class=UsageParser)

    def common(q):
        q.add_argument('--engine', help='the engine root (the folder holding Engine/); default $UE_ROOT')
        q.add_argument('--editor', help='the editor binary itself')
        q.add_argument('--editor-cmd', help=argparse.SUPPRESS)      # selftest: a command prefix

    w = sub.add_parser('which', help='list the editor binaries and the one picked')
    common(w)
    for name in ('python', 'run'):
        q = sub.add_parser(name, help='run a Python script' if name == 'python' else 'run with your own arguments')
        common(q)
        q.add_argument('--project', required=True, help='the .uproject file')
        if name == 'python':
            q.add_argument('--script', required=True, help='the editor Python script')
            q.add_argument('--script-arg', action='append', default=[],
                           help='an argument written after the script name inside the value (repeatable)')
            q.add_argument('--full-editor', action='store_true',
                           help='-ExecutePythonScript (after the startup level loads) instead of the commandlet')
            q.add_argument('--out', help='the JSON file the script writes; passed as UNREAL_DEV_OUT')
        else:
            q.add_argument('--sentinel', action='store_true', help='require the UNREAL_DEV_DONE line')
        q.add_argument('--env', action='append', default=[], metavar='KEY=VALUE',
                       help='an environment variable for the script (repeatable)')
        q.add_argument('--log', help='the -ABSLOG file, removed before launch (default: in the run folder)')
        q.add_argument('--timeout', type=float, default=1800, help='wall clock in seconds (default 1800)')
        q.add_argument('--expect', type=int, default=0, help='the exit code a pass needs (default 0)')
        q.add_argument('--fail-on-warning', action='store_true', help='Warning lines fail too')
        q.add_argument('--max-list', type=int, default=5, help='marker lines printed per level (default 5)')
        q.add_argument('--echo', action='store_true', help='print the judged log too')
        q.add_argument('--dry-run', action='store_true', help='print the command and run nothing')
        q.set_defaults(mode=name)
        q.add_argument('engine_args', nargs=argparse.REMAINDER, help='after --: passed to the editor as is')
    if argv is None:
        argv = sys.argv[1:]
    if argv[:1] == ['selftest']:
        argv = ['--selftest'] + argv[1:]
    args = p.parse_args(argv)
    if args.selftest:
        return selftest()
    if args.cmd == 'which':
        return cmd_which(args)
    if args.cmd in ('python', 'run'):
        if args.engine_args[:1] == ['--']:
            args.engine_args = args.engine_args[1:]
        if args.cmd == 'run' and not args.engine_args:
            p.error('run needs the editor arguments after --')
        return cmd_run(args)
    p.error('give a command: which, python or run')


# ------------------------------------------------------------------------------------ selftest

# The fake editor: reads -script=/-ExecutePythonScript= and -ABSLOG= like a real run would be
# given them, runs the script with a stand-in `unreal` module whose log functions write log
# lines, and prints the log to stdout too.
FAKE_EDITOR = r'''
import os, sys, time, types, traceback
args = sys.argv[1:]
def value(prefix):
    for a in args:
        if a.lower().startswith(prefix.lower()):
            return a[len(prefix):].strip('"')
    return None
log_path = value('-ABSLOG=')
lines = []
def emit(text):
    lines.append(text)
    print(text, flush=True)
    if log_path:
        with open(log_path, 'a', encoding='utf-8') as f:
            f.write(text + '\n')
emit('LogTemp: Display: fake editor ' + ' '.join(a for a in args if a.startswith('-')))
if os.environ.get('editor_run_fake_hang'):
    time.sleep(600)
if os.environ.get('editor_run_fake_exit'):
    sys.exit(int(os.environ['editor_run_fake_exit']))
script = value('-script=') or value('-ExecutePythonScript=')
if script:
    unreal = types.ModuleType('unreal')
    unreal.log = lambda m: emit('LogTemp: Display: ' + str(m))
    unreal.log_warning = lambda m: emit('LogTemp: Warning: ' + str(m))
    unreal.log_error = lambda m: emit('LogTemp: Error: ' + str(m))
    sys.modules['unreal'] = unreal
    path = script.split(' ')[0]
    try:
        exec(compile(open(path, encoding='utf-8').read(), path, 'exec'), {'__name__': '__main__'})
    except Exception:
        for t in traceback.format_exc().splitlines():
            emit('LogTemp: Error: ' + t)
for a in args:
    if a.startswith('-ExecCmds='):
        if 'Automation' in a:
            emit('LogTemp: Display: Test Completed. Result={Fail} Name={RouteLength} Path={CourierRun.Route.RouteLength}')
            emit('LogTemp: Display: **** TEST COMPLETE. EXIT CODE: 1 ****')
'''

GOOD_SCRIPT = '''
import json, os
import unreal
report = {"root": os.environ.get("COURIER_ROOT", "/Game/CourierRun"), "assets": 2}
with open(os.environ["UNREAL_DEV_OUT"], "w", encoding="utf-8") as f:
    json.dump(report, f)
unreal.log("UNREAL_DEV_DONE courier_asset_report assets=2")
'''
RAISING_SCRIPT = '''
import unreal
raise RuntimeError("no such folder /Game/CourierRun/Props")
'''
SILENT_SCRIPT = '''
import unreal
unreal.log("listing assets")
'''
NO_OUT_SCRIPT = '''
import unreal
unreal.log("UNREAL_DEV_DONE courier_asset_report assets=0")
'''


def selftest():
    tmp = pathlib.Path(tempfile.mkdtemp(prefix='editor-run-selftest-'))
    me = [sys.executable, str(pathlib.Path(__file__).resolve())]
    fails, total = [], 0

    def run(args, env=None):
        e = dict(os.environ)
        e.pop('UE_ROOT', None)
        e['TMPDIR'] = str(tmp)          # the runs' own folders land inside the selftest's
        e.update(env or {})
        r = subprocess.run(me + args, capture_output=True, text=True, timeout=120, env=e)
        return r.returncode, r.stdout + r.stderr

    def case(name, ok, out):
        nonlocal total
        total += 1
        print(f'{"ok  " if ok else "FAIL"} {name}')
        if not ok:
            fails.append(name)
            print('     ' + out.strip().replace('\n', '\n     '))

    try:
        fake = tmp / 'fake_editor.py'
        fake.write_text(FAKE_EDITOR, encoding='utf-8')
        editor = ['--editor-cmd', f'{shlex.quote(sys.executable)} {shlex.quote(str(fake))}']
        proj = tmp / 'CourierRun'
        proj.mkdir()
        uproject = proj / 'CourierRun.uproject'
        uproject.write_text('{"FileVersion": 3, "EngineAssociation": "", "Modules": []}\n', encoding='utf-8')
        scripts = {}
        for name, body in (('good', GOOD_SCRIPT), ('raising', RAISING_SCRIPT), ('silent', SILENT_SCRIPT),
                           ('noout', NO_OUT_SCRIPT)):
            scripts[name] = tmp / f'{name}.py'
            scripts[name].write_text(body, encoding='utf-8')
        base = ['python', '--project', str(uproject)] + editor
        out_file = tmp / 'report.json'
        code, out = run(base + ['--script', str(scripts['good']), '--out', str(out_file),
                                '--env', 'COURIER_ROOT=/Game/CourierRun/Props'])
        data = json.loads(out_file.read_text(encoding='utf-8')) if out_file.is_file() else {}
        case('a script that writes its JSON and prints the sentinel passes',
             code == 0 and out.strip().splitlines()[-1].startswith(f'{TOOL}: PASS')
             and data.get('root') == '/Game/CourierRun/Props' and '-run=pythonscript' in out, out)
        code, out = run(base + ['--script', str(scripts['good']), '--full-editor'])
        case('--full-editor uses -ExecutePythonScript', code == 0 and '-ExecutePythonScript=' in out
             and '-run=pythonscript' not in out, out)
        code, out = run(base + ['--script', str(scripts['raising']), '--max-list', '50'])
        case('a script that raises is FAIL with its error lines', code == 2 and 'MARKER error' in out
             and 'RuntimeError' in out, out)
        code, out = run(base + ['--script', str(scripts['silent'])])
        case('no sentinel is UNVERIFIED', code == 3 and 'never reached its end' in out, out)
        code, out = run(base + ['--script', str(scripts['noout'])])
        case('a sentinel with no JSON file is FAIL', code == 2 and 'not a JSON file' in out, out)
        code, out = run(base + ['--script', str(scripts['good'])], env={'editor_run_fake_exit': '3'})
        case('another exit code is FAIL', code == 2 and 'exit code 3, expected 0' in out, out)
        start = time.monotonic()
        code, out = run(base + ['--script', str(scripts['good']), '--timeout', '2'], env={'editor_run_fake_hang': '1'})
        case('a hang is ended at the timeout and is UNVERIFIED',
             code == 3 and 'timeout after 2' in out and time.monotonic() - start < 60, out)
        code, out = run(['run', '--project', str(uproject)] + editor +
                        ['--', '-ExecCmds=Automation RunTest CourierRun;Quit'])
        case('run: an automation exit code of 1 is FAIL', code == 2 and 'non-zero exit code' in out, out)
        code, out = run(['run', '--project', str(uproject), '--sentinel'] + editor + ['--', '-ExecCmds=Quit'])
        case('run --sentinel with no sentinel is UNVERIFIED', code == 3, out)
        reused = tmp / 'reused.log'
        reused.write_text('LogTemp: Display: UNREAL_DEV_DONE an earlier run\n', encoding='utf-8')
        code, out = run(['run', '--project', str(uproject), '--sentinel', '--log', str(reused)] + editor
                        + ['--', '-ExecCmds=Quit'])
        case('a reused --log file from an earlier run is not judged', code == 3 and 'earlier run' not in out, out)
        spaced = tmp / 'with space'
        spaced.mkdir()
        shutil.copy(scripts['good'], spaced / 'good.py')
        reused.write_text('LogTemp: Display: UNREAL_DEV_DONE an earlier run\n', encoding='utf-8')
        code, out = run(base + ['--script', str(spaced / 'good.py'), '--log', str(reused), '--dry-run'])
        case('--dry-run prints the documented quoted form, runs nothing and keeps --log',
             code == 3 and '-script="' in out and 'dry run' in out and reused.exists(), out)
        code, out = run(['python', '--project', str(uproject), '--script', str(scripts['good'])])
        case('no engine root and no binary is UNVERIFIED', code == 3 and 'UE_ROOT' in out, out)
        eng = tmp / 'UE' / 'Engine'
        (eng / 'Binaries' / 'Linux').mkdir(parents=True)
        (eng / 'Binaries' / 'Linux' / 'UnrealEditor').write_text('', encoding='utf-8')
        (eng / 'Binaries' / 'Linux' / 'UnrealEditor.debug').write_text('', encoding='utf-8')
        (eng / 'Binaries' / 'Win64').mkdir()
        (eng / 'Binaries' / 'Win64' / 'UnrealEditor-Cmd.exe').write_text('', encoding='utf-8')
        (eng / 'Binaries' / 'Win64' / 'UnrealEditor.exe').write_text('', encoding='utf-8')
        mac = eng / 'Binaries' / 'Mac' / 'nested' / 'two' / 'three'
        mac.mkdir(parents=True)
        (mac / 'UnrealEditor').write_text('', encoding='utf-8')
        (mac / 'UnrealEditor.txt').write_text('', encoding='utf-8')
        code, out = run(['which'], env={'UE_ROOT': str(tmp / 'UE')})
        case('which lists every editor binary and picks UnrealEditor-Cmd',
             code == 0 and out.count('found: ') == 4 and 'UnrealEditor-Cmd.exe (from UE_ROOT)' in out
             and '.debug' not in out, out)
        code, out = run(['which', '--engine', str(eng)])
        case('which accepts the Engine folder itself', code == 0 and 'from --engine' in out, out)
        code, out = run(['which', '--engine', str(tmp)])
        case('which on a folder with no Engine/Binaries is UNVERIFIED', code == 3, out)
        code, out = run(['python', '--project', str(tmp / 'nope.uproject'), '--script', str(scripts['good'])] + editor)
        case('a missing .uproject is refused (exit 1)', code == 1, out)
        code, out = run(['run', '--project', str(uproject)] + editor)
        case('run with no editor arguments is a usage error (exit 1)', code == 1, out)
        code, out = run(['--no-such-flag'])
        case('a bad flag is a usage error (exit 1)', code == 1, out)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print(f'{TOOL} selftest: {"PASS" if not fails else "FAIL"} {total - len(fails)}/{total}')
    return 0 if not fails else 1


if __name__ == '__main__':
    sys.exit(main())
