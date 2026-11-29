#!/usr/bin/env python3
"""uat_run.py: compose, lint, run and judge a RunUAT BuildCookRun command.

  python3 uat_run.py compose --project /work/CourierRun/CourierRun.uproject --platform Win64 \
      --config Shipping --stages build,cook,stage,package
  python3 uat_run.py lint -- RunUAT.bat BuildCookRun -project=C:/Work/CourierRun/CourierRun.uproject -clientconfig=Development -Build -Cook
  python3 uat_run.py run --engine /opt/UnrealEngine --project /work/CourierRun/CourierRun.uproject \
      --platform Linux --config Development --stages build,cook,stage,package \
      --log-out build/uat.log --expect build/out --timeout 7200
  python3 uat_run.py classify build/uat.log --exit-code 0 --expect build/out
  python3 uat_run.py --selftest

compose prints the command; lint checks one (the flags this script knows, the configuration, the
cook commandlet's arguments used by mistake, the stage order) and passes every other flag through
as "unchecked": `RunUAT BuildCookRun -Help` lists them for the engine in use. run finds RunUAT
under --engine or $UE_ROOT (Engine/Build/BatchFiles/RunUAT.bat on Windows, RunUAT.sh elsewhere),
or takes --uat PATH, runs it under a wall-clock timeout, keeps the whole log, and classifies it.
classify judges a log that already exists.

The verdict of a run: the process exit code, the log's Error and Fatal lines (a category token
followed by a verbosity word; heuristic, since the line layout is not documented), and the
outputs named with --expect, which must exist afterwards. The first error line and its category
name the part of the build that failed. A run with no --expect rests on the exit code and the
log alone, and says so.

Exit codes: 0 PASS (lint: no problem); 2 FAIL (a lint problem, a non-zero exit, an Error or Fatal
line, a missing --expect output); 3 UNVERIFIED (no RunUAT found, a timeout, an empty or missing
log); 1 usage error or a failed selftest. The last line is the verdict:
`uat_run: PASS|FAIL|UNVERIFIED ...`. Standard library only.
"""
import argparse
import os
import pathlib
import shlex
import subprocess
import shutil
import sys
import tempfile
import time

TOOL = 'uat_run'
CONFIGS = {'debug': 'Debug', 'debuggame': 'DebugGame', 'development': 'Development',
           'shipping': 'Shipping', 'test': 'Test'}
STAGES = ('build', 'cook', 'stage', 'package', 'run')
STAGE_FLAG = {'build': '-Build', 'cook': '-Cook', 'stage': '-Stage', 'package': '-Package', 'run': '-Run'}
VALUE_FLAGS = ('-project=', '-platform=', '-clientconfig=', '-scriptsforproject=')
KNOWN_PLATFORMS = ('Win64', 'Mac', 'Linux')
COMMANDLET_ONLY = ('-run=', '-targetplatform=', '-cookonthefly', '-map=')

# Between the shared:unreal_log_markers markers: a copy of tools/shared-blocks/unreal_log_markers.py;
# check-consistency keeps every copy equal.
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


class Harness(Exception):
    """Nothing could be run or read."""


# ---------------------------------------------------------------- compose and lint

def compose(uat: str, project: str, platform: str, config: str, stages: list, extra: list) -> list:
    proj = str(pathlib.Path(project).expanduser().resolve())
    cmd = [uat, f'-ScriptsForProject={proj}', 'BuildCookRun', f'-project={proj}']
    if platform:
        cmd.append(f'-platform={platform}')
    if config:
        cmd.append(f'-clientconfig={CONFIGS.get(config.lower(), config)}')
    cmd += [STAGE_FLAG[s] for s in STAGES if s in stages]
    return cmd + list(extra)


def lint(argv: list) -> tuple:
    """(problems, warnings, unchecked) for one RunUAT command line."""
    problems, warns, unchecked = [], [], []
    lowered = [a.lower() for a in argv]
    if 'buildcookrun' not in lowered:
        problems.append('FAIL no BuildCookRun command in the line')
        return problems, warns, unchecked
    after = argv[lowered.index('buildcookrun') + 1:]
    values, stages = {}, set()
    for arg in after:
        low = arg.lower()
        if any(low.startswith(p) for p in COMMANDLET_ONLY):
            if low.startswith('-targetplatform='):
                warns.append(f'WARN {arg}: the cook commandlet spells it -targetplatform=; BuildCookRun takes -platform=')
            else:
                problems.append(f'FAIL {arg}: an argument of the cook commandlet (UnrealEditor-Cmd -run=cook), not of BuildCookRun')
            continue
        key = next((p for p in VALUE_FLAGS if low.startswith(p)), None)
        if key:
            value = arg[len(key):].strip('"')
            if key in values and values[key] != value:
                problems.append(f'FAIL {key} given twice with different values: {values[key]!r} and {value!r}')
            values[key] = value
            continue
        stage = next((s for s, f in STAGE_FLAG.items() if low == f.lower()), None)
        if stage:
            stages.add(stage)
            continue
        if low == '-help':
            continue
        unchecked.append(arg)
    proj = values.get('-project=')
    if not proj:
        problems.append('FAIL no -project=: name the .uproject')
    elif not proj.lower().endswith('.uproject'):
        problems.append(f'FAIL -project={proj}: not a .uproject file')
    elif not pathlib.Path(proj).expanduser().is_file():
        problems.append(f'FAIL -project={proj}: no such file (give an absolute path)')
    config = values.get('-clientconfig=')
    if config is None:
        warns.append('WARN no -clientconfig=: name Development, Test or Shipping rather than take a default')
    elif config.lower() not in CONFIGS:
        problems.append(f'FAIL -clientconfig={config}: not one of {", ".join(CONFIGS.values())}')
    platform = values.get('-platform=')
    if platform is None:
        warns.append('WARN no -platform=: name the target platform')
    elif platform not in KNOWN_PLATFORMS:
        known = ', '.join(KNOWN_PLATFORMS)
        warns.append(f'WARN -platform={platform}: not checked here (known: {known})')
    if not stages:
        warns.append('WARN no stage switch (-Build -Cook -Stage -Package -Run): nothing to build is named')
    if 'package' in stages and 'stage' not in stages:
        warns.append('WARN -Package without -Stage: packaging works on the staged copy; request -Stage too')
    if 'stage' in stages and 'cook' not in stages:
        warns.append('WARN -Stage without -Cook: the staged content is whatever an earlier cook left')
    return problems, warns, unchecked


def print_lint(problems, warns, unchecked) -> None:
    for line in warns + problems:
        print(line)
    for arg in unchecked:
        print(f'NOTE unchecked {arg}: see RunUAT BuildCookRun -Help')


# ---------------------------------------------------------------- run and classify

def find_uat(engine: str) -> pathlib.Path:
    root = engine or os.environ.get('UE_ROOT', '')
    if not root:
        raise Harness('no engine: give --engine PATH, set UE_ROOT, or give --uat PATH')
    batch = pathlib.Path(root).expanduser() / 'Engine' / 'Build' / 'BatchFiles'
    name = 'RunUAT.bat' if os.name == 'nt' else 'RunUAT.sh'
    found = sorted(batch.glob(name))
    if not found:
        raise Harness(f'no {name} under {batch}')
    print(f'found {found[0]}')
    return found[0]


def classify(text: str, exit_code, expect: list, stages: list) -> tuple:
    """(problems, warnings, summary) for one UAT log and its exit code."""
    problems, warns = [], []
    if not text.strip():
        raise Harness('the log is empty')
    found = unreal_log_markers(text)
    bad = found['fatal'] + found['error']
    bad.sort()
    if exit_code not in (None, 0):
        problems.append(f'FAIL exit code {exit_code}')
    for no, category, line in bad[:5]:
        problems.append(f'FAIL line {no} ({category}): {line.strip()[:200]}')
    if len(bad) > 5:
        problems.append(f'FAIL {len(bad) - 5} more Error or Fatal lines')
    if bad:
        no, category, _line = bad[0]
        problems.append(f'FAIL first error at line {no}, category {category}'
                        + (f'; stages requested: {", ".join(stages)}' if stages else ''))
    for path in expect:
        if not pathlib.Path(path).exists():
            problems.append(f'FAIL expected output missing: {path}')
    if not expect:
        warns.append('WARN no --expect output named: the verdict rests on the exit code and the log')
    if exit_code is None:
        warns.append('WARN no --exit-code given: the process result is unknown')
    summary = (f"{len(found['error'])} errors, {len(found['fatal'])} fatal, {len(found['warning'])} warnings, "
               f'{len(expect)} outputs expected')
    return problems, warns, summary


def run_uat(cmd: list, timeout: float, log_out: str) -> tuple:
    argv = ([sys.executable] + cmd) if cmd[0].endswith('.py') else cmd
    started = time.monotonic()
    try:
        proc = subprocess.run(argv, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=timeout)
        out, code = proc.stdout, proc.returncode
    except subprocess.TimeoutExpired as e:
        out, code = e.stdout or b'', None
    except OSError as e:
        raise Harness(f'could not start {argv[0]}: {e}') from None
    text = out.decode('utf-8', errors='replace')
    if log_out:
        pathlib.Path(log_out).parent.mkdir(parents=True, exist_ok=True)
        pathlib.Path(log_out).write_text(text, encoding='utf-8')
    return text, code, time.monotonic() - started


def stages_of(arg: str) -> list:
    stages = [s.strip().lower() for s in arg.split(',') if s.strip()]
    bad = [s for s in stages if s not in STAGES]
    if bad:
        raise ValueError(f'unknown stage {bad[0]!r} (stages: {", ".join(STAGES)})')
    return stages


def cmd_compose(a) -> int:
    cmd = compose(a.uat or 'RunUAT', a.project, a.platform, a.config, stages_of(a.stages), a.extra or [])
    problems, warns, unchecked = lint(cmd)
    print(shlex.join(cmd))
    print_lint(problems, warns, unchecked)
    print(f'{TOOL}: {"FAIL" if problems else "PASS"} compose: {len(problems)} problems, {len(warns)} warnings, '
          f'{len(unchecked)} unchecked flags')
    return 2 if problems else 0


def cmd_lint(a) -> int:
    if not a.command:
        print(f'{TOOL}: error: give the command after --', file=sys.stderr)
        return 1
    argv = a.command[0].split() if len(a.command) == 1 else a.command
    problems, warns, unchecked = lint(argv)
    print_lint(problems, warns, unchecked)
    print(f'{TOOL}: {"FAIL" if problems else "PASS"} lint: {len(problems)} problems, {len(warns)} warnings, '
          f'{len(unchecked)} unchecked flags')
    return 2 if problems else 0


def cmd_classify(a) -> int:
    try:
        text = pathlib.Path(a.log).read_text(encoding='utf-8', errors='replace')
        problems, warns, summary = classify(text, a.exit_code, a.expect or [], [])
    except (OSError, Harness) as e:
        print(f'{TOOL}: UNVERIFIED {e}')
        return 3
    for line in warns + problems:
        print(line)
    print(f'{TOOL}: {"FAIL" if problems else "PASS"} {summary}')
    return 2 if problems else 0


def cmd_run(a) -> int:
    stages = stages_of(a.stages)
    try:
        uat = str(pathlib.Path(a.uat).expanduser()) if a.uat else str(find_uat(a.engine))
        if a.uat and not pathlib.Path(uat).is_file():
            raise Harness(f'{uat}: no such file')
    except Harness as e:
        print(f'{TOOL}: UNVERIFIED {e}')
        return 3
    cmd = compose(uat, a.project, a.platform, a.config, stages, a.extra or [])
    problems, warns, unchecked = lint(cmd)
    print('running: ' + shlex.join(cmd))
    print_lint(problems, warns, unchecked)
    if problems:
        print(f'{TOOL}: FAIL the command did not pass lint; nothing was run')
        return 2
    try:
        text, code, seconds = run_uat(cmd, a.timeout, a.log_out)
    except Harness as e:
        print(f'{TOOL}: UNVERIFIED {e}')
        return 3
    if code is None:
        print(f'{TOOL}: UNVERIFIED timeout after {a.timeout:g} s; the log so far is in {a.log_out or "(not kept)"}')
        return 3
    print(f'RunUAT exit {code} after {seconds:.0f} s; log {a.log_out or "(not kept)"}')
    try:
        problems, warns, summary = classify(text, code, a.expect or [], stages)
    except Harness as e:
        print(f'{TOOL}: UNVERIFIED {e}')
        return 3
    for line in warns + problems:
        print(line)
    print(f'{TOOL}: {"FAIL" if problems else "PASS"} {summary}')
    return 2 if problems else 0


# ---------------------------------------------------------------- selftest

FAKE_UAT = '''
import pathlib, sys, time
here = pathlib.Path(__file__).parent
mode = (here / 'mode.txt').read_text().strip()
args = sys.argv[1:]
print('Automation.ParseCommandLine: Parsing Command Line: ' + ' '.join(args))
stamp = '[2026.01.01-00.00.00:000][  0]'
if mode == 'hang':
    time.sleep(30)
if mode == 'cookfail' and '-Cook' in args:
    print(stamp + 'LogTemp: Error: could not save package /Game/CourierRun/Maps/Rooftops')
    sys.exit(1)
if mode == 'quietfail':
    sys.exit(0)
print(stamp + 'LogTemp: Warning: a texture has no mips')
out = here / 'out'
out.mkdir(exist_ok=True)
(out / 'CourierRun.txt').write_text('packaged')
sys.exit(0)
'''


def selftest() -> int:
    tmp = pathlib.Path(tempfile.mkdtemp(prefix='uat-run-'))
    try:
        return _selftest(tmp)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _selftest(tmp: pathlib.Path) -> int:
    project = tmp / 'CourierRun' / 'CourierRun.uproject'
    project.parent.mkdir()
    project.write_text('{"FileVersion": 3}', encoding='utf-8')
    fake = tmp / 'fake_uat.py'
    fake.write_text(FAKE_UAT, encoding='utf-8')
    results = []

    def case(label, want, argv):
        code = main(argv)
        results.append(code == want)
        print(f'{"ok  " if code == want else "FAIL"} {label}: exit {code} (want {want})')

    base = ['--project', str(project), '--platform', 'Win64', '--config', 'Shipping']
    case('compose a full build, cook, stage and package', 0, ['compose'] + base + ['--stages', 'build,cook,stage,package'])
    p = str(project)
    case('lint: a clean line', 0, ['lint', '--', 'RunUAT.bat', 'BuildCookRun', f'-project={p}', '-platform=Win64',
                                   '-clientconfig=Development', '-Build', '-Cook', '-Stage', '-Package'])
    case('lint: a configuration that does not exist', 2, ['lint', '--', 'RunUAT.sh', 'BuildCookRun', f'-project={p}',
                                                         '-clientconfig=Release', '-Cook'])
    case('lint: the cook commandlet argument in a UAT line', 2, ['lint', '--', 'RunUAT.sh', 'BuildCookRun',
                                                                 f'-project={p}', '-run=cook', '-Cook'])
    case('lint: no -project=', 2, ['lint', '--', 'RunUAT.sh', 'BuildCookRun', '-clientconfig=Shipping', '-Cook'])
    case('lint: a project file that is not there', 2, ['lint', '--', 'RunUAT.sh', 'BuildCookRun',
                                                       f'-project={tmp / "Missing.uproject"}', '-Cook'])
    case('lint: -project= given twice', 2, ['lint', '--', 'RunUAT.sh', 'BuildCookRun', f'-project={p}',
                                            f'-project={tmp / "Other.uproject"}', '-Cook'])
    case('lint: no BuildCookRun at all', 2, ['lint', '--', 'RunUAT.sh', 'BuildGraph', '-target=x'])
    case('lint: unknown flags pass as unchecked', 0, ['lint', '--', 'RunUAT.sh', 'BuildCookRun', f'-project={p}',
                                                      '-platform=Linux', '-clientconfig=Test', '-Cook', '-Stage',
                                                      '-nomcp'])

    expect = str(tmp / 'out')
    run = ['run', '--uat', str(fake), '--stages', 'build,cook,stage,package', '--timeout', '20'] + base
    (tmp / 'mode.txt').write_text('ok')
    case('run: a build that writes its output', 0, run + ['--expect', expect, '--log-out', str(tmp / 'ok.log')])
    log_kept = (tmp / 'ok.log').is_file() and 'ParseCommandLine' in (tmp / 'ok.log').read_text()
    results.append(log_kept)
    print(f'{"ok  " if log_kept else "FAIL"} run: the whole log is kept')
    (tmp / 'out' / 'CourierRun.txt').unlink()
    (tmp / 'out').rmdir()
    (tmp / 'mode.txt').write_text('cookfail')
    case('run: an error line and exit 1 in the cook', 2, run + ['--expect', expect])
    (tmp / 'mode.txt').write_text('quietfail')
    case('run: exit 0 but the expected output is missing', 2, run + ['--expect', expect])
    (tmp / 'mode.txt').write_text('hang')
    case('run: a hang ends at the timeout', 3, ['run', '--uat', str(fake), '--stages', 'cook', '--timeout', '1'] + base)
    env_root = os.environ.pop('UE_ROOT', None)
    try:
        case('run: no engine and no --uat', 3, ['run', '--stages', 'cook'] + base)
    finally:
        if env_root is not None:
            os.environ['UE_ROOT'] = env_root
    case('run: lint refuses before running', 2, ['run', '--uat', str(fake), '--stages', 'cook', '--project', p,
                                                 '--config', 'Release'])

    (tmp / 'logs').mkdir()
    (tmp / 'logs' / 'clean.log').write_text('[x]LogTemp: Display: done\n')
    (tmp / 'logs' / 'fatal.log').write_text('[x]LogTemp: Fatal: out of memory while cooking\n')
    (tmp / 'logs' / 'error.log').write_text('[x]LogTemp: Error: could not save package /Game/CourierRun/Props/SM_Parcel\n')
    (tmp / 'logs' / 'empty.log').write_text('')
    case('classify: a clean log with exit 0', 0, ['classify', str(tmp / 'logs' / 'clean.log'), '--exit-code', '0'])
    case('classify: a Fatal line', 2, ['classify', str(tmp / 'logs' / 'fatal.log'), '--exit-code', '0'])
    case('classify: an Error line with exit 0', 2, ['classify', str(tmp / 'logs' / 'error.log'), '--exit-code', '0'])
    case('classify: an empty log', 3, ['classify', str(tmp / 'logs' / 'empty.log')])
    case('classify: a missing log', 3, ['classify', str(tmp / 'logs' / 'none.log')])
    case('usage: an unknown stage', 1, ['compose', '--project', p, '--stages', 'archive'])
    case('usage: an unknown flag', 1, ['--no-such-flag'])

    ok = all(results)
    print(f'{TOOL} selftest: {"PASS" if ok else "FAIL"} {sum(results)}/{len(results)}')
    return 0 if ok else 1


# ---------------------------------------------------------------- main

class UsageParser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        self.exit(1, f'{self.prog}: error: {message}\n')


def build_parser() -> argparse.ArgumentParser:
    ap = UsageParser(prog=TOOL, description=__doc__.split('\n')[0])
    sub = ap.add_subparsers(dest='cmd', parser_class=UsageParser)

    def target_args(p):
        p.add_argument('--project', required=True, help='the .uproject')
        p.add_argument('--platform', help='the target platform (-platform=), e.g. Win64, Linux, Mac')
        p.add_argument('--config', help='Debug, DebugGame, Development, Test or Shipping (-clientconfig=)')
        p.add_argument('--stages', default='build,cook,stage,package', help='comma list of build,cook,stage,package,run')
        p.add_argument('--extra', action='append', metavar='ARG', help='one more BuildCookRun argument, passed unchecked')

    c = sub.add_parser('compose', help='print the command')
    target_args(c)
    c.add_argument('--uat', help='the RunUAT path to put in the line (default: RunUAT)')
    li = sub.add_parser('lint', help='check a command given after --')
    li.add_argument('command', nargs=argparse.REMAINDER)
    r = sub.add_parser('run', help='run under a timeout, keep the log, classify it')
    target_args(r)
    r.add_argument('--engine', help='the engine root (default: $UE_ROOT)')
    r.add_argument('--uat', help='an explicit RunUAT script (a .py path runs with this interpreter)')
    r.add_argument('--timeout', type=float, default=7200.0, help='wall clock in seconds (default 7200)')
    r.add_argument('--log-out', help='keep the whole log here')
    r.add_argument('--expect', action='append', metavar='PATH', help='an output that must exist afterwards')
    k = sub.add_parser('classify', help='judge an existing log')
    k.add_argument('log')
    k.add_argument('--exit-code', type=int, help='the process exit code, when known')
    k.add_argument('--expect', action='append', metavar='PATH', help='an output that must exist')
    return ap


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] in ('selftest', '--selftest'):
        return selftest()
    ap = build_parser()
    try:
        a = ap.parse_args(argv)
    except SystemExit as e:
        return int(e.code) if isinstance(e.code, int) else 1
    if not a.cmd:
        ap.print_usage(sys.stderr)
        return 1
    if a.cmd == 'lint' and a.command and a.command[0] == '--':
        a.command = a.command[1:]
    try:
        handler = {'compose': cmd_compose, 'lint': cmd_lint, 'run': cmd_run, 'classify': cmd_classify}[a.cmd]
        return handler(a)
    except ValueError as e:
        print(f'{TOOL}: error: {e}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
