#!/usr/bin/env python3
"""Gate every plugins/*/skills/*/SKILL.md and every shipped executable.

A YAML failure means the skill silently fails to load — it does not error, it
just is not there. That is why CI runs this on every push and pull request, not
only at release time.

Checks: the frontmatter block exists, its YAML parses, `name` equals the skill
directory name, `description` is non-empty and inside its character budget, and
SKILL.md is inside its size budget; and that each plugin's skill listing (its
skills' names and descriptions together) fits the listing budget, and so does the
listing of each supported pair installed together: an assets plugin (KIND `assets`)
with any one other plugin. Two engine plugins at once are not budgeted together.
Then syntax-gates what
ships alongside: `bash -n` for shell, the builtin `compile()` for Python (so no
__pycache__ is written), `node --check` for JS when node is present.

  python3 tools/lint-skills.py
"""
import itertools
import pathlib
import re
import shutil
import subprocess
import sys

import yaml

import plugins

ROOT = pathlib.Path(__file__).resolve().parent.parent

# The two budgets a skill stays inside. `description` is trigger text that every
# session loads, so it is charged on every conversation; SKILL.md is a router, and
# depth belongs in the reference/ files it names rather than in the router itself.
MAX_SKILL_BYTES = 12 * 1024
MAX_DESCRIPTION_CHARS = 250

# Claude Code budgets the skill listing at about 1% of the context window — about
# 8,000 characters at 200K — and drops descriptions once the listing overflows, so a
# skill past the budget is listed by name alone and stops triggering. The estimate is
# each line as the listing writes it: `- <plugin>:<name>: <description>`. The budget is
# shared by every installed plugin, so each plugin must fit on its own and so must each
# supported set: a companion plugin (one whose KIND is `assets`, installed beside whichever
# engine a project uses) together with any one other plugin. Two engine plugins at once are
# not a supported set and are not budgeted together.
LISTING_BUDGET_CHARS = 8000


def companion_plugins(marketplace: list) -> set:
    """The plugins installed beside any engine plugin: those of kind assets."""
    return {p.name for p in marketplace if p.kind == 'assets'}


def lint_executables() -> list:
    errors = []
    skills = plugins.skill_dirs()
    for f in (p for d in skills for p in d.glob('**/*.sh')):
        r = subprocess.run(['bash', '-n', str(f)], capture_output=True, text=True)
        if r.returncode != 0:
            errors.append(f'{f.relative_to(ROOT)}: bash -n failed: {r.stderr.strip()[:120]}')
    pys = [p for p in [q for d in skills for q in d.glob('**/*.py')] + list(ROOT.glob('tools/*.py'))
           if '__pycache__' not in p.parts]
    for f in pys:
        try:
            compile(f.read_bytes(), str(f), 'exec')
        except (SyntaxError, ValueError) as e:
            errors.append(f'{f.relative_to(ROOT)}: compile failed: {str(e)[:120]}')
    if shutil.which('node'):
        for f in (p for d in skills for p in d.glob('**/*.js')):
            r = subprocess.run(['node', '--check', str(f)], capture_output=True, text=True)
            if r.returncode != 0:
                errors.append(f'{f.relative_to(ROOT)}: node --check failed: {r.stderr.strip()[:120]}')
    return errors


def main() -> int:
    try:
        marketplace = plugins.plugins()
    except plugins.PluginsError as e:
        print(f'ERROR {e}')
        return 1
    fm_errors, listing_errors = [], []
    scanned = ok_total = 0
    listings, sizes = [], {}
    for plugin in marketplace:
        listing_chars, plugin_skills = 0, plugin.skill_dirs()
        plugin_errors = []
        for d in plugin_skills:
            f = d / 'SKILL.md'
            rel = f.relative_to(ROOT)
            if not f.is_file():
                plugin_errors.append(f'{rel}: no SKILL.md in the skill directory')
                continue
            size = f.stat().st_size
            if size > MAX_SKILL_BYTES:
                plugin_errors.append(f'{rel}: {size} bytes, over the {MAX_SKILL_BYTES}-byte limit')
            m = re.match(r'^---\n(.*?)\n---\n', f.read_text(encoding='utf-8'), re.DOTALL)
            if not m:
                plugin_errors.append(f'{rel}: no frontmatter block')
                continue
            try:
                fm = yaml.safe_load(m.group(1))
            except yaml.YAMLError as e:
                plugin_errors.append(f'{rel}: YAML does not parse: {str(e)[:120]}')
                continue
            if not isinstance(fm, dict):
                plugin_errors.append(f'{rel}: frontmatter is not a mapping')
                continue
            if fm.get('name') != d.name:
                plugin_errors.append(f"{rel}: name={fm.get('name')!r} != directory {d.name!r}")
            description = str(fm.get('description') or '')
            listing_chars += len(f'- {plugin.name}:{d.name}: {description}\n')
            if not description.strip():
                plugin_errors.append(f'{rel}: empty description')
            elif len(description) > MAX_DESCRIPTION_CHARS:
                plugin_errors.append(f'{rel}: description is {len(description)} characters, over the '
                                     f'{MAX_DESCRIPTION_CHARS}-character limit')
        fm_errors += plugin_errors
        # Count the OK skills from the SKILL.md failures alone. A broken script is keyed on
        # its own path, so counting those here would report fewer good skills than there are.
        scanned += len(plugin_skills)
        ok_total += len(plugin_skills) - len({e.split(':')[0] for e in plugin_errors})
        if listing_chars > LISTING_BUDGET_CHARS:
            listing_errors.append(f'{plugin.name} skill listing: about {listing_chars} characters for '
                                  f'{len(plugin_skills)} skills, over the {LISTING_BUDGET_CHARS}-character '
                                  'listing budget')
        listings.append(f'{plugin.name} {listing_chars}/{LISTING_BUDGET_CHARS}')
        sizes[plugin.name] = listing_chars
    companions = companion_plugins(marketplace)
    pairs = [(sizes[a] + sizes[b], a, b) for a, b in itertools.combinations(sizes, 2)
             if a in companions or b in companions]
    if pairs:
        total, a, b = max(pairs)
        listings.append(f'largest pair {a}+{b} {total}/{LISTING_BUDGET_CHARS}')
        for total, a, b in sorted(pairs, reverse=True):
            if total > LISTING_BUDGET_CHARS:
                listing_errors.append(f'{a}+{b} installed together: about {total} characters of skill '
                                      f'listing, over the {LISTING_BUDGET_CHARS}-character budget they share')

    exe_errors = lint_executables()
    errors = fm_errors + listing_errors + exe_errors
    for e in errors:
        print('ERROR', e)
    print(f'{scanned} SKILL.md scanned in {len(marketplace)} plugins, {ok_total} OK, '
          f'{len(errors)} errors; listing {"; ".join(listings)} characters; '
          f'executables gate: {"FAILED" if exe_errors else "OK"}')
    return 1 if errors else 0


if __name__ == '__main__':
    sys.exit(main())
