#!/usr/bin/env python3
"""ini_resolve.py — lint Unreal config files, and trace one key through the config hierarchy.

  ini_resolve.py lint CourierRun                         # Config/ and Platforms/*/Config/ of a project
  ini_resolve.py lint CourierRun/Config/DefaultEngine.ini --strict
  ini_resolve.py resolve CourierRun --category Game --section /Script/CourierRun.CourierRunGameMode --key RouteStops
  ini_resolve.py resolve CourierRun --category Engine --section ConsoleVariables --key CourierRun.ShowRoute \\
      --platform Windows --engine "$UE_ROOT" --expect 1
  ini_resolve.py resolve CourierRun ... --cmdline='-ini:Game:[/Script/CourierRun.CourierRunGameMode]:RouteStops=Depot'
  ini_resolve.py --selftest

lint reads each file the way the configuration page describes it: every KEY=VALUE belongs to a
[SECTION]; `;` starts a comment; `!`, `+`, `-` and `.` in front of a key clear, add if absent,
remove, and add a duplicate to an array; a class section is [/Script/<Module>.<Class>] with the
class name written without its U or A prefix; a struct value is (A=1,B=2).
  FAIL  a key before any section, a line that is none of those forms, an operator with no key, a
        [Script/...] header or a /Script/ header with no class, a known section written with its class prefix or
        one or two letters off, unbalanced parentheses or quotes in a value, a Default<Category>.ini
        whose category is one or two letters off a known one
  WARN  a plain key repeated in one section of one file (the page documents arrays through the
        operators, not repeats), a `#` line, a section header repeated in one file, a class section
        that keeps a U or A prefix, a header that differs only in case from a known section,
        an unknown category name. --strict makes warnings fail.

resolve walks the documented load order (later wins): the engine's Base, Base<Category> and
platform files with --engine, the project's Default<Category>.ini, the platform files with
--platform, the two user folders with --local-app-data and --my-documents, the project's
User<Category>.ini, then a -ini: override with --cmdline (single values only: the page says
command-line overrides do not work with arrays). A plain KEY=VALUE in a later file replaces what
came before; a repeat inside one file is kept and flagged. `-` removes every exact match.

Exit codes: 0 pass (lint: no FAIL; resolve: the key is set, and equals --expect if given),
2 a failing verdict (lint FAIL, or the key is set nowhere read, or differs from --expect),
3 nothing could be checked (no ini file found), 1 usage. Standard library only.
"""
import argparse
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile

TOOL = 'ini_resolve'

# Sections named on the configuration, console-variable, crash-reporting, packaging and editor MCP
# pages of the engine documentation, and one derived from a config class the API reference names
# (UInputSettings, module Engine, Config=Input). A header near one of these is a likely typo.
KNOWN_SECTIONS = (
    '/Script/Engine.Engine', 'TextureStreaming', 'ConsoleVariables', 'SystemSettings',
    'SystemSettingsEditor', 'Startup', '/Script/Engine.RendererSettings', '/Script/Engine.StreamingSettings',
    '/Script/Engine.GarbageCollectionSettings', '/Script/Engine.NetworkSettings',
    '/Script/UnrealEd.CookerSettings', '/Script/UnrealEd.ProjectPackagingSettings', 'CrashReportClient',
    '/Script/ModelContextProtocolEngine.ModelContextProtocolSettings', 'HTTPServer.Listeners',
    '/Script/Engine.InputSettings',
)
KNOWN_CATEGORIES = (
    'Engine', 'Game', 'Input', 'DeviceProfiles', 'GameUserSettings', 'Scalability', 'RuntimeOptions',
    'InstallBundle', 'Hardware', 'GameplayTags', 'Editor', 'EditorPerProjectUserSettings', 'EditorSettings',
    'EditorKeyBindings', 'EditorLayout', 'Compat', 'Lightmass',
)
OPS = '!+-.'


class UsageParser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        self.exit(1, f'{self.prog}: error: {message}\n')


def distance(a, b):
    """Levenshtein distance, small strings."""
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def read_text(path):
    raw = pathlib.Path(path).read_bytes()
    if raw.startswith((b'\xff\xfe', b'\xfe\xff')):
        return raw.decode('utf-16', 'replace')
    return raw.decode('utf-8', 'replace').lstrip('﻿')


def parse(text):
    """[(line number, kind, data)]: kind 'section' (name), 'entry' (op, key, value), 'comment',
    'hash', 'blank', 'bad' (reason)."""
    out = []
    for no, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line:
            out.append((no, 'blank', None))
        elif line.startswith(';'):
            out.append((no, 'comment', None))
        elif line.startswith('#'):
            out.append((no, 'hash', line))
        elif line.startswith('['):
            m = re.fullmatch(r'\[([^\[\]]*)\]', line)
            out.append((no, 'section', m.group(1)) if m else (no, 'bad', f'a section header that is not [NAME]: {line[:80]}'))
        elif '=' not in line:
            out.append((no, 'bad', f'not KEY=VALUE, a [SECTION], a ; comment or blank: {line[:80]}'))
        else:
            key, value = line.split('=', 1)
            op = key[0] if key[0] in OPS else ''
            key = key[1:] if op else key
            out.append((no, 'entry', (op, key.strip(), value.strip())))
    return out


def balanced(value):
    depth, quotes = 0, 0
    for ch in value:
        if ch == '"':
            quotes += 1
        elif quotes % 2 == 0:
            depth += ch == '('
            depth -= ch == ')'
            if depth < 0:
                return False
    return depth == 0 and quotes % 2 == 0


def section_problems(name):
    """[(level, message)] for one section header."""
    if name.startswith('Script/'):
        return [('FAIL', f'[{name}] lacks the leading slash: write [/{name}]')]
    if name.startswith('/Script/') and '.' not in name[len('/Script/'):]:
        return [('FAIL', f'[{name}] names no class: write [/Script/<Module>.<Class>]')]
    if name in KNOWN_SECTIONS:
        return []
    out = []
    m = re.fullmatch(r'/Script/([\w]+)\.([UA])([A-Z]\w*)', name)
    if m:
        bare = f'/Script/{m.group(1)}.{m.group(3)}'
        if bare in KNOWN_SECTIONS:
            return [('FAIL', f'[{name}] keeps the class prefix {m.group(2)}: write [{bare}]')]
        out.append(('WARN', f'[{name}]: a class section names the class without its U or A prefix; '
                            f'check the class is not {m.group(2)}{m.group(3)}'))
    for known in KNOWN_SECTIONS:
        if name.lower() == known.lower():
            return out + [('WARN', f'[{name}] differs only in case from [{known}]')]
    near = [k for k in KNOWN_SECTIONS if 0 < distance(name.lower(), k.lower()) <= 2]
    if near:
        out.append(('FAIL', f'[{name}] is one or two letters off [{near[0]}]'))
    return out


def file_name_problems(path):
    m = re.fullmatch(r'(Default|Base|User)(\w+)\.ini', path.name)
    if not m or m.group(1) != 'Default':
        return []
    cat = m.group(2)
    if cat in KNOWN_CATEGORIES:
        return []
    near = [c for c in KNOWN_CATEGORIES if distance(cat.lower(), c.lower()) <= 2]
    if near:
        return [('FAIL', f'{path.name}: the category {cat!r} is one or two letters off {near[0]!r} '
                         f'(Default{near[0]}.ini)')]
    return [('WARN', f'{path.name}: {cat!r} is not a category the configuration page lists')]


def lint_file(path):
    """[(level, line, message)]."""
    problems = [(lv, 0, msg) for lv, msg in file_name_problems(path)]
    section, seen_sections, plain = None, {}, {}
    for no, kind, data in parse(read_text(path)):
        if kind == 'bad':
            problems.append(('FAIL', no, data))
        elif kind == 'hash':
            problems.append(('WARN', no, f'a # line; the documented comment marker is ;: {data[:60]}'))
        elif kind == 'section':
            section = data
            if data in seen_sections:
                problems.append(('WARN', no, f'[{data}] again (first at line {seen_sections[data]})'))
            else:
                seen_sections[data] = no
            problems += [(lv, no, msg) for lv, msg in section_problems(data)]
        elif kind == 'entry':
            op, key, value = data
            if section is None:
                problems.append(('FAIL', no, f'{op}{key}= is outside any [SECTION]'))
            if not key:
                problems.append(('FAIL', no, f'the operator {op or "="} has no key name'))
                continue
            if not balanced(value):
                problems.append(('FAIL', no, f'{key}: unbalanced parentheses or quotes in {value[:60]!r}'))
            if not op and section is not None:
                first = plain.setdefault((section, key), no)
                if first != no:
                    problems.append(('WARN', no, f'{key}= is set again in [{section}] (first at line {first}): '
                                                 'for an array use +Key= or .Key=; for a single value one of them is lost'))
    return problems


def ini_files(target):
    target = pathlib.Path(target)
    if target.is_file():
        return [target]
    if not target.is_dir():
        return []
    roots = [target / 'Config'] + sorted((target / 'Platforms').glob('*/Config')) if (target / 'Config').is_dir() \
        else [target]
    files = []
    for r in roots:
        files += sorted(p for p in r.rglob('*.ini') if p.is_file())
    return files


def cmd_lint(args):
    files = []
    for t in args.targets:
        files += ini_files(t)
    if not files:
        print(f'{TOOL}: UNVERIFIED no .ini file under {", ".join(args.targets)}')
        return 3
    fails = warns = 0
    for f in files:
        for level, no, msg in lint_file(f):
            print(f'{level} {f}:{no}: {msg}')
            fails += level == 'FAIL'
            warns += level == 'WARN'
    failing = fails or (args.strict and warns)
    print(f'{TOOL}: {"FAIL" if failing else "PASS"} lint {len(files)} file(s), {fails} FAIL, {warns} WARN'
          f'{" (--strict)" if args.strict and warns and not fails else ""}')
    return 2 if failing else 0


def hierarchy(args):
    """[(row, path)] in the documented load order for one category."""
    cat, plat, proj = args.category, args.platform, pathlib.Path(args.project)
    rows = []
    eng = None
    if args.engine:
        root = pathlib.Path(args.engine)
        eng = root / 'Engine' if (root / 'Engine').is_dir() else root
    if eng:
        rows += [(1, eng / 'Config' / 'Base.ini'), (2, eng / 'Config' / f'Base{cat}.ini')]
        if plat:
            rows += [(3, eng / 'Config' / plat / f'Base{plat}{cat}.ini'),
                     (4, eng / 'Platforms' / plat / 'Config' / f'Base{plat}{cat}.ini')]
    rows.append((5, proj / 'Config' / f'Default{cat}.ini'))
    if plat:
        if eng:
            rows += [(6, eng / 'Config' / plat / f'{plat}{cat}.ini'),
                     (7, eng / 'Platforms' / plat / 'Config' / f'{plat}{cat}.ini')]
        rows += [(8, proj / 'Config' / plat / f'{plat}{cat}.ini'),
                 (9, proj / 'Platforms' / plat / 'Config' / f'{plat}{cat}.ini')]
    if args.local_app_data:
        rows.append((10, pathlib.Path(args.local_app_data) / 'Unreal Engine' / 'Engine' / 'Config' / f'User{cat}.ini'))
    if args.my_documents:
        rows.append((11, pathlib.Path(args.my_documents) / 'Unreal Engine' / 'Engine' / 'Config' / f'User{cat}.ini'))
    rows.append((12, proj / 'Config' / f'User{cat}.ini'))
    return rows


def apply(values, op, value):
    """The new list and a note."""
    if op == '!':
        return [], 'cleared'
    if op == '+':
        return (values, 'already present, unchanged') if value in values else (values + [value], 'added')
    if op == '.':
        return values + [value], 'added (duplicate allowed)'
    if op == '-':
        n = values.count(value)
        kept = [v for v in values if v != value]
        return kept, (f'removed {n} cop{"y" if n == 1 else "ies"}' if n else 'not present, unchanged')
    return [value], 'set'


def parse_cmdline(text, category):
    """{(section, key): value} from a -ini:<CATEGORY>:[SECTION]:KEY=VALUE,... override."""
    m = re.match(r'-ini:(\w+):(.*)$', text.strip())
    if not m:
        raise ValueError('expected -ini:<CATEGORY>:[SECTION]:KEY=VALUE[,[SECTION]:KEY=VALUE...]')
    if m.group(1) != category:
        return {}
    out = {}
    for part in re.finditer(r'\[([^\]]+)\]:([^=,]+)=([^,]*)', m.group(2)):
        out[(part.group(1), part.group(2).strip())] = part.group(3).strip()
    if not out:
        raise ValueError('no [SECTION]:KEY=VALUE in the override')
    return out


def cmd_resolve(args):
    if not pathlib.Path(args.project).is_dir():
        print(f'{TOOL}: UNVERIFIED no project folder at {args.project}')
        return 3
    values, touched, read, array_ops, case_hits = None, 0, 0, False, set()
    for row, path in hierarchy(args):
        if not path.is_file():
            print(f'file: {row:>2} {path} (absent)')
            continue
        read += 1
        print(f'file: {row:>2} {path}')
        section, plain_seen, hit = None, False, False
        for no, kind, data in parse(read_text(path)):
            if kind == 'section':
                section = data
                if data != args.section and data.lower() == args.section.lower():
                    case_hits.add(f'{path}:{no} [{data}]')
                continue
            if kind != 'entry' or section != args.section:
                continue
            op, key, value = data
            if key != args.key:
                continue
            hit = True
            current = values or []
            if not op and plain_seen:
                new, note = current + [value], 'set again in this file: kept beside the first (not documented)'
            else:
                new, note = apply(current, op, value)
            plain_seen |= not op
            array_ops |= bool(op)
            values = new
            print(f'  line {no:>4} {op}{key}={value}  -> {values} ({note})')
        touched += hit
    if args.cmdline:
        try:
            override = parse_cmdline(args.cmdline, args.category).get((args.section, args.key))
        except ValueError as e:
            print(f'{TOOL}: refused: --cmdline: {e}', file=sys.stderr)
            return 1
        if override is not None:
            note = 'set by -ini:'
            if array_ops:
                note += '; the key is an array in the files, and the page says command-line overrides do not work with arrays'
            values = [override]
            touched += 1
            print(f'cmdline: {args.key}={override}  -> {values} ({note})')
    for hit in sorted(case_hits):
        print(f'WARN {hit} differs only in case from [{args.section}]')
    where = f'[{args.section}] {args.key}'
    if read == 0 and not args.cmdline:
        print(f'{TOOL}: UNVERIFIED {where}: none of the {len(hierarchy(args))} files in the load order exists')
        return 3
    if values is None:
        print(f'{TOOL}: FAIL {where} is set in none of the {read} file(s) read')
        return 2
    shown = values[0] if len(values) == 1 else values
    print(f'value: {shown}')
    if args.expect is not None:
        if len(values) != 1 or values[0] != args.expect:
            print(f'{TOOL}: FAIL {where} = {shown}, expected {args.expect!r}')
            return 2
    print(f'{TOOL}: PASS {where} = {shown} ({len(values)} value(s), set in {touched} of {read} file(s) read)')
    return 0


def main(argv=None):
    p = UsageParser(prog=TOOL, description='Lint Unreal ini files; trace one key through the hierarchy.')
    p.add_argument('--selftest', action='store_true', help='run the built-in fixtures')
    sub = p.add_subparsers(dest='cmd', parser_class=UsageParser)
    lint = sub.add_parser('lint', help='lint ini files or a project')
    lint.add_argument('targets', nargs='+', help='.ini files, a Config folder, or a project folder')
    lint.add_argument('--strict', action='store_true', help='warnings fail too')
    res = sub.add_parser('resolve', help='the value of one key through the load order')
    res.add_argument('project', help='the project folder (holds Config/)')
    res.add_argument('--category', required=True, help='Engine, Game, Input, ... (the file category)')
    res.add_argument('--section', required=True, help='the section name without brackets')
    res.add_argument('--key', required=True, help='the key, without an operator')
    res.add_argument('--platform', help='the platform folder name the project uses under Config/')
    res.add_argument('--engine', help='the engine root, for the Base and engine platform files')
    res.add_argument('--local-app-data', help='the <LOCAL_APP_DATA> folder of the user files')
    res.add_argument('--my-documents', help='the <MY_DOCUMENTS> folder of the user files')
    res.add_argument('--cmdline', help='a -ini:<CATEGORY>:[SECTION]:KEY=VALUE override, applied last; write --cmdline=-ini:...')
    res.add_argument('--expect', help='the single value a pass needs')
    if argv is None:
        argv = sys.argv[1:]
    if argv[:1] == ['selftest']:
        argv = ['--selftest'] + argv[1:]
    args = p.parse_args(argv)
    if args.selftest:
        return selftest()
    if args.cmd == 'lint':
        return cmd_lint(args)
    if args.cmd == 'resolve':
        return cmd_resolve(args)
    p.error('give a command: lint or resolve')


# ------------------------------------------------------------------------------------ selftest

GOOD_ENGINE = """\
; CourierRun engine settings
[ConsoleVariables]
CourierRun.ShowRoute=1

[SystemSettings]
r.RefractionQuality=2
"""
BAD_ENGINE = """\
Orphan=1
[Script/Engine.RendererSettings]
[/Script/Engine.URendererSettings]
[/Script/Engine.RenderSettings]
[/Script/CourierRun.ACourierRunGameMode]
# not a comment marker here
[/Script/CourierRun.CourierRunGameMode]
RouteStops=Depot
RouteStops=Ledge
+=Roof
Spawn=(Stop="Depot",Height=2
this line has no equals sign
[consolevariables]
"""
DEFAULT_GAME = """\
[/Script/CourierRun.CourierRunGameMode]
RouteStops=Old
ParcelLimit=3
"""
PLATFORM_GAME = """\
[/Script/CourierRun.CourierRunGameMode]
!RouteStops=ClearArray
+RouteStops=Depot
+RouteStops=Ledge
+RouteStops=Roof
+RouteStops=Depot
.RouteStops=Depot
-RouteStops=Roof
"""
USER_GAME = """\
[/Script/CourierRun.CourierRunGameMode]
ParcelLimit=5
"""
BASE_GAME = """\
[/Script/CourierRun.CourierRunGameMode]
ParcelLimit=1
"""


def selftest():
    tmp = pathlib.Path(tempfile.mkdtemp(prefix='ini-resolve-selftest-'))
    me = [sys.executable, str(pathlib.Path(__file__).resolve())]
    fails, total = [], 0

    def run(args):
        r = subprocess.run(me + args, capture_output=True, text=True, timeout=60)
        return r.returncode, r.stdout + r.stderr

    def case(name, ok, out):
        nonlocal total
        total += 1
        print(f'{"ok  " if ok else "FAIL"} {name}')
        if not ok:
            fails.append(name)
            print('     ' + out.strip().replace('\n', '\n     '))

    try:
        proj = tmp / 'CourierRun'
        (proj / 'Config' / 'Windows').mkdir(parents=True)
        (proj / 'Config' / 'DefaultEngine.ini').write_text(GOOD_ENGINE, encoding='utf-8')
        (proj / 'Config' / 'DefaultGame.ini').write_text(DEFAULT_GAME, encoding='utf-8')
        (proj / 'Config' / 'Windows' / 'WindowsGame.ini').write_text(PLATFORM_GAME, encoding='utf-8')
        (proj / 'Config' / 'UserGame.ini').write_text(USER_GAME, encoding='utf-8')
        eng = tmp / 'UE' / 'Engine' / 'Config'
        eng.mkdir(parents=True)
        (eng / 'BaseGame.ini').write_text(BASE_GAME, encoding='utf-8')
        code, out = run(['lint', str(proj)])
        case('a clean project lints PASS', code == 0 and 'lint 4 file(s), 0 FAIL' in out, out)
        bad = tmp / 'bad' / 'DefaultEngine.ini'
        bad.parent.mkdir()
        bad.write_text(BAD_ENGINE, encoding='utf-8')
        code, out = run(['lint', str(bad)])
        want = ['FAIL', ':1: Orphan= is outside any [SECTION]', ':2: [Script/Engine.RendererSettings] lacks the leading slash',
                ':3: [/Script/Engine.URendererSettings] keeps the class prefix U',
                ':4: [/Script/Engine.RenderSettings] is one or two letters off [/Script/Engine.RendererSettings]',
                'WARN', ':5: [/Script/CourierRun.ACourierRunGameMode]: a class section', ':6: a # line',
                ':9: RouteStops= is set again', ':10: the operator + has no key name', ':11: Spawn: unbalanced',
                ':12: not KEY=VALUE', ':13: [consolevariables] differs only in case']
        missing = [w for w in want if w not in out]
        case('the faulty file shows each documented mistake', code == 2 and not missing, out + '\nmissing: ' + str(missing))
        warn_only = tmp / 'warn' / 'DefaultGame.ini'
        warn_only.parent.mkdir()
        warn_only.write_text('[/Script/CourierRun.CourierRunGameMode]\nRouteStops=A\nRouteStops=B\n', encoding='utf-8')
        code, out = run(['lint', str(warn_only)])
        case('a warning alone passes', code == 0 and '1 WARN' in out, out)
        code, out = run(['lint', str(warn_only), '--strict'])
        case('--strict fails on a warning', code == 2, out)
        typo = tmp / 'typo' / 'DefaultEngnie.ini'
        typo.parent.mkdir()
        typo.write_text('[ConsoleVariables]\nCourierRun.ShowRoute=1\n', encoding='utf-8')
        code, out = run(['lint', str(typo)])
        case('a Default<Category> typo fails', code == 2 and "off 'Engine'" in out, out)
        game = ['resolve', str(proj), '--category', 'Game', '--section', '/Script/CourierRun.CourierRunGameMode']
        code, out = run(game + ['--key', 'RouteStops', '--platform', 'Windows'])
        case('array operators through the load order give [Depot, Ledge, Depot]',
             code == 0 and "value: ['Depot', 'Ledge', 'Depot']" in out and 'already present, unchanged' in out
             and 'removed 1 copy' in out, out)
        code, out = run(game + ['--key', 'RouteStops'])
        case('without --platform the platform file is not read', code == 0 and 'value: Old' in out, out)
        code, out = run(game + ['--key', 'ParcelLimit', '--engine', str(tmp / 'UE'), '--expect', '5'])
        case('the user file wins over Default and Base', code == 0 and 'value: 5' in out and 'BaseGame.ini' in out, out)
        code, out = run(game + ['--key', 'ParcelLimit', '--expect', '3'])
        case('--expect mismatch fails', code == 2 and "expected '3'" in out, out)
        code, out = run(game + ['--key', 'ParcelLimit', 
                                '--cmdline=-ini:Game:[/Script/CourierRun.CourierRunGameMode]:ParcelLimit=9', '--expect', '9'])
        case('a -ini: override is applied last', code == 0 and 'set by -ini:' in out, out)
        code, out = run(game + ['--key', 'RouteStops', '--platform', 'Windows', 
                                '--cmdline=-ini:Game:[/Script/CourierRun.CourierRunGameMode]:RouteStops=Roof'])
        case('a -ini: override of an array says it does not work with arrays', code == 0
             and 'do not work with arrays' in out, out)
        code, out = run(game + ['--key', 'NoSuchKey'])
        case('a key set nowhere fails', code == 2 and 'set in none' in out, out)
        code, out = run(['resolve', str(tmp / 'empty'), '--category', 'Game', '--section', 'X', '--key', 'Y'])
        case('a missing project is UNVERIFIED', code == 3, out)
        (tmp / 'empty').mkdir()
        code, out = run(['resolve', str(tmp / 'empty'), '--category', 'Game', '--section', 'X', '--key', 'Y'])
        case('a project with no config files is UNVERIFIED', code == 3, out)
        code, out = run(['lint', str(tmp / 'nowhere')])
        case('lint with no ini file is UNVERIFIED', code == 3, out)
        code, out = run(game + ['--key', 'ParcelLimit', '--cmdline', 'garbage'])
        case('a malformed -ini: override is refused (exit 1)', code == 1, out)
        code, out = run(['--no-such-flag'])
        case('a bad flag is a usage error (exit 1)', code == 1, out)
        code, out = run(['resolve', str(proj)])
        case('resolve without --category is a usage error (exit 1)', code == 1, out)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print(f'{TOOL} selftest: {"PASS" if not fails else "FAIL"} {total - len(fails)}/{total}')
    return 0 if not fails else 1


if __name__ == '__main__':
    sys.exit(main())
