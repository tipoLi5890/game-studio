#!/usr/bin/env python3
"""Prove the gates take one more engine plugin without an edit to any tool.

Copies the repository's files (tracked, plus new files not yet committed; ignored files left
out) into a temporary directory, adds the mock engine plugin of tools/fixtures/third-plugin/
there (two skills, a .gd script, a global-namespace .cs, an arrow pointer into an assets
skill, KIND `engine mock`, its plugin.json and its marketplace entry, and its skill names in
every README), then runs the copy's own tools against the copy:

  plugins.py, sync-codex-manifests.py, lint-skills.py, check-consistency.py, check-csharp.py,
  check-links.py and check-contracts.py --only flags --only deps --only versions: each exits 0;
  check-registry.py exits 0 as the control, then fails once the mock plugin carries a copy
  of the default budget table (the negative case).

The mock plugin's version is the one game-assets carries in the copy, so it heads the
changelog like every other plugin's. The real checkout is only read: every write lands in
the temporary directory, which is removed afterwards unless --keep is given.

  python3 tools/test-third-plugin.py             # build the copy, run every step
  python3 tools/test-third-plugin.py --dry-run   # build the copy, run plugins.py there, list the steps
  python3 tools/test-third-plugin.py --keep      # leave the copy in place and print its path

Needs git (to list the files) and pyyaml (lint-skills). Standard library otherwise.
Exit codes: 0 every step gave the expected verdict; 2 a step did not (a gate failed on the
copy, or the negative case passed); 3 harness error (git, the copy, a fixture or a step that
timed out); 1 usage error.
"""
import argparse
import importlib.util
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
FIXTURE = ROOT / 'tools' / 'fixtures' / 'third-plugin'
MOCK = 'mock-dev'
ENTRY = 'marketplace-entry.json'
TIMEOUT = 600
COPY_NAME = 'budget-copy.md'
COPY_SKILL = 'mock-import'


class Harness(Exception):
    """The test could not be set up or run; no verdict on the gates."""


def tracked_files() -> list:
    """Paths (relative) git would commit: tracked ones still on disk, and untracked ones not ignored."""
    try:
        r = subprocess.run(['git', '-C', str(ROOT), 'ls-files', '-z', '--cached', '--others', '--exclude-standard'],
                           capture_output=True, timeout=120)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise Harness(f'git ls-files failed: {e}') from None
    if r.returncode != 0:
        raise Harness(f'git ls-files exited {r.returncode}: {r.stderr.decode(errors="replace").strip()[:200]}')
    names = sorted({n for n in r.stdout.decode('utf-8', errors='surrogateescape').split('\0') if n})
    return [n for n in names if (ROOT / n).is_file() or (ROOT / n).is_symlink()]


def copy_repo(dest: pathlib.Path) -> int:
    files = tracked_files()
    if not files:
        raise Harness('git lists no files')
    for rel in files:
        src, dst = ROOT / rel, dest / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        if src.is_symlink():
            os.symlink(os.readlink(src), dst)
        else:
            shutil.copyfile(src, dst)
    return len(files)


def load_json(p: pathlib.Path):
    try:
        return json.loads(p.read_text(encoding='utf-8'))
    except (OSError, ValueError) as e:
        raise Harness(f'{p}: {e}') from None


def dump_json(p: pathlib.Path, data) -> None:
    p.write_text(json.dumps(data, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')


def add_mock_plugin(repo: pathlib.Path) -> list:
    """Install the fixture plugin into the copy; returns its skill names."""
    src = FIXTURE / MOCK
    entry_file = FIXTURE / ENTRY
    if not src.is_dir() or not entry_file.is_file():
        raise Harness(f'{FIXTURE.relative_to(ROOT)} must hold {MOCK}/ and {ENTRY}')
    dest = repo / 'plugins' / MOCK
    if dest.exists():
        raise Harness(f'the copy already has plugins/{MOCK}/; the fixture would overwrite it')
    shutil.copytree(src, dest, ignore=shutil.ignore_patterns('__pycache__', '.DS_Store'))
    skills = sorted(d.name for d in (dest / 'skills').iterdir() if d.is_dir())
    if len(skills) < 2:
        raise Harness(f'the fixture plugin has {len(skills)} skills, expected two')

    # Its version is the release's, read from an assets plugin of the copy, so it heads the changelog.
    market_file = repo / '.claude-plugin' / 'marketplace.json'
    market = load_json(market_file)
    version = None
    for e in market.get('plugins', []):
        kind_file = repo / 'plugins' / e.get('name', '') / 'KIND'
        manifest = repo / 'plugins' / e.get('name', '') / '.claude-plugin' / 'plugin.json'
        if kind_file.is_file() and kind_file.read_text(encoding='utf-8').strip() == 'assets' and manifest.is_file():
            version = load_json(manifest).get('version')
            break
    if not version:
        raise Harness('no plugin of KIND `assets` with a version in the copy, so the mock has no version to carry')
    manifest = dest / '.claude-plugin' / 'plugin.json'
    data = load_json(manifest)
    data['version'] = version
    dump_json(manifest, data)

    entry = load_json(entry_file)
    if any(e.get('name') == MOCK for e in market.get('plugins', [])):
        raise Harness(f'the copy\'s marketplace already lists {MOCK}')
    market.setdefault('plugins', []).append(entry)
    dump_json(market_file, market)

    # Every README names every skill; a new plugin's skills go into each.
    line = f'\n`{MOCK}` (the test fixture): ' + ', '.join(f'`{s}`' for s in skills) + '.\n'
    readmes = [repo / 'README.md'] + sorted((repo / '.github').glob('README.*.md'))
    for f in readmes:
        if f.is_file():
            with f.open('a', encoding='utf-8') as fh:
                fh.write(line)
    return skills


def budget_table(repo: pathlib.Path) -> tuple:
    """(the default budget file as `<skill>/<path>`, its class table's lines), from the copy's check-registry."""
    reg = repo / 'tools' / 'check-registry.py'
    if not reg.is_file():
        raise Harness('the copy has no tools/check-registry.py')
    m = re.search(r'''^BUDGETS\s*=\s*['"]([^'"]+)['"]''', reg.read_text(encoding='utf-8'), re.M)
    if not m:
        raise Harness('tools/check-registry.py names no BUDGETS file')
    skill, _, rest = m.group(1).partition('/')
    hits = sorted((repo / 'plugins').glob(f'*/skills/{skill}/{rest}'))
    if len(hits) != 1:
        raise Harness(f'BUDGETS {m.group(1)}: {len(hits)} files in the copy, expected one')
    lines, fence = hits[0].read_text(encoding='utf-8').splitlines(), None
    # The shape check-registry reads as a budget table: a `class` first column and a budget column.
    rule = re.compile(r'^\s*\|?\s*:?-+:?\s*(?:\|\s*:?-+:?\s*)*\|?\s*$')
    budget_column = re.compile(r'\btris?\b|_tris\b|triangle|\bfaces?\b|_faces\b|tex_px|texture', re.I)
    for i, line in enumerate(lines[:-1]):
        f = re.match(r'\s*(`{3,}|~{3,})', line)
        if f:
            fence = f.group(1)[0] if fence is None else (None if fence == f.group(1)[0] else fence)
            continue
        cells = [re.sub(r'[`*]', '', c).strip().lower() for c in line.strip().strip('|').split('|')]
        if fence is None and '|' in line and cells[0] == 'class' and rule.match(lines[i + 1]) \
                and any(budget_column.search(c) for c in cells[1:]):
            table = [line, lines[i + 1]]
            for row in lines[i + 2:]:
                if '|' not in row:
                    break
                table.append(row)
            if len(table) >= 5:
                return m.group(1), table
    raise Harness(f'{m.group(1)} has no class table of three or more rows to copy')


def run(repo: pathlib.Path, args: list, timeout: int) -> tuple:
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE='1', PYTHONUTF8='1')
    try:
        r = subprocess.run([sys.executable, *args], cwd=repo, env=env, capture_output=True, text=True,
                           encoding='utf-8', errors='replace', timeout=timeout)
    except subprocess.TimeoutExpired:
        raise Harness(f'{" ".join(args)} timed out after {timeout}s') from None
    return r.returncode, r.stdout + r.stderr


def tail(out: str, n: int = 25) -> str:
    return ''.join(f'\n    {line}' for line in out.rstrip().splitlines()[-n:])


def steps(n: int) -> list:
    """(label, argv, expected exit, patterns the output must contain); n plugins with the mock added."""
    return [
        ('plugins.py lists the mock as an engine plugin', ['tools/plugins.py'], 0,
         [rf'^{MOCK}: 2 skills, plugins/{MOCK}, engine mock$', rf'^{n} plugins, ']),
        ('sync-codex-manifests.py writes its manifests', ['tools/sync-codex-manifests.py'], 0, [rf'synced {n} plugin']),
        ('lint-skills.py', ['tools/lint-skills.py'], 0, [rf'in {n} plugins', rf'{MOCK} \d+/']),
        ('check-consistency.py', ['tools/check-consistency.py'], 0, []),
        ('check-csharp.py skips the mock plugin\'s C#', ['tools/check-csharp.py'], 0, [r'skipped [1-9]\d* \.cs file']),
        ('check-links.py', ['tools/check-links.py'], 0, [rf'skills in {n} plugins']),
        ('check-contracts.py --only flags --only deps --only versions',
         ['tools/check-contracts.py', '--only', 'flags', '--only', 'deps', '--only', 'versions'], 0, []),
        ('check-registry.py (control: no copied budget table)', ['tools/check-registry.py'], 0, []),
    ]


def generated_files_ok(repo: pathlib.Path) -> list:
    """What sync-codex-manifests must have written for the mock plugin."""
    root = repo / 'plugins' / MOCK
    want = [root / '.codex-plugin' / 'plugin.json', root / 'LICENSE', root / 'VERSIONS.md',
            root / 'THIRD_PARTY_NOTICES.md', root / 'schemas']
    problems = [f'{p.relative_to(repo)} was not generated' for p in want if not p.exists()]
    agents = repo / '.agents' / 'plugins' / 'marketplace.json'
    if agents.is_file() and MOCK not in {e.get('name') for e in load_json(agents).get('plugins', [])}:
        problems.append(f'.agents/plugins/marketplace.json does not list {MOCK}')
    return problems


def run_step(repo, label, args, expect, patterns, timeout) -> bool:
    code, out = run(repo, args, timeout)
    missing = [p for p in patterns if not re.search(p, out, re.M)]
    if code == expect and not missing:
        print(f'ok   {label}')
        return True
    why = f'exit {code}, expected {expect}' if code != expect else f'output lacks {missing}'
    print(f'FAIL {label}: {why}{tail(out)}')
    return False


def negative_budget_copy(repo: pathlib.Path, timeout: int) -> bool:
    home, table = budget_table(repo)
    target = repo / 'plugins' / MOCK / 'skills' / COPY_SKILL / 'reference' / COPY_NAME
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text('# Budgets\n\nA copy of the default table, which check-registry must refuse.\n\n'
                      + '\n'.join(table) + '\n', encoding='utf-8')
    code, out = run(repo, ['tools/check-registry.py'], timeout)
    rel = target.relative_to(repo).as_posix()
    named = [ln for ln in out.splitlines() if ln.startswith('ERROR') and rel in ln
             and 'copy of the default budget table' in ln]
    label = f'check-registry.py fails on a copy of {home}\'s table in plugins/{MOCK}'
    if code != 0 and named:
        print(f'ok   {label} (exit {code})')
        return True
    why = 'it exited 0' if code == 0 else f'exit {code}, but no ERROR line names {rel} as a copy'
    print(f'FAIL {label}: {why}{tail(out)}')
    return False


class UsageParser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        self.exit(1, f'{self.prog}: error: {message}\n')


def main() -> int:
    ap = UsageParser(description=__doc__.split('\n')[0])
    ap.add_argument('--dry-run', action='store_true', help='build the copy, run plugins.py there and list the steps')
    ap.add_argument('--keep', action='store_true', help='keep the temporary copy and print its path')
    ap.add_argument('--timeout', type=int, default=TIMEOUT, help=f'seconds per step (default {TIMEOUT})')
    a = ap.parse_args()
    if not a.dry_run and importlib.util.find_spec('yaml') is None:
        print('ERROR pyyaml is not installed; lint-skills.py needs it (pip install pyyaml)')
        return 3
    tmp = pathlib.Path(tempfile.mkdtemp(prefix='game-studio-third-plugin-'))
    repo = tmp / 'repo'
    try:
        n = copy_repo(repo)
        skills = add_mock_plugin(repo)
        print(f'copied {n} files to {repo}; added plugins/{MOCK} ({", ".join(skills)})')
        STEPS = steps(len(load_json(repo / '.claude-plugin' / 'marketplace.json').get('plugins', [])))
        if a.dry_run:
            label, args, expect, patterns = STEPS[0]
            ok = run_step(repo, label, args, expect, patterns, a.timeout)
            for label, args, _, _ in STEPS[1:]:
                print(f'step {label}: python3 {" ".join(args)}')
            print(f'step check-registry.py fails on a copied budget table in plugins/{MOCK}')
            return 0 if ok else 2
        results = []
        for label, args, expect, patterns in STEPS:
            results.append(run_step(repo, label, args, expect, patterns, a.timeout))
            if args[0] == 'tools/sync-codex-manifests.py' and results[-1]:
                problems = generated_files_ok(repo)
                for p in problems:
                    print(f'FAIL {p}')
                results.append(not problems)
        results.append(negative_budget_copy(repo, a.timeout))
        bad = results.count(False)
        print(f'third plugin: {len(results)} expectations, {bad} not met')
        return 2 if bad else 0
    except Harness as e:
        print(f'ERROR {e}')
        return 3
    except OSError as e:
        print(f'ERROR copying into {tmp}: {e}')
        return 3
    finally:
        if a.keep:
            print(f'kept {repo}')
        else:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == '__main__':
    sys.exit(main())
