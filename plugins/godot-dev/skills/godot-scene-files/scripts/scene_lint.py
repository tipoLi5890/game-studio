#!/usr/bin/env python3
"""scene_lint.py — lint hand-written Godot .tscn and .tres text files without running Godot.

  scene_lint.py PATH... [--project DIR] [--strict]

PATH is a file or a folder (every .tscn and .tres under it). res:// paths resolve against
--project, else the nearest folder above the file that holds a project.godot; a path without
res:// resolves against the file's own folder, as the engine does.

FAIL (the engine refuses the file, mis-builds it, or silently keeps the wrong thing):
  - the first section is not [gd_scene ...] or [gd_resource ...]; a .tres with no [resource]
  - [ext_resource] without type, path or id; a path that names no file
  - two [ext_resource] or two [sub_resource] with the same id (the engine loads it without a word)
  - ExtResource("id") with no such ext_resource; SubResource("id") used before its [sub_resource]
  - the first [node] has a parent=, a later [node] has none (two roots), a parent= that names no
    earlier node, two siblings with the same name
  - instance=ExtResource(...) whose ext_resource is not a PackedScene
  - a [connection] or [editable] whose node path names no node in the file (a path into an
    instanced scene is accepted: only the engine can see inside it; scene_tree.py does)
  - one header uid in two files linted together
WARN (FAIL with --strict): a format other than 3; an ext_resource or sub_resource nobody uses.

Strings are parsed as strings: a multi-line value whose line starts with "[" is not a section, and
ExtResource("x") written inside a string is text, not a reference.

The last line is `scene-lint: PASS|FAIL ...`.
Exit codes: 0 no FAIL · 2 at least one FAIL · 3 a path that cannot be read · 1 usage error.
`scene_lint.py selftest` (or --selftest) lints fixtures written to a temp folder.
Standard library only.
"""
import argparse
import pathlib
import re
import sys
import tempfile

TOOL = 'scene-lint'
REF = re.compile(r'\b(ExtResource|SubResource)\(\s*"([^"]*)"\s*\)')
ATTR = re.compile(r'(\w+)=("(?:[^"\\]|\\.)*"|[^\s\]]+)')


class UsageParser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        print(f'{TOOL}: {message}', file=sys.stderr)
        sys.exit(1)


# ---------------------------------------------------------------- parsing


def strip_strings(text):
    """text with the contents of every "..." replaced by spaces (quotes kept), and whether a string is still open."""
    out, in_str, esc = [], False, False
    for ch in text:
        if in_str:
            if esc:
                esc = False
                out.append(' ')
            elif ch == '\\':
                esc = True
                out.append(' ')
            elif ch == '"':
                in_str = False
                out.append(ch)
            else:
                out.append('\n' if ch == '\n' else ' ')
        else:
            if ch == '"':
                in_str = True
            out.append(ch)
    return ''.join(out), in_str


def depth_delta(code):
    return sum(code.count(c) for c in '([{') - sum(code.count(c) for c in ')]}')


def parse(text):
    """Sections: [{'tag', 'attrs', 'line', 'attr': header text, 'props': [(key, 'key = value' text, line)]}]."""
    sections, cur = [], None
    lines = text.split('\n')
    i = 0
    while i < len(lines):
        raw = lines[i]
        line_no = i + 1
        stripped = raw.strip()
        if not stripped or stripped.startswith(';'):
            i += 1
            continue
        if raw.startswith('['):
            # a header may itself span lines only inside quotes; take until the closing ]
            header = raw
            code, open_str = strip_strings(header)
            while (open_str or not code.rstrip().endswith(']')) and i + 1 < len(lines):
                i += 1
                header += '\n' + lines[i]
                code, open_str = strip_strings(header)
            body = header.strip()[1:-1] if header.strip().endswith(']') else header.strip()[1:]
            tag = body.split(None, 1)[0] if body.split() else ''
            attrs = {k: v[1:-1] if v.startswith('"') and v.endswith('"') else v for k, v in ATTR.findall(body)}
            cur = {'tag': tag, 'attrs': attrs, 'line': line_no, 'props': [], 'attr': body}
            sections.append(cur)
            i += 1
            continue
        # a property: key = value, where the value may run over several lines
        value = raw
        code, open_str = strip_strings(value)
        depth = depth_delta(code)
        while (open_str or depth > 0) and i + 1 < len(lines):
            i += 1
            value += '\n' + lines[i]
            code, open_str = strip_strings(value)
            depth = depth_delta(code)
        key = raw.split('=', 1)[0].strip()
        if cur is not None:
            cur['props'].append((key, value, line_no))
        i += 1
    return sections


# ---------------------------------------------------------------- checks


def find_project(path):
    for parent in [path.parent] + list(path.parents):
        if (parent / 'project.godot').is_file():
            return parent
    return None


def resolve(ref_path, file_path, project):
    if ref_path.startswith('uid://'):
        return None
    if ref_path.startswith('res://'):
        return (project / ref_path[len('res://'):]) if project else None
    return file_path.parent / ref_path


def lint_file(path, project_flag, uids):
    """(fails, warns) for one file; each item is 'path:line: message'."""
    fails, warns = [], []
    text = path.read_text(encoding='utf-8', errors='replace')
    secs = parse(text)
    where = lambda line: f'{path}:{line}'
    if not secs or secs[0]['tag'] not in ('gd_scene', 'gd_resource'):
        return [f'{where(secs[0]["line"] if secs else 1)}: the first section is not [gd_scene] or [gd_resource]'], warns
    head = secs[0]
    if head['attrs'].get('format') != '3':
        warns.append(f'{where(head["line"])}: format={head["attrs"].get("format", "(none)")}, expected format=3')
    if 'uid' in head['attrs']:
        uid = head['attrs']['uid']
        if uid in uids:
            fails.append(f'{where(head["line"])}: header uid {uid} is also in {uids[uid]}')
        else:
            uids[uid] = str(path)
    project = pathlib.Path(project_flag) if project_flag else find_project(path)
    ext, sub, used_ext, used_sub = {}, {}, set(), set()
    nodes, instanced, roots, root_name = {}, set(), 0, ''
    has_resource = False

    def refs(raw, line):
        for kind, rid in references(raw):
            if kind == 'ExtResource':
                used_ext.add(rid)
                if rid not in ext:
                    fails.append(f'{where(line)}: ExtResource("{rid}") names no [ext_resource]')
            else:
                used_sub.add(rid)
                if rid not in sub:
                    fails.append(f'{where(line)}: SubResource("{rid}") is used before (or without) its [sub_resource]')

    for s in secs[1:]:
        tag, a, line = s['tag'], s['attrs'], s['line']
        if tag == 'ext_resource':
            for key in ('type', 'path', 'id'):
                if key not in a:
                    fails.append(f'{where(line)}: [ext_resource] has no {key}=')
            rid = a.get('id')
            if rid is not None:
                if rid in ext:
                    fails.append(f'{where(line)}: ext_resource id "{rid}" is declared twice (lines {ext[rid]["line"]} and {line})')
                ext[rid] = {'line': line, 'type': a.get('type', ''), 'path': a.get('path', '')}
            if 'path' in a:
                target = resolve(a['path'], path, project)
                if target is None and a['path'].startswith('res://'):
                    warns.append(f'{where(line)}: no project.godot above this file; {a["path"]} not checked')
                elif target is not None and not target.exists():
                    note = (' (its uid= may still resolve it after an import, never in a fresh checkout)'
                            if 'uid' in a else '')
                    fails.append(f'{where(line)}: ext_resource path {a["path"]} names no file ({target}){note}')
        elif tag == 'sub_resource':
            rid = a.get('id')
            if rid is None or 'type' not in a:
                fails.append(f'{where(line)}: [sub_resource] needs type= and id=')
            for _, code, pline in s['props']:
                refs(code, pline)
            if rid is not None:
                if rid in sub:
                    fails.append(f'{where(line)}: sub_resource id "{rid}" is declared twice (lines {sub[rid]} and {line})')
                sub[rid] = line
        elif tag == 'node':
            refs(s['attr'], line)
            name = a.get('name', '')
            if not name:
                fails.append(f'{where(line)}: [node] has no name=')
            parent = a.get('parent')
            if not nodes and parent is not None:
                fails.append(f'{where(line)}: the first [node] ({name}) is the root and cannot have parent=')
            if parent is None:
                roots += 1
                node_path = '.'
                if roots > 1:
                    fails.append(f'{where(line)}: [node] {name} has no parent= but the root is already {root_name}')
                else:
                    root_name = name
            else:
                node_path = name if parent == '.' else f'{parent}/{name}'
                if parent not in nodes and not inside_instance(parent, instanced):
                    fails.append(f'{where(line)}: parent="{parent}" of {name} names no earlier node')
                if node_path in nodes and 'index' not in a:
                    fails.append(f'{where(line)}: two nodes named {name} under "{parent}" (lines {nodes[node_path]} and {line})')
            nodes.setdefault(node_path, line)
            inst = REF.fullmatch(a.get('instance', ''))
            if inst and inst.group(1) == 'ExtResource':
                instanced.add(node_path)
                t = ext.get(inst.group(2), {}).get('type')
                if t is not None and t != 'PackedScene':
                    fails.append(f'{where(line)}: {name} instances ExtResource("{inst.group(2)}"), a {t}, not a PackedScene')
            for _, code, pline in s['props']:
                refs(code, pline)
        elif tag == 'connection':
            for key in ('signal', 'from', 'to', 'method'):
                if key not in a:
                    fails.append(f'{where(line)}: [connection] has no {key}=')
            for key in ('from', 'to'):
                p = a.get(key)
                if p is not None and p not in nodes and not inside_instance(p, instanced):
                    fails.append(f'{where(line)}: [connection] {key}="{p}" names no node in this file')
        elif tag == 'editable':
            p = a.get('path', '')
            if p not in instanced:
                fails.append(f'{where(line)}: [editable path="{p}"] names no instanced node')
        elif tag == 'resource':
            has_resource = True
            for _, code, pline in s['props']:
                refs(code, pline)
        else:
            warns.append(f'{where(line)}: unknown section [{tag}]')
    if head['tag'] == 'gd_resource' and not has_resource:
        fails.append(f'{where(head["line"])}: a [gd_resource] file needs a [resource] section')
    for rid, e in ext.items():
        if rid not in used_ext:
            warns.append(f'{where(e["line"])}: ext_resource "{rid}" ({e["path"]}) is never used')
    for rid, sline in sub.items():
        if rid not in used_sub:
            warns.append(f'{where(sline)}: sub_resource "{rid}" is never used')
    return fails, warns


def references(raw):
    """(kind, id) of each ExtResource/SubResource call outside strings; the id is read from the raw text."""
    code = strip_strings(raw)[0]          # same length as raw: offsets line up
    return [(m.group(1), raw[m.start(2):m.end(2)]) for m in REF.finditer(code)]


def inside_instance(node_path, instanced):
    parts = node_path.split('/')
    return any('/'.join(parts[:k]) in instanced for k in range(1, len(parts)))


def collect(paths):
    files, missing = [], []
    for p in map(pathlib.Path, paths):
        if p.is_dir():
            files += sorted(f for f in p.rglob('*') if f.suffix in ('.tscn', '.tres') and '.godot' not in f.parts)
        elif p.is_file():
            files.append(p)
        else:
            missing.append(str(p))
    return files, missing


def lint(paths, project=None, strict=False, out=print):
    files, missing = collect(paths)
    for m in missing:
        out(f'{TOOL}: cannot read {m}')
    if missing:
        out(f'{TOOL}: UNVERIFIED {len(missing)} paths cannot be read')
        return 3
    uids, n_fail, n_warn = {}, 0, 0
    for f in files:
        try:
            fails, warns = lint_file(f, project, uids)
        except OSError as e:
            out(f'{TOOL}: UNVERIFIED cannot read {f}: {e}')
            return 3
        if strict:
            fails, warns = fails + warns, []
        for x in fails:
            out(f'FAIL {x}')
        for x in warns:
            out(f'WARN {x}')
        n_fail += len(fails)
        n_warn += len(warns)
    summary = f'{len(files)} files, {n_fail} problems, {n_warn} warnings'
    if n_fail:
        out(f'{TOOL}: FAIL {summary}')
        return 2
    out(f'{TOOL}: PASS {summary}')
    return 0


# ---------------------------------------------------------------- selftest

GOOD = '''; a comment above the header is allowed
[gd_scene format=3]

[ext_resource type="Script" path="depot.gd" id="1"]
[ext_resource type="PackedScene" path="res://parcel_token.tscn" id="2"]

[sub_resource type="CircleShape2D" id="shape"]
radius = 12.0

[node name="Depot" type="Node2D"]
script = ExtResource("1")
metadata/route = {
"gates": [1, 2],
"name": "rooftop"
}

[node name="Pickup" type="Area2D" parent="."]

[node name="Shape" type="CollisionShape2D" parent="Pickup"]
shape = SubResource("shape")

[node name="Sign" type="Label" parent="."]
text = "Depot
[closed] on Sundays
see ExtResource(\\"zz\\") in the manual"

[node name="ParcelA" parent="." instance=ExtResource("2")]
position = Vector2(96, 0)

[node name="Shape" parent="ParcelA" index="0"]
disabled = true

[connection signal="body_entered" from="Pickup" to="." method="on_parcel"]
[connection signal="body_entered" from="ParcelA/Shape" to="." method="on_parcel"]

[editable path="ParcelA"]
'''
PARCEL = '''[gd_scene format=3 uid="uid://b7parceltoken1"]

[node name="Parcel" type="Area2D"]
'''
TRES = '''[gd_resource type="Resource" format=3]

[ext_resource type="Script" path="parcel_data.gd" id="1"]

[resource]
script = ExtResource("1")
id = &"express"
'''


def selftest():
    cases = [
        ('good', GOOD, 0, None),
        ('good_tres', TRES, 0, None),
        ('dangling_ext', GOOD.replace('script = ExtResource("1")', 'script = ExtResource("9")'), 2, 'ExtResource("9") names no'),
        ('dangling_sub', GOOD.replace('SubResource("shape")', 'SubResource("nope")'), 2, 'SubResource("nope")'),
        ('forward_sub', GOOD.replace('[sub_resource type="CircleShape2D" id="shape"]\nradius = 12.0\n\n', '')
         .replace('[editable', '[sub_resource type="CircleShape2D" id="shape"]\nradius = 12.0\n\n[editable'), 2, 'used before'),
        ('dup_ext', GOOD.replace('[ext_resource type="PackedScene"', '[ext_resource type="Script" path="depot.gd" id="1"]\n[ext_resource type="PackedScene"'),
         2, 'declared twice'),
        ('dup_sub', GOOD.replace('radius = 12.0\n', 'radius = 12.0\n\n[sub_resource type="RectangleShape2D" id="shape"]\n'), 2, 'declared twice'),
        ('missing_path', GOOD.replace('path="depot.gd"', 'path="missing_depot.gd"'), 2, 'names no file'),
        ('missing_res_path', GOOD.replace('res://parcel_token.tscn', 'res://levels/parcel_token.tscn'), 2, 'names no file'),
        ('bad_parent', GOOD.replace('parent="Pickup"]', 'parent="Pikcup"]'), 2, 'names no earlier node'),
        ('dup_sibling', GOOD.replace('[node name="Sign" type="Label"', '[node name="Pickup" type="Label"'), 2, 'two nodes named Pickup'),
        ('root_with_parent', GOOD.replace('[node name="Depot" type="Node2D"]', '[node name="Depot" type="Node2D" parent="."]'), 2, 'cannot have parent='),
        ('two_roots', GOOD + '\n[node name="Other" type="Node"]\n', 2, 'has no parent='),
        ('instance_script', GOOD + '\n[node name="Wrong" parent="." instance=ExtResource("1")]\n', 2, 'not a PackedScene'),
        ('bad_conn', GOOD.replace('from="Pickup"', 'from="Pikcup"'), 2, 'from="Pikcup" names no node'),
        ('bad_editable', GOOD.replace('[editable path="ParcelA"]', '[editable path="ParcelB"]'), 2, 'names no instanced node'),
        ('no_header', GOOD.replace('[gd_scene format=3]', ''), 2, 'first section'),
        ('tres_no_resource', TRES.replace('[resource]\n', ''), 2, 'needs a [resource]'),
        ('format2_warns', GOOD.replace('format=3', 'format=2'), 0, None),
        ('unused_warns', GOOD.replace('[ext_resource type="PackedScene"', '[ext_resource type="Script" path="depot.gd" id="7"]\n[ext_resource type="PackedScene"'), 0, None),
    ]
    bad = []
    with tempfile.TemporaryDirectory(prefix='scene-lint-') as tmp:
        root = pathlib.Path(tmp)
        (root / 'project.godot').write_text('config_version=5\n', encoding='utf-8')
        (root / 'depot.gd').write_text('extends Node2D\n', encoding='utf-8')
        (root / 'parcel_data.gd').write_text('extends Resource\n', encoding='utf-8')
        (root / 'parcel_token.tscn').write_text(PARCEL, encoding='utf-8')
        for name, text, want, needle in cases:
            f = root / f'{name}.{"tres" if "tres" in name else "tscn"}'
            f.write_text(text, encoding='utf-8')
            lines = []
            got = lint([f], out=lines.append)
            if got != want or (needle and not any(needle in x for x in lines if x.startswith('FAIL'))):
                bad.append(f'{name}: exit {got}, expected {want} with {needle!r}: {lines[:3]}')
            if name.endswith('_warns') and not any(x.startswith('WARN') for x in lines):
                bad.append(f'{name}: no WARN line')
            if name == 'good' and any(x.startswith(('FAIL', 'WARN')) for x in lines):
                bad.append(f'good: not clean: {lines}')
            f.unlink()
        lines = []
        (root / 'fx').mkdir()
        if lint([root / 'fx' / 'nothing.tscn'], out=lines.append) != 3:
            bad.append('a missing path did not exit 3')
        (root / 'fx' / 'u.tscn').write_text(PARCEL, encoding='utf-8')
        lines = []
        if lint([root / 'parcel_token.tscn', root / 'fx' / 'u.tscn'], out=lines.append) != 2 or not any('also in' in x for x in lines):
            bad.append(f'a duplicated header uid was not found: {lines}')
        lines = []
        if lint([root / 'fx' / 'u.tscn'], strict=True, out=lines.append) != 0:
            bad.append(f'--strict failed a clean file: {lines}')
        (root / 'fx' / 'w.tscn').write_text(GOOD.replace('format=3', 'format=2'), encoding='utf-8')
        lines = []
        if lint([root / 'fx' / 'w.tscn'], strict=True, out=lines.append) != 2:
            bad.append('--strict did not fail a warning')
    for b in bad:
        print(f'FAIL {b}')
    if bad:
        print(f'{TOOL}: FAIL selftest: {len(bad)} of {len(cases) + 4} cases wrong')
        return 1
    print(f'{TOOL}: PASS selftest: {len(cases) + 4} cases')
    return 0


def main(argv):
    if argv and argv[0] in ('selftest', '--selftest'):
        return selftest()
    ap = UsageParser(prog='scene_lint.py', description=__doc__.split('\n')[0])
    ap.add_argument('paths', nargs='+', metavar='PATH')
    ap.add_argument('--project', metavar='DIR', help='the folder holding project.godot (res:// root)')
    ap.add_argument('--strict', action='store_true', help='warnings fail too')
    a = ap.parse_args(argv)
    return lint(a.paths, a.project, a.strict)


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
