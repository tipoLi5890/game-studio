#!/usr/bin/env python3
"""role_map_chains.py: an IK Rig chain plan from a role map, checked against the skeleton, with the
optional bone-names and secondary-motion files checked beside it. No engine.

  python3 role_map_chains.py --role-map courier.role-map.json --skeleton Courier.unreal.skeleton.json \
      --out courier.chains.json
  python3 role_map_chains.py --role-map courier.role-map.json --skeleton Courier.unreal.skeleton.json \
      --bone-names courier.bone-names.json --secondary courier.secondary.json --out courier.chains.json
  python3 role_map_chains.py --selftest

Inputs (the asset side's contracts):
  --role-map   role-map/1: contract role -> source bone (or candidates, the first present wins; a
               name also matches with its namespace stripped). A map with "review": true was
               suggested and never read by a person: refused as a FAIL.
  --skeleton   skeleton/1: every exported bone with its parent (<stem>.unreal.skeleton.json, the
               file the Unreal export writes beside the FBX).
  --bone-names bone-names/1 with "engine": "unreal" (optional): the engine-side name for each role.
               Another engine's file is a FAIL. Each "bone" must be the role map's bone for that role
               (the file is derived from the map, never edited) and exist in the skeleton.
  --secondary  secondary/2 (optional; secondary/1 read with a WARN): every chain's bones and parent
               exist and form a parent-to-child path, its roles agree with the role map, and each
               collider's bones exist (or are found through their role).

The plan: the retarget root (the Hips bone), the root motion bone (Root's, when mapped), and one
chain per limb: Spine, Neck, Head, LeftClavicle, LeftArm, LeftLeg, LeftToes and the right side,
plus LeftThumb, LeftIndex, LeftMiddle, LeftRing, LeftLittle per hand unless --no-fingers. Each
chain's end is its start or a descendant of it in the skeleton. With --bone-names each chain also
carries the engine-side names of its start and end. With --secondary the plan lists each spring
chain as AnimDynamics (no body colliders) or RigidBody (colliders through the Physics Asset), with
the asset side's numbers as hints. templates/build_ik_rig.py and build_retargeter.py read the plan.

Exit codes: 0 PASS; 2 FAIL (a required role unmapped or its bone absent, a chain that is not a
path, a review map, a bone-names file for another engine or out of step with the map, a broken
secondary chain); 3 UNVERIFIED (an input file missing or not JSON); 1 usage, a file stamped as
another contract, or a failed selftest. The last line is the verdict:
`role_map_chains: PASS|FAIL|UNVERIFIED ...`. Standard library only.
"""
import argparse
import json
import pathlib
import shutil
import sys
import tempfile

TOOL = 'role_map_chains'
REQUIRED = ['Hips', 'Spine', 'Head'] + [f'{r}.{s}' for s in 'LR' for r in
                                         ('UpperArm', 'LowerArm', 'Hand', 'UpperLeg', 'LowerLeg', 'Foot')]
SIDES = (('L', 'Left'), ('R', 'Right'))
FINGERS = ('Thumb', 'Index', 'Middle', 'Ring', 'Little')
CORE_CHAINS = {'Spine', 'Head', 'LeftArm', 'RightArm', 'LeftLeg', 'RightLeg'}


class Usage(Exception):
    """Refused input: exit 1."""


class Harness(Exception):
    """An input that could not be read: exit 3."""


def load(path: str, stamp: str, warns: list) -> dict:
    p = pathlib.Path(path)
    if not p.is_file():
        raise Harness(f'{path}: no such file')
    try:
        doc = json.loads(p.read_text(encoding='utf-8-sig'))
    except ValueError as e:
        raise Harness(f'{path}: not JSON ({e})') from None
    if isinstance(doc, list) and stamp == 'skeleton/1':
        warns.append(f'WARN {p.name}: an unstamped bone list, read as skeleton/1')
        return {'schema': stamp, 'bones': doc}
    if not isinstance(doc, dict):
        raise Usage(f'{path}: not a JSON object')
    got = doc.get('schema')
    name = stamp.split('/')[0]
    if got is None:
        warns.append(f'WARN {p.name}: no "schema" stamp, read as {stamp}')
    elif got != stamp:
        if name == 'secondary' and got == 'secondary/1':
            warns.append(f'WARN {p.name}: secondary/1, the previous major; its roles are ignored')
        else:
            raise Usage(f'{path}: stamped {got!r}, expected {stamp!r}')
    return doc


def strip_ns(name: str) -> str:
    return name.rsplit(':', 1)[-1]


class Skeleton:
    def __init__(self, doc: dict):
        bones = doc.get('bones')
        if isinstance(bones, dict):
            bones = [dict(v, name=k) if isinstance(v, dict) else {'name': k, 'parent': v} for k, v in bones.items()]
        if not isinstance(bones, list) or not bones:
            raise Usage('skeleton: no bones')
        self.parent = {}
        for b in bones:
            if not isinstance(b, dict) or 'name' not in b:
                raise Usage('skeleton: a bone without a name')
            self.parent[b['name']] = b.get('parent')
        self.by_stripped = {strip_ns(n): n for n in self.parent}

    def find(self, name: str):
        if name in self.parent:
            return name
        return self.by_stripped.get(strip_ns(name))

    def is_descendant(self, bone: str, ancestor: str) -> bool:
        seen = set()
        while bone is not None and bone not in seen:
            if bone == ancestor:
                return True
            seen.add(bone)
            bone = self.parent.get(bone)
        return False


def resolve(role_map: dict, skel: Skeleton) -> tuple:
    bones = role_map.get('bones')
    if not isinstance(bones, dict):
        raise Usage('role map: no "bones" object')
    resolved, absent = {}, {}
    for role, value in bones.items():
        candidates = value if isinstance(value, list) else [value]
        hit = next((skel.find(c) for c in candidates if isinstance(c, str) and skel.find(c)), None)
        if hit:
            resolved[role] = hit
        else:
            absent[role] = candidates
    return resolved, absent


def chains_for(r: dict, skel: Skeleton, fingers: bool) -> tuple:
    chains, problems = [], []

    def add(name, start_role, end_role):
        if start_role not in r or end_role not in r:
            return
        start, end = r[start_role], r[end_role]
        if not skel.is_descendant(end, start):
            problems.append(f'FAIL chain {name}: {end} ({end_role}) is not {start} ({start_role}) or below it')
            return
        chains.append({'name': name, 'start': start, 'end': end, 'start_role': start_role, 'end_role': end_role})

    top = next((x for x in ('UpperChest', 'Chest', 'Spine') if x in r), 'Spine')
    add('Spine', 'Spine', top)
    add('Neck', 'Neck', 'Neck')
    add('Head', 'Head', 'Head')
    for s, side in SIDES:
        add(f'{side}Clavicle', f'Shoulder.{s}', f'Shoulder.{s}')
        add(f'{side}Arm', f'UpperArm.{s}', f'Hand.{s}')
        add(f'{side}Leg', f'UpperLeg.{s}', f'Foot.{s}')
        add(f'{side}Toes', f'Toes.{s}', f'Toes.{s}')
        if fingers:
            for f in FINGERS:
                last = next((f'{f}{i}.{s}' for i in (3, 2, 1) if f'{f}{i}.{s}' in r), None)
                if last:
                    add(f'{side}{f}', f'{f}1.{s}', last)
    for s, side in SIDES:
        for mid, chain, a, b in ((f'LowerArm.{s}', f'{side}Arm', f'UpperArm.{s}', f'Hand.{s}'),
                                 (f'LowerLeg.{s}', f'{side}Leg', f'UpperLeg.{s}', f'Foot.{s}')):
            if mid in r and a in r and b in r and not (skel.is_descendant(r[mid], r[a]) and skel.is_descendant(r[b], r[mid])):
                problems.append(f'FAIL chain {chain}: {r[mid]} ({mid}) does not lie between {r[a]} and {r[b]}')
    return chains, problems


def check_bone_names(doc: dict, r: dict, skel: Skeleton, chains: list) -> list:
    problems = []
    for key in ('tool', 'engine', 'preset', 'names'):
        if key not in doc:
            problems.append(f'FAIL bone-names: required key {key!r} missing (a producer bug)')
    if problems:
        return problems
    if doc['engine'] != 'unreal':
        return [f"FAIL bone-names: the file is for engine {doc['engine']!r}, not unreal"]
    by_role, seen = {}, {}
    for entry in doc['names']:
        role, eng, bone = entry.get('role'), entry.get('engine'), entry.get('bone')
        if not (role and eng and bone):
            problems.append(f'FAIL bone-names: an entry without role, engine and bone: {entry}')
            continue
        if role not in r:
            problems.append(f'FAIL bone-names: {role} ({bone}) is not a mapped role of the role map: rebuild it from the map')
        elif skel.find(bone) != r[role]:
            where = 'not in the skeleton' if skel.find(bone) is None else f'{r[role]} in the role map'
            problems.append(f'FAIL bone-names: {role} is {bone} there and {where}: rebuild it from the map')
        if eng in seen:
            problems.append(f'FAIL bone-names: engine name {eng} used for {seen[eng]} and {role}')
        seen[eng] = role
        by_role[role] = eng
    for c in chains:
        if c['start_role'] in by_role:
            c['engine_start'] = by_role[c['start_role']]
        if c['end_role'] in by_role:
            c['engine_end'] = by_role[c['end_role']]
    return problems


def check_secondary(doc: dict, r: dict, skel: Skeleton, warns: list) -> tuple:
    problems, out, colliders = [], [], []
    stamped2 = doc.get('schema') == 'secondary/2'
    for key in ('tool', 'character', 'chains', 'colliders'):
        if key not in doc:
            problems.append(f'FAIL secondary: required key {key!r} missing (a producer bug)')
    if problems:
        return problems, out, colliders

    def by_role(role):
        return r.get(role) if (stamped2 and role) else None

    for col in doc['colliders']:
        ends = []
        for key in ('a', 'b') if col.get('shape') == 'capsule' else ('a',):
            bone = col.get(key)
            found = skel.find(bone) if bone else None
            if not found and by_role(col.get(f'{key}_role')):
                found = by_role(col.get(f'{key}_role'))
                warns.append(f"WARN secondary: collider {col.get('name')}: {key} found by its role as {found}")
            if not found:
                problems.append(f"FAIL secondary: collider {col.get('name')}: bone {bone!r} is not in the skeleton")
            ends.append(found)
        colliders.append({'name': col.get('name'), 'shape': col.get('shape'), 'bones': ends, 'radius': col.get('radius')})
    for ch in doc['chains']:
        name, bones = ch.get('name', '?'), ch.get('bones') or []
        parent = skel.find(ch.get('parent') or '')
        if not parent and by_role(ch.get('parent_role')):
            parent = by_role(ch['parent_role'])
            warns.append(f'WARN secondary: chain {name}: parent found by its role as {parent}')
        if not parent:
            problems.append(f"FAIL secondary: chain {name}: parent {ch.get('parent')!r} is not in the skeleton")
        elif stamped2 and ch.get('parent_role') in r and r[ch['parent_role']] != parent:
            problems.append(f"FAIL secondary: chain {name}: parent {parent} but its role {ch['parent_role']} is {r[ch['parent_role']]}")
        if len(bones) < 2:
            problems.append(f'FAIL secondary: chain {name}: fewer than two bones')
            continue
        missing = [b for b in bones if skel.find(b) is None]
        if missing:
            problems.append(f"FAIL secondary: chain {name}: {', '.join(missing[:4])} not in the skeleton "
                            '(export the rig with its spring chains)')
            continue
        prev = parent
        for b in bones:
            if prev and skel.parent.get(skel.find(b)) != prev:
                problems.append(f'FAIL secondary: chain {name}: {b} is not a child of {prev}')
                break
            prev = skel.find(b)
        uses = ch.get('colliders')
        route = 'RigidBody' if doc['colliders'] and uses != [] else 'AnimDynamics'
        out.append({'name': name, 'kind': ch.get('kind'), 'parent': parent, 'bound_bone': bones[0],
                    'chain_end': bones[-1], 'bones': bones, 'route': route,
                    'hints': {k: ch.get(k) for k in ('stiffness', 'drag', 'gravity', 'max_angle_deg', 'radius',
                                                     'wind', 'inertia') if k in ch}})
    return problems, out, colliders


def run(a) -> int:
    warns = []
    try:
        role_map = load(a.role_map, 'role-map/1', warns)
        skel = Skeleton(load(a.skeleton, 'skeleton/1', warns))
        names_doc = load(a.bone_names, 'bone-names/1', warns) if a.bone_names else None
        sec_doc = load(a.secondary, 'secondary/2', warns) if a.secondary else None
        resolved, absent = resolve(role_map, skel)
    except Usage as e:
        print(f'{TOOL}: error: {e}', file=sys.stderr)
        return 1
    except Harness as e:
        print(f'{TOOL}: UNVERIFIED {e}')
        return 3
    problems = []
    if role_map.get('review'):
        problems.append('FAIL role map: "review" is true: a suggested map nobody has read; read every row, then drop the flag')
    for role in REQUIRED:
        if role not in resolved:
            why = f"its bone {', '.join(absent[role])} is not in the skeleton" if role in absent else 'not in the role map'
            problems.append(f'FAIL role {role}: {why}')
    for role, cands in sorted(absent.items()):
        if role not in REQUIRED:
            warns.append(f"WARN role {role}: {', '.join(cands)} not in the skeleton; its chain is left out")
    chains, chain_problems = chains_for(resolved, skel, not a.no_fingers)
    problems += chain_problems
    if names_doc is not None:
        problems += check_bone_names(names_doc, resolved, skel, chains)
    secondary, colliders = [], []
    if sec_doc is not None:
        p, secondary, colliders = check_secondary(sec_doc, resolved, skel, warns)
        problems += p
    plan = {'tool': TOOL, 'pass': not problems, 'retarget_root': resolved.get('Hips'),
            'root_motion_bone': resolved.get('Root'), 'chains': chains, 'secondary': secondary,
            'colliders': colliders, 'problems': problems, 'warnings': warns}
    for line in warns + problems:
        print(line)
    for c in chains:
        extra = f" (engine {c.get('engine_start')} .. {c.get('engine_end')})" if 'engine_start' in c else ''
        print(f"chain {c['name']}: {c['start']} .. {c['end']}{extra}")
    for s in secondary:
        print(f"spring {s['name']}: {s['route']}, bound bone {s['bound_bone']}, chain end {s['chain_end']}")
    if a.out:
        out = pathlib.Path(a.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(plan, indent=2) + '\n', encoding='utf-8')
    n = len(problems)
    summary = (f'{len(chains)} chains, root {plan["retarget_root"]}, {len(secondary)} spring chains, '
               f'{len(colliders)} colliders, {len(resolved)} roles mapped')
    if problems:
        print(f'{TOOL}: FAIL {n} problem{"" if n == 1 else "s"}; {summary}')
        return 2
    print(f'{TOOL}: PASS {summary}' + (f'; plan {a.out}' if a.out else ''))
    return 0


# ---------------------------------------------------------------- selftest

def _skeleton() -> dict:
    b = [('root', None), ('pelvis', 'root'), ('spine_a', 'pelvis'), ('spine_b', 'spine_a'), ('neck', 'spine_b'),
         ('head', 'neck')]
    for s in 'lr':
        b += [(f'clav_{s}', 'spine_b'), (f'arm_{s}', f'clav_{s}'), (f'fore_{s}', f'arm_{s}'), (f'hand_{s}', f'fore_{s}'),
              (f'thigh_{s}', 'pelvis'), (f'shin_{s}', f'thigh_{s}'), (f'foot_{s}', f'shin_{s}'), (f'toe_{s}', f'foot_{s}'),
              (f'thumb1_{s}', f'hand_{s}'), (f'thumb2_{s}', f'thumb1_{s}'), (f'thumb3_{s}', f'thumb2_{s}'),
              (f'sock_{s}', f'hand_{s}')]
    b += [('cc_hood_01.x', 'head'), ('cc_hood_02.x', 'cc_hood_01.x'), ('cc_hood_end.x', 'cc_hood_02.x')]
    return {'schema': 'skeleton/1', 'up': '+Z', 'bones': [{'name': n, 'parent': p} for n, p in b]}


def _role_map() -> dict:
    m = {'Root': 'root', 'Hips': 'pelvis', 'Spine': 'spine_a', 'Chest': 'spine_b', 'Neck': 'neck', 'Head': ['Head', 'head']}
    for s, low in (('L', 'l'), ('R', 'r')):
        m.update({f'Shoulder.{s}': f'clav_{low}', f'UpperArm.{s}': f'arm_{low}', f'LowerArm.{s}': f'fore_{low}',
                  f'Hand.{s}': f'hand_{low}', f'UpperLeg.{s}': f'thigh_{low}', f'LowerLeg.{s}': f'shin_{low}',
                  f'Foot.{s}': f'foot_{low}', f'Toes.{s}': f'toe_{low}', f'Thumb1.{s}': f'thumb1_{low}',
                  f'Thumb2.{s}': f'thumb2_{low}', f'Thumb3.{s}': f'thumb3_{low}'})
    return {'schema': 'role-map/1', 'name': 'arp', 'bones': m}


def _names(engine='unreal') -> dict:
    return {'schema': 'bone-names/1', 'tool': 'contract_map.py', 'engine': engine, 'preset': 'arp',
            'names': [{'role': 'Hips', 'engine': 'pelvis', 'bone': 'pelvis'},
                      {'role': 'Spine', 'engine': 'spine_01', 'bone': 'spine_a'},
                      {'role': 'Chest', 'engine': 'spine_03', 'bone': 'spine_b'}]}


def _secondary() -> dict:
    return {'schema': 'secondary/2', 'tool': 'secondary_chains.py', 'character': 'Courier',
            'chains': [{'name': 'hood', 'kind': 'hood', 'parent': 'head', 'parent_role': 'Head',
                        'bones': ['cc_hood_01.x', 'cc_hood_02.x', 'cc_hood_end.x'], 'stiffness': 0.2,
                        'drag': 0.1, 'gravity': 1.0, 'max_angle_deg': 40, 'radius': 0.02}],
            'colliders': [{'name': 'head', 'shape': 'sphere', 'a': 'head', 'a_role': 'Head', 'radius': 0.1}]}


def selftest() -> int:
    tmp = pathlib.Path(tempfile.mkdtemp(prefix='role-map-chains-'))
    try:
        return _selftest(tmp)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _selftest(tmp: pathlib.Path) -> int:
    results = []

    def write(name, doc):
        p = tmp / name
        p.write_text(json.dumps(doc), encoding='utf-8')
        return str(p)

    def case(label, want, argv, check=None):
        code = main(argv)
        ok = code == want and (check is None or check())
        results.append(ok)
        print(f'{"ok  " if ok else "FAIL"} {label}: exit {code} (want {want})')

    skel, rmap = write('skel.json', _skeleton()), write('map.json', _role_map())
    out = tmp / 'chains.json'

    def plan():
        return json.loads(out.read_text(encoding='utf-8'))

    def chain(name):
        return next((c for c in plan()['chains'] if c['name'] == name), {})

    base = ['--role-map', rmap, '--skeleton', skel, '--out', str(out)]
    case('a full map gives limb, toe and thumb chains', 0, base,
         lambda: chain('Spine')['end'] == 'spine_b' and chain('LeftArm')['end'] == 'hand_l'
         and chain('RightThumb')['end'] == 'thumb3_r' and plan()['retarget_root'] == 'pelvis'
         and plan()['root_motion_bone'] == 'root' and chain('Head')['start'] == 'head')
    case('--no-fingers leaves the thumbs out', 0, base + ['--no-fingers'], lambda: not chain('LeftThumb'))
    case('an unreal bone-names file adds engine names', 0, base + ['--bone-names', write('names.json', _names())],
         lambda: chain('Spine').get('engine_start') == 'spine_01' and chain('Spine').get('engine_end') == 'spine_03')
    case('a godot bone-names file fails', 2, base + ['--bone-names', write('gnames.json', _names('godot'))])
    stale = _names()
    stale['names'][1]['bone'] = 'spine_b'
    case('a bone-names file out of step with the map fails', 2, base + ['--bone-names', write('stale.json', stale)])
    case('a secondary/2 file with a collider plans RigidBody', 0, base + ['--secondary', write('sec.json', _secondary())],
         lambda: plan()['secondary'][0]['route'] == 'RigidBody' and plan()['secondary'][0]['bound_bone'] == 'cc_hood_01.x')
    sec = _secondary()
    sec['colliders'] = []
    case('no colliders plans AnimDynamics', 0, base + ['--secondary', write('sec2.json', sec)],
         lambda: plan()['secondary'][0]['route'] == 'AnimDynamics')
    sec = _secondary()
    sec['chains'][0]['parent'] = 'Head_renamed'
    case('a parent found by its role passes with a warning', 0, base + ['--secondary', write('sec3.json', sec)])
    sec = _secondary()
    sec['chains'][0]['bones'] = ['cc_hood_01.x', 'cc_hood_end.x']
    case('a spring chain that skips a bone fails', 2, base + ['--secondary', write('sec4.json', sec)])
    sec = _secondary()
    sec['chains'][0]['bones'] = ['cc_tail_01.x', 'cc_tail_end.x']
    case('spring bones the export left out fail', 2, base + ['--secondary', write('sec5.json', sec)])
    sec = _secondary()
    del sec['colliders']
    case('a secondary/2 file missing a required key fails', 2, base + ['--secondary', write('sec6.json', sec)])
    sec = _secondary()
    sec['schema'] = 'secondary/1'
    case('a secondary/1 file is read with a warning', 0, base + ['--secondary', write('sec7.json', sec)],
         lambda: any('secondary/1' in w for w in plan()['warnings']))
    bad = _role_map()
    bad['bones']['Hand.L'] = 'nothing_here'
    case('a required role whose bone is absent fails', 2, ['--role-map', write('bad.json', bad), '--skeleton', skel])
    twisted = _role_map()
    twisted['bones']['Hand.L'] = 'hand_r'
    case('an arm chain that is not a path fails', 2, ['--role-map', write('tw.json', twisted), '--skeleton', skel])
    off_chain = _role_map()
    off_chain['bones']['LowerArm.L'] = 'fore_r'     # the chain's ends are a path; the lower arm is not on it
    case('a lower arm off its arm chain fails', 2, ['--role-map', write('off.json', off_chain), '--skeleton', skel])
    crossed = _role_map()
    crossed['bones']['Thumb3.L'] = 'thumb1_r'      # a finger chain has no middle role: only the path check sees it
    case('a finger chain that is not a path fails', 2, ['--role-map', write('cross.json', crossed), '--skeleton', skel])
    review = _role_map()
    review['review'] = True
    case('a suggested map nobody read fails', 2, ['--role-map', write('rev.json', review), '--skeleton', skel])
    ns = _skeleton()
    for b in ns['bones']:
        b['name'] = 'rig:' + b['name']
        b['parent'] = 'rig:' + b['parent'] if b['parent'] else None
    case('names match with the namespace stripped', 0, ['--role-map', rmap, '--skeleton', write('ns.json', ns)])
    case('a skeleton file stamped as a role map is refused', 1, ['--role-map', rmap, '--skeleton', rmap])
    case('a missing input', 3, ['--role-map', rmap, '--skeleton', str(tmp / 'none.json')])
    (tmp / 'broken.json').write_text('{', encoding='utf-8')
    case('an input that is not JSON', 3, ['--role-map', str(tmp / 'broken.json'), '--skeleton', skel])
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
    ap.add_argument('--role-map', required=True, help='role-map/1 file')
    ap.add_argument('--skeleton', required=True, help='skeleton/1 file of the exported rig')
    ap.add_argument('--bone-names', help='bone-names/1 file with engine unreal (optional)')
    ap.add_argument('--secondary', help='secondary/2 file (optional)')
    ap.add_argument('--no-fingers', action='store_true', help='leave the finger chains out')
    ap.add_argument('--out', help='write the chain plan JSON here')
    try:
        a = ap.parse_args(argv)
    except SystemExit as e:
        return int(e.code) if isinstance(e.code, int) else 1
    return run(a)


if __name__ == '__main__':
    sys.exit(main())
