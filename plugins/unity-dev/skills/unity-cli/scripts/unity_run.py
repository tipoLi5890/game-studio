#!/usr/bin/env python3
"""unity_run.py — run the unity CLI once, bounded, and say what the run proved.

  unity_run.py which --project CourierRun                     # the CLI, its version, the project's Editor
  unity_run.py test CourierRun --mode EditMode --results out/editmode.xml --timeout 900
  unity_run.py test CourierRun --mode PlayMode --filter CourierRun.Routes -- -testCategory Smoke
  unity_run.py build CourierRun --target StandaloneOSX --output out/CourierRun.app --timeout 1800
  unity_run.py build CourierRun --profile Android-Release --output out/courier.aab -- --android-export-type aab
  unity_run.py run CourierRun --sentinel ROUTES_BAKED -- -executeMethod CourierRun.Tools.BakeRoutes.Run
  unity_run.py run CourierRun --command "courier.routes bake" -- --route harbour
  unity_run.py command script eval -- 'return GameProbe.Json();'
  unity_run.py command editor status --project-path CourierRun
  unity_run.py raw CourierRun --sentinel DEPOT_BAKED --timeout 900 -- -executeMethod CourierRun.Tools.Bake.Run
  unity_run.py --selftest                                     # a fake CLI and Editor; needs no Unity

The CLI is --unity PATH, else $UNITY_CLI, else `unity` on PATH; with none, nothing runs (exit 3).
Every CLI call gets --format json --non-interactive --no-banner. test, build, run and command
also get --timeout S, and the script ends the whole process group itself at S plus a grace
period (TERM, then KILL), since the CLI can take a while to report its own timeout.

  test     `unity test <project> --mode M --filter P --output <abs results> --timeout S [-- extra]`;
           the results file (--results, default test-results.xml in a run folder) is deleted first,
           and the counts come from its NUnit test-run element. extra goes to the Editor.
  build    `unity build <project> --target T|--profile P|--execute-method M [--output <abs>] --timeout S
           [extra]`; extra are more `unity build` options (--args "<Editor flags>", --android-...).
  run      `unity run <project> [--command NAME] --log-file <log> --no-tail --timeout S [-- extra]`;
           a line of that log (or of the CLI's output) must start with --sentinel TEXT, and --out
           FILE must be written. A sentinel that any argument contains is refused (exit 1): the
           Editor log repeats its command line. The -accessToken value the CLI puts on the
           Editor's command line is masked in the log.
  command  `unity command <name...> [args] --result-only --project-path P --timeout S` on a running
           Editor; stdout is the command's result, or the CLI envelope when it failed.
  raw      the Editor binary itself, for what the CLI does not drive (a windowed PlayMode run, an
           async bake, a Package Manager install): --editor PATH, else $UNITY, else the Editor
           `unity editors path <ProjectVersion.txt version>` names. Adds -projectPath and -logFile
           unless given, and judges the log (error CS lines, --sentinel) and --results.
  which    the CLI path and version, and with --project the Editor that project resolves to.

Before test, build, run and raw, `unity editors running` says whether the project is already
open in an Editor; the CLI refuses such a project (exit 6), which is reported as nothing having run.
After a timeout, an Editor that the run left open on the project is ended too.

The last stdout line is the verdict:
  unity_run: PASS|FAIL|UNVERIFIED exit=N|- wall=S code=<errors[0].code>|- results=present|missing|n/a retryable=yes|no
  PASS        exit 0 and the evidence the subcommand needs: a results file with tests in it, at
              least one passed and none failed (test, raw --results); output written by this run
              at --output or data.outputPath (build); each of --sentinel and --out asked for, and
              at least one asked (run with Editor flags); likewise --sentinel and --results (raw);
              data.result (run --command); a result (command)
  FAIL        exit 8 (tests failed) or another code the CLI does not mark retryable after a run:
              1, 2, 6, 13, 15; a results file with failures; an error CS line (raw); an Editor
              exit other than 0 and 198 (raw)
  UNVERIFIED  nothing proves the run happened: no CLI or Editor binary, the wall clock ran out,
              a retryable code (7 9 10 12 14 16 17 18 130 143), 3 4 11 141, an unknown code,
              exit 0 without the evidence (or with no evidence asked for), exit 6 on a project
              that was already open, any raw Editor exit on such a project, Editor exit 198
              (licence)
exit=- means the process never started or was ended at the wall clock. Branch on the exit code,
`success` and errors[].code only: the CLI's messages follow the machine's locale.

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
import xml.etree.ElementTree as ET

TOOL = 'unity_run'
GLOBAL = ['--format', 'json', '--non-interactive', '--no-banner']
MIN_CLI = (1, 1, 0)
VERDICT = re.compile(r'^unity_run: (PASS|FAIL|UNVERIFIED) exit=(-|\d+) wall=\d+\.\d code=\S+ '
                     r'results=(present|missing|n/a) retryable=(yes|no)$')
CS_ERROR = re.compile(r'\berror CS\d{4}\b')
TOKEN = re.compile(r'(-accessToken)(\s+|=)("[^"]*"|\S+)', re.I)
DEFAULT_TIMEOUT = {'test': 1800, 'build': 3600, 'run': 1800, 'command': 600, 'raw': 1800}
DEFAULT_GRACE = {'test': 120, 'build': 120, 'run': 120, 'command': 30, 'raw': 0}
RAW_LICENCE = 198

# >>> shared:unity_cli_judge
import json as _unity_json

# The exit codes of the unity CLI 1.1 line, as `unity commands --format json` lists them under
# data.exitCodes: code -> (name, whether the CLI marks it worth retrying). There is no exit 5.
UNITY_CLI_EXIT = {
    0: ('SUCCESS', False), 1: ('ERROR', False), 2: ('BAD_ARGS', False), 3: ('AUTH_ERROR', False),
    4: ('NEEDS_CONFIG', False), 6: ('COMMAND_FAILED', False), 7: ('NETWORK_UNREACHABLE', True),
    8: ('TESTS_FAILED', False), 9: ('INSTALL_LOCKED', True), 10: ('READY_TIMEOUT', True),
    11: ('NOT_FOUND', False), 12: ('EDITOR_UNREACHABLE', True), 13: ('REMOTE_COMMAND_FAILED', False),
    14: ('TIMEOUT', True), 15: ('RUN_FAILED', False), 16: ('JOB_SUSPENDED', True),
    17: ('UNAVAILABLE', True), 18: ('AWAITING_INPUT', True), 130: ('INTERRUPTED', True),
    141: ('OUTPUT_CLOSED', False), 143: ('TERMINATED', True),
}
# Codes after which nothing ran that could be judged: not signed in, setup missing, no such
# project or Editor, nobody reading stdout. Retryable codes are in the same position.
UNITY_CLI_NO_RUN = (3, 4, 11, 141)


def unity_cli_output(text):
    """What a `unity ... --format json` stdout holds, as a dict: 'records', every JSON document
    in it in order; 'envelope', the last record shaped like the CLI's own envelope (an object with
    a boolean `success`, a `command` and an `errors` list) or None; 'value', the last record or
    None; 'noise', the lines that are not JSON. One document may span many lines (pretty-printed);
    NDJSON gives one record per line; a bare result may be a scalar. Message text is never read."""
    found = {'records': [], 'envelope': None, 'value': None, 'noise': []}
    text = (text or '').lstrip('\ufeff')
    decoder, pos, n = _unity_json.JSONDecoder(), 0, len(text)
    while pos < n:
        eol = text.find('\n', pos)
        eol = n if eol < 0 else eol + 1
        line = text[pos:eol]
        stripped = line.strip()
        start = pos + len(line) - len(line.lstrip())
        if stripped[:1] in ('{', '['):
            try:
                doc, end = decoder.raw_decode(text, start)
            except ValueError:
                end = None
            if end is not None:
                found['records'].append(doc)
                nl = text.find('\n', end)
                nl = n if nl < 0 else nl + 1
                if text[end:nl].strip():
                    found['noise'].append(text[end:nl].strip())
                pos = nl
                continue
        if stripped:
            try:
                found['records'].append(_unity_json.loads(stripped))
            except ValueError:
                found['noise'].append(stripped)
        pos = eol
    for doc in found['records']:
        if (isinstance(doc, dict) and isinstance(doc.get('success'), bool) and 'command' in doc
                and isinstance(doc.get('errors'), list)):
            found['envelope'] = doc
    if found['records']:
        found['value'] = found['records'][-1]
    return found


def unity_cli_error_code(envelope):
    """errors[0].code of an envelope, or None."""
    errors = envelope.get('errors') if isinstance(envelope, dict) else None
    if isinstance(errors, list) and errors and isinstance(errors[0], dict) and errors[0].get('code'):
        return str(errors[0]['code'])
    return None


def unity_cli_judge(exit_code, envelope=None):
    """(verdict, reason, retryable) of one CLI exit, before any evidence is weighed. PASS: exit 0
    and no envelope with success false. UNVERIFIED: no exit code at all (never started, or ended
    by a timeout), a code the CLI marks retryable, a code after which nothing ran, or a code the
    table lacks. FAIL: every other code. A PASS here still needs the evidence the caller wants."""
    if exit_code is None:
        return 'UNVERIFIED', 'the CLI gave no exit code', False
    name, retryable = UNITY_CLI_EXIT.get(exit_code, (None, False))
    code = unity_cli_error_code(envelope)
    label = f'exit {exit_code} {name or "UNKNOWN"}' + (f' ({code})' if code else '')
    if exit_code == 0:
        if isinstance(envelope, dict) and envelope.get('success') is False:
            return 'FAIL', f'{label} but the envelope says success false', False
        return 'PASS', label, False
    if name is None:
        return 'UNVERIFIED', f'{label}: not an exit code of the 1.1 table', False
    if retryable:
        return 'UNVERIFIED', f'{label}: the CLI marks it retryable', True
    if exit_code in UNITY_CLI_NO_RUN:
        return 'UNVERIFIED', f'{label}: nothing ran', False
    return 'FAIL', label, False
# <<< shared:unity_cli_judge


class UsageParser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        self.exit(1, f'{self.prog}: error: {message}\n')


class Verdict:
    """Collects the context lines and prints them, then the verdict line, last."""

    def __init__(self):
        self.exit, self.wall, self.code, self.results, self.retryable = None, 0.0, None, 'n/a', False
        self.reasons = []

    def say(self, word):
        for r in self.reasons:
            print(f'reason: {r}')
        print(f'{TOOL}: {word} exit={"-" if self.exit is None else self.exit} wall={self.wall:.1f} '
              f'code={self.code or "-"} results={self.results} retryable={"yes" if self.retryable else "no"}',
              flush=True)
        return {'PASS': 0, 'FAIL': 2, 'UNVERIFIED': 3}[word]


# ------------------------------------------------------------------------------------ the CLI

def resolve_cli(flag):
    """(path or None, where it came from)."""
    for value, source in ((flag, '--unity'), (os.environ.get('UNITY_CLI'), 'UNITY_CLI')):
        if value:
            found = shutil.which(value) or (value if os.path.isfile(value) else None)
            return found, f'{value} (from {source})'
    found = shutil.which('unity')
    return found, f'{found or "unity"} (from PATH)'


def cli_json(cli, argv, timeout=60):
    """(exit code or None, parsed stdout) of one short CLI call that starts no Editor."""
    try:
        r = subprocess.run([cli] + argv + GLOBAL, capture_output=True, stdin=subprocess.DEVNULL,
                           timeout=timeout)
    except (OSError, subprocess.TimeoutExpired):
        return None, unity_cli_output('')
    return r.returncode, unity_cli_output(r.stdout.decode('utf-8', 'replace'))


def version_tuple(text):
    m = re.match(r'^\s*(\d+)\.(\d+)\.(\d+)(\S*)', str(text or ''))
    if not m:
        return None
    nums = tuple(int(g) for g in m.groups()[:3])
    return nums if not m.group(4) else nums + (-1,)      # a pre-release sorts below its release


def same_path(a, b):
    try:
        return os.path.realpath(a).rstrip(os.sep).lower() == os.path.realpath(b).rstrip(os.sep).lower()
    except (TypeError, ValueError):
        return False


def open_editors(cli, project):
    """Instances `unity editors running` lists on this project ([] when none), or None if unknown."""
    code, out = cli_json(cli, ['editors', 'running'], 60)
    data = (out['envelope'] or {}).get('data') if code == 0 else None
    if not isinstance(data, dict):
        return None
    items = data.get('instances') or data.get('items') or []
    return [i for i in items if isinstance(i, dict) and same_path(i.get('projectPath', ''), project)]


def project_version(project):
    try:
        text = (pathlib.Path(project) / 'ProjectSettings' / 'ProjectVersion.txt').read_text(encoding='utf-8')
    except OSError:
        return None
    m = re.search(r'^m_EditorVersion:\s*(\S+)', text, re.M)
    return m.group(1) if m else None


def editor_binary(path):
    """The Editor executable inside an install folder, a macOS .app, or the file itself."""
    p = pathlib.Path(path).expanduser()
    if p.is_file():
        return p
    for rel in ('Contents/MacOS/Unity', 'Unity.app/Contents/MacOS/Unity', 'Editor/Unity', 'Editor/Unity.exe'):
        if (p / rel).is_file():
            return p / rel
    return None


# ------------------------------------------------------------------------------------ running

def end_group(proc, term_wait):
    """TERM the process group, wait, then KILL it."""
    if os.name == 'nt':
        subprocess.run(['taskkill', '/F', '/T', '/PID', str(proc.pid)], capture_output=True, timeout=30)
        return
    for sig, wait in ((signal.SIGTERM, term_wait), (signal.SIGKILL, 30)):
        try:
            os.killpg(proc.pid, sig)
        except OSError:
            pass
        try:
            proc.wait(timeout=wait)
            if sig == signal.SIGKILL or not group_alive(proc.pid):
                return
        except subprocess.TimeoutExpired:
            continue


def group_alive(pgid):
    try:
        os.killpg(pgid, 0)
        return True
    except OSError:
        return False


def run_bounded(cmd, wall, term_wait, run_dir, env=None):
    """(exit code or None when ended at the wall clock, wall seconds, stdout text, stderr text).
    The child runs in the caller's directory, so relative paths the caller gave mean what they meant."""
    kw = {'creationflags': subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == 'nt' else {'start_new_session': True}
    out_path, err_path = run_dir / 'stdout.txt', run_dir / 'stderr.txt'
    start = time.monotonic()
    with open(out_path, 'wb') as out, open(err_path, 'wb') as err:
        proc = subprocess.Popen(cmd, stdout=out, stderr=err, stdin=subprocess.DEVNULL, env=env, **kw)
        try:
            code = proc.wait(timeout=wall)
        except subprocess.TimeoutExpired:
            end_group(proc, term_wait)
            code = None
    return code, time.monotonic() - start, read(out_path), read(err_path)


def read(path):
    try:
        raw = pathlib.Path(path).read_bytes()
    except OSError:
        return ''
    if raw.startswith((b'\xff\xfe', b'\xfe\xff')):
        return raw.decode('utf-16', 'replace')
    return raw.decode('utf-8', 'replace').lstrip('﻿')


def mask_token(path):
    """Replace the -accessToken value in a log this run produced; True when one was masked."""
    text = read(path)
    masked = TOKEN.sub(lambda m: m.group(1) + m.group(2) + '***', text)
    if masked != text:
        try:
            pathlib.Path(path).write_text(masked, encoding='utf-8')
        except OSError:
            return False
        return True
    return False


def nunit_counts(path):
    """{'total','passed','failed','skipped','failing'} from an NUnit 3 test-run element, or None."""
    try:
        root = ET.parse(str(path)).getroot()
    except (OSError, ET.ParseError):
        return None
    run = root if root.tag == 'test-run' else root.find('.//test-run')
    if run is None:
        return None
    counts = {}
    for key in ('total', 'passed', 'failed', 'skipped'):
        try:
            counts[key] = int(run.get(key, '0'))
        except ValueError:
            return None
    counts['failing'] = [c.get('fullname') or c.get('name') or '?' for c in run.iter('test-case')
                         if (c.get('result') or '').startswith('Failed')]
    return counts


def newest_mtime(path):
    """The newest mtime of a file, or of the files in a folder, leaving out the provenance manifest
    the CLI writes into the output itself; None when there is no such file."""
    p = pathlib.Path(path)
    try:
        if not p.is_dir():
            return p.stat().st_mtime
    except OSError:
        return None
    newest = None
    for base, _dirs, files in os.walk(p):
        for name in files:
            if name.endswith('.provenance.json'):
                continue
            try:
                m = os.lstat(os.path.join(base, name)).st_mtime
            except OSError:
                continue
            newest = m if newest is None else max(newest, m)
    return newest


def has_flag(args, *names):
    """The index of an Editor flag in args (any case, -x or --x, -x=value), or None."""
    wanted = {n.lower() for n in names}
    for i, a in enumerate(args):
        if a.startswith('-') and a.lstrip('-').split('=', 1)[0].lower() in wanted:
            return i
    return None


def flag_value(args, name):
    i = has_flag(args, name)
    if i is None:
        return None
    if '=' in args[i]:
        return args[i].split('=', 1)[1]
    return args[i + 1] if i + 1 < len(args) else None


def sentinel_hit(text, sentinel):
    """The first line that starts with the sentinel (leading blanks aside), or None."""
    return next((line for line in text.splitlines() if line.strip().startswith(sentinel)), None)


def refuse_echoed_sentinel(sentinel, cmd):
    """An Editor log repeats its command line one argument per line, so a sentinel that any
    argument contains proves nothing: refuse it (exit 1)."""
    if sentinel and any(sentinel in str(c) for c in cmd):
        print(f'{TOOL}: refused: the sentinel {sentinel!r} is part of the command line, which the Editor '
              'log repeats; pick text that only the finished work logs', file=sys.stderr)
        return True
    return False


def show(lines, prefix='  | ', limit=40):
    lines = [line for line in lines.splitlines() if line.strip()]
    for line in lines[-limit:]:
        print(prefix + TOKEN.sub(lambda m: m.group(1) + m.group(2) + '***', line)[:400])


def pid_alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except OSError:
        return True
    try:
        return not os.waitpid(pid, os.WNOHANG)[0]
    except ChildProcessError:
        return True


def ended_leftovers(cli, project, before, term_wait=10):
    """End Editors the run left open on the project (pids not open before it): TERM, then KILL
    what is still there after term_wait; their pids. Only when the snapshot taken before the run
    is known (before is not None), and not on Windows."""
    if before is None or os.name == 'nt':
        return []
    after = open_editors(cli, project) if cli and project else None
    ended = []
    for inst in after or []:
        pid = inst.get('pid')
        if isinstance(pid, int) and pid not in before and pid != os.getpid():
            try:
                os.kill(pid, signal.SIGTERM)
                ended.append(pid)
            except OSError:
                pass
    deadline = time.monotonic() + term_wait
    while any(pid_alive(p) for p in ended) and time.monotonic() < deadline:
        time.sleep(0.2)
    for pid in ended:
        if pid_alive(pid):
            try:
                os.kill(pid, signal.SIGKILL)
            except OSError:
                pass
    return ended


# ------------------------------------------------------------------------------------ subcommands

def cmd_which(a):
    v = Verdict()
    cli, source = resolve_cli(a.unity)
    print(f'cli: {source}')
    if not cli:
        v.reasons.append('no unity CLI: pass --unity PATH, set UNITY_CLI, or put `unity` on PATH')
        return v.say('UNVERIFIED')
    start = time.monotonic()
    v.exit, out = cli_json(cli, ['version'])
    data = (out['envelope'] or {}).get('data') or {}
    version = data.get('version') if isinstance(data, dict) else None
    print(f'version: {version or "unknown"}' + (f' ({data.get("channel")})' if data.get('channel') else ''))
    word = 'PASS'
    if v.exit != 0 or not version_tuple(version):
        word = 'UNVERIFIED'
        v.reasons.append('`unity version --format json` gave no version')
    elif version_tuple(version) < MIN_CLI:
        word = 'UNVERIFIED'
        v.reasons.append(f'CLI {version} is older than 1.1.0, the line this runner is written for')
    if a.project and word == 'PASS':
        ver = project_version(a.project)
        print(f'project: {os.path.abspath(a.project)} editor={ver or "unknown"}')
        if not ver:
            word = 'UNVERIFIED'
            v.reasons.append('no m_EditorVersion in ProjectSettings/ProjectVersion.txt')
        else:
            v.exit, out = cli_json(cli, ['editors', 'path', ver])
            v.code = unity_cli_error_code(out['envelope'])
            path = ((out['envelope'] or {}).get('data') or {}).get('path') if v.exit == 0 else None
            binary = editor_binary(path) if path else None
            print(f'editor: {binary or path or "not installed"}')
            if not binary:
                word = 'UNVERIFIED'
                v.reasons.append(f'no Editor binary for {ver}')
        for inst in open_editors(cli, a.project) or []:
            print(f'open: the project is open in Editor pid {inst.get("pid")}')
    v.wall = time.monotonic() - start
    return v.say(word)


def build_cli_cmd(a, cli, run_dir, project):
    """(argv, evidence dict) for test, build, run and command."""
    timeout = ['--timeout', str(max(1, int(round(a.timeout))))]
    extra = a.extra or []
    ev = {}
    if a.cmd == 'test':
        results = pathlib.Path(a.results).expanduser().resolve() if a.results else run_dir / 'test-results.xml'
        ev['results'] = results
        cmd = [cli, 'test', project, '--output', str(results)]
        if a.mode:
            cmd += ['--mode', a.mode]
        if a.filter:
            cmd += ['--filter', a.filter]
        cmd += timeout + GLOBAL + (['--'] + extra if extra else [])
    elif a.cmd == 'build':
        cmd = [cli, 'build', project]
        for flag, value in (('--target', a.target), ('--profile', a.profile), ('--execute-method', a.execute_method)):
            if value:
                cmd += [flag, value]
        if a.output:
            ev['output'] = pathlib.Path(a.output).expanduser().resolve()
            cmd += ['--output', str(ev['output'])]
        cmd += timeout + GLOBAL + extra
    elif a.cmd == 'run':
        cmd = [cli, 'run', project]
        if a.command:
            cmd += ['--command', a.command]
        given = flag_value(extra, 'logFile') if not a.command else None
        if given and given != '-':
            ev['log'] = pathlib.Path(given).expanduser().resolve()
        elif not given:
            ev['log'] = run_dir / 'editor.log'
            cmd += ['--log-file', str(ev['log'])]
        cmd += ['--no-tail'] + timeout + GLOBAL + (['--'] + extra if extra else [])
        if a.out:
            ev['out'] = pathlib.Path(a.out).expanduser().resolve()
    else:
        cmd = [cli, 'command'] + a.name + extra + ['--result-only']
        if a.project_path:
            cmd += ['--project-path', a.project_path]
        cmd += timeout + GLOBAL
    return cmd, ev


def cmd_cli(a):
    v = Verdict()
    cli, source = resolve_cli(a.unity)
    print(f'cli: {source}')
    if not cli:
        v.reasons.append('no unity CLI: pass --unity PATH, set UNITY_CLI, or put `unity` on PATH')
        return v.say('UNVERIFIED')
    project = getattr(a, 'project', None)
    project_dir = os.path.abspath(project) if project and os.path.isdir(project) else None
    run_dir = pathlib.Path(tempfile.mkdtemp(prefix='unity-run-'))
    cmd, ev = build_cli_cmd(a, cli, run_dir, project_dir or project or '')
    if a.cmd == 'run' and refuse_echoed_sentinel(a.sentinel, cmd):
        shutil.rmtree(run_dir, ignore_errors=True)
        return 1
    print('command: ' + ' '.join(shlex.quote(c) for c in cmd))
    print(f'run folder: {run_dir}')
    before = None
    if project_dir and a.cmd in ('test', 'build', 'run'):
        before = open_editors(cli, project_dir)
        for inst in before or []:
            if a.cmd == 'run' and a.command:
                print(f'open: the project is open in Editor pid {inst.get("pid")}; the CLI runs the command there')
            else:
                print(f'open: the project is open in Editor pid {inst.get("pid")}; `unity {a.cmd}` refuses '
                      f'an open project: close it, or use the command subcommand on that Editor')
    for key in ('results', 'out'):
        if key in ev and ev[key].exists():
            ev[key].unlink()            # a file an earlier run left must not be judged as this one
    if 'log' in ev and ev['log'].exists() and ev['log'].is_file():
        ev['log'].unlink()
    built_before = newest_mtime(ev['output']) if 'output' in ev else None
    start_wall = time.time()
    try:
        code, v.wall, stdout, stderr = run_bounded(cmd, a.timeout + a.grace, a.term_wait, run_dir)
    except OSError as e:
        v.reasons.append(f'the CLI did not start: {e.__class__.__name__}')
        return v.say('UNVERIFIED')
    v.exit = code
    out = unity_cli_output(stdout)
    env_ = out['envelope']
    v.code = unity_cli_error_code(env_)
    data = env_.get('data') if isinstance(env_, dict) and isinstance(env_.get('data'), dict) else {}
    print(f'stdout: {run_dir / "stdout.txt"}')
    print(f'stderr: {run_dir / "stderr.txt"}')
    if 'log' in ev:
        if ev['log'].is_file() and mask_token(ev['log']):
            print(f'log: {ev["log"]} (the -accessToken value is masked)')
        else:
            print(f'log: {ev["log"]}')
    if a.cmd == 'build' and isinstance(data.get('logFile'), str) and os.path.isfile(data['logFile']):
        masked = mask_token(data['logFile'])
        print(f'log: {data["logFile"]}' + (' (the -accessToken value is masked)' if masked else ''))
    if stderr.strip():
        print('stderr tail:')
        show(stderr, limit=20)

    if code is None:
        v.retryable = True
        v.reasons.append(f'the wall clock ran out after {a.timeout + a.grace:.0f}s; the process group was ended')
        if project_dir and a.cmd != 'command':
            for pid in ended_leftovers(cli, project_dir, None if before is None else {i.get('pid') for i in before},
                                       a.term_wait):
                v.reasons.append(f'ended Editor pid {pid}, which the run left open on the project')
        if 'results' in ev:
            v.results = 'present' if ev['results'].is_file() else 'missing'
        return v.say('UNVERIFIED')

    word, why, v.retryable = unity_cli_judge(code, env_)
    if word != 'PASS':
        v.reasons.append(why)
    if code == 6 and before and not (a.cmd == 'run' and a.command):
        word = 'UNVERIFIED'
        v.reasons.append('the project was already open in an Editor, so nothing ran')

    if a.cmd == 'test':
        counts = nunit_counts(ev['results']) if ev['results'].is_file() else None
        v.results = 'present' if counts else 'missing'
        print(f'results: {ev["results"]}' + ('' if counts else ' (none)'))
        if counts:
            print('tests: ' + ' '.join(f'{k}={counts[k]}' for k in ('total', 'passed', 'failed', 'skipped')))
            for name in counts['failing'][:20]:
                print(f'failed: {name}')
        if word == 'PASS':
            if not counts:
                word = 'UNVERIFIED'
                v.reasons.append('exit 0 but no NUnit results file to prove the tests ran')
            elif counts['failed'] or counts['failing']:
                word = 'FAIL'
                v.reasons.append(f'the results file lists {counts["failed"]} failed test(s)')
            elif counts['total'] <= 0:
                word = 'UNVERIFIED'
                v.reasons.append('the results file holds no test (total=0): check --mode and --filter')
            elif counts['passed'] <= 0:
                word = 'UNVERIFIED'
                v.reasons.append('no test passed: every test in the results file was skipped, ignored or explicit')
    elif a.cmd == 'build':
        target = ev.get('output') or (pathlib.Path(data['outputPath']) if isinstance(data.get('outputPath'), str) else None)
        if isinstance(data.get('provenance'), str):
            print(f'provenance: {data["provenance"]}')
        if target:
            newest = newest_mtime(target)
            fresh = newest is not None and newest >= start_wall - 2 and (built_before is None or newest > built_before)
            v.results = 'present' if fresh else 'missing'
            print(f'output: {target}' + ('' if fresh else (' (unchanged by this run)' if newest else ' (absent)')))
            if word == 'PASS' and not fresh:
                word = 'UNVERIFIED'
                v.reasons.append('exit 0 but this run wrote nothing at the output path')
        else:
            v.results = 'missing'
            if word == 'PASS':
                word = 'UNVERIFIED'
                v.reasons.append('exit 0 but no output path to check: pass --output (an --execute-method '
                                 'build gets it as -buildOutput)')
        for e in (data.get('editorErrors') or [])[:10]:
            print(f'editor error: {str(e)[:300]}')
    elif a.cmd == 'run':
        if a.command:
            if 'result' in data:
                print('result: ' + json.dumps(data['result'], ensure_ascii=False)[:2000])
            elif word == 'PASS':
                word = 'UNVERIFIED'
                v.reasons.append('exit 0 but the envelope carries no data.result from the command')
        asked, found = [], []
        if a.sentinel:
            asked.append('sentinel')
            text = '\n'.join([read(ev['log']) if 'log' in ev else '', stdout, stderr])
            hit = sentinel_hit(text, a.sentinel)
            if hit:
                found.append('sentinel')
                print(f'sentinel: {hit.strip()[:300]}')
            else:
                v.reasons.append(f'the sentinel {a.sentinel!r} never appeared in the log')
        if a.out:
            asked.append('out')
            if ev['out'].is_file() and ev['out'].stat().st_size > 0:
                found.append('out')
                print(f'out: {ev["out"]}')
            else:
                v.reasons.append(f'no --out file at {ev["out"]}')
        if asked:
            v.results = 'present' if found == asked else 'missing'
            if word == 'PASS' and found != asked:
                word = 'UNVERIFIED'
        elif not a.command:
            v.results = 'missing'
            if word == 'PASS':
                word = 'UNVERIFIED'
                v.reasons.append('exit 0 proves nothing about the method: pass --sentinel or --out')
    else:
        if stdout.strip():
            print('result:' if code == 0 else 'output:')
            show(stdout, prefix='  ', limit=200)
        if word == 'PASS' and not out['records']:
            word = 'UNVERIFIED'
            v.reasons.append('exit 0 but the CLI printed no result')
    return v.say(word)


def cmd_raw(a):
    v = Verdict()
    project = pathlib.Path(a.project).expanduser()
    if not (project / 'ProjectSettings').is_dir():
        print(f'{TOOL}: refused: {project} has no ProjectSettings folder', file=sys.stderr)
        return 1
    project = project.resolve()
    cli, source = resolve_cli(a.unity)
    editor, why = None, ''
    if a.editor:
        editor, why = editor_binary(a.editor), '--editor'
    elif os.environ.get('UNITY'):
        editor, why = editor_binary(os.environ['UNITY']), 'UNITY'
    elif cli:
        ver = project_version(project)
        if ver:
            code, out = cli_json(cli, ['editors', 'path', ver])
            path = ((out['envelope'] or {}).get('data') or {}).get('path') if code == 0 else None
            editor, why = (editor_binary(path) if path else None), f'unity editors path {ver}'
            v.code = unity_cli_error_code(out['envelope'])
    print(f'editor: {editor or "none"}' + (f' (from {why})' if why else ''))
    if not editor:
        v.reasons.append('no Editor binary: pass --editor PATH, set UNITY, or give the CLI a project '
                         'whose ProjectVersion.txt version is installed')
        return v.say('UNVERIFIED')
    v.code = None
    flags = list(a.extra or [])
    run_dir = pathlib.Path(tempfile.mkdtemp(prefix='unity-run-raw-'))
    cmd = [str(editor)]
    if has_flag(flags, 'projectPath') is None:
        cmd += ['-projectPath', str(project)]
    given = flag_value(flags, 'logFile')
    log = None if given == '-' else (pathlib.Path(given).expanduser().resolve() if given else run_dir / 'editor.log')
    if given is None:
        cmd += ['-logFile', str(log)]
    cmd += flags
    results = pathlib.Path(a.results).expanduser().resolve() if a.results else None
    if refuse_echoed_sentinel(a.sentinel, cmd):
        shutil.rmtree(run_dir, ignore_errors=True)
        return 1
    print('command: ' + ' '.join(shlex.quote(c) for c in cmd))
    print(f'run folder: {run_dir}')
    before = open_editors(cli, str(project)) if cli else None
    for inst in before or []:
        print(f'open: the project is open in Editor pid {inst.get("pid")}; a second Editor on it will not start')
    for stale in (results, log):
        if stale and stale.is_file():
            stale.unlink()
    try:
        code, v.wall, stdout, stderr = run_bounded(cmd, a.timeout, a.term_wait, run_dir)
    except OSError as e:
        v.reasons.append(f'the Editor did not start: {e.__class__.__name__}')
        return v.say('UNVERIFIED')
    v.exit = code
    log_text = read(log) if log else ''
    text = '\n'.join([log_text, stdout, stderr])
    print(f'log: {log or "stdout"}')
    cs = [line.strip() for line in text.splitlines() if CS_ERROR.search(line)]
    for line in cs[:10]:
        print(f'compile: {line[:300]}')
    counts = None
    if results:
        counts = nunit_counts(results) if results.is_file() else None
        print(f'results: {results}' + ('' if results.is_file() else ' (none)'))
        if counts:
            print('tests: ' + ' '.join(f'{k}={counts[k]}' for k in ('total', 'passed', 'failed', 'skipped')))
    hit = sentinel_hit(text, a.sentinel) if a.sentinel else None
    if hit:
        print(f'sentinel: {hit.strip()[:300]}')
    results_ok = bool(results and (counts or (results.is_file() and results.stat().st_size > 0)))
    if results or a.sentinel:
        v.results = 'present' if (results_ok or not results) and (hit or not a.sentinel) else 'missing'

    fail = []
    if cs:
        fail.append(f'{len(cs)} error CS line(s)')
    if counts and (counts['failed'] or counts['failing']):
        fail.append(f'the results file lists {counts["failed"]} failed test(s)')
    if code is None:
        v.retryable = not fail
        v.reasons.append(f'the wall clock ran out after {a.timeout:.0f}s; the process group was ended')
        for pid in ended_leftovers(cli, str(project), None if before is None else {i.get('pid') for i in before},
                                   a.term_wait):
            v.reasons.append(f'ended Editor pid {pid}, which the run left open on the project')
        v.reasons += fail
        return v.say('FAIL' if fail else 'UNVERIFIED')
    if code == RAW_LICENCE:
        v.reasons.append('Editor exit 198: no usable licence, so nothing ran')
        return v.say('UNVERIFIED')
    if before and not fail:
        v.reasons.append(f'Editor exit {code} on a project already open in an Editor, so nothing ran')
        return v.say('UNVERIFIED')
    if code != 0:
        fail.append(f'Editor exit {code}' + (' (tests failed)' if code == 2 and has_flag(flags, 'runTests') is not None else ''))
    if fail:
        v.reasons += fail
        return v.say('FAIL')
    if not text.strip():
        v.reasons.append('the Editor exited 0 and wrote no log at all')
        return v.say('UNVERIFIED')
    if not results and not a.sentinel:
        v.results = 'missing'
        v.reasons.append('Editor exit 0 also covers a run that did nothing: pass --sentinel or --results')
        return v.say('UNVERIFIED')
    if results and (not results_ok or (counts and counts['total'] <= 0)):
        v.reasons.append('no results in the --results file')
        return v.say('UNVERIFIED')
    if counts and counts['passed'] <= 0:
        v.reasons.append('no test passed: every test in the results file was skipped, ignored or explicit')
        return v.say('UNVERIFIED')
    if a.sentinel and not hit:
        v.reasons.append(f'the sentinel {a.sentinel!r} never appeared in the log')
        return v.say('UNVERIFIED')
    return v.say('PASS')


# ------------------------------------------------------------------------------------ arguments

def build_parser():
    p = UsageParser(prog=TOOL, description='Run the unity CLI once, bounded, and judge what it proved.')
    p.add_argument('--selftest', action='store_true', help='run the built-in cases with a fake CLI and Editor')
    p.add_argument('--real', action='store_true', help=argparse.SUPPRESS)   # selftest: also the real CLI
    sub = p.add_subparsers(dest='cmd', parser_class=UsageParser)

    def common(q, name):
        q.add_argument('--unity', metavar='PATH', help='the unity CLI (default $UNITY_CLI, else unity on PATH)')
        if name != 'which':
            q.add_argument('--timeout', type=float, default=DEFAULT_TIMEOUT[name],
                           help=f'seconds; passed to the CLI and enforced here (default {DEFAULT_TIMEOUT[name]})')
            q.add_argument('--grace', type=float, default=DEFAULT_GRACE[name], help=argparse.SUPPRESS)
            q.add_argument('--term-wait', type=float, default=10, help=argparse.SUPPRESS)

    w = sub.add_parser('which', help='the CLI, its version, and the Editor a project resolves to')
    common(w, 'which')
    w.add_argument('--project', help='a project folder: also resolve its Editor')
    t = sub.add_parser('test', help='unity test, judged by its NUnit results')
    common(t, 'test')
    t.add_argument('project')
    t.add_argument('--mode', choices=('EditMode', 'PlayMode'))
    t.add_argument('--filter', metavar='P')
    t.add_argument('--results', metavar='PATH', help='the results file (default: in the run folder)')
    b = sub.add_parser('build', help='unity build, judged by its output')
    common(b, 'build')
    b.add_argument('project')
    b.add_argument('--target', metavar='T', help='a build target (or --profile); may go with --execute-method')
    b.add_argument('--profile', metavar='P', help='a build profile name or .asset path; it sets the target')
    b.add_argument('--execute-method', metavar='M', help='a static method that builds')
    b.add_argument('--output', metavar='PATH')
    r = sub.add_parser('run', help='unity run, judged by a sentinel or an output file')
    common(r, 'run')
    r.add_argument('project')
    r.add_argument('--command', metavar='NAME', help='a registered Editor command instead of Editor flags')
    r.add_argument('--sentinel', metavar='TEXT', help='text a line of the log must start with')
    r.add_argument('--out', metavar='FILE', help='a file the run must write')
    c = sub.add_parser('command', help='unity command on a running Editor')
    common(c, 'command')
    c.add_argument('name', nargs='+', help='the command name, one or more words (script eval)')
    c.add_argument('--project-path', metavar='P')
    x = sub.add_parser('raw', help='the Editor binary itself, bounded and judged by its log')
    common(x, 'raw')
    x.add_argument('project')
    x.add_argument('--editor', metavar='PATH', help='the Editor binary, its .app or its install folder')
    x.add_argument('--sentinel', metavar='TEXT', help='text a line of the log must start with')
    x.add_argument('--results', metavar='PATH', help='a file the run must write (NUnit XML is counted)')
    return p


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors='backslashreplace')
        except (AttributeError, ValueError):
            pass
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] == ['selftest']:
        argv[0] = '--selftest'
    head, extra = (argv[:argv.index('--')], argv[argv.index('--') + 1:]) if '--' in argv else (argv, None)
    p = build_parser()
    a = p.parse_args(head)
    if a.selftest:
        return selftest(a.real)
    if not a.cmd:
        p.error('give a subcommand: which, test, build, run, command or raw')
    a.extra = extra or []
    if a.cmd == 'which':
        if extra:
            p.error('which takes no arguments after --')
        return cmd_which(a)
    if a.timeout <= 0:
        p.error('--timeout must be positive')
    if a.cmd == 'build' and not (a.target or a.profile or a.execute_method):
        p.error('build needs --target, --profile or --execute-method')
    if a.cmd == 'build' and a.target and a.profile:
        p.error('--profile sets the target: give one of --target and --profile')
    if a.cmd == 'raw':
        if not extra:
            p.error('raw needs the Editor flags after --')
        return cmd_raw(a)
    return cmd_cli(a)


# ------------------------------------------------------------------------------------ selftest

# A stand-in for the unity CLI: answers version, editors running/path, test, build, run and
# command from canned envelopes chosen by FAKE_CLI_CASE, and logs its argv to FAKE_CLI_ARGV.
FAKE_CLI = r'''
import json, os, signal, subprocess, sys, time
argv = sys.argv[1:]
case = os.environ.get('FAKE_CLI_CASE', 'pass')
with open(os.environ['FAKE_CLI_ARGV'], 'a', encoding='utf-8') as f:
    f.write(json.dumps(argv) + '\n')
def value(flag):
    return argv[argv.index(flag) + 1] if flag in argv else None
def env(command, ok=True, data=None, code=None):
    errors = [{'code': code, 'message': '失敗'}] if code else []
    print(json.dumps({'success': ok, 'command': command, 'data': data, 'errors': errors, 'warnings': []}, indent=2))
def nunit(path, total, failed, skipped=0):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    cases = ''.join('<test-case fullname="CourierRun.Routes.Leg%d" result="%s"/>'
                    % (i, 'Failed' if i < failed else 'Skipped' if i < failed + skipped else 'Passed') for i in range(total))
    with open(path, 'w', encoding='utf-8') as f:
        f.write('<?xml version="1.0"?><test-run id="2" total="%d" passed="%d" failed="%d" skipped="%d" result="%s">'
                '<test-suite>%s</test-suite></test-run>' % (total, total - failed - skipped, failed, skipped,
                                                           'Failed' if failed else 'Passed', cases))
pidfile = os.environ.get('FAKE_CLI_EDITOR_PIDFILE')
verb = argv[0] if argv else ''
if verb == 'version':
    env('version', data={'version': os.environ.get('FAKE_CLI_VERSION', '1.1.0'), 'channel': 'stable'}); sys.exit(0)
if argv[:2] == ['editors', 'running']:
    items = []
    if os.environ.get('FAKE_CLI_OPEN'):
        items.append({'pid': 4242, 'projectPath': os.environ['FAKE_CLI_OPEN'], 'reachable': True})
    if pidfile and os.path.exists(pidfile):
        items.append({'pid': int(open(pidfile).read()), 'projectPath': os.environ['FAKE_CLI_PROJECT'], 'reachable': False})
    env('editors running', data={'count': len(items), 'instances': items, 'items': items}); sys.exit(0)
if argv[:2] == ['editors', 'path']:
    d = os.environ.get('FAKE_CLI_EDITOR_DIR')
    if not d:
        env('editors path', False, None, 'EDITOR_NOT_INSTALLED'); sys.exit(11)
    env('editors path', data={'version': argv[2], 'path': d}); sys.exit(0)
if case == 'hang':
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
    child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(600)'])
    with open(os.environ['FAKE_CLI_CHILD'], 'w') as f:
        f.write(str(child.pid))
    if pidfile:
        escaped = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(600)'], start_new_session=True)
        with open(pidfile, 'w') as f:
            f.write(str(escaped.pid))
    time.sleep(600)
if case.startswith('exit:'):
    _, n, code = case.split(':')
    env(verb, False, None, code); sys.exit(int(n))
if verb == 'test':
    out = value('--output')
    print('測試中')        # localized noise before the envelope
    if case == 'pass':
        nunit(out, 2, 0); env('test', data={'output': out}); sys.exit(0)
    if case == 'zero':
        nunit(out, 0, 0); env('test', data={'output': out}); sys.exit(0)
    if case == 'skipped':
        nunit(out, 2, 0, 2); env('test', data={'output': out}); sys.exit(0)
    if case == 'noxml':
        env('test', data={'output': out}); sys.exit(0)
    if case == 'fail':
        nunit(out, 3, 1); env('test', False, None, 'TESTS_FAILED'); sys.exit(8)
    if case == 'open':
        env('test', False, None, 'COMMAND_FAILED'); sys.exit(6)
if verb == 'build':
    out = value('--output')
    if case == 'pass':
        os.makedirs(out, exist_ok=True)
        open(os.path.join(out, 'CourierRun'), 'w').write('player')
        env('build', data={'target': value('--target'), 'outputPath': out}); sys.exit(0)
    if case == 'nooutput':
        env('build', data={'outputPath': out}); sys.exit(0)
    if case == 'provenance':
        os.makedirs(out, exist_ok=True)
        open(os.path.join(out, 'unity-build.provenance.json'), 'w').write('{}')
        env('build', data={'outputPath': out, 'provenance': os.path.join(out, 'unity-build.provenance.json')}); sys.exit(0)
if verb == 'run':
    log = value('--log-file')
    if value('--command'):
        if case == 'noresult':
            env('run', data={'command': value('--command')}); sys.exit(0)
        env('run', data={'command': value('--command'), 'result': {'route': 'harbour', 'parcels': 3}, 'success': True}); sys.exit(0)
    with open(log, 'w', encoding='utf-8') as f:
        f.write('Command line: Unity -batchmode -quit -accessToken s3cr3t-token -hubSessionId x\n')
        if case == 'pass':
            f.write('COURIER_ROUTES_BAKED legs=4\n')
        if case == 'midline':
            f.write('Reading COURIER_ROUTES_BAKED from the cache\n')
    if os.environ.get('FAKE_CLI_OUT'):
        open(os.environ['FAKE_CLI_OUT'], 'w').write('{"legs": 4}')
    env('run', data={'projectPath': argv[1]}); sys.exit(0)
if verb == 'command':
    if case == 'pass':
        print(json.dumps(json.dumps({'route': 'harbour', 'parcels': 3}))); sys.exit(0)
    if case == 'empty':
        sys.exit(0)
env(verb, False, None, 'INVALID_COMMAND_ARGS'); sys.exit(2)
'''

# A stand-in for the Editor binary: writes its log to -logFile, and test results to -testResults.
FAKE_EDITOR = r'''
import os, sys
argv = sys.argv[1:]
case = os.environ.get('FAKE_EDITOR_CASE', 'pass')
def value(flag):
    return argv[argv.index(flag) + 1] if flag in argv else None
log = value('-logFile')
lines = ['Loading project ' + str(value('-projectPath'))]
if case == 'licence':
    sys.exit(198)
if case == 'locked':
    sys.exit(1)
if case == 'cs':
    lines.append('Assets/Scripts/Depot.cs(12,9): error CS0103: The name parcel does not exist')
if case in ('pass', 'cs'):
    lines.append('DEPOT_BAKED cells=64')
if value('-testResults'):
    with open(value('-testResults'), 'w', encoding='utf-8') as f:
        f.write('<test-run total="1" passed="0" failed="0" skipped="1" result="Passed"/>' if case == 'skipped'
                else '<test-run total="1" passed="1" failed="0" skipped="0" result="Passed"/>')
with open(log, 'w', encoding='utf-8') as f:
    f.write('\n'.join(lines) + '\n')
sys.exit(0)
'''


def selftest(real=False):
    tmp = pathlib.Path(tempfile.mkdtemp(prefix='unity-run-selftest-'))
    me = [sys.executable, str(pathlib.Path(__file__).resolve())]
    fails, total = [], 0
    empty_path = tmp / 'emptybin'
    empty_path.mkdir()

    def executable(name, body):
        path = tmp / name
        path.write_text(f'#!{sys.executable}\n' + body, encoding='utf-8')
        path.chmod(0o755)
        return path

    def run(args, env=None, timeout=120, cwd=None):
        e = {k: v for k, v in os.environ.items() if not k.startswith('UNITY')}
        e['TMPDIR'] = str(tmp)
        e['FAKE_CLI_ARGV'] = str(tmp / 'argv.log')
        e.update(env or {})
        r = subprocess.run(me + args, capture_output=True, text=True, encoding='utf-8', errors='replace',
                           timeout=timeout, env=e, cwd=cwd)
        return r.returncode, r.stdout + r.stderr, (r.stdout.rstrip().splitlines() or [''])[-1]

    def case(name, ok, out):
        nonlocal total
        total += 1
        print(f'{"ok  " if ok else "FAIL"} {name}')
        if not ok:
            fails.append(name)
            print('     ' + out.strip().replace('\n', '\n     '))

    def verdict(last, word, **want):
        m = VERDICT.match(last)
        if not m or m.group(1) != word:
            return False
        fields = dict(kv.split('=', 1) for kv in last.split(' ')[2:])
        return all(fields.get(k) == str(v) for k, v in want.items())

    def last_argv():
        lines = (tmp / 'argv.log').read_text(encoding='utf-8').splitlines()
        return [json.loads(line) for line in lines]

    def gone(pid, wait=10):
        end = time.monotonic() + wait
        while time.monotonic() < end:
            try:
                os.kill(pid, 0)
            except ProcessLookupError:
                return True
            except PermissionError:
                return False
            try:
                if os.waitpid(pid, os.WNOHANG)[0]:
                    return True
            except ChildProcessError:
                pass
            time.sleep(0.2)
        return False

    try:
        if real:
            cli = os.environ.get('UNITY_CLI') or shutil.which('unity')
            code, out, last = run(['which', '--unity', cli or 'unity'])
            case('real CLI: which reads a 1.1 version', code == 0 and verdict(last, 'PASS', exit=0), out)
            code, out, last = run(['command', 'editor', 'status', '--unity', cli or 'unity', '--timeout', '20'])
            case('real CLI: command editor status is a PASS, or UNVERIFIED and retryable with no Editor',
                 (code == 0 and verdict(last, 'PASS')) or (code == 3 and verdict(last, 'UNVERIFIED', retryable='yes')), out)
            return finish(fails, total)

        fake = executable('unity', FAKE_CLI)
        install = tmp / 'install'
        (install / 'Editor').mkdir(parents=True)
        editor = executable('install/Editor/Unity', FAKE_EDITOR)
        u = ['--unity', str(fake)]
        proj = tmp / 'CourierRun'
        (proj / 'ProjectSettings').mkdir(parents=True)
        (proj / 'ProjectSettings' / 'ProjectVersion.txt').write_text('m_EditorVersion: 6000.4.4f1\n', encoding='utf-8')
        P = str(proj)
        res = tmp / 'res' / 'editmode.xml'
        res.parent.mkdir()

        code, out, last = run(['which', '--project', P] + u, {'FAKE_CLI_EDITOR_DIR': str(install)})
        case('which: version and the Editor of the project', code == 0 and verdict(last, 'PASS')
             and 'version: 1.1.0' in out and f'editor: {editor}' in out, out)
        code, out, last = run(['which'] + u, {'FAKE_CLI_VERSION': '1.0.0-beta.9'})
        case('which: a CLI older than 1.1.0 is UNVERIFIED', code == 3 and verdict(last, 'UNVERIFIED'), out)

        res.write_text('<test-run total="9" passed="9" failed="0" skipped="0"/>', encoding='utf-8')
        code, out, last = run(['test', P, '--mode', 'EditMode', '--results', str(res), '--timeout', '60'] + u)
        args = last_argv()[-1]
        case('test: results with total>0 and no failure is PASS, flags as documented',
             code == 0 and verdict(last, 'PASS', exit=0, results='present', code='-')
             and args[:2] == ['test', P] and args[args.index('--output') + 1] == str(res.resolve())
             and args[args.index('--timeout') + 1] == '60'
             and all(f in args for f in GLOBAL) and 'tests: total=2 passed=2' in out, out)
        code, out, last = run(['test', P, '--results', str(res)] + u, {'FAKE_CLI_CASE': 'fail'})
        case('test: exit 8 with failures is FAIL and names the failing test',
             code == 2 and verdict(last, 'FAIL', exit=8, code='TESTS_FAILED', results='present', retryable='no')
             and 'failed: CourierRun.Routes.Leg0' in out, out)
        res.write_text('<test-run total="9" passed="9" failed="0" skipped="0"/>', encoding='utf-8')
        code, out, last = run(['test', P, '--results', str(res)] + u, {'FAKE_CLI_CASE': 'noxml'})
        case('test: exit 0 without a results file is UNVERIFIED, and a stale file is not read',
             code == 3 and verdict(last, 'UNVERIFIED', exit=0, results='missing') and not res.exists(), out)
        code, out, last = run(['test', P] + u, {'FAKE_CLI_CASE': 'zero'})
        case('test: a results file with total=0 is UNVERIFIED', code == 3 and verdict(last, 'UNVERIFIED', results='present'), out)
        code, out, last = run(['test', P] + u, {'FAKE_CLI_CASE': 'skipped'})
        case('test: a results file where every test was skipped is UNVERIFIED',
             code == 3 and verdict(last, 'UNVERIFIED', exit=0, results='present') and 'no test passed' in out, out)
        code, out, last = run(['test', P] + u, {'FAKE_CLI_CASE': 'exit:6:TEST_RUN_ERROR'})
        case('test: exit 6 is FAIL', code == 2 and verdict(last, 'FAIL', exit=6, code='TEST_RUN_ERROR', results='missing'), out)
        code, out, last = run(['test', P] + u, {'FAKE_CLI_CASE': 'open', 'FAKE_CLI_OPEN': P})
        case('test: exit 6 on a project already open is UNVERIFIED and says so',
             code == 3 and verdict(last, 'UNVERIFIED', exit=6) and 'open in Editor pid 4242' in out, out)
        for n, name in sorted((n, v[0]) for n, v in UNITY_CLI_EXIT.items() if v[1]):
            code, out, last = run(['test', P] + u, {'FAKE_CLI_CASE': f'exit:{n}:{name}'})
            case(f'test: retryable exit {n} is UNVERIFIED retryable=yes',
                 code == 3 and verdict(last, 'UNVERIFIED', exit=n, code=name, retryable='yes'), out)
        for n, word, rc in ((3, 'UNVERIFIED', 3), (11, 'UNVERIFIED', 3), (13, 'FAIL', 2), (2, 'FAIL', 2), (99, 'UNVERIFIED', 3)):
            code, out, last = run(['test', P] + u, {'FAKE_CLI_CASE': f'exit:{n}:SOME_CODE'})
            case(f'test: exit {n} is {word}', code == rc and verdict(last, word, exit=n, retryable='no'), out)

        child, pidfile = tmp / 'child.pid', tmp / 'editor.pid'
        start = time.monotonic()
        code, out, last = run(['test', P, '--timeout', '1', '--grace', '1', '--term-wait', '1'] + u,
                              {'FAKE_CLI_CASE': 'hang', 'FAKE_CLI_CHILD': str(child),
                               'FAKE_CLI_EDITOR_PIDFILE': str(pidfile), 'FAKE_CLI_PROJECT': P})
        took = time.monotonic() - start
        cpid = int(child.read_text()) if child.is_file() else None
        epid = int(pidfile.read_text()) if pidfile.is_file() else None
        case('timeout: the group is killed (TERM ignored), a left Editor is ended, UNVERIFIED retryable',
             code == 3 and verdict(last, 'UNVERIFIED', exit='-', retryable='yes') and took < 30
             and cpid and gone(cpid) and epid and gone(epid) and f'ended Editor pid {epid}' in out, out)

        build_out = tmp / 'build' / 'CourierRun.app'
        code, out, last = run(['build', P, '--target', 'StandaloneOSX', '--output', str(build_out)] + u
                              + ['--', '--allow-dirty-build'])
        args = last_argv()[-1]
        case('build: output written by the run is PASS; extra goes to the CLI',
             code == 0 and verdict(last, 'PASS', results='present') and '--allow-dirty-build' in args
             and args[args.index('--target') + 1] == 'StandaloneOSX', out)
        code, out, last = run(['build', P, '--target', 'StandaloneOSX', '--output', str(build_out)] + u,
                              {'FAKE_CLI_CASE': 'nooutput'})
        case('build: exit 0 with an output left from before is UNVERIFIED',
             code == 3 and verdict(last, 'UNVERIFIED', exit=0, results='missing') and build_out.exists(), out)
        code, out, last = run(['build', P, '--execute-method', 'CourierRun.Build.Run'] + u, {'FAKE_CLI_CASE': 'nooutput'})
        case('build: exit 0 with no output path to check is UNVERIFIED', code == 3
             and verdict(last, 'UNVERIFIED', exit=0, results='missing'), out)
        exec_out = tmp / 'build' / 'exec'
        code, out, last = run(['build', P, '--target', 'StandaloneOSX', '--execute-method', 'CourierRun.Build.Run',
                               '--output', str(exec_out)] + u)
        args = last_argv()[-1]
        case('build: --target, --execute-method and --output go together; the output is the evidence',
             code == 0 and verdict(last, 'PASS', results='present')
             and '--target' in args and '--execute-method' in args and '--output' in args, out)
        prov_out = tmp / 'build' / 'prov'
        code, out, last = run(['build', P, '--target', 'StandaloneOSX', '--output', str(prov_out)] + u,
                              {'FAKE_CLI_CASE': 'provenance'})
        case('build: an output holding only the provenance manifest is UNVERIFIED',
             code == 3 and verdict(last, 'UNVERIFIED', exit=0, results='missing'), out)
        code, out, last = run(['build', P] + u)
        case('build: no --target/--profile/--execute-method is a usage error', code == 1, out)
        code, out, last = run(['build', P, '--target', 'Android', '--profile', 'Android-Release'] + u)
        case('build: --target with --profile is a usage error', code == 1, out)
        code, out, last = run(['test', 'CourierRun', '--results', 'rel/editmode.xml'] + u, cwd=str(tmp))
        args = last_argv()[-1]
        case('relative paths are kept relative to the caller: the CLI runs in the caller\'s directory',
             code == 0 and verdict(last, 'PASS') and args[1].endswith('CourierRun')
             and (tmp / 'rel' / 'editmode.xml').is_file(), out)

        outfile = tmp / 'legs.json'
        code, out, last = run(['run', P, '--sentinel', 'COURIER_ROUTES_BAKED', '--out', str(outfile)] + u
                              + ['--', '-executeMethod', 'CourierRun.Tools.BakeRoutes.Run'], {'FAKE_CLI_OUT': str(outfile)})
        log = next((pathlib.Path(line[5:].split(' (')[0]) for line in out.splitlines() if line.startswith('log: ')), None)
        logged = log.read_text(encoding='utf-8') if log and log.is_file() else ''
        case('run: sentinel and --out present is PASS; the access token is masked in the log',
             code == 0 and verdict(last, 'PASS', results='present') and 's3cr3t' not in logged
             and '-accessToken ***' in logged and 's3cr3t' not in out, out)
        code, out, last = run(['run', P, '--sentinel', 'COURIER_ROUTES_BAKED'] + u
                              + ['--', '-executeMethod', 'CourierRun.Tools.BakeRoutes.Run'], {'FAKE_CLI_CASE': 'nosentinel'})
        case('run: exit 0 without the sentinel is UNVERIFIED', code == 3 and verdict(last, 'UNVERIFIED', exit=0, results='missing'), out)
        code, out, last = run(['run', P, '--sentinel', 'COURIER_ROUTES_BAKED'] + u
                              + ['--', '-executeMethod', 'CourierRun.Tools.BakeRoutes.Run'], {'FAKE_CLI_CASE': 'midline'})
        case('run: the sentinel inside a line, not at its start, is not a hit',
             code == 3 and verdict(last, 'UNVERIFIED', exit=0, results='missing'), out)
        code, out, last = run(['run', P] + u + ['--', '-executeMethod', 'CourierRun.Tools.BakeRoutes.Run'])
        case('run: exit 0 with neither --sentinel nor --out is UNVERIFIED',
             code == 3 and verdict(last, 'UNVERIFIED', exit=0, results='missing'), out)
        n_before = len(last_argv())
        code, out, last = run(['run', P, '--sentinel', 'ROUTES_BAKED'] + u
                              + ['--', '-executeMethod', 'CourierRun.Tools.BakeRoutes.Run', '-routesMarker', 'ROUTES_BAKED'])
        case('run: a sentinel the command line carries is refused (exit 1) and nothing runs',
             code == 1 and 'refused' in out and len(last_argv()) == n_before, out)
        code, out, last = run(['run', P, '--command', 'courier.routes bake'] + u + ['--', '--route', 'harbour'])
        args = last_argv()[-1]
        case('run --command: the result is shown, parameters after --',
             code == 0 and verdict(last, 'PASS', results='n/a') and '"parcels": 3' in out
             and args[-3:] == ['--', '--route', 'harbour'], out)
        code, out, last = run(['run', P, '--command', 'courier.routes bake'] + u, {'FAKE_CLI_CASE': 'noresult'})
        case('run --command: exit 0 with no data.result is UNVERIFIED', code == 3 and verdict(last, 'UNVERIFIED', exit=0), out)

        code, out, last = run(['command', 'script', 'eval', '--project-path', P] + u + ['--', 'return GameProbe.Json();'])
        args = last_argv()[-1]
        case('command: a result is PASS; --result-only is passed', code == 0 and verdict(last, 'PASS')
             and args[:4] == ['command', 'script', 'eval', 'return GameProbe.Json();'] and '--result-only' in args, out)
        code, out, last = run(['command', 'editor', 'status'] + u, {'FAKE_CLI_CASE': 'exit:12:PIPELINE_UNREACHABLE'})
        case('command: no reachable Editor is UNVERIFIED retryable',
             code == 3 and verdict(last, 'UNVERIFIED', exit=12, code='PIPELINE_UNREACHABLE', retryable='yes'), out)
        code, out, last = run(['command', 'courier.routes', 'nosuch'] + u, {'FAKE_CLI_CASE': 'exit:13:REMOTE_COMMAND_NOT_FOUND'})
        case('command: an unknown command is FAIL', code == 2 and verdict(last, 'FAIL', exit=13), out)
        code, out, last = run(['command', 'editor', 'status'] + u, {'FAKE_CLI_CASE': 'empty'})
        case('command: exit 0 with no result is UNVERIFIED', code == 3 and verdict(last, 'UNVERIFIED', exit=0), out)

        raw_res = tmp / 'raw.xml'
        code, out, last = run(['raw', P, '--editor', str(editor), '--sentinel', 'DEPOT_BAKED'] + u
                              + ['--', '-batchmode', '-quit', '-executeMethod', 'CourierRun.Tools.Bake.Run'])
        case('raw: exit 0 with the sentinel is PASS; -projectPath and -logFile added',
             code == 0 and verdict(last, 'PASS', results='present') and '-projectPath' in out and '-logFile' in out, out)
        code, out, last = run(['raw', P, '--results', str(raw_res)] + u
                              + ['--', '-batchmode', '-runTests', '-testResults', str(raw_res)],
                              {'FAKE_CLI_EDITOR_DIR': str(install)})
        case('raw: the Editor comes from `unity editors path`; NUnit results are counted',
             code == 0 and verdict(last, 'PASS', results='present') and 'tests: total=1' in out, out)
        code, out, last = run(['raw', P, '--editor', str(editor)] + u + ['--', '-batchmode'], {'FAKE_EDITOR_CASE': 'licence'})
        case('raw: Editor exit 198 is UNVERIFIED (licence)', code == 3 and verdict(last, 'UNVERIFIED', exit=198), out)
        code, out, last = run(['raw', P, '--editor', str(editor)] + u + ['--', '-batchmode'],
                              {'FAKE_EDITOR_CASE': 'locked', 'FAKE_CLI_OPEN': P})
        case('raw: a failed Editor on a project already open is UNVERIFIED and says so',
             code == 3 and verdict(last, 'UNVERIFIED', exit=1) and 'open in Editor pid 4242' in out, out)
        code, out, last = run(['raw', P, '--editor', str(editor)] + u + ['--', '-batchmode'], {'FAKE_EDITOR_CASE': 'locked'})
        case('raw: Editor exit 1 is FAIL', code == 2 and verdict(last, 'FAIL', exit=1), out)
        code, out, last = run(['raw', P, '--editor', str(editor), '--sentinel', 'DEPOT_BAKED'] + u + ['--', '-batchmode'],
                              {'FAKE_CLI_OPEN': P})
        case('raw: Editor exit 0 on a project already open is UNVERIFIED, sentinel or not',
             code == 3 and verdict(last, 'UNVERIFIED', exit=0) and 'already open' in out, out)
        code, out, last = run(['raw', P, '--editor', str(editor)] + u + ['--', '-batchmode', '-quit'])
        case('raw: Editor exit 0 with neither --sentinel nor --results is UNVERIFIED',
             code == 3 and verdict(last, 'UNVERIFIED', exit=0, results='missing'), out)
        code, out, last = run(['raw', P, '--editor', str(editor), '--sentinel', 'Bake.Run'] + u
                              + ['--', '-batchmode', '-executeMethod', 'CourierRun.Tools.Bake.Run'])
        case('raw: a sentinel the command line carries is refused (exit 1)', code == 1 and 'refused' in out, out)
        code, out, last = run(['raw', P, '--editor', str(editor), '--results', str(raw_res)] + u
                              + ['--', '-batchmode', '-runTests', '-testResults', str(raw_res)], {'FAKE_EDITOR_CASE': 'skipped'})
        case('raw: a results file where every test was skipped is UNVERIFIED',
             code == 3 and verdict(last, 'UNVERIFIED', exit=0) and 'no test passed' in out, out)
        code, out, last = run(['raw', P, '--editor', str(editor), '--sentinel', 'DEPOT_BAKED'] + u + ['--', '-batchmode'],
                              {'FAKE_EDITOR_CASE': 'cs'})
        case('raw: an error CS line is FAIL', code == 2 and verdict(last, 'FAIL', exit=0) and 'CS0103' in out, out)
        code, out, last = run(['raw', P, '--editor', str(editor), '--sentinel', 'DEPOT_BAKED'] + u + ['--', '-batchmode'],
                              {'FAKE_EDITOR_CASE': 'quiet'})
        case('raw: no sentinel is UNVERIFIED', code == 3 and verdict(last, 'UNVERIFIED', results='missing'), out)
        code, out, last = run(['raw', P] + u + ['--', '-batchmode'])
        case('raw: no Editor binary is UNVERIFIED', code == 3 and verdict(last, 'UNVERIFIED', exit='-'), out)
        code, out, last = run(['raw', str(tmp / 'nope')] + u + ['--', '-batchmode'])
        case('raw: a folder that is not a project is refused (exit 1)', code == 1, out)

        code, out, last = run(['test', P, '--unity', str(tmp / 'no-such-unity')])
        case('missing binary (--unity) is UNVERIFIED exit=-', code == 3 and verdict(last, 'UNVERIFIED', exit='-'), out)
        code, out, last = run(['test', P], {'PATH': str(empty_path)})
        case('no unity on PATH is UNVERIFIED', code == 3 and verdict(last, 'UNVERIFIED', exit='-') and 'from PATH' in out, out)
        code, out, last = run(['--no-such-flag'])
        case('a bad flag is a usage error (exit 1)', code == 1, out)
        code, out, last = run(['raw', P] + u)
        case('raw with no Editor flags is a usage error (exit 1)', code == 1, out)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return finish(fails, total)


def finish(fails, total):
    print(f'{TOOL} selftest: {"PASS" if not fails else "FAIL"} {total - len(fails)}/{total}')
    return 0 if not fails else 1


if __name__ == '__main__':
    sys.exit(main())
