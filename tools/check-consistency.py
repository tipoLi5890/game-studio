#!/usr/bin/env python3
"""Gate the things that can drift silently between a file and its duplicate.

Each check exists because the fact it guards is written down in two places, and
nothing else notices when only one of them is updated.

1. Each plugin's `.claude-plugin/plugin.json` and its entry in the marketplace
   (`.claude-plugin/marketplace.json`) are both sources of truth and both carry the
   plugin's description, author, homepage and licence. Editing one is the normal way
   to leave the other stale.
2. Every plugin's version appears in the top `## ` heading of CHANGELOG.md.
3. The plugins of this marketplace route to each other (a skill in one names a skill in
   a sibling), which is legal. A route to anything outside the marketplace has to be
   declared here, so that adding an external dependency is an edit someone made on purpose.
   Where a routing section writes "`skill` (`plugin` plugin)", the plugin is the one that
   carries the skill.
4. An assets plugin (KIND `assets`) is installed beside whichever engine plugin a project
   uses, or none, so its docs name an engine plugin's skills only where a reader expects a
   hand-off: (a) its SKILL.md names no engine-plugin skill outside its "## Hand-off to an
   engine" section; (b) in its reference/ files, the first mention of a skill of an engine
   plugin carries the "(`<plugin>` plugin)" tag of the plugin that owns it (right after the
   name, or after the `→ reference/x.md` pointer that follows it), or comes after a backticked
   `<plugin>` earlier in the file; later mentions stay bare. One direction only:
   an engine plugin names assets skills bare.

  python3 tools/check-consistency.py
"""
import json
import pathlib
import re
import sys

import plugins

ROOT = pathlib.Path(__file__).resolve().parent.parent

# External plugins and skills that live outside this marketplace, which a routing
# section may point at. Adding an entry is how you declare a new dependency —
# the gate exists so that it cannot happen by accident.
COMPANIONS: dict[str, str] = {}

# Sections whose job is to send the reader somewhere else. A plugin name in one
# of these is a routing target; the same name in body prose is a mention.
ROUTING_HEADING = re.compile(r'^## (Scope —|Related skills|Load what|Symptom →|Getting there|Hand-off to an engine)')

# Kebab-case, which is the shape a plugin or skill name takes. Deliberately does
# not match `com.unity.pipeline`, `eval_file` or `OnGUI`.
KEBAB = re.compile(r'`([a-z][a-z0-9]*(?:-[a-z0-9]+)+)`')

# A routing section names the plugin of a sibling plugin's skill once: "`skill` (`plugin` plugin)".
# The plugin it names must be the one that carries the skill.
OWNER_NOTE = re.compile(r'`([a-z][a-z0-9]*(?:-[a-z0-9]+)+)` \(`([a-z][a-z0-9-]*)` plugin\)')

INSTALL_DIRECTIVE = re.compile(r'(claude )?plugin (install|marketplace add)')


def skill_names() -> set:
    return plugins.skill_names()


def check_manifests_agree() -> list:
    """Each plugin's plugin.json and its marketplace entry describe one plugin."""
    errors = []
    for plugin in plugins.plugins():
        manifest = json.loads(plugin.manifest.read_text(encoding='utf-8'))
        entry = plugin.entry
        if manifest.get('name') != plugin.name:
            errors.append(f"{plugin.manifest.relative_to(ROOT)}: name is {manifest.get('name')!r}, "
                          f'the marketplace entry is {plugin.name!r}')
        for field in ('description', 'author', 'homepage', 'license'):
            a, b = manifest.get(field), entry.get(field)
            if a == b:
                continue
            if isinstance(a, str) and isinstance(b, str):
                # These run to thousands of characters and usually share a long prefix,
                # so say where they diverge rather than printing two identical-looking heads.
                i = next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))
                errors.append(f'{plugin.name} {field}: plugin.json and the marketplace entry diverge at '
                              f'character {i} (len {len(a)} vs {len(b)}): ...{a[i:i + 50]!r} vs ...{b[i:i + 50]!r}')
            else:
                errors.append(f'{plugin.name} {field}: plugin.json has {a!r}, the marketplace entry has {b!r}')
        if 'version' in entry:
            errors.append(f'{plugin.name}: the marketplace entry carries a version; plugin.json is the one source')
    return errors


def check_changelog_versions() -> list:
    """Every plugin's version is named in the top `## ` heading of CHANGELOG.md."""
    text = (ROOT / 'CHANGELOG.md').read_text(encoding='utf-8')
    top = next((line for line in text.splitlines() if line.startswith('## ')), None)
    if top is None:
        return ['CHANGELOG.md has no `## ` heading']
    errors = []
    for plugin in plugins.plugins():
        version = json.loads(plugin.manifest.read_text(encoding='utf-8')).get('version')
        if not version:
            errors.append(f'{plugin.manifest.relative_to(ROOT)}: no version')
        elif version not in re.findall(r'\d+(?:\.\d+)+', top):
            errors.append(f'{plugin.name} is at {version}, but the top CHANGELOG.md heading is {top!r}')
    return errors


def check_external_routing_is_declared() -> list:
    """Every plugin a routing section points at is either in this marketplace or declared above."""
    names = skill_names() | {p.name for p in plugins.plugins()}
    errors, seen = [], set()

    for f in sorted(p for d in plugins.skill_dirs() for p in d.rglob('*.md')):
        text = f.read_text(encoding='utf-8')
        rel = f.relative_to(ROOT)

        if m := INSTALL_DIRECTIVE.search(text):
            errors.append(f'{rel}: contains an install directive ({m.group(0)!r}) — '
                          'a skill must not tell the reader to go install something first')

        keep, region = False, []
        for line in text.splitlines() + ['## ']:      # sentinel closes the last section
            if line.startswith('## '):
                section = '\n'.join(region)
                for skill, named in OWNER_NOTE.findall(section):
                    if skill in plugins.skill_names() and plugins.plugin_of(skill).name != named:
                        errors.append(f'{rel}: routing section says `{skill}` is in the `{named}` plugin; '
                                      f'it is in the `{plugins.plugin_of(skill).name}` plugin')
                for tok in KEBAB.findall(section):
                    if tok in names:
                        continue
                    seen.add(tok)
                    if tok not in COMPANIONS:
                        errors.append(f'{rel}: routing section points at `{tok}`, which is neither a '
                                      'skill in this marketplace nor a declared companion — add it to '
                                      'COMPANIONS in tools/check-consistency.py, with the reason')
                keep, region = bool(ROUTING_HEADING.match(line)), []
            if keep:
                region.append(line)

    if stale := sorted(set(COMPANIONS) - seen):
        errors.append(f'COMPANIONS declares {stale}, which no routing section points at any more — '
                      'drop the entry')
    return errors


# A backticked name, hyphenated or not; only names of an engine plugin's skills count.
NAME = re.compile(r'`([a-z][a-z0-9]*(?:-[a-z0-9]+)*)`')
# The tag a first mention carries: "`skill` (`plugin` plugin)", or after the arrow pointer that
# follows the name, "`skill` → `reference/x.md` (`plugin` plugin)"; a line break may sit in a gap.
_REF = r'`reference/[a-z0-9-]+\.md`'
_POINTER = r'\s*(?:→|->)\s*' + _REF + r'(?:(?:\s*§[\w.-]+)?,\s*' + _REF + r')*(?:\s*§[\w.-]+)?'
TAG = re.compile(r'`([a-z][a-z0-9]*(?:-[a-z0-9]+)*)`(?:' + _POINTER + r')?\s*\(`([a-z][a-z0-9-]*)` plugin\)')
HANDOFF_HEADING = '## Hand-off to an engine'
FENCE = re.compile(r'\s*(`{3,}|~{3,})')


def engine_names_outside_handoff(text: str, engine_skills: dict) -> list:
    """(line no, skill, plugin) of each engine-plugin skill a SKILL.md names outside its
    "## Hand-off to an engine" section, which runs to the next `## ` heading outside a fence."""
    out, in_handoff, fence = [], False, None
    for no, line in enumerate(text.splitlines(), 1):
        m = FENCE.match(line)
        if m:
            mark = m.group(1)[0]
            fence = mark if fence is None else (None if fence == mark else fence)
        elif fence is None and line.startswith('## '):
            in_handoff = line.startswith(HANDOFF_HEADING)
        if not in_handoff:
            out += [(no, tok, engine_skills[tok]) for tok in dict.fromkeys(NAME.findall(line))
                    if tok in engine_skills]
    return out


def untagged_first_mentions(text: str, engine_skills: dict) -> list:
    """(line no, skill, plugin, tagged as) per engine plugin whose first skill mention in text is
    neither tagged with that plugin nor preceded by a backticked mention of the plugin's name.
    `tagged as` is the plugin a wrong tag names, or None when there is no tag."""
    firsts = {}
    for m in NAME.finditer(text):
        plugin = engine_skills.get(m.group(1))
        if plugin and plugin not in firsts:
            firsts[plugin] = m
    out = []
    for plugin, m in firsts.items():
        tag = TAG.match(text, m.start())
        if tag and tag.group(2) == plugin:
            continue
        if not tag and f'`{plugin}`' in text[:m.start()]:
            continue
        out.append((text.count('\n', 0, m.start()) + 1, m.group(1), plugin, tag.group(2) if tag else None))
    return out


def check_engine_names_in_assets_docs() -> list:
    """Check 4: an assets plugin names an engine plugin's skills in its hand-off, and tags them."""
    engine_skills = {d.name: p.name for p in plugins.plugins() if p.kind == 'engine' for d in p.skill_dirs()}
    errors = []
    for plugin in plugins.plugins():
        if plugin.kind != 'assets':
            continue
        for sk in plugin.skill_dirs():
            skill_md = sk / 'SKILL.md'
            if skill_md.is_file():
                rel = skill_md.relative_to(ROOT)
                for no, tok, owner in engine_names_outside_handoff(skill_md.read_text(encoding='utf-8'),
                                                                   engine_skills):
                    errors.append(f'{rel}:{no}: names `{tok}`, a skill of the `{owner}` plugin, outside '
                                  f'"{HANDOFF_HEADING}"; an assets SKILL.md names engine-plugin skills only '
                                  'in that section')
            ref = sk / 'reference'
            for f in sorted(ref.rglob('*.md')) if ref.is_dir() else []:
                rel = f.relative_to(ROOT)
                for no, tok, owner, named in untagged_first_mentions(f.read_text(encoding='utf-8'),
                                                                     engine_skills):
                    if named:
                        errors.append(f'{rel}:{no}: `{tok}` is tagged (`{named}` plugin); it is a skill of '
                                      f'the `{owner}` plugin')
                    else:
                        errors.append(f'{rel}:{no}: the first mention of a `{owner}` skill, `{tok}`, has no '
                                      f'plugin tag and no earlier `{owner}` in the file: write `{tok}` '
                                      f'(`{owner}` plugin)')
    return errors


# A skill is self-contained, so code that several skills need is pasted into
# each of them between these two markers. The canonical copy is
# tools/shared-blocks/<name>.py (or .sh for shell code), whose first line names every
# file that carries it: `<skill>/<path>`, or `tools/<path>` for a repository tool.
SHARED_BLOCKS = ROOT / 'tools' / 'shared-blocks'
SHARED_MARKER = re.compile(r'^\s*# (>>>|<<<) shared:([A-Za-z0-9_.-]+)(?:\s.*)?$')
TARGETS_LINE = re.compile(r'^# targets:(.*)$')


SHARED_EXTS = ('.py', '.sh')


def _target_name(path: pathlib.Path) -> str:
    """How a `# targets:` line names a file: `<skill>/<path>`, or `tools/<path>` outside the skills."""
    path = path.resolve()
    if path.is_relative_to(ROOT / 'tools'):
        return path.relative_to(ROOT).as_posix()
    return plugins.rel_to_skills(path)


def _trim_blank_ends(lines: list) -> list:
    start = next((i for i, line in enumerate(lines) if line.strip()), len(lines))
    end = next((i for i in range(len(lines), start, -1) if lines[i - 1].strip()), start)
    return lines[start:end]


def _shared_regions(path: pathlib.Path, errors: list) -> dict:
    """{name: [(first line number, body lines), ...]} for the marked regions in one file."""
    rel, regions, open_name, open_at, body = path.relative_to(ROOT), {}, None, 0, []
    for n, line in enumerate(path.read_text(encoding='utf-8').splitlines(), 1):
        m = SHARED_MARKER.match(line)
        if not m:
            if open_name:
                body.append(line)
            continue
        kind, name = m.groups()
        if kind == '>>>':
            if open_name:
                errors.append(f'{rel}:{n}: `# >>> shared:{name}` opens inside '
                              f'`shared:{open_name}`, which line {open_at} opened and never closed')
            open_name, open_at, body = name, n, []
        elif name != open_name:
            errors.append(f'{rel}:{n}: `# <<< shared:{name}` closes a region that was never opened')
        else:
            regions.setdefault(name, []).append((open_at, _trim_blank_ends(body)))
            open_name = None
    if open_name:
        errors.append(f'{rel}:{open_at}: `# >>> shared:{open_name}` is never closed')
    return regions


def check_shared_blocks() -> list:
    """Every pasted copy of a tools/shared-blocks/<name>.py or .sh equals the canonical file.

    The canonical body is everything after its `# targets:` line, without leading
    or trailing blank lines; a copy is what sits between `# >>> shared:<name>` and
    `# <<< shared:<name>`, trimmed the same way. A listed target that does not exist
    yet is skipped; one that exists without the region is an error, and so is a
    region in a file the canonical does not list, since nothing keeps it in step.
    """
    canon = sorted(p for ext in SHARED_EXTS for p in SHARED_BLOCKS.glob(f'*{ext}')) if SHARED_BLOCKS.is_dir() else []
    errors, blocks = [], {}
    for f in canon:
        rel, lines = f.relative_to(ROOT), f.read_text(encoding='utf-8').splitlines()
        m = TARGETS_LINE.match(lines[0]) if lines else None
        targets = [pathlib.PurePosixPath(t.strip()).as_posix()
                   for t in m.group(1).split(',') if t.strip()] if m else []
        if not targets:
            errors.append(f'{rel}: the first line must be `# targets: <path>, <path>` naming '
                          'the `<skill>/<path>` (or `tools/<path>`) files that carry a copy')
            continue
        body = _trim_blank_ends(lines[1:])
        if not body:
            errors.append(f'{rel}: nothing after the `# targets:` line')
            continue
        blocks[f.stem] = (rel, targets, body)

    files = {p for d in plugins.skill_dirs() for ext in SHARED_EXTS for p in d.rglob(f'*{ext}')
             if '__pycache__' not in p.parts}
    for rel, targets, _ in blocks.values():
        for t in targets:
            if t.startswith('tools/'):
                path = ROOT / t
            else:
                try:
                    path = plugins.skill_path(t)
                except plugins.PluginsError as e:
                    errors.append(f'{rel}: target {t!r}: {e}')
                    continue
            if path.is_file():
                files.add(path)
    found = {_target_name(p): _shared_regions(p, errors) for p in sorted(files)}

    for name, (rel, targets, body) in blocks.items():
        for t in targets:
            if t not in found:
                continue                       # not written yet: nothing to drift
            copies = found[t].get(name, [])
            if len(copies) != 1:
                errors.append(f'{t}: listed as a target of {rel}, but carries {len(copies)} '
                              f'`# >>> shared:{name}` regions, expected 1')
                continue
            at, copy = copies[0]
            if copy == body:
                continue
            i = next((i for i, (a, b) in enumerate(zip(copy, body)) if a != b), min(len(copy), len(body)))
            errors.append(f'{t}:{at}: the shared:{name} region differs from {rel} at block line '
                          f'{i + 1} (len {len(copy)} vs {len(body)}): '
                          f'{copy[i] if i < len(copy) else "<end>"!r} vs '
                          f'{body[i] if i < len(body) else "<end>"!r} — copy the canonical back in')
    for t, regions in found.items():
        for name in regions:
            if name not in blocks:
                errors.append(f'{t}: carries `# >>> shared:{name}`, but there is no '
                              f'tools/shared-blocks/{name}.py to check it against')
            elif t not in blocks[name][1]:
                errors.append(f'{t}: carries a copy of shared:{name}, but {blocks[name][0]} does '
                              'not list it under `# targets:` — add it there')
    return errors


def main() -> int:
    checks = (
        ('manifests agree', check_manifests_agree),
        ('plugin versions are in the changelog', check_changelog_versions),
        ('external routing is declared', check_external_routing_is_declared),
        ('assets docs name engine-plugin skills only in a tagged hand-off', check_engine_names_in_assets_docs),
        ('shared blocks match their canonical copy', check_shared_blocks),
    )
    total = 0
    for label, fn in checks:
        errors = fn()
        total += len(errors)
        for e in errors:
            print('ERROR', e)
        print(f'{label}: {"FAILED" if errors else "OK"}')
    print(f'{len(checks)} consistency checks, {total} errors')
    return 1 if total else 0


if __name__ == '__main__':
    sys.exit(plugins.guarded(main))
