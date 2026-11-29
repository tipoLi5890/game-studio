#!/usr/bin/env python3
"""framework_check.py — which gameplay-framework role each class plays, and state put where it cannot work.

Reads a project's C++ headers and sources (no engine), resolves each UCLASS up its base chain to
the framework class it derives from, prints that map, and reports:

  FAIL never-replicates   a Replicated / ReplicatedUsing property or a Server / Client /
                          NetMulticast function on a game mode (server only), a game instance
                          (not replicated) or a subsystem (a UObject, not an actor)
  FAIL default-class-slot a game mode assigns DefaultPawnClass, SpectatorClass,
                          PlayerControllerClass, PlayerStateClass or GameStateClass a scanned class
                          of the wrong kind (X::StaticClass() in its .cpp)
  WARN game-state-family  a game mode derived from AGameMode uses a game state that does not
                          derive from AGameState
  WARN player-state-copy  a player state declares UPROPERTY members and defines neither
                          CopyProperties nor SeamlessTravelTo: the members are not carried into
                          the next player state on seamless travel or into an inactive one
  NOTE role               one line per class with a framework role
  NOTE unresolved         a default-class assignment names a class this scan does not declare

  framework_check.py /path/to/CourierRun
  framework_check.py /path/to/CourierRun --strict     # warnings fail too
  framework_check.py --selftest

A class whose base chain leaves the scanned code at an engine class not listed in ROLES has no
role and is not judged. Blueprint classes are invisible to it: a Blueprint child that changes a
default class is not seen. `PASS` with `0 framework classes` means nothing was judged.

The last line is `framework_check: PASS|FAIL|UNVERIFIED ...`.
Exit codes: 0 pass; 2 a finding failed the check; 3 nothing could be checked (no header under
PATH, or PATH missing); 1 usage error or a failed selftest.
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
ROLES = {
    'AGameModeBase': 'game mode', 'AGameMode': 'game mode',
    'AGameStateBase': 'game state', 'AGameState': 'game state',
    'APlayerState': 'player state', 'APlayerController': 'player controller',
    'ACharacter': 'character', 'APawn': 'pawn',
    'UGameInstance': 'game instance',
    'UGameInstanceSubsystem': 'subsystem', 'UWorldSubsystem': 'subsystem',
    'UTickableWorldSubsystem': 'subsystem', 'ULocalPlayerSubsystem': 'subsystem',
    'UEngineSubsystem': 'subsystem', 'UEditorSubsystem': 'subsystem',
}
NO_REPLICATION = {
    'game mode': 'a game mode exists on the server only and is never replicated',
    'game instance': 'a game instance is not replicated',
    'subsystem': 'a subsystem is a UObject, not an actor, and does not replicate by itself',
}
SLOTS = {
    'DefaultPawnClass': {'pawn', 'character'}, 'SpectatorClass': {'pawn', 'character'},
    'PlayerControllerClass': {'player controller'}, 'PlayerStateClass': {'player state'},
    'GameStateClass': {'game state'},
}
RPC_KINDS = {'server', 'client', 'netmulticast'}
CLASS_HEAD = re.compile(r'\bclass\s+(?:[A-Z0-9_]+_API\s+)?([A-Za-z_]\w*)\s*(?:final\s*)?:\s*public\s+([A-Za-z_]\w*)')
MACRO = re.compile(r'\b(UPROPERTY|UFUNCTION)\s*\(')
DEF_HEAD = re.compile(r'\b([A-Za-z_]\w*)::(~?[A-Za-z_]\w*)\s*\(')
SLOT_SET = re.compile(r'\b(' + '|'.join(SLOTS) + r')\s*=\s*([A-Za-z_]\w*)\s*::\s*StaticClass\s*\(\s*\)')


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
    """UPROPERTY(...) contents as {lower-case key: value or ''}; meta=(...) kept whole."""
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


def parse_header(path: pathlib.Path, code: str) -> list:
    """Every UCLASS in a header: name, base, its UPROPERTY and UFUNCTION members."""
    classes = []
    for m in re.finditer(r'\bUCLASS\s*\(', code):
        close = match(code, m.end() - 1, '(', ')')
        head = CLASS_HEAD.search(code, close)
        if not head or head.start() - close > 400:
            continue
        brace = code.find('{', head.end())
        end = match(code, brace, '{', '}') if brace > 0 else -1
        if end < 0:
            continue
        body_start = brace
        props, funcs = [], []
        for mm in MACRO.finditer(code, brace, end):
            pclose = match(code, mm.end() - 1, '(', ')')
            spec = specifiers(code[mm.end():pclose])
            stop = min([x for x in (code.find(';', pclose), code.find('{', pclose)) if x > 0] or [end])
            decl = code[pclose + 1:stop]
            line = line_of(code, mm.start())
            if mm.group(1) == 'UPROPERTY':
                decl = re.split(r'[={]', decl)[0]
                names = re.findall(r'[A-Za-z_]\w*', decl)
                if names:
                    props.append({'name': names[-1], 'spec': spec, 'line': line, 'decl': decl.strip()})
            else:
                fn = re.search(r'([A-Za-z_]\w*)\s*\(', decl)
                if fn:
                    funcs.append({'name': fn.group(1), 'spec': spec, 'line': line})
        classes.append({'name': head.group(1), 'base': head.group(2), 'path': path,
                        'line': line_of(code, head.start()), 'props': props, 'funcs': funcs,
                        'body': code[body_start:end]})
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


# ---------------------------------------------------------------- the check

def chain_of(name: str, bases: dict) -> list:
    chain, seen = [name], {name}
    while chain[-1] in bases and bases[chain[-1]] not in seen:
        chain.append(bases[chain[-1]])
        seen.add(chain[-1])
    return chain


def role_of(name: str, bases: dict):
    for c in chain_of(name, bases):
        if c in ROLES:
            return ROLES[c]
    return None


def check(root: pathlib.Path) -> tuple:
    findings = []
    add = lambda level, code, where, msg: findings.append((level, code, where, msg))
    headers, sources = collect(root)
    if not headers:
        return findings, None, 0
    rel = lambda p: p.relative_to(root).as_posix()
    classes = []
    for h in headers:
        classes += parse_header(h, strip_comments(h.read_text(encoding='utf-8', errors='replace')))
    bases = {c['name']: c['base'] for c in classes}
    by_name = {c['name']: c for c in classes}
    defs, slot_sets = set(), []
    for s in sources:
        code = strip_comments(s.read_text(encoding='utf-8', errors='replace'))
        for cls, name, start, end in function_defs(code):
            defs.add((cls, name))
            for m in SLOT_SET.finditer(code, start, end):
                slot_sets.append((cls, m.group(1), m.group(2), f'{rel(s)}:{line_of(code, m.start())}'))

    framework = 0
    for c in classes:
        role = role_of(c['name'], bases)
        if not role:
            continue
        framework += 1
        where = f'{rel(c["path"])}:{c["line"]}'
        add('NOTE', 'role', where, f'{c["name"]}: {role} (via {" > ".join(chain_of(c["name"], bases)[1:])})')
        if role in NO_REPLICATION:
            reason = NO_REPLICATION[role]
            for p in c['props']:
                if {'replicated', 'replicatedusing'} & set(p['spec']):
                    add('FAIL', 'never-replicates', f'{rel(c["path"])}:{p["line"]}',
                        f'{c["name"]}::{p["name"]} is marked for replication, but {reason}; '
                        'move it to the game state, a player state or a replicated actor')
            for f in c['funcs']:
                kind = RPC_KINDS & set(f['spec'])
                if kind:
                    add('FAIL', 'never-replicates', f'{rel(c["path"])}:{f["line"]}',
                        f'{c["name"]}::{f["name"]} is a {sorted(kind)[0]} RPC, but {reason}; '
                        'put it on the player controller, the pawn or a component of either')
        if role == 'player state':
            members = [p for p in c['props'] if 'transient' not in p['spec']]
            copied = {(c['name'], 'CopyProperties'), (c['name'], 'SeamlessTravelTo')} & defs
            if members and not copied:
                add('WARN', 'player-state-copy', where,
                    f'{c["name"]} declares {", ".join(p["name"] for p in members)} but defines neither '
                    'CopyProperties nor SeamlessTravelTo: the values do not reach the next player state')

    for cls, slot, target, where in slot_sets:
        if role_of(cls, bases) != 'game mode':
            continue
        if target not in by_name:
            add('NOTE', 'unresolved', where, f'{cls}: {slot} = {target}, a class this scan does not declare')
            continue
        got = role_of(target, bases)
        if got not in SLOTS[slot]:
            add('FAIL', 'default-class-slot', where,
                f'{cls}: {slot} is given {target}, a {got or "class with no framework role"}; '
                f'it needs a {" or ".join(sorted(SLOTS[slot]))}')
        if slot == 'GameStateClass' and 'AGameMode' in chain_of(cls, bases) \
                and got == 'game state' and 'AGameState' not in chain_of(target, bases):
            add('WARN', 'game-state-family', where,
                f'{cls} derives from AGameMode but its game state {target} does not derive from AGameState')
    return findings, len(headers), framework


def run(path: str, strict: bool) -> int:
    root = pathlib.Path(path)
    if not root.is_dir():
        print(f'framework_check: UNVERIFIED {path} is not a directory')
        return 3
    findings, nheaders, framework = check(root.resolve())
    if nheaders is None:
        print(f'framework_check: UNVERIFIED no header under {path}')
        return 3
    for level, code, where, msg in findings:
        print(f'{level} {code} {where}: {msg}')
    fails = sum(1 for f in findings if f[0] == 'FAIL')
    warns = sum(1 for f in findings if f[0] == 'WARN')
    bad = fails + (warns if strict else 0)
    print(f'framework_check: {"FAIL" if bad else "PASS"} {nheaders} headers, {framework} framework classes, '
          f'{fails} failures, {warns} warnings')
    return 2 if bad else 0


# ---------------------------------------------------------------- selftest

FILES = {
    'CourierRunGameMode.h': '''#pragma once
#include "GameFramework/GameModeBase.h"
#include "CourierRunGameMode.generated.h"
UCLASS()
class COURIERRUN_API ACourierRunGameMode : public AGameModeBase
{
	GENERATED_BODY()
public:
	ACourierRunGameMode();
protected:
	UPROPERTY(EditDefaultsOnly, Category = "Courier", meta = (ClampMin = "1"))
	int32 ParcelsPerRoute = 12;
};
''',
    'CourierRunGameMode.cpp': '''#include "CourierRunGameMode.h"
ACourierRunGameMode::ACourierRunGameMode()
{
	DefaultPawnClass = ACourierCharacter::StaticClass();
	PlayerStateClass = ACourierPlayerState::StaticClass();
	GameStateClass = ACourierRunGameState::StaticClass();
}
''',
    'CourierRunGameState.h': '''#pragma once
#include "GameFramework/GameStateBase.h"
#include "CourierRunGameState.generated.h"
UCLASS()
class COURIERRUN_API ACourierRunGameState : public AGameStateBase
{
	GENERATED_BODY()
public:
	UPROPERTY(ReplicatedUsing = OnRep_ParcelsOnRoute, BlueprintReadOnly, Category = "Courier")
	int32 ParcelsOnRoute = 0;
	UFUNCTION()
	void OnRep_ParcelsOnRoute();
};
''',
    'CourierPlayerState.h': '''#pragma once
#include "GameFramework/PlayerState.h"
#include "CourierPlayerState.generated.h"
UCLASS()
class COURIERRUN_API ACourierPlayerState : public APlayerState
{
	GENERATED_BODY()
public:
	UPROPERTY(ReplicatedUsing = OnRep_ParcelsDelivered, BlueprintReadOnly, Category = "Courier")
	int32 ParcelsDelivered = 0;
protected:
	virtual void CopyProperties(APlayerState* PlayerState) override;
};
''',
    'CourierPlayerState.cpp': '''#include "CourierPlayerState.h"
void ACourierPlayerState::CopyProperties(APlayerState* PlayerState)
{
	Super::CopyProperties(PlayerState);
}
''',
    'CourierCharacter.h': '''#pragma once
#include "GameFramework/Character.h"
#include "CourierCharacter.generated.h"
UCLASS()
class COURIERRUN_API ACourierCharacter : public ACharacter
{
	GENERATED_BODY()
};
''',
}


def write(root: pathlib.Path, files: dict) -> pathlib.Path:
    for name, text in files.items():
        sub = 'Public' if name.endswith('.h') else 'Private'
        p = root / 'Source' / 'CourierRun' / sub / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding='utf-8')
    return root


def variant(**changes) -> dict:
    files = dict(FILES)
    for name, (old, new) in changes.items():
        key = name.replace('_h', '.h').replace('_cpp', '.cpp')
        assert old in files[key], (key, old)
        files[key] = files[key].replace(old, new)
    return files


def selftest() -> int:
    tmp = pathlib.Path(tempfile.mkdtemp(prefix='framework-check-'))
    (tmp / 'empty').mkdir()
    rpc_on_mode = variant(CourierRunGameMode_h=('protected:', 'public:\n\tUFUNCTION(Server, Reliable)\n\tvoid ServerStartRoute();\nprotected:'))
    rep_on_mode = variant(CourierRunGameMode_h=('UPROPERTY(EditDefaultsOnly,', 'UPROPERTY(Replicated, EditDefaultsOnly,'))
    wrong_slot = variant(CourierRunGameMode_cpp=('PlayerStateClass = ACourierPlayerState', 'PlayerStateClass = ACourierRunGameState'))
    no_copy = variant(CourierPlayerState_cpp=('void ACourierPlayerState::CopyProperties', 'void ACourierPlayerState::Unrelated'))
    match_mode = variant(CourierRunGameMode_h=('public AGameModeBase', 'public AGameMode'))
    sub = dict(FILES, **{'RouteSubsystem.h': '''#pragma once
#include "Subsystems/WorldSubsystem.h"
#include "RouteSubsystem.generated.h"
UCLASS()
class COURIERRUN_API URouteSubsystem : public UWorldSubsystem
{
	GENERATED_BODY()
	UPROPERTY(Replicated)
	int32 DropPointCount = 0;
};
'''})
    cases = [
        ('the courier classes', [str(write(tmp / 'good', FILES))], 0, 'framework_check: PASS'),
        ('role map printed', [str(tmp / 'good')], 0, 'NOTE role'),
        ('RPC on the game mode', [str(write(tmp / 'rpc', rpc_on_mode))], 2, 'FAIL never-replicates'),
        ('replicated game-mode property', [str(write(tmp / 'rep', rep_on_mode))], 2, 'FAIL never-replicates'),
        ('replicated subsystem property', [str(write(tmp / 'sub', sub))], 2, 'a subsystem is a UObject'),
        ('game state in the player state slot', [str(write(tmp / 'slot', wrong_slot))], 2, 'FAIL default-class-slot'),
        ('player state without a copy', [str(write(tmp / 'copy', no_copy))], 0, 'WARN player-state-copy'),
        ('the same, strict', [str(tmp / 'copy'), '--strict'], 2, 'WARN player-state-copy'),
        ('AGameMode with a base game state', [str(write(tmp / 'family', match_mode))], 0, 'WARN game-state-family'),
        ('no headers', [str(tmp / 'empty')], 3, 'UNVERIFIED'),
        ('bad flag', ['--no-such-flag'], 1, ''),
    ]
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
    print(f'framework_check selftest: {verdict} {passed}/{len(results)}')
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
