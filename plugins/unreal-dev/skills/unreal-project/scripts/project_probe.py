#!/usr/bin/env python3
"""project_probe.py — read an Unreal project from its files: the descriptor, engine, modules, targets,
plugins, Build.cs dependencies, config files and any editor MCP configuration; print a fingerprint,
the skills to read next, and descriptor mistakes.

  project_probe.py CourierRun                          # a project folder (or the .uproject itself)
  project_probe.py CourierRun --engine "$UE_ROOT"      # also read the engine's Build/Build.version
  project_probe.py CourierRun --json probe.json        # the fingerprint to a file, the rest to stdout
  project_probe.py CourierRun --strict                 # warnings fail too
  project_probe.py --selftest

It never runs the engine. The engine root is --engine PATH, else $UE_ROOT when set; without either
the probe says so and reads the project alone.

  FAIL  the .uproject is not JSON; no FileVersion; the {{ENGINE_ASSOCIATION}} placeholder left in;
        a Modules entry without Name or Type, with a Type or LoadingPhase the API reference does not
        list, named twice, or with no <Name>.Build.cs under Source/; a Plugins entry without Name,
        with bEnabled where the JSON key is Enabled, or with a non-boolean Enabled; a Build.cs that
        depends on a module of a project plugin the descriptor disables; a target class that is not
        <File>Target
  WARN  EngineAssociation empty; FileVersion not 3; a plugin listed twice; ModelContextProtocol
        enabled without AllToolsets; an MCP entry in .mcp.json with the ModelContextProtocol plugin
        not enabled in the descriptor; the engine's Build.version not the associated version; a
        module folder under Source/ that the descriptor does not list; a Build.cs class not named
        after its file; modules but no *.Target.cs; with an engine root, an enabled plugin whose
        .uplugin is under neither the project's nor the engine's Plugins/

Verdict (last line): project_probe: PASS|FAIL|UNVERIFIED <project> modules=N targets=N plugins=N mcp=...
Exit codes: 0 PASS, 2 FAIL (descriptor mistakes), 3 UNVERIFIED (no readable .uproject), 1 usage.
Standard library only.
"""
import argparse
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile

TOOL = 'project_probe'
PLACEHOLDER = '{{ENGINE_ASSOCIATION}}'
# EHostType::Type and ELoadingPhase::Type, from the C++ API reference.
MODULE_TYPES = ('Runtime', 'RuntimeNoCommandlet', 'RuntimeAndProgram', 'CookedOnly', 'UncookedOnly',
                'Developer', 'DeveloperTool', 'Editor', 'EditorNoCommandlet', 'EditorAndProgram', 'Program',
                'ServerOnly', 'ClientOnly', 'ClientOnlyNoCommandlet')
LOADING_PHASES = ('EarliestPossible', 'PostConfigInit', 'PostSplashScreen', 'PreEarlyLoadingScreen',
                  'PreLoadingScreen', 'PreDefault', 'Default', 'PostDefault', 'PostEngineInit', 'None')
TARGET_TYPES = ('Game', 'Client', 'Server', 'Editor', 'Program')
VERSION = re.compile(r'^\d+\.\d+$')
GUID = re.compile(r'^\{[0-9A-Fa-f]{8}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{12}\}$')
MCP_SECTION = '/Script/ModelContextProtocolEngine.ModelContextProtocolSettings'
MCP_ENTRIES = ('unreal-mcp', 'unreal-mcp-proxy')
DEPENDENCY_LIST = re.compile(r'(Public|Private)DependencyModuleNames\s*\.\s*(AddRange|Add)\s*\(([^;]*?)\)\s*;', re.S)
QUOTED = re.compile(r'"([^"]+)"')
CLASS_OF = re.compile(r'\bclass\s+(\w+)\s*:\s*(ModuleRules|TargetRules)\b')
TARGET_TYPE = re.compile(r'\bType\s*=\s*TargetType\.(\w+)')
SKIP_DIRS = {'Intermediate', 'Saved', 'Binaries', 'DerivedDataCache', '.git'}

# Build.cs dependency -> the skill that covers it (module names from the API reference pages).
DEPENDENCY_ROUTES = {
    'EnhancedInput': ('unreal-enhanced-input', 'depends on EnhancedInput'),
    'GameplayAbilities': ('unreal-gas', 'depends on GameplayAbilities'),
    'GameplayTags': ('unreal-gas', 'depends on GameplayTags'),
    'AssetRegistry': ('unreal-editor-python', 'depends on AssetRegistry (asset queries, commandlets)'),
}


class UsageParser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        self.exit(1, f'{self.prog}: error: {message}\n')


def find_uproject(target):
    """(path or None, error message or None, usage problem?)."""
    t = pathlib.Path(target)
    if t.is_file():
        return (t, None, False) if t.suffix == '.uproject' else (None, f'{t} is not a .uproject file', True)
    if not t.is_dir():
        return None, f'no folder or file at {t}', False
    found = sorted(t.glob('*.uproject'))
    if not found:
        return None, f'no .uproject file in {t}', False
    if len(found) > 1:
        return None, f'{len(found)} .uproject files in {t}: name one ({", ".join(f.name for f in found)})', True
    return found[0], None, False


def walk(root, pattern):
    """Files matching pattern under root, skipping regenerated folders."""
    out = []
    if not root.is_dir():
        return out
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
        for f in sorted(filenames):
            if pathlib.PurePath(f).match(pattern):
                out.append(pathlib.Path(dirpath) / f)
    return out


def strip_comments(cs):
    cs = re.sub(r'/\*.*?\*/', '', cs, flags=re.S)
    return re.sub(r'//[^\n]*', '', cs)


def read_build_cs(path):
    text = strip_comments(path.read_text(encoding='utf-8', errors='replace'))
    deps = {'public': [], 'private': []}
    for kind, _, body in DEPENDENCY_LIST.findall(text):
        for name in QUOTED.findall(body):
            lst = deps[kind.lower()]
            if name not in lst:
                lst.append(name)
    m = CLASS_OF.search(text)
    return deps, (m.group(1) if m else None)


def read_target_cs(path):
    text = strip_comments(path.read_text(encoding='utf-8', errors='replace'))
    m = CLASS_OF.search(text)
    t = TARGET_TYPE.search(text)
    return (m.group(1) if m else None), (t.group(1) if t else None)


def read_ini_section(path, section):
    """{key: value} of one section of an ini file (plain keys only)."""
    out, current = {}, None
    try:
        text = path.read_text(encoding='utf-8', errors='replace')
    except OSError:
        return out
    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith('[') and line.endswith(']'):
            current = line[1:-1]
        elif current == section and '=' in line and not line.startswith(';'):
            k, v = line.split('=', 1)
            out[k.strip()] = v.strip()
    return out


def mcp_json_entries(project_dir, levels=4):
    """[(path, entry name, config)] from .mcp.json files in the project folder and the folders above."""
    found, d = [], project_dir.resolve()
    for _ in range(levels + 1):
        f = d / '.mcp.json'
        if f.is_file():
            try:
                servers = json.loads(f.read_text(encoding='utf-8')).get('mcpServers') or {}
            except (ValueError, AttributeError):
                servers = {}
                found.append((f, None, {'error': 'not JSON with an mcpServers object'}))
            for name in MCP_ENTRIES:
                if isinstance(servers, dict) and name in servers:
                    found.append((f, name, servers[name]))
        if d.parent == d:
            break
        d = d.parent
    return found


def engine_info(arg):
    root, source = (arg, '--engine') if arg else (os.environ.get('UE_ROOT'), 'UE_ROOT')
    if not root:
        return {'root': None, 'from': None, 'note': 'no --engine and no UE_ROOT: the engine in use is not known'}
    r = pathlib.Path(root).expanduser()
    eng = r / 'Engine' if (r / 'Engine').is_dir() else r
    info = {'root': str(r), 'from': source}
    bv = eng / 'Build' / 'Build.version'
    if bv.is_file():
        try:
            data = json.loads(bv.read_text(encoding='utf-8'))
            info['build_version'] = f'{data.get("MajorVersion")}.{data.get("MinorVersion")}.{data.get("PatchVersion")}'
            info['branch'] = data.get('BranchName')
        except ValueError:
            info['note'] = f'{bv} is not JSON'
    else:
        info['note'] = f'no Engine/Build/Build.version under {r}'
    info['binaries'] = sorted(p.name for p in (eng / 'Binaries').glob('*') if p.is_dir()) \
        if (eng / 'Binaries').is_dir() else []
    if (eng / 'Plugins').is_dir():
        info['plugins_dir'] = str(eng / 'Plugins')
    return info


def probe(uproject, engine_arg):
    """(fingerprint dict, [(level, message)], [(skill, reason)])."""
    problems, routes = [], [('unreal-project', 'the fingerprint and the API lookup method')]
    proj = uproject.parent
    try:
        desc = json.loads(uproject.read_text(encoding='utf-8-sig'))
    except ValueError as e:
        line = getattr(e, 'lineno', '?')
        col = getattr(e, 'colno', '?')
        return None, [('FAIL', f'{uproject.name} is not JSON: line {line} column {col}: {getattr(e, "msg", e)}')], routes
    if not isinstance(desc, dict):
        return None, [('FAIL', f'{uproject.name} is JSON but not an object')], routes

    fv = desc.get('FileVersion')
    if fv is None:
        problems.append(('FAIL', 'no FileVersion key (the descriptor keys start with FileVersion)'))
    elif fv != 3:
        problems.append(('WARN', f'FileVersion is {fv!r}; the documented descriptors write 3'))
    assoc = desc.get('EngineAssociation', '')
    if not isinstance(assoc, str):
        assoc = str(assoc)
    kind = ('placeholder' if assoc == PLACEHOLDER else 'empty' if not assoc else
            'version' if VERSION.match(assoc) else 'guid' if GUID.match(assoc) else 'other')
    if kind == 'placeholder':
        problems.append(('FAIL', f'EngineAssociation is still {PLACEHOLDER}: write the engine version ("<major>.<minor>") '
                                 'or the source build\'s GUID'))
    elif kind == 'empty':
        problems.append(('WARN', 'EngineAssociation is empty: the descriptor names no engine'))
    elif kind == 'other':
        problems.append(('WARN', f'EngineAssociation {assoc!r} is neither "<major>.<minor>" nor a {{GUID}}'))

    # Source/ modules and their Build.cs files
    build_cs = {p.name[:-len('.Build.cs')]: p for p in walk(proj / 'Source', '*.Build.cs')}
    modules, names = [], []
    for i, m in enumerate(desc.get('Modules') or []):
        if not isinstance(m, dict):
            problems.append(('FAIL', f'Modules[{i}] is not an object'))
            continue
        name, mtype, phase = m.get('Name'), m.get('Type'), m.get('LoadingPhase')
        if not name:
            problems.append(('FAIL', f'Modules[{i}] has no Name'))
            continue
        if name in names:
            problems.append(('FAIL', f'module {name} is listed twice in Modules'))
        names.append(name)
        if not mtype:
            problems.append(('FAIL', f'module {name} has no Type'))
        elif mtype not in MODULE_TYPES:
            first_types = ', '.join(MODULE_TYPES[:4])
            problems.append(('FAIL', f'module {name}: Type {mtype!r} is not a module type ({first_types}, ...)'))
        if phase is not None and phase not in LOADING_PHASES:
            problems.append(('FAIL', f'module {name}: LoadingPhase {phase!r} is not a loading phase (Default, PreDefault, ...)'))
        cs = build_cs.get(name)
        if cs is None:
            problems.append(('FAIL', f'module {name} is in Modules but no {name}.Build.cs is under Source/'))
        folder = cs.parent if cs else proj / 'Source' / name
        modules.append({'name': name, 'type': mtype, 'loading_phase': phase,
                        'build_cs': str(cs.relative_to(proj)) if cs else None,
                        'public': (folder / 'Public').is_dir(), 'private': (folder / 'Private').is_dir()})
    unlisted = sorted(n for n in build_cs if n not in names)
    for n in unlisted:
        problems.append(('WARN', f'Source/ holds {n}.Build.cs but Modules does not list {n}'))

    # Plugins: the descriptor's references and the project's own .uplugin files
    enabled, disabled, seen = [], [], []
    for i, p in enumerate(desc.get('Plugins') or []):
        if not isinstance(p, dict) or not p.get('Name'):
            problems.append(('FAIL', f'Plugins[{i}] has no Name'))
            continue
        name = p['Name']
        if name in seen:
            problems.append(('WARN', f'plugin {name} is listed twice in Plugins'))
        seen.append(name)
        if 'bEnabled' in p and 'Enabled' not in p:
            problems.append(('FAIL', f'plugin {name}: the JSON key is "Enabled", not "bEnabled"'))
        value = p.get('Enabled', p.get('bEnabled'))
        if not isinstance(value, bool):
            problems.append(('FAIL', f'plugin {name}: Enabled is {value!r}, not true or false'))
        (enabled if value is True else disabled).append(name)
    project_plugins = []
    plugin_of_module = {}
    for up in walk(proj / 'Plugins', '*.uplugin'):
        try:
            pd = json.loads(up.read_text(encoding='utf-8-sig'))
        except ValueError as e:
            problems.append(('FAIL', f'{up.relative_to(proj)} is not JSON: {getattr(e, "msg", e)}'))
            continue
        mods = [m.get('Name') for m in pd.get('Modules') or [] if isinstance(m, dict)]
        for mname in mods:
            plugin_of_module[mname] = up.stem
        project_plugins.append({'name': up.stem, 'path': str(up.relative_to(proj)), 'modules': mods,
                                'enabled_by_default': pd.get('EnabledByDefault')})
        if 'FileVersion' not in pd:
            problems.append(('FAIL', f'{up.relative_to(proj)} has no FileVersion (the one required .uplugin key)'))

    # Build.cs dependencies
    deps = {}
    for name, cs in sorted(build_cs.items()):
        d, cls = read_build_cs(cs)
        deps[name] = d
        if cls and cls != name:
            problems.append(('WARN', f'{cs.relative_to(proj)} declares class {cls}, not {name}'))
        for dep in d['public'] + d['private']:
            owner = plugin_of_module.get(dep)
            if owner and owner in disabled:
                problems.append(('FAIL', f'{name}.Build.cs depends on {dep}, a module of the project plugin {owner}, '
                                         'which the descriptor disables'))
    plugin_build_cs = {p.name[:-len('.Build.cs')]: p for p in walk(proj / 'Plugins', '*.Build.cs')}
    for name, cs in sorted(plugin_build_cs.items()):
        deps.setdefault(name, read_build_cs(cs)[0])

    # Targets
    targets = []
    for tf in walk(proj, '*.Target.cs'):
        cls, ttype = read_target_cs(tf)
        stem = tf.name[:-len('.Target.cs')]
        targets.append({'file': str(tf.relative_to(proj)), 'class': cls, 'type': ttype})
        if cls and cls != f'{stem}Target':
            problems.append(('FAIL', f'{tf.relative_to(proj)} declares class {cls}; the target reference names it {stem}Target'))
        if ttype and ttype not in TARGET_TYPES:
            problems.append(('FAIL', f'{tf.relative_to(proj)}: Type = TargetType.{ttype} is not Game, Client, Server, Editor or Program'))
    if modules and not targets:
        problems.append(('WARN', 'the descriptor lists modules but the project holds no *.Target.cs file'))

    # Config, content, folders
    config = sorted(str(p.relative_to(proj / 'Config')) for p in (proj / 'Config').rglob('*.ini')) \
        if (proj / 'Config').is_dir() else []
    folders = {d: (proj / d).is_dir() for d in ('Source', 'Config', 'Content', 'Plugins', 'Binaries',
                                                'Intermediate', 'Saved', 'DerivedDataCache')}
    python_files = walk(proj / 'Content' / 'Python', '*.py')
    tests = [str(p.relative_to(proj)) for p in walk(proj / 'Source', '*.spec.cpp') + walk(proj / 'Source', '*Test.cpp')]

    # Editor MCP, from files only: nothing here proves a server is running
    entries = mcp_json_entries(proj)
    ini_hits = {}
    for f in sorted((proj / 'Saved' / 'Config').glob('*Editor/EditorPerProjectUserSettings.ini')):
        keys = read_ini_section(f, MCP_SECTION)
        if keys:
            ini_hits[str(f.relative_to(proj))] = keys
    mcp = {'mcp_json': [{'file': str(f), 'entry': n, 'config': c} for f, n, c in entries],
           'ini': ini_hits, 'plugin_enabled': 'ModelContextProtocol' in enabled,
           'all_toolsets': 'AllToolsets' in enabled}
    mcp['configured'] = bool([e for e in entries if e[1]] or ini_hits or mcp['plugin_enabled'])
    if mcp['plugin_enabled'] and not mcp['all_toolsets']:
        problems.append(('WARN', 'ModelContextProtocol is enabled without AllToolsets: the server exposes no tools'))
    if [e for e in entries if e[1]] and not mcp['plugin_enabled']:
        problems.append(('WARN', '.mcp.json has an unreal-mcp entry, but the descriptor does not enable ModelContextProtocol'))

    engine = engine_info(engine_arg)
    if engine.get('plugins_dir'):
        known = {p.stem for p in walk(pathlib.Path(engine['plugins_dir']), '*.uplugin')}
        known |= {p['name'] for p in project_plugins}
        for name in enabled:
            if name not in known:
                problems.append(('WARN', f'plugin {name} is enabled but no {name}.uplugin is under the project\'s '
                                         'or the engine\'s Plugins/'))
    if kind == 'version' and engine.get('build_version'):
        major_minor = '.'.join(engine['build_version'].split('.')[:2])
        if major_minor != assoc:
            problems.append(('WARN', f'the project is associated with {assoc}, the engine at {engine["root"]} is '
                                     f'{engine["build_version"]}: assets saved by a newer engine do not load in an older one'))

    # Routes
    if modules or build_cs:
        routes.append(('unreal-modules-build', f'{len(modules)} module(s) in the descriptor, {len(build_cs)} Build.cs under Source/'))
        routes.append(('unreal-compile-loop', f'{len(targets)} target file(s) to build'))
    if mcp['configured']:
        routes.append(('unreal-mcp', 'an editor MCP is configured: one read-only call before any edit through it'))
    if python_files:
        routes.append(('unreal-editor-python', f'{len(python_files)} .py file(s) under Content/Python'))
    if tests:
        routes.append(('unreal-automation-tests', f'{len(tests)} test source file(s)'))
    all_deps = {d for v in deps.values() for d in v['public'] + v['private']}
    for dep, (skill, why) in DEPENDENCY_ROUTES.items():
        if dep in all_deps and skill not in [r[0] for r in routes]:
            routes.append((skill, why))
    if 'Iris' in enabled:
        routes.append(('unreal-replication', 'the Iris plugin is enabled'))
    if config or folders['Saved']:
        routes.append(('unreal-config-logs', f'{len(config)} config file(s); logs and crashes under Saved/'))

    fingerprint = {
        'project': uproject.stem, 'uproject': str(uproject), 'file_version': fv,
        'engine_association': {'value': assoc, 'kind': kind}, 'engine': engine,
        'modules': modules, 'source_modules_unlisted': unlisted, 'targets': targets,
        'plugins_enabled': enabled, 'plugins_disabled': disabled, 'project_plugins': project_plugins,
        'build_dependencies': deps, 'config': config, 'folders': folders,
        'python_files': [str(p.relative_to(proj)) for p in python_files], 'tests': tests, 'mcp': mcp,
    }
    return fingerprint, problems, routes


def main(argv=None):
    p = UsageParser(prog=TOOL, description='Read an Unreal project from its files and route.')
    p.add_argument('target', nargs='?', help='a project folder or its .uproject file')
    p.add_argument('--engine', help='the engine root (default $UE_ROOT): read its Build/Build.version')
    p.add_argument('--json', metavar='PATH', help='write the fingerprint to PATH instead of printing it')
    p.add_argument('--strict', action='store_true', help='warnings fail too')
    p.add_argument('--selftest', action='store_true', help='run the built-in fixtures')
    if argv is None:
        argv = sys.argv[1:]
    if argv[:1] == ['selftest']:
        argv = ['--selftest'] + argv[1:]
    args = p.parse_args(argv)
    if args.selftest:
        return selftest()
    if not args.target:
        p.error('give a project folder or a .uproject file')
    uproject, err, usage = find_uproject(args.target)
    if err:
        if usage:
            print(f'{TOOL}: refused: {err}', file=sys.stderr)
            return 1
        print(f'{TOOL}: UNVERIFIED {err}')
        return 3
    fingerprint, problems, routes = probe(uproject, args.engine)
    if fingerprint is not None:
        text = json.dumps(fingerprint, indent=2)
        if args.json:
            pathlib.Path(args.json).write_text(text + '\n', encoding='utf-8')
            print(f'fingerprint: {args.json}')
        else:
            print(text)
        e = fingerprint['engine']
        print(f'engine: {e.get("build_version") or "unknown"} at {e["root"]} (from {e["from"]})' if e.get('root')
              else f'engine: {e["note"]}')
        for skill, why in routes:
            print(f'route: {skill} — {why}')
    for level, msg in problems:
        print(f'{level} {msg}')
    fails = sum(1 for lv, _ in problems if lv == 'FAIL')
    warns = sum(1 for lv, _ in problems if lv == 'WARN')
    if fingerprint is None:
        print(f'{TOOL}: FAIL {uproject.name} could not be read as a descriptor ({fails} FAIL)')
        return 2
    counts = (f'{fingerprint["project"]} modules={len(fingerprint["modules"])} targets={len(fingerprint["targets"])} '
              f'plugins={len(fingerprint["plugins_enabled"])} mcp={"yes" if fingerprint["mcp"]["configured"] else "no"} '
              f'fails={fails} warns={warns}')
    failing = fails or (args.strict and warns)
    print(f'{TOOL}: {"FAIL" if failing else "PASS"} {counts}')
    return 2 if failing else 0


# ------------------------------------------------------------------------------------ selftest

GOOD_UPROJECT = {
    'FileVersion': 3, 'EngineAssociation': '9.8', 'Category': '', 'Description': 'Rooftop courier',
    'Modules': [{'Name': 'CourierRun', 'Type': 'Runtime', 'LoadingPhase': 'Default'},
                {'Name': 'CourierRunEditor', 'Type': 'Editor', 'LoadingPhase': 'Default'}],
    'Plugins': [{'Name': 'ModelContextProtocol', 'Enabled': True}, {'Name': 'AllToolsets', 'Enabled': True},
                {'Name': 'ParcelTools', 'Enabled': True}],
}
GAME_BUILD_CS = '''using UnrealBuildTool;

public class CourierRun : ModuleRules
{
	// the constructor's own line is elided in this fixture; the probe reads only the lists
	{
		PublicDependencyModuleNames.AddRange(new string[] { "Core", "CoreUObject", "Engine", "InputCore" });
		// PrivateDependencyModuleNames.AddRange(new string[] { "Commented" });
		PrivateDependencyModuleNames.AddRange(new string[] { "EnhancedInput", "ParcelTools" });
	}
}
'''
EDITOR_BUILD_CS = '''using UnrealBuildTool;

public class CourierRunEditor : ModuleRules
{
	// constructor elided
	{
		PrivateDependencyModuleNames.AddRange(new string[] { "Core", "CoreUObject", "Engine", "AssetRegistry", "CourierRun" });
	}
}
'''
TARGET_CS = '''using UnrealBuildTool;

public class CourierRunTarget : TargetRules
{
	// constructor elided
	{
		Type = TargetType.Game;
		ExtraModuleNames.Add("CourierRun");
	}
}
'''


def write_project(root, desc):
    (root / 'Source' / 'CourierRun' / 'Public').mkdir(parents=True)
    (root / 'Source' / 'CourierRun' / 'Private').mkdir(parents=True)
    (root / 'Source' / 'CourierRunEditor' / 'Private').mkdir(parents=True)
    (root / 'Source' / 'CourierRun' / 'CourierRun.Build.cs').write_text(GAME_BUILD_CS, encoding='utf-8')
    (root / 'Source' / 'CourierRunEditor' / 'CourierRunEditor.Build.cs').write_text(EDITOR_BUILD_CS, encoding='utf-8')
    (root / 'Source' / 'CourierRun.Target.cs').write_text(TARGET_CS, encoding='utf-8')
    plug = root / 'Plugins' / 'ParcelTools'
    (plug / 'Source' / 'ParcelTools').mkdir(parents=True)
    (plug / 'ParcelTools.uplugin').write_text(json.dumps(
        {'FileVersion': 3, 'FriendlyName': 'Parcel Tools', 'Modules': [{'Name': 'ParcelTools', 'Type': 'Runtime'}]}),
        encoding='utf-8')
    (root / 'Config').mkdir()
    (root / 'Config' / 'DefaultEngine.ini').write_text('[ConsoleVariables]\nCourierRun.ShowRoute=1\n', encoding='utf-8')
    (root / 'Content' / 'Python').mkdir(parents=True)
    (root / 'Content' / 'Python' / 'init_unreal.py').write_text('import unreal\n', encoding='utf-8')
    (root / 'Source' / 'CourierRun' / 'Private' / 'RouteMath.spec.cpp').write_text('// spec\n', encoding='utf-8')
    (root / 'CourierRun.uproject').write_text(json.dumps(desc, indent='\t'), encoding='utf-8')


def selftest():
    tmp = pathlib.Path(tempfile.mkdtemp(prefix='project-probe-selftest-'))
    me = [sys.executable, str(pathlib.Path(__file__).resolve())]
    fails, total = [], 0

    def run(args, env=None):
        e = dict(os.environ)
        e.pop('UE_ROOT', None)
        e.update(env or {})
        r = subprocess.run(me + args, capture_output=True, text=True, timeout=60, env=e)
        return r.returncode, r.stdout + r.stderr

    def case(name, ok, out):
        nonlocal total
        total += 1
        print(f'{"ok  " if ok else "FAIL"} {name}')
        if not ok:
            fails.append(name)
            print('     ' + out.strip().replace('\n', '\n     '))

    try:
        good = tmp / 'good' / 'CourierRun'
        good.mkdir(parents=True)
        write_project(good, GOOD_UPROJECT)
        (good / '.mcp.json').write_text(json.dumps({'mcpServers': {'unreal-mcp': {
            'type': 'http', 'url': 'http://127.0.0.1:8000/mcp'}}}), encoding='utf-8')
        eng = tmp / 'UE' / 'Engine'
        (eng / 'Build').mkdir(parents=True)
        (eng / 'Binaries' / 'Linux').mkdir(parents=True)
        (eng / 'Build' / 'Build.version').write_text(json.dumps(
            {'MajorVersion': 9, 'MinorVersion': 8, 'PatchVersion': 2, 'BranchName': 'courier-branch'}), encoding='utf-8')
        out_json = tmp / 'probe.json'
        code, out = run([str(good), '--json', str(out_json)], env={'UE_ROOT': str(tmp / 'UE')})
        fp = json.loads(out_json.read_text(encoding='utf-8')) if out_json.is_file() else {}
        routes = [ln.split()[1] for ln in out.splitlines() if ln.startswith('route: ')]
        case('a clean project passes with its fingerprint and routes',
             code == 0 and fp.get('engine_association', {}).get('kind') == 'version'
             and fp.get('engine', {}).get('build_version') == '9.8.2'
             and fp['build_dependencies']['CourierRun']['private'] == ['EnhancedInput', 'ParcelTools']
             and fp['mcp']['configured'] and fp['targets'][0]['class'] == 'CourierRunTarget'
             and {'unreal-modules-build', 'unreal-compile-loop', 'unreal-mcp', 'unreal-editor-python',
                  'unreal-automation-tests', 'unreal-enhanced-input', 'unreal-config-logs'} <= set(routes), out)
        code, out = run([str(good / 'CourierRun.uproject')])
        case('the .uproject path works and prints the JSON', code == 0 and '"engine_association"' in out
             and 'no --engine and no UE_ROOT' in out, out)
        code, out = run([str(good), '--engine', str(tmp / 'UE')])
        case('--engine reads Build.version', code == 0 and 'engine: 9.8.2' in out, out)
        mcp_plugin = eng / 'Plugins' / 'Experimental' / 'ModelContextProtocol'
        mcp_plugin.mkdir(parents=True)
        (mcp_plugin / 'ModelContextProtocol.uplugin').write_text('{"FileVersion": 3}', encoding='utf-8')
        code, out = run([str(good), '--engine', str(tmp / 'UE')])
        case('with an engine root, an enabled plugin found nowhere warns',
             code == 0 and 'plugin AllToolsets is enabled but no AllToolsets.uplugin' in out
             and 'plugin ParcelTools' not in out and 'plugin ModelContextProtocol is enabled but' not in out, out)

        bad_desc = json.loads(json.dumps(GOOD_UPROJECT))
        bad_desc['EngineAssociation'] = PLACEHOLDER
        bad_desc['Modules'] = [{'Name': 'CourierRun', 'Type': 'Gameplay', 'LoadingPhase': 'Early'},
                               {'Name': 'CourierRun', 'Type': 'Runtime'}, {'Type': 'Runtime'},
                               {'Name': 'ParcelHud', 'Type': 'Runtime'}]
        bad_desc['Plugins'] = [{'Name': 'ModelContextProtocol', 'bEnabled': True},
                               {'Name': 'ParcelTools', 'Enabled': False}, {'Name': 'Iris', 'Enabled': 'yes'}]
        bad = tmp / 'bad' / 'CourierRun'
        bad.mkdir(parents=True)
        write_project(bad, bad_desc)
        (bad / 'Source' / 'CourierRun.Target.cs').write_text(TARGET_CS.replace('CourierRunTarget', 'CourierTarget'),
                                                              encoding='utf-8')
        code, out = run([str(bad)])
        want = ['FAIL EngineAssociation is still {{ENGINE_ASSOCIATION}}', "Type 'Gameplay' is not a module type",
                "LoadingPhase 'Early' is not a loading phase", 'module CourierRun is listed twice',
                'Modules[2] has no Name', 'module ParcelHud is in Modules but no ParcelHud.Build.cs',
                'the JSON key is "Enabled", not "bEnabled"', "plugin Iris: Enabled is 'yes'",
                'depends on ParcelTools, a module of the project plugin ParcelTools, which the descriptor disables',
                'declares class CourierTarget; the target reference names it CourierRunTarget',
                'WARN Source/ holds CourierRunEditor.Build.cs but Modules does not list CourierRunEditor']
        missing = [w for w in want if w not in out]
        case('each descriptor mistake is named', code == 2 and not missing, out + '\nmissing: ' + str(missing))

        warn = tmp / 'warn' / 'CourierRun'
        warn.mkdir(parents=True)
        warn_desc = json.loads(json.dumps(GOOD_UPROJECT))
        warn_desc['EngineAssociation'] = ''
        warn_desc['Plugins'] = [{'Name': 'ModelContextProtocol', 'Enabled': True}]
        write_project(warn, warn_desc)
        code, out = run([str(warn)])
        case('warnings alone pass: empty association, MCP without AllToolsets',
             code == 0 and 'EngineAssociation is empty' in out and 'without AllToolsets' in out, out)
        code, out = run([str(warn), '--strict'])
        case('--strict fails on warnings', code == 2, out)
        code, out = run([str(good), '--engine', str(tmp / 'UE')], env={})
        mismatch = tmp / 'old' / 'CourierRun'
        mismatch.mkdir(parents=True)
        old_desc = json.loads(json.dumps(GOOD_UPROJECT))
        old_desc['EngineAssociation'] = '9.7'
        write_project(mismatch, old_desc)
        code, out = run([str(mismatch), '--engine', str(tmp / 'UE')])
        case('an association that is not the engine in use warns', code == 0 and 'associated with 9.7' in out, out)
        guid = tmp / 'guid' / 'CourierRun'
        guid.mkdir(parents=True)
        g_desc = json.loads(json.dumps(GOOD_UPROJECT))
        g_desc['EngineAssociation'] = '{12345678-ABCD-4EF0-9876-0123456789AB}'
        write_project(guid, g_desc)
        code, out = run([str(guid)])
        case('a GUID association is a source build', code == 0 and '"kind": "guid"' in out, out)
        broken = tmp / 'broken'
        broken.mkdir()
        (broken / 'CourierRun.uproject').write_text('{"FileVersion": 3,\n "Modules": [],\n}\n', encoding='utf-8')
        code, out = run([str(broken)])
        case('a descriptor that is not JSON fails with its line', code == 2 and 'is not JSON: line ' in out, out)
        two = tmp / 'two'
        two.mkdir()
        (two / 'A.uproject').write_text('{}', encoding='utf-8')
        (two / 'B.uproject').write_text('{}', encoding='utf-8')
        code, out = run([str(two)])
        case('two .uproject files are refused (exit 1)', code == 1, out)
        code, out = run([str(tmp / 'nowhere')])
        case('no project is UNVERIFIED', code == 3, out)
        code, out = run(['--no-such-flag'])
        case('a bad flag is a usage error (exit 1)', code == 1, out)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print(f'{TOOL} selftest: {"PASS" if not fails else "FAIL"} {total - len(fails)}/{total}')
    return 0 if not fails else 1


if __name__ == '__main__':
    sys.exit(main())
