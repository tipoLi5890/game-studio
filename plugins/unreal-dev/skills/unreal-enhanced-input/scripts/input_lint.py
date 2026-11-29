#!/usr/bin/env python3
"""input_lint.py — the Enhanced Input set-up mistakes that can be found without the engine.

Reads a project's C++ (.h, .cpp), its Build.cs files, the .uproject and Config/DefaultInput.ini,
and reports:

  FAIL module-missing        a file includes an Enhanced Input header and its module's Build.cs
                             does not list "EnhancedInput"
  FAIL plugin-disabled       the .uproject lists the EnhancedInput plugin with "Enabled": false
  FAIL no-context            actions are bound (BindAction with an ETriggerEvent) but no C++ calls
                             AddMappingContext; pass --context-in-blueprint when a Blueprint adds it
  FAIL context-in-ctor       AddMappingContext inside a constructor (no local player exists there)
  FAIL context-server-only   AddMappingContext inside PossessedBy (runs on the server only)
  FAIL input-component-class DefaultInputComponentClass in DefaultInput.ini names a class that is
                             not UEnhancedInputComponent or a scanned subclass of it, while the code
                             casts to UEnhancedInputComponent
  WARN public-header         a header under Public/ includes an Enhanced Input header while the
                             module lists EnhancedInput only as a private dependency
  WARN legacy-binding        BindAxis, or BindAction with a name literal: the legacy input system
  NOTE counts                bound actions, context adds, files read

It cannot see Blueprint graphs or the contents of .uasset files; a clean run means the C++ side is
consistent, not that every key reaches an action.

  input_lint.py /path/to/CourierRun
  input_lint.py /path/to/CourierRun --context-in-blueprint
  input_lint.py /path/to/CourierRun --strict        # warnings fail too
  input_lint.py --selftest

The last line is `input_lint: PASS|FAIL|UNVERIFIED ...`.
Exit codes: 0 pass; 2 a finding failed the check; 3 nothing could be checked (no C++ file under
PATH, or PATH missing); 1 usage error or a failed selftest.
"""
import argparse
import json
import pathlib
import re
import subprocess
import sys
import tempfile

QUOTE_CHARS = chr(34) + chr(39)  # the quote characters, spelt so no literal here is unpaired
BACKSLASH = chr(92)
SKIP_DIRS = {'Intermediate', 'Binaries', 'Saved', 'DerivedDataCache', '.git', '.vs'}
EI_HEADERS = {
    'EnhancedInputComponent.h', 'EnhancedInputSubsystems.h', 'EnhancedInputSubsystemInterface.h',
    'InputAction.h', 'InputActionValue.h', 'InputMappingContext.h', 'InputTriggers.h',
    'InputModifiers.h', 'EnhancedPlayerInput.h',
}
INCLUDE = re.compile(r'^\s*#\s*include\s*[<\x22]([^\x22>]+)[\x22>]', re.M)
DEP_LIST = re.compile(r'\b(Public|Private)DependencyModuleNames\s*\.\s*(AddRange|Add)\s*\(')
QUOTED = re.compile(r'\x22([^\x22\\]*)\x22')
DEF_HEAD = re.compile(r'\b([A-Za-z_]\w*)::(~?[A-Za-z_]\w*)\s*\(')
CLASS_HEAD = re.compile(r'\bclass\s+(?:[A-Z0-9_]+_API\s+)?([A-Za-z_]\w*)\s*(?:final\s*)?:\s*public\s+([A-Za-z_]\w*)')


class UsageParser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        self.exit(1, f'{self.prog}: error: {message}\n')


def strip_comments(text: str) -> str:
    """Blank // and /* */ comments, keep strings and line numbers."""
    out, i, n = [], 0, len(text)
    while i < n:
        c = text[i]
        if c in QUOTE_CHARS:
            j = i + 1
            while j < n and text[j] != c:
                j += 2 if text[j] == BACKSLASH else 1
            out.append(text[i:j + 1])
            i = j + 1
        elif text.startswith('//', i):
            j = text.find('\n', i)
            j = n if j < 0 else j
            out.append(' ' * (j - i))
            i = j
        elif text.startswith('/*', i):
            j = text.find('*/', i + 2)
            j = n if j < 0 else j + 2
            out.append(re.sub(r'[^\n]', ' ', text[i:j]))
            i = j
        else:
            out.append(c)
            i += 1
    return ''.join(out)


def blank_strings(text: str) -> str:
    q = chr(34)
    return re.sub(q + r'(?:[^\x22\\\n]|\\.)*' + q, lambda m: q + ' ' * (len(m.group(0)) - 2) + q, text)


def match(text: str, i: int, open_c: str, close_c: str) -> int:
    depth = 0
    for j in range(i, len(text)):
        if text[j] == open_c:
            depth += 1
        elif text[j] == close_c:
            depth -= 1
            if depth == 0:
                return j
    return -1


def function_defs(code: str):
    """(class, name, body_start, body_end) for every out-of-class definition Class::Name(...) {...}."""
    for m in DEF_HEAD.finditer(code):
        close = match(code, m.end() - 1, '(', ')')
        if close < 0:
            continue
        k = close + 1
        while k < len(code) and code[k] not in '{;=)':
            if code[k] == '(':  # the initialiser list of a constructor: Super(...), Member(...)
                inner = match(code, k, '(', ')')
                if inner < 0:
                    break
                k = inner
            k += 1
        if k < len(code) and code[k] == '{':
            end = match(code, k, '{', '}')
            if end > 0:
                yield m.group(1), m.group(2), k, end


def line_of(text: str, i: int) -> int:
    return text.count('\n', 0, i) + 1


def module_of(path: pathlib.Path, root: pathlib.Path):
    for d in [path.parent, *path.parents]:
        hits = sorted(d.glob('*.Build.cs'))
        if hits:
            return hits[0]
        if d == root:
            break
    return None


def build_deps(text: str) -> dict:
    deps = {'Public': set(), 'Private': set()}
    code = strip_comments(text)
    for m in DEP_LIST.finditer(code):
        close = match(code, m.end() - 1, '(', ')')
        deps[m.group(1)] |= set(QUOTED.findall(code[m.end():close]))
    return deps


def collect(root: pathlib.Path) -> list:
    files = []
    for p in sorted(root.rglob('*')):
        if p.is_file() and not (SKIP_DIRS & set(p.relative_to(root).parts)):
            if p.suffix in ('.h', '.cpp') and not p.name.endswith('.generated.h'):
                files.append(p)
    return files


def lint(root: pathlib.Path, context_in_blueprint: bool) -> tuple:
    findings = []

    def add(level, code, where, msg):
        findings.append((level, code, where, msg))

    sources = collect(root)
    if not sources:
        return findings, None
    texts = {}
    for p in sources:
        try:
            texts[p] = strip_comments(p.read_text(encoding='utf-8', errors='replace'))
        except OSError as e:
            add('FAIL', 'unreadable', str(p), str(e))
    rel = lambda p: p.relative_to(root).as_posix()

    # classes declared in the scanned headers, for the subclass test
    bases = {}
    for p, code in texts.items():
        for m in CLASS_HEAD.finditer(code):
            bases[m.group(1)] = m.group(2)

    # modules and includes
    dep_cache = {}
    for p, code in texts.items():
        ei = [(h, line_of(code, m.start())) for m in INCLUDE.finditer(code)
              for h in [m.group(1).split('/')[-1]] if h in EI_HEADERS]
        if not ei:
            continue
        build = module_of(p, root)
        if build is None:
            add('WARN', 'no-module', rel(p), 'includes Enhanced Input headers but no Build.cs was found above it')
            continue
        if build not in dep_cache:
            dep_cache[build] = build_deps(build.read_text(encoding='utf-8', errors='replace'))
        deps = dep_cache[build]
        header, line = ei[0]
        if 'EnhancedInput' not in deps['Public'] | deps['Private']:
            add('FAIL', 'module-missing', f'{rel(p)}:{line}',
                f'includes "{header}" but {rel(build)} does not list "EnhancedInput"')
        elif p.suffix == '.h' and 'Public' in p.parts and 'EnhancedInput' not in deps['Public']:
            add('WARN', 'public-header', f'{rel(p)}:{line}',
                f'a public header includes "{header}"; {rel(build)} lists EnhancedInput only as private')

    # bindings, contexts, casts
    binds = adds = 0
    casts = []
    for p, raw in texts.items():
        code = blank_strings(raw)
        for m in re.finditer(r'\bBindAction\s*\(', code):
            close = match(code, m.end() - 1, '(', ')')
            args = code[m.end():close]
            if 'ETriggerEvent' in args:
                binds += 1
            elif raw[m.end():close].lstrip().startswith(('"', 'TEXT(', 'FName(')):
                add('WARN', 'legacy-binding', f'{rel(p)}:{line_of(code, m.start())}',
                    'BindAction with a name: binds a project-settings Action mapping, not a UInputAction')
        for m in re.finditer(r'\bBindAxis\s*\(', code):
            add('WARN', 'legacy-binding', f'{rel(p)}:{line_of(code, m.start())}',
                'BindAxis binds a project-settings Axis mapping, not a UInputAction')
        for m in re.finditer(r'\bCast\s*<\s*UEnhancedInputComponent\s*>', code):
            casts.append(f'{rel(p)}:{line_of(code, m.start())}')
        for cls, name, start, end in function_defs(code):
            body = code[start:end]
            for m in re.finditer(r'\bAddMappingContext\s*\(', body):
                where = f'{rel(p)}:{line_of(code, start + m.start())}'
                if cls == name:
                    add('FAIL', 'context-in-ctor', where,
                        f'{cls}::{name} is a constructor: it builds defaults, no local player exists yet')
                elif name == 'PossessedBy':
                    add('FAIL', 'context-server-only', where,
                        f'{cls}::PossessedBy runs on the server only: a remote client never gets the context')
        adds += len(re.findall(r'\bAddMappingContext\s*\(', code))

    if binds and not adds:
        if context_in_blueprint:
            add('NOTE', 'no-context', '-', f'{binds} bound actions, no AddMappingContext in C++ (a Blueprint adds it, as declared)')
        else:
            add('FAIL', 'no-context', '-',
                f'{binds} bound actions but no AddMappingContext anywhere in C++: no key reaches them '
                '(pass --context-in-blueprint if a Blueprint adds the context)')

    # the descriptor
    for up in sorted(root.glob('*.uproject')):
        try:
            desc = json.loads(up.read_text(encoding='utf-8'))
        except (OSError, ValueError) as e:
            add('WARN', 'uproject', rel(up), f'not readable as JSON: {e}')
            continue
        for plug in desc.get('Plugins', []) or []:
            if isinstance(plug, dict) and plug.get('Name') == 'EnhancedInput' and plug.get('Enabled') is False:
                add('FAIL', 'plugin-disabled', rel(up), 'the EnhancedInput plugin is listed with "Enabled": false')

    # the default input component class
    ini = root / 'Config' / 'DefaultInput.ini'
    if ini.is_file() and casts:
        for no, line in enumerate(ini.read_text(encoding='utf-8', errors='replace').splitlines(), 1):
            m = re.match(r'\s*DefaultInputComponentClass\s*=\s*(\S+)', line)
            if not m:
                continue
            value = m.group(1).strip('"')
            short = 'U' + value.rsplit('.', 1)[-1]
            chain, seen = short, set()
            while chain in bases and chain not in seen and chain != 'UEnhancedInputComponent':
                seen.add(chain)
                chain = bases[chain]
            if chain != 'UEnhancedInputComponent':
                add('FAIL', 'input-component-class', f'{rel(ini)}:{no}',
                    f'DefaultInputComponentClass is {value}, so Cast<UEnhancedInputComponent> at {casts[0]} returns null')

    add('NOTE', 'counts', '-', f'{len(texts)} C++ files, {binds} bound actions, {adds} AddMappingContext calls')
    return findings, len(texts)


def run(path: str, context_in_blueprint: bool, strict: bool) -> int:
    root = pathlib.Path(path)
    if not root.is_dir():
        print(f'input_lint: UNVERIFIED {path} is not a directory')
        return 3
    findings, nfiles = lint(root.resolve(), context_in_blueprint)
    if nfiles is None:
        print(f'input_lint: UNVERIFIED no .h or .cpp file under {path}')
        return 3
    for level, code, where, msg in findings:
        print(f'{level} {code} {where}: {msg}')
    fails = sum(1 for f in findings if f[0] == 'FAIL')
    warns = sum(1 for f in findings if f[0] == 'WARN')
    bad = fails + (warns if strict else 0)
    verdict = 'FAIL' if bad else 'PASS'
    print(f'input_lint: {verdict} {nfiles} C++ files read, {fails} failures, {warns} warnings')
    return 2 if bad else 0


# ---------------------------------------------------------------- selftest

GOOD_BUILD = '''using UnrealBuildTool;
public class CourierRun : ModuleRules
{
	public CourierRun(ReadOnlyTargetRules Target) : base(Target)
	{
		PublicDependencyModuleNames.AddRange(new string[] { "Core", "CoreUObject", "Engine" });
		PrivateDependencyModuleNames.AddRange(new string[] { "EnhancedInput" });
	}
}
'''
CHAR_H = '''#pragma once
#include "GameFramework/Character.h"
#include "CourierCharacter.generated.h"
class UCourierInputConfig;
UCLASS()
class COURIERRUN_API ACourierCharacter : public ACharacter
{
	GENERATED_BODY()
public:
	virtual void SetupPlayerInputComponent(UInputComponent* PlayerInputComponent) override;
	virtual void NotifyControllerChanged() override;
};
'''
CHAR_CPP = '''#include "CourierCharacter.h"
#include "EnhancedInputComponent.h"
#include "EnhancedInputSubsystems.h"
// AddMappingContext in a comment does not count
void ACourierCharacter::NotifyControllerChanged()
{
	Super::NotifyControllerChanged();
	if (UEnhancedInputLocalPlayerSubsystem* S = Sub())
	{
		S->AddMappingContext(InputConfig->DefaultMappingContext, 0);
	}
}
void ACourierCharacter::SetupPlayerInputComponent(UInputComponent* PlayerInputComponent)
{
	UEnhancedInputComponent* Input = Cast<UEnhancedInputComponent>(PlayerInputComponent);
	Input->BindAction(InputConfig->MoveAction, ETriggerEvent::Triggered, this, &ACourierCharacter::HandleMove);
}
'''
CTOR_CPP = CHAR_CPP.replace('void ACourierCharacter::NotifyControllerChanged()',
                            'ACourierCharacter::ACourierCharacter()\n\t: Super()')
POSSESS_CPP = CHAR_CPP.replace('void ACourierCharacter::NotifyControllerChanged()',
                               'void ACourierCharacter::PossessedBy(AController* NewController)')
NOCTX_CPP = CHAR_CPP.replace('S->AddMappingContext(InputConfig->DefaultMappingContext, 0);', 'S->ClearAllMappings();')
LEGACY_CPP = CHAR_CPP.replace('Input->BindAction(', 'PlayerInputComponent->BindAxis("MoveForward", this, &ACourierCharacter::Fwd);\n\tInput->BindAction(')
UPROJECT = {'FileVersion': 3, 'Modules': [{'Name': 'CourierRun', 'Type': 'Runtime'}], 'Plugins': []}


def make_project(base: pathlib.Path, name: str, cpp: str = CHAR_CPP, build: str = GOOD_BUILD,
                 plugins=None, ini: str = None) -> pathlib.Path:
    root = base / name
    src = root / 'Source' / 'CourierRun'
    (src / 'Public').mkdir(parents=True)
    (src / 'Private').mkdir(parents=True)
    (src / 'CourierRun.Build.cs').write_text(build, encoding='utf-8')
    (src / 'Public' / 'CourierCharacter.h').write_text(CHAR_H, encoding='utf-8')
    (src / 'Private' / 'CourierCharacter.cpp').write_text(cpp, encoding='utf-8')
    desc = dict(UPROJECT, Plugins=plugins or [])
    (root / 'CourierRun.uproject').write_text(json.dumps(desc, indent=1), encoding='utf-8')
    if ini is not None:
        (root / 'Config').mkdir()
        (root / 'Config' / 'DefaultInput.ini').write_text(ini, encoding='utf-8')
    return root


def selftest() -> int:
    tmp = pathlib.Path(tempfile.mkdtemp(prefix='input-lint-'))
    good_ini = '[/Script/Engine.InputSettings]\nDefaultInputComponentClass=/Script/EnhancedInput.EnhancedInputComponent\n'
    bad_ini = '[/Script/Engine.InputSettings]\nDefaultInputComponentClass=/Script/Engine.InputComponent\n'
    (tmp / 'empty').mkdir()
    cases = [
        ('good project', [str(make_project(tmp, 'good', ini=good_ini))], 0, 'PASS'),
        ('module missing', [str(make_project(tmp, 'nomod', build=GOOD_BUILD.replace('"EnhancedInput"', '"InputCore"')))], 2, 'FAIL module-missing'),
        ('no context', [str(make_project(tmp, 'noctx', cpp=NOCTX_CPP))], 2, 'FAIL no-context'),
        ('context in Blueprint', [str(tmp / 'noctx'), '--context-in-blueprint'], 0, 'NOTE no-context'),
        ('context in constructor', [str(make_project(tmp, 'ctor', cpp=CTOR_CPP))], 2, 'FAIL context-in-ctor'),
        ('context in PossessedBy', [str(make_project(tmp, 'possess', cpp=POSSESS_CPP))], 2, 'FAIL context-server-only'),
        ('plugin disabled', [str(make_project(tmp, 'plug', plugins=[{'Name': 'EnhancedInput', 'Enabled': False}]))], 2, 'FAIL plugin-disabled'),
        ('legacy input component class', [str(make_project(tmp, 'ini', ini=bad_ini))], 2, 'FAIL input-component-class'),
        ('legacy binding warns', [str(make_project(tmp, 'legacy', cpp=LEGACY_CPP))], 0, 'WARN legacy-binding'),
        ('legacy binding, strict', [str(tmp / 'legacy'), '--strict'], 2, 'WARN legacy-binding'),
        ('public header, private dependency', None, 0, 'WARN public-header'),
        ('no C++ files', [str(tmp / 'empty')], 3, 'UNVERIFIED'),
        ('bad flag', ['--no-such-flag'], 1, ''),
    ]
    pub = make_project(tmp, 'pub')
    (pub / 'Source' / 'CourierRun' / 'Public' / 'CourierCharacter.h').write_text(
        CHAR_H.replace('#include "GameFramework/Character.h"', '#include "GameFramework/Character.h"\n#include "InputAction.h"'),
        encoding='utf-8')
    cases[10] = (cases[10][0], [str(pub)], 0, 'WARN public-header')
    results = []
    for label, argv, want, needle in cases:
        r = subprocess.run([sys.executable, '-B', __file__] + argv, capture_output=True, text=True, timeout=60)
        ok = r.returncode == want and needle in r.stdout + r.stderr
        results.append(ok)
        print(f'{"ok  " if ok else "FAIL"} {label}: exit {r.returncode} (want {want})')
        if not ok:
            print(r.stdout[-1500:] + r.stderr[-500:])
    passed = sum(results)
    verdict = 'PASS' if passed == len(results) else 'FAIL'
    print(f'input_lint selftest: {verdict} {passed}/{len(results)}')
    return 0 if verdict == 'PASS' else 1


def main() -> int:
    if len(sys.argv) > 1 and sys.argv[1] in ('selftest', '--selftest'):
        return selftest()
    ap = UsageParser(description=__doc__.split('\n')[0])
    ap.add_argument('path', help='the project folder (the one holding the .uproject)')
    ap.add_argument('--context-in-blueprint', action='store_true',
                    help='a Blueprint adds the mapping context: bound actions without a C++ add do not fail')
    ap.add_argument('--strict', action='store_true', help='warnings fail the check too')
    a = ap.parse_args()
    return run(a.path, a.context_in_blueprint, a.strict)


if __name__ == '__main__':
    sys.exit(main())
