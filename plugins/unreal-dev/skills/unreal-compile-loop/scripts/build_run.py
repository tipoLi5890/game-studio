#!/usr/bin/env python3
"""build_run.py: run an Unreal build from the command line under a wall-clock timeout, keep the whole log,
and judge it by its error lines as well as its exit code; or read a saved build log the same way.

  build_run.py run --target T --platform P --configuration C --project X.uproject [--module M]
                   [--engine ROOT | --build-script PATH] [--timeout S] [--log-out FILE] [--max-errors N]
                   [--print-only] [-- EXTRA ARGS...]
      Composes `<build script> -Target="T P C" -Project="X.uproject" [-Module="M"] EXTRA...` and runs it.
      The build script comes from --build-script, or is found under <ROOT>/Engine/Build/BatchFiles/
      (ROOT from --engine or $UE_ROOT): Build.bat on Windows; elsewhere a search of the platform
      subfolders for a Build.* script (each one found is printed; --build-script when the search
      finds none or several). A .py build script runs under this Python
      (the selftest's fake tool uses that). --print-only prints the command and exits 0 without running.
  build_run.py log FILE [--max-errors N]
      Reads a saved build log; no build runs.
  build_run.py selftest                  (or --selftest)

The log is kept (--log-out, else a temp file whose path is printed). Each of the first error lines is an
`ERROR <kind> line <n>: <text>` line; kinds: header-tool (a header with a reflection macro or a
.generated.h in the message), include (a header not found), link (an unresolved or undefined symbol),
rules (a C# error in a .Build.cs or .Target.cs), compile (another compiler error), build-tool (a line that
starts with ERROR: or Error:). The patterns are heuristic: the build tool's own line layout is not
documented, so read the log when the kind is "compile" or "build-tool". For the module, macro or body an
include or link error lacks, pass the log to unreal-modules-build's module_graph.py classify.

Verdict (the last line, `build-run: PASS|FAIL|UNVERIFIED ...`):
  PASS        exit 0 and no error line (a `log` PASS only means no error line: the log alone cannot show
              that the build finished)
  FAIL        an error line, or a non-zero exit with none (then read the log's end)
  UNVERIFIED  no engine or build script, the tool did not start, a timeout, or no output at all
Exit codes: 0 PASS · 2 FAIL · 3 UNVERIFIED · 1 usage error or a failed selftest. Standard library only.
"""
import argparse
import contextlib
import io
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import time

TOOL = 'build-run'

ERROR_KINDS = (
    ('include', re.compile(r"Cannot open include file|'[^']+' file not found|No such file or directory")),
    ('link', re.compile(r'\berror LNK\d{4}\b|unresolved external symbol|undefined symbol|Undefined symbols for architecture'
                        r'|undefined reference to|linker command failed')),
    ('rules', re.compile(r'\berror CS\d{4}\b')),
    ('header-tool', re.compile(r'\b(UCLASS|USTRUCT|UENUM|UPROPERTY|UFUNCTION|GENERATED_BODY)\b|\.generated\.h')),
    ('compile', re.compile(r'\berror C\d{4}\b|:\s*(?:fatal )?error\s*:')),
    ('build-tool', re.compile(r'^\s*(?:ERROR|Error)\s*:')),
)
ERROR_GATE = re.compile(r'\berror\b|Undefined symbols for architecture', re.I)
NOT_ERROR = re.compile(r'\b\d+\s+error\(s\)|\b0 errors?\b|\bwarning\b(?!.*\berror\b)', re.I)
WARNING = re.compile(r'\bwarning C\d{4}\b|:\s*warning\s*:|\bwarning CS\d{4}\b|^\s*(?:WARNING|Warning)\s*:')
HINTS = {
    'header-tool': 'reflection: unreal-cpp-reflection (reflection_lint.py on the header named)',
    'include': 'a header not found: unreal-modules-build (module_graph.py classify on this log)',
    'link': 'a symbol not found: unreal-modules-build (module_graph.py classify on this log)',
    'rules': 'a rules file does not compile: unreal-modules-build',
    'compile': 'a C++ error: fix the first one and rebuild before reading the rest',
    'build-tool': 'the build tool refused before compiling: read the lines around it',
}


def classify_line(line):
    if not ERROR_GATE.search(line) or NOT_ERROR.search(line):
        return None
    for kind, rx in ERROR_KINDS:
        if rx.search(line):
            return kind
    return None


def scan(text, max_errors):
    errors, warnings, seen = [], 0, set()
    for n, line in enumerate(text.splitlines(), 1):
        kind = classify_line(line)
        if kind:
            key = line.strip()
            if key not in seen:
                seen.add(key)
                errors.append((n, kind, key))
        elif WARNING.search(line):
            warnings += 1
    return errors, warnings


def report(errors, warnings, max_errors, stream):
    for n, kind, text in errors[:max_errors]:
        excerpt = text if len(text) <= 200 else text[:197] + '...'
        print(f'ERROR {kind} line {n}: {excerpt}', file=stream)
    if len(errors) > max_errors:
        print(f'... {len(errors) - max_errors} more error lines in the log', file=stream)
    if errors:
        first = errors[0][1]
        print(f'HINT the first error is {first}: {HINTS[first]}', file=stream)


def find_build_script(engine, stream):
    """The platform build script under the engine, or (None, reason)."""
    root = pathlib.Path(engine)
    candidates = [root / 'Engine' / 'Build' / 'BatchFiles', root / 'Build' / 'BatchFiles']
    batch = next((c for c in candidates if c.is_dir()), None)
    if batch is None:
        return None, f'no Engine/Build/BatchFiles under {root}'
    if os.name == 'nt':
        found = sorted(batch.glob('Build.bat'))
    else:
        found = sorted(p for p in batch.glob('*/Build.*') if p.suffix.lower() != '.bat')
        host = {'darwin': 'Mac', 'linux': 'Linux'}.get(sys.platform)
        preferred = [p for p in found if p.parent.name == host]
        for p in found:
            print(f'found build script: {p}', file=stream)
        found = preferred or found
    if not found:
        return None, f'no build script under {batch}; pass --build-script PATH'
    if len(found) > 1:
        return None, 'several build scripts: ' + ', '.join(map(str, found)) + '; pass --build-script PATH'
    print(f'build script: {found[0]}', file=stream)
    return found[0], None


def compose(script, a):
    cmd = [sys.executable, str(script)] if str(script).endswith('.py') else [str(script)]
    cmd.append(f'-Target={a.target} {a.platform} {a.configuration}')
    cmd.append(f'-Project={a.project}')
    if a.module:
        cmd.append(f'-Module={a.module}')
    return cmd + list(a.extra or [])


def shown(cmd):
    return ' '.join(f'"{c}"' if ' ' in c else c for c in cmd)


def run_build(a, stream):
    script = a.build_script
    if script is None:
        engine = a.engine or os.environ.get('UE_ROOT')
        if not engine:
            print(f'{TOOL}: UNVERIFIED no engine: pass --engine ROOT, set UE_ROOT, or pass --build-script PATH', file=stream)
            return 3
        script, reason = find_build_script(engine, stream)
        if script is None:
            print(f'{TOOL}: UNVERIFIED {reason}', file=stream)
            return 3
    elif not pathlib.Path(script).is_file():
        print(f'{TOOL}: UNVERIFIED --build-script {script} is not a file', file=stream)
        return 3
    cmd = compose(script, a)
    print(f'command: {shown(cmd)}', file=stream)
    if a.print_only:
        return 0
    log_path = pathlib.Path(a.log_out) if a.log_out else pathlib.Path(tempfile.gettempdir()) / f'build-run-{int(time.time())}.log'
    start = time.monotonic()
    try:
        proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=a.timeout)
        output, code, timed_out = proc.stdout.decode('utf-8', errors='replace'), proc.returncode, False
    except subprocess.TimeoutExpired as e:
        output = (e.output or b'').decode('utf-8', errors='replace')
        code, timed_out = None, True
    except OSError as e:
        print(f'{TOOL}: UNVERIFIED the build tool did not start: {e}', file=stream)
        return 3
    elapsed = time.monotonic() - start
    try:
        log_path.write_text(output, encoding='utf-8')
        print(f'log: {log_path}', file=stream)
    except OSError as e:
        print(f'log: not written ({e})', file=stream)
    errors, warnings = scan(output, a.max_errors)
    report(errors, warnings, a.max_errors, stream)
    if timed_out:
        print(f'{TOOL}: UNVERIFIED timed out after {a.timeout:g} s; {len(errors)} error lines so far', file=stream)
        return 3
    if not output.strip():
        print(f'{TOOL}: UNVERIFIED exit {code} and no output: nothing to judge', file=stream)
        return 3
    if errors:
        print(f'{TOOL}: FAIL exit {code}, {len(errors)} error lines, {warnings} warning lines, {elapsed:.0f} s', file=stream)
        return 2
    if code != 0:
        print(f'{TOOL}: FAIL exit {code} and no error line matched: read the end of the log', file=stream)
        return 2
    print(f'{TOOL}: PASS exit 0, 0 error lines, {warnings} warning lines, {elapsed:.0f} s', file=stream)
    return 0


def read_log(a, stream):
    try:
        text = pathlib.Path(a.file).read_text(encoding='utf-8', errors='replace')
    except OSError as e:
        print(f'{TOOL}: UNVERIFIED {e}', file=stream)
        return 3
    if not text.strip():
        print(f'{TOOL}: UNVERIFIED {a.file} is empty', file=stream)
        return 3
    errors, warnings = scan(text, a.max_errors)
    report(errors, warnings, a.max_errors, stream)
    lines = len(text.splitlines())
    if errors:
        print(f'{TOOL}: FAIL {len(errors)} error lines, {warnings} warning lines in {lines} lines', file=stream)
        return 2
    print(f'{TOOL}: PASS 0 error lines, {warnings} warning lines in {lines} lines (a log alone does not show the build finished)', file=stream)
    return 0


# ---------- selftest ----------

FAKE_TOOL = r'''
import sys, time
args = sys.argv[1:]
mode = open(sys.argv[0] + '.mode').read().strip()
if mode == 'mute':
    sys.exit(0)
print('fake build tool ' + ' '.join(args))
if mode == 'ok':
    print('Building CourierRunEditor...')
    print('Sentry.cpp(12): warning C4996: a deprecated call')
    sys.exit(0)
if mode == 'lies':
    print('Sentry.cpp(3): error C2065: undeclared identifier')
    sys.exit(0)
if mode == 'link':
    print(r'Sentry.h(14): Error: UFUNCTION specifier not understood')
    print('Sentry.cpp.obj : error LNK2019: unresolved external symbol "void __cdecl ASentry::ReportCourier(class APawn *)"')
    print('Build failed with 2 error(s).')
    sys.exit(6)
if mode == 'silent-fail':
    print('Building CourierRunEditor...')
    sys.exit(5)
if mode == 'hang':
    print('Building CourierRunEditor...', flush=True)
    time.sleep(30)
'''


def selftest():
    tmp = pathlib.Path(tempfile.mkdtemp(prefix='build-run-'))
    results = []

    def expect(label, cond):
        results.append(bool(cond))
        print(f'{"ok  " if cond else "FAIL"} {label}')

    class Sink:
        def __init__(self):
            self.text = ''

        def write(self, s):
            self.text += s

    fake = tmp / 'fake_build.py'
    fake.write_text(FAKE_TOOL, encoding='utf-8')
    project = tmp / 'CourierRun' / 'CourierRun.uproject'
    project.parent.mkdir()
    project.write_text('{"FileVersion": 3}', encoding='utf-8')

    def build(mode, *extra, timeout='60', env_root=None):
        (tmp / 'fake_build.py.mode').write_text(mode, encoding='utf-8')
        argv = ['run', '--target', 'CourierRunEditor', '--platform', 'Mac', '--configuration', 'Development',
                '--project', str(project), '--module', 'CourierRun', '--timeout', timeout,
                '--log-out', str(tmp / f'{mode}.log')] + list(extra)
        if not any(x in extra for x in ('--engine',)) and '--no-script' not in extra:
            argv += ['--build-script', str(fake)]
        argv = [x for x in argv if x != '--no-script']
        a = parser().parse_args(argv)
        sink = Sink()
        saved = os.environ.pop('UE_ROOT', None)
        try:
            if env_root:
                os.environ['UE_ROOT'] = env_root
            code = dispatch(a, sink)
        finally:
            os.environ.pop('UE_ROOT', None)
            if saved is not None:
                os.environ['UE_ROOT'] = saved
        return code, sink.text

    try:
        code, text = build('ok')
        expect('a clean build passes and counts its warning', code == 0 and 'PASS exit 0, 0 error lines, 1 warning lines' in text)
        expect('the command carries the target triple, the project and the module',
               '"-Target=CourierRunEditor Mac Development"' in text and '-Module=CourierRun' in text and '-Project=' in text)
        expect('the log is kept', (tmp / 'ok.log').read_text(encoding='utf-8').startswith('fake build tool'))
        code, text = build('lies')
        expect('an error line fails even with exit 0', code == 2 and 'ERROR compile line 2' in text)
        code, text = build('link')
        expect('the first error is the header-tool line, the link error follows',
               code == 2 and 'ERROR header-tool line 2' in text and 'ERROR link line 3' in text
               and 'HINT the first error is header-tool' in text and 'error(s)' not in text.split('HINT')[0])
        code, text = build('silent-fail')
        expect('a non-zero exit with no error line fails', code == 2 and 'no error line matched' in text)
        code, text = build('hang', timeout='1')
        expect('a timeout is UNVERIFIED and keeps what it printed', code == 3 and 'timed out' in text
               and 'Building' in (tmp / 'hang.log').read_text(encoding='utf-8'))
        code, text = build('mute')
        expect('no output at all is UNVERIFIED', code == 3 and 'no output' in text)
        code, text = build('ok', '--print-only')
        expect('--print-only prints the command and runs nothing', code == 0 and 'command:' in text and 'PASS' not in text)
        code, text = build('ok', '--no-script')
        expect('no engine and no script is UNVERIFIED', code == 3 and 'no engine' in text)
        engine = tmp / 'UE'
        (engine / 'Engine' / 'Build' / 'BatchFiles').mkdir(parents=True)
        code, text = build('ok', '--no-script', env_root=str(engine))
        expect('an engine root without a build script is UNVERIFIED', code == 3 and 'no build script' in text)

        log = tmp / 'saved.log'
        log.write_text("Sentry.cpp(3): fatal error C1083: Cannot open include file: 'InputAction.h': No such file or directory\n",
                       encoding='utf-8')
        a = parser().parse_args(['log', str(log)])
        sink = Sink()
        code = dispatch(a, sink)
        expect('a saved log with an include error fails', code == 2 and 'ERROR include line 1' in sink.text)
        log.write_text('Building CourierRunEditor...\n', encoding='utf-8')
        sink = Sink()
        code = dispatch(parser().parse_args(['log', str(log)]), sink)
        expect('a clean saved log passes and says what it cannot show', code == 0 and 'does not show the build finished' in sink.text)
        try:
            with contextlib.redirect_stderr(io.StringIO()):
                parser().parse_args(['run', '--no-such-flag'])
            usage = None
        except SystemExit as e:
            usage = e.code
        expect('a usage error exits 1', usage == 1)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    ok = all(results)
    print(f'{TOOL} selftest: {"PASS" if ok else "FAIL"} {sum(results)}/{len(results)}')
    return 0 if ok else 1


class UsageParser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        self.exit(1, f'{self.prog}: error: {message}\n')


def parser():
    ap = UsageParser(description=__doc__.split('\n')[0])
    sub = ap.add_subparsers(dest='cmd', required=True, parser_class=UsageParser)
    r = sub.add_parser('run', help='compose and run a build under a timeout')
    r.add_argument('--target', required=True, help='target name, e.g. CourierRunEditor')
    r.add_argument('--platform', required=True, help='e.g. Win64, Mac')
    r.add_argument('--configuration', required=True, help='e.g. Development, DebugGame, Shipping')
    r.add_argument('--project', required=True, help='the .uproject')
    r.add_argument('--module', help='build one module only')
    r.add_argument('--engine', help='engine root (default: $UE_ROOT)')
    r.add_argument('--build-script', help='the build script to run instead of searching the engine')
    r.add_argument('--timeout', type=float, default=3600.0, help='wall-clock seconds (default 3600)')
    r.add_argument('--log-out', help='where to keep the log (default: a temp file)')
    r.add_argument('--max-errors', type=int, default=10, help='error lines to print (default 10)')
    r.add_argument('--print-only', action='store_true', help='print the command, run nothing')
    r.add_argument('extra', nargs=argparse.REMAINDER, help='after --: more arguments for the build script')
    g = sub.add_parser('log', help='judge a saved build log')
    g.add_argument('file')
    g.add_argument('--max-errors', type=int, default=10, help='error lines to print (default 10)')
    return ap


def dispatch(a, stream):
    if a.cmd == 'run':
        if a.extra and a.extra[0] == '--':
            a.extra = a.extra[1:]
        return run_build(a, stream)
    return read_log(a, stream)


def main():
    if len(sys.argv) > 1 and sys.argv[1] in ('selftest', '--selftest'):
        return selftest()
    return dispatch(parser().parse_args(), sys.stdout)


if __name__ == '__main__':
    sys.exit(main())
