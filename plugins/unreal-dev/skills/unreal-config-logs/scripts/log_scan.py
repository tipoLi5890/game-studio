#!/usr/bin/env python3
"""log_scan.py — read an Unreal log and say what it proves: errors and warnings by category, the
first error rather than the cascade after it, fatal blocks, the sentinel, crash folders.

  log_scan.py Saved/Logs/CourierRun.log
  log_scan.py --project CourierRun                     # the newest file in Saved/Logs, and Saved/Crashes
  log_scan.py run.log --require-sentinel               # an editor script's log: no sentinel is UNVERIFIED
  log_scan.py run.log --ignore-category LogCourierRun --ignore 'parcel .* has no destination'
  log_scan.py run.log --pattern 'my engine text for an ensure'   # extra lines that count as errors
  log_scan.py - < captured_stdout.txt                  # read standard input
  log_scan.py --selftest

A marker line is a category token followed by a verbosity word (`LogCourierRun: Error: ...`): the
engine documents the categories and the verbosity names, not the whole line layout, so this is a
heuristic and the prefix before the category may be anything. Assert and ensure text is not
documented either; give your engine's own text with --pattern once you have seen it.

Blocks: consecutive marker lines of one category (a crash dump is often many of them) and the
lines after them that carry no category token (a call stack, a wrapped message) form one block.
The first error is the earliest Fatal or Error block that is not ignored; later blocks are listed
by category with their counts, repeated messages folded.

Verdict (last line): log_scan: PASS|FAIL|UNVERIFIED fatal=N errors=N warnings=N blocks=N sentinel=...
  FAIL        a Fatal or Error line, an UNREAL_DEV_FAIL sentinel, an automation exit code other
              than 0, a crash folder written around the log's last write (--project), or with
              --fail-on-warning a Warning line
  UNVERIFIED  no log, an empty log, or --require-sentinel and no UNREAL_DEV_DONE line
  PASS        none of those; `PASS lines=0` or a log with no engine lines at all is a warning sign

Exit codes: 0 PASS, 2 FAIL, 3 UNVERIFIED (nothing could be judged), 1 usage. Standard library only.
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

TOOL = 'log_scan'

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

# A line that carries any category token (`LogSomething: ...`): it ends the continuation of a block.
CATEGORY_TOKEN = re.compile(r'(?:^|[\s\]])[A-Za-z][A-Za-z0-9_]*:\s')
# Folds repeated messages: numbers, hex addresses and quoted names become placeholders.
FOLD = [(re.compile(r'0x[0-9A-Fa-f]+'), '0x#'), (re.compile(r'\d+'), '#'),
        (re.compile(r"'[^']*'"), "'_'"), (re.compile(r'"[^"]*"'), '"_"')]
CRASH_CONTEXT = 'CrashContext.runtime-xml'
SENTINEL_WORD = {'DONE': 'UNREAL_DEV_DONE', 'FAIL': 'UNREAL_DEV_FAIL'}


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


def read_text(path):
    raw = sys.stdin.buffer.read() if path == '-' else pathlib.Path(path).read_bytes()
    if raw.startswith((b'\xff\xfe', b'\xfe\xff')):
        return raw.decode('utf-16', 'replace')
    return raw.decode('utf-8', 'replace').lstrip('﻿')


def fold(message):
    for rx, repl in FOLD:
        message = rx.sub(repl, message)
    return message


def message_of(line, category):
    """The text after `<category>: <verbosity>: `, or the whole line."""
    m = re.search(re.escape(category) + r':\s+(?:Fatal|Error|Warning):\s*(.*)$', line)
    return m.group(1) if m else line


def filter_found(found, lines, ignore_categories, ignore, patterns):
    """Drop ignored lines; add --pattern hits as errors in category MARKER."""
    def keep(entry):
        _, category, line = entry
        return category not in ignore_categories and not any(rx.search(line) for rx in ignore)
    for level in ('fatal', 'error', 'warning'):
        found[level] = [e for e in found[level] if keep(e)]
    taken = {no for level in ('fatal', 'error') for no, _, _ in found[level]}
    for no, raw in enumerate(lines, 1):
        if no not in taken and any(rx.search(raw) for rx in patterns) and \
                not any(rx.search(raw) for rx in ignore):
            found['error'].append((no, 'MARKER', raw.rstrip()))
    found['error'].sort()
    return found


def blocks_of(found, lines, context):
    """Blocks of Fatal and Error lines: [{'level','category','start','lines'}], in line order."""
    marks = sorted([(no, 'fatal', cat, line) for no, cat, line in found['fatal']] +
                   [(no, 'error', cat, line) for no, cat, line in found['error']])
    blocks = []
    for no, level, cat, line in marks:
        last = blocks[-1] if blocks else None
        if last and last['category'] == cat and no <= last['end'] + 1:
            last['end'] = no
            if len(last['lines']) < context:
                last['lines'].append(line)
            if level == 'fatal':
                last['level'] = 'fatal'
            continue
        blocks.append({'level': level, 'category': cat, 'start': no, 'end': no, 'lines': [line]})
    for b in blocks:                      # continuation lines: no category token, not blank
        n = b['end']
        while n < len(lines) and lines[n].strip() and not CATEGORY_TOKEN.search(lines[n]):
            n += 1
            if len(b['lines']) < context:
                b['lines'].append(lines[n - 1].rstrip())
        b['end'] = n
    return blocks


def newest_log(project):
    logs = project / 'Saved' / 'Logs'
    files = [p for p in logs.glob('*') if p.is_file()] if logs.is_dir() else []
    return max(files, key=lambda p: p.stat().st_mtime) if files else None


def crash_folders(project, around, window):
    """[(folder, files, recent)] under Saved/Crashes; recent: written within `window` seconds
    before the log's last write, or after it."""
    root = project / 'Saved' / 'Crashes'
    out = []
    for d in sorted((p for p in root.glob('*') if p.is_dir()) if root.is_dir() else [],
                    key=lambda p: p.stat().st_mtime, reverse=True):
        files = sorted(f.name for f in d.iterdir() if f.is_file())
        recent = around is not None and d.stat().st_mtime >= around - window
        out.append((d, files, recent))
    return out


def scan(text, args):
    lines = text.splitlines()
    ignore = [re.compile(x) for x in args.ignore]
    patterns = [re.compile(x) for x in args.pattern]
    found = filter_found(unreal_log_markers(text), lines, set(args.ignore_category), ignore, patterns)
    return lines, found, blocks_of(found, lines, args.context)


def report(lines, found, blocks, crashes, args):
    by_cat = {}
    for level in ('fatal', 'error', 'warning'):
        for _, cat, line in found[level]:
            entry = by_cat.setdefault((level, cat), {'count': 0, 'messages': {}})
            entry['count'] += 1
            key = fold(message_of(line, cat))
            entry['messages'][key] = entry['messages'].get(key, 0) + 1
    first = blocks[0] if blocks else None
    fatal = next((b for b in blocks if b['level'] == 'fatal'), None)
    if first:
        print(f'first: line {first["start"]} {first["level"]} {first["category"]}')
        for line in first['lines']:
            print(f'  | {line[:240]}')
    if fatal and fatal is not first:
        print(f'fatal: line {fatal["start"]} {fatal["category"]} (after the first error)')
        for line in fatal['lines']:
            print(f'  | {line[:240]}')
    order = ('fatal', 'error', 'warning')

    def rank(item):
        (level, _), entry = item
        return order.index(level), 0 - entry['count']

    for (level, cat), entry in sorted(by_cat.items(), key=rank):
        print(f'{level:<7} {cat}: {entry["count"]} line(s), {len(entry["messages"])} distinct')
        for msg, n in sorted(entry['messages'].items(), key=lambda kv: -kv[1])[:args.max_list]:
            print(f'          {n:>4} x {msg[:200]}')
    for d, files, recent in crashes:
        tag = 'CRASH' if recent and CRASH_CONTEXT in files else 'crash-folder'
        print(f'{tag}: {d} ({", ".join(files[:6])}{", ..." if len(files) > 6 else ""})')
    for no, result, name, path in found['tests']:
        if result != 'Success':
            print(f'test: line {no} {result} {path or name}')
    sentinel = found['sentinel'][-1] if found['sentinel'] else None
    last = next((ln.strip() for ln in reversed(lines) if ln.strip()), '')
    exit_code = found['tests_exit'][-1][1] if found['tests_exit'] else None
    shown = SENTINEL_WORD[sentinel[1]] + ' ' + sentinel[2] if sentinel else 'none'
    print(f'exit: sentinel={shown}'
          f' tests_exit={exit_code if exit_code is not None else "none"} last_line={last[:160]!r}')
    return {'first': first, 'fatal': fatal, 'by_category': {f'{lv}:{c}': e['count'] for (lv, c), e in by_cat.items()},
            'sentinel': sentinel, 'tests_exit': exit_code, 'blocks': len(blocks),
            'crashes': [{'folder': str(d), 'files': f, 'recent': r} for d, f, r in crashes]}


def main(argv=None):
    p = UsageParser(prog=TOOL, description='Read an Unreal log and give one verdict.')
    p.add_argument('logs', nargs='*', help='log files; - reads standard input')
    p.add_argument('--project', help='a project folder: the newest file in Saved/Logs, and Saved/Crashes')
    p.add_argument('--require-sentinel', action='store_true',
                   help='no UNREAL_DEV_DONE line is UNVERIFIED (the script never reached its end)')
    p.add_argument('--fail-on-warning', action='store_true', help='Warning lines fail too')
    p.add_argument('--ignore-category', action='append', default=[], metavar='CAT',
                   help='a category whose lines are not counted (repeatable)')
    p.add_argument('--ignore', action='append', default=[], metavar='REGEX',
                   help='lines matching are not counted (repeatable)')
    p.add_argument('--pattern', action='append', default=[], metavar='REGEX',
                   help='lines matching count as errors, category MARKER (repeatable)')
    p.add_argument('--context', type=int, default=8, help='lines kept per block (default 8)')
    p.add_argument('--max-list', type=int, default=3, help='distinct messages shown per category (default 3)')
    p.add_argument('--crash-window', type=int, default=600,
                   help='seconds before the log\'s last write in which a crash folder counts as this run\'s (default 600)')
    p.add_argument('--json', metavar='PATH', help='also write the summary as JSON')
    p.add_argument('--selftest', action='store_true', help='run the built-in fixtures')
    if argv is None:
        argv = sys.argv[1:]
    if argv[:1] == ['selftest']:
        argv = ['--selftest'] + argv[1:]
    args = p.parse_args(argv)
    if args.selftest:
        return selftest()
    try:
        for rx in args.ignore + args.pattern:
            re.compile(rx)
    except re.error as e:
        p.error(f'bad regular expression: {e}')
    logs = list(args.logs)
    project = pathlib.Path(args.project) if args.project else None
    if project and not logs:
        found_log = newest_log(project)
        if found_log is None:
            print(f'{TOOL}: UNVERIFIED no log file in {project / "Saved" / "Logs"}')
            return 3
        logs = [str(found_log)]
    if not logs:
        p.error('give a log file, - for standard input, or --project DIR')
    texts = []
    for path in logs:
        try:
            texts.append(read_text(path))
        except OSError as e:
            print(f'{TOOL}: UNVERIFIED cannot read {path}: {e}')
            return 3
        print(f'log: {"<stdin>" if path == "-" else path}')
    text = '\n'.join(texts)
    if not text.strip():
        print(f'{TOOL}: UNVERIFIED the log is empty')
        return 3
    lines, found, blocks = scan(text, args)
    around = None
    if project and logs[-1] != '-':
        around = pathlib.Path(logs[-1]).stat().st_mtime
    crashes = crash_folders(project, around, args.crash_window) if project else []
    summary = report(lines, found, blocks, crashes, args)
    reasons = judge(found, args.fail_on_warning)
    if any(r and CRASH_CONTEXT in f for _, f, r in crashes):
        reasons.append('a crash folder from around this run')
    done = any(state == 'DONE' for _, state, _ in found['sentinel'])
    sentinel = summary['sentinel'][1] if summary['sentinel'] else 'none'
    counts = (f'fatal={len(found["fatal"])} errors={len(found["error"])} warnings={len(found["warning"])} '
              f'blocks={len(blocks)} sentinel={sentinel} lines={len(lines)}')
    if reasons:
        verdict, code = f'FAIL {counts} ({"; ".join(reasons)})', 2
    elif args.require_sentinel and not done:
        verdict, code = f'UNVERIFIED {counts} (no UNREAL_DEV_DONE line: the script never reached its end)', 3
    else:
        verdict, code = f'PASS {counts}', 0
    if args.json:
        summary['verdict'] = verdict.split()[0]
        pathlib.Path(args.json).write_text(json.dumps(summary, indent=2, default=str) + '\n', encoding='utf-8')
    print(f'{TOOL}: {verdict}')
    return code


# ------------------------------------------------------------------------------------ selftest

CLEAN = """\
[00.00.00:000][  0]LogTemp: Display: Running engine for game: CourierRun
[00.00.01:000][  0]LogCourierRun: Warning: parcel 12 has no destination
[00.00.02:000][  0]LogCourierRun: Display: UNREAL_DEV_DONE courier_asset_report assets=4
"""
CASCADE = """\
LogTemp: Display: starting
LogTemp: Error: courier_asset_report: no folder /Game/CourierRun/Props
LogTemp: Error: courier_asset_report: no folder /Game/CourierRun/Characters
LogCourierRun: Error: parcel 7 not found
LogCourierRun: Error: parcel 8 not found
LogCourierRun: Error: parcel 9 not found
LogTemp: Display: UNREAL_DEV_FAIL courier_asset_report root missing
"""
FATAL = """\
LogTemp: Display: starting
LogCourierRun: Warning: route has 0 stops
LogCourierRun: Fatal: route audit cannot continue
  stop 1: Depot
  stop 2: Ledge

LogTemp: Display: shutting down
"""
TESTS = """\
LogTemp: Display: Test Completed. Result={Success} Name={RouteLength} Path={CourierRun.Route.RouteLength}
LogTemp: Display: Test Completed. Result={Fail} Name={Vault} Path={CourierRun.Route.Vault}
LogTemp: Display: **** TEST COMPLETE. EXIT CODE: 1 ****
"""
NO_SENTINEL = """\
LogTemp: Display: starting
LogCourierRun: Display: listing /Game/CourierRun
"""


def selftest():
    tmp = pathlib.Path(tempfile.mkdtemp(prefix='log-scan-selftest-'))
    me = [sys.executable, str(pathlib.Path(__file__).resolve())]
    fails, total = [], 0

    def run(args, stdin=None):
        r = subprocess.run(me + args, capture_output=True, text=True, input=stdin, timeout=60)
        return r.returncode, r.stdout + r.stderr

    def case(name, ok, out):
        nonlocal total
        total += 1
        print(f'{"ok  " if ok else "FAIL"} {name}')
        if not ok:
            fails.append(name)
            print('     ' + out.strip().replace('\n', '\n     '))

    try:
        for name, body in (('clean', CLEAN), ('cascade', CASCADE), ('fatal', FATAL), ('tests', TESTS),
                           ('nosentinel', NO_SENTINEL)):
            (tmp / f'{name}.log').write_text(body, encoding='utf-8')
        code, out = run([str(tmp / 'clean.log'), '--require-sentinel'])
        case('clean log with sentinel passes, the warning is listed', code == 0 and 'PASS' in out.splitlines()[-1]
             and 'warning LogCourierRun: 1' in out and 'sentinel=DONE' in out, out)
        code, out = run([str(tmp / 'clean.log'), '--fail-on-warning'])
        case('--fail-on-warning fails on the warning', code == 2, out)
        code, out = run([str(tmp / 'cascade.log')])
        case('cascade: the first error is the earliest block, repeats folded',
             code == 2 and 'first: line 2 error LogTemp' in out and "error   LogCourierRun: 3 line(s), 1 distinct" in out
             and 'error   LogTemp: 2 line(s), 2 distinct' in out
             and 'UNREAL_DEV_FAIL' in out, out)
        code, out = run([str(tmp / 'cascade.log'), '--ignore-category', 'LogTemp', '--ignore-category', 'LogCourierRun'])
        case('ignored categories leave only the FAIL sentinel', code == 2 and 'errors=0' in out
             and 'printed UNREAL_DEV_FAIL' in out, out)
        code, out = run([str(tmp / 'fatal.log')])
        case('fatal block keeps its call stack lines and stops at the blank line',
             code == 2 and 'first: line 3 fatal LogCourierRun' in out and 'stop 1: Depot' in out
             and 'stop 2: Ledge' in out and '| LogTemp: Display: shutting down' not in out, out)
        code, out = run([str(tmp / 'tests.log')])
        case('automation exit code 1 fails and the failed test is named',
             code == 2 and 'test: line 2 Fail CourierRun.Route.Vault' in out and 'tests_exit=1' in out, out)
        code, out = run([str(tmp / 'nosentinel.log'), '--require-sentinel'])
        case('no sentinel with --require-sentinel is UNVERIFIED', code == 3 and 'UNVERIFIED' in out, out)
        code, out = run([str(tmp / 'nosentinel.log')])
        case('no sentinel without --require-sentinel passes', code == 0, out)
        code, out = run([str(tmp / 'nosentinel.log'), '--pattern', 'listing /Game'])
        case('--pattern turns a line into an error', code == 2 and 'MARKER' in out, out)
        code, out = run(['-'], stdin=CASCADE)
        case('standard input is read', code == 2 and '<stdin>' in out, out)
        utf16 = tmp / 'utf16.log'
        utf16.write_bytes(CASCADE.encode('utf-16'))
        code, out = run([str(utf16)])
        case('a UTF-16 log is read', code == 2 and 'first: line 2 error LogTemp' in out, out)
        proj = tmp / 'CourierRun'
        (proj / 'Saved' / 'Logs').mkdir(parents=True)
        (proj / 'Saved' / 'Logs' / 'older.log').write_text(FATAL, encoding='utf-8')
        os.utime(proj / 'Saved' / 'Logs' / 'older.log', (time.time() - 7200, time.time() - 7200))
        (proj / 'Saved' / 'Logs' / 'CourierRun.log').write_text(CLEAN, encoding='utf-8')
        code, out = run(['--project', str(proj)])
        case('--project reads the newest log', code == 0 and 'CourierRun.log' in out, out)
        crash = proj / 'Saved' / 'Crashes' / 'crash-0001'
        crash.mkdir(parents=True)
        (crash / CRASH_CONTEXT).write_text('<xml/>', encoding='utf-8')
        code, out = run(['--project', str(proj)])
        case('a crash folder from around the run fails', code == 2 and 'CRASH:' in out, out)
        old = time.time() - 86400
        os.utime(crash, (old, old))
        code, out = run(['--project', str(proj)])
        case('an old crash folder is listed, not failed', code == 0 and 'crash-folder:' in out, out)
        summary = tmp / 'summary.json'
        code, out = run([str(tmp / 'cascade.log'), '--json', str(summary)])
        data = json.loads(summary.read_text(encoding='utf-8')) if summary.is_file() else {}
        case('--json writes the summary', data.get('verdict') == 'FAIL' and data.get('blocks') == 2, out)
        (tmp / 'empty.log').write_text('', encoding='utf-8')
        code, out = run([str(tmp / 'empty.log')])
        case('an empty log is UNVERIFIED', code == 3, out)
        code, out = run([str(tmp / 'missing.log')])
        case('a missing log is UNVERIFIED', code == 3, out)
        code, out = run(['--project', str(tmp / 'nowhere')])
        case('a project with no logs is UNVERIFIED', code == 3, out)
        code, out = run(['--no-such-flag'])
        case('a bad flag is a usage error (exit 1)', code == 1, out)
        code, out = run([])
        case('no input is a usage error (exit 1)', code == 1, out)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print(f'{TOOL} selftest: {"PASS" if not fails else "FAIL"} {total - len(fails)}/{total}')
    return 0 if not fails else 1


if __name__ == '__main__':
    sys.exit(main())
