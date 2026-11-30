#!/usr/bin/env python3
"""refresh-unity-cli-manifest.py — rebuild tools/data/unity-cli-commands.json from the `unity` CLI.

  python3 tools/refresh-unity-cli-manifest.py                       # asks the `unity` on PATH
  python3 tools/refresh-unity-cli-manifest.py --unity ~/.unity/bin/unity
  python3 tools/refresh-unity-cli-manifest.py --from commands.json --cli-version 1.1.0
  python3 tools/refresh-unity-cli-manifest.py --check               # exit 2 when the file is stale

Live, it runs `unity commands --format json`, `unity version --format json` and `unity <verb> --help`
for each passthrough verb below (none of them starts an Editor). --from reads a saved
`unity commands --format json` instead; that output carries no version, so --cli-version is then
required, and the passthrough verbs are taken as listed here. The manifest keeps names only, never
descriptions:

  cli             the CLI version the manifest was taken from
  global_options  the options every command accepts (the intersection over all of them), plus
                  -h/--help, which the CLI's help lists on every command and its JSON leaves out
  root_options    accepted only before the first verb: -V/--version (from `unity --help`)
  root_commands   verbs the CLI accepts that its JSON does not list: help (from `unity --help`)
  passthrough     verbs that hand every later word to an external tool the CLI installs (`unity
                  plugin` lists the tools; cm and uvcs are the version-control client, ugs, ai,
                  transform and assetlibrary the others): not in `unity commands`, and a word
                  after one is that tool's, never checked. Live, a verb the CLI refuses as unknown
                  (exit 2) is dropped with a warning.
  commands        one entry per command path ("projects create"): its aliases, its positional
                  arguments (a trailing ... marks a variadic one) and its options, each
                  [long, short or null, value] with value "required", "optional", "variadic"
                  (one or more values, as in <module...>) or null.
                  A command's options include those it inherits from its parent commands.
  exit_codes      code -> [NAME, retryable]

tools/check-contracts.py (unity-cli) reads it; refresh it when the CLI the docs target moves.
The output is sorted and carries no timestamp, so a rerun on the same CLI is byte-identical.

Exit codes: 0 written (or --check: up to date); 2 --check: the file differs; 3 the CLI could not
be run or its output is not the expected envelope; 1 usage error. Standard library only.
"""
import argparse
import json
import os
import pathlib
import shutil
import subprocess
import sys

TOOL = 'refresh-unity-cli-manifest'
ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = ROOT / 'tools' / 'data' / 'unity-cli-commands.json'
# What `unity --help` lists that `unity commands --format json` does not.
HELP_OPTION = ['--help', '-h', None]
ROOT_OPTIONS = [['--version', '-V', None]]
ROOT_COMMANDS = ['help']
# Verbs `unity plugin` components add; an uninstalled one still answers (exit 1, TOOL_NOT_INSTALLED).
PASSTHROUGH = ['ai', 'assetlibrary', 'cm', 'transform', 'ugs', 'uvcs']
BAD_ARGS = 2
TIMEOUT = 60


class UsageParser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        self.exit(1, f'{self.prog}: error: {message}\n')


class CliError(Exception):
    pass


def run_json(unity: str, args: list) -> dict:
    """One CLI call under --format json; its envelope, or CliError."""
    cmd = [unity, *args, '--format', 'json', '--non-interactive', '--no-banner']
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=TIMEOUT,
                           stdin=subprocess.DEVNULL, env=dict(os.environ, NO_COLOR='1'))
    except (OSError, subprocess.TimeoutExpired) as e:
        raise CliError(f'could not run {" ".join(cmd)}: {e}') from None
    try:
        doc = json.loads(p.stdout)
    except ValueError:
        raise CliError(f'{" ".join(cmd)} exited {p.returncode} with no JSON on stdout') from None
    if p.returncode != 0 or not isinstance(doc, dict) or doc.get('success') is not True:
        codes = [e.get('code') for e in (doc.get('errors') or []) if isinstance(e, dict)] \
            if isinstance(doc, dict) else []
        raise CliError(f'{" ".join(cmd)} exited {p.returncode}, errors {codes}')
    return doc


def known_passthrough(unity: str) -> list:
    """The PASSTHROUGH verbs this CLI does not refuse as unknown."""
    keep = []
    for verb in PASSTHROUGH:
        try:
            p = subprocess.run([unity, verb, '--help', '--format', 'json', '--non-interactive', '--no-banner'],
                               capture_output=True, text=True, timeout=TIMEOUT, stdin=subprocess.DEVNULL)
        except (OSError, subprocess.TimeoutExpired) as e:
            raise CliError(f'could not run {unity} {verb} --help: {e}') from None
        if p.returncode == BAD_ARGS:
            print(f'{TOOL}: WARN `unity {verb}` is refused as unknown (exit 2); left out', file=sys.stderr)
        else:
            keep.append(verb)
    return keep


def value_kind(opt: dict):
    ph = (opt.get('valuePlaceholder') or '').strip()
    if ph.startswith('<') and ph.endswith('...>'):
        return 'variadic'
    if ph.startswith('<'):
        return 'required'
    if ph.startswith('['):
        return 'optional'
    return None


def option_row(opt: dict) -> list:
    return [opt['long'], opt.get('short'), value_kind(opt)]


def walk(nodes: list):
    for n in nodes:
        yield n
        yield from walk(n.get('subcommands') or [])


def build(doc: dict, cli_version: str, passthrough: list) -> dict:
    data = doc.get('data') if isinstance(doc, dict) else None
    if not isinstance(data, dict) or not isinstance(data.get('commands'), list):
        raise CliError('the input is not a `unity commands --format json` envelope (no data.commands list)')
    nodes = list(walk(data['commands']))
    if not nodes:
        raise CliError('data.commands is empty')
    # Each node's globalOptions also carries the options of its parent commands; the true
    # globals are the ones every node has.
    rows = {}
    common = None
    for n in nodes:
        names = set()
        for o in n.get('globalOptions') or []:
            rows[o['long']] = option_row(o)
            names.add(o['long'])
        common = names if common is None else common & names
    global_options = sorted([rows[k] for k in common] + [HELP_OPTION], key=lambda r: r[0])
    commands = {}
    for n in nodes:
        opts = {o['long']: option_row(o) for o in n.get('options') or []}
        for o in n.get('globalOptions') or []:
            if o['long'] not in common:
                opts.setdefault(o['long'], option_row(o))
        args = [a['name'] + ('...' if a.get('variadic') else '') for a in n.get('arguments') or []]
        path = n['path']
        if path in commands:
            raise CliError(f'command path {path!r} appears twice')
        commands[path] = {'aliases': sorted(n.get('aliases') or []), 'arguments': args,
                          'options': sorted(opts.values(), key=lambda r: r[0])}
    exit_codes = {}
    for e in data.get('exitCodes') or []:
        exit_codes[str(e['code'])] = [e['name'], bool(e.get('retry'))]
    return {'cli': cli_version,
            'source': 'unity commands --format json',
            'global_options': global_options,
            'root_options': ROOT_OPTIONS,
            'root_commands': ROOT_COMMANDS,
            'passthrough': sorted(passthrough),
            'commands': dict(sorted(commands.items())),
            'exit_codes': dict(sorted(exit_codes.items(), key=lambda kv: int(kv[0])))}


def render(manifest: dict) -> str:
    """One command per line: small, sorted, and diffable."""
    head = {k: v for k, v in manifest.items() if k not in ('commands', 'exit_codes')}
    out = ['{']
    for k, v in head.items():
        out.append(f'  {json.dumps(k)}: {json.dumps(v)},')
    out.append('  "commands": {')
    items = list(manifest['commands'].items())
    for i, (path, entry) in enumerate(items):
        out.append(f'    {json.dumps(path)}: {json.dumps(entry, sort_keys=True)}{"," if i < len(items) - 1 else ""}')
    out.append('  },')
    out.append('  "exit_codes": {')
    codes = list(manifest['exit_codes'].items())
    for i, (code, row) in enumerate(codes):
        out.append(f'    {json.dumps(code)}: {json.dumps(row)}{"," if i < len(codes) - 1 else ""}')
    out.append('  }')
    out.append('}')
    return '\n'.join(out) + '\n'


def main() -> int:
    ap = UsageParser(description=__doc__.split('\n')[0])
    ap.add_argument('--unity', default='unity', metavar='BIN', help='the CLI to ask (default: unity on PATH)')
    ap.add_argument('--from', dest='src', metavar='FILE', help='a saved `unity commands --format json` output')
    ap.add_argument('--cli-version', metavar='V', help='the CLI version FILE came from (required with --from)')
    ap.add_argument('--out', metavar='FILE', default=str(OUT), help=f'where to write (default: {OUT.relative_to(ROOT)})')
    ap.add_argument('--check', action='store_true', help='write nothing; exit 2 when --out differs')
    a = ap.parse_args()
    try:
        if a.src:
            if not a.cli_version:
                ap.error('--from needs --cli-version: the commands manifest carries no version')
            try:
                doc = json.loads(pathlib.Path(a.src).read_text(encoding='utf-8'))
            except (OSError, ValueError) as e:
                raise CliError(f'{a.src}: {e}') from None
            version, passthrough = a.cli_version, PASSTHROUGH
        else:
            unity = shutil.which(a.unity)
            if not unity:
                raise CliError(f'{a.unity!r} is not on PATH (or pass --from FILE --cli-version V)')
            doc = run_json(unity, ['commands'])
            version = run_json(unity, ['version']).get('data', {}).get('version')
            if not version:
                raise CliError('`unity version --format json` has no data.version')
            if a.cli_version and a.cli_version != version:
                raise CliError(f'--cli-version {a.cli_version} but the CLI says {version}')
            passthrough = known_passthrough(unity)
        manifest = build(doc, version, passthrough)
        text = render(manifest)
    except CliError as e:
        print(f'{TOOL}: ERROR {e}', file=sys.stderr)
        return 3
    out = pathlib.Path(a.out)
    if a.check:
        old = out.read_text(encoding='utf-8') if out.is_file() else ''
        if old != text:
            print(f'{TOOL}: {out} is stale for CLI {version}; rerun without --check')
            return 2
        print(f'{TOOL}: {out} is up to date (CLI {version})')
        return 0
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding='utf-8')
    print(f'{TOOL}: wrote {out} (CLI {version}, {len(manifest["commands"])} command paths, {len(text.encode())} bytes)')
    return 0


if __name__ == '__main__':
    sys.exit(main())
