#!/usr/bin/env python3
"""reflection_lint.py: a static lint of Unreal C++ headers and sources for the mistakes the header
tool, the compiler or the garbage collector punish. No engine is needed; nothing is compiled.

  reflection_lint.py PATH [PATH ...] [--module NAME] [--strict]
      PATH is a .h or .cpp file or a folder (searched recursively for .h and .cpp). A header and a
      .cpp with the same stem are read as a pair (the replication and constructor checks use both).
  reflection_lint.py selftest            (or --selftest)

Checks (FAIL unless marked WARN):
  generated-include  a header with UCLASS, USTRUCT, UENUM or UDELEGATE includes "<Stem>.generated.h",
                     spelt after its own file name, as its last #include; a generated include in a
                     header with no reflected type fails too (the header tool writes nothing for it)
  generated-body     every UCLASS and USTRUCT body holds GENERATED_BODY(); in a USTRUCT it comes first
                     (WARN); another GENERATED_*_BODY macro is a WARN
  prefix             a UCLASS takes the prefix of its base (A for an actor base, U for any other object
                     base); a USTRUCT starts with F; a UENUM with E; a UPROPERTY bool starts with b (WARN)
  object-pointer     a member holding an object strongly (TObjectPtr<UX>, UX*, AX*, or a container of
                     them) in a UCLASS or USTRUCT carries UPROPERTY, or the collector cannot see it; a raw
                     UX* UPROPERTY member is a WARN (TObjectPtr is preferred); TStrongObjectPtr as a
                     UPROPERTY fails; a TWeakObjectPtr as a TMap key or TSet element is a WARN (TObjectKey)
  module-api         a UCLASS or USTRUCT in a Public/ header carries <MODULE>_API (or MinimalAPI) for the
                     module the path names (WARN; --module overrides the name)
  specifier          every specifier and meta key is in the lists this script carries for its macro (WARN:
                     a name outside the list may still be valid; look it up before trusting it)
  category           a Blueprint- or editor-exposed member names a Category (WARN, this lint's rule)
  replication        a Replicated or ReplicatedUsing property needs GetLifetimeReplicatedProps in the
                     header or its .cpp (the per-property registration is unreal-replication's rep_lint)
  new-object         a .cpp creates a UX or AX with new (use NewObject, or CreateDefaultSubobject in a
                     constructor); CreateDefaultSubobject outside a constructor is a WARN
  own-header-first   a .cpp's first #include is its own header (WARN)
A line holding the comment "reflection-lint: allow" is skipped by the object-pointer check.

The last line is `reflection-lint: PASS|FAIL|UNVERIFIED <counts>`; each problem is a FAIL or WARN line
above it. `PASS 0 files` means nothing was read: it exits 3, not 0.
Exit codes: 0 no FAIL (and, with --strict, no WARN) · 2 a FAIL · 3 nothing could be read · 1 usage
error or a failed selftest. Standard library only.
"""
import argparse
import bisect
import pathlib
import re
import shutil
import sys
import tempfile

TOOL = 'reflection-lint'
BACKSLASH = chr(92)
ALLOW_MARK = 'reflection-lint: allow'

# The lists this lint carries: the documented class, property, function, struct and metadata specifiers.
# Compared without case.
CLASS_SPECIFIERS = {
    'Abstract', 'AdvancedClassDisplay', 'AutoCollapseCategories', 'AutoExpandCategories', 'Blueprintable',
    'BlueprintType', 'ClassGroup', 'CollapseCategories', 'Config', 'Const', 'ConversionRoot',
    'CustomConstructor', 'DefaultToInstanced', 'Deprecated', 'EditInlineNew', 'HideCategories', 'Intrinsic',
    'MinimalAPI', 'NoExport', 'NotBlueprintable', 'NotPlaceable', 'Placeable', 'PerObjectConfig',
    'ShowCategories', 'Transient', 'Within', 'defaultconfig',
}
PROPERTY_SPECIFIERS = {
    'AdvancedDisplay', 'AssetRegistrySearchable', 'BlueprintAssignable', 'BlueprintAuthorityOnly',
    'BlueprintCallable', 'BlueprintGetter', 'BlueprintReadOnly', 'BlueprintReadWrite', 'BlueprintSetter',
    'Category', 'Config', 'DuplicateTransient', 'EditAnywhere', 'EditDefaultsOnly', 'EditFixedSize',
    'EditInstanceOnly', 'Export', 'GlobalConfig', 'Instanced', 'Interp', 'Localized', 'Native', 'NoClear',
    'NoExport', 'NonPIEDuplicateTransient', 'NonTransactional', 'NotReplicated', 'Replicated',
    'ReplicatedUsing', 'RepRetry', 'SaveGame', 'SerializeText', 'SkipSerialization', 'SimpleDisplay',
    'TextExportTransient', 'Transient', 'VisibleAnywhere', 'VisibleDefaultsOnly', 'VisibleInstanceOnly',
}
FUNCTION_SPECIFIERS = {
    'BlueprintAuthorityOnly', 'BlueprintCallable', 'BlueprintCosmetic', 'BlueprintImplementableEvent',
    'BlueprintNativeEvent', 'BlueprintPure', 'CallInEditor', 'Category', 'Client', 'CustomThunk', 'Exec',
    'NetMulticast', 'Reliable', 'SealedEvent', 'ServiceRequest', 'ServiceResponse', 'Server', 'Unreliable',
    'WithValidation', 'Remote',
}
STRUCT_SPECIFIERS = {'Atomic', 'BlueprintType', 'NoExport'}
ENUM_SPECIFIERS = set()
UMETA_KEYS = {'DisplayName', 'Hidden', 'ToolTip'}
META_KEYS = {
    # class
    'BlueprintSpawnableComponent', 'BlueprintThreadSafe', 'ChildCannotTick', 'ChildCanTick', 'DeprecatedNode',
    'DeprecationMessage', 'DisplayName', 'DontUseGenericSpawnObject', 'ExposedAsyncProxy',
    'IgnoreCategoryKeywordsInSubclasses', 'IsBlueprintBase', 'KismetHideOverrides', 'ProhibitedInterfaces',
    'RestrictedToClasses', 'ShortToolTip', 'ShowWorldContextPin', 'UsesHierarchy', 'ToolTip', 'ScriptName',
    # property
    'AllowAbstract', 'AllowedClasses', 'AllowPreserveRatio', 'ArrayClamp', 'AssetBundles', 'BlueprintBaseOnly',
    'BlueprintCompilerGeneratedDefaults', 'ClampMin', 'ClampMax', 'ConfigHierarchyEditable', 'ContentDir',
    'DisplayAfter', 'DisplayPriority', 'DisplayThumbnail', 'EditCondition', 'EditFixedOrder', 'ExactClass',
    'ExposeFunctionCategories', 'ExposeOnSpawn', 'FilePathFilter', 'GetByRef', 'HideAlphaChannel',
    'HideViewOptions', 'InlineEditConditionToggle', 'LongPackageName', 'MakeEditWidget', 'NoGetter', 'Bitmask',
    # function
    'AdvancedDisplay', 'ArrayParm', 'ArrayTypeDependentParams', 'AutoCreateRefTerm', 'BlueprintAutocast',
    'BlueprintInternalUseOnly', 'BlueprintProtected', 'CallableWithoutWorldContext',
    'CommutativeAssociativeBinaryOperator', 'CompactNodeTitle', 'CustomStructureParam', 'DefaultToSelf',
    'DeprecatedFunction', 'DeterminesOutputType', 'DevelopmentOnly', 'ExpandEnumAsExecs', 'ForceAsFunction',
    'HidePin', 'HideSelfPin', 'InternalUseParam', 'KeyWords', 'Latent', 'LatentInfo', 'NativeBreakFunc',
    'NotBlueprintThreadSafe', 'UnsafeDuringActorConstruction', 'WorldContext',
}
SPECIFIERS = {'UCLASS': CLASS_SPECIFIERS, 'USTRUCT': STRUCT_SPECIFIERS, 'UENUM': ENUM_SPECIFIERS,
              'UPROPERTY': PROPERTY_SPECIFIERS, 'UFUNCTION': FUNCTION_SPECIFIERS}

EXPOSED_PROPERTY = {s.lower() for s in (
    'BlueprintReadOnly', 'BlueprintReadWrite', 'BlueprintAssignable', 'BlueprintCallable', 'EditAnywhere',
    'EditDefaultsOnly', 'EditInstanceOnly', 'VisibleAnywhere', 'VisibleDefaultsOnly', 'VisibleInstanceOnly')}
EXPOSED_FUNCTION = {s.lower() for s in (
    'BlueprintCallable', 'BlueprintPure', 'BlueprintImplementableEvent', 'BlueprintNativeEvent', 'CallInEditor')}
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


def module_from_path(path):
    parts = path.parts
    if 'Public' in parts:
        idx = len(parts) - 1 - parts[::-1].index('Public')
        if idx >= 1:
            return parts[idx - 1]
    return None


# ---------- the checks ----------

def lint_header(path, text, pair_text, module_override, out):
    includes, types, delegates, clean = parse_header(text)
    lines = Lines(text)
    raw_lines = text.splitlines()
    stem = path.name[:-len(path.suffix)] if path.suffix else path.name
    generated = [(o, p) for o, q, p in includes if p.endswith('.generated.h')]
    reflected = bool(types) or delegates

    def add(level, offset, rule, message):
        out.append(Finding(level, path, lines.of(offset), rule, message))

    if reflected:
        if not generated:
            add('FAIL', types[0].offset if types else 0, 'generated-include',
                f'reflected types and no #include "{stem}.generated.h"')
        else:
            off, inc = generated[-1]
            if pathlib.PurePosixPath(inc).name != f'{stem}.generated.h':
                add('FAIL', off, 'generated-include', f'includes "{inc}"; the header tool writes "{stem}.generated.h" for this file')
            if includes and includes[-1][0] != off:
                add('FAIL', includes[-1][0], 'generated-include',
                    f'#include "{includes[-1][2]}" comes after the .generated.h include, which must be last')
    elif generated:
        add('FAIL', generated[0][0], 'generated-include',
            f'includes "{generated[0][1]}" but declares no UCLASS, USTRUCT, UENUM or UDELEGATE: the header tool writes nothing for it')

    module = module_override or module_from_path(path)
    replicated = []
    for rt in types:
        if rt.macro == 'UENUM':
            if not rt.name.startswith('E'):
                add('FAIL', rt.offset, 'prefix', f'UENUM {rt.name}: an enum name starts with E')
            check_specifiers(rt.macro, rt.spec, rt.offset, add, rt.name)
            continue
        if not rt.has_body_macro:
            if rt.other_body_macro:
                add('WARN', rt.offset, 'generated-body', f'{rt.name} uses an older GENERATED_*_BODY macro; this lint checks GENERATED_BODY()')
            else:
                add('FAIL', rt.offset, 'generated-body', f'{rt.macro} {rt.name} has no GENERATED_BODY()')
        elif rt.macro == 'USTRUCT' and not rt.first_statement_is_body:
            add('WARN', rt.offset, 'generated-body', f'USTRUCT {rt.name}: GENERATED_BODY() goes first in the body')
        if rt.macro == 'USTRUCT' and not rt.name.startswith('F'):
            add('FAIL', rt.offset, 'prefix', f'USTRUCT {rt.name}: a struct name starts with F')
        if rt.macro == 'UCLASS':
            if rt.base and rt.base[:1] in 'AU' and rt.base[1:2].isupper():
                if rt.name[:1] != rt.base[:1]:
                    add('FAIL', rt.offset, 'prefix', f'UCLASS {rt.name} derives from {rt.base}: its name starts with {rt.base[:1]}')
            elif not (rt.name[:1] in 'AU' and rt.name[1:2].isupper()):
                add('FAIL', rt.offset, 'prefix', f'UCLASS {rt.name}: an object class starts with U, an actor class with A')
        check_specifiers(rt.macro, rt.spec, rt.offset, add, rt.name)
        if module and rt.macro in ('UCLASS', 'USTRUCT'):
            expected = module.upper() + '_API'
            minimal = any(n.lower() == 'minimalapi' for n, _ in parse_specifiers(rt.spec)[0])
            if rt.api is None and not minimal:
                add('WARN', rt.offset, 'module-api', f'{rt.name} is in a Public header without {expected}: other modules cannot link to it')
            elif rt.api is not None and rt.api != expected:
                add('WARN', rt.offset, 'module-api', f'{rt.name} carries {rt.api}; the module folder "{module}" gives {expected}')
        for mb in rt.members:
            check_member(rt, mb, add, raw_lines, lines, replicated)

    if replicated:
        both = clean + '\n' + (strip_comments(pair_text) if pair_text else '')
        if 'GetLifetimeReplicatedProps' not in both:
            off, name = replicated[0]
            add('FAIL', off, 'replication',
                f'{name} is replicated but neither {path.name} nor its .cpp declares or defines GetLifetimeReplicatedProps')
    return len(types)


def check_specifiers(macro, spec, offset, add, owner):
    items, meta = parse_specifiers(spec or '')
    allowed = {s.lower() for s in SPECIFIERS[macro]}
    for name, _ in items:
        if name and name.lower() not in allowed:
            add('WARN', offset, 'specifier', f'{macro} on {owner}: "{name}" is not in this lint\'s {macro} list')
    meta_allowed = {s.lower() for s in META_KEYS}
    for key, _ in meta:
        if key and key.lower() not in meta_allowed:
            add('WARN', offset, 'specifier', f'{macro} on {owner}: meta key "{key}" is not in this lint\'s meta key list')


def check_member(rt, mb, add, raw_lines, lines, replicated):
    label = f'{rt.name}::{mb.name or "?"}'
    if mb.macro:
        check_specifiers(mb.macro, mb.spec, mb.offset, add, label)
        names = {n.lower() for n, _ in parse_specifiers(mb.spec)[0]}
        exposed = EXPOSED_PROPERTY if mb.macro == 'UPROPERTY' else EXPOSED_FUNCTION
        if names & exposed and 'category' not in names:
            add('WARN', mb.offset, 'category', f'{label} is exposed without a Category (this lint asks for one)')
        if mb.macro == 'UPROPERTY':
            if 'replicated' in names or 'replicatedusing' in names:
                replicated.append((mb.offset, label))
            if mb.kind == 'property':
                if re.search(r'\bTStrongObjectPtr\s*<', mb.type):
                    add('FAIL', mb.offset, 'object-pointer', f'{label}: TStrongObjectPtr is not a UPROPERTY type')
                elif strong_object_ref(mb.type) and RAW_OBJECT_POINTER.search(remove_weak(mb.type)) \
                        and not re.search(r'\bTObjectPtr\s*<', mb.type):
                    add('WARN', mb.offset, 'object-pointer', f'{label}: a raw {mb.type.strip()} member; TObjectPtr is preferred for members')
                if re.match(r'(const\s+)?bool\b', mb.type) and not re.match(r'b[A-Z]', mb.name):
                    add('WARN', mb.offset, 'prefix', f'{label}: a bool member name starts with b')
        if mb.kind == 'property':
            check_weak_keys(mb, label, add)
        return
    if mb.kind != 'property' or mb.is_static:
        return
    check_weak_keys(mb, label, add)
    if strong_object_ref(mb.type):
        line_no = lines.of(mb.offset)
        raw = raw_lines[line_no - 1] if 0 < line_no <= len(raw_lines) else ''
        if ALLOW_MARK in raw:
            return
        add('FAIL', mb.offset, 'object-pointer',
            f'{label} holds {mb.type.strip()} without UPROPERTY: the collector does not see it, keeps nothing alive through it and never nulls it')


def remove_weak(type_text):
    t = type_text
    for name in WEAK_TEMPLATES + ('TStrongObjectPtr',):
        t = remove_template(t, name)
    return t


def check_weak_keys(mb, label, add):
    if re.search(r'\bTMap\s*<\s*TWeakObjectPtr\b', mb.type) or re.search(r'\bTSet\s*<\s*TWeakObjectPtr\b', mb.type):
        add('WARN', mb.offset, 'object-pointer', f'{label}: a TWeakObjectPtr as a TMap key or TSet element; use TObjectKey')


def lint_cpp(path, text, out):
    clean = strip_comments(text)
    lines = Lines(text)
    stem = path.name[:-len(path.suffix)]
    includes = [(m.start(), m.group(2)) for m in INCLUDE.finditer(clean)]
    if includes:
        first = pathlib.PurePosixPath(includes[0][1]).name
        if first != f'{stem}.h' and not includes[0][1].endswith('ModuleManager.h'):
            out.append(Finding('WARN', path, lines.of(includes[0][0]), 'own-header-first',
                               f'first #include is "{includes[0][1]}"; a .cpp includes "{stem}.h" first'))
    for m in re.finditer(r'\bnew\s+([UA][A-Z]\w*)\b', clean):
        out.append(Finding('FAIL', path, lines.of(m.start()), 'new-object',
                           f'new {m.group(1)}: create objects with NewObject, or CreateDefaultSubobject in a constructor'))
    for m in re.finditer(r'\bCreateDefaultSubobject\s*<', clean):
        func = enclosing_definition(clean, m.start())
        if func and func[0] != func[1]:
            out.append(Finding('WARN', path, lines.of(m.start()), 'new-object',
                               f'CreateDefaultSubobject in {func[0]}::{func[1]}: it belongs in the constructor'))


def enclosing_definition(clean, offset):
    """(Class, Function) of the out-of-line definition whose body holds offset, or None."""
    best = None
    for m in re.finditer(r'\b([A-Za-z_]\w*)\s*::\s*(~?[A-Za-z_]\w*)\s*\(', clean):
        if m.start() > offset:
            break
        close = match_close(clean, m.end() - 1, '(', ')')
        if close < 0:
            continue
        brace = clean.find('{', close)
        semi = clean.find(';', close)
        if brace < 0 or (0 <= semi < brace):
            continue
        end = match_close(clean, brace, '{', '}')
        if brace < offset < end:
            best = (m.group(1), m.group(2))
    return best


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


def run(paths, module=None, strict=False, stream=None):
    stream = stream or sys.stdout
    try:
        files = collect(paths)
        texts = {}
        for f in files:
            try:
                texts[f] = f.read_text(encoding='utf-8', errors='replace')
            except OSError as e:
                raise Harness(f'{f}: {e}') from None
    except Harness as e:
        print(f'{TOOL}: UNVERIFIED {e}', file=stream)
        return 3
    if not files:
        print(f'{TOOL}: UNVERIFIED 0 files read (no .h or .cpp under the paths given)', file=stream)
        return 3
    cpp_by_stem = {}
    for f in files:
        if f.suffix == '.cpp':
            cpp_by_stem.setdefault(f.stem, []).append(f)
    findings, ntypes = [], 0
    for f in files:
        if f.suffix == '.h':
            pair = '\n'.join(texts[c] for c in cpp_by_stem.get(f.stem, []))
            ntypes += lint_header(f, texts[f], pair, module, findings)
        else:
            lint_cpp(f, texts[f], findings)
    fails = [x for x in findings if x.level == 'FAIL']
    warns = [x for x in findings if x.level == 'WARN']
    for x in findings:
        print(x, file=stream)
    bad = bool(fails) or (strict and bool(warns))
    verdict = 'FAIL' if bad else 'PASS'
    print(f'{TOOL}: {verdict} {len(files)} files, {ntypes} reflected types, {len(fails)} failures, '
          f'{len(warns)} warnings{" (strict)" if strict else ""}', file=stream)
    return 2 if bad else 0


# ---------- selftest ----------

GOOD_KIND = '''#pragma once
#include "CoreTypes.h"
#include "ParcelKind.generated.h"

UENUM()
enum class EParcelKind : uint8
{
	Standard UMETA(DisplayName = "Standard"),
	Express UMETA(DisplayName = "Express")
};
'''

GOOD_RECORD = '''#pragma once
#include "CoreTypes.h"
#include "UObject/NameTypes.h"
#include "ParcelKind.h"
#include "ParcelRecord.generated.h"

USTRUCT(BlueprintType)
struct COURIERRUN_API FParcelRecord
{
	GENERATED_BODY()

	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Parcel")
	FName ParcelId;

	UPROPERTY(EditAnywhere, Category = "Parcel")
	EParcelKind Kind = EParcelKind::Standard;

	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Parcel", meta = (ClampMin = "0"))
	int32 Reward = 0;
};
'''

GOOD_COMPONENT_H = '''#pragma once
#include "CoreTypes.h"
#include "Components/ActorComponent.h"
#include "ParcelComponent.generated.h"

class UParcelData;

UCLASS()
class COURIERRUN_API UParcelComponent : public UActorComponent
{
	GENERATED_BODY()

public:
	UParcelComponent();

	/** A local raw pointer inside an inline body is not a member. */
	int32 CountCarried() const { UParcelData* Local = nullptr; return Local ? 1 : CarriedParcels; }

	virtual void GetLifetimeReplicatedProps(TArray<FLifetimeProperty>& OutLifetimeProps) const override;

protected:
	UPROPERTY(ReplicatedUsing = OnRep_CarriedParcels, VisibleAnywhere, Category = "Parcel")
	int32 CarriedParcels = 0;

	UPROPERTY(EditDefaultsOnly, Category = "Parcel")
	TObjectPtr<UParcelData> Data;

	UPROPERTY(EditDefaultsOnly, Category = "Parcel")
	TArray<TObjectPtr<UParcelData>> Spares;

	TWeakObjectPtr<UParcelData> LastSeen;
	TSoftObjectPtr<UParcelData> Fallback;

	UFUNCTION()
	void OnRep_CarriedParcels();
};
'''

GOOD_COMPONENT_CPP = '''#include "ParcelComponent.h"

UParcelComponent::UParcelComponent()
{
	Data = CreateDefaultSubobject<UParcelData>(TEXT("Data"));
}

void UParcelComponent::OnRep_CarriedParcels()
{
}
'''


def bad_texts():
    """Fixture texts with one mistake each; misspellings are assembled here, not written whole."""
    misspelt = 'Blueprint' + 'ReadWirte'
    return {
        'Public/NoGenerated.h': '#pragma once\n#include "CoreTypes.h"\n\nUENUM()\nenum class EParcelKind : uint8 { Standard };\n',
        'Public/LateInclude.h': '#pragma once\n#include "LateInclude.generated.h"\n#include "CoreTypes.h"\n\n'
                                'USTRUCT()\nstruct COURIERRUN_API FParcelRecord\n{\n\tGENERATED_BODY()\n};\n',
        'Public/WrongName.h': '#pragma once\n#include "ParcelRecord.generated.h"\n\nUSTRUCT()\nstruct COURIERRUN_API FParcelRecord\n{\n\tGENERATED_BODY()\n};\n',
        'Public/NoBody.h': '#pragma once\n#include "NoBody.generated.h"\n\nUSTRUCT()\nstruct COURIERRUN_API FParcelRecord\n{\n\tint32 Reward = 0;\n};\n',
        'Public/BadPrefix.h': '#pragma once\n#include "GameFramework/Actor.h"\n#include "BadPrefix.generated.h"\n\n'
                              'UCLASS()\nclass COURIERRUN_API UParcelComponent : public AActor\n{\n\tGENERATED_BODY()\n};\n',
        'Public/RawPointer.h': '#pragma once\n#include "Components/ActorComponent.h"\n#include "RawPointer.generated.h"\n\n'
                               'class UParcelData;\n\nUCLASS()\nclass COURIERRUN_API UParcelComponent : public UActorComponent\n'
                               '{\n\tGENERATED_BODY()\n\n\tUParcelData* Data = nullptr;\n'
                               '\tTArray<TObjectPtr<UParcelData>> Spares;\n'
                               '\tUParcelData* Allowed = nullptr; // ' + ALLOW_MARK + '\n};\n',
        'Public/NoApi.h': '#pragma once\n#include "UObject/Object.h"\n#include "NoApi.generated.h"\n\n'
                          'UCLASS()\nclass UParcelData : public UObject\n{\n\tGENERATED_BODY()\n};\n',
        'Public/Misspelt.h': '#pragma once\n#include "UObject/Object.h"\n#include "Misspelt.generated.h"\n\n'
                             'UCLASS()\nclass COURIERRUN_API UParcelData : public UObject\n{\n\tGENERATED_BODY()\n\n'
                             '\tUPROPERTY(EditAnywhere, ' + misspelt + ', Category = "Parcel")\n\tint32 Reward = 0;\n\n'
                             '\tUPROPERTY(EditAnywhere)\n\tint32 Weight = 0;\n};\n',
        'Public/NoRepProps.h': '#pragma once\n#include "Components/ActorComponent.h"\n#include "NoRepProps.generated.h"\n\n'
                               'UCLASS()\nclass COURIERRUN_API UParcelComponent : public UActorComponent\n{\n\tGENERATED_BODY()\n\n'
                               '\tUPROPERTY(Replicated)\n\tint32 CarriedParcels = 0;\n};\n',
        'Private/MakeWithNew.cpp': '#include "MakeWithNew.h"\n\nvoid FRouteMath::RouteLength()\n{\n\tUParcelData* P = new UParcelData();\n}\n',
    }


def selftest():
    tmp = pathlib.Path(tempfile.mkdtemp(prefix='reflection-lint-'))
    results = []

    def expect(label, cond):
        results.append(bool(cond))
        print(f'{"ok  " if cond else "FAIL"} {label}')

    class Sink:
        def __init__(self):
            self.text = ''

        def write(self, s):
            self.text += s

    def lint(paths, **kw):
        sink = Sink()
        code = run([str(p) for p in paths], stream=sink, **kw)
        return code, sink.text

    try:
        good = tmp / 'good' / 'Source' / 'CourierRun'
        (good / 'Public').mkdir(parents=True)
        (good / 'Private').mkdir(parents=True)
        (good / 'Public' / 'ParcelKind.h').write_text(GOOD_KIND, encoding='utf-8')
        (good / 'Public' / 'ParcelRecord.h').write_text(GOOD_RECORD, encoding='utf-8')
        (good / 'Public' / 'ParcelComponent.h').write_text(GOOD_COMPONENT_H, encoding='utf-8')
        (good / 'Private' / 'ParcelComponent.cpp').write_text(GOOD_COMPONENT_CPP, encoding='utf-8')
        code, text = lint([good])
        expect('clean module: exit 0 with no FAIL or WARN line', code == 0 and 'FAIL ' not in text and 'WARN ' not in text)
        expect('clean module: counts in the verdict', '4 files, 3 reflected types, 0 failures, 0 warnings' in text)

        bad = tmp / 'bad' / 'Source' / 'CourierRun'
        for rel, body in bad_texts().items():
            p = bad / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(body, encoding='utf-8')

        def one(rel, **kw):
            return lint([bad / rel], **kw)

        code, text = one('Public/NoGenerated.h')
        expect('missing .generated.h include fails', code == 2 and 'generated-include: reflected types and no' in text)
        code, text = one('Public/LateInclude.h')
        expect('.generated.h not last fails', code == 2 and 'must be last' in text)
        code, text = one('Public/WrongName.h')
        expect('.generated.h of another stem fails', code == 2 and 'writes "WrongName.generated.h"' in text)
        code, text = one('Public/NoBody.h')
        expect('USTRUCT without GENERATED_BODY fails', code == 2 and 'has no GENERATED_BODY()' in text)
        code, text = one('Public/BadPrefix.h')
        expect('U prefix on an actor class fails', code == 2 and 'its name starts with A' in text)
        code, text = one('Public/RawPointer.h')
        expect('raw and TObjectPtr members without UPROPERTY fail, the allow mark skips one',
               code == 2 and text.count('object-pointer') == 2 and 'Allowed' not in text)
        code, text = one('Public/NoApi.h')
        expect('Public class without the module API macro warns, exit 0', code == 0 and 'COURIERRUN_API' in text and 'WARN' in text)
        code, text = one('Public/NoApi.h', strict=True)
        expect('--strict turns that warning into exit 2', code == 2 and '(strict)' in text)
        code, text = one('Public/Misspelt.h')
        expect('misspelt specifier and a missing Category warn',
               code == 0 and 'ReadWirte' in text and 'without a Category' in text)
        code, text = one('Public/NoRepProps.h')
        expect('replicated property without GetLifetimeReplicatedProps fails', code == 2 and 'GetLifetimeReplicatedProps' in text)
        code, text = one('Private/MakeWithNew.cpp')
        expect('new on a UObject type fails', code == 2 and 'new-object: new UParcelData' in text)
        code, text = lint([tmp / 'empty-does-not-exist'])
        expect('a missing path is UNVERIFIED, exit 3', code == 3 and 'UNVERIFIED' in text)
        empty = tmp / 'empty'
        empty.mkdir()
        code, text = lint([empty])
        expect('a folder with no sources is UNVERIFIED, exit 3', code == 3 and '0 files read' in text)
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
    ap.add_argument('--module', help='module name for the API macro check (default: the folder above Public/)')
    ap.add_argument('--strict', action='store_true', help='a WARN fails too (exit 2)')
    a = ap.parse_args()
    return run(a.paths, module=a.module, strict=a.strict)


if __name__ == '__main__':
    sys.exit(main())
