#!/usr/bin/env python3
"""module_graph.py: check that an Unreal project's descriptors, module folders, rules files and includes
agree, and classify build errors by the module or macro they most likely lack. No engine is needed.

  module_graph.py check PROJECT
      PROJECT is a .uproject file or the folder holding one. Reads the .uproject, every .uplugin,
      <Module>.Build.cs and <Name>.Target.cs under it (Intermediate, Saved, Binaries and
      DerivedDataCache are skipped), and the quoted #include lines of each module's .h and .cpp files.
  module_graph.py classify LOG [--project PROJECT] [--max N]
      LOG is a saved build log, or - for standard input. Each error line becomes a CLASS line: the kind,
      the excerpt, and the likely fix (a module to list, a macro, a missing body). --project also maps
      classes and headers declared in the project's own modules.
  module_graph.py selftest               (or --selftest)

check rules (FAIL unless marked WARN or NOTE):
  descriptor       FileVersion present; each module entry has Name and Type; Type and LoadingPhase are
                   values of the engine's lists; unknown keys and the older Includelist/Excludelist
                   spellings are a WARN
  module-folder    each descriptor module has <Name>/<Name>.Build.cs under its owner (the project, or the
                   plugin that lists it); a Build.cs no descriptor lists is a WARN (it builds only as a
                   dependency of another module and never loads on its own)
  rules-class      a Build.cs declares `class <Module> : ModuleRules`; a Target.cs `class <Name>Target :
                   TargetRules` with a Type; every ExtraModuleNames entry is a module of the project
  editor-only      a runtime-type module lists an editor-type module or UnrealEd outside an editor guard
                   (an if on Target.bBuildEditor, bCompileAgainstEditor, bBuildWithEditorOnlyData or
                   TargetType.Editor); a Game, Client or Server target lists an editor-type module
  dependency       a dependency that is neither a project module nor in this script's engine table is a
                   NOTE; a project-plugin module whose plugin is not enabled is a WARN; an engine-plugin
                   module is a NOTE (the plugin must be enabled in the .uproject)
  include          a quoted #include whose module (this script's engine table, or another project module's
                   Public folder) is not in the including module's dependency lists; a Public header that
                   needs a module listed only as private is a WARN; including another module's Private
                   header fails
  cycle            a cycle among project modules; a WARN when every edge is in
                   CircularlyReferencedDependentModules (a legacy list, avoid it in new code)
  implement        each module has an implementation macro in a .cpp (unless bRequiresImplementModule is
                   false); IMPLEMENT_MODULE names its own module; a project with modules has a primary game
                   module (IMPLEMENT_PRIMARY_GAME_MODULE)

The last line is `module-graph: PASS|FAIL|UNVERIFIED <counts>` (classify: `module-graph classify: ...`).
Exit codes: check 0 no FAIL, 2 a FAIL; classify 0 no error line, 2 error lines found (each classified);
both 3 when nothing could be read (no .uproject, an unreadable or empty log); 1 usage error or a failed
selftest. The engine tables are a small subset: an unknown name is reported, never guessed.
Standard library only.
"""
import argparse
import json
import pathlib
import re
import shutil
import sys
import tempfile

TOOL = 'module-graph'
BACKSLASH = chr(92)
SKIP_DIRS = {'Intermediate', 'Saved', 'Binaries', 'DerivedDataCache'}

# Include path (as written after #include) -> module, from the API reference pages: the module is the
# path segment after API/Runtime, API/Editor or API/Plugins.
ENGINE_HEADERS = {
    'CoreTypes.h': 'Core', 'UObject/NameTypes.h': 'Core', 'Internationalization/Text.h': 'Core',
    'Modules/ModuleManager.h': 'Core', 'Logging/LogMacros.h': 'Core', 'HAL/IConsoleManager.h': 'Core',
    'Misc/AssertionMacros.h': 'Core',
    'UObject/Object.h': 'CoreUObject', 'UObject/UObjectGlobals.h': 'CoreUObject',
    'UObject/SoftObjectPtr.h': 'CoreUObject', 'UObject/SoftObjectPath.h': 'CoreUObject',
    'UObject/Class.h': 'CoreUObject', 'AssetRegistry/AssetData.h': 'CoreUObject',
    'AssetRegistry/IAssetRegistry.h': 'AssetRegistry',
    'GameFramework/Actor.h': 'Engine', 'GameFramework/Pawn.h': 'Engine', 'GameFramework/Character.h': 'Engine',
    'GameFramework/PlayerController.h': 'Engine', 'GameFramework/PlayerState.h': 'Engine',
    'GameFramework/GameModeBase.h': 'Engine', 'GameFramework/GameStateBase.h': 'Engine',
    'GameFramework/InputSettings.h': 'Engine', 'Engine/GameInstance.h': 'Engine', 'Engine/DataAsset.h': 'Engine',
    'Engine/StaticMesh.h': 'Engine', 'Engine/Engine.h': 'Engine', 'Engine/BlueprintGeneratedClass.h': 'Engine',
    'Components/ActorComponent.h': 'Engine', 'Subsystems/WorldSubsystem.h': 'Engine',
    'Animation/AnimInstance.h': 'Engine', 'Animation/AnimNotifies/AnimNotify.h': 'Engine',
    'Animation/AnimNotifies/AnimNotifyState.h': 'Engine', 'Commandlets/Commandlet.h': 'Engine',
    'Kismet/KismetSystemLibrary.h': 'Engine',
    'InputCoreTypes.h': 'InputCore',
    'InputAction.h': 'EnhancedInput', 'EnhancedInputComponent.h': 'EnhancedInput',
    'AbilitySystemComponent.h': 'GameplayAbilities', 'Abilities/GameplayAbility.h': 'GameplayAbilities',
    'AbilitySystemInterface.h': 'GameplayAbilities',
    'GameplayTagContainer.h': 'GameplayTags',
    'Commandlets/ResavePackagesCommandlet.h': 'UnrealEd',
}
ENGINE_TYPES = {
    'FName': 'Core', 'FText': 'Core', 'FString': 'Core', 'FDefaultModuleImpl': 'Core',
    'UObject': 'CoreUObject', 'FSoftObjectPath': 'CoreUObject', 'FSoftObjectPtr': 'CoreUObject', 'UEnum': 'CoreUObject',
    'FAssetData': 'CoreUObject', 'IAssetRegistry': 'AssetRegistry',
    'AActor': 'Engine', 'APawn': 'Engine', 'ACharacter': 'Engine', 'APlayerController': 'Engine',
    'APlayerState': 'Engine', 'AGameModeBase': 'Engine', 'AGameStateBase': 'Engine', 'UGameInstance': 'Engine',
    'UWorldSubsystem': 'Engine', 'UAnimInstance': 'Engine', 'UAnimNotify': 'Engine', 'UAnimNotifyState': 'Engine',
    'UCommandlet': 'Engine', 'UDataAsset': 'Engine', 'UStaticMesh': 'Engine', 'UActorComponent': 'Engine',
    'UInputSettings': 'Engine', 'UKismetSystemLibrary': 'Engine', 'UBlueprintGeneratedClass': 'Engine',
    'UEngine': 'Engine',
    'FKey': 'InputCore',
    'UInputAction': 'EnhancedInput', 'UEnhancedInputComponent': 'EnhancedInput',
    'UAbilitySystemComponent': 'GameplayAbilities', 'UGameplayAbility': 'GameplayAbilities',
    'IAbilitySystemInterface': 'GameplayAbilities',
    'FGameplayTag': 'GameplayTags',
    'UResavePackagesCommandlet': 'UnrealEd',
    'FProjectDescriptor': 'Projects', 'FModuleDescriptor': 'Projects', 'FPluginReferenceDescriptor': 'Projects',
}
ENGINE_PLUGIN_MODULES = {'EnhancedInput', 'GameplayAbilities'}
EDITOR_ENGINE_MODULES = {'UnrealEd'}
KNOWN_ENGINE_MODULES = set(ENGINE_HEADERS.values()) | set(ENGINE_TYPES.values())

HOST_TYPES = {'Runtime', 'RuntimeNoCommandlet', 'RuntimeAndProgram', 'CookedOnly', 'UncookedOnly', 'Developer',
              'DeveloperTool', 'Editor', 'EditorNoCommandlet', 'EditorAndProgram', 'Program', 'ServerOnly',
              'ClientOnly', 'ClientOnlyNoCommandlet'}
EDITOR_HOST_TYPES = {'Editor', 'EditorNoCommandlet', 'EditorAndProgram'}
RUNTIME_HOST_TYPES = {'Runtime', 'RuntimeNoCommandlet', 'RuntimeAndProgram', 'CookedOnly', 'ServerOnly',
                      'ClientOnly', 'ClientOnlyNoCommandlet'}
LOADING_PHASES = {'EarliestPossible', 'PostConfigInit', 'PostSplashScreen', 'PreEarlyLoadingScreen',
                  'PreLoadingScreen', 'PreDefault', 'Default', 'PostDefault', 'PostEngineInit', 'None'}
MODULE_KEYS = {'Name', 'Type', 'LoadingPhase', 'AdditionalDependencies', 'PlatformAllowList', 'PlatformDenyList',
               'TargetAllowList', 'TargetDenyList', 'TargetConfigurationAllowList', 'TargetConfigurationDenyList',
               'ProgramAllowList', 'ProgramDenyList', 'GameTargetAllowList', 'GameTargetDenyList',
               'PlatformArchitectureAllowList', 'PlatformArchitectureDenyList', 'bHasExplicitPlatforms'}
OLD_MODULE_KEYS = {'IncludelistPlatforms', 'ExcludelistPlatforms', 'IncludelistTargets', 'ExcludelistTargets',
                   'IncludelistTargetConfigurations', 'ExcludelistTargetConfigurations', 'IncludelistPrograms',
                   'ExcludelistPrograms'}
TARGET_TYPES = {'Game', 'Client', 'Server', 'Editor', 'Program'}

DEP_LISTS = ('PublicDependencyModuleNames', 'PrivateDependencyModuleNames', 'PublicIncludePathModuleNames',
             'PrivateIncludePathModuleNames', 'DynamicallyLoadedModuleNames', 'CircularlyReferencedDependentModules')
DEP_CALL = re.compile(r'\b(' + '|'.join(DEP_LISTS) + r')\s*\.\s*(AddRange|Add)\s*\(')
EXTRA_CALL = re.compile(r'\bExtraModuleNames\s*\.\s*(AddRange|Add)\s*\(')
EDITOR_GUARD = re.compile(r'\bTarget\s*\.\s*(bBuildEditor|bCompileAgainstEditor|bBuildWithEditorOnlyData)\b'
                          r'|\bTargetType\s*\.\s*Editor\b')
STRING = re.compile(r'"((?:[^"\\]|\\.)*)"')
INCLUDE = re.compile(r'^[ \t]*#[ \t]*include[ \t]*"([^"]+)"', re.M)
IMPLEMENT = re.compile(r'\b(IMPLEMENT_MODULE|IMPLEMENT_GAME_MODULE|IMPLEMENT_PRIMARY_GAME_MODULE)\s*\(([^)]*)\)')
CLASS_DECL = re.compile(r'\b(?:class|struct)\s+(?:(\w+_API)\s+)?([AUFIE][A-Z]\w*)\s*(?:final\s*)?[:{]')


class Harness(Exception):
    pass


def strip_comments(text):
    out, i, n = [], 0, len(text)
    while i < n:
        c = text[i]
        if c == '/' and i + 1 < n and text[i + 1] == '/':
            j = text.find('\n', i)
            j = n if j < 0 else j
            out.append(' ' * (j - i))
            i = j
        elif c == '/' and i + 1 < n and text[i + 1] == '*':
            j = text.find('*/', i + 2)
            j = n if j < 0 else j + 2
            out.append(''.join('\n' if ch == '\n' else ' ' for ch in text[i:j]))
            i = j
        elif c == '"':
            j = i + 1
            while j < n and text[j] != '"' and text[j] != '\n':
                j += 2 if text[j] == BACKSLASH else 1
            out.append(text[i:j + 1])
            i = j + 1
        else:
            out.append(c)
            i += 1
    return ''.join(out)


def paren_span(text, open_at):
    depth = 0
    for j in range(open_at, len(text)):
        if text[j] == '(':
            depth += 1
        elif text[j] == ')':
            depth -= 1
            if depth == 0:
                return j
    return len(text) - 1


def line_of(text, offset):
    return text.count('\n', 0, offset) + 1


def editor_guarded(text, offset):
    """True when offset sits inside an if block (or after an unbraced if) whose condition is an editor guard."""
    stack, last_break = [], 0
    for i in range(offset):
        c = text[i]
        if c == '{':
            stack.append(text[last_break:i])
            last_break = i + 1
        elif c == '}':
            if stack:
                stack.pop()
            last_break = i + 1
        elif c == ';':
            last_break = i + 1
    for head in stack + [text[last_break:offset]]:
        if re.match(r'\s*if\s*\(', head) and EDITOR_GUARD.search(head):
            return True
    return False


class Module:
    def __init__(self, name, build_cs, owner):
        self.name, self.build_cs, self.dir, self.owner = name, build_cs, build_cs.parent, owner
        self.deps = {k: [] for k in DEP_LISTS}
        self.guarded = set()
        self.class_name = None
        self.requires_implement = True
        self.host_type = None
        self.in_descriptor = False

    def all_link_deps(self):
        return set(self.deps['PublicDependencyModuleNames']) | set(self.deps['PrivateDependencyModuleNames'])

    def declared(self):
        return (self.all_link_deps() | set(self.deps['PublicIncludePathModuleNames'])
                | set(self.deps['PrivateIncludePathModuleNames']))


def parse_build_cs(module, text):
    clean = strip_comments(text)
    m = re.search(r'\bclass\s+(\w+)\s*:\s*ModuleRules\b', clean)
    module.class_name = m.group(1) if m else None
    for call in DEP_CALL.finditer(clean):
        end = paren_span(clean, call.end() - 1)
        names = STRING.findall(clean[call.end():end])
        module.deps[call.group(1)].extend(names)
        if editor_guarded(clean, call.start()):
            module.guarded.update(names)
    if re.search(r'\bbRequiresImplementModule\s*=\s*false\b', clean):
        module.requires_implement = False


def parse_target_cs(text):
    clean = strip_comments(text)
    m = re.search(r'\bclass\s+(\w+)\s*:\s*TargetRules\b', clean)
    t = re.search(r'\bType\s*=\s*TargetType\s*\.\s*(\w+)', clean)
    extra = []
    for call in EXTRA_CALL.finditer(clean):
        end = paren_span(clean, call.end() - 1)
        extra.extend(STRING.findall(clean[call.end():end]))
    return (m.group(1) if m else None), (t.group(1) if t else None), extra


def walk(root, pattern):
    out = []
    for p in sorted(root.rglob(pattern)):
        rel = p.relative_to(root).parts
        if any(part in SKIP_DIRS or part.startswith('.') for part in rel[:-1]):
            continue
        out.append(p)
    return out


def read_json(path):
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError) as e:
        raise Harness(f'{path}: {e}') from None


def find_uproject(arg):
    p = pathlib.Path(arg)
    if p.is_file() and p.suffix == '.uproject':
        return p
    if p.is_dir():
        found = sorted(p.glob('*.uproject'))
        if len(found) == 1:
            return found[0]
        if len(found) > 1:
            raise Harness(f'{p}: {len(found)} .uproject files; pass one')
    raise Harness(f'{arg}: no .uproject file')


class Project:
    def __init__(self, uproject):
        self.uproject = uproject
        self.root = uproject.parent
        self.findings = []
        self.descriptor = read_json(uproject)
        self.plugins = {}
        for up in walk(self.root, '*.uplugin'):
            self.plugins[up.stem] = (up, read_json(up))
        self.modules = {}
        for bcs in walk(self.root, '*.Build.cs'):
            name = bcs.name[:-len('.Build.cs')]
            owner = self.owner_of(bcs)
            if name in self.modules:
                self.add('FAIL', bcs, 1, 'module-folder', f'module {name} has a second Build.cs (first: {self.modules[name].build_cs})')
                continue
            mod = Module(name, bcs, owner)
            try:
                parse_build_cs(mod, bcs.read_text(encoding='utf-8', errors='replace'))
            except OSError as e:
                raise Harness(f'{bcs}: {e}') from None
            self.modules[name] = mod
        self.targets = []
        for tcs in walk(self.root, '*.Target.cs'):
            try:
                self.targets.append((tcs, parse_target_cs(tcs.read_text(encoding='utf-8', errors='replace'))))
            except OSError as e:
                raise Harness(f'{tcs}: {e}') from None

    def owner_of(self, path):
        for name, (up, _) in self.plugins.items():
            try:
                path.relative_to(up.parent)
                return name
            except ValueError:
                continue
        return None

    def add(self, level, path, line, rule, message):
        self.findings.append((level, path, line, rule, message))


def check_descriptor(proj, path, data, owner):
    if 'FileVersion' not in data:
        proj.add('FAIL' if owner else 'WARN', path, 1, 'descriptor', 'no FileVersion')
    entries = data.get('Modules', [])
    if not isinstance(entries, list):
        proj.add('FAIL', path, 1, 'descriptor', '"Modules" is not a list')
        return
    for entry in entries:
        if not isinstance(entry, dict):
            proj.add('FAIL', path, 1, 'descriptor', 'a "Modules" entry is not an object')
            continue
        name, typ = entry.get('Name'), entry.get('Type')
        if not name or not typ:
            proj.add('FAIL', path, 1, 'descriptor', f'module entry {entry!r} needs both Name and Type')
            continue
        if typ not in HOST_TYPES:
            proj.add('FAIL', path, 1, 'descriptor', f'module {name}: Type "{typ}" is not a module type the engine lists')
        phase = entry.get('LoadingPhase')
        if phase is not None and phase not in LOADING_PHASES:
            proj.add('FAIL', path, 1, 'descriptor', f'module {name}: LoadingPhase "{phase}" is not a loading phase the engine lists')
        for key in entry:
            if key in OLD_MODULE_KEYS:
                proj.add('WARN', path, 1, 'descriptor', f'module {name}: "{key}" is the older spelling; the API reference names the AllowList/DenyList keys')
            elif key not in MODULE_KEYS and 'b' + key not in MODULE_KEYS:
                proj.add('WARN', path, 1, 'descriptor', f'module {name}: key "{key}" is not a module descriptor key this script knows')
        mod = proj.modules.get(name)
        where = f'plugin {owner}' if owner else 'the project'
        if mod is None:
            proj.add('FAIL', path, 1, 'module-folder', f'module {name} is listed by {where} but no {name}/{name}.Build.cs exists')
            continue
        if mod.owner != owner:
            other = f'plugin {mod.owner}' if mod.owner else 'the project'
            proj.add('FAIL', path, 1, 'module-folder', f'module {name} is listed by {where} but its Build.cs is under {other}')
        if mod.dir.name != name:
            proj.add('FAIL', mod.build_cs, 1, 'module-folder', f'{mod.build_cs.name} sits in folder "{mod.dir.name}"; the folder carries the module name')
        mod.in_descriptor = True
        mod.host_type = typ


def plugin_enabled(proj, plugin):
    for ref in proj.descriptor.get('Plugins', []) or []:
        if isinstance(ref, dict) and ref.get('Name') == plugin:
            return bool(ref.get('Enabled'))
    _, data = proj.plugins[plugin]
    return bool(data.get('EnabledByDefault'))


def check_modules(proj):
    for mod in proj.modules.values():
        if mod.class_name is None:
            proj.add('FAIL', mod.build_cs, 1, 'rules-class', 'no class deriving from ModuleRules')
        elif mod.class_name != mod.name:
            proj.add('FAIL', mod.build_cs, 1, 'rules-class', f'class {mod.class_name}; the rules class carries the module name {mod.name}')
        if not mod.in_descriptor:
            proj.add('WARN', mod.build_cs, 1, 'module-folder',
                     f'module {mod.name} is in no descriptor: it builds only as a dependency of another module and never loads on its own')
        for list_name in ('PublicDependencyModuleNames', 'PrivateDependencyModuleNames',
                          'PublicIncludePathModuleNames', 'PrivateIncludePathModuleNames', 'DynamicallyLoadedModuleNames'):
            for dep in mod.deps[list_name]:
                target = proj.modules.get(dep)
                if target is not None:
                    if target.owner and target.owner != mod.owner and not plugin_enabled(proj, target.owner):
                        proj.add('WARN', mod.build_cs, 1, 'dependency',
                                 f'{mod.name} lists {dep} from plugin {target.owner}, which the .uproject does not enable')
                    editor_dep = target.host_type in EDITOR_HOST_TYPES
                elif dep in KNOWN_ENGINE_MODULES:
                    editor_dep = dep in EDITOR_ENGINE_MODULES
                    if dep in ENGINE_PLUGIN_MODULES and list_name != 'DynamicallyLoadedModuleNames':
                        proj.add('NOTE', mod.build_cs, 1, 'dependency',
                                 f'{dep} comes from an engine plugin: that plugin must be enabled in the .uproject Plugins list')
                else:
                    proj.add('NOTE', mod.build_cs, 1, 'dependency',
                             f'{dep} is not a project module and not in this script\'s engine table; check its spelling on the API reference')
                    continue
                if editor_dep and mod.host_type in RUNTIME_HOST_TYPES and dep not in mod.guarded \
                        and list_name != 'DynamicallyLoadedModuleNames':
                    proj.add('FAIL', mod.build_cs, 1, 'editor-only',
                             f'runtime module {mod.name} lists editor module {dep} outside an editor guard: a Game target cannot build it')


def check_targets(proj):
    for tcs, (cls, typ, extra) in proj.targets:
        name = tcs.name[:-len('.Target.cs')]
        if cls is None:
            proj.add('FAIL', tcs, 1, 'rules-class', 'no class deriving from TargetRules')
        elif cls != name + 'Target':
            proj.add('FAIL', tcs, 1, 'rules-class', f'class {cls}; a target file {tcs.name} declares {name}Target')
        if typ is None:
            proj.add('FAIL', tcs, 1, 'rules-class', 'no Type = TargetType.<...> line')
        elif typ not in TARGET_TYPES:
            proj.add('FAIL', tcs, 1, 'rules-class', f'TargetType.{typ} is not a target type')
        for m in extra:
            mod = proj.modules.get(m)
            if mod is None:
                proj.add('FAIL', tcs, 1, 'rules-class', f'ExtraModuleNames lists {m}, which has no Build.cs in the project')
            elif typ in ('Game', 'Client', 'Server') and mod.host_type in EDITOR_HOST_TYPES:
                proj.add('FAIL', tcs, 1, 'editor-only', f'{typ} target lists editor module {m}')


def header_index(proj, folder):
    """{include path or bare name: [module]} for every header under each module's folder."""
    index = {}
    for mod in proj.modules.values():
        base = mod.dir / folder
        if not base.is_dir():
            continue
        for h in base.rglob('*.h'):
            for key in {h.relative_to(base).as_posix(), h.name}:
                index.setdefault(key, set()).add(mod.name)
    return index


def check_includes(proj):
    public, private = header_index(proj, 'Public'), header_index(proj, 'Private')
    resolved = 0
    for mod in proj.modules.values():
        own = set()
        for h in mod.dir.rglob('*.h'):
            own.add(h.name)
            for folder in ('Public', 'Private'):
                base = mod.dir / folder
                try:
                    own.add(h.relative_to(base).as_posix())
                except ValueError:
                    pass
        declared = mod.declared()
        private_only = set(mod.deps['PrivateDependencyModuleNames']) | set(mod.deps['PrivateIncludePathModuleNames'])
        public_listed = set(mod.deps['PublicDependencyModuleNames']) | set(mod.deps['PublicIncludePathModuleNames'])
        for src in sorted(list(mod.dir.rglob('*.h')) + list(mod.dir.rglob('*.cpp'))):
            try:
                text = strip_comments(src.read_text(encoding='utf-8', errors='replace'))
            except OSError as e:
                raise Harness(f'{src}: {e}') from None
            in_public = 'Public' in src.relative_to(mod.dir).parts
            for m in INCLUDE.finditer(text):
                inc = m.group(1)
                if inc.endswith('.generated.h') or inc in own:
                    continue
                owner = ENGINE_HEADERS.get(inc)
                if owner is None:
                    hits = public.get(inc, set()) - {mod.name}
                    if len(hits) == 1:
                        owner = next(iter(hits))
                    elif not hits and private.get(inc, set()) - {mod.name}:
                        other = sorted(private[inc] - {mod.name})[0]
                        proj.add('FAIL', src, line_of(text, m.start()), 'include',
                                 f'includes "{inc}", a Private header of {other}: Private headers stay inside their module')
                        continue
                if owner is None or owner == mod.name:
                    continue
                resolved += 1
                if owner not in declared:
                    proj.add('FAIL', src, line_of(text, m.start()), 'include',
                             f'includes "{inc}" from module {owner}, which {mod.name}.Build.cs does not list')
                elif in_public and owner in private_only and owner not in public_listed:
                    proj.add('WARN', src, line_of(text, m.start()), 'include',
                             f'a Public header includes "{inc}" from {owner}, listed only as private: modules that include this header need it public')
    return resolved


def check_cycles(proj):
    graph = {n: sorted(d for d in m.all_link_deps() if d in proj.modules) for n, m in proj.modules.items()}
    index, low, on_stack, stack, sccs, counter = {}, {}, set(), [], [], [0]

    def strong(v):
        index[v] = low[v] = counter[0]
        counter[0] += 1
        stack.append(v)
        on_stack.add(v)
        for w in graph[v]:
            if w not in index:
                strong(w)
                low[v] = min(low[v], low[w])
            elif w in on_stack:
                low[v] = min(low[v], index[w])
        if low[v] == index[v]:
            comp = []
            while True:
                w = stack.pop()
                on_stack.discard(w)
                comp.append(w)
                if w == v:
                    break
            sccs.append(sorted(comp))

    for v in sorted(graph):
        if v not in index:
            strong(v)
    for comp in sccs:
        if len(comp) == 1 and comp[0] not in graph[comp[0]]:
            continue
        edges = [(a, b) for a in comp for b in graph[a] if b in comp]
        covered = all(b in proj.modules[a].deps['CircularlyReferencedDependentModules']
                      or a in proj.modules[b].deps['CircularlyReferencedDependentModules'] for a, b in edges)
        first = proj.modules[comp[0]].build_cs
        text = ' <-> '.join(comp)
        if covered:
            proj.add('WARN', first, 1, 'cycle', f'{text}: a cycle kept by CircularlyReferencedDependentModules (legacy; break it)')
        else:
            proj.add('FAIL', first, 1, 'cycle', f'{text}: modules depend on each other; move the shared types into one module')
    return sum(len(v) for v in graph.values())


def check_implement(proj):
    primary = []
    for mod in proj.modules.values():
        found = []
        for cpp in mod.dir.rglob('*.cpp'):
            try:
                text = strip_comments(cpp.read_text(encoding='utf-8', errors='replace'))
            except OSError as e:
                raise Harness(f'{cpp}: {e}') from None
            for m in IMPLEMENT.finditer(text):
                found.append((cpp, text, m))
        if not found and mod.requires_implement:
            proj.add('FAIL', mod.build_cs, 1, 'implement', f'module {mod.name} has no IMPLEMENT_MODULE (or game module macro) in any .cpp')
        for cpp, text, m in found:
            if m.group(1) == 'IMPLEMENT_PRIMARY_GAME_MODULE':
                primary.append(mod.name)
            if m.group(1) == 'IMPLEMENT_MODULE':
                args = [a.strip() for a in m.group(2).split(',')]
                if len(args) == 2 and args[1] != mod.name:
                    proj.add('FAIL', cpp, line_of(text, m.start()), 'implement',
                             f'IMPLEMENT_MODULE names {args[1]}; this file is in module {mod.name}')
    project_modules = [e.get('Name') for e in proj.descriptor.get('Modules', []) or [] if isinstance(e, dict)]
    if project_modules and not any(n in project_modules for n in primary):
        proj.add('FAIL', proj.uproject, 1, 'implement', 'no project module uses IMPLEMENT_PRIMARY_GAME_MODULE: keep the line the engine generated in the game module')


def run_check(project_arg, stream):
    try:
        uproject = find_uproject(project_arg)
        proj = Project(uproject)
        check_descriptor(proj, uproject, proj.descriptor, None)
        for name, (up, data) in proj.plugins.items():
            check_descriptor(proj, up, data, name)
        check_modules(proj)
        check_targets(proj)
        resolved = check_includes(proj)
        edges = check_cycles(proj)
        check_implement(proj)
    except Harness as e:
        print(f'{TOOL}: UNVERIFIED {e}', file=stream)
        return 3
    order = {'FAIL': 0, 'WARN': 1, 'NOTE': 2}
    for level, path, line, rule, message in sorted(proj.findings, key=lambda f: (order[f[0]], str(f[1]), f[2])):
        print(f'{level} {path}:{line}: {rule}: {message}', file=stream)
    fails = sum(1 for f in proj.findings if f[0] == 'FAIL')
    warns = sum(1 for f in proj.findings if f[0] == 'WARN')
    listed = sum(1 for m in proj.modules.values() if m.in_descriptor)
    print(f'{TOOL}: {"FAIL" if fails else "PASS"} {len(proj.modules)} modules ({listed} in descriptors), '
          f'{len(proj.plugins)} plugins, {len(proj.targets)} targets, {edges} project dependency edges, '
          f'{resolved} includes resolved to another module, {fails} failures, {warns} warnings', file=stream)
    return 2 if fails else 0


# ---------- classify ----------

INCLUDE_MISSING = (re.compile(r"Cannot open include file:\s*'([^']+)'"),
                   re.compile(r"'([^']+)' file not found"),
                   re.compile(r'fatal error:\s*([^\s:]+):\s*No such file or directory'))
UNRESOLVED = re.compile(r'unresolved external symbol|undefined symbol|Undefined symbols for architecture|undefined reference to')
SYMBOL_FORMS = (re.compile(r'unresolved external symbol\s+"([^"]+)"'),
                re.compile(r'undefined symbol:\s*(.+)$'),
                re.compile(r"undefined reference to [`']([^'`]+)'"),
                re.compile(r'^\s*"(.+)", referenced from'))
DECORATED = re.compile(r'\?(\w+)@(\w+)@@')
QUALIFIED = re.compile(r'([A-Za-z_]\w*)\s*::\s*(~?[A-Za-z_]\w*)\s*\(')
RULES_ERROR = re.compile(r'\berror CS\d{4}\b')
REFLECTION_WORDS = re.compile(r'\b(UCLASS|USTRUCT|UENUM|UPROPERTY|UFUNCTION|GENERATED_BODY)\b|\.generated\.h')
ERROR_WORD = re.compile(r'\berror\b', re.I)
SUMMARY = re.compile(r'\b\d+\s+error\(s\)|\b0 errors?\b', re.I)


def project_types(project_arg):
    """{class: (module, api macro or None)} and {header name: (module, 'Public'|'Private')} from a project."""
    types, headers = {}, {}
    proj = Project(find_uproject(project_arg))
    for mod in proj.modules.values():
        for h in mod.dir.rglob('*.h'):
            part = 'Public' if 'Public' in h.relative_to(mod.dir).parts else 'Private'
            headers.setdefault(h.name, (mod.name, part))
            try:
                text = strip_comments(h.read_text(encoding='utf-8', errors='replace'))
            except OSError as e:
                raise Harness(f'{h}: {e}') from None
            for m in CLASS_DECL.finditer(text):
                types.setdefault(m.group(2), (mod.name, m.group(1)))
    return types, headers


def module_fix(module):
    extra = ' (an engine plugin: enable it in the .uproject too)' if module in ENGINE_PLUGIN_MODULES else ''
    return f'list "{module}" in the Build.cs of the module that failed (PublicDependencyModuleNames when a Public header needs it){extra}'


def classify_symbol(symbol, ptypes):
    cls = fn = None
    m = QUALIFIED.search(symbol)
    if m:
        cls, fn = m.group(1), m.group(2)
    else:
        d = DECORATED.search(symbol)
        if d:
            fn, cls = d.group(1), d.group(2)
        else:
            v = re.search(r'\b(?:vtable|typeinfo) for\s+(\w+)', symbol)
            if v:
                cls = v.group(1)
    if fn and fn.endswith('_Implementation'):
        return 'missing-body', f'define {cls}::{fn} in the .cpp: the generated code calls it for a BlueprintNativeEvent, Server or Client function'
    if fn and fn.endswith('_Validate'):
        return 'missing-body', f'define {cls}::{fn} returning bool: WithValidation needs it'
    if fn == 'GetLifetimeReplicatedProps':
        return 'missing-body', f'define {cls}::GetLifetimeReplicatedProps in the .cpp'
    if cls in ENGINE_TYPES:
        module = ENGINE_TYPES[cls]
        return 'missing-module', f'{cls} is in module {module}: {module_fix(module)}'
    if cls in ptypes:
        module, api = ptypes[cls]
        if api is None:
            return 'missing-export', f'{cls} (module {module}) has no {module.upper()}_API: export it, and list "{module}" in the module that uses it'
        return 'missing-module', f'{cls} is in project module {module}: list "{module}" in the module that uses it; in {module} itself, define {cls}::{fn or "?"}'
    if cls:
        return 'unknown-symbol', (f'{cls} is not in this script\'s tables: if it is in another module, list that module and check the class carries its '
                                  f'API macro; if it is yours, define {cls}::{fn or "?"} in a .cpp of a module the target builds')
    return 'unknown-symbol', 'no class could be read from the symbol; read the full linker message in the log'


def classify_include(header, pheaders):
    name = pathlib.PurePosixPath(header).name
    if name.endswith('.generated.h'):
        return 'generated-include', (f'the header tool wrote no {name}: the header declares no reflected type, the include does not match the '
                                     f'header\'s file name, or the header-tool step failed earlier (fix the first error); lint the header with reflection_lint.py')
    if header in ENGINE_HEADERS:
        module = ENGINE_HEADERS[header]
        return 'missing-module', f'"{header}" is in module {module}: {module_fix(module)}'
    if name in pheaders:
        module, part = pheaders[name]
        if part == 'Private':
            return 'private-header', f'{name} is a Private header of {module}: move it to {module}/Public or stop including it from another module'
        return 'missing-module', f'{name} is a Public header of project module {module}: list "{module}" in the module that includes it'
    return 'unknown-header', ('not in this script\'s table: find the header\'s module on its API reference page (the path segment after '
                              'API/Runtime, API/Editor or API/Plugins), then list that module')


def classify_lines(lines, ptypes, pheaders):
    out, seen, i = [], set(), 0
    while i < len(lines):
        line = lines[i]
        i += 1
        if 'Undefined symbols for architecture' in line:
            while i < len(lines) and lines[i].startswith((' ', '\t')):
                sm = SYMBOL_FORMS[3].match(lines[i])
                if sm and sm.group(1) not in seen:
                    seen.add(sm.group(1))
                    kind, fix = classify_symbol(sm.group(1), ptypes)
                    out.append((i + 1, kind, sm.group(1), fix))
                i += 1
            continue
        if not ERROR_WORD.search(line) or SUMMARY.search(line):
            continue
        key = line.strip()
        if key in seen:
            continue
        seen.add(key)
        excerpt = key if len(key) <= 160 else key[:157] + '...'
        inc = next((m.group(1) for rx in INCLUDE_MISSING for m in [rx.search(line)] if m), None)
        if inc:
            kind, fix = classify_include(inc, pheaders)
        elif UNRESOLVED.search(line):
            symbol = next((m.group(1) for rx in SYMBOL_FORMS[:3] for m in [rx.search(line)] if m), line)
            kind, fix = classify_symbol(symbol, ptypes)
        elif RULES_ERROR.search(line):
            kind, fix = 'rules-file', 'a rules file does not compile: fix the C# in the named .Build.cs or .Target.cs first; nothing builds until it does'
        elif REFLECTION_WORDS.search(line):
            kind, fix = 'header-tool', 'a reflection error: lint the header the line names with reflection_lint.py and fix the first one'
        else:
            kind, fix = 'other', 'not classified here: read it in the log, the first error first'
        out.append((i, kind, excerpt, fix))
    return out


def run_classify(log_arg, project_arg, max_lines, stream):
    try:
        if log_arg == '-':
            text = sys.stdin.read()
        else:
            text = pathlib.Path(log_arg).read_text(encoding='utf-8', errors='replace')
        ptypes, pheaders = project_types(project_arg) if project_arg else ({}, {})
    except (OSError, Harness) as e:
        print(f'{TOOL} classify: UNVERIFIED {e}', file=stream)
        return 3
    lines = text.splitlines()
    if not lines:
        print(f'{TOOL} classify: UNVERIFIED the log is empty', file=stream)
        return 3
    found = classify_lines(lines, ptypes, pheaders)
    for n, kind, excerpt, fix in found[:max_lines]:
        print(f'CLASS {kind} line {n}: {excerpt} -> {fix}', file=stream)
    if len(found) > max_lines:
        print(f'... {len(found) - max_lines} more error lines (raise --max)', file=stream)
    if not found:
        print(f'{TOOL} classify: PASS 0 error lines in {len(lines)} lines', file=stream)
        return 0
    mapped = sum(1 for f in found if f[1] not in ('unknown-symbol', 'unknown-header', 'other'))
    print(f'{TOOL} classify: FAIL {len(found)} error lines, {mapped} mapped to a module, macro or body, '
          f'{len(found) - mapped} not mapped', file=stream)
    return 2


# ---------- selftest ----------

def fixture(root, overrides=None):
    files = {
        'CourierRun.uproject': json.dumps({
            'FileVersion': 3, 'EngineAssociation': '{{ENGINE_ASSOCIATION}}',
            'Modules': [{'Name': 'CourierRun', 'Type': 'Runtime', 'LoadingPhase': 'Default'},
                        {'Name': 'CourierRunEditor', 'Type': 'Editor', 'LoadingPhase': 'Default'}],
            'Plugins': [{'Name': 'ParcelTools', 'Enabled': True}]}, indent=1),
        'Source/CourierRun.Target.cs': 'using UnrealBuildTool;\npublic class CourierRunTarget : TargetRules\n{\n'
                                       '\tpublic CourierRunTarget(TargetInfo Target) : base(Target)\n\t{\n'
                                       '\t\tType = TargetType.Game;\n\t\tExtraModuleNames.Add("CourierRun");\n\t}\n}\n',
        'Source/CourierRunEditor.Target.cs': 'using UnrealBuildTool;\npublic class CourierRunEditorTarget : TargetRules\n{\n'
                                             '\tpublic CourierRunEditorTarget(TargetInfo Target) : base(Target)\n\t{\n'
                                             '\t\tType = TargetType.Editor;\n'
                                             '\t\tExtraModuleNames.AddRange(new string[] { "CourierRun", "CourierRunEditor" });\n\t}\n}\n',
        'Source/CourierRun/CourierRun.Build.cs': 'using UnrealBuildTool;\npublic class CourierRun : ModuleRules\n{\n'
                                                 '\tpublic CourierRun(ReadOnlyTargetRules Target) : base(Target)\n\t{\n'
                                                 '\t\tPublicDependencyModuleNames.AddRange(new string[] { "Core", "CoreUObject", "Engine" });\n'
                                                 '\t\tPrivateDependencyModuleNames.Add("ParcelTools");\n'
                                                 '\t\tif (Target.bBuildEditor)\n\t\t{\n'
                                                 '\t\t\tPrivateDependencyModuleNames.Add("UnrealEd");\n\t\t}\n\t}\n}\n',
        'Source/CourierRun/Public/Sentry.h': '#pragma once\n#include "CoreTypes.h"\n#include "GameFramework/Actor.h"\n'
                                             '#include "Sentry.generated.h"\n\nUCLASS()\nclass COURIERRUN_API ASentry : public AActor\n'
                                             '{\n\tGENERATED_BODY()\n};\n',
        'Source/CourierRun/Public/ParcelData.h': '#pragma once\n#include "Engine/DataAsset.h"\n#include "ParcelData.generated.h"\n\n'
                                                 'UCLASS()\nclass UParcelData : public UDataAsset\n{\n\tGENERATED_BODY()\n};\n',
        'Source/CourierRun/Private/Sentry.cpp': '#include "Sentry.h"\n#include "ParcelToolsLibrary.h"\n',
        'Source/CourierRun/Private/CourierRun.cpp': '#include "Modules/ModuleManager.h"\n\n'
                                                    'IMPLEMENT_PRIMARY_GAME_MODULE(/* the line the engine generated */);\n',
        'Source/CourierRunEditor/CourierRunEditor.Build.cs': 'using UnrealBuildTool;\npublic class CourierRunEditor : ModuleRules\n{\n'
                                                             '\tpublic CourierRunEditor(ReadOnlyTargetRules Target) : base(Target)\n\t{\n'
                                                             '\t\tPrivateDependencyModuleNames.AddRange(new string[] { "Core", "CoreUObject", '
                                                             '"Engine", "UnrealEd", "CourierRun" });\n\t}\n}\n',
        'Source/CourierRunEditor/Private/CourierRunEditorModule.cpp': '#include "Modules/ModuleManager.h"\n#include "Sentry.h"\n\n'
                                                                      'IMPLEMENT_MODULE(FDefaultModuleImpl, CourierRunEditor);\n',
        'Plugins/ParcelTools/ParcelTools.uplugin': json.dumps({
            'FileVersion': 3, 'FriendlyName': 'Parcel Tools', 'CanContainContent': True,
            'Modules': [{'Name': 'ParcelTools', 'Type': 'Runtime', 'LoadingPhase': 'Default'}]}, indent=1),
        'Plugins/ParcelTools/Source/ParcelTools/ParcelTools.Build.cs': 'using UnrealBuildTool;\npublic class ParcelTools : ModuleRules\n{\n'
                                                                       '\tpublic ParcelTools(ReadOnlyTargetRules Target) : base(Target)\n\t{\n'
                                                                       '\t\tPublicDependencyModuleNames.Add("Core");\n'
                                                                       '\t\tPrivateDependencyModuleNames.AddRange(new string[] { "CoreUObject", "Engine" });\n\t}\n}\n',
        'Plugins/ParcelTools/Source/ParcelTools/Public/ParcelToolsLibrary.h': '#pragma once\n#include "CoreTypes.h"\n',
        'Plugins/ParcelTools/Source/ParcelTools/Private/ParcelToolsModule.cpp': '#include "Modules/ModuleManager.h"\n\n'
                                                                                'IMPLEMENT_MODULE(FDefaultModuleImpl, ParcelTools);\n',
    }
    files.update(overrides or {})
    for rel, body in files.items():
        if body is None:
            continue
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(body, encoding='utf-8')
    return root


def selftest():
    tmp = pathlib.Path(tempfile.mkdtemp(prefix='module-graph-'))
    results = []

    def expect(label, cond):
        results.append(bool(cond))
        print(f'{"ok  " if cond else "FAIL"} {label}')

    class Sink:
        def __init__(self):
            self.text = ''

        def write(self, s):
            self.text += s

    def check(name, overrides=None):
        root = fixture(tmp / name, overrides)
        sink = Sink()
        return run_check(str(root), sink), sink.text

    def classify(text, project=None):
        log = tmp / 'build.log'
        log.write_text(text, encoding='utf-8')
        sink = Sink()
        return run_classify(str(log), project, 50, sink), sink.text

    try:
        code, text = check('good')
        expect('a consistent project passes with counts', code == 0 and 'FAIL ' not in text and 'WARN ' not in text
               and '3 modules (3 in descriptors), 1 plugins, 2 targets' in text)
        expect('the guarded UnrealEd dependency of a runtime module is accepted', 'editor-only' not in text)

        base_build = fixture(tmp / 'probe')
        build = (base_build / 'Source/CourierRun/CourierRun.Build.cs').read_text(encoding='utf-8')
        unguarded = build.replace('\t\tif (Target.bBuildEditor)\n\t\t{\n\t\t\tPrivateDependencyModuleNames.Add("UnrealEd");\n\t\t}\n',
                                  '\t\tPrivateDependencyModuleNames.Add("UnrealEd");\n')
        code, text = check('editor', {'Source/CourierRun/CourierRun.Build.cs': unguarded})
        expect('an unguarded editor dependency of a runtime module fails', code == 2 and 'editor-only' in text and 'UnrealEd' in text)

        upro = json.loads((base_build / 'CourierRun.uproject').read_text(encoding='utf-8'))
        upro['Modules'].append({'Name': 'ParcelRoute', 'Type': 'Runtim'})
        code, text = check('descriptor', {'CourierRun.uproject': json.dumps(upro)})
        expect('a descriptor module with no folder and a misspelt Type fail',
               code == 2 and 'no ParcelRoute/ParcelRoute.Build.cs' in text and 'Type "Runtim"' in text)

        code, text = check('include', {'Source/CourierRun/Private/Sentry.cpp': '#include "Sentry.h"\n#include "EnhancedInputComponent.h"\n'})
        expect('an include from an unlisted module fails', code == 2 and 'from module EnhancedInput' in text)

        code, text = check('publicneed', {'Source/CourierRun/Public/Sentry.h': '#pragma once\n#include "ParcelToolsLibrary.h"\n'})
        expect('a Public header needing a private-only module warns', code == 0 and 'listed only as private' in text)

        tools_build = ('using UnrealBuildTool;\npublic class ParcelTools : ModuleRules\n{\n'
                       '\tpublic ParcelTools(ReadOnlyTargetRules Target) : base(Target)\n\t{\n'
                       '\t\tPrivateDependencyModuleNames.AddRange(new string[] { "Core", "CourierRun" });\n%s\t}\n}\n')
        code, text = check('cycle', {'Plugins/ParcelTools/Source/ParcelTools/ParcelTools.Build.cs': tools_build % ''})
        expect('a dependency cycle fails', code == 2 and 'cycle: CourierRun <-> ParcelTools' in text)
        legacy = tools_build % '\t\tCircularlyReferencedDependentModules.Add("CourierRun");\n'
        code, text = check('legacy', {'Plugins/ParcelTools/Source/ParcelTools/ParcelTools.Build.cs': legacy})
        expect('a cycle kept by CircularlyReferencedDependentModules only warns', code == 0 and 'legacy' in text)

        code, text = check('noimpl', {'Plugins/ParcelTools/Source/ParcelTools/Private/ParcelToolsModule.cpp': '#include "Modules/ModuleManager.h"\n'})
        expect('a module without IMPLEMENT_MODULE fails', code == 2 and 'module ParcelTools has no IMPLEMENT_MODULE' in text)

        game_target = ('using UnrealBuildTool;\npublic class CourierRunTarget : TargetRules\n{\n'
                       '\tpublic CourierRunTarget(TargetInfo Target) : base(Target)\n\t{\n\t\tType = TargetType.Game;\n'
                       '\t\tExtraModuleNames.AddRange(new string[] { "CourierRun", "CourierRunEditor" });\n\t}\n}\n')
        code, text = check('gametarget', {'Source/CourierRun.Target.cs': game_target})
        expect('a Game target listing the editor module fails', code == 2 and 'Game target lists editor module CourierRunEditor' in text)

        stray = tmp / 'stray'
        stray.mkdir()
        sink = Sink()
        expect('no .uproject is UNVERIFIED, exit 3', run_check(str(stray), sink) == 3 and 'UNVERIFIED' in sink.text)

        log = '\n'.join([
            'Building CourierRunEditor...',
            r"D:\CourierRun\Source\CourierRun\Private\Sentry.cpp(3): fatal error C1083: Cannot open include file: "
            r"'EnhancedInputComponent.h': No such file or directory",
            'Sentry.cpp.obj : error LNK2019: unresolved external symbol "public: virtual void __cdecl '
            'ASentry::OnCourierSpotted_Implementation(class APawn *)" (?OnCourierSpotted_Implementation@ASentry@@UEAAXPEAVAPawn@@@Z) '
            'referenced in function ...',
            'ld.lld: error: undefined symbol: UAbilitySystemComponent::InitAbilityActorInfo(AActor*, AActor*)',
            "Sentry.h:4:10: fatal error: 'ParcelRecord.generated.h' file not found",
            'CourierRun.Build.cs(9,40): error CS1002: ; expected',
            'Undefined symbols for architecture arm64:',
            '  "UEnhancedInputComponent::ClearActionBindings()", referenced from:',
            '      ACourierCharacter::SetupPlayerInputComponent(UInputComponent*) in Courier.o',
            'ld: symbol(s) not found for architecture arm64',
            'CourierRunEditor.obj : error LNK2001: unresolved external symbol "public: static class UClass * __cdecl UParcelData::StaticClass(void)"',
            'Build failed with 7 error(s).',
        ])
        project = fixture(tmp / 'classify-project')
        code, text = classify(log, str(project))
        expect('classify: the include maps to EnhancedInput', 'CLASS missing-module line 2:' in text and 'module EnhancedInput' in text)
        expect('classify: a missing _Implementation is a missing body', 'CLASS missing-body line 3:' in text)
        expect('classify: a linker symbol maps to GameplayAbilities', 'module GameplayAbilities' in text)
        expect('classify: a missing .generated.h points at the header tool', 'CLASS generated-include' in text)
        expect('classify: a C# error is a rules file', 'CLASS rules-file' in text)
        expect('classify: the Apple linker block maps its symbol', 'UEnhancedInputComponent::ClearActionBindings' in text)
        expect('classify: an unexported project class is named', 'CLASS missing-export' in text and 'COURIERRUN_API' in text)
        expect('classify: error lines found exit 2, the summary line is not an error',
               code == 2 and 'Build failed with' not in text.split('module-graph classify:')[0])
        code, text = classify('Building CourierRunEditor...\nTotal time 12 s\n')
        expect('classify: a log with no error line passes', code == 0 and 'PASS 0 error lines' in text)
        code, text = classify('')
        expect('classify: an empty log is UNVERIFIED', code == 3)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    ok = all(results)
    print(f'{TOOL} selftest: {"PASS" if ok else "FAIL"} {sum(results)}/{len(results)}')
    return 0 if ok else 1


class UsageParser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        self.exit(1, f'{self.prog}: error: {message}\n')


def main():
    if len(sys.argv) > 1 and sys.argv[1] in ('selftest', '--selftest'):
        return selftest()
    ap = UsageParser(description=__doc__.split('\n')[0])
    sub = ap.add_subparsers(dest='cmd', required=True)
    c = sub.add_parser('check', help='descriptors, folders, rules files and includes agree')
    c.add_argument('project', help='a .uproject or the folder holding one')
    k = sub.add_parser('classify', help='map build error lines to a module, macro or body')
    k.add_argument('log', help='a saved build log, or - for standard input')
    k.add_argument('--project', help='a .uproject or its folder, to map the project\'s own classes and headers')
    k.add_argument('--max', type=int, default=20, help='CLASS lines to print (default 20)')
    for p in (c, k):
        p.error = ap.error
    a = ap.parse_args()
    if a.cmd == 'check':
        return run_check(a.project, sys.stdout)
    return run_classify(a.log, a.project, max(1, a.max), sys.stdout)


if __name__ == '__main__':
    sys.exit(main())
