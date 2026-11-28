#!/usr/bin/env python3
"""The marketplace's plugins and skills, read from .claude-plugin/marketplace.json.

Every tool in tools/ and every CI step finds skills through this module, so a new plugin is
one marketplace entry, one directory and its KIND file. Tools name a skill's file as
`<skill>/<path>`, and what a plugin is for comes from its KIND file, not from a list of plugin
names in a tool. plugins/<name>/KIND is one line: `assets` (engine-neutral
asset skills) or `engine <engine>` (an engine plugin, e.g. `engine unity`); it becomes
Plugin.kind ('assets' | 'engine') and Plugin.engine (None, or the engine word).
It fails loudly (PluginsError) on a marketplace entry whose source is missing or is not
`./plugins/<its name>`, a directory under plugins/ that no entry lists, a plugin without its
manifest, skills directory or a well-formed KIND file, a duplicate plugin name, or a skill
name that two plugins both carry. `guarded(main)` runs a tool's main() and turns a
PluginsError into one `ERROR ...` line and exit 1. Standard library only.

    import plugins
    plugins.plugins()          # [Plugin(name, root, skills_dir, manifest, entry, kind, engine), ...]
    plugins.skill_dirs()       # every skill directory, sorted by skill name
    plugins.skill_names()      # {name, ...}
    plugins.find_skill(name)   # Path of the skill directory
    plugins.plugin_of(name)    # the Plugin that carries it
    plugins.skill_path(rel)    # 'skill/scripts/x.py' -> its Path in whichever plugin carries it
    plugins.rel_to_skills(p)   # Path -> 'skill/scripts/x.py' (the form run-selftests rows use)

  python3 tools/plugins.py            # list plugins and their skill counts
  python3 tools/plugins.py find NAME  # the directory of one skill
"""
import json
import pathlib
import re
import sys
from dataclasses import dataclass
from typing import Optional

ROOT = pathlib.Path(__file__).resolve().parent.parent
MARKETPLACE = ROOT / '.claude-plugin' / 'marketplace.json'
KIND_FILE = 'KIND'
KIND_LINE = re.compile(r'(assets)|engine ([a-z][a-z0-9-]*)')


class PluginsError(Exception):
    """The marketplace and the directories under plugins/ do not agree."""


@dataclass(frozen=True)
class Plugin:
    name: str
    root: pathlib.Path
    skills_dir: pathlib.Path
    manifest: pathlib.Path
    entry: dict
    kind: str                  # 'assets' | 'engine'
    engine: Optional[str]      # None for assets; the engine word ('unity', ...) for an engine plugin

    def skill_dirs(self) -> list:
        return sorted(d for d in self.skills_dir.iterdir() if _is_skill_dir(d))


def _is_skill_dir(d: pathlib.Path) -> bool:
    return d.is_dir() and not d.name.startswith(('.', '__'))


def read_kind(name: str, root: pathlib.Path) -> tuple:
    """('assets', None) or ('engine', '<engine>') from plugins/<name>/KIND."""
    f = root / KIND_FILE
    where = f'plugins/{name}/{KIND_FILE}'
    if not f.is_file():
        raise PluginsError(f'plugin {name!r}: {where} is missing; it is one line, '
                           '`assets` or `engine <engine>`')
    try:
        text = f.read_text(encoding='utf-8')
    except (OSError, UnicodeDecodeError) as e:
        raise PluginsError(f'plugin {name!r}: {where} is unreadable: {e}') from None
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    m = KIND_LINE.fullmatch(lines[0]) if len(lines) == 1 else None
    if not m:
        raise PluginsError(f'plugin {name!r}: {where} is {text.strip()[:60]!r}; it must be one line, '
                           '`assets` or `engine <engine>`')
    return ('assets', None) if m.group(1) else ('engine', m.group(2))


_CACHE: dict = {}


def load() -> dict:
    """{'plugins': [Plugin], 'skills': {name: path}, 'owner': {name: Plugin}}, validated once."""
    if _CACHE:
        return _CACHE
    if not MARKETPLACE.is_file():
        raise PluginsError(f'{MARKETPLACE.relative_to(ROOT)} is missing')
    try:
        market = json.loads(MARKETPLACE.read_text(encoding='utf-8'))
    except ValueError as e:
        raise PluginsError(f'{MARKETPLACE.relative_to(ROOT)} does not parse: {e}')
    entries = market.get('plugins') or []
    if not entries:
        raise PluginsError(f'{MARKETPLACE.relative_to(ROOT)} lists no plugins')

    found, skills, owner = [], {}, {}
    for entry in entries:
        name, source = entry.get('name'), entry.get('source')
        if not name or not isinstance(source, str):
            raise PluginsError(f'marketplace entry {entry.get("name")!r}: needs a name and a string source')
        if any(p.name == name for p in found):
            raise PluginsError(f'marketplace lists the plugin {name!r} twice')
        if source != f'./plugins/{name}':
            raise PluginsError(f'plugin {name!r}: source {source!r} must be \'./plugins/{name}\'')
        root = (ROOT / source).resolve()
        if not root.is_dir():
            raise PluginsError(f'plugin {name!r}: source {source!r} is not a directory')
        manifest = root / '.claude-plugin' / 'plugin.json'
        if not manifest.is_file():
            raise PluginsError(f'plugin {name!r}: {manifest.relative_to(ROOT)} is missing')
        skills_dir = root / 'skills'
        if not skills_dir.is_dir():
            raise PluginsError(f'plugin {name!r}: {skills_dir.relative_to(ROOT)} is missing')
        kind, engine = read_kind(name, root)
        plugin = Plugin(name, root, skills_dir, manifest, entry, kind, engine)
        found.append(plugin)
        for d in plugin.skill_dirs():
            if d.name in skills:
                raise PluginsError(f'skill {d.name!r} is in both plugin {owner[d.name].name!r} and '
                                   f'plugin {name!r}: skill names are unique across the marketplace')
            skills[d.name] = d
            owner[d.name] = plugin
    listed = {p.name for p in found}
    plugins_dir = ROOT / 'plugins'
    if plugins_dir.is_dir():
        for d in sorted(plugins_dir.iterdir()):
            if d.is_dir() and not d.name.startswith(('.', '__')) and d.name not in listed:
                raise PluginsError(f'plugins/{d.name}/ is a plugin directory with no entry in '
                                   f'{MARKETPLACE.relative_to(ROOT)}')
    _CACHE.update({'plugins': found, 'skills': skills, 'owner': owner})
    return _CACHE


def guarded(main) -> int:
    """Validate the marketplace, then run main(); a PluginsError is one ERROR line and exit 1."""
    try:
        load()
        return main()
    except PluginsError as e:
        print(f'ERROR {e}')
        return 1


def plugins() -> list:
    return list(load()['plugins'])


def skill_dirs() -> list:
    skills = load()['skills']
    return [skills[n] for n in sorted(skills)]


def skill_names() -> set:
    return set(load()['skills'])


def find_skill(name: str) -> pathlib.Path:
    try:
        return load()['skills'][name]
    except KeyError:
        raise PluginsError(f'no skill named {name!r} in any plugin') from None


def plugin_of(name: str) -> Plugin:
    try:
        return load()['owner'][name]
    except KeyError:
        raise PluginsError(f'no skill named {name!r} in any plugin') from None


def skill_path(rel: str) -> pathlib.Path:
    """'<skill>/<path>' -> the path inside whichever plugin carries <skill>."""
    skill, _, rest = rel.partition('/')
    base = find_skill(skill)
    return base / rest if rest else base


def rel_to_skills(p: pathlib.Path) -> str:
    """The `<skill>/<path>` form of a path under any plugin's skills/ directory."""
    p = pathlib.Path(p).resolve()
    for plugin in plugins():
        try:
            return p.relative_to(plugin.skills_dir).as_posix()
        except ValueError:
            continue
    raise PluginsError(f'{p} is not under any plugin skills/ directory')


def main(argv: list) -> int:
    try:
        if len(argv) == 3 and argv[1] == 'find':
            print(find_skill(argv[2]))
            return 0
        if len(argv) != 1:
            print(__doc__.split('\n\n')[-1])
            return 1
        for p in plugins():
            kind = f'engine {p.engine}' if p.kind == 'engine' else p.kind
            print(f'{p.name}: {len(p.skill_dirs())} skills, {p.root.relative_to(ROOT)}, {kind}')
        print(f'{len(plugins())} plugins, {len(skill_names())} skills')
        return 0
    except PluginsError as e:
        print(f'ERROR {e}')
        return 1


if __name__ == '__main__':
    sys.exit(main(sys.argv))
