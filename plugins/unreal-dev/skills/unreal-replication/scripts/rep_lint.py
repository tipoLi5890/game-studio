#!/usr/bin/env python3
"""rep_lint.py — replication declarations that disagree with each other, found without the engine.

Reads a project's C++ headers and sources, matches each class's replicated properties and RPCs
(from UPROPERTY / UFUNCTION specifiers) with its registrations and definitions, and reports:

  FAIL unregistered         a Replicated / ReplicatedUsing property with no DOREPLIFETIME* line
                            for it (the class name inside the macro is the key, not the file name)
  FAIL not-replicated       a DOREPLIFETIME* line for a property declared without Replicated or
                            ReplicatedUsing
  FAIL no-lifetime-function replicated properties and no GetLifetimeReplicatedProps definition
  FAIL repnotify-missing    ReplicatedUsing names a function the class does not declare
  FAIL repnotify-not-ufunction the repnotify is declared without UFUNCTION()
  FAIL rpc-no-implementation a Server / Client / NetMulticast function with no <Name>_Implementation
  FAIL rpc-no-validate      WithValidation and no <Name>_Validate
  FAIL rpc-body-defined     the .cpp defines <Name> itself; the generated code defines it
  WARN no-super             GetLifetimeReplicatedProps without a Super:: call
  WARN no-include           a .cpp uses DOREPLIFETIME* without including Net/UnrealNetwork.h
  WARN not-replicating      a class deriving from AActor or UActorComponent (through scanned
                            classes only) declares replication but nothing in its chain sets
                            bReplicates, SetReplicates, SetIsReplicatedByDefault or SetIsReplicated
  WARN reliable-in-tick     Tick or TickComponent calls a Reliable RPC of the same class
  WARN server-rpc-unowned   a Server RPC on a game state, which no client connection owns
  NOTE unchecked            a class with replication and no scanned definitions (its .cpp is
                            elsewhere): its registrations and RPC bodies were not checked
  NOTE rpc-name             an RPC whose name does not start with Server, Client or Multicast
  NOTE unreliable-default   an RPC with neither Reliable nor Unreliable: it is unreliable
  NOTE counts               classes, replicated properties, RPCs

Blueprint replication is invisible to it; a class whose .cpp lies outside PATH is reported as
unchecked, not as failing. Exit 3 when no class with replication was read at all.

  rep_lint.py /path/to/CourierRun
  rep_lint.py Source/CourierRun --strict      # warnings fail too
  rep_lint.py --selftest

The last line is `rep_lint: PASS|FAIL|UNVERIFIED ...`.
Exit codes: 0 pass; 2 a finding failed the check; 3 nothing could be checked (no header, or no
class that declares replication, under PATH); 1 usage error or a failed selftest.
"""
import argparse
import pathlib
import re
import subprocess
import sys
import tempfile

QUOTE_CHARS = chr(34) + chr(39)  # the quote characters, spelt so no literal here is unpaired
BACKSLASH = chr(92)
SKIP_DIRS = {'Intermediate', 'Binaries', 'Saved', 'DerivedDataCache', '.git', '.vs'}
RPC_KINDS = ('server', 'client', 'netmulticast')
REPLICATING_ROOTS = {'AActor', 'UActorComponent'}
UNOWNED = {'AGameStateBase', 'AGameState'}
SETS_REPLICATES = re.compile(r'\bbReplicates\s*=\s*true\b|\bSetReplicates\s*\(\s*true\s*\)'
                             r'|\bSetIsReplicatedByDefault\s*\(\s*true\s*\)|\bSetIsReplicated\s*\(\s*true\s*\)')
INCLUDE_NET = re.compile(r'^\s*#\s*include\s*[<\x22]Net/UnrealNetwork\.h[\x22>]', re.M)
CLASS_HEAD = re.compile(r'\bclass\s+(?:[A-Z0-9_]+_API\s+)?([A-Za-z_]\w*)\s*(?:final\s*)?:([^{;]*)\{')
MACRO = re.compile(r'\b(UPROPERTY|UFUNCTION)\s*\(')
DEF_HEAD = re.compile(r'\b([A-Za-z_]\w*)::(~?[A-Za-z_]\w*)\s*\(')
DOREP = re.compile(r'\b(DOREPLIFETIME\w*)\s*\(\s*([A-Za-z_]\w*)\s*,\s*([A-Za-z_]\w*)')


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
    """Every class with a base list: its UPROPERTY and UFUNCTION members and every declared name."""
    classes = []
    for head in CLASS_HEAD.finditer(code):
        bases = re.findall(r'(?:public|protected|private)\s+([A-Za-z_]\w*)', head.group(2))
        brace = head.end() - 1
        end = match(code, brace, '{', '}')
        if end < 0 or not bases:
            continue
        props, funcs, ufunc_names = [], [], set()
        for mm in MACRO.finditer(code, brace, end):
            pclose = match(code, mm.end() - 1, '(', ')')
            spec = specifiers(code[mm.end():pclose])
            stop = min([x for x in (code.find(';', pclose), code.find('{', pclose)) if x > 0] or [end])
            decl = code[pclose + 1:stop]
            line = line_of(code, mm.start())
            if mm.group(1) == 'UPROPERTY':
                names = re.findall(r'[A-Za-z_]\w*', re.split(r'[={]', decl)[0])
                if names:
                    props.append({'name': names[-1], 'spec': spec, 'line': line})
            else:
                fn = re.search(r'([A-Za-z_]\w*)\s*\(', decl)
                if fn:
                    funcs.append({'name': fn.group(1), 'spec': spec, 'line': line})
                    ufunc_names.add(fn.group(1))
        body = code[brace:end]
        declared = set(re.findall(r'\b([A-Za-z_]\w*)\s*\(', body))
        classes.append({'name': head.group(1), 'base': bases[0], 'path': path, 'line': line_of(code, head.start()),
                        'props': props, 'funcs': funcs, 'ufuncs': ufunc_names, 'declared': declared})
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


def collect(root: pathlib.Path) -> tuple:
    headers, sources = [], []
    for p in sorted(root.rglob('*')):
        if p.is_file() and not (SKIP_DIRS & set(p.relative_to(root).parts)):
            if p.suffix == '.h' and not p.name.endswith('.generated.h'):
                headers.append(p)
            elif p.suffix == '.cpp':
                sources.append(p)
    return headers, sources


# ---------------------------------------------------------------- the lint

def lint(root: pathlib.Path) -> tuple:
    findings = []
    add = lambda level, code, where, msg: findings.append((level, code, where, msg))
    headers, sources = collect(root)
    if not headers:
        return findings, None
    rel = lambda p: p.relative_to(root).as_posix()
    classes = []
    for h in headers:
        classes += parse_classes(h, strip_comments(h.read_text(encoding='utf-8', errors='replace')))
    by_name = {c['name']: c for c in classes}

    defs, dorep, has_defs = {}, {}, set()
    for s in sources:
        code = strip_comments(s.read_text(encoding='utf-8', errors='replace'))
        uses_dorep = False
        for m in DOREP.finditer(code):
            dorep.setdefault((m.group(2), m.group(3)), f'{rel(s)}:{line_of(code, m.start())}')
            uses_dorep = True
        if uses_dorep and not INCLUDE_NET.search(code):
            add('WARN', 'no-include', rel(s), 'uses DOREPLIFETIME* without including "Net/UnrealNetwork.h"')
        for cls, name, start, end in function_defs(code):
            defs[(cls, name)] = (code[start:end], f'{rel(s)}:{line_of(code, start)}')
            has_defs.add(cls)

    def chain(name):
        out, seen = [name], {name}
        while out[-1] in by_name and by_name[out[-1]]['base'] not in seen:
            out.append(by_name[out[-1]]['base'])
            seen.add(out[-1])
        return out

    def find_prop(cls, prop):
        for c in chain(cls):
            for p in by_name.get(c, {}).get('props', []):
                if p['name'] == prop:
                    return c, p
        return None, None

    judged = nprops = nrpcs = 0
    for c in classes:
        rep_props = [p for p in c['props'] if {'replicated', 'replicatedusing'} & set(p['spec'])]
        rpcs = [f for f in c['funcs'] if set(RPC_KINDS) & set(f['spec'])]
        if not rep_props and not rpcs:
            continue
        judged += 1
        nprops += len(rep_props)
        nrpcs += len(rpcs)
        name = c['name']
        at = lambda line: f'{rel(c["path"])}:{line}'

        for p in rep_props:
            fn = p['spec'].get('replicatedusing')
            if fn:
                if fn not in c['declared']:
                    add('FAIL', 'repnotify-missing', at(p['line']), f'{name}::{p["name"]} names {fn}, which {name} does not declare')
                elif fn not in c['ufuncs']:
                    add('FAIL', 'repnotify-not-ufunction', at(p['line']), f'{name}::{fn} is declared without UFUNCTION()')
        for f in rpcs:
            kind = next(k for k in RPC_KINDS if k in f['spec'])
            if not f['name'].startswith(('Server', 'Client', 'Multicast')):
                add('NOTE', 'rpc-name', at(f['line']), f'{name}::{f["name"]} is a {kind} RPC; the convention prefixes Server, Client or Multicast')
            if 'reliable' not in f['spec'] and 'unreliable' not in f['spec']:
                add('NOTE', 'unreliable-default', at(f['line']), f'{name}::{f["name"]} names no reliability: it is unreliable')
            if kind == 'server' and set(chain(name)) & UNOWNED:
                add('WARN', 'server-rpc-unowned', at(f['line']),
                    f'{name}::{f["name"]} is a Server RPC on a game state; no client owns it, so a client call is dropped')

        roots = set(chain(name)) & REPLICATING_ROOTS
        if roots and not any(SETS_REPLICATES.search(b) for (cc, _), (b, _w) in defs.items() if cc in chain(name)):
            add('WARN', 'not-replicating', at(c['line']),
                f'{name} declares replication but nothing in its chain sets it to replicate '
                f'({"bReplicates = true" if "AActor" in roots else "SetIsReplicatedByDefault(true)"} in the constructor)')

        if name not in has_defs:
            add('NOTE', 'unchecked', at(c['line']), f'no definition of {name} was scanned: registrations and RPC bodies not checked')
            continue
        for p in rep_props:
            if (name, p['name']) not in dorep:
                add('FAIL', 'unregistered', at(p['line']),
                    f'{name}::{p["name"]} is marked for replication but no DOREPLIFETIME*({name}, {p["name"]}) registers it')
        if rep_props:
            life = defs.get((name, 'GetLifetimeReplicatedProps'))
            if life is None:
                add('FAIL', 'no-lifetime-function', at(c['line']),
                    f'{name} has replicated properties and no {name}::GetLifetimeReplicatedProps definition')
            elif not re.search(r'\bSuper\s*::\s*GetLifetimeReplicatedProps\s*\(', life[0]):
                add('WARN', 'no-super', life[1], f'{name}::GetLifetimeReplicatedProps does not call Super:: first')
        for f in rpcs:
            if (name, f['name'] + '_Implementation') not in defs:
                add('FAIL', 'rpc-no-implementation', at(f['line']), f'{name}::{f["name"]} has no {f["name"]}_Implementation definition')
            if 'withvalidation' in f['spec'] and (name, f['name'] + '_Validate') not in defs:
                add('FAIL', 'rpc-no-validate', at(f['line']), f'{name}::{f["name"]} is WithValidation but has no {f["name"]}_Validate')
            if (name, f['name']) in defs:
                add('FAIL', 'rpc-body-defined', defs[(name, f['name'])][1],
                    f'{name}::{f["name"]} is defined by hand; the generated code defines it: write {f["name"]}_Implementation')
        reliable = {f['name'] for f in rpcs if 'reliable' in f['spec']}
        for tick in ('Tick', 'TickComponent'):
            body = defs.get((name, tick))
            if body and reliable:
                hit = sorted(r for r in reliable if re.search(r'\b' + r + r'\s*\(', body[0]))
                if hit:
                    add('WARN', 'reliable-in-tick', body[1], f'{name}::{tick} calls the Reliable RPC {hit[0]} every frame; make it Unreliable')

    for (cls, prop), where in sorted(dorep.items()):
        if cls not in by_name:
            continue
        owner, p = find_prop(cls, prop)
        if p is not None and not ({'replicated', 'replicatedusing'} & set(p['spec'])):
            add('FAIL', 'not-replicated', where,
                f'DOREPLIFETIME*({cls}, {prop}) registers {owner}::{prop}, which is declared without Replicated or ReplicatedUsing')

    if judged == 0:
        return findings, 0
    add('NOTE', 'counts', '-', f'{judged} classes with replication, {nprops} replicated properties, {nrpcs} RPCs')
    return findings, judged


def run(path: str, strict: bool) -> int:
    root = pathlib.Path(path)
    if not root.is_dir():
        print(f'rep_lint: UNVERIFIED {path} is not a directory')
        return 3
    findings, judged = lint(root.resolve())
    if not judged:
        for level, code, where, msg in findings:
            print(f'{level} {code} {where}: {msg}')
        what = 'no header' if judged is None else 'no class that declares replication'
        print(f'rep_lint: UNVERIFIED {what} under {path}')
        return 3
    for level, code, where, msg in findings:
        print(f'{level} {code} {where}: {msg}')
    fails = sum(1 for f in findings if f[0] == 'FAIL')
    warns = sum(1 for f in findings if f[0] == 'WARN')
    bad = fails + (warns if strict else 0)
    print(f'rep_lint: {"FAIL" if bad else "PASS"} {judged} classes with replication, {fails} failures, {warns} warnings')
    return 2 if bad else 0


# ---------------------------------------------------------------- selftest

COMP_H = '''#pragma once
#include "Components/ActorComponent.h"
#include "ParcelComponent.generated.h"
UCLASS(ClassGroup = (Courier), meta = (BlueprintSpawnableComponent))
class COURIERRUN_API UParcelComponent : public UActorComponent
{
	GENERATED_BODY()
public:
	UParcelComponent();
	UPROPERTY(ReplicatedUsing = OnRep_CarriedParcels, BlueprintReadOnly, Category = "Courier")
	int32 CarriedParcels = 0;
	UFUNCTION(Server, Reliable, WithValidation)
	void ServerDeliverParcel(int32 Count);
	virtual void GetLifetimeReplicatedProps(TArray<FLifetimeProperty>& OutLifetimeProps) const override;
protected:
	UFUNCTION()
	void OnRep_CarriedParcels(int32 OldCarriedParcels);
};
'''
COMP_CPP = '''#include "ParcelComponent.h"
#include "Net/UnrealNetwork.h"
UParcelComponent::UParcelComponent()
{
	SetIsReplicatedByDefault(true);
}
bool UParcelComponent::ServerDeliverParcel_Validate(int32 Count)
{
	return Count > 0;
}
void UParcelComponent::ServerDeliverParcel_Implementation(int32 Count)
{
	CarriedParcels -= Count;
}
void UParcelComponent::OnRep_CarriedParcels(int32 OldCarriedParcels)
{
}
void UParcelComponent::GetLifetimeReplicatedProps(TArray<FLifetimeProperty>& OutLifetimeProps) const
{
	Super::GetLifetimeReplicatedProps(OutLifetimeProps);
	// DOREPLIFETIME(UParcelComponent, Ghost) in a comment is not a registration
	DOREPLIFETIME(UParcelComponent, CarriedParcels);
}
'''
PICKUP_H = '''#pragma once
#include "GameFramework/Actor.h"
#include "ParcelPickup.generated.h"
UCLASS()
class COURIERRUN_API AParcelPickup : public AActor
{
	GENERATED_BODY()
public:
	AParcelPickup();
	virtual void Tick(float DeltaSeconds) override;
protected:
	UPROPERTY(Replicated, BlueprintReadOnly, Category = "Courier")
	bool bCollected = false;
	UPROPERTY(EditAnywhere, Category = "Courier")
	float SpinSpeed = 90.f;
	UFUNCTION(NetMulticast, Unreliable)
	void MulticastCollectedBurst();
};
'''
PICKUP_CPP = '''#include "ParcelPickup.h"
#include "Net/UnrealNetwork.h"
AParcelPickup::AParcelPickup()
	: Super()
{
	bReplicates = true;
}
void AParcelPickup::Tick(float DeltaSeconds)
{
	Super::Tick(DeltaSeconds);
}
void AParcelPickup::MulticastCollectedBurst_Implementation()
{
}
void AParcelPickup::GetLifetimeReplicatedProps(TArray<FLifetimeProperty>& OutLifetimeProps) const
{
	Super::GetLifetimeReplicatedProps(OutLifetimeProps);
	DOREPLIFETIME(AParcelPickup, bCollected);
}
'''
STATE_H = '''#pragma once
#include "GameFramework/GameStateBase.h"
#include "CourierRunGameState.generated.h"
UCLASS()
class COURIERRUN_API ACourierRunGameState : public AGameStateBase
{
	GENERATED_BODY()
	UFUNCTION(Server, Reliable)
	void ServerSkipRoute();
};
'''
STATE_CPP = '''#include "CourierRunGameState.h"
void ACourierRunGameState::ServerSkipRoute_Implementation()
{
}
'''
GOOD = {'Public/ParcelComponent.h': COMP_H, 'Private/ParcelComponent.cpp': COMP_CPP,
        'Public/ParcelPickup.h': PICKUP_H, 'Private/ParcelPickup.cpp': PICKUP_CPP}


def make(base: pathlib.Path, name: str, files: dict = None, **over) -> pathlib.Path:
    files = dict(files or GOOD)
    for key, (old, new) in over.items():
        target = next(k for k in files if k.replace('/', '_').replace('.', '_').endswith(key))
        assert old in files[target], (key, old)
        files[target] = files[target].replace(old, new)
    root = base / name
    for rel, text in files.items():
        p = root / 'Source' / 'CourierRun' / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding='utf-8')
    return root


def selftest() -> int:
    tmp = pathlib.Path(tempfile.mkdtemp(prefix='rep-lint-'))
    (tmp / 'plain').mkdir()
    (tmp / 'plain' / 'Plain.h').write_text('#pragma once\nstruct Plain { int A; };\n', encoding='utf-8')
    cases = [
        ('the parcel classes', make(tmp, 'good'), [], 0, 'rep_lint: PASS 2 classes'),
        ('a property never registered', make(tmp, 'unreg', ParcelPickup_cpp=('\tDOREPLIFETIME(AParcelPickup, bCollected);\n', '')), [], 2, 'FAIL unregistered'),
        ('a registration without the specifier', make(tmp, 'nospec', ParcelPickup_cpp=(
            'DOREPLIFETIME(AParcelPickup, bCollected);', 'DOREPLIFETIME(AParcelPickup, bCollected);\n\tDOREPLIFETIME(AParcelPickup, SpinSpeed);')), [], 2, 'FAIL not-replicated'),
        ('no GetLifetimeReplicatedProps', make(tmp, 'nolife', ParcelPickup_cpp=(
            'void AParcelPickup::GetLifetimeReplicatedProps', 'void AParcelPickup::Unrelated')), [], 2, 'FAIL no-lifetime-function'),
        ('repnotify not declared', make(tmp, 'norep', ParcelComponent_h=('\tUFUNCTION()\n\tvoid OnRep_CarriedParcels(int32 OldCarriedParcels);\n', '')), [], 2, 'FAIL repnotify-missing'),
        ('repnotify not a UFUNCTION', make(tmp, 'noufn', ParcelComponent_h=('\tUFUNCTION()\n\tvoid OnRep_CarriedParcels', '\tvoid OnRep_CarriedParcels')), [], 2, 'FAIL repnotify-not-ufunction'),
        ('RPC without _Implementation', make(tmp, 'noimpl', ParcelPickup_cpp=('void AParcelPickup::MulticastCollectedBurst_Implementation()\n{\n}\n', '')), [], 2, 'FAIL rpc-no-implementation'),
        ('the RPC body written by hand', make(tmp, 'body', ParcelPickup_cpp=('MulticastCollectedBurst_Implementation', 'MulticastCollectedBurst')), [], 2, 'FAIL rpc-body-defined'),
        ('WithValidation without _Validate', make(tmp, 'noval', ParcelComponent_cpp=('ServerDeliverParcel_Validate', 'CheckDeliverParcel')), [], 2, 'FAIL rpc-no-validate'),
        ('the macros without their include', make(tmp, 'noinc', ParcelPickup_cpp=('#include "Net/UnrealNetwork.h"\n', '')), ['--strict'], 2, 'WARN no-include'),
        ('no Super:: call', make(tmp, 'nosuper', ParcelComponent_cpp=('\tSuper::GetLifetimeReplicatedProps(OutLifetimeProps);\n', '')), [], 0, 'WARN no-super'),
        ('component never set to replicate', make(tmp, 'norepl', ParcelComponent_cpp=('SetIsReplicatedByDefault(true);', '')), ['--strict'], 2, 'WARN not-replicating'),
        ('Reliable RPC in Tick', make(tmp, 'tick', ParcelPickup_h=('NetMulticast, Unreliable', 'NetMulticast, Reliable'),
                                      ParcelPickup_cpp=('\tSuper::Tick(DeltaSeconds);\n', '\tSuper::Tick(DeltaSeconds);\n\tMulticastCollectedBurst();\n')), [], 0, 'WARN reliable-in-tick'),
        ('Server RPC on a game state', make(tmp, 'state', dict(GOOD, **{'Public/CourierRunGameState.h': STATE_H, 'Private/CourierRunGameState.cpp': STATE_CPP})), [], 0, 'WARN server-rpc-unowned'),
        ('a header whose .cpp is elsewhere', make(tmp, 'elsewhere', {'Public/ParcelComponent.h': COMP_H}), [], 0, 'NOTE unchecked'),
        ('no replication anywhere', tmp / 'plain', [], 3, 'UNVERIFIED no class'),
        ('missing folder', tmp / 'nowhere', [], 3, 'UNVERIFIED'),
    ]
    argvs = [(label, [str(path)] + extra, want, needle) for label, path, extra, want, needle in cases]
    argvs.append(('bad flag', ['--no-such-flag'], 1, ''))
    results = []
    for label, argv, want, needle in argvs:
        r = subprocess.run([sys.executable, '-B', __file__] + argv, capture_output=True, text=True, timeout=60)
        ok = r.returncode == want and needle in r.stdout + r.stderr
        results.append(ok)
        print(f'{"ok  " if ok else "FAIL"} {label}: exit {r.returncode} (want {want})')
        if not ok:
            print(r.stdout[-1500:] + r.stderr[-500:])
    passed = sum(results)
    verdict = 'PASS' if passed == len(results) else 'FAIL'
    print(f'rep_lint selftest: {verdict} {passed}/{len(results)}')
    return 0 if verdict == 'PASS' else 1


def main() -> int:
    if len(sys.argv) > 1 and sys.argv[1] in ('selftest', '--selftest'):
        return selftest()
    ap = UsageParser(description=__doc__.split('\n')[0])
    ap.add_argument('path', help='the project folder, or any folder of C++ sources')
    ap.add_argument('--strict', action='store_true', help='warnings fail the check too')
    a = ap.parse_args()
    return run(a.path, a.strict)


if __name__ == '__main__':
    sys.exit(main())
