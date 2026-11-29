#!/usr/bin/env python3
"""bp_surface.py: report the Blueprint surface of Unreal C++ classes (every function and property a
Blueprint can call, read, write or implement, with its specifiers) and the surface rules broken.
No engine is needed; nothing is compiled.

  bp_surface.py PATH [PATH ...] [--json OUT] [--strict]
      PATH is a .h or .cpp file or a folder (searched recursively). Every .cpp read is searched for
      the out-of-line definitions the event rules need, so pass the Private/ folder too.
  bp_surface.py selftest                 (or --selftest)

Each exposed member is a SURFACE line: `SURFACE <Class>::<Member> <function|property> <access> <specifiers>`.
Rules (FAIL unless marked WARN):
  native-event-body   a BlueprintNativeEvent needs <Name>_Implementation defined in a .cpp; with no .cpp
                      read the rule is not checked and the verdict line says so
  generated-defines   a BlueprintNativeEvent or BlueprintImplementableEvent defined under its own name in a
                      .cpp: the event's own name is left to the generated code; the body goes in
                      <Name>_Implementation (native) or in the Blueprint (implementable)
  pure-not-const      a BlueprintPure function that is not const (WARN)
  callable-const      a const BlueprintCallable function shows as pure; add BlueprintPure=false to keep it
                      on the execution line (WARN)
  private-exposed     a Blueprint-exposed member in a private section (WARN, this skill's rule: keep the
                      surface public or protected)
  hard-reference      a data asset property that holds an object strongly (TObjectPtr or a raw pointer):
                      loading the data asset loads it too; TSoftObjectPtr defers it (WARN)
  not-blueprintable   a class with Blueprint events that no Blueprint may subclass: NotBlueprintable, or a
                      direct UObject child without Blueprintable (WARN)
  blueprint-only-flag BlueprintAuthorityOnly or BlueprintCosmetic on a function no Blueprint can call or
                      implement (WARN, this skill's rule: they belong on the Blueprint surface)

--json OUT writes the surface as plain JSON ({"classes": [...]}, no schema stamp).
The last line is `bp-surface: PASS|FAIL|UNVERIFIED <counts>`. `0 classes` means no reflected class was found.
Exit codes: 0 no FAIL (and, with --strict, no WARN) · 2 a FAIL · 3 nothing could be read · 1 usage error or
a failed selftest. Standard library only.
"""
import argparse
import bisect
import json
import pathlib
import re
import shutil
import sys
import tempfile

TOOL = 'bp-surface'
BACKSLASH = chr(92)

BLUEPRINT_FUNCTION = {'blueprintcallable', 'blueprintpure', 'blueprintimplementableevent', 'blueprintnativeevent'}
BLUEPRINT_PROPERTY = {'blueprintreadonly', 'blueprintreadwrite', 'blueprintassignable', 'blueprintcallable'}
EDITOR_PROPERTY = {'editanywhere', 'editdefaultsonly', 'editinstanceonly', 'visibleanywhere',
                   'visibledefaultsonly', 'visibleinstanceonly'}
DATA_ASSET_BASES = {'UDataAsset', 'UPrimaryDataAsset'}
WEAK_TEMPLATES = ('TWeakObjectPtr', 'TSoftObjectPtr', 'TSoftClassPtr', 'TSubclassOf')

TYPE_MACRO = re.compile(r'\b(UCLASS|USTRUCT|UENUM)\s*\(')
DELEGATE_MACRO = re.compile(r'\bUDELEGATE\s*\(')
MEMBER_MACRO = re.compile(r'^(UPROPERTY|UFUNCTION)\s*\(')
INCLUDE = re.compile(r'^[ \t]*#[ \t]*include[ \t]*([<"])([^>"]+)[>"]', re.M)
ACCESS = re.compile(r'\b(public|protected|private)\s*:(?!:)')
BODY_MACRO = re.compile(r'\bGENERATED_BODY\s*\(\s*\)')
OTHER_BODY_MACRO = re.compile(r'\bGENERATED_[A-Z]+_BODY\s*\([^)]*\)')
RAW_OBJECT_POINTER = re.compile(r'\b[UA][A-Z]\w*\s*(?:const\s*)?\*')
FUNC_BODY_TAIL = re.compile(r'\)\s*(?:const|override|final|noexcept|\s)*$')


class Harness(Exception):
    pass


class Finding:
    def __init__(self, level, path, line, rule, message):
        self.level, self.path, self.line, self.rule, self.message = level, path, line, rule, message

    def __str__(self):
        return f'{self.level} {self.path}:{self.line}: {self.rule}: {self.message}'


# ---------- C++ text helpers ----------

def strip_comments(text):
    """Blank out comments, keeping every offset and newline; string and char literals are kept."""
    out, i, n = [], 0, len(text)
    while i < n:
        c = text[i]
        if c == '/' and i + 1 < n and text[i + 1] == '/':
            j = text.find('\n', i)
            j = n if j < 0 else j
            out.append(' ' * (j - i))
            i = j
        elif c == '/' and i + 1 < n and text[i + 1] == '*':
            j = text.find('*/', i + 2)
            j = n if j < 0 else j + 2
            out.append(''.join('\n' if ch == '\n' else ' ' for ch in text[i:j]))
            i = j
        elif c in '"\'':
            j = i + 1
            while j < n and text[j] != c and text[j] != '\n':
                j += 2 if text[j] == BACKSLASH else 1
            out.append(text[i:j + 1])
            i = j + 1
        else:
            out.append(c)
            i += 1
    return ''.join(out)


def match_close(text, i, open_ch, close_ch):
    """Index of the bracket closing the one at text[i], or -1."""
    depth, n = 0, len(text)
    j = i
    while j < n:
        c = text[j]
        if c in '"\'':
            k = j + 1
            while k < n and text[k] != c and text[k] != '\n':
                k += 2 if text[k] == BACKSLASH else 1
            j = k + 1
            continue
        if c == open_ch:
            depth += 1
        elif c == close_ch:
            depth -= 1
            if depth == 0:
                return j
        j += 1
    return -1


def split_top(text, sep=','):
    """Split on sep outside (), <>, {} and quotes."""
    parts, depth, cur, quote = [], 0, [], None
    for ch in text:
        if quote:
            cur.append(ch)
            if ch == quote:
                quote = None
            continue
        if ch in '"\'':
            quote = ch
        elif ch in '(<{':
            depth += 1
        elif ch in ')>}':
            depth -= 1
        elif ch == sep and depth == 0:
            parts.append(''.join(cur))
            cur = []
            continue
        cur.append(ch)
    parts.append(''.join(cur))
    return [p.strip() for p in parts if p.strip()]


def remove_template(text, name):
    """Drop every name<...> span from a type string."""
    while True:
        m = re.search(r'\b' + name + r'\s*<', text)
        if not m:
            return text
        start = m.end() - 1
        end = match_close(text, start, '<', '>')
        if end < 0:
            return text[:m.start()]
        text = text[:m.start()] + text[end + 1:]


class Lines:
    def __init__(self, text):
        self.starts = [0] + [m.end() for m in re.finditer(r'\n', text)]

    def of(self, offset):
        return bisect.bisect_right(self.starts, offset)


def parse_specifiers(spec_text):
    """[(name, value)] for the top level, plus [(key, value)] inside meta=(...)."""
    items, meta = [], []
    for part in split_top(spec_text):
        name, _, value = part.partition('=')
        name, value = name.strip(), value.strip()
        if name.lower() == 'meta':
            inner = value.strip()
            if inner.startswith('(') and inner.endswith(')'):
                inner = inner[1:-1]
            for m in split_top(inner):
                key, _, mval = m.partition('=')
                meta.append((key.strip(), mval.strip()))
        else:
            items.append((name, value))
    return items, meta


def flatten_body(body):
    """Blank nested blocks of a class body (same length): a function body becomes ';' plus blanks,
    any other block keeps its braces with a blank inside."""
    out = list(body)
    i, n = 0, len(body)
    while i < n:
        c = body[i]
        if c in '"\'':
            j = match_close_quote(body, i)
            i = j + 1
            continue
        if c == '{':
            j = match_close(body, i, '{', '}')
            if j < 0:
                j = n - 1
            head = body[max(0, i - 200):i]
            is_function = bool(FUNC_BODY_TAIL.search(head)) or bool(re.search(r'\)\s*:\s*[^;{}]*$', head))
            for k in range(i, j + 1):
                if body[k] != '\n':
                    out[k] = ' '
            if is_function:
                out[i] = ';'
            else:
                out[i], out[j] = '{', '}'
            i = j + 1
            continue
        i += 1
    return ''.join(out)


def match_close_quote(text, i):
    q, j, n = text[i], i + 1, len(text)
    while j < n and text[j] != q and text[j] != '\n':
        j += 2 if text[j] == BACKSLASH else 1
    return j


def statements(flat, base_offset, default_access):
    """Yield (offset, text, access) for each depth-0 statement of a flattened class body."""
    marks = []
    chars = list(flat)

    def blank(m, tag):
        marks.append((m.start(), tag))
        for k in range(m.start(), m.end()):
            if chars[k] != '\n':
                chars[k] = ' '
        chars[m.start()] = ';'

    for m in ACCESS.finditer(flat):
        blank(m, m.group(1))
    for m in BODY_MACRO.finditer(flat):
        blank(m, '@body')
    for m in OTHER_BODY_MACRO.finditer(flat):
        blank(m, '@otherbody')
    text = ''.join(chars)
    marks.sort()
    access = default_access
    start = 0
    mi = 0
    for i, ch in enumerate(text + ';'):
        if ch == ';':
            piece = text[start:i]
            stripped = piece.strip()
            if stripped:
                lead = len(piece) - len(piece.lstrip())
                yield base_offset + start + lead, stripped, access
            while mi < len(marks) and marks[mi][0] <= i:
                tag = marks[mi][1]
                if not tag.startswith('@'):
                    access = tag
                mi += 1
            start = i + 1


class Member:
    def __init__(self, offset, macro, spec, decl, access):
        self.offset, self.macro, self.spec, self.decl, self.access = offset, macro, spec, decl, access
        self.kind, self.name, self.type, self.is_const, self.is_static = 'other', '', '', False, False
        self.classify()

    def classify(self):
        d = self.decl
        if re.match(r'(friend|using|typedef|static_assert|template|enum|union|operator)\b', d):
            return
        if re.match(r'(class|struct)\b', d) and not re.search(r'[*<]', d):
            return
        if re.match(r'[A-Z][A-Z0-9]*_\w*\s*\(', d):
            return
        paren = top_level_index(d, '(')
        equal = top_level_index(d, '=')
        if paren >= 0 and (equal < 0 or paren < equal):
            m = re.search(r'(~?[A-Za-z_]\w*)\s*$', d[:paren])
            self.kind = 'function'
            self.name = m.group(1) if m else ''
            close = match_close(d, paren, '(', ')')
            tail = d[close + 1:] if close >= 0 else ''
            self.is_const = bool(re.match(r'\s*const\b', tail))
            self.is_static = bool(re.match(r'(static\s|.*\sstatic\s)', d[:paren]))
            return
        core = d[:equal] if equal >= 0 else d
        core = re.sub(r'\{[^{}]*\}\s*$', '', core)
        core = re.sub(r':\s*\d+\s*$', '', core)
        core = re.sub(r'\[[^\]]*\]\s*$', '', core).strip()
        m = re.search(r'([A-Za-z_]\w*)\s*$', core)
        if not m:
            return
        self.kind = 'property'
        self.name = m.group(1)
        typ = core[:m.start()].strip()
        self.is_static = bool(re.match(r'static\b', typ))
        typ = re.sub(r'^(?:(?:static|mutable|inline|constexpr|class|struct)\s+)+', '', typ)
        self.type = typ


def top_level_index(text, ch):
    depth = 0
    for i, c in enumerate(text):
        if c in '<([{':
            if c == ch and depth == 0:
                return i
            depth += 1
        elif c in '>)]}':
            depth -= 1
        elif c == ch and depth == 0:
            return i
    return -1


class ReflectedType:
    def __init__(self, macro, offset, spec, keyword, name, api, base, body_start, body_end):
        self.macro, self.offset, self.spec, self.keyword = macro, offset, spec, keyword
        self.name, self.api, self.base = name, api, base
        self.body_start, self.body_end = body_start, body_end
        self.members, self.has_body_macro, self.other_body_macro = [], False, False
        self.first_statement_is_body = None


def parse_header(text):
    """(includes [(offset, quote, path)], reflected types, delegates found, clean text)."""
    clean = strip_comments(text)
    includes = [(m.start(), m.group(1), m.group(2)) for m in INCLUDE.finditer(clean)]
    types = []
    for m in TYPE_MACRO.finditer(clean):
        macro = m.group(1)
        open_at = m.end() - 1
        close = match_close(clean, open_at, '(', ')')
        if close < 0:
            continue
        spec = clean[open_at + 1:close]
        rest_at = close + 1
        brace = clean.find('{', rest_at)
        semi = clean.find(';', rest_at)
        if brace < 0 or (0 <= semi < brace):
            continue
        decl = ' '.join(clean[rest_at:brace].split())
        if macro == 'UENUM':
            dm = re.match(r'enum\s+(?:class\s+|struct\s+)?([A-Za-z_]\w*)', decl)
            if not dm:
                continue
            types.append(ReflectedType(macro, m.start(), spec, 'enum', dm.group(1), None, None, brace, brace))
            continue
        dm = re.match(r'(class|struct)\s+(.*?)\s*(?::\s*(.*))?$', decl)
        if not dm:
            continue
        keyword, head, bases = dm.group(1), dm.group(2), dm.group(3) or ''
        tokens = [t for t in head.split() if t != 'final']
        if not tokens:
            continue
        name = tokens[-1]
        api = next((t for t in tokens[:-1] if t.endswith('_API')), None)
        base = None
        if bases:
            first = split_top(bases)[0] if split_top(bases) else ''
            first = re.sub(r'\b(public|protected|private|virtual)\b', '', first).strip()
            base = first.split('<')[0].strip() or None
        end = match_close(clean, brace, '{', '}')
        if end < 0:
            end = len(clean) - 1
        rt = ReflectedType(macro, m.start(), spec, keyword, name, api, base, brace + 1, end)
        body = clean[brace + 1:end]
        flat = flatten_body(body)
        rt.has_body_macro = bool(BODY_MACRO.search(flat))
        rt.other_body_macro = bool(OTHER_BODY_MACRO.search(flat))
        first = re.match(r'\s*(\S+)', flat)
        rt.first_statement_is_body = bool(first and first.group(1).startswith('GENERATED_BODY'))
        default_access = 'private' if keyword == 'class' else 'public'
        for off, stmt, access in statements(flat, brace + 1, default_access):
            mm = MEMBER_MACRO.match(stmt)
            if mm:
                p_open = mm.end() - 1
                p_close = match_close(stmt, p_open, '(', ')')
                if p_close < 0:
                    continue
                rt.members.append(Member(off, mm.group(1), stmt[p_open + 1:p_close],
                                         stmt[p_close + 1:].strip(), access))
            else:
                rt.members.append(Member(off, None, None, stmt, access))
        types.append(rt)
    delegates = bool(DELEGATE_MACRO.search(clean))
    return includes, types, delegates, clean


def strong_object_ref(type_text):
    t = type_text
    for name in WEAK_TEMPLATES:
        t = remove_template(t, name)
    t = remove_template(t, 'TStrongObjectPtr')
    return bool(re.search(r'\bTObjectPtr\s*<', t) or RAW_OBJECT_POINTER.search(t))


# ---------- the surface and its rules ----------

def spec_names(spec):
    items, _ = parse_specifiers(spec or '')
    return {n.lower(): v for n, v in items}


def defined_in(cpp_clean, cls, name):
    """True when some .cpp text defines cls::name out of line (a body follows the parameter list)."""
    for text in cpp_clean:
        for m in re.finditer(r'\b' + re.escape(cls) + r'\s*::\s*' + re.escape(name) + r'\s*\(', text):
            close = match_close(text, m.end() - 1, '(', ')')
            if close < 0:
                continue
            brace = text.find('{', close)
            semi = text.find(';', close)
            if brace >= 0 and (semi < 0 or brace < semi):
                return True
    return False


def surface_of(path, text, cpp_clean, out, classes):
    _, types, _, _ = parse_header(text)
    lines = Lines(text)
    for rt in types:
        if rt.macro != 'UCLASS':
            continue
        cls_spec = spec_names(rt.spec)
        entry = {'class': rt.name, 'base': rt.base, 'file': str(path), 'line': lines.of(rt.offset),
                 'specifiers': sorted(cls_spec), 'members': []}
        has_events = False
        for mb in rt.members:
            if not mb.macro or not mb.name:
                continue
            names = spec_names(mb.spec)
            line = lines.of(mb.offset)

            def add(level, rule, message):
                out.append(Finding(level, path, line, rule, f'{rt.name}::{mb.name}: {message}'))

            if mb.macro == 'UFUNCTION' and mb.kind == 'function':
                exposed = bool(names.keys() & BLUEPRINT_FUNCTION)
                if exposed:
                    entry['members'].append({'name': mb.name, 'kind': 'function', 'access': mb.access,
                                             'const': mb.is_const, 'specifiers': mb.spec.strip(), 'line': line})
                native = 'blueprintnativeevent' in names
                implementable = 'blueprintimplementableevent' in names
                if native or implementable:
                    has_events = True
                    if cpp_clean and defined_in(cpp_clean, rt.name, mb.name):
                        add('FAIL', 'generated-defines',
                            f'defined under its own name in a .cpp; leave that name to the generated code '
                            f'({"put the body in " + mb.name + "_Implementation" if native else "a Blueprint implements it"})')
                if native and cpp_clean is not None and cpp_clean and not defined_in(cpp_clean, rt.name, mb.name + '_Implementation'):
                    add('FAIL', 'native-event-body', f'BlueprintNativeEvent with no {rt.name}::{mb.name}_Implementation in the .cpp files read')
                if 'blueprintpure' in names and names['blueprintpure'].lower() != 'false' and not mb.is_const:
                    add('WARN', 'pure-not-const', 'BlueprintPure but not const: a pure node should not change state')
                if 'blueprintcallable' in names and 'blueprintpure' not in names and mb.is_const:
                    add('WARN', 'callable-const', 'const BlueprintCallable shows as pure; add BlueprintPure=false to keep it on the execution line')
                if exposed and mb.access == 'private':
                    add('WARN', 'private-exposed', 'Blueprint-exposed function in a private section')
                if not exposed and ('blueprintauthorityonly' in names or 'blueprintcosmetic' in names):
                    add('WARN', 'blueprint-only-flag', 'BlueprintAuthorityOnly or BlueprintCosmetic on a function no Blueprint can call or implement')
            elif mb.macro == 'UPROPERTY' and mb.kind == 'property':
                bp = bool(names.keys() & BLUEPRINT_PROPERTY)
                ed = bool(names.keys() & EDITOR_PROPERTY)
                if bp or ed:
                    entry['members'].append({'name': mb.name, 'kind': 'property', 'access': mb.access,
                                             'type': mb.type, 'specifiers': mb.spec.strip(), 'line': line})
                if bp and mb.access == 'private':
                    add('WARN', 'private-exposed', 'Blueprint-exposed property in a private section')
                if rt.base in DATA_ASSET_BASES and strong_object_ref(mb.type):
                    add('WARN', 'hard-reference', f'{mb.type.strip()} is a hard reference: loading the data asset loads it; TSoftObjectPtr defers it')
        if has_events:
            line = lines.of(rt.offset)
            if 'notblueprintable' in cls_spec:
                out.append(Finding('WARN', path, line, 'not-blueprintable', f'{rt.name} declares Blueprint events but is NotBlueprintable'))
            elif rt.base == 'UObject' and 'blueprintable' not in cls_spec:
                out.append(Finding('WARN', path, line, 'not-blueprintable',
                                   f'{rt.name} declares Blueprint events; a direct UObject child needs Blueprintable for a Blueprint to implement them'))
        classes.append(entry)


def collect(paths):
    files = []
    for p in paths:
        p = pathlib.Path(p)
        if p.is_dir():
            files += sorted(f for f in p.rglob('*') if f.is_file() and f.suffix in ('.h', '.cpp'))
        elif p.is_file():
            if p.suffix not in ('.h', '.cpp'):
                raise Harness(f'{p}: not a .h or .cpp file')
            files.append(p)
        else:
            raise Harness(f'{p}: no such file or directory')
    return files


def run(paths, json_out=None, strict=False, stream=None):
    stream = stream or sys.stdout
    try:
        files = collect(paths)
        texts = {f: f.read_text(encoding='utf-8', errors='replace') for f in files}
    except Harness as e:
        print(f'{TOOL}: UNVERIFIED {e}', file=stream)
        return 3
    except OSError as e:
        print(f'{TOOL}: UNVERIFIED {e}', file=stream)
        return 3
    headers = [f for f in files if f.suffix == '.h']
    if not headers:
        print(f'{TOOL}: UNVERIFIED 0 headers read (no .h under the paths given)', file=stream)
        return 3
    cpp_clean = [strip_comments(texts[f]) for f in files if f.suffix == '.cpp']
    findings, classes = [], []
    for f in headers:
        surface_of(f, texts[f], cpp_clean, findings, classes)
    for c in classes:
        for m in c['members']:
            print(f'SURFACE {c["class"]}::{m["name"]} {m["kind"]} {m["access"]} {m["specifiers"]}', file=stream)
    for x in findings:
        print(x, file=stream)
    if json_out:
        try:
            pathlib.Path(json_out).write_text(json.dumps({'classes': classes}, indent=2) + '\n', encoding='utf-8')
        except OSError as e:
            print(f'{TOOL}: UNVERIFIED cannot write {json_out}: {e}', file=stream)
            return 3
    fails = [x for x in findings if x.level == 'FAIL']
    warns = [x for x in findings if x.level == 'WARN']
    nfunc = sum(1 for c in classes for m in c['members'] if m['kind'] == 'function')
    nprop = sum(1 for c in classes for m in c['members'] if m['kind'] == 'property')
    bad = bool(fails) or (strict and bool(warns))
    note = '' if cpp_clean else '; no .cpp read, so native-event-body and generated-defines were not checked'
    print(f'{TOOL}: {"FAIL" if bad else "PASS"} {len(classes)} classes, {nfunc} functions and {nprop} properties exposed, '
          f'{len(fails)} failures, {len(warns)} warnings{" (strict)" if strict else ""}{note}', file=stream)
    return 2 if bad else 0


# ---------- selftest ----------

SENTRY_H = '''#pragma once
#include "CoreTypes.h"
#include "GameFramework/Actor.h"
#include "Sentry.generated.h"

class APawn;

UCLASS(Blueprintable)
class COURIERRUN_API ASentry : public AActor
{
	GENERATED_BODY()

public:
	UFUNCTION(BlueprintCallable, BlueprintAuthorityOnly, Category = "Sentry")
	void ReportCourier(APawn* Courier);

	UFUNCTION(BlueprintPure, Category = "Sentry")
	bool IsAlerted() const;

	UFUNCTION(BlueprintNativeEvent, Category = "Sentry")
	void OnCourierSpotted(APawn* Courier);

	UFUNCTION(BlueprintImplementableEvent, Category = "Sentry")
	void OnAlertRaised(int32 NewAlertLevel);

protected:
	virtual void OnCourierSpotted_Implementation(APawn* Courier);

	UPROPERTY(EditDefaultsOnly, BlueprintReadOnly, Category = "Sentry", meta = (ClampMin = "1"))
	int32 AlarmThreshold = 3;

	UPROPERTY(VisibleInstanceOnly, BlueprintReadOnly, Category = "Sentry")
	int32 AlertLevel = 0;
};
'''

SENTRY_CPP = '''#include "Sentry.h"

void ASentry::ReportCourier(APawn* Courier)
{
	if (Courier == nullptr || !HasAuthority())
	{
		return;
	}
	OnCourierSpotted(Courier);
}

bool ASentry::IsAlerted() const
{
	return AlertLevel >= AlarmThreshold;
}

void ASentry::OnCourierSpotted_Implementation(APawn* Courier)
{
	++AlertLevel;
	OnAlertRaised(AlertLevel);
}
'''

PARCEL_DATA_H = '''#pragma once
#include "CoreTypes.h"
#include "Engine/DataAsset.h"
#include "UObject/SoftObjectPtr.h"
#include "ParcelData.generated.h"

class UStaticMesh;

UCLASS(BlueprintType)
class COURIERRUN_API UParcelData : public UDataAsset
{
	GENERATED_BODY()

public:
	UPROPERTY(EditDefaultsOnly, BlueprintReadOnly, Category = "Parcel")
	TSoftObjectPtr<UStaticMesh> Mesh;
};
'''


def selftest():
    tmp = pathlib.Path(tempfile.mkdtemp(prefix='bp-surface-'))
    results = []

    def expect(label, cond):
        results.append(bool(cond))
        print(f'{"ok  " if cond else "FAIL"} {label}')

    class Sink:
        def __init__(self):
            self.text = ''

        def write(self, s):
            self.text += s

    def surface(paths, **kw):
        sink = Sink()
        code = run([str(p) for p in paths], stream=sink, **kw)
        return code, sink.text

    def project(name, files):
        root = tmp / name
        for rel, body in files.items():
            p = root / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(body, encoding='utf-8')
        return root

    try:
        good = project('good', {'Public/Sentry.h': SENTRY_H, 'Private/Sentry.cpp': SENTRY_CPP,
                                'Public/ParcelData.h': PARCEL_DATA_H})
        out_json = tmp / 'surface.json'
        code, text = surface([good], json_out=str(out_json))
        expect('the sentry and the data asset pass', code == 0 and 'FAIL ' not in text and 'WARN ' not in text)
        expect('the surface lists 4 functions and 3 properties',
               '2 classes, 4 functions and 3 properties exposed' in text and 'SURFACE ASentry::OnAlertRaised function public' in text)
        data = json.loads(out_json.read_text(encoding='utf-8'))
        expect('--json writes the classes without a schema stamp',
               'schema' not in data and {c['class'] for c in data['classes']} == {'ASentry', 'UParcelData'})

        no_impl = SENTRY_CPP.replace('void ASentry::OnCourierSpotted_Implementation(APawn* Courier)\n{\n\t++AlertLevel;\n\tOnAlertRaised(AlertLevel);\n}\n', '')
        code, text = surface([project('noimpl', {'Public/Sentry.h': SENTRY_H, 'Private/Sentry.cpp': no_impl})])
        expect('a native event without _Implementation fails', code == 2 and 'native-event-body' in text)

        defined = SENTRY_CPP + '\nvoid ASentry::OnAlertRaised(int32 NewAlertLevel)\n{\n}\n'
        code, text = surface([project('defined', {'Public/Sentry.h': SENTRY_H, 'Private/Sentry.cpp': defined})])
        expect('an implementable event defined in C++ fails', code == 2 and 'generated-defines' in text and 'OnAlertRaised' in text)

        code, text = surface([project('headeronly', {'Public/Sentry.h': SENTRY_H})])
        expect('with no .cpp the event rules are reported as not checked', code == 0 and 'were not checked' in text)

        loose = SENTRY_H.replace('bool IsAlerted() const;', 'bool IsAlerted();').replace(
            'protected:\n\tvirtual', 'private:\n\tvirtual')
        code, text = surface([project('loose', {'Public/Sentry.h': loose, 'Private/Sentry.cpp': SENTRY_CPP})])
        expect('pure without const and private exposed properties warn, exit 0',
               code == 0 and 'pure-not-const' in text and text.count('private-exposed') == 2)
        code, text = surface([project('loose2', {'Public/Sentry.h': loose, 'Private/Sentry.cpp': SENTRY_CPP})], strict=True)
        expect('--strict makes those warnings exit 2', code == 2)

        hard = PARCEL_DATA_H.replace('TSoftObjectPtr<UStaticMesh> Mesh;', 'TObjectPtr<UStaticMesh> Mesh;')
        code, text = surface([project('hard', {'Public/ParcelData.h': hard})])
        expect('a hard mesh reference in a data asset warns', code == 0 and 'hard-reference' in text)

        code, text = surface([tmp / 'nothing-here'])
        expect('a missing path is UNVERIFIED, exit 3', code == 3)
        code, text = surface([project('cpponly', {'Private/Sentry.cpp': SENTRY_CPP})])
        expect('no header is UNVERIFIED, exit 3', code == 3 and '0 headers read' in text)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    ok = all(results)
    print(f'{TOOL} selftest: {"PASS" if ok else "FAIL"} {sum(results)}/{len(results)}')
    return 0 if ok else 1


class UsageParser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        self.exit(1, f'{self.prog}: error: {message}\n')


def main():
    if len(sys.argv) > 1 and sys.argv[1] in ('selftest', '--selftest'):
        return selftest()
    ap = UsageParser(description=__doc__.split('\n')[0])
    ap.add_argument('paths', nargs='+', help='.h and .cpp files or folders')
    ap.add_argument('--json', dest='json_out', metavar='OUT', help='write the surface as JSON to OUT')
    ap.add_argument('--strict', action='store_true', help='a WARN fails too (exit 2)')
    a = ap.parse_args()
    return run(a.paths, json_out=a.json_out, strict=a.strict)


if __name__ == '__main__':
    sys.exit(main())
