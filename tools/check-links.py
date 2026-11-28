#!/usr/bin/env python3
"""Gate the names and links a reader follows: README skill coverage and reference links.

Two checks, each over the whole marketplace:

  readmes  README.md and every translated .github/README.*.md name every skill of every plugin
           (backticked), so a translation that drifted from the source shows. A backticked
           hyphenated token whose first segment is a skill prefix (`unity`, `blender`, ...) and
           which is neither a skill nor a plugin fails too: a renamed or removed skill left in
           one README. ALLOWED lists the names of that shape that are neither, with the reason.
  refs     every pointer a skill's .md files write resolves. A cross-skill pointer is
           `skill` → `reference/x.md`, or a list after one arrow (`skill` → `reference/x.md` §2,
           `reference/y.md`); a "(`plugin` plugin)" tag may sit between the skill and the arrow.
           Each is checked against the named skill, wherever its plugin keeps it. A bare
           `reference/x.md` is checked against its own skill. A filesystem path from one plugin
           into another (`../X` or `skills/X`, X a skill of another plugin; `../P` or `plugins/P`,
           P another plugin) fails, since it cannot resolve once the plugins install on their
           own. `~/.claude/skills` and `.codex/skills` are the user's own directories.

  python3 tools/check-links.py                 # both
  python3 tools/check-links.py --only readmes  # one check (repeatable)

Standard library only. Exit codes: 0 every check held; 2 a check failed; 3 an unreadable file;
1 usage error or a marketplace that does not load.
"""
import argparse
import pathlib
import re
import sys

import plugins

ROOT = pathlib.Path(__file__).resolve().parent.parent
CHECKS = ('readmes', 'refs')

# Backticked tokens shaped like a skill name that are not a skill or a plugin of the marketplace.
ALLOWED = {
    'game-studio': 'the marketplace itself',
    'unity-dev-skills': 'the repository\'s former name, in the migration note',
}

SKILLISH = re.compile(r'`([a-z][a-z0-9]*(?:-[a-z0-9]+)+)`')
ANY_NAME = re.compile(r'`([a-z][a-z0-9-]+)`')

REF = r'`reference/[a-z0-9-]+\.md`'
ARROW = re.compile(r'`([a-z0-9-]+)`(?:\s*\(`[a-z0-9-]+` plugin\))?\s*(?:→|->)\s*('
                   + REF + r'(?:(?:\s*§[\w.-]+)?,\s*' + REF + r')*)')
BARE = re.compile(r'`(reference/[a-z0-9-]+\.md)`')
PATH_REF = re.compile(r'(?<![\w.-])(?:\.\./|(?:plugins/[a-z0-9-]+/)?(?<!\.claude/)(?<!\.codex/)skills/)'
                      r'([a-z0-9-]+)(?![\w-])')
PLUGIN_REF = re.compile(r'(?<![\w.-])(?<!\.claude/)(?<!\.codex/)(?:\.\./|plugins/)([a-z0-9-]+)(?![\w-])')


class Unreadable(Exception):
    pass


def read(f: pathlib.Path) -> str:
    try:
        return f.read_text(encoding='utf-8')
    except (OSError, UnicodeDecodeError) as e:
        raise Unreadable(f'{f}: {e}') from None


def readme_files() -> list:
    return [ROOT / 'README.md'] + sorted((ROOT / '.github').glob('README.*.md'))


def readme_problems(text: str, names: set, plugin_names: set) -> tuple:
    """(skills the README never names, skill-shaped tokens that name nothing)."""
    found = {m for m in ANY_NAME.findall(text) if m in names}
    prefixes = {n.split('-')[0] for n in names}
    unknown = {t for t in SKILLISH.findall(text)
               if t.split('-')[0] in prefixes and t not in names and t not in plugin_names and t not in ALLOWED}
    return names - found, unknown


def check_readmes() -> list:
    names = plugins.skill_names()
    plugin_names = {p.name for p in plugins.plugins()}
    errors = []
    for f in readme_files():
        label = f.relative_to(ROOT).as_posix()
        if not f.is_file():
            if f.name == 'README.md' and f.parent == ROOT:
                errors.append(f'{label}: missing')
            continue
        missing, unknown = readme_problems(read(f), names, plugin_names)
        if missing or unknown:
            errors.append(f'{label}: missing={sorted(missing)} unknown={sorted(unknown)}')
        else:
            print(f'{label}: all {len(names)} skills present')
    return errors


def check_refs() -> list:
    names = plugins.skill_names()
    plugin_names = {p.name for p in plugins.plugins()}
    missing = []
    for sk in plugins.skill_dirs():
        mine = plugins.plugin_of(sk.name).name
        for f in sorted(sk.rglob('*.md')):
            txt = read(f)
            where = f.relative_to(ROOT).as_posix()
            for skill, refs in sorted(set(ARROW.findall(txt))):
                for r in BARE.findall(refs):
                    if skill not in names or not (plugins.find_skill(skill) / r).exists():
                        missing.append(f'{where} -> {skill} {r}')
            rest = ARROW.sub('', txt)
            for r in sorted(set(BARE.findall(rest))):
                if not (sk / r).exists():
                    missing.append(f'{where} -> {r}')
            for other in sorted(set(PATH_REF.findall(txt))):
                if other in names and plugins.plugin_of(other).name != mine:
                    missing.append(f'{where} -> a path into {other}, a skill of the '
                                   f'{plugins.plugin_of(other).name} plugin')
            for other in sorted(set(PLUGIN_REF.findall(txt))):
                if other in plugin_names and other != mine:
                    missing.append(f'{where} -> a path into the {other} plugin')
    if not missing:
        print(f'{len(names)} skills in {len(plugin_names)} plugins, no dangling reference links')
    return missing


class UsageParser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        self.exit(1, f'{self.prog}: error: {message}\n')


def main() -> int:
    ap = UsageParser(description=__doc__.split('\n')[0])
    ap.add_argument('--only', action='append', choices=CHECKS, help='run only this check (repeatable)')
    a = ap.parse_args()
    failed = 0
    for check in a.only or CHECKS:
        print(f'== {check}')
        try:
            errors = check_readmes() if check == 'readmes' else check_refs()
        except Unreadable as e:
            print(f'ERROR unreadable {e}')
            return 3
        for e in errors:
            print(f'FAIL {e}')
        failed += len(errors)
    print(f'{len(a.only or CHECKS)} link checks, {failed} problems')
    return 2 if failed else 0


if __name__ == '__main__':
    sys.exit(plugins.guarded(main))
