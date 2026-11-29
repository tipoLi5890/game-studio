#!/usr/bin/env python3
"""import_plan.py: read source models without the engine, audit them against a budget row, and
write the import plan the editor scripts in templates/ follow.

  python3 import_plan.py Art/props/ --dest /Game/CourierRun/Props --out props.plan.json
  python3 import_plan.py Art/props/ --dest /Game/CourierRun/Props \
      --budgets ART_DIRECTION.md --class pickup --out props.plan.json
  python3 import_plan.py Art/courier/Courier.fbx --dest /Game/CourierRun/Characters --out courier.plan.json
  python3 import_plan.py Art/clips/ --kind animation --skeleton /Game/CourierRun/Characters/SK_Courier \
      --dest /Game/CourierRun/Characters/Animations --out clips.plan.json
  python3 import_plan.py --selftest

Sources are files or folders (searched recursively) of .glb, .gltf and .fbx. A glTF is read in
full with the standard library (the GLB's JSON chunk, a .gltf's JSON and its buffers and images):
triangles per mesh instance in the default scene, distinct materials (a primitive with none counts
one default material), the largest side of every image a material uses (PNG and JPEG headers;
any other format is "unknown", which fails a texture gate rather than passing it), joints per
skin, clips, and megabytes on disk (2^20 bytes, external buffers and images included). An FBX is
not parsed: its kind comes from the skeleton/1 file the asset side writes beside it
(<stem>.unreal.skeleton.json from the Unreal export, else <stem>.skeleton.json; so skeletal), or
from --kind; its counts come from a glTF of the same stem beside it when there is one, else they
are unknown.

Kind: a glTF with a skinned mesh is `skeletal`; one with clips and no mesh is `animation`; the rest
`static`. --kind forces one kind for every source. An animation needs --skeleton (the skeleton
asset its clips play on); a skeletal mesh without --skeleton gets a skeleton of its own.

Budget: the numbers are flags (--target-tris, --ceiling-tris, --target-tex-px, --ceiling-tex-px,
--max-materials, --max-bones, --max-mb), or one row of the `3D budgets` table in the project's own
ART_DIRECTION.md (--budgets FILE --class NAME), read by its documented rules: `-` or empty is not
set; a row whose `calibrated` is not a date is report only; on a dated row the ceilings, max_materials,
max_bones and max_mb are gates and a count past target x 1.25 is a warning. An explicit flag always
applies and replaces the row's cell.

Exit codes: 0 PASS (every source planned, every gate held); 2 FAIL (a gate failed, a source that
does not parse, an FBX of unknown kind, an animation without --skeleton, two sources with one
destination name); 3 UNVERIFIED (a source path that does not exist, no model under the paths);
1 usage, a budgets file that cannot be read by the rules, or a failed selftest. The plan is
written with "pass": false on a FAIL, and the editor scripts refuse such a plan. The last line is
the verdict: `import_plan: PASS|FAIL|UNVERIFIED ...`. Standard library only.
"""
import argparse
import base64
import json
import pathlib
import re
import struct
import shutil
import sys
import tempfile

TOOL = 'import_plan'
EXTS = ('.glb', '.gltf', '.fbx')
KINDS = ('static', 'skeletal', 'animation')
GATES = ('target_tris', 'target_tex_px', 'ceiling_tris', 'ceiling_tex_px', 'max_materials', 'max_bones', 'max_mb')
NAME_OK = re.compile(r'^[A-Za-z0-9_]+$')
DATE = re.compile(r'^\d{4}-\d{2}-\d{2}$')
MB = float(1 << 20)


class Usage(Exception):
    """Refused input: exit 1."""


class Harness(Exception):
    """Nothing to check: exit 3."""


class Bad(Exception):
    """A source that cannot be read as what it claims to be: a FAIL for that file."""


# ---------------------------------------------------------------- glTF reading

def _image_size(data: bytes):
    if data[:8] == b'\x89PNG\r\n\x1a\n' and len(data) >= 24:
        w, h = struct.unpack('>II', data[16:24])
        return max(w, h), 'png'
    if data[:2] == b'\xff\xd8':
        i = 2
        while i + 9 < len(data):
            if data[i] != 0xFF:
                i += 1
                continue
            marker = data[i + 1]
            if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:
                i += 2
                continue
            seg = struct.unpack('>H', data[i + 2:i + 4])[0]
            if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
                h, w = struct.unpack('>HH', data[i + 5:i + 9])
                return max(w, h), 'jpeg'
            i += 2 + seg
        return None, 'jpeg'
    return None, 'unknown'


def _uri_bytes(uri: str, base: pathlib.Path, extra_files: list) -> bytes:
    if uri.startswith('data:'):
        head, _, payload = uri.partition(',')
        return base64.b64decode(payload) if head.endswith(';base64') else payload.encode('utf-8')
    path = base / uri.replace('%20', ' ')
    if not path.is_file():
        raise Bad(f'missing file {uri}')
    extra_files.append(path)
    return path.read_bytes()


def read_gltf(path: pathlib.Path) -> dict:
    data = path.read_bytes()
    bin_chunk = None
    if path.suffix.lower() == '.glb':
        if len(data) < 20 or data[:4] != b'glTF':
            raise Bad('not a GLB (no glTF header)')
        version = struct.unpack_from('<I', data, 4)[0]
        if version != 2:
            raise Bad(f'GLB version {version}; only version 2 is read')
        off, doc = 12, None
        while off + 8 <= len(data):
            length, ctype = struct.unpack_from('<I4s', data, off)
            chunk = data[off + 8:off + 8 + length]
            if ctype == b'JSON':
                doc = chunk
            elif ctype == b'BIN\x00':
                bin_chunk = chunk
            off += 8 + length
        if doc is None:
            raise Bad('GLB without a JSON chunk')
        data = doc
    try:
        gltf = json.loads(data.decode('utf-8'))
    except (UnicodeDecodeError, ValueError) as e:
        raise Bad(f'glTF JSON does not parse ({e})') from None
    if not isinstance(gltf, dict) or 'asset' not in gltf:
        raise Bad('no "asset" object: not a glTF')
    extra = []
    buffers = []
    for i, buf in enumerate(gltf.get('buffers', [])):
        if 'uri' in buf:
            buffers.append(_uri_bytes(buf['uri'], path.parent, extra))
        else:
            buffers.append(bin_chunk or b'')
    accessors = gltf.get('accessors', [])

    def count(index):
        if index is None or not (0 <= index < len(accessors)):
            raise Bad(f'accessor {index} does not exist')
        return int(accessors[index].get('count', 0))

    def mesh_tris(m):
        tris, odd = 0, 0
        for prim in m.get('primitives', []):
            mode = prim.get('mode', 4)
            n = count(prim['indices']) if 'indices' in prim else count(prim.get('attributes', {}).get('POSITION'))
            if mode == 4:
                tris += n // 3
            elif mode in (5, 6):
                tris += max(0, n - 2)
            else:
                odd += 1
        return tris, odd

    meshes, nodes = gltf.get('meshes', []), gltf.get('nodes', [])
    used = []
    scenes = gltf.get('scenes', [])
    if scenes:
        stack = list(scenes[gltf.get('scene', 0)].get('nodes', []))
        seen = set()
        while stack:
            n = stack.pop()
            if n in seen or not (0 <= n < len(nodes)):
                continue
            seen.add(n)
            node = nodes[n]
            if 'mesh' in node:
                used.append((node['mesh'], 'skin' in node))
            stack += node.get('children', [])
    else:
        used = [(i, False) for i in range(len(meshes))]
    tris = odd = 0
    materials, skinned = set(), False
    for mi, has_skin in used:
        t, o = mesh_tris(meshes[mi])
        tris, odd = tris + t, odd + o
        skinned = skinned or has_skin
        for prim in meshes[mi].get('primitives', []):
            materials.add(prim.get('material', 'default'))

    textures, images = gltf.get('textures', []), gltf.get('images', [])
    views = gltf.get('bufferViews', [])

    def texture_indices(obj, key=''):
        if isinstance(obj, dict):
            if key.endswith('Texture') and isinstance(obj.get('index'), int):
                yield obj['index']
            for k, v in obj.items():
                yield from texture_indices(v, k)
        elif isinstance(obj, list):
            for v in obj:
                yield from texture_indices(v, key)

    image_ids = set()
    mats = gltf.get('materials', [])
    for m in materials:
        if m == 'default' or not (0 <= m < len(mats)):
            continue
        for ti in texture_indices(mats[m]):
            if 0 <= ti < len(textures):
                tex = textures[ti]
                src = tex.get('source')
                if src is None:
                    for ext in (tex.get('extensions') or {}).values():
                        if isinstance(ext, dict) and isinstance(ext.get('source'), int):
                            src = ext['source']
                if src is not None:
                    image_ids.add(src)
    tex_px, tex_unknown = 0, []
    for ii in sorted(image_ids):
        if not (0 <= ii < len(images)):
            continue
        img = images[ii]
        if 'bufferView' in img:
            v = views[img['bufferView']]
            buf = buffers[v.get('buffer', 0)]
            raw = buf[v.get('byteOffset', 0):v.get('byteOffset', 0) + v['byteLength']]
        elif 'uri' in img:
            raw = _uri_bytes(img['uri'], path.parent, extra)
        else:
            raw = b''
        side, fmt = _image_size(raw)
        if side is None:
            tex_unknown.append(img.get('name') or img.get('mimeType') or f'image {ii}')
        else:
            tex_px = max(tex_px, side)
    bones = max([len(s.get('joints', [])) for s in gltf.get('skins', [])] or [0])
    clips = [a.get('name') or f'animation_{i}' for i, a in enumerate(gltf.get('animations', []))]
    if not used and clips and bones == 0:
        targets = {c.get('target', {}).get('node') for a in gltf.get('animations', []) for c in a.get('channels', [])}
        bones = len(targets - {None})
    size = path.stat().st_size + sum(p.stat().st_size for p in set(extra))
    return {'tris': tris, 'non_triangle_primitives': odd, 'meshes': len(used),
            'materials': len(materials), 'tex_px': None if tex_unknown else tex_px,
            'tex_unknown': tex_unknown, 'bones': bones, 'clips': clips, 'skinned': skinned,
            'mb': round(size / MB, 3), 'extensions_required': gltf.get('extensionsRequired', [])}


# ---------------------------------------------------------------- budget rows

def read_budget_row(path: pathlib.Path, cls: str) -> dict:
    try:
        lines = path.read_text(encoding='utf-8').splitlines()
    except OSError as e:
        raise Harness(f'{path}: {e}') from None
    start = next((i for i, l in enumerate(lines) if re.match(r'^#+\s*3D budgets\s*$', l.strip(), re.I)), None)
    if start is None:
        print(f'WARN {path}: no "3D budgets" heading; report only')
        return {'calibrated': None}
    header = None
    for line in lines[start + 1:]:
        if re.match(r'^#+\s', line.strip()) and header is None:
            break
        if not line.strip().startswith('|'):
            if header is not None:
                break
            continue
        cells = [c.strip() for c in line.strip().strip('|').split('|')]
        if header is None:
            if cells and cells[0].lower() == 'class':
                header = [c.lower() for c in cells]
            continue
        if set(''.join(cells)) <= set('-: '):
            continue
        if cells[0] == cls:
            row = dict(zip(header, cells))
            out = {}
            for g in GATES:
                v = row.get(g, '')
                if v in ('', '-'):
                    continue
                try:
                    out[g] = float(v) if g == 'max_mb' else int(v)
                except ValueError:
                    raise Usage(f'{path}: class {cls}: {g} = {v!r} is not a plain number') from None
            cal = row.get('calibrated', '-')
            if cal not in ('', '-') and not DATE.match(cal):
                raise Usage(f'{path}: class {cls}: calibrated = {cal!r} is neither a date nor -')
            out['calibrated'] = cal if DATE.match(cal or '') else None
            return out
    if header is None:
        print(f'WARN {path}: no table with a class column under "3D budgets"; report only')
        return {'calibrated': None}
    raise Usage(f'{path}: no row for class {cls!r} in "3D budgets"')


def gates_for(counts: dict, limits: dict) -> tuple:
    fails, warns = [], []
    for key, cell in (('tris', 'ceiling_tris'), ('tex_px', 'ceiling_tex_px'), ('materials', 'max_materials'),
                      ('bones', 'max_bones'), ('mb', 'max_mb')):
        if cell not in limits:
            continue
        value = counts.get(key)
        if value is None:
            fails.append(f'{cell}: {key} unknown ({counts.get("why_unknown", "not read")}), limit {limits[cell]}')
        elif value > limits[cell]:
            fails.append(f'{cell}: {key} {value} > {limits[cell]}')
    for key, cell in (('tris', 'target_tris'), ('tex_px', 'target_tex_px')):
        if cell in limits and counts.get(key) is not None and counts[key] > limits[cell] * 1.25:
            warns.append(f'{key} {counts[key]} is past {cell} {limits[cell]} x 1.25')
    return fails, warns


# ---------------------------------------------------------------- planning

def collect(paths: list) -> list:
    files = []
    for p in paths:
        p = pathlib.Path(p).expanduser()
        if p.is_dir():
            files += sorted(f for f in p.rglob('*') if f.is_file() and f.suffix.lower() in EXTS)
        elif p.is_file():
            files.append(p)
        else:
            raise Harness(f'{p}: no such file or folder')
    # an FBX and a glTF of one stem are one model: the FBX is imported, the glTF read for counts
    stems = {(f.parent, f.stem) for f in files if f.suffix.lower() == '.fbx'}
    files = [f for f in files if f.suffix.lower() == '.fbx' or (f.parent, f.stem) not in stems]
    if not files:
        raise Harness('no .glb, .gltf or .fbx under the paths given')
    return files


def plan_one(src: pathlib.Path, args) -> dict:
    item = {'source': str(src.resolve()), 'format': src.suffix.lower().lstrip('.'),
            'destination_path': args.dest, 'destination_name': re.sub(r'[^A-Za-z0-9_]', '_', src.stem),
            'problems': [], 'warnings': []}
    counts = {}
    try:
        if item['format'] in ('glb', 'gltf'):
            counts = read_gltf(src)
            kind = 'skeletal' if counts['skinned'] else ('animation' if counts['meshes'] == 0 and counts['clips'] else 'static')
        else:
            sidecar = next((src.with_name(src.stem + s) for s in ('.unreal.skeleton.json', '.skeleton.json')
                            if src.with_name(src.stem + s).is_file()), None)
            kind = None
            if sidecar is not None:
                try:
                    skel = json.loads(sidecar.read_text(encoding='utf-8'))
                except ValueError:
                    raise Bad(f'{sidecar.name} does not parse') from None
                if skel.get('schema') == 'skeleton/1' and isinstance(skel.get('bones'), list):
                    kind = 'skeletal'
                    counts['bones'] = sum(1 for b in skel['bones'] if b.get('deform', True))
                    item['skeleton_json'] = str(sidecar.resolve())
            pair = next((src.with_suffix(s) for s in ('.glb', '.gltf') if src.with_suffix(s).is_file()), None)
            if pair:
                pc = read_gltf(pair)
                pc_bones = counts.get('bones')
                counts.update(pc)
                if pc_bones is not None:
                    counts['bones'] = pc_bones
                item['counts_from'] = str(pair.resolve())
            else:
                for k in ('tris', 'materials', 'tex_px'):
                    counts.setdefault(k, None)
                counts['why_unknown'] = 'an FBX is not parsed and no glTF of the same stem sits beside it'
                counts['mb'] = round(src.stat().st_size / MB, 3)
    except Bad as e:
        item['kind'] = args.kind or 'unknown'
        item['problems'].append(f'does not parse: {e}')
        item['counts'] = {}
        return item
    if args.kind:
        kind = args.kind
    item['kind'] = kind or 'unknown'
    if kind is None:
        item['problems'].append('kind unknown: an FBX without a skeleton/1 file beside it; give --kind')
    if counts.get('tex_unknown'):
        counts['why_unknown'] = 'image format not read: ' + ', '.join(counts['tex_unknown'][:3])
    if kind == 'animation':
        if not args.skeleton:
            item['problems'].append('an animation needs --skeleton, the skeleton asset its clips play on')
        for k in ('tris', 'materials', 'tex_px'):
            counts.pop(k, None)
    if kind in ('skeletal', 'animation') and args.skeleton:
        item['skeleton'] = args.skeleton
    if kind == 'skeletal' and not args.skeleton:
        item['warnings'].append('no --skeleton: the import makes a skeleton of its own')
    if counts.get('non_triangle_primitives'):
        item['warnings'].append(f"{counts['non_triangle_primitives']} primitives are points or lines; not counted")
    if counts.get('extensions_required'):
        item['warnings'].append('extensionsRequired: ' + ', '.join(counts['extensions_required']))
    if item['destination_name'] != src.stem:
        item['warnings'].append(f'destination name {item["destination_name"]} (letters, digits and _ only)')
    item['counts'] = {k: v for k, v in counts.items() if k not in ('tex_unknown', 'why_unknown', 'skinned')}
    item['clips'] = counts.get('clips', [])
    fails, warns = gates_for(counts, args.limits)
    item['problems'] += fails
    item['warnings'] += warns
    return item


def run(args) -> int:
    limits, report_only = {}, False
    if args.budgets:
        if not args.cls:
            raise Usage('--budgets needs --class')
        row = read_budget_row(pathlib.Path(args.budgets), args.cls)
        if row.get('calibrated'):
            limits = {k: v for k, v in row.items() if k in GATES}
        else:
            report_only = True
    for g in GATES:
        v = getattr(args, g)
        if v is not None:
            limits[g] = v
    args.limits = limits
    if not args.dest.startswith('/Game/'):
        raise Usage(f'--dest {args.dest}: a content path starts with /Game/')
    files = collect(args.sources)
    items = [plan_one(f, args) for f in files]
    names = {}
    for it in items:
        key = (it['destination_path'], it['destination_name'].lower())
        names.setdefault(key, []).append(it)
    for (_d, _n), group in names.items():
        if len(group) > 1:
            for it in group:
                it['problems'].append(f'destination {it["destination_path"]}/{it["destination_name"]} is shared by {len(group)} sources')
    if report_only:
        print(f'WARN class {args.cls}: no calibrated budget row; report only' + (' (explicit flags still apply)' if limits else ''))
    elif not limits:
        print('WARN no budget given: counts reported, no gate checked')
    bad = 0
    for it in items:
        c = it['counts']
        shown = ', '.join(f'{k} {c[k]}' for k in ('tris', 'materials', 'tex_px', 'bones', 'mb') if k in c)
        print(f"{pathlib.Path(it['source']).name}: {it['kind']}, {shown or 'no counts'}"
              + (f", {len(it['clips'])} clips" if it.get('clips') else ''))
        for w in it['warnings']:
            print(f"WARN {pathlib.Path(it['source']).name}: {w}")
        for p in it['problems']:
            print(f"FAIL {pathlib.Path(it['source']).name}: {p}")
        bad += bool(it['problems'])
    plan = {'tool': TOOL, 'pass': bad == 0, 'dest': args.dest, 'budget': limits,
            'budget_class': args.cls, 'report_only': report_only, 'items': items}
    if args.out:
        out = pathlib.Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(plan, indent=2) + '\n', encoding='utf-8')
    kinds = {k: sum(1 for it in items if it['kind'] == k) for k in KINDS}
    summary = (f"{len(items)} sources ({kinds['static']} static, {kinds['skeletal']} skeletal, "
               f"{kinds['animation']} animation), {len(limits)} limits" + (f'; plan {args.out}' if args.out else ''))
    if bad:
        print(f'{TOOL}: FAIL {bad} of {len(items)} sources; {summary}')
        return 2
    print(f'{TOOL}: PASS {summary}')
    return 0


# ---------------------------------------------------------------- selftest

def _png(w, h) -> bytes:
    return b'\x89PNG\r\n\x1a\n' + struct.pack('>I4sII', 13, b'IHDR', w, h) + b'\x08\x06\x00\x00\x00' + b'\x00' * 4


def _jpeg(w, h) -> bytes:
    return b'\xff\xd8' + b'\xff\xe0' + struct.pack('>H', 4) + b'\x00\x00' + b'\xff\xc0' + struct.pack('>HBHHB', 11, 8, h, w, 1) + b'\x00' * 3


def _glb(doc: dict, binary: bytes) -> bytes:
    js = json.dumps(doc).encode('utf-8')
    js += b' ' * ((4 - len(js) % 4) % 4)
    binary += b'\x00' * ((4 - len(binary) % 4) % 4)
    body = struct.pack('<I4s', len(js), b'JSON') + js + struct.pack('<I4s', len(binary), b'BIN\x00') + binary
    return struct.pack('<4sII', b'glTF', 2, 12 + len(body)) + body


def _prop_doc(image_bytes_len, tris=12, material=True, mime='image/png') -> dict:
    prim = {'attributes': {'POSITION': 0}, 'indices': 1}
    if material:
        prim['material'] = 0
    doc = {'asset': {'version': '2.0'}, 'scene': 0, 'scenes': [{'nodes': [0, 1]}],
           'nodes': [{'mesh': 0}, {'mesh': 0}], 'meshes': [{'primitives': [prim]}],
           'accessors': [{'count': 8, 'type': 'VEC3', 'componentType': 5126},
                         {'count': tris * 3, 'type': 'SCALAR', 'componentType': 5123}],
           'buffers': [{'byteLength': image_bytes_len}],
           'bufferViews': [{'buffer': 0, 'byteOffset': 0, 'byteLength': image_bytes_len}]}
    if material:
        doc['materials'] = [{'pbrMetallicRoughness': {'baseColorTexture': {'index': 0}}}]
        doc['textures'] = [{'source': 0}]
        doc['images'] = [{'bufferView': 0, 'mimeType': mime}]
    return doc


def selftest() -> int:
    tmp = pathlib.Path(tempfile.mkdtemp(prefix='import-plan-'))
    try:
        return _selftest(tmp)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _selftest(tmp: pathlib.Path) -> int:
    props, chars, clips, broken = tmp / 'props', tmp / 'chars', tmp / 'clips', tmp / 'broken'
    for d in (props, chars, clips, broken):
        d.mkdir()
    png = _png(1024, 512)
    (props / 'parcel_crate.glb').write_bytes(_glb(_prop_doc(len(png)), png))
    (props / 'vent_cap.glb').write_bytes(_glb(_prop_doc(len(png), tris=4, material=False), png))
    jpg = _jpeg(256, 2048)
    (props / 'sign.bin').write_bytes(jpg)
    sign = _prop_doc(len(jpg), tris=2, mime='image/jpeg')
    sign['buffers'] = [{'byteLength': len(jpg), 'uri': 'sign.bin'}]
    (props / 'sign.gltf').write_text(json.dumps(sign), encoding='utf-8')
    skinned = {'asset': {'version': '2.0'}, 'scene': 0, 'scenes': [{'nodes': [0]}],
               'nodes': [{'mesh': 0, 'skin': 0}, {'name': 'pelvis'}, {'name': 'spine_01'}, {'name': 'spine_02'}],
               'meshes': [{'primitives': [{'attributes': {'POSITION': 0}, 'indices': 1, 'material': 0}]}],
               'materials': [{}], 'skins': [{'joints': [1, 2, 3]}],
               'accessors': [{'count': 30}, {'count': 300}],
               'animations': [{'name': 'Idle', 'channels': [{'target': {'node': 1}}]}]}
    (chars / 'Courier.glb').write_bytes(_glb(skinned, b''))
    (chars / 'Courier.fbx').write_bytes(b'Kaydara FBX Binary  \x00')
    (chars / 'Courier.unreal.skeleton.json').write_text(json.dumps({'schema': 'skeleton/1', 'up': '+Z', 'bones': [
        {'name': 'root', 'parent': None, 'deform': False}, {'name': 'pelvis', 'parent': 'root'},
        {'name': 'spine_01', 'parent': 'pelvis'}]}), encoding='utf-8')
    anim = {'asset': {'version': '2.0'}, 'scene': 0, 'scenes': [{'nodes': [0]}],
            'nodes': [{'name': 'pelvis', 'children': [1]}, {'name': 'spine_01'}],
            'animations': [{'name': 'Vault', 'channels': [{'target': {'node': 0}}, {'target': {'node': 1}}]}]}
    (clips / 'Vault.glb').write_bytes(_glb(anim, b''))
    (broken / 'bad.glb').write_bytes(b'glTF' + b'\x02\x00\x00\x00' + b'\x00' * 8)
    (broken / 'mystery.fbx').write_bytes(b'Kaydara FBX Binary  \x00')
    webp = b'RIFF\x00\x00\x00\x00WEBPVP8 '
    (broken / 'webp_prop.glb').write_bytes(_glb(_prop_doc(len(webp), mime='image/webp'), webp))
    art = tmp / 'ART_DIRECTION.md'
    art.write_text('# Art\n\n## 3D\n\n### 3D budgets\n\n'
                   '| class | preset | target_tris | target_tex_px | ceiling_tris | ceiling_tex_px | max_materials | max_bones | max_mb | lod_ratio | calibrated | note |\n'
                   '|---|---|---|---|---|---|---|---|---|---|---|---|\n'
                   '| pickup | Small | 16 | 512 | 30 | 2048 | 1 | - | 1 | - | 2026-01-15 | parcel |\n'
                   '| env-prop | - | - | - | 10 | - | - | - | - | - | - | - |\n'
                   '| broken-row | - | - | - | - | - | - | - | - | - | soon | - |\n', encoding='utf-8')
    results = []

    def case(label, want, argv, check=None):
        code = main(argv)
        ok = code == want and (check is None or check())
        results.append(ok)
        print(f'{"ok  " if ok else "FAIL"} {label}: exit {code} (want {want})')

    dest = ['--dest', '/Game/CourierRun/Props']
    out = tmp / 'props.plan.json'

    def plan_has(**want):
        plan = json.loads(out.read_text(encoding='utf-8'))
        items = {pathlib.Path(i['source']).name: i for i in plan['items']}
        return all(eval_path(items, k) == v for k, v in want.items())

    def eval_path(items, key):
        name, _, field = key.partition('__')
        node = items.get(name.replace('_DOT_', '.'), {})
        for part in field.split('__'):
            node = node.get(part) if isinstance(node, dict) else None
        return node

    case('static props counted, no budget', 0, [str(props)] + dest + ['--out', str(out)],
         lambda: plan_has(**{'parcel_crate_DOT_glb__counts__tris': 24, 'parcel_crate_DOT_glb__counts__tex_px': 1024,
                             'vent_cap_DOT_glb__counts__materials': 1, 'sign_DOT_gltf__counts__tex_px': 2048,
                             'parcel_crate_DOT_glb__kind': 'static'}))
    case('a dated row: 24 tris against ceiling 30 passes, warns past target', 0,
         [str(props / 'parcel_crate.glb')] + dest + ['--budgets', str(art), '--class', 'pickup'])
    case('a dated row: the jpeg sign is 2048 px against a 2048 ceiling, materials 1', 0,
         [str(props / 'sign.gltf')] + dest + ['--budgets', str(art), '--class', 'pickup'])
    case('an explicit ceiling the crate exceeds', 2, [str(props / 'parcel_crate.glb')] + dest + ['--ceiling-tris', '20'])
    case('an undated row is report only', 0, [str(props)] + dest + ['--budgets', str(art), '--class', 'env-prop'])
    case('a calibrated cell that is not a date is refused', 1,
         [str(props)] + dest + ['--budgets', str(art), '--class', 'broken-row'])
    case('a class the table lacks is refused', 1, [str(props)] + dest + ['--budgets', str(art), '--class', 'nope'])
    case('an unknown image format fails a texture gate', 2,
         [str(broken / 'webp_prop.glb')] + dest + ['--ceiling-tex-px', '4096'])
    out = tmp / 'courier.plan.json'
    case('an FBX with its skeleton/1 file is skeletal, counts from the GLB beside it', 0,
         [str(chars)] + ['--dest', '/Game/CourierRun/Characters', '--max-bones', '3', '--out', str(out)],
         lambda: plan_has(**{'Courier_DOT_fbx__kind': 'skeletal', 'Courier_DOT_fbx__counts__bones': 2,
                             'Courier_DOT_fbx__counts__tris': 100}))
    (tmp / 'plain').mkdir()
    (tmp / 'plain' / 'Courier.fbx').write_bytes(b'Kaydara FBX Binary  \x00')
    (tmp / 'plain' / 'Courier.skeleton.json').write_text(
        (chars / 'Courier.unreal.skeleton.json').read_text(encoding='utf-8'), encoding='utf-8')
    case('an FBX with <stem>.skeleton.json beside it is skeletal too', 0,
         [str(tmp / 'plain' / 'Courier.fbx'), '--dest', '/Game/CourierRun/Characters', '--out', str(out)],
         lambda: plan_has(**{'Courier_DOT_fbx__kind': 'skeletal', 'Courier_DOT_fbx__counts__bones': 2}))
    case('an animation without --skeleton fails', 2, [str(clips)] + ['--dest', '/Game/CourierRun/Characters/Animations'])
    case('an animation with --skeleton passes', 0, [str(clips), '--skeleton', '/Game/CourierRun/Characters/SK_Courier',
                                                    '--dest', '/Game/CourierRun/Characters/Animations'])
    case('a GLB that does not parse fails', 2, [str(broken / 'bad.glb')] + dest)
    case('an FBX with no skeleton file and no --kind fails', 2, [str(broken / 'mystery.fbx')] + dest)
    case('--kind static plans it', 0, [str(broken / 'mystery.fbx'), '--kind', 'static'] + dest)
    case('an FBX with unknown counts fails a set ceiling', 2,
         [str(broken / 'mystery.fbx'), '--kind', 'static', '--ceiling-tris', '1000'] + dest)
    (tmp / 'dupes' / 'a').mkdir(parents=True)
    (tmp / 'dupes' / 'b').mkdir()
    (tmp / 'dupes' / 'a' / 'Crate.glb').write_bytes((props / 'vent_cap.glb').read_bytes())
    (tmp / 'dupes' / 'b' / 'crate.glb').write_bytes((props / 'vent_cap.glb').read_bytes())
    case('two sources, one destination name', 2, [str(tmp / 'dupes')] + dest)
    case('a missing source', 3, [str(tmp / 'nowhere')] + dest)
    (tmp / 'empty').mkdir()
    case('a folder with no model', 3, [str(tmp / 'empty')] + dest)
    case('a destination outside /Game/', 1, [str(props), '--dest', 'CourierRun/Props'])
    case('an unknown flag', 1, ['--no-such-flag'])
    good = all(results)
    print(f'{TOOL} selftest: {"PASS" if good else "FAIL"} {sum(results)}/{len(results)}')
    return 0 if good else 1


class UsageParser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        self.exit(1, f'{self.prog}: error: {message}\n')


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] in ('selftest', '--selftest'):
        return selftest()
    ap = UsageParser(prog=TOOL, description=__doc__.split('\n')[0])
    ap.add_argument('sources', nargs='+', help='model files or folders')
    ap.add_argument('--dest', required=True, help='the content folder, /Game/...')
    ap.add_argument('--kind', choices=KINDS, help='force one kind for every source')
    ap.add_argument('--skeleton', help='the skeleton asset (/Game/...) skeletal meshes and clips go onto')
    ap.add_argument('--budgets', metavar='ART_DIRECTION.md', help="the project's art direction file")
    ap.add_argument('--class', dest='cls', help='the row of its 3D budgets table')
    for g in GATES:
        ap.add_argument('--' + g.replace('_', '-'), dest=g, type=float if g == 'max_mb' else int,
                        help=f'{g} (replaces the row\'s cell)')
    ap.add_argument('--out', help='write the plan JSON here')
    try:
        args = ap.parse_args(argv)
    except SystemExit as e:
        return int(e.code) if isinstance(e.code, int) else 1
    try:
        return run(args)
    except Usage as e:
        print(f'{TOOL}: error: {e}', file=sys.stderr)
        return 1
    except Harness as e:
        print(f'{TOOL}: UNVERIFIED {e}')
        return 3


if __name__ == '__main__':
    sys.exit(main())
