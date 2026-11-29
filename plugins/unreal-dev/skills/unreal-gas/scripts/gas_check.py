#!/usr/bin/env python3
"""gas_check.py — the Gameplay Ability System set-up mistakes that can be found without the engine.

Reads a project's C++ (.h, .cpp), its Build.cs files and the .uproject, and reports:

  FAIL module-missing         a file includes an ability-system header and its module's Build.cs
                              does not list the module it comes from (GameplayAbilities,
                              GameplayTags or GameplayTasks)
  FAIL plugin-disabled        the .uproject lists GameplayAbilities with "Enabled": false
  FAIL attribute-not-property an FGameplayAttributeData member without UPROPERTY: the ability
                              system cannot find it
  FAIL attribute-unregistered a replicated attribute with no DOREPLIFETIME* line for it
  FAIL attribute-repnotify    the repnotify of an attribute is not a UFUNCTION, or its body does not
                              call GAMEPLAYATTRIBUTE_REPNOTIFY for that attribute
  FAIL interface-missing      a class lists IAbilitySystemInterface and declares no
                              GetAbilitySystemComponent
  WARN companion-modules      a module lists GameplayAbilities without GameplayTags or GameplayTasks
  WARN plugin-not-listed      ability-system headers are used and the .uproject has no enabled
                              GameplayAbilities entry (a plugin that depends on it also enables it)
  WARN repnotify-always       a replicated attribute registered without REPNOTIFY_Always
  WARN no-actor-info          a component is created and no C++ calls InitAbilityActorInfo
  WARN player-state-init      the component lives on a player state, and no OnRep_PlayerState
                              (client) or no PossessedBy (server) calls InitAbilityActorInfo
  WARN give-without-authority GiveAbility in a function with no authority check, outside PossessedBy
  WARN minimal-on-player      a player state's component is set to Minimal replication
  NOTE counts                 files, attribute sets, attributes, components

It cannot see Blueprint graphs, Default Starting Data or data tables; Blueprint set-up of the same
things is not seen. `PASS` with `0 attribute sets, 0 components` means nothing was judged.

  gas_check.py /path/to/CourierRun
  gas_check.py /path/to/CourierRun --strict        # warnings fail too
  gas_check.py --selftest

The last line is `gas_check: PASS|FAIL|UNVERIFIED ...`.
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
MODULE_OF_HEADER = {
    'AbilitySystemComponent.h': 'GameplayAbilities', 'AbilitySystemInterface.h': 'GameplayAbilities',
    'AttributeSet.h': 'GameplayAbilities', 'Abilities/GameplayAbility.h': 'GameplayAbilities',
    'GameplayAbilitySpec.h': 'GameplayAbilities', 'GameplayEffect.h': 'GameplayAbilities',
    'GameplayEffectExtension.h': 'GameplayAbilities', 'GameplayEffectTypes.h': 'GameplayAbilities',
    'GameplayTagContainer.h': 'GameplayTags', 'NativeGameplayTags.h': 'GameplayTags',
    'GameplayTasksComponent.h': 'GameplayTasks',
}
AUTHORITY = re.compile(r'\b(HasAuthority|GetLocalRole|GetOwnerRole|ROLE_Authority|IsNetMode|GetNetMode)\b')
INCLUDE = re.compile(r'^\s*#\s*include\s*[<\x22]([^\x22>]+)[\x22>]', re.M)
DEP_LIST = re.compile(r'\b(Public|Private)DependencyModuleNames\s*\.\s*(AddRange|Add)\s*\(')
QUOTED = re.compile(r'\x22([^\x22\\]*)\x22')
CLASS_HEAD = re.compile(r'\bclass\s+(?:[A-Z0-9_]+_API\s+)?([A-Za-z_]\w*)\s*(?:final\s*)?:([^{;]*)\{')
MACRO = re.compile(r'\b(UPROPERTY|UFUNCTION)\s*\(')
DEF_HEAD = re.compile(r'\b([A-Za-z_]\w*)::(~?[A-Za-z_]\w*)\s*\(')
DOREP = re.compile(r'\b(DOREPLIFETIME\w*)\s*\(\s*([A-Za-z_]\w*)\s*,\s*([A-Za-z_]\w*)([^;]*)')
ASC_CREATE = re.compile(r'\bCreateDefaultSubobject\s*<\s*(\w*AbilitySystemComponent)\s*>')


class UsageParser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        self.exit(1, f'{self.prog}: error: {message}\n')


# ---------------------------------------------------------------- C++ reading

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


def line_of(text: str, i: int) -> int:
    return text.count('\n', 0, i) + 1


def specifiers(inner: str) -> dict:
    out, depth, item = {}, 0, ''
    for ch in inner + ',':
        if ch == ',' and depth == 0:
            key, _, val = item.partition('=')
            if key.strip():
                out[key.strip().lower()] = val.strip()
            item = ''
            continue
        depth += ch == '('
        depth -= ch == ')'
        item += ch
    return out


def parse_classes(path: pathlib.Path, code: str) -> list:
    """Every class with a base list: name, bases, body, and its UPROPERTY / UFUNCTION members."""
    classes = []
    for head in CLASS_HEAD.finditer(code):
        bases = re.findall(r'(?:public|protected|private)\s+([A-Za-z_]\w*)', head.group(2))
        brace = head.end() - 1
        end = match(code, brace, '{', '}')
        if end < 0 or not bases:
            continue
        props, funcs = [], []
        for mm in MACRO.finditer(code, brace, end):
            pclose = match(code, mm.end() - 1, '(', ')')
            spec = specifiers(code[mm.end():pclose])
            stop = min([x for x in (code.find(';', pclose), code.find('{', pclose)) if x > 0] or [end])
            decl = code[pclose + 1:stop]
            line = line_of(code, mm.start())
            if mm.group(1) == 'UPROPERTY':
                names = re.findall(r'[A-Za-z_]\w*', re.split(r'[={]', decl)[0])
                if names:
                    props.append({'name': names[-1], 'spec': spec, 'line': line, 'decl': decl})
            else:
                fn = re.search(r'([A-Za-z_]\w*)\s*\(', decl)
                if fn:
                    funcs.append({'name': fn.group(1), 'spec': spec, 'line': line})
        body = code[brace:end]
        attrs = [(m.group(1), line_of(code, brace + m.start()))
                 for m in re.finditer(r'\bFGameplayAttributeData\s+([A-Za-z_]\w*)\s*[;={]', body)]
        classes.append({'name': head.group(1), 'bases': bases, 'path': path, 'body': body,
                        'line': line_of(code, head.start()), 'props': props, 'funcs': funcs, 'attrs': attrs})
    return classes


def function_defs(code: str):
    """(class, name, body_start, body_end) for every out-of-class definition Class::Name(...) {...}."""
    for m in DEF_HEAD.finditer(code):
        close = match(code, m.end() - 1, '(', ')')
        if close < 0:
            continue
        k = close + 1
        while k < len(code) and code[k] not in '{;=)':
            if code[k] == '(':  # the initialiser list of a constructor
                inner = match(code, k, '(', ')')
                if inner < 0:
                    break
                k = inner
            k += 1
        if k < len(code) and code[k] == '{':
            end = match(code, k, '{', '}')
            if end > 0:
                yield m.group(1), m.group(2), k, end


def module_of(path: pathlib.Path, root: pathlib.Path):
    for d in [path.parent, *path.parents]:
        hits = sorted(d.glob('*.Build.cs'))
        if hits:
            return hits[0]
        if d == root:
            break
    return None


def build_deps(text: str) -> set:
    deps, code = set(), strip_comments(text)
    for m in DEP_LIST.finditer(code):
        close = match(code, m.end() - 1, '(', ')')
        deps |= set(QUOTED.findall(code[m.end():close]))
    return deps


def collect(root: pathlib.Path) -> list:
    return [p for p in sorted(root.rglob('*'))
            if p.is_file() and p.suffix in ('.h', '.cpp') and not p.name.endswith('.generated.h')
            and not (SKIP_DIRS & set(p.relative_to(root).parts))]


# ---------------------------------------------------------------- the check

def check(root: pathlib.Path) -> tuple:
    findings = []
    add = lambda level, code, where, msg: findings.append((level, code, where, msg))
    files = collect(root)
    if not files:
        return findings, None
    rel = lambda p: p.relative_to(root).as_posix()
    texts = {p: strip_comments(p.read_text(encoding='utf-8', errors='replace')) for p in files}

    # modules
    deps_of, uses_gas = {}, False
    for p, code in texts.items():
        for m in INCLUDE.finditer(code):
            inc = m.group(1)
            module = MODULE_OF_HEADER.get(inc) or MODULE_OF_HEADER.get(inc.split('/')[-1])
            if not module:
                continue
            uses_gas |= module == 'GameplayAbilities'
            build = module_of(p, root)
            if build is None:
                continue
            if build not in deps_of:
                deps_of[build] = build_deps(build.read_text(encoding='utf-8', errors='replace'))
            if module not in deps_of[build]:
                add('FAIL', 'module-missing', f'{rel(p)}:{line_of(code, m.start())}',
                    f'includes "{inc}" but {rel(build)} does not list "{module}"')
    for build, deps in sorted(deps_of.items()):
        if 'GameplayAbilities' in deps:
            missing = [m for m in ('GameplayTags', 'GameplayTasks') if m not in deps]
            if missing:
                add('WARN', 'companion-modules', rel(build),
                    f'lists GameplayAbilities without {" and ".join(missing)}; the ability system types use both')

    # the plugin
    if uses_gas:
        for up in sorted(root.glob('*.uproject')):
            try:
                plugins = json.loads(up.read_text(encoding='utf-8')).get('Plugins', []) or []
            except (OSError, ValueError) as e:
                add('WARN', 'uproject', rel(up), f'not readable as JSON: {e}')
                continue
            entry = next((x for x in plugins if isinstance(x, dict) and x.get('Name') == 'GameplayAbilities'), None)
            if entry is not None and entry.get('Enabled') is False:
                add('FAIL', 'plugin-disabled', rel(up), 'GameplayAbilities is listed with "Enabled": false')
            elif entry is None:
                add('WARN', 'plugin-not-listed', rel(up),
                    'ability-system headers are used but no GameplayAbilities plugin entry is enabled here')

    # classes, definitions, registrations
    classes = [c for p, code in texts.items() if p.suffix == '.h' for c in parse_classes(p, code)]
    bases = {c['name']: c['bases'][0] for c in classes}

    def derives(name, target):
        seen = set()
        while name and name not in seen:
            if name == target:
                return True
            seen.add(name)
            name = bases.get(name)
        return False

    defs, dorep = {}, {}
    inits, ascs, gives, modes = [], [], [], []
    for p, code in texts.items():
        if p.suffix != '.cpp':
            continue
        for cls, name, start, end in function_defs(code):
            body = code[start:end]
            defs[(cls, name)] = body
            if 'InitAbilityActorInfo' in body:
                inits.append((cls, name))
            for m in re.finditer(r'\bGiveAbility\s*\(', body):
                if name != 'PossessedBy' and not AUTHORITY.search(body):
                    gives.append(f'{rel(p)}:{line_of(code, start + m.start())} in {cls}::{name}')
            for m in ASC_CREATE.finditer(body):
                ascs.append((cls, f'{rel(p)}:{line_of(code, start + m.start())}'))
            if 'EGameplayEffectReplicationMode::Minimal' in body:
                modes.append(cls)
        for m in DOREP.finditer(code):
            dorep.setdefault((m.group(2), m.group(3)), []).append(m.group(1) + m.group(4))

    sets = attrs = 0
    for c in classes:
        where = lambda line: f'{rel(c["path"])}:{line}'
        if 'IAbilitySystemInterface' in c['bases'] and not re.search(r'\bGetAbilitySystemComponent\s*\(', c['body']):
            add('FAIL', 'interface-missing', where(c['line']),
                f'{c["name"]} lists IAbilitySystemInterface but declares no GetAbilitySystemComponent')
        if not derives(c['name'], 'UAttributeSet'):
            continue
        sets += 1
        props = {p['name']: p for p in c['props']}
        funcs = {f['name'] for f in c['funcs']}
        for name, line in c['attrs']:
            attrs += 1
            prop = props.get(name)
            if prop is None:
                add('FAIL', 'attribute-not-property', where(line),
                    f'{c["name"]}::{name} is an FGameplayAttributeData without UPROPERTY')
                continue
            rep_fn = prop['spec'].get('replicatedusing')
            if not (rep_fn or 'replicated' in prop['spec']):
                continue
            regs = dorep.get((c['name'], name))
            if not regs:
                add('FAIL', 'attribute-unregistered', where(prop['line']),
                    f'{c["name"]}::{name} is replicated but no DOREPLIFETIME* line registers it')
            elif not any('REPNOTIFY_Always' in r for r in regs):
                add('WARN', 'repnotify-always', where(prop['line']),
                    f'{c["name"]}::{name} is registered without REPNOTIFY_Always (the documented form is '
                    'DOREPLIFETIME_CONDITION_NOTIFY(..., COND_None, REPNOTIFY_Always))')
            if rep_fn:
                if rep_fn not in funcs:
                    add('FAIL', 'attribute-repnotify', where(prop['line']),
                        f'{c["name"]}::{rep_fn} is not declared as a UFUNCTION()')
                body = defs.get((c['name'], rep_fn))
                if body is None:
                    add('NOTE', 'unchecked', where(prop['line']), f'no definition of {c["name"]}::{rep_fn} was scanned')
                elif not re.search(r'GAMEPLAYATTRIBUTE_REPNOTIFY\s*\(\s*' + c['name'] + r'\s*,\s*' + name + r'\b', body):
                    add('FAIL', 'attribute-repnotify', where(prop['line']),
                        f'{c["name"]}::{rep_fn} does not call GAMEPLAYATTRIBUTE_REPNOTIFY({c["name"]}, {name}, ...)')

    if ascs and not inits:
        add('WARN', 'no-actor-info', ascs[0][1], 'an ability system component is created but no C++ calls InitAbilityActorInfo')
    for cls, where_ in ascs:
        if not derives(cls, 'APlayerState'):
            continue
        if cls in modes:
            add('WARN', 'minimal-on-player', where_,
                f'{cls} sets Minimal replication: the owning client gets only minimal effect info (Mixed sends it full)')
        if not any(n == 'OnRep_PlayerState' for _, n in inits):
            add('WARN', 'player-state-init', where_,
                f'the component lives on {cls}, and no OnRep_PlayerState calls InitAbilityActorInfo: clients never get the avatar')
        if not any(n == 'PossessedBy' for _, n in inits):
            add('WARN', 'player-state-init', where_,
                f'the component lives on {cls}, and no PossessedBy calls InitAbilityActorInfo: the server never gets the avatar')
    for g in gives:
        add('WARN', 'give-without-authority', g.split(' in ')[0],
            f'GiveAbility in {g.split(" in ")[1]} without an authority check: only the server can give abilities')
    add('NOTE', 'counts', '-', f'{len(texts)} C++ files, {sets} attribute sets, {attrs} attributes, {len(ascs)} components created')
    return findings, (len(texts), sets, len(ascs))


def run(path: str, strict: bool) -> int:
    root = pathlib.Path(path)
    if not root.is_dir():
        print(f'gas_check: UNVERIFIED {path} is not a directory')
        return 3
    findings, counts = check(root.resolve())
    if counts is None:
        print(f'gas_check: UNVERIFIED no .h or .cpp file under {path}')
        return 3
    for level, code, where, msg in findings:
        print(f'{level} {code} {where}: {msg}')
    fails = sum(1 for f in findings if f[0] == 'FAIL')
    warns = sum(1 for f in findings if f[0] == 'WARN')
    bad = fails + (warns if strict else 0)
    print(f'gas_check: {"FAIL" if bad else "PASS"} {counts[0]} C++ files, {counts[1]} attribute sets, '
          f'{counts[2]} components, {fails} failures, {warns} warnings')
    return 2 if bad else 0


# ---------------------------------------------------------------- selftest

BUILD = '''using UnrealBuildTool;
public class CourierRun : ModuleRules
{
	public CourierRun(ReadOnlyTargetRules Target) : base(Target)
	{
		PublicDependencyModuleNames.AddRange(new string[] { "Core", "CoreUObject", "Engine", "GameplayAbilities", "GameplayTags", "GameplayTasks" });
	}
}
'''
SET_H = '''#pragma once
#include "AbilitySystemComponent.h"
#include "AttributeSet.h"
#include "CourierAttributeSet.generated.h"
UCLASS()
class COURIERRUN_API UCourierAttributeSet : public UAttributeSet
{
	GENERATED_BODY()
public:
	UPROPERTY(BlueprintReadOnly, ReplicatedUsing = OnRep_Stamina, Category = "Courier")
	FGameplayAttributeData Stamina;
	GAMEPLAYATTRIBUTE_PROPERTY_GETTER(UCourierAttributeSet, Stamina)
protected:
	UFUNCTION()
	virtual void OnRep_Stamina(const FGameplayAttributeData& OldStamina);
};
'''
SET_CPP = '''#include "CourierAttributeSet.h"
#include "Net/UnrealNetwork.h"
void UCourierAttributeSet::OnRep_Stamina(const FGameplayAttributeData& OldStamina)
{
	GAMEPLAYATTRIBUTE_REPNOTIFY(UCourierAttributeSet, Stamina, OldStamina);
}
void UCourierAttributeSet::GetLifetimeReplicatedProps(TArray<FLifetimeProperty>& OutLifetimeProps) const
{
	Super::GetLifetimeReplicatedProps(OutLifetimeProps);
	DOREPLIFETIME_CONDITION_NOTIFY(UCourierAttributeSet, Stamina, COND_None, REPNOTIFY_Always);
}
'''
PS_H = '''#pragma once
#include "AbilitySystemInterface.h"
#include "GameFramework/PlayerState.h"
#include "CourierPlayerState.generated.h"
class UAbilitySystemComponent;
UCLASS()
class COURIERRUN_API ACourierPlayerState : public APlayerState, public IAbilitySystemInterface
{
	GENERATED_BODY()
public:
	ACourierPlayerState();
	virtual UAbilitySystemComponent* GetAbilitySystemComponent() const override;
};
'''
PS_CPP = '''#include "CourierPlayerState.h"
#include "AbilitySystemComponent.h"
ACourierPlayerState::ACourierPlayerState()
{
	AbilitySystem = CreateDefaultSubobject<UAbilitySystemComponent>(TEXT("AbilitySystem"));
	AbilitySystem->SetReplicationMode(EGameplayEffectReplicationMode::Mixed);
}
'''
CHAR_CPP = '''#include "CourierCharacter.h"
void ACourierCharacter::PossessedBy(AController* NewController)
{
	Super::PossessedBy(NewController);
	AbilitySystem->InitAbilityActorInfo(GetPlayerState(), this);
	AbilitySystem->GiveAbility(FGameplayAbilitySpec(UVaultAbility::StaticClass(), 1, -1, this));
}
void ACourierCharacter::OnRep_PlayerState()
{
	Super::OnRep_PlayerState();
	AbilitySystem->InitAbilityActorInfo(GetPlayerState(), this);
}
'''


def make(base: pathlib.Path, name: str, **over) -> pathlib.Path:
    files = {'Source/CourierRun/CourierRun.Build.cs': BUILD,
             'Source/CourierRun/Public/CourierAttributeSet.h': SET_H,
             'Source/CourierRun/Private/CourierAttributeSet.cpp': SET_CPP,
             'Source/CourierRun/Public/CourierPlayerState.h': PS_H,
             'Source/CourierRun/Private/CourierPlayerState.cpp': PS_CPP,
             'Source/CourierRun/Private/CourierCharacter.cpp': CHAR_CPP,
             'CourierRun.uproject': json.dumps({'FileVersion': 3, 'Plugins': [{'Name': 'GameplayAbilities', 'Enabled': True}]})}
    for key, (old, new) in over.items():
        target = next(k for k in files if k.endswith(key))
        assert old in files[target], (key, old)
        files[target] = files[target].replace(old, new)
    root = base / name
    for rel, text in files.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding='utf-8')
    return root


def selftest() -> int:
    tmp = pathlib.Path(tempfile.mkdtemp(prefix='gas-check-'))
    (tmp / 'empty').mkdir()
    cases = [
        ('the courier set-up', make(tmp, 'good'), [], 0, 'gas_check: PASS'),
        ('module missing', make(tmp, 'mod', **{'Build.cs': (', "GameplayAbilities", "GameplayTags", "GameplayTasks"', '')}), [], 2, 'FAIL module-missing'),
        ('companion modules', make(tmp, 'comp', **{'Build.cs': (', "GameplayTasks"', '')}), [], 0, 'WARN companion-modules'),
        ('plugin disabled', make(tmp, 'plug', **{'.uproject': ('true', 'false')}), [], 2, 'FAIL plugin-disabled'),
        ('attribute without UPROPERTY', make(tmp, 'noprop', **{'CourierAttributeSet.h': (
            '\tUPROPERTY(BlueprintReadOnly, ReplicatedUsing = OnRep_Stamina, Category = "Courier")\n', '')}), [], 2, 'FAIL attribute-not-property'),
        ('attribute never registered', make(tmp, 'noreg', **{'CourierAttributeSet.cpp': (
            '\tDOREPLIFETIME_CONDITION_NOTIFY(UCourierAttributeSet, Stamina, COND_None, REPNOTIFY_Always);\n', '')}), [], 2, 'FAIL attribute-unregistered'),
        ('registered without REPNOTIFY_Always', make(tmp, 'plain', **{'CourierAttributeSet.cpp': (
            'DOREPLIFETIME_CONDITION_NOTIFY(UCourierAttributeSet, Stamina, COND_None, REPNOTIFY_Always)', 'DOREPLIFETIME(UCourierAttributeSet, Stamina)')}), [], 0, 'WARN repnotify-always'),
        ('repnotify without the macro', make(tmp, 'nomacro', **{'CourierAttributeSet.cpp': (
            'GAMEPLAYATTRIBUTE_REPNOTIFY(UCourierAttributeSet, Stamina, OldStamina);', '')}), [], 2, 'FAIL attribute-repnotify'),
        ('interface not implemented', make(tmp, 'iface', **{'CourierPlayerState.h': (
            '\tvirtual UAbilitySystemComponent* GetAbilitySystemComponent() const override;\n', '')}), [], 2, 'FAIL interface-missing'),
        ('no client init', make(tmp, 'noclient', **{'CourierCharacter.cpp': (
            'Super::OnRep_PlayerState();\n\tAbilitySystem->InitAbilityActorInfo(GetPlayerState(), this);', 'Super::OnRep_PlayerState();')}), ['--strict'], 2, 'WARN player-state-init'),
        ('GiveAbility without authority', make(tmp, 'give', **{'CourierCharacter.cpp': (
            'void ACourierCharacter::PossessedBy(AController* NewController)', 'void ACourierCharacter::GrantAll(AController* NewController)')}), [], 0, 'WARN give-without-authority'),
        ('Minimal on a player state', make(tmp, 'minimal', **{'CourierPlayerState.cpp': ('::Mixed', '::Minimal')}), [], 0, 'WARN minimal-on-player'),
        ('no C++ files', tmp / 'empty', [], 3, 'UNVERIFIED'),
    ]
    results = []
    argvs = [(label, [str(path)] + extra, want, needle) for label, path, extra, want, needle in cases]
    argvs.append(('bad flag', ['--no-such-flag'], 1, ''))
    for label, argv, want, needle in argvs:
        r = subprocess.run([sys.executable, '-B', __file__] + argv, capture_output=True, text=True, timeout=60)
        ok = r.returncode == want and needle in r.stdout + r.stderr
        results.append(ok)
        print(f'{"ok  " if ok else "FAIL"} {label}: exit {r.returncode} (want {want})')
        if not ok:
            print(r.stdout[-1500:] + r.stderr[-500:])
    passed = sum(results)
    verdict = 'PASS' if passed == len(results) else 'FAIL'
    print(f'gas_check selftest: {verdict} {passed}/{len(results)}')
    return 0 if verdict == 'PASS' else 1


def main() -> int:
    if len(sys.argv) > 1 and sys.argv[1] in ('selftest', '--selftest'):
        return selftest()
    ap = UsageParser(description=__doc__.split('\n')[0])
    ap.add_argument('path', help='the project folder (the one holding the .uproject)')
    ap.add_argument('--strict', action='store_true', help='warnings fail the check too')
    a = ap.parse_args()
    return run(a.path, a.strict)


if __name__ == '__main__':
    sys.exit(main())
