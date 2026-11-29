#!/usr/bin/env python3
"""test_report.py: the verdict of an automation test run, read from its JSON report and its log.

The engine writes a JSON report under the folder given to -ReportExportPath and prints one
`Test Started.` and one `Test Completed. Result={...}` line per test and a closing
`**** TEST COMPLETE. EXIT CODE: <n> ****` line. This script reads either or both, and never runs
the engine: the run itself is the editor runner's job.

  python3 test_report.py --report Saved/TestReports/route --log run.log
  python3 test_report.py --log run.log --min-tests 3 --require CourierRun.RouteMath.Length
  python3 test_report.py --report out/ --json-out summary.json
  python3 test_report.py --selftest

What it judges:
  - a test passes only with state `Success` (report) or `Result={Success}` (log); any other
    state fails, except `Skipped`, which is reported and counted as not run;
  - zero tests run is a failure (a filter that matched nothing, a module that did not load);
  - a test that started and never completed, a report with `inProcess` or `notRun` above zero,
    a log with no closing EXIT CODE line after tests started, or a Fatal line: the run ended
    early (a crash, a kill, a timeout), a failure;
  - a non-zero EXIT CODE; report counters that disagree with the report's test list; a report and
    a log that disagree on a test;
  - `--require PATH`: that test must be present and pass; `--min-tests N`: at least N ran.

Exit codes: 0 PASS; 2 FAIL (the run was read and failed); 3 UNVERIFIED (nothing could be read:
a missing file, no report with a `tests` list, a log with no automation lines); 1 usage error or
a failed selftest. The last line is the verdict: `test_report: PASS|FAIL|UNVERIFIED ...`.
Standard library only.
"""
import argparse
import contextlib
import io
import json
import pathlib
import re
import shutil
import sys
import tempfile

TOOL = 'test_report'
COUNTERS = ('succeeded', 'succeededWithWarnings', 'failed', 'notRun', 'inProcess')
STARTED = re.compile(r'Test Started\. Name=\{(?P<name>[^}]*)\}\s*Path=\{(?P<path>[^}]*)\}')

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
    """Nothing could be read from a source."""


def read_text(path: pathlib.Path) -> str:
    raw = path.read_bytes()
    if raw.startswith((b'\xff\xfe', b'\xfe\xff')):
        return raw.decode('utf-16')
    return raw.decode('utf-8-sig', errors='replace')


def find_report(path: pathlib.Path) -> pathlib.Path:
    """The report file: the path itself, or the newest *.json under it that holds a tests list."""
    if not path.exists():
        raise Harness(f'{path}: no such file or folder')
    if path.is_file():
        return path
    found = []
    for p in sorted(path.rglob('*.json')):
        try:
            doc = json.loads(read_text(p))
        except (OSError, ValueError):
            continue
        if isinstance(doc, dict) and isinstance(doc.get('tests'), list):
            found.append(p)
    if not found:
        raise Harness(f'{path}: no JSON report with a "tests" list under it')
    return max(found, key=lambda p: p.stat().st_mtime)


def read_report(path: pathlib.Path) -> dict:
    report = find_report(path)
    try:
        doc = json.loads(read_text(report))
    except (OSError, ValueError) as e:
        raise Harness(f'{report}: not readable as JSON ({e})') from None
    if not isinstance(doc, dict) or not isinstance(doc.get('tests'), list):
        raise Harness(f'{report}: no "tests" list')
    tests = []
    for t in doc['tests']:
        if not isinstance(t, dict):
            continue
        name = t.get('fullTestPath') or t.get('testDisplayName') or '?'
        messages = []
        for entry in t.get('entries') or []:
            event = entry.get('event') if isinstance(entry, dict) else None
            if isinstance(event, dict) and event.get('type') not in (None, 'Info'):
                messages.append(f"{event.get('type')}: {event.get('message', '')}".strip())
        tests.append({'path': str(name), 'state': str(t.get('state', '')), 'messages': messages[:2]})
    counters = {k: doc[k] for k in COUNTERS if isinstance(doc.get(k), int) and not isinstance(doc.get(k), bool)}
    return {'file': str(report), 'tests': tests, 'counters': counters}


def read_log(path: pathlib.Path) -> dict:
    if not path.is_file():
        raise Harness(f'{path}: no such file')
    text = read_text(path)
    found = unreal_log_markers(text)
    started = []
    for no, line in enumerate(text.splitlines(), 1):
        m = STARTED.search(line)
        if m:
            started.append((no, m.group('path')))
    if not started and not found['tests'] and not found['tests_exit']:
        raise Harness(f'{path}: no automation lines (no Test Started, Test Completed or TEST COMPLETE line)')
    completed = {}
    for no, result, _name, test_path in found['tests']:
        completed[test_path] = (no, result)
    return {'file': str(path), 'started': started, 'completed': completed,
            'exit': found['tests_exit'][-1] if found['tests_exit'] else None,
            'fatal': found['fatal']}


def judge(report, log, min_tests: int, required: list) -> tuple:
    fails, warns = [], []
    passed, failed, skipped = set(), set(), set()

    if report is not None:
        r_pass, r_fail, r_skip = set(), set(), set()
        for t in report['tests']:
            if t['state'] == 'Success':
                r_pass.add(t['path'])
            elif t['state'] == 'Skipped':
                r_skip.add(t['path'])
            else:
                r_fail.add(t['path'])
                why = '; '.join(t['messages']) or 'no message in the report'
                fails.append(f"FAIL {t['path']}: state {t['state'] or '(empty)'} ({why})")
        c = report['counters']
        if c.get('inProcess', 0) > 0:
            fails.append(f"FAIL report: inProcess {c['inProcess']}: the run ended inside a test (a crash or a kill)")
        if c.get('notRun', 0) > 0:
            fails.append(f"FAIL report: notRun {c['notRun']}: matched tests that never ran")
        if 'failed' in c and c['failed'] != len(r_fail):
            fails.append(f"FAIL report: counter failed={c['failed']} but {len(r_fail)} tests in its list failed")
        if 'succeeded' in c:
            ok_count = c['succeeded'] + c.get('succeededWithWarnings', 0)
            if ok_count != len(r_pass):
                fails.append(f'FAIL report: counters say {ok_count} succeeded but {len(r_pass)} tests in its list have state Success')
        passed |= r_pass
        failed |= r_fail
        skipped |= r_skip

    if log is not None:
        l_pass = {p for p, (_n, res) in log['completed'].items() if res == 'Success'}
        l_skip = {p for p, (_n, res) in log['completed'].items() if res == 'Skipped'}
        l_fail = set(log['completed']) - l_pass - l_skip
        for p in sorted(l_fail):
            no, res = log['completed'][p]
            fails.append(f'FAIL {p}: log line {no}: Result={{{res}}}')
        for no, category, line in log['fatal'][:3]:
            fails.append(f'FAIL log line {no}: a Fatal line ({category}): the process ended there')
        open_tests = [(no, p) for no, p in log['started'] if p not in log['completed']]
        for no, p in open_tests:
            fails.append(f'FAIL {p}: started at log line {no} and never completed (a crash, a hang or a kill)')
        if log['exit'] is None:
            if log['started']:
                fails.append('FAIL log: no TEST COMPLETE. EXIT CODE line: the run did not finish')
        elif log['exit'][1] != 0:
            fails.append(f"FAIL log line {log['exit'][0]}: EXIT CODE {log['exit'][1]} (0 means no test failed)")
        if report is not None:
            for p in sorted((passed ^ l_pass) & (passed | l_pass | failed | l_fail)):
                in_r = 'passed' if p in passed else ('failed' if p in failed else 'absent')
                in_l = 'passed' if p in l_pass else ('failed' if p in l_fail else 'absent')
                if in_r != in_l:
                    fails.append(f'FAIL {p}: the report says {in_r}, the log says {in_l}')
        passed = (passed | l_pass) - l_fail if report is None else passed
        failed |= l_fail
        skipped |= l_skip

    for p in sorted(skipped - passed - failed):
        warns.append(f'WARN {p}: skipped (excluded or disabled); not counted as run')
    ran = len(passed | failed)
    if ran == 0:
        fails.append('FAIL zero tests ran: the filter matched nothing, or the module holding the tests did not load')
    elif ran < min_tests:
        fails.append(f'FAIL {ran} tests ran, fewer than --min-tests {min_tests}')
    for req in required:
        if req not in passed:
            state = 'failed' if req in failed else ('skipped' if req in skipped else 'absent')
            fails.append(f'FAIL required test {req}: {state}')
    counts = {'passed': len(passed - failed), 'failed': len(failed), 'skipped': len(skipped - passed - failed)}
    return fails, warns, counts


def run(args) -> int:
    report = log = None
    notes = []
    if args.report:
        try:
            report = read_report(pathlib.Path(args.report))
        except Harness as e:
            notes.append(f'report: {e}')
    if args.log:
        try:
            log = read_log(pathlib.Path(args.log))
        except Harness as e:
            notes.append(f'log: {e}')
    if report is None and log is None:
        print(f'{TOOL}: UNVERIFIED nothing read; ' + '; '.join(notes))
        return 3
    for n in notes:
        print(f'WARN {n}')
    fails, warns, counts = judge(report, log, args.min_tests, args.require or [])
    for line in warns + fails:
        print(line)
    sources = ', '.join(s for s in (report and f"report {report['file']}", log and f"log {log['file']}") if s)
    summary = f"{counts['passed']} passed, {counts['failed']} failed, {counts['skipped']} skipped; {sources}"
    verdict = 'FAIL' if fails else 'PASS'
    if args.json_out:
        out = {'tool': TOOL, 'pass': not fails, 'counts': counts, 'problems': fails, 'warnings': warns,
               'report': report and report['file'], 'log': log and log['file']}
        pathlib.Path(args.json_out).write_text(json.dumps(out, indent=2) + '\n', encoding='utf-8')
    n = len(fails)
    print(f'{TOOL}: {verdict} ' + (f'{n} problem{"" if n == 1 else "s"}; ' if fails else '') + summary)
    return 2 if fails else 0


# ---------------------------------------------------------------- selftest

def _report(tests, **counters) -> dict:
    doc = {'devices': [], 'reportCreatedOn': '', 'totalDuration': 0.1, 'comparisonExported': False,
           'comparisonExportDirectory': '', 'tests': []}
    for path, state in tests:
        doc['tests'].append({'testDisplayName': path.rsplit('.', 1)[-1], 'fullTestPath': path, 'state': state,
                             'deviceInstance': [], 'duration': 0.01, 'dateTime': '', 'warnings': 0,
                             'errors': 0 if state == 'Success' else 1, 'artifacts': [],
                             'entries': [] if state == 'Success' else [
                                 {'event': {'type': 'Error', 'message': 'expected 700, got 500', 'context': '',
                                            'artifact': ''}, 'filename': 'RouteMathTest.cpp', 'lineNumber': 12,
                                  'timestamp': ''}]})
    base = {'succeeded': sum(1 for _p, s in tests if s == 'Success'), 'succeededWithWarnings': 0,
            'failed': sum(1 for _p, s in tests if s not in ('Success', 'Skipped')), 'notRun': 0, 'inProcess': 0}
    base.update(counters)
    doc.update(base)
    return doc


def _log(lines, exit_code=0) -> str:
    stamp = '[2026.01.01-00.00.00:000][  1]'
    out = [f'{stamp}LogTemp: Display: starting the editor']
    for kind, path, result in lines:
        short = path.rsplit('.', 1)[-1]
        if kind == 'start':
            out.append(f'{stamp}LogTemp: Display: Test Started. Name={{{short}}} Path={{{path}}}')
        else:
            out.append(f'{stamp}LogTemp: Display: Test Completed. Result={{{result}}}. Name={{{short}}} Path={{{path}}}')
    if exit_code is not None:
        out.append(f'{stamp}LogTemp: Display: **** TEST COMPLETE. EXIT CODE: {exit_code} ****')
    return '\n'.join(out) + '\n'


def selftest() -> int:
    tmp = pathlib.Path(tempfile.mkdtemp(prefix='test-report-'))
    try:
        return _selftest(tmp)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _selftest(tmp: pathlib.Path) -> int:
    a, b = 'CourierRun.RouteMath.Length', 'CourierRun.RouteMath.Spec.EmptyRoute'
    results = []

    def write(name, content, bom=False):
        p = tmp / name
        p.parent.mkdir(parents=True, exist_ok=True)
        data = json.dumps(content) if isinstance(content, dict) else content
        p.write_bytes((b'\xef\xbb\xbf' if bom else b'') + data.encode('utf-8'))
        return p

    def case(label, want, argv, says=None):
        """Exit code `want`, and with `says` that text in the output: each failure case proves its own check."""
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = main(argv)
        ok = code == want and (says is None or says in buf.getvalue())
        results.append(ok)
        print(f'{"ok  " if ok else "FAIL"} {label}: exit {code} (want {want}'
              + (f', output naming {says!r}' if says else '') + ')')

    good_log = [('start', a, ''), ('done', a, 'Success'), ('start', b, ''), ('done', b, 'Success')]
    write('pass/rep/index.json', _report([(a, 'Success'), (b, 'Success')]), bom=True)
    write('pass/run.log', _log(good_log))
    case('report and log agree, both pass', 0, ['--report', str(tmp / 'pass/rep'), '--log', str(tmp / 'pass/run.log')])
    case('report only, a required test that passed', 0, ['--report', str(tmp / 'pass/rep'), '--require', a])
    case('a required test that is absent', 2, ['--report', str(tmp / 'pass/rep'), '--require', 'CourierRun.Nope'],
         'required test CourierRun.Nope: absent')
    case('fewer tests than --min-tests', 2, ['--log', str(tmp / 'pass/run.log'), '--min-tests', '3'],
         'fewer than --min-tests 3')

    write('fail/rep/index.json', _report([(a, 'Success'), (b, 'Fail')]))
    case('a test in a state other than Success', 2, ['--report', str(tmp / 'fail/rep')], f'FAIL {b}: state Fail')

    write('zero/rep/index.json', _report([]))
    write('zero/run.log', _log([]))
    case('zero tests in the report', 2, ['--report', str(tmp / 'zero/rep')], 'FAIL zero tests ran')
    case('zero tests in the log, EXIT CODE 0', 2, ['--log', str(tmp / 'zero/run.log')], 'FAIL zero tests ran')

    write('skip/rep/index.json', _report([(a, 'Success'), (b, 'Skipped')]))
    write('skiponly/rep/index.json', _report([(b, 'Skipped')]))
    case('one pass and one skipped', 0, ['--report', str(tmp / 'skip/rep')], f'WARN {b}: skipped')
    case('only skipped tests', 2, ['--report', str(tmp / 'skiponly/rep')], 'FAIL zero tests ran')

    write('crash/run.log', _log([('start', a, ''), ('done', a, 'Success'), ('start', b, '')], exit_code=None))
    write('crash/rep/index.json', _report([(a, 'Success')], inProcess=1))
    case('log: a test started and never completed, no EXIT CODE', 2, ['--log', str(tmp / 'crash/run.log')],
         f'FAIL {b}: started at log line')
    case('log: the same run reports its missing EXIT CODE line', 2, ['--log', str(tmp / 'crash/run.log')],
         'no TEST COMPLETE. EXIT CODE line')
    case('report: inProcess above zero', 2, ['--report', str(tmp / 'crash/rep')], 'FAIL report: inProcess 1')
    write('fatal/run.log', _log(good_log[:2], exit_code=None) + '[x]LogTemp: Fatal: assertion failed\n')
    case('log: a Fatal line', 2, ['--log', str(tmp / 'fatal/run.log')], 'a Fatal line (LogTemp)')

    write('exit/run.log', _log(good_log, exit_code=1))
    case('every test passed but EXIT CODE 1', 2, ['--log', str(tmp / 'exit/run.log')], 'EXIT CODE 1')

    write('disagree/run.log', _log([('start', a, ''), ('done', a, 'Success'), ('start', b, ''), ('done', b, 'Fail')]))
    case('report says pass, log says fail', 2, ['--report', str(tmp / 'pass/rep'), '--log', str(tmp / 'disagree/run.log')],
         'the report says passed, the log says failed')
    write('counters/rep/index.json', _report([(a, 'Success'), (b, 'Success')], succeeded=5))
    case('counters disagree with the tests list', 2, ['--report', str(tmp / 'counters/rep')], 'counters say 5 succeeded')

    (tmp / 'empty').mkdir()
    write('nolines/run.log', '[x]LogTemp: Display: the editor started and quit\n')
    case('missing report folder', 3, ['--report', str(tmp / 'nowhere')])
    case('a folder with no report', 3, ['--report', str(tmp / 'empty')])
    case('a log with no automation lines', 3, ['--log', str(tmp / 'nolines/run.log')])
    case('missing report but a log showing a crash', 2, ['--report', str(tmp / 'empty'), '--log', str(tmp / 'crash/run.log')],
         'never completed')
    case('no input at all is a usage error', 1, [])
    case('an unknown flag is a usage error', 1, ['--no-such-flag'])

    out = tmp / 'summary.json'
    main(['--report', str(tmp / 'pass/rep'), '--json-out', str(out)])
    summary = json.loads(out.read_text(encoding='utf-8'))
    ok = summary.get('pass') is True and summary.get('counts', {}).get('passed') == 2
    results.append(ok)
    print(f'{"ok  " if ok else "FAIL"} --json-out writes pass and counts')

    good = all(results)
    print(f'{TOOL} selftest: {"PASS" if good else "FAIL"} {sum(results)}/{len(results)}')
    return 0 if good else 1


class UsageParser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        self.exit(1, f'{self.prog}: error: {message}\n')


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] in ('selftest', '--selftest'):
        return selftest()
    ap = UsageParser(prog=TOOL, description=__doc__.split('\n')[0])
    ap.add_argument('--report', help='the -ReportExportPath folder, or one report .json')
    ap.add_argument('--log', help='the run\'s log file or captured standard output')
    ap.add_argument('--min-tests', type=int, default=1, help='fewest tests that must run (default 1)')
    ap.add_argument('--require', action='append', metavar='PATH', help='a full test path that must run and pass')
    ap.add_argument('--json-out', metavar='FILE', help='write a summary JSON')
    try:
        args = ap.parse_args(argv)
    except SystemExit as e:
        return int(e.code) if isinstance(e.code, int) else 1
    if not args.report and not args.log:
        ap.print_usage(sys.stderr)
        print(f'{TOOL}: error: give --report, --log or both', file=sys.stderr)
        return 1
    if args.min_tests < 1:
        print(f'{TOOL}: error: --min-tests must be at least 1', file=sys.stderr)
        return 1
    return run(args)


if __name__ == '__main__':
    sys.exit(main())
