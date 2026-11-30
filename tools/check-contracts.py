#!/usr/bin/env python3
"""Check the data contracts: what one skill writes and another reads, and what the docs promise.

Five checks, each over the whole repository:

  outputs    every selftest that hands off a sample (prints `selftest-output: PATH`; a script with
             several rows, such as a Blender twin, through at least one of them) runs, and
             each sample validates against schemas/<name>-<major>.json, picked by its `schema`
             stamp (`frames/1` -> frames-1.json). A `.jsonl` timeline is validated line by line,
             plus the file rules: the meta line first, at most one end line and only last, and
             end.samples equal to the number of samples. A `.npz` (motion-samples/1 as
             contact_bake writes it: positions, names, fps, optional contacts, reading_joints,
             reading_names and a JSON `meta`) is rebuilt as motion_metrics reads it, its array
             shapes checked, and validated the same way. Fenced JSON examples in plugins/*/skills/**/*.md
             that carry a known stamp are validated the same way. Rows whose dependencies are
             missing print SKIP, as in tools/run-selftests.py, whose table this reuses.
  flags      each long flag in a documented command line (`scripts/....py --flag` inside a code
             block in plugins/*/skills/**/*.md) is a string the script's source defines; each documented
             `-executeMethod Ns.Class.Method` names a `static void|int|Task Method(` in a class
             of that name, in shipped C# under a plugin's skills/ or in a C# block of the docs.
  deps       a skill script that reaches into another skill (a path built from the other skill's
             name, `skills/B/...` or `../B/...`) is declared in tools/cross-skill-deps.txt, and
             every path declared there exists. The two skills must be in the same plugin: an
             edge across plugins fails, declared or not, since a plugin installs without the others.
  versions   every token in VERSIONS.md's Token column names a value a skill may carry for that
             key; every occurrence of a tracked key in the plugins' skills (a package pin, a package version
             in a table row or next to the name, a targetSdkVersion/minSdkVersion assignment)
             carries one of those values.
  unity-cli  each `unity` CLI invocation in the unity engine plugin, tools/unity*.sh and
             tools/shared-blocks/unity* (fenced and inline code, shell, YAML and Python lines,
             argv lists in Python, and code comments that begin with one)
             names a command path and options that tools/data/unity-cli-commands.json lists for
             it (global options anywhere, -V/--version only before the verb). Words after a bare
             `--` go to the Editor and are not checked; after `unity command` only the options
             before the Pipeline command's name are. The manifest is rebuilt from the CLI by
             tools/refresh-unity-cli-manifest.py; UNITY_CLI_ALLOW lists deliberate exceptions.
             A full run also scans tools/fixtures/unity-cli/: good/ must pass, and bad/ must
             fail on exactly the planted lines in UNITY_CLI_PLANTED.

  python3 tools/check-contracts.py                 # all five
  python3 tools/check-contracts.py --only flags    # one check (repeatable)
  python3 tools/check-contracts.py --blender PATH  # also the selftests that run inside Blender
  python3 tools/check-contracts.py --only unity-cli --unity-cli-path FILE   # scan one file or folder

Needs jsonschema for `outputs` (pip install jsonschema), and numpy for a `.npz` sample; the other
checks are standard library.
Skills never import a validator: this file is the only place schemas are enforced.

Exit codes: 0 every check held; 2 a contract was violated; 3 harness error (a selftest that
should hand off a sample failed or wrote nothing, an unreadable schema, jsonschema missing);
1 usage error.
"""
import argparse
import ast
import importlib.util
import json
import os
import pathlib
import re
import shlex
import sys
import tempfile

import plugins

ROOT = pathlib.Path(__file__).resolve().parent.parent
SCHEMAS = ROOT / 'schemas'
DEPS_FILE = ROOT / 'tools' / 'cross-skill-deps.txt'
VERSIONS = ROOT / 'VERSIONS.md'
CHECKS = ('outputs', 'flags', 'deps', 'versions', 'unity-cli')

# A selftest that hands off a sample says so in its source.
HANDS_OFF = re.compile(r'selftest-output|contract_sample\(|contract_out\(')
OUTPUT_LINE = re.compile(r'^selftest-output:\s*(.+?)\s*$', re.M)
# A sample whose file name ends in one of these must carry that stamp (what its writer emits now).
SUFFIX_STAMP = {'.frames.json': 'frames/1', '.gate.json': 'gate/1', '.timeline.jsonl': 'timeline/1',
                '.secondary.json': 'secondary/2', '.parts.json': 'parts/1',
                '.rig2d.json': 'rig2d/1', '.skeleton.json': 'skeleton/1',
                '.role-map.json': 'role-map/1', '.bone-names.json': 'bone-names/1',
                '.unity-human-map.json': 'unity-human-map/1',
                '.motion-samples.json': 'motion-samples/1', '.motion-samples.npz': 'motion-samples/1',
                '.review.json': 'review/1'}


class Report:
    def __init__(self):
        self.violations, self.harness = [], []

    def bad(self, msg):
        self.violations.append(msg)
        print(f'FAIL {msg}')

    def broken(self, msg):
        self.harness.append(msg)
        print(f'ERROR {msg}')


def rel(p: pathlib.Path) -> str:
    try:
        return p.resolve().relative_to(ROOT).as_posix()
    except ValueError:
        return str(p)


def skill_names() -> set:
    return plugins.skill_names()


def skill_files(pattern: str) -> list:
    """Every file matching pattern under any skill of any plugin, sorted by path."""
    return sorted(f for d in plugins.skill_dirs() for f in d.rglob(pattern))


def _no_constants(name):
    raise ValueError(f'{name} is not JSON')


def load_json(text: str):
    """json.loads that refuses NaN and Infinity, which Python writes and other readers refuse."""
    return json.loads(text, parse_constant=_no_constants)


def fenced_blocks(text: str):
    """(info string, body, first line number) of each ``` block."""
    out, lines, i = [], text.splitlines(), 0
    while i < len(lines):
        m = re.match(r'^\s*(```+|~~~+)\s*([^\s`]*)', lines[i])
        if not m:
            i += 1
            continue
        fence, info, start, body = m.group(1), m.group(2).lower(), i + 1, []
        i += 1
        while i < len(lines) and not lines[i].strip().startswith(fence[:3]):
            body.append(lines[i])
            i += 1
        out.append((info, '\n'.join(body), start + 1))
        i += 1
    return out


# ---------------------------------------------------------------------------------- outputs

def load_runner():
    spec = importlib.util.spec_from_file_location('run_selftests', ROOT / 'tools' / 'run-selftests.py')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def load_schemas(rep: Report) -> dict:
    """{stamp: validator}; None when jsonschema is missing."""
    try:
        import jsonschema
    except ImportError:
        rep.broken('outputs: jsonschema is not installed (pip install jsonschema)')
        return None
    out = {}
    for f in sorted(SCHEMAS.glob('*-*.json')):
        m = re.fullmatch(r'(.+)-(\d+)\.json', f.name)
        try:
            schema = load_json(f.read_text(encoding='utf-8'))
            cls = jsonschema.validators.validator_for(schema)
            cls.check_schema(schema)
        except Exception as e:
            rep.broken(f'outputs: {rel(f)} is not a valid schema: {e}')
            continue
        out[f'{m.group(1)}/{m.group(2)}'] = cls(schema)
    return out


def schema_errors(validator, doc) -> list:
    errs = sorted(validator.iter_errors(doc), key=lambda e: list(e.absolute_path))
    return [f'{"/".join(str(p) for p in e.absolute_path) or "(top)"}: {e.message[:200]}' for e in errs[:5]]


def check_timeline(validators, lines: list, where: str, rep: Report) -> bool:
    """Per-line timeline/1 validation plus the file rules. lines: [(line no, text)]."""
    v, ok, docs = validators['timeline/1'], True, []
    for no, text in lines:
        try:
            docs.append((no, load_json(text)))
        except ValueError as e:
            rep.bad(f'{where}:{no}: not JSON ({e})')
            ok = False
    for no, d in docs:
        for err in schema_errors(v, d):
            rep.bad(f'{where}:{no}: timeline/1 {err}')
            ok = False
    if not docs:
        return ok
    if not (isinstance(docs[0][1], dict) and docs[0][1].get('meta') is True):
        rep.bad(f'{where}: the first line is not the meta line')
        ok = False
    ends = [i for i, (_, d) in enumerate(docs) if isinstance(d, dict) and d.get('end') is True]
    samples = sum(1 for _, d in docs if isinstance(d, dict) and 'n' in d)
    if len(ends) > 1 or (ends and ends[0] != len(docs) - 1):
        rep.bad(f'{where}: an end line that is not the single last line')
        ok = False
    elif ends and docs[-1][1].get('samples') != samples:
        rep.bad(f'{where}: end.samples is {docs[-1][1].get("samples")} but the file has {samples} samples')
        ok = False
    return ok


def npz_samples(path: pathlib.Path, where: str, rep: Report):
    """A motion-samples .npz as motion_metrics.load() rebuilds it, or None (reported) when its arrays are
    not the documented shapes: positions (F, J, 3), names (J,), fps, contacts (F, 2), reading_joints
    (F, R, 3) with reading_names (R,), meta a JSON object."""
    import numpy as np      # only a .npz sample needs it
    try:
        with np.load(path, allow_pickle=False) as f:
            z = {k: f[k] for k in f.files}
    except (OSError, ValueError) as e:
        rep.bad(f'{where}: unreadable npz ({e})')
        return None
    bad = [k for k in ('positions', 'names', 'fps') if k not in z]
    if bad:
        rep.bad(f'{where}: motion-samples/1 npz has no {", ".join(bad)}')
        return None
    pos, names = np.asarray(z['positions']), [str(s) for s in z['names']]
    shapes = []
    if pos.ndim != 3 or pos.shape[1:] != (len(names), 3):
        shapes.append(f'positions {list(pos.shape)} is not (frames, {len(names)} names, 3)')
    if 'contacts' in z and (z['contacts'].ndim != 2 or z['contacts'].shape != (len(pos), 2)):
        shapes.append(f'contacts {list(z["contacts"].shape)} is not ({len(pos)} frames, 2)')
    if 'reading_joints' in z:
        rn = [str(s) for s in z['reading_names']] if 'reading_names' in z else None
        if rn is None or z['reading_joints'].shape != (len(pos), len(rn), 3):
            shapes.append(f'reading_joints {list(z["reading_joints"].shape)} is not (frames, reading_names, 3)')
    try:
        doc = load_json(str(z['meta'])) if 'meta' in z else {}
    except ValueError as e:
        shapes.append(f'meta is not JSON ({e})')
        doc = None
    if doc is not None and not isinstance(doc, dict):
        shapes.append('meta is not a JSON object')
    for msg in shapes:
        rep.bad(f'{where}: {msg}')
    if shapes:
        return None
    doc.update(schema=doc.get('schema', 'motion-samples/1'), fps=float(z['fps']),
               joints={nm: pos[:, j].tolist() for j, nm in enumerate(names)})
    if 'contacts' in z:
        doc['contacts'] = {'l': z['contacts'][:, 0].tolist(), 'r': z['contacts'][:, 1].tolist()}
    if 'reading_joints' in z:
        doc['reading_joints'] = z['reading_joints'].tolist()
        doc['reading_names'] = [str(s) for s in z['reading_names']]
    return doc


def check_file(validators, path: pathlib.Path, rep: Report) -> bool:
    where = rel(path)
    if path.suffix == '.npz':
        doc = npz_samples(path, where, rep)
        if doc is None:
            return False
        errs = schema_errors(validators['motion-samples/1'], doc)
        for err in errs:
            rep.bad(f'{where}: motion-samples/1 {err}')
        return not errs
    try:
        text = path.read_text(encoding='utf-8')
    except OSError as e:
        rep.broken(f'{where}: unreadable ({e})')
        return False
    expect = next((s for suf, s in SUFFIX_STAMP.items() if path.name.endswith(suf)), None)
    if path.suffix == '.jsonl':
        lines = [(i + 1, t) for i, t in enumerate(text.splitlines()) if t.strip()]
        try:
            stamp = load_json(lines[0][1]).get('schema') if lines else None
        except (ValueError, AttributeError):
            stamp = None
        if stamp != 'timeline/1':
            rep.bad(f'{where}: the meta line is stamped {stamp!r}, not "timeline/1"')
            return False
        return check_timeline(validators, lines, where, rep)
    try:
        doc = load_json(text)
    except ValueError as e:
        rep.bad(f'{where}: not JSON ({e})')
        return False
    stamp = doc.get('schema') if isinstance(doc, dict) else None
    if stamp not in validators:
        rep.bad(f'{where}: stamp {stamp!r} names no schema in schemas/')
        return False
    if expect and stamp != expect:
        rep.bad(f'{where}: the file name says {expect} but the stamp is {stamp}')
        return False
    errs = schema_errors(validators[stamp], doc)
    for err in errs:
        rep.bad(f'{where}: {stamp} {err}')
    return not errs


def check_doc_examples(validators, rep: Report) -> int:
    """Fenced JSON in the docs that carries a known stamp must validate. Returns how many."""
    n = 0
    for md in skill_files('*.md'):
        for info, body, line in fenced_blocks(md.read_text(encoding='utf-8')):
            if info not in ('json', 'jsonl', 'jsonc', ''):
                continue
            if '"schema"' not in body:
                continue
            where = f'{rel(md)}:{line}'
            try:
                doc = load_json(body)
                if isinstance(doc, dict) and doc.get('schema') in validators:
                    n += 1
                    for err in schema_errors(validators[doc['schema']], doc):
                        rep.bad(f'{where}: example {doc["schema"]} {err}')
                continue
            except ValueError:
                pass
            lines = [(line + i + 1, t) for i, t in enumerate(body.splitlines()) if t.strip()]
            try:
                first = load_json(lines[0][1]) if lines else None
            except ValueError:
                continue    # an example with ellipses or comments: not checkable
            if isinstance(first, dict) and first.get('schema') == 'timeline/1':
                n += 1
                check_timeline(validators, lines, rel(md), rep)
    return n


def check_outputs(rep: Report, blender, only_rows) -> None:
    validators = load_schemas(rep)
    if validators is None:
        return
    for need in ('frames/1', 'gate/1', 'timeline/1', 'secondary/1', 'secondary/2', 'parts/1', 'skeleton/1',
                 'role-map/1', 'bone-names/1', 'unity-human-map/1', 'motion-samples/1', 'review/1'):
        if need not in validators:
            rep.broken(f'outputs: schemas/ has no schema for {need}')
            return
    runner = load_runner()
    out_dir = tempfile.mkdtemp(prefix='game-studio-contracts-')
    # runner.run() passes os.environ on. Scripts read UNITY_DEV_CONTRACT_OUT today; both name one folder.
    os.environ['GAME_STUDIO_CONTRACT_OUT'] = out_dir
    os.environ['UNITY_DEV_CONTRACT_OUT'] = out_dir
    files = ran = skipped = 0
    handed, silent = set(), {}      # a script hands off from at least one of its rows (a Blender twin may not)
    for path, argv, deps in runner.SELFTESTS:
        if only_rows and only_rows not in path:
            continue
        script = plugins.skill_path(path)
        if not script.is_file():
            rep.broken(f'outputs: {path} is in run-selftests but missing')
            continue
        src = script.read_text(encoding='utf-8', errors='replace')
        if not HANDS_OFF.search(src):
            continue
        label = f'{path} {" ".join(argv)}' + (' (Blender)' if 'bpy' in deps else '')
        missing = runner.missing_deps(deps, blender)
        if missing:
            skipped += 1
            print(f'SKIP (missing dep: {", ".join(missing)}) {label}')
            continue
        if 'bpy' in deps:
            cmd = [blender, '-b', '--factory-startup', '--python-exit-code', '1', '-P', str(script), '--', *argv]
        else:
            cmd = [sys.executable, str(script), *argv]
        ran += 1
        code, out = runner.run(cmd, runner.TIMEOUT)
        paths = OUTPUT_LINE.findall(out)
        if code != 0:
            rep.broken(f'outputs: {label} exited {code}, nothing verified{runner.tail(out, 8)}')
            continue
        if not paths:
            silent.setdefault(path, []).append(label)
            continue
        handed.add(path)
        good = 0
        for p in paths:
            f = pathlib.Path(p)
            if not f.is_file():
                rep.broken(f'outputs: {label} printed {p}, which does not exist')
                continue
            files += 1
            good += check_file(validators, f, rep)
        print(f'{"ok  " if good == len(paths) else "FAIL"} {label}: {good}/{len(paths)} samples valid')
    for path, labels in silent.items():
        for label in labels:
            if path in handed:
                print(f'ok   {label}: no samples of its own (another row of the script hands them off)')
            else:
                rep.broken(f'outputs: {label} hands off samples but printed no selftest-output line')
    examples = check_doc_examples(validators, rep)
    print(f'outputs: {ran} selftests ran, {skipped} skipped, {files} samples checked, '
          f'{examples} doc examples checked')


# ------------------------------------------------------------------------------------ flags

SCRIPT_TOKEN = re.compile(r'(?:^|.*/)scripts/(?:[\w.-]+/)*[\w.-]+\.py$')


def defined_flags(script: pathlib.Path, cache={}) -> set:
    """Every whole string constant that looks like a long flag, in the script and in the
    modules beside it that it imports (a subcommand's flags often live there). A script that
    builds its flags as f"--{name}" gets every identifier-like constant in it as a flag too."""
    if script in cache:
        return cache[script]
    cache[script] = flags = set()
    try:
        tree = ast.parse(script.read_text(encoding='utf-8', errors='replace'))
    except SyntaxError:
        return flags
    near, words, built = set(), set(), False
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            m = re.fullmatch(r'(--[A-Za-z0-9][\w-]*)=?', node.value)
            if m:
                flags.add(m.group(1))
            elif re.fullmatch(r'[A-Za-z][\w-]*', node.value):
                words.add(node.value)
        elif isinstance(node, ast.JoinedStr) and node.values:
            head = node.values[0]
            built |= isinstance(head, ast.Constant) and head.value == '--'
        elif isinstance(node, ast.Import):
            near.update(a.name.split('.')[0] for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
            near.add(node.module.split('.')[0])
    if built:
        flags |= {f'--{w}' for w in words}
    for name in near:
        sib = script.parent / f'{name}.py'
        if sib.is_file() and sib != script:
            flags |= defined_flags(sib)
    return flags


def resolve_script(token: str, own_skill: str, names: set):
    """The file under a plugin's skills/ a documented script names, or None. A path with scripts/ in it is read
    as that skill's (or this doc's skill's) script; a bare `name.py` is looked up by name in
    this skill's scripts/, then in every skill's, and must be unique."""
    token = token.strip('"\'`')
    m = re.search(r'(?:^|/)([a-z0-9-]+)/scripts/((?:[\w.-]+/)*[\w.-]+\.py)$', token)
    skill = m.group(1) if m and m.group(1) in names else own_skill
    if m or 'scripts/' in token:
        tail = m.group(2) if m else token.split('scripts/', 1)[1]
        cand = plugins.find_skill(skill) / 'scripts' / tail
        if cand.is_file():
            return cand
    name = pathlib.Path(token).name
    own = plugins.find_skill(skill) / 'scripts'
    hits = sorted(own.rglob(name)) if own.is_dir() else []
    if len(hits) != 1:
        hits = sorted(h for d in plugins.skill_dirs() for h in (d / 'scripts').glob(f'**/{name}'))
    return hits[0] if len(hits) == 1 else None


def command_lines(body: str):
    """Logical lines of a code block, backslash continuations joined: (offset, text)."""
    out, buf, start = [], '', 0
    for i, line in enumerate(body.splitlines()):
        if not buf:
            start = i
        if line.rstrip().endswith('\\'):
            buf += line.rstrip()[:-1] + ' '
            continue
        out.append((start, buf + line))
        buf = ''
    if buf:
        out.append((start, buf))
    return out


def split_tokens(line: str) -> list:
    # A shell comment starts a word; `--key-color=#00ff00` and "#00ff00" are values, not comments.
    line = re.sub(r'(?:^|\s)#(?:\s.*|$)', ' ', line)
    lex = shlex.shlex(line, posix=True, punctuation_chars='|&;')
    lex.whitespace_split = True
    lex.commenters = ''
    try:
        return list(lex)
    except ValueError:      # an unbalanced quote: fall back to whitespace
        return line.split()


# -executeMethod targets the docs name as the reader's own project code, not something a skill
# ships: an illustration of the syntax, or a class the reader writes. Each with its reason.
PROJECT_CODE = {
    'Builder.Build': 'unity-cli: the shape of a `unity run -- -executeMethod` call, any build method',
    'Company.Build.BuildScript.BuildAndroid': 'unity-android-release: how a namespace changes the name',
    'Game.Editor.VenueAssetsBuilder.Build': "unity-3d-level: the game's own venue importer",
}
EXECUTE = re.compile(r'-executeMethod\s+["\']?([A-Za-z_]\w*(?:\.[A-Za-z_]\w*)+)')
STATIC_ENTRY = r'\bstatic\s+(?:async\s+)?(?:void|int|(?:System\.Threading\.Tasks\.)?Task(?:<int>)?)\s+{m}\s*\('


def csharp_sources() -> list:
    """(where, code, declarations) of shipped C# and of each doc's C# blocks. A doc may name its
    class and namespace in prose and show only the methods, so its declarations are its text."""
    out = []
    for f in skill_files('*.cs'):
        src = f.read_text(encoding='utf-8', errors='replace')
        out.append((rel(f), src, src))
    for md in skill_files('*.md'):
        text = md.read_text(encoding='utf-8')
        code = '\n'.join(body for info, body, _ in fenced_blocks(text) if info in ('csharp', 'cs', 'c#'))
        if code:
            out.append((rel(md), code, text))
    return out


def check_command(toks: list, where: str, own: str, names: set, rep: Report) -> tuple:
    """(commands, flags) checked in one tokenised command line."""
    commands = flags = 0
    for i, tok in enumerate(toks):
        bare = tok.strip('"\'`')
        if not bare.endswith('.py') or any(c in bare for c in '*?{<'):
            continue
        script = resolve_script(bare, own, names)
        if script is None:
            if SCRIPT_TOKEN.match(bare):
                rep.bad(f'flags: {where}: {bare} names no script in any plugin')
            continue    # a bare name.py that is not a skill script: the reader's own tool
        commands += 1
        have = defined_flags(script)
        for arg in toks[i + 1:]:
            if arg in ('|', '||', '&&', '&', ';', ';;'):
                break
            flag = arg.split('=', 1)[0]
            if not re.fullmatch(r'--[A-Za-z][\w-]*', flag) or flag == '--help':
                continue
            flags += 1
            if flag not in have:
                rep.bad(f'flags: {where}: {rel(script)} defines no {flag}')
        break
    return commands, flags


def check_flags(rep: Report) -> None:
    names = skill_names()
    commands = flags_checked = 0
    for md in skill_files('*.md'):
        own = plugins.rel_to_skills(md).split('/')[0]
        text = md.read_text(encoding='utf-8')
        units = []      # (line no, command text)
        for info, body, line in fenced_blocks(text):
            units += [(line + off, cmd) for off, cmd in command_lines(body)]
        prose = re.sub(r'(?ms)^\s*```.*?^\s*```', lambda m: '\n' * m.group(0).count('\n'), text)
        for no, ln in enumerate(prose.splitlines(), 1):
            units += [(no, span) for span in re.findall(r'`([^`]*\.py\b[^`]*)`', ln)]
        for no, cmd in units:
            c, f = check_command(split_tokens(cmd), f'{rel(md)}:{no}', own, names, rep)
            commands += c
            flags_checked += f
    sources = csharp_sources()
    targets = found = 0
    for md in skill_files('*.md'):
        for no, text in enumerate(md.read_text(encoding='utf-8').splitlines(), 1):
            for target in EXECUTE.findall(text):
                if target in PROJECT_CODE:
                    continue
                parts = target.split('.')
                cls, method, prefix = parts[-2], parts[-1], '.'.join(parts[:-2])
                targets += 1
                entry = re.compile(STATIC_ENTRY.format(m=re.escape(method)))
                decl = re.compile(rf'\b(?:class|struct)\s+{re.escape(cls)}\b')
                hits = [(w, d) for w, code, d in sources if decl.search(d) and entry.search(code)]
                if prefix:
                    ns = re.compile(rf'\bnamespace\s+{re.escape(prefix)}\b|\b(?:class|struct)\s+{re.escape(parts[-3])}\b')
                    hits = [(w, d) for w, d in hits if ns.search(d)]
                if hits:
                    found += 1
                else:
                    rep.bad(f'flags: {rel(md)}:{no}: -executeMethod {target}: no static {method}() in a '
                            f'class {cls}{" in " + prefix if prefix else ""} in C# under the plugins or a doc C# block')
    print(f'flags: {commands} documented commands, {flags_checked} flags, '
          f'{found}/{targets} -executeMethod targets found')


# ------------------------------------------------------------------------------------- deps

def _chain(node) -> list:
    """The operands of a / chain, left to right."""
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
        return _chain(node.left) + _chain(node.right)
    return [node]


def _is_home(node) -> bool:
    return any(isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == 'home'
               for n in ast.walk(node))


def python_refs(path: pathlib.Path, own: str, names: set) -> set:
    """Other skills this script builds a path into."""
    try:
        tree = ast.parse(path.read_text(encoding='utf-8', errors='replace'))
    except SyntaxError:
        return set()
    docstrings = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            body = node.body
            if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant):
                docstrings.add(id(body[0].value))
    found = set()
    pat = re.compile(r'(?:skills/|\.\./)([a-z0-9-]+)/')
    for node in ast.walk(tree):
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
            ops = _chain(node)
            if any(_is_home(o) for o in ops):
                continue    # ~/.codex/<skill>/config.json is a settings folder, not the skill
            for o in ops:
                if isinstance(o, ast.Constant) and o.value in names and o.value != own:
                    found.add(o.value)
        elif isinstance(node, ast.Call):
            f = node.func
            fname = f.attr if isinstance(f, ast.Attribute) else getattr(f, 'id', '')
            if fname in ('join', 'insert', 'append', 'Path', 'PurePath'):
                for a in node.args:
                    if isinstance(a, ast.Constant) and a.value in names and a.value != own:
                        found.add(a.value)
        elif isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docstrings:
            if '\n' in node.value or ' ' in node.value.strip():
                continue    # prose (a help text or message), not a path
            for b in pat.findall(node.value):
                if b in names and b != own:
                    found.add(b)
    return found


def shell_refs(path: pathlib.Path, own: str, names: set) -> set:
    found = set()
    for line in path.read_text(encoding='utf-8', errors='replace').splitlines():
        code = '' if line.lstrip().startswith('#') else line
        for b in re.findall(r'(?:skills/|\.\./)([a-z0-9-]+)/', code):
            if b in names and b != own:
                found.add(b)
    return found


def read_declared(rep: Report) -> dict:
    """{(source, target skill): [(target path, reason), ...]} from cross-skill-deps.txt.

    Paths are `<skill>/<path>`, resolved in whichever plugin carries the skill. Several rows may
    name one edge (a source that reads two files of the same skill)."""
    out = {}
    if not DEPS_FILE.is_file():
        rep.bad(f'deps: {rel(DEPS_FILE)} is missing')
        return out
    for no, line in enumerate(DEPS_FILE.read_text(encoding='utf-8').splitlines(), 1):
        line = line.strip()
        if not line or line.startswith('#'):
            continue
        m = re.fullmatch(r'(\S+)\s*->\s*(\S+)\s+\|\s*(.+)', line)
        if not m:
            rep.bad(f'deps: {rel(DEPS_FILE)}:{no}: not "SOURCE -> TARGET | reason"')
            continue
        src, tgt, why = m.groups()
        known = True
        for p in (src, tgt):
            try:
                exists = plugins.skill_path(p).exists()
            except plugins.PluginsError:
                exists = False
            if not exists:
                known = False
                rep.bad(f'deps: {rel(DEPS_FILE)}:{no}: {p} does not exist in any plugin')
        if src.split('/')[0] == tgt.split('/')[0]:
            rep.bad(f'deps: {rel(DEPS_FILE)}:{no}: {src} and {tgt} are in the same skill')
        if known:
            a, b = plugins.plugin_of(src.split('/')[0]), plugins.plugin_of(tgt.split('/')[0])
            if a.name != b.name:
                rep.bad(f'deps: {rel(DEPS_FILE)}:{no}: {src} ({a.name}) -> {tgt} ({b.name}) crosses plugins; '
                        'a plugin installs without the others, so no code may depend across them')
        out.setdefault((src, tgt.split('/')[0]), []).append((tgt, why))
    return out


def check_deps(rep: Report) -> None:
    names = skill_names()
    declared = read_declared(rep)
    detected = set()
    for skill in sorted(names):
        sdir = plugins.find_skill(skill) / 'scripts'
        if not sdir.is_dir():
            continue
        mine = plugins.plugin_of(skill).name
        for f in sorted(sdir.rglob('*')):
            if '__pycache__' in f.parts or not f.is_file():
                continue
            if f.suffix == '.py':
                refs = python_refs(f, skill, names)
            elif f.suffix == '.sh':
                refs = shell_refs(f, skill, names)
            else:
                continue
            src = plugins.rel_to_skills(f)
            for b in sorted(refs):
                detected.add((src, b))
                theirs = plugins.plugin_of(b).name
                if theirs != mine:
                    rep.bad(f'deps: {src} ({mine}) reaches into {b} ({theirs}): no code may depend across plugins')
                elif (src, b) not in declared:
                    rep.bad(f'deps: {src} reaches into {b} but tools/cross-skill-deps.txt does not declare it')
    for key in sorted(set(declared) - detected):
        print(f'WARN deps: {key[0]} -> {key[1]} is declared but not detected (stale, or a path the detector cannot see)')
    rows = sum(len(v) for v in declared.values())
    print(f'deps: {len(detected)} cross-skill references, {len(declared)} declared ({rows} rows)')


# --------------------------------------------------------------------------------- versions

TOKEN = re.compile(r'^([A-Za-z][\w.-]*?)(@|>=|=)(\S+)$')
VER = r'(\d+(?:\.(?:\d+|x))*)'
OPS = {'@': 'pin', '>=': 'floor', '=': 'value'}


def read_tokens(rep: Report) -> dict:
    """{key: {'pin'|'floor'|'value': set of values}} from the Token column of VERSIONS.md."""
    keys = {}
    if not VERSIONS.is_file():
        rep.bad('versions: VERSIONS.md is missing')
        return keys
    header = None
    for no, line in enumerate(VERSIONS.read_text(encoding='utf-8').splitlines(), 1):
        if not line.startswith('|'):
            header = None
            continue
        cells = [c.strip() for c in line.strip().strip('|').split('|')]
        if header is None:
            header = cells
            continue
        if set(line) <= set('|-: '):
            continue
        if 'Token' not in header:
            rep.bad(f'versions: VERSIONS.md:{no}: the table has no Token column')
            continue
        row = dict(zip(header, cells))
        tok = row.get('Token', '')
        # Unity only: a row whose Fact names a `com.unity.*` package must carry a token. Other
        # engines' rows are held to the Token column alone.
        named = re.search(r'`(com\.unity\.[\w.-]+)`', row.get('Fact', ''))
        if tok in ('—', '-'):
            if named:
                rep.bad(f'versions: VERSIONS.md:{no}: the row names {named.group(1)} but has no token')
            continue
        tokens = re.findall(r'`([^`]+)`', tok)
        if not tokens:
            rep.bad(f'versions: VERSIONS.md:{no}: empty Token cell (— for a fact that names no package or key)')
        for t in tokens:
            m = TOKEN.match(t)
            if not m:
                rep.bad(f'versions: VERSIONS.md:{no}: token {t!r} is not KEY@VERSION, KEY>=VERSION or KEY=VALUE')
                continue
            keys.setdefault(m.group(1), {}).setdefault(OPS[m.group(2)], set()).add(m.group(3))
    return keys


def value_ok(found: str, allowed: set) -> bool:
    """One version is a dotted prefix of the other (`5.4` and `5.4+` match 5.4.4), and an `x`
    matches any part (`17.x` matches 17.4.0 and 17.x.y)."""
    f = found.rstrip('+').split('.')
    for a in allowed:
        a = a.split('.')
        if all(x == y or 'x' in (x, y) for x, y in zip(a, f)):
            return True
    return False


def occurrences(text: str, key: str, kinds: dict):
    """(line no, kind, value) of each place a skill carries a value of a tracked kind for key."""
    k = re.escape(key)
    pats = []
    if 'pin' in kinds:
        pats += [('pin', rf'"{k}"\s*:\s*"{VER}'), ('pin', rf'(?<![\w.-]){k}@{VER}')]
    if 'floor' in kinds:
        pats += [('floor', rf'^\|\s*`{k}`\s*\|\s*\**{VER}'),          # a package table row
                 ('floor', rf'`{k}`\s*\**{VER}\+'),                    # `pkg` 1.2+
                 ('floor', rf'(?<![\w.-]){k}`?\s*>=\s*`?{VER}')]      # pkg >= 1.2
    if 'value' in kinds:
        stem = re.escape(key[:-len('Version')] if key.endswith('Version') else key)
        pats += [('value', rf'\b{stem}(?:Version)?\s*=\s*(?:\(AndroidSdkVersions\)\s*|AndroidSdkVersions\.AndroidApiLevel)(\d+)'),
                 ('value', rf'\b{stem}(?:Version)?\s*[=:]\s*"?(\d+)\b(?![.\w])')]
    for no, line in enumerate(text.splitlines(), 1):
        seen = set()
        for kind, p in pats:
            for m in re.finditer(p, line):
                if m.start(1) not in seen:
                    seen.add(m.start(1))
                    yield no, kind, m.group(1)


def check_versions(rep: Report) -> None:
    keys = read_tokens(rep)
    checked = 0
    exts = {'.md', '.cs', '.json', '.py', '.sh', '.txt', '.yml', '.yaml', '.gradle', '.kts', '.example',
            '.toml', '.gd', '.tscn', '.tres', '.cfg', '.godot', '.cpp', '.h', '.ini', '.uproject', '.uplugin'}
    for f in skill_files('*'):
        if not f.is_file() or f.suffix not in exts or '__pycache__' in f.parts:
            continue
        text = f.read_text(encoding='utf-8', errors='replace')
        for key, kinds in keys.items():
            stem = key[:-len('Version')] if key.endswith('Version') else key
            if stem not in text:
                continue
            for no, kind, val in occurrences(text, key, kinds):
                checked += 1
                if not value_ok(val, kinds[kind]):
                    rep.bad(f'versions: {rel(f)}:{no}: {key} {val} is not a VERSIONS.md {kind} '
                            f'({", ".join(sorted(kinds[kind]))})')
    print(f'versions: {len(keys)} tracked keys, {checked} occurrences in the plugins')


# ----------------------------------------------------------------------------------- unity-cli

UNITY_MANIFEST = ROOT / 'tools' / 'data' / 'unity-cli-commands.json'
UNITY_EXTS = {'.md', '.sh', '.bash', '.py', '.cs', '.yml', '.yaml', '.example'}
# Invocations the unity-cli check lets through, each with its reason. The key is the file under the
# unity plugin's root and the spelling the FAIL line names, `unity <command path> <token>`:
#   'skills/unity-cli/reference/ci-surface.md: unity projects create --path':
#       'names the deprecated spelling to say what replaces it',
# Keep it for a line that shows a wrong spelling on purpose; a line that is simply out of date is
# fixed, never listed here. A stale entry (nothing matched it) prints a WARN.
UNITY_CLI_ALLOW = {
}
# Words after which a shell word is a command again (`$ ` is a prompt; `run:` and `- ` are YAML).
UNITY_STARTERS = {'|', '||', '&&', ';', ';;', '&', '|&', '!', '{', '}', '$', '%', 'then', 'do', 'else', 'elif',
                  'if', 'while', 'until', 'run:', 'script:', '-', '__SUBST__'}
UNITY_WRAPPERS = {'time', 'timeout', 'gtimeout', 'nohup', 'sudo', 'env', 'exec', 'caffeinate'}
UNITY_SEPARATORS = {'|', '||', '&&', ';', ';;', '&', '|&', '__SUBST__'}
UNITY_BIN = re.compile(r'unity(?:\.exe)?|\S*/\.unity/bin/unity(?:\.exe)?')
UNITY_VERB = re.compile(r'[a-z][a-z0-9-]*')
UNITY_PLACEHOLDER = re.compile(r'<[^<>]*>|.*(?:…|\.\.\.).*|[A-Z][A-Z_]+')
UNITY_REDIRECT = re.compile(r'\d*[<>]|&>')
ASSIGNMENT = re.compile(r'[A-Za-z_]\w*=')
DYNAMIC = object()      # an argv element of a Python list that is not a string constant


class UnityManifest:
    """tools/data/unity-cli-commands.json as lookups: children by name or alias, options by spelling."""

    def __init__(self, doc: dict):
        self.cli = doc['cli']
        self.globals = {}
        for long, short, value in doc['global_options']:
            self.globals[long] = value
            if short:
                self.globals[short] = value
        self.root_options = {}
        for long, short, value in doc['root_options']:
            self.root_options[long] = value
            if short:
                self.root_options[short] = value
        self.root_commands = set(doc['root_commands']) | set(doc.get('passthrough', []))
        self.nodes = {'': {'aliases': [], 'arguments': [], 'options': []}, **doc['commands']}
        self.children = {p: {} for p in self.nodes}
        for path, entry in doc['commands'].items():
            parent, _, name = path.rpartition(' ')
            for word in [name, *entry['aliases']]:
                self.children.setdefault(parent, {})[word] = path
        self.options = {}
        for path, entry in self.nodes.items():
            opts = dict(self.globals, **(self.root_options if path == '' else {}))
            for long, short, value in entry['options']:
                opts[long] = value
                if short:
                    opts[short] = value
            self.options[path] = opts


def load_unity_manifest(rep: Report):
    try:
        return UnityManifest(load_json(UNITY_MANIFEST.read_text(encoding='utf-8')))
    except (OSError, ValueError, KeyError, TypeError) as e:
        rep.broken(f'unity-cli: {rel(UNITY_MANIFEST)} is missing or unreadable ({type(e).__name__}: {e}); '
                   'rebuild it with tools/refresh-unity-cli-manifest.py')
        return None


def _clean(tok):
    """A shell word without the [ ] of an optional part or a trailing , ; or )."""
    if tok is DYNAMIC:
        return tok
    tok = tok.strip('[]')
    return re.sub(r'[,;)\]]+$', '', tok)


def _option_ok(flag: str, opts: dict):
    """(known, value kind) of an option spelling, -abc clusters of one-letter options included."""
    if flag in opts:
        return True, opts[flag]
    if re.fullmatch(r'-[A-Za-z]{2,}', flag):
        letters = [f'-{c}' for c in flag[1:]]
        if all(c in opts for c in letters) and all(opts[c] is None for c in letters[:-1]):
            return True, opts[letters[-1]]
    return False, None


def check_unity_argv(args: list, man: UnityManifest, where: str, key: str, seen: set, rep: Report,
                     lines=None, loose=False) -> int:
    """Resolve one invocation's words after `unity`; report an unknown command path or option.
    where is `file:line`; lines, when given, is the line of each word (a Python argv built over
    several statements). loose (comment and docstring text): an unknown command word followed by
    another plain word, with no option anywhere, is a sentence ("unity editors are listed"), not
    an invocation. Returns 1 when it named a command (checked), 0 when nothing was checkable."""
    path, i, named = '', 0, 0

    def sentence():
        rest = [a for a in args[i:] if a is not DYNAMIC]
        return (loose and rest and UNITY_VERB.fullmatch(_clean(rest[0]))
                and not any(str(a).startswith('-') for a in args))

    def fail(spelling, msg):
        k = f'{key}: unity {spelling}'
        if k in UNITY_CLI_ALLOW:
            seen.add(k)
            return
        at = f'{where.rsplit(":", 1)[0]}:{lines[i - 1]}' if lines else where
        rep.bad(f'unity-cli: {at}: {msg}')

    while i < len(args):
        raw = args[i]
        tok = _clean(raw)
        i += 1
        if tok is DYNAMIC:
            if path == '' or (man.children.get(path) and not man.nodes[path]['arguments']):
                return named     # the command is built at run time: nothing to resolve
            if path == 'command':
                return named
            continue
        if tok == '--':
            return named         # the rest goes to the Editor (or a Pipeline command), as it is
        if not tok or UNITY_REDIRECT.match(tok) and not UNITY_PLACEHOLDER.fullmatch(tok):
            return named
        if tok.startswith('-') and len(tok) > 1 and tok != '-':
            flag = tok.split('=', 1)[0]
            if UNITY_PLACEHOLDER.fullmatch(flag.lstrip('-')) or '<' in flag:
                continue
            known, value = _option_ok(flag, man.options[path])
            if not known:
                if path == '' and re.fullmatch(r'-[a-z]+[A-Z]\w*|-(?:batchmode|quit|nographics)', flag):
                    fail(flag, f'`unity {flag}`: an Editor flag given to the unity CLI (CLI {man.cli}); '
                               'the Editor reads its flags after `unity run <project> --`')
                    return 1
                fail(f'{path} {flag}'.strip(),
                     f'`unity {path}` has no option {flag} (CLI {man.cli})' if path else
                     f'`unity` has no option {flag} before a command (CLI {man.cli})')
                named |= bool(path)
                continue
            if '=' in tok or value is None:
                continue
            if value == 'required' and i < len(args):
                i += 1
            elif value in ('optional', 'variadic'):
                while i < len(args) and args[i] is not DYNAMIC and not str(args[i]).startswith('-'):
                    i += 1
                    if value == 'optional':
                        break
            continue
        if UNITY_PLACEHOLDER.fullmatch(tok) or not UNITY_VERB.fullmatch(tok):
            if path == '':
                return named     # `unity <verb>`, `unity "$CMD"`: nothing to resolve
            if path == 'command':
                return named
            continue             # a positional value: a path, a name, a variable
        child = man.children.get(path, {}).get(tok)
        if child:
            path, named = child, 1
            continue
        if tok == 'help' and (path == '' or man.children.get(path)):
            return 1             # `unity help test`, `unity pipeline help install`
        if path == '':
            if tok in man.root_commands:
                return 1
            if sentence():
                return 0
            fail(tok, f'`unity {tok}`: no such command in CLI {man.cli}')
            return 1
        if path == 'command':
            return named         # the Pipeline command's name: Editor-side, not in the manifest
        if man.children.get(path) and not man.nodes[path]['arguments']:
            if sentence():
                return 0
            fail(f'{path} {tok}', f'`unity {path} {tok}`: `unity {path}` has no subcommand {tok} (CLI {man.cli})')
            return 1
        # a positional argument of `path`
    return named


def _shell_words(text: str) -> list:
    lex = shlex.shlex(text, posix=True, punctuation_chars='|&;')
    lex.whitespace_split = True
    lex.commenters = ''
    try:
        return list(lex)
    except ValueError:
        return text.split()


def _substitutions(text: str) -> tuple:
    """(text with each $(...) replaced by a separator word, [inner command texts])."""
    out, inner, i = [], [], 0
    while i < len(text):
        if text.startswith('$(', i) and not text.startswith('$((', i):
            depth, j = 1, i + 2
            while j < len(text) and depth:
                depth += {'(': 1, ')': -1}.get(text[j], 0)
                j += 1
            body = text[i + 2:j - 1] if depth == 0 else text[i + 2:]
            sub, more = _substitutions(body)
            inner += [sub, *more]
            out.append(' __SUBST__ ')
            i = j
            continue
        out.append(text[i])
        i += 1
    return ''.join(out).replace('`', ' __SUBST__ '), inner


def unity_invocations(text: str) -> list:
    """The word lists after each `unity` that stands where a shell runs a command."""
    text = re.sub(r'(?:^|\s)#(?:\s.*|$)', ' ', text)
    main, inner = _substitutions(text)
    found = []
    for part in [main, *inner]:
        words, expect, start, wrapped = _shell_words(part), True, None, False
        for i, w in enumerate(words):
            if start is not None:
                if w in UNITY_SEPARATORS:
                    found.append(words[start:i])
                    start, expect = None, True
                continue
            if w in UNITY_SEPARATORS:
                expect = True
            elif expect and (w in UNITY_STARTERS or ASSIGNMENT.match(w)):
                continue
            elif expect and UNITY_BIN.fullmatch(w):
                start = i + 1
            elif expect and w.rsplit('/', 1)[-1] in UNITY_WRAPPERS:
                wrapped = True   # time, timeout, nohup ... run the command that follows them
            elif expect and wrapped and (w.startswith('-') or re.fullmatch(r'[\d.]+[smhd]?', w)):
                continue         # the wrapper's own options and duration
            else:
                expect = False
            if w in UNITY_SEPARATORS:
                wrapped = False
        if start is not None:
            found.append(words[start:])
    return found


def _comment_bodies(line: str) -> list:
    """The text of the // or /* */ comments on a C# line (XML doc tags removed)."""
    m = re.search(r'(?://+|/\*+|^\s*\*+(?!/))(.*)', line)
    if not m:
        return []
    return [re.sub(r'<[^<>]+>', ' ', m.group(1)).replace('*/', ' ')]


def _starts_unity(body: str) -> bool:
    return bool(re.match(r'\s*(?:\$\s+)?(?:unity|\S*/\.unity/bin/unity)\s', body))


def unity_units(path: pathlib.Path, text: str) -> list:
    """(line no, command text, prose-prone) of each place in a file where a `unity` invocation may
    stand: code lines of fenced blocks and shell scripts, inline code spans, and comments that begin
    with one. Comment text and Python lines (docstrings) are prose-prone: see check_unity_argv."""
    units = []
    # Inline code: the odd pieces of a line split at backticks (a span never crosses a line here).
    spans = lambda no, ln: [(no, s, False) for s in ln.split('`')[1::2] if re.search(r'\bunity\b', s)]
    comment = lambda no, c: spans(no, c) + ([(no, c, True)] if _starts_unity(c) else [])
    if path.suffix == '.md':
        for info, body, line in fenced_blocks(text):
            if info in ('csharp', 'cs', 'c#'):
                for off, ln in enumerate(body.splitlines()):
                    for c in _comment_bodies(ln):
                        units += comment(line + off, c)
                continue
            for off, cmd in command_lines(body):
                units.append((line + off, cmd, False))
                lead = cmd.lstrip()
                body_of = lead.lstrip('#') if lead.startswith('#') else lead.lstrip('/') if lead.startswith('//') else None
                if body_of is not None and _starts_unity(body_of):
                    units.append((line + off, body_of, True))
        prose = re.sub(r'(?ms)^\s*(```|~~~).*?^\s*\1', lambda m: '\n' * m.group(0).count('\n'), text)
        for no, ln in enumerate(prose.splitlines(), 1):
            units += spans(no, ln)
    elif path.suffix == '.cs':
        for no, ln in enumerate(text.splitlines(), 1):
            for c in _comment_bodies(ln):
                units += comment(no, c)
    else:                       # shell, YAML, Python and env files: every line, comments that begin with unity
        for off, cmd in command_lines(text):
            units += [(off + 1, cmd, path.suffix == '.py')] + spans(off + 1, cmd)
            lead = cmd.lstrip()
            if lead.startswith('#') and _starts_unity(lead.lstrip('#')):
                units.append((off + 1, lead.lstrip('#'), True))
    return units


UNITY_PY_HEADS = {'unity', 'cli', 'unity_cli'}      # a name or attribute that holds the unity CLI


def _py_words(node, consts: dict) -> list:
    """(word, line) of an argv expression: list and tuple literals, + chains of them, and names bound
    at module level to a list of strings. Anything else is one DYNAMIC word; a conditional that
    can add `--` adds it, since what follows it is not the CLI's."""
    if isinstance(node, (ast.List, ast.Tuple)):
        out = []
        for e in node.elts:
            if isinstance(e, ast.Constant) and isinstance(e.value, str):
                out.append((e.value, e.lineno))
            elif (isinstance(e, ast.JoinedStr) and e.values and isinstance(e.values[0], ast.Constant)
                  and re.match(r'--[A-Za-z][\w-]*=', str(e.values[0].value))):
                out.append((e.values[0].value.split('=', 1)[0] + '=', e.lineno))
            elif isinstance(e, ast.Starred):
                out += _py_words(e.value, consts)
            else:
                out.append((DYNAMIC, e.lineno))
        return out
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        return _py_words(node.left, consts) + _py_words(node.right, consts)
    if isinstance(node, ast.Name) and node.id in consts:
        return [(w, node.lineno) for w in consts[node.id]]
    if isinstance(node, ast.IfExp):
        branch = _py_words(node.body, consts) + _py_words(node.orelse, consts)
        if any(w == '--' for w, _ in branch):
            return [('--', node.lineno)]
    return [(DYNAMIC, getattr(node, 'lineno', 0))]


def _unity_head(node) -> bool:
    return ((isinstance(node, ast.Constant) and node.value == 'unity')
            or (isinstance(node, ast.Name) and node.id in UNITY_PY_HEADS)
            or (isinstance(node, ast.Attribute) and node.attr in UNITY_PY_HEADS))


def python_unity_argvs(text: str) -> list:
    """(line no, argv after unity, line of each word) of each argv a Python script builds for the CLI:
    a list or tuple literal whose first element is "unity" or a name or attribute in UNITY_PY_HEADS
    ([cli, "test", project, "--output", out]), with the `name += [...]` lines that extend it after a
    `name = [...]`, in line order inside one function, until name is assigned again."""
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return []
    consts = {}
    for node in tree.body:
        if (isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name)
                and isinstance(node.value, (ast.List, ast.Tuple))
                and all(isinstance(e, ast.Constant) and isinstance(e.value, str) for e in node.value.elts)):
            consts[node.targets[0].id] = [e.value for e in node.value.elts]
    chains, claimed = [], set()
    scopes = [n for n in ast.walk(tree) if isinstance(n, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef))]
    for scope in scopes:
        live = {}           # name -> the chain it is building
        stmts = sorted((n for n in _own_statements(scope) if isinstance(n, (ast.Assign, ast.AugAssign))),
                       key=lambda n: (n.lineno, n.col_offset))
        for n in stmts:
            target = n.targets[0] if isinstance(n, ast.Assign) and len(n.targets) == 1 else getattr(n, 'target', None)
            name = target.id if isinstance(target, ast.Name) else None
            if isinstance(n, ast.Assign):
                live.pop(name, None)
                lists = [n.value] if isinstance(n.value, (ast.List, ast.Tuple)) else \
                    [n.value.left] if isinstance(n.value, ast.BinOp) and isinstance(n.value.left, (ast.List, ast.Tuple)) else []
                if lists and lists[0].elts and _unity_head(lists[0].elts[0]):
                    words = _py_words(n.value, consts)[1:]
                    chain = [n.lineno, words]
                    chains.append(chain)
                    claimed.add(id(lists[0]))
                    if name:
                        live[name] = chain
            elif isinstance(n.op, ast.Add) and name in live:
                live[name][1] += _py_words(n.value, consts)
    for node in ast.walk(tree):
        if (isinstance(node, (ast.List, ast.Tuple)) and node.elts and _unity_head(node.elts[0])
                and id(node) not in claimed):
            chains.append([node.lineno, _py_words(node, consts)[1:]])
    return [(no, [w for w, _ in words], [ln or no for _, ln in words]) for no, words in sorted(chains, key=lambda c: c[0])]


def _own_statements(scope) -> set:
    """The statements of a function or module, not those of the functions nested in it."""
    out, todo = set(), list(ast.iter_child_nodes(scope))
    while todo:
        n = todo.pop()
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)):
            continue
        out.add(n)
        todo += list(ast.iter_child_nodes(n))
    return out


def unity_cli_files(paths) -> list:
    if paths:
        files = []      # (file, the folder its allowlist key is relative to: a plugin root when one is given)
        for p in map(pathlib.Path, paths):
            files += [(f, p) for f in sorted(p.rglob('*')) if f.is_file()] if p.is_dir() else [(p, p.parent)]
        return [(f, b) for f, b in files if f.suffix in UNITY_EXTS and '__pycache__' not in f.parts]
    roots = [p.root for p in plugins.plugins() if p.engine == 'unity']
    files = [(f, r) for r in roots for f in sorted(r.rglob('*'))
             if f.is_file() and f.suffix in UNITY_EXTS and '__pycache__' not in f.parts]
    if roots:      # the repo's own Unity tooling: the compile check and the shared Unity blocks
        tools = ROOT / 'tools'
        files += [(f, tools) for f in sorted(tools.glob('unity*.sh')) + sorted((tools / 'shared-blocks').glob('unity*'))
                  if f.is_file() and f.suffix in UNITY_EXTS]
    return files


def check_unity_cli(rep: Report, paths=None) -> None:
    man = load_unity_manifest(rep)
    if man is None:
        return
    files = unity_cli_files(paths)
    if not files:
        print('unity-cli: no unity engine plugin, nothing to check')
        return
    commands, seen = 0, set()
    for f, base in files:
        try:
            text = f.read_text(encoding='utf-8')
        except (OSError, UnicodeDecodeError) as e:
            rep.broken(f'unity-cli: {rel(f)}: unreadable ({e})')
            continue
        key = f.relative_to(base).as_posix()
        for no, unit, loose in unity_units(f, text):
            for argv in unity_invocations(unit):
                commands += check_unity_argv(argv, man, f'{rel(f)}:{no}', key, seen, rep, loose=loose)
        if f.suffix == '.py':
            for no, argv, lines in python_unity_argvs(text):
                commands += check_unity_argv(argv, man, f'{rel(f)}:{no}', key, seen, rep, lines)
    for k in sorted(set(UNITY_CLI_ALLOW) - seen):
        if not paths:
            print(f'WARN unity-cli: allowlist entry {k!r} matched nothing (stale)')
    print(f'unity-cli: {commands} unity invocations in {len(files)} files checked against CLI {man.cli} '
          f'({len(man.nodes) - 1} command paths)')
    if not paths:
        prove_unity_cli(rep, man)


# tools/fixtures/unity-cli/: good/ must pass and bad/ must fail on exactly these lines, so a check
# that silently stops seeing a kind of line (a fence, a span, a comment, an argv list) fails too.
UNITY_CLI_FIXTURES = ROOT / 'tools' / 'fixtures' / 'unity-cli'
UNITY_CLI_PLANTED = {'Probe.cs:1', 'Probe.cs:2', 'lane.sh:3', 'planted.md:8', 'planted.md:43', 'planted.md:46',
                     'run.py:7'}


def prove_unity_cli(rep: Report, man) -> None:
    class Quiet(Report):
        def bad(self, msg):
            self.violations.append(msg)

        def broken(self, msg):
            self.harness.append(msg)

    found = {}
    for kind in ('good', 'bad'):
        sub, seen = Quiet(), set()
        for f, base in unity_cli_files([str(UNITY_CLI_FIXTURES / kind)]):
            text = f.read_text(encoding='utf-8')
            key = f.relative_to(base).as_posix()
            for no, unit, loose in unity_units(f, text):
                for argv in unity_invocations(unit):
                    check_unity_argv(argv, man, f'{f.name}:{no}', key, seen, sub, loose=loose)
            if f.suffix == '.py':
                for no, argv, lines in python_unity_argvs(text):
                    check_unity_argv(argv, man, f'{f.name}:{no}', key, seen, sub, lines)
        found[kind] = {m.split(' ', 2)[1].rstrip(':') for m in sub.violations if m.startswith('unity-cli: ')}
        for m in sub.harness:
            rep.broken(f'unity-cli fixtures/{kind}: {m}')
    if found['good']:
        rep.bad(f'unity-cli: tools/fixtures/unity-cli/good fails at {", ".join(sorted(found["good"]))}')
    if found['bad'] != UNITY_CLI_PLANTED:
        missed, extra = UNITY_CLI_PLANTED - found['bad'], found['bad'] - UNITY_CLI_PLANTED
        rep.bad('unity-cli: tools/fixtures/unity-cli/bad: '
                + '; '.join(s for s in (missed and f'planted errors not reported: {", ".join(sorted(missed))}',
                                        extra and f'unexpected failures: {", ".join(sorted(extra))}') if s))
    if not found['good'] and found['bad'] == UNITY_CLI_PLANTED:
        print(f'unity-cli: fixtures: good passes, bad fails on its {len(UNITY_CLI_PLANTED)} planted lines')


# ------------------------------------------------------------------------------------- main

class UsageParser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        self.exit(1, f'{self.prog}: error: {message}\n')


def main() -> int:
    ap = UsageParser(description=__doc__.split('\n')[0])
    ap.add_argument('--only', action='append', choices=CHECKS, help='run only this check (repeatable)')
    ap.add_argument('--rows', metavar='TEXT', help='outputs: only the selftest rows whose path contains TEXT')
    ap.add_argument('--blender', metavar='PATH', help='outputs: also run the selftests that need Blender')
    ap.add_argument('--unity-cli-path', metavar='PATH', action='append',
                    help='unity-cli: scan this file or folder instead of the unity plugin (repeatable)')
    a = ap.parse_args()
    rep = Report()
    for check in a.only or CHECKS:
        print(f'== {check}')
        try:
            if check == 'outputs':
                check_outputs(rep, a.blender, a.rows)
            elif check == 'flags':
                check_flags(rep)
            elif check == 'deps':
                check_deps(rep)
            elif check == 'unity-cli':
                check_unity_cli(rep, a.unity_cli_path)
            else:
                check_versions(rep)
        except Exception as e:      # a crash here is the harness, never a verdict
            rep.broken(f'{check}: {type(e).__name__}: {e}')
    print(f'{len(rep.violations)} contract violations, {len(rep.harness)} harness errors')
    if rep.harness:
        return 3
    return 2 if rep.violations else 0


if __name__ == '__main__':
    sys.exit(plugins.guarded(main))
