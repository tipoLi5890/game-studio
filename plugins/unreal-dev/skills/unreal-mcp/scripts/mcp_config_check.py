#!/usr/bin/env python3
"""mcp_config_check.py — read an Unreal project's editor MCP configuration from its files and say
whether the client entry and the editor's settings agree. It opens no connection: a read-only
list_toolsets call through the agent's own MCP client is what proves a server is running.

  mcp_config_check.py CourierRun                         # .mcp.json here or in a folder above, the ini, the descriptor
  mcp_config_check.py CourierRun --workspace ~/src/ue    # a source build: .mcp.json at the workspace root
  mcp_config_check.py CourierRun --port 8011             # the editor is started with -ModelContextProtocolPort=8011
  mcp_config_check.py CourierRun --other ../ParcelLab    # several editors at once: ports must differ
  mcp_config_check.py --selftest

What it reads:
  .mcp.json        mcpServers -> unreal-mcp (type http, url) and unreal-mcp-proxy (a stdio command,
                   the original entry under _upstreamEntry)
  Saved/Config/<Platform>Editor/EditorPerProjectUserSettings.ini,
                   [/Script/ModelContextProtocolEngine.ModelContextProtocolSettings]:
                   bAutoStartServer, ServerPortNumber (8000 when unset), ServerUrlPath (/mcp when
                   unset), bEnableToolSearch (true when unset)
  the .uproject    the ModelContextProtocol and AllToolsets plugins

  FAIL  the client's port or path is not the editor's; an unreal-mcp entry that is not http; a
        .mcp.json that is not JSON; a proxy command that does not exist; two projects (--other)
        on one port
  WARN  a host other than 127.0.0.1; tool search off (no list_toolsets / call_tool); the plugins
        not enabled in the descriptor; AllToolsets missing; no .mcp.json entry; auto start off
        (the server then starts from the console or the command line)

Verdict (last line): mcp_config_check: PASS|FAIL|UNVERIFIED client=URL editor=PORTPATH fails=N warns=N
Exit codes: 0 PASS, 2 FAIL, 3 UNVERIFIED (no MCP configuration found at all), 1 usage.
Standard library only.
"""
import argparse
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import urllib.parse

TOOL = 'mcp_config_check'
SECTION = '/Script/ModelContextProtocolEngine.ModelContextProtocolSettings'
DEFAULT_PORT, DEFAULT_PATH = 8000, '/mcp'
ENTRY, PROXY = 'unreal-mcp', 'unreal-mcp-proxy'


class UsageParser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        self.exit(1, f'{self.prog}: error: {message}\n')


def find_uproject(target):
    t = pathlib.Path(target)
    if t.is_file() and t.suffix == '.uproject':
        return t
    found = sorted(t.glob('*.uproject')) if t.is_dir() else []
    return found[0] if len(found) == 1 else None


def truthy(value):
    return str(value).strip().lower() in ('true', '1', 'yes')


def read_section(path, section):
    out, current = {}, None
    for raw in path.read_text(encoding='utf-8', errors='replace').splitlines():
        line = raw.strip()
        if line.startswith('[') and line.endswith(']'):
            current = line[1:-1]
        elif current == section and '=' in line and not line.startswith(';'):
            k, v = line.split('=', 1)
            out[k.strip()] = v.strip()
    return out


def find_key(obj, key):
    """The first value stored under key anywhere in a JSON object."""
    if isinstance(obj, dict):
        if key in obj:
            return obj[key]
        for v in obj.values():
            hit = find_key(v, key)
            if hit is not None:
                return hit
    elif isinstance(obj, list):
        for v in obj:
            hit = find_key(v, key)
            if hit is not None:
                return hit
    return None


def mcp_files(project_dir, workspace, levels=4):
    files, d = [], project_dir.resolve()
    if workspace:
        w = pathlib.Path(workspace).expanduser().resolve() / '.mcp.json'
        if w.is_file():
            files.append(w)
    for _ in range(levels + 1):
        f = d / '.mcp.json'
        if f.is_file() and f not in files:
            files.append(f)
        if d.parent == d:
            break
        d = d.parent
    return files


def editor_settings(project_dir, port_flag):
    """(port, path, auto_start, tool_search, source)."""
    hits = sorted((project_dir / 'Saved' / 'Config').glob('*Editor/EditorPerProjectUserSettings.ini'))
    keys, source = {}, 'defaults'
    for f in hits:
        k = read_section(f, SECTION)
        if k:
            keys, source = k, str(f.relative_to(project_dir))
            break
    port = keys.get('ServerPortNumber')
    try:
        port = int(port) if port is not None else DEFAULT_PORT
    except ValueError:
        port = None
    if port_flag is not None:
        port, source = port_flag, source + ' and --port'
    path = keys.get('ServerUrlPath') or DEFAULT_PATH
    return {'port': port, 'path': path, 'auto_start': truthy(keys.get('bAutoStartServer', 'False')),
            'tool_search': truthy(keys.get('bEnableToolSearch', 'True')), 'source': source, 'keys': keys}


def check_project(project_dir, args, problems):
    """The client URL and the editor settings of one project; problems appended."""
    uproject = find_uproject(project_dir)
    plugins = {}
    if uproject:
        try:
            desc = json.loads(uproject.read_text(encoding='utf-8-sig'))
            plugins = {p.get('Name'): p.get('Enabled') for p in desc.get('Plugins') or [] if isinstance(p, dict)}
        except ValueError:
            problems.append(('WARN', f'{uproject.name} is not JSON: the plugin list was not read'))
    editor = editor_settings(project_dir, args.port)
    if editor['port'] is None:
        problems.append(('FAIL', f'ServerPortNumber in {editor["source"]} is not a number'))
    client, entries = None, []
    for f in mcp_files(project_dir, args.workspace):
        try:
            servers = json.loads(f.read_text(encoding='utf-8')).get('mcpServers') or {}
        except (ValueError, AttributeError):
            problems.append(('FAIL', f'{f} is not JSON with an mcpServers object'))
            continue
        if not isinstance(servers, dict):
            continue
        if ENTRY in servers:
            e = servers[ENTRY]
            entries.append((f, ENTRY))
            if e.get('type') != 'http':
                problems.append(('FAIL' if e.get('type') == 'stdio' or 'command' in e else 'WARN',
                                 f'{f}: {ENTRY} has type {e.get("type")!r}; the editor serves HTTP, and the entry it '
                                 'generates is type "http" with a url'))
            client = client or (f, ENTRY, e.get('url'))
        if PROXY in servers:
            e = servers[PROXY]
            entries.append((f, PROXY))
            cmd = e.get('command')
            if cmd and os.path.isabs(cmd) and not os.path.exists(cmd):
                problems.append(('FAIL', f'{f}: the {PROXY} command {cmd} does not exist'))
            upstream = find_key(servers, '_upstreamEntry')
            url = upstream.get('url') if isinstance(upstream, dict) else None
            if url:
                client = (f, f'{PROXY} (_upstreamEntry)', url)
    if client and client[2]:
        u = urllib.parse.urlsplit(client[2])
        cport = u.port or (443 if u.scheme == 'https' else 80)
        if u.hostname != '127.0.0.1':
            problems.append(('WARN', f'{client[0]}: the client talks to {u.hostname}; the editor\'s endpoint is 127.0.0.1'))
        if editor['port'] is not None and cport != editor['port']:
            problems.append(('FAIL', f'{client[0]}: {client[1]} talks to port {cport}, the editor listens on '
                                     f'{editor["port"]} ({editor["source"]})'))
        if (u.path or '/') != editor['path']:
            problems.append(('FAIL', f'{client[0]}: {client[1]} uses the path {u.path or "/"}, the editor serves '
                                     f'{editor["path"]} ({editor["source"]})'))
    elif client:
        problems.append(('FAIL', f'{client[0]}: {client[1]} has no url'))
    mcp_plugin, all_toolsets = plugins.get('ModelContextProtocol') is True, plugins.get('AllToolsets') is True
    configured = bool(entries or editor['keys'] or mcp_plugin)
    if configured:
        if not mcp_plugin:
            problems.append(('WARN', 'the descriptor does not enable the ModelContextProtocol plugin'))
        if not all_toolsets:
            problems.append(('WARN', 'the descriptor does not enable AllToolsets: without it the server exposes no tools'))
        if not entries:
            problems.append(('WARN', 'no unreal-mcp entry in a .mcp.json: in the editor, '
                                     'ModelContextProtocol.GenerateClientConfig ClaudeCode writes one'))
        if not editor['tool_search']:
            problems.append(('WARN', 'bEnableToolSearch=False: list_toolsets and call_tool are not offered; '
                                     'tools are listed one by one'))
        if not editor['auto_start']:
            problems.append(('WARN', 'auto start is off: the server starts with ModelContextProtocol.StartServer '
                                     'in the console or -ModelContextProtocolStartServer on the command line'))
    return {'client': client[2] if client else None, 'editor': editor, 'configured': configured,
            'plugins': {'ModelContextProtocol': mcp_plugin, 'AllToolsets': all_toolsets}}


def main(argv=None):
    p = UsageParser(prog=TOOL, description='Check the editor MCP configuration files of a project.')
    p.add_argument('project', nargs='?', help='the project folder (or its .uproject)')
    p.add_argument('--workspace', help='a workspace root whose .mcp.json also counts (a source build)')
    p.add_argument('--port', type=int, help='the -ModelContextProtocolPort the editor is started with')
    p.add_argument('--other', action='append', default=[], metavar='PROJECT',
                   help='another project whose editor runs at the same time (repeatable)')
    p.add_argument('--strict', action='store_true', help='warnings fail too')
    p.add_argument('--selftest', action='store_true', help='run the built-in fixtures')
    if argv is None:
        argv = sys.argv[1:]
    if argv[:1] == ['selftest']:
        argv = ['--selftest'] + argv[1:]
    args = p.parse_args(argv)
    if args.selftest:
        return selftest()
    if not args.project:
        p.error('give a project folder')
    proj = pathlib.Path(args.project)
    proj = proj.parent if proj.suffix == '.uproject' else proj
    if not proj.is_dir():
        print(f'{TOOL}: UNVERIFIED no project folder at {args.project}')
        return 3
    problems = []
    main_result = check_project(proj, args, problems)
    ports = {}
    if main_result['configured'] and main_result['editor']['port'] is not None:
        ports.setdefault(main_result['editor']['port'], []).append(str(proj))
    for other in args.other:
        o = pathlib.Path(other)
        o = o.parent if o.suffix == '.uproject' else o
        if not o.is_dir():
            print(f'{TOOL}: refused: no project folder at {other}', file=sys.stderr)
            return 1
        sub = argparse.Namespace(workspace=None, port=None)
        r = check_project(o, sub, [])
        if r['configured'] and r['editor']['port'] is not None:
            ports.setdefault(r['editor']['port'], []).append(str(o))
    for port, projects in sorted(ports.items()):
        if len(projects) > 1:
            problems.append(('FAIL', f'port {port} is used by {len(projects)} projects ({", ".join(projects)}): '
                                     'give each workspace its own ServerPortNumber or -ModelContextProtocolPort'))
    e = main_result['editor']
    print(f'client: {main_result["client"] or "none"}')
    print(f'editor: port {e["port"]} path {e["path"]} auto_start={e["auto_start"]} '
          f'tool_search={e["tool_search"]} (from {e["source"]})')
    print(f'plugins: ModelContextProtocol={main_result["plugins"]["ModelContextProtocol"]} '
          f'AllToolsets={main_result["plugins"]["AllToolsets"]}')
    for level, msg in problems:
        print(f'{level} {msg}')
    fails = sum(1 for lv, _ in problems if lv == 'FAIL')
    warns = sum(1 for lv, _ in problems if lv == 'WARN')
    counts = f'client={main_result["client"] or "none"} editor={e["port"]}{e["path"]} fails={fails} warns={warns}'
    if not main_result['configured'] and not fails:
        print(f'{TOOL}: UNVERIFIED no editor MCP configuration in {proj} ({counts})')
        return 3
    failing = fails or (args.strict and warns)
    print(f'{TOOL}: {"FAIL" if failing else "PASS"} {counts}')
    return 2 if failing else 0


# ------------------------------------------------------------------------------------ selftest

def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding='utf-8')


def project(root, plugins=('ModelContextProtocol', 'AllToolsets'), ini=None, mcp=None):
    write(root / 'CourierRun.uproject', json.dumps({'FileVersion': 3, 'EngineAssociation': '',
                                                    'Plugins': [{'Name': n, 'Enabled': True} for n in plugins]}))
    if ini is not None:
        write(root / 'Saved' / 'Config' / 'LinuxEditor' / 'EditorPerProjectUserSettings.ini', f'[{SECTION}]\n{ini}')
    if mcp is not None:
        write(root / '.mcp.json', json.dumps({'mcpServers': mcp}, indent=2))


def selftest():
    tmp = pathlib.Path(tempfile.mkdtemp(prefix='mcp-config-selftest-'))
    me = [sys.executable, str(pathlib.Path(__file__).resolve())]
    fails, total = [], 0

    def run(args):
        r = subprocess.run(me + args, capture_output=True, text=True, timeout=60)
        return r.returncode, r.stdout + r.stderr

    def case(name, ok, out):
        nonlocal total
        total += 1
        print(f'{"ok  " if ok else "FAIL"} {name}')
        if not ok:
            fails.append(name)
            print('     ' + out.strip().replace('\n', '\n     '))

    http = {ENTRY: {'type': 'http', 'url': 'http://127.0.0.1:8000/mcp'}}
    try:
        good = tmp / 'good'
        project(good, ini='bAutoStartServer=True\nServerPortNumber=8000\nServerUrlPath=/mcp\n', mcp=http)
        code, out = run([str(good)])
        case('agreeing files pass', code == 0 and 'client: http://127.0.0.1:8000/mcp' in out and 'warns=0' in out, out)
        defaults = tmp / 'defaults'
        project(defaults, mcp=http)
        code, out = run([str(defaults)])
        case('no ini: the documented defaults agree, auto start off warns',
             code == 0 and 'from defaults' in out and 'auto start is off' in out, out)
        moved = tmp / 'moved'
        project(moved, ini='bAutoStartServer=True\nServerPortNumber=8011\n', mcp=http)
        code, out = run([str(moved)])
        case('a client on 8000 and an editor on 8011 fail', code == 2 and 'talks to port 8000, the editor listens on 8011' in out, out)
        code, out = run([str(good), '--port', '8011'])
        case('--port stands for -ModelContextProtocolPort', code == 2 and 'listens on 8011' in out, out)
        path = tmp / 'path'
        project(path, ini='bAutoStartServer=True\nServerUrlPath=/unreal\n', mcp=http)
        code, out = run([str(path)])
        case('a path mismatch fails', code == 2 and 'serves /unreal' in out, out)
        stdio = tmp / 'stdio'
        project(stdio, ini='bAutoStartServer=True\n', mcp={ENTRY: {'type': 'stdio', 'command': 'unreal'}})
        code, out = run([str(stdio)])
        case('an unreal-mcp entry that is stdio fails', code == 2 and 'type \'stdio\'' in out, out)
        proxy = tmp / 'proxy'
        project(proxy, ini='bAutoStartServer=True\n', mcp={PROXY: {
            'type': 'stdio', 'command': str(tmp / 'Engine' / 'unreal_mcp_proxy'),
            '_upstreamEntry': {'type': 'http', 'url': 'http://127.0.0.1:8000/mcp'}}})
        code, out = run([str(proxy)])
        case('a proxy whose command is missing fails; its upstream url is read',
             code == 2 and 'does not exist' in out and 'client: http://127.0.0.1:8000/mcp' in out, out)
        bare = tmp / 'bare'
        project(bare, plugins=('ModelContextProtocol',), ini='bAutoStartServer=True\nbEnableToolSearch=False\n')
        code, out = run([str(bare)])
        case('plugin without AllToolsets, no .mcp.json, tool search off: warnings',
             code == 0 and 'AllToolsets' in out and 'GenerateClientConfig ClaudeCode' in out
             and 'bEnableToolSearch=False' in out, out)
        code, out = run([str(bare), '--strict'])
        case('--strict fails on warnings', code == 2, out)
        lab = tmp / 'lab'
        project(lab, ini='bAutoStartServer=True\n', mcp=http)
        code, out = run([str(good), '--other', str(lab)])
        case('two editors on one port fail', code == 2 and 'port 8000 is used by 2 projects' in out, out)
        project(lab, ini='bAutoStartServer=True\nServerPortNumber=8001\n',
                mcp={ENTRY: {'type': 'http', 'url': 'http://127.0.0.1:8001/mcp'}})
        code, out = run([str(good), '--other', str(lab)])
        case('two editors on their own ports pass', code == 0, out)
        ws = tmp / 'ws'
        project(ws / 'CourierRun', ini='bAutoStartServer=True\nServerPortNumber=8002\n')
        write(ws / '.mcp.json', json.dumps({'mcpServers': {ENTRY: {'type': 'http', 'url': 'http://localhost:8002/mcp'}}}))
        code, out = run([str(ws / 'CourierRun')])
        case('a .mcp.json at the workspace root is found; localhost warns', code == 0 and 'talks to localhost' in out, out)
        broken = tmp / 'broken'
        project(broken)
        write(broken / '.mcp.json', '{"mcpServers": {')
        code, out = run([str(broken)])
        case('a .mcp.json that is not JSON fails', code == 2 and 'is not JSON' in out, out)
        none = tmp / 'none'
        project(none, plugins=())
        code, out = run([str(none)])
        case('a project with no MCP configuration is UNVERIFIED', code == 3, out)
        code, out = run([str(tmp / 'nowhere')])
        case('a missing folder is UNVERIFIED', code == 3, out)
        code, out = run(['--no-such-flag'])
        case('a bad flag is a usage error (exit 1)', code == 1, out)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print(f'{TOOL} selftest: {"PASS" if not fails else "FAIL"} {total - len(fails)}/{total}')
    return 0 if not fails else 1


if __name__ == '__main__':
    sys.exit(main())
