#!/usr/bin/env python3
"""Regenerate the Codex-format files from the Claude-format sources of truth.

Sources of truth (edit these):   .claude-plugin/marketplace.json
                                 plugins/<name>/.claude-plugin/plugin.json
                                 LICENSE, THIRD_PARTY_NOTICES.md, VERSIONS.md, schemas/ (at the root)
Generated (never hand-edit):     plugins/<name>/.codex-plugin/plugin.json
                                 plugins/<name>/LICENSE, plugins/<name>/THIRD_PARTY_NOTICES.md,
                                 plugins/<name>/VERSIONS.md, plugins/<name>/schemas/
                                 .agents/plugins/marketplace.json

A plugin is installed on its own, so each carries its own copy of the licence, the third-party
notices, the version table and the data schemas its skills point at; the Codex manifest is the Claude one plus where the skills live.

  python3 tools/sync-codex-manifests.py
"""
import json
import pathlib
import shutil
import sys

import plugins

ROOT = pathlib.Path(__file__).resolve().parent.parent
COPIED = ('LICENSE', 'THIRD_PARTY_NOTICES.md', 'VERSIONS.md')
SCHEMAS = 'schemas'


def load(p: pathlib.Path):
    return json.loads(p.read_text(encoding='utf-8'))


def dump(p: pathlib.Path, data) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')


def copy_schemas(dest: pathlib.Path) -> None:
    """Make dest hold exactly the files of the root schemas/ (a removed schema leaves no stale copy)."""
    src = ROOT / SCHEMAS
    want = {f.relative_to(src) for f in src.rglob('*') if f.is_file()}
    if dest.is_dir():
        for f in sorted(dest.rglob('*'), reverse=True):
            if f.is_file() and f.relative_to(dest) not in want:
                f.unlink()
            elif f.is_dir() and not any(f.iterdir()):
                f.rmdir()
    for rel in sorted(want):
        (dest / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src / rel, dest / rel)


def main() -> int:
    market = load(ROOT / '.claude-plugin' / 'marketplace.json')
    entries = []
    for plugin in plugins.plugins():
        # Codex plugin manifest: the Claude one plus where its skills live.
        codex_plugin = load(plugin.manifest)
        codex_plugin['skills'] = './skills/'
        dump(plugin.root / '.codex-plugin' / 'plugin.json', codex_plugin)
        for name in COPIED:
            shutil.copyfile(ROOT / name, plugin.root / name)
        copy_schemas(plugin.root / SCHEMAS)

        e = plugin.entry
        src = e.get('source')
        source = {'source': 'local', 'path': src} if isinstance(src, str) else src
        entry = {'name': e['name'], 'description': e['description'], 'source': source}
        if 'homepage' in e:
            entry['homepage'] = e['homepage']
        entries.append(entry)
    dump(ROOT / '.agents' / 'plugins' / 'marketplace.json', {
        'name': market['name'],
        'description': market['description'],
        'plugins': entries,
    })
    print(f'synced {len(entries)} plugin manifest(s), {len(entries)} marketplace entry/entries')
    return 0


if __name__ == '__main__':
    sys.exit(plugins.guarded(main))
