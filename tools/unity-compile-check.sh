#!/usr/bin/env bash
# unity-compile-check.sh — compile every shipped C# file of the unity-dev plugin's skills in one throwaway Unity
# project, and fail on any `error CS`. Run it before a release; it needs a local Unity Editor
# and an active licence, so CI runs only the static rules (tools/check-csharp.py).
#
#   tools/unity-compile-check.sh                    # create, compile twice, delete
#   tools/unity-compile-check.sh --keep             # keep the project and print its path
#   tools/unity-compile-check.sh --reuse DIR        # re-copy the skills into a kept project and
#                                                   # compile again (warm Library: minutes, not tens)
#   tools/unity-compile-check.sh --editor 6000.4.4f1 --timeout 3600 --create-timeout 600
#
# What it does
#   1. Refuses to start while any Unity Editor is running (one Editor at a time on this machine),
#      asking `unity editors running` and pgrep (the shared unity_editor_detect block below).
#   2. Creates a project from the Universal 2D template (`unity projects create --output-dir`,
#      which adds com.unity.pipeline by default; judged by its exit code and the manifest it
#      writes, stopped after --create-timeout seconds). When that fails it says FALLBACK and
#      uses a bare folder. Then it merges a known-good package set into Packages/manifest.json:
#      every package the skills' C# names (Input System, Cinemachine 3, URP, 2D Sprite /
#      Animation / PSD Importer / Tilemap / Tilemap Extras, Localization, Addressables, Splines,
#      ProBuilder, Test Framework, Performance Testing, Collections, Mathematics, Profiling Core,
#      AI Navigation, uGUI/TextMeshPro, and com.unity.pipeline for the Editor commands).
#   3. Opens it once so the packages resolve, then copies every skill's resources/ and
#      templates/ *.cs and *.asmdef to Assets/UnityDevSkills/<skill>/, keeping the folders.
#      Three generated assemblies hold them:
#        UnityDevSkills          every runtime file (all platforms)
#        UnityDevSkills.Editor   every file under an Editor/ folder (an .asmref per folder)
#        UnityDevSkills.Tests    every NUnit file, moved to a _Tests/ folder beside it (Editor
#                                only; references the two above and the test runners)
#      A folder that ships its own .asmdef (unity-game-brief's Sim / Presentation / Tests) is
#      copied as it is and compiles as its own assembly. The generated assemblies reference
#      every package assembly that resolved, read from the package folders.
#   4. Compiles twice: once as copied, once with the optional defines on (UNITY_ADDRESSABLES,
#      PERF_PROFILING_CORE, HAS_UNITY_PIPELINE, each set through versionDefines when its package
#      is present — the way the skills' docs tell a project to set them).
#   5. Prints each `error CS` mapped back to its file under plugins/unity-dev/skills/, and a summary.
#
# One project holds every skill at once, which works because no two skills declare the same
# global type (tools/check-csharp.py rule c keeps it that way). A file that cannot share the
# project with the rest — an alternative implementation needing a package that must not sit
# beside the others — is listed in SEPARATE below as `<skill>/<path>=<package>@<version>`. It is
# left out of the two main passes and compiled, with the rest of its skill, in a pass of its own
# with that package added; nothing is renamed. Today that is unity-2d-pixel-perfect's
# CameraSetupBuiltIn.cs: the built-in pipeline's PixelPerfectCamera comes from
# com.unity.2d.pixel-perfect, which the skill says never to add to a URP project.
#
# Exit codes: 0 no compile error in any pass; 2 a pass has `error CS` in a skill's file; 3
# harness error (an Editor already running, project creation or package resolve failed, a
# timeout, no log, or errors only inside a package — the package set is wrong, not the skills);
# 1 usage error.
#
# bash 3.2 (macOS's /bin/bash) safe. It kills only the Editor process it started, and deletes
# the project at the end unless --keep (or --reuse) is given. The Hub registration that
# `unity projects create` adds is removed again.
set -u

EDITOR_VERSION="6000.4.4f1"
TIMEOUT=3600            # seconds per Editor run; the first import of URP + Addressables is slow
CREATE_TIMEOUT=600      # seconds for `unity projects create`, which has hung for tens of minutes
KEEP=0
REUSE=""
# Files that compile in a pass of their own, with a package the main project must not have
# (see above). Space separated `<skill>/<path under the skill>=<package>@<version>`.
SEPARATE="unity-2d-pixel-perfect/resources/CameraSetupBuiltIn.cs=com.unity.2d.pixel-perfect@5.1.1"
# Files that need a build-support module, as `<skill>/<path>=<PlaybackEngines folder>`. Without
# that module installed the file is left out and named in the summary as not compiled.
NEEDS_MODULE="unity-web-release/templates/WebOptimizer.cs=WebGLSupport"

usage() { sed -n '2,12p' "$0" | sed 's/^# \{0,1\}//'; }
while [ $# -gt 0 ]; do
  case "$1" in
    --keep) KEEP=1 ;;
    --reuse) shift; REUSE="${1:-}"; [ -n "$REUSE" ] || { echo "--reuse needs a directory" >&2; exit 1; } ;;
    --editor) shift; EDITOR_VERSION="${1:-}" ;;
    --timeout) shift; TIMEOUT="${1:-}" ;;
    --create-timeout) shift; CREATE_TIMEOUT="${1:-}" ;;
    -h|--help) usage; exit 0 ;;
    *) echo "unity-compile-check: unknown argument $1" >&2; usage >&2; exit 1 ;;
  esac
  shift
done
case "$TIMEOUT" in ''|*[!0-9]*) echo "--timeout takes seconds" >&2; exit 1 ;; esac
case "$CREATE_TIMEOUT" in ''|*[!0-9]*) echo "--create-timeout takes seconds" >&2; exit 1 ;; esac

REPO="$(cd "$(dirname "$0")/.." && pwd)"
# The Editor puts its compiler's IPC sockets under $TMPDIR, and a Unix socket path is capped at
# 104 bytes: a long TMPDIR (a sandbox's scratch folder) fails every compile with "Unhandled
# exception during build". Editor runs get a short one; the project can live anywhere.
EDITOR_TMP=/tmp

say() { printf '[compile-check] %s\n' "$*"; }
die3() { say "HARNESS: $*"; exit 3; }

# >>> shared:unity_editor_detect
# unity_editor_list: one line per running Unity Editor, "<pid><TAB><project path or empty>".
# `unity editors running --format json` names each Editor's project; its answer counts only on
# exit 0, success true and partial false. pgrep then adds every Editor the CLI did not list, so
# no CLI, a failed call or an Editor the CLI cannot see never reads as "no Editor".
# A pgrep hit counts when its executable is the Editor binary and its parent is not (an Editor's
# import workers run the same binary). Bash 3.2 and set -euo pipefail safe; always returns 0.
unity_editor_list() {
  local cli="" seen=" " pids pid ppid exe args pp
  if command -v unity >/dev/null 2>&1 && command -v python3 >/dev/null 2>&1; then
    cli="$(unity editors running --format json --no-banner --non-interactive 2>/dev/null)" || cli=""
    cli="$(printf '%s' "$cli" | python3 -c '
import json, sys
try:
    d = json.load(sys.stdin)
    assert d.get("success") is True and not d["data"].get("partial")
    rows = ["%d\t%s" % (int(i["pid"]), i.get("projectPath") or "") for i in d["data"]["instances"]]
except Exception:
    sys.exit(1)
print("\n".join(rows))
' 2>/dev/null)" || cli=""
    if [ -n "$cli" ]; then
      printf '%s\n' "$cli"
      seen=" $(printf '%s\n' "$cli" | cut -f1 | tr '\n' ' ')"
    fi
  fi
  # The brackets keep the pattern from matching a shell or waiter whose own command line carries it.
  pids=" $(pgrep -f '([C]ontents/MacOS/Unity|/[E]ditor/Unity)( -|$)' 2>/dev/null | tr '\n' ' ')" || pids=" "
  for pid in $pids; do
    case "$seen" in *" $pid "*) continue ;; esac
    exe="$(ps -o comm= -p "$pid" 2>/dev/null)" || continue
    case "$exe" in */Contents/MacOS/Unity|*/Editor/Unity|Unity) ;; *) continue ;; esac
    ppid="$(ps -o ppid= -p "$pid" 2>/dev/null | tr -d ' ')" || ppid=""
    case "$pids" in *" $ppid "*) continue ;; esac
    args="$(ps -ww -o args= -p "$pid" 2>/dev/null)" || args=""
    pp="$(printf '%s\n' "$args" | awk '{ l = tolower($0); i = index(l, " -projectpath "); if (!i) exit
      s = substr($0, i + 14); sub(/^ +/, "", s); j = index(s, " -"); if (j) s = substr(s, 1, j - 1)
      sub(/ +$/, "", s); gsub(/^"|"$/, "", s); print s }')" || pp=""
    case "$pp" in /*) ;; *) pp="" ;; esac   # a relative path is unknown: it names the Editor's cwd
    printf '%s\t%s\n' "$pid" "$pp"
  done
  return 0
}
# Each `unity` call takes about a second, so the two below take an optional [list]: a
# unity_editor_list output to reuse instead of asking again.
# unity_editor_count [list]: how many Editors run on this machine, whatever project each has open.
unity_editor_count() {
  if [ $# -ge 1 ]; then printf '%s\n' "$1"; else unity_editor_list; fi | awk 'NF { n++ } END { print n + 0 }'
}
# unity_editor_on <dir> [list]: 0 when a running Editor has <dir> open (both sides through pwd -P).
unity_editor_on() {
  local want got pid pp tab list
  tab="$(printf '\t')"
  if [ $# -ge 2 ]; then list="$2"; else list="$(unity_editor_list)"; fi
  want="$(cd "$1" 2>/dev/null && pwd -P)" || want="${1%/}"
  while IFS="$tab" read -r pid pp; do
    [ -n "$pp" ] || continue
    got="$(cd "$pp" 2>/dev/null && pwd -P)" || got="${pp%/}"
    [ "$got" = "$want" ] && return 0
  done <<EOF
$list
EOF
  return 1
}
# unity_editor_binary <version>: the Editor executable to run. $UNITY wins, then $UNITY_PATH;
# otherwise the install `unity editors path <version>` reports, then the Hub's default folder.
# Prints nothing when no candidate exists; an explicit $UNITY or $UNITY_PATH is printed as given.
unity_editor_binary() {
  local v="${1:-}" dir="" c
  if [ -n "${UNITY:-}" ]; then printf '%s\n' "$UNITY"; return 0; fi
  if [ -n "${UNITY_PATH:-}" ]; then printf '%s\n' "$UNITY_PATH"; return 0; fi
  [ -n "$v" ] || return 0
  if command -v unity >/dev/null 2>&1 && command -v python3 >/dev/null 2>&1; then
    dir="$(unity editors path "$v" --format json --no-banner --non-interactive 2>/dev/null | python3 -c '
import json, sys
try:
    d = json.load(sys.stdin)
    print(d["data"]["path"] if d.get("success") is True else "")
except Exception:
    pass
' 2>/dev/null)" || dir=""
  fi
  if [ -n "$dir" ]; then
    for c in "$dir/Unity.app/Contents/MacOS/Unity" "$dir/Contents/MacOS/Unity" "$dir/Editor/Unity"; do
      if [ -x "$c" ]; then printf '%s\n' "$c"; return 0; fi
    done
  fi
  for c in "/Applications/Unity/Hub/Editor/$v/Unity.app/Contents/MacOS/Unity" \
           "$HOME/Unity/Hub/Editor/$v/Editor/Unity"; do
    if [ -x "$c" ]; then printf '%s\n' "$c"; return 0; fi
  done
  return 0
}
# <<< shared:unity_editor_detect

editors_up() { [ -n "$(unity_editor_list)" ]; }

if editors_up; then
  unity_editor_list | sed 's/^/  running: pid /'
  die3 "a Unity Editor is already running; close it first (one Editor at a time)"
fi

# --- the Editor binary ----------------------------------------------------------------------
# --editor picks the version; UNITY and UNITY_PATH are not read here.
UNITY_BIN="$(UNITY='' UNITY_PATH='' unity_editor_binary "$EDITOR_VERSION")"
case "$UNITY_BIN" in
  */Contents/MacOS/Unity) APP="${UNITY_BIN%/Contents/MacOS/Unity}" ;;
  *) die3 "no Unity $EDITOR_VERSION Editor (unity editors path $EDITOR_VERSION, or /Applications/Unity/Hub/Editor/$EDITOR_VERSION)" ;;
esac
ED_DIR="$(dirname "$APP")"
BUILTIN="$APP/Contents/Resources/PackageManager/BuiltInPackages"

# --- the project ----------------------------------------------------------------------------
# `unity projects create` in the background, stopped after CREATE_TIMEOUT seconds with whatever
# it started for this project (its children, and any process naming our temp folder: an Editor
# it opened on the project). The JSON envelope goes to create.json, the rest to create.log.
# 0 when it exited 0 and the manifest exists; otherwise CREATE_WHY says why, and the caller
# uses a bare folder.
CREATE_WHY=""
CREATED_PATH=""   # data.path of the envelope: the spelling the Hub registered
create_project() {
  local pid waited=0 rc code
  command -v unity >/dev/null 2>&1 || { CREATE_WHY="no unity CLI on PATH"; return 1; }
  TMPDIR="$EDITOR_TMP" unity projects create UnityDevCompileCheck \
    --output-dir "$CREATED_ROOT" --editor-version "$EDITOR_VERSION" \
    --template com.unity.template.universal-2d --no-cloud --non-interactive \
    --format json >"$CREATED_ROOT/create.json" 2>"$CREATED_ROOT/create.log" &
  pid=$!
  while kill -0 "$pid" 2>/dev/null; do
    if [ "$waited" -ge "$CREATE_TIMEOUT" ]; then
      say "unity projects create still running after ${CREATE_TIMEOUT}s; stopping it (pid $pid)"
      pkill -TERM -P "$pid" 2>/dev/null; kill "$pid" 2>/dev/null; sleep 5
      pkill -KILL -P "$pid" 2>/dev/null; kill -9 "$pid" 2>/dev/null
      pkill -KILL -f "$CREATED_ROOT" 2>/dev/null
      wait "$pid" 2>/dev/null
      [ -d "$PROJECT" ] && REGISTERED="$PROJECT"   # it may have registered it before it hung
      CREATE_WHY="timed out after ${CREATE_TIMEOUT}s"
      return 124
    fi
    sleep 2; waited=$((waited + 2))
  done
  rc=0; wait "$pid" || rc=$?
  # "<errors[0].code>\t<data.path>" from the envelope; either may be empty
  code="$(python3 -c '
import json, sys
try:
    d = json.load(open(sys.argv[1], encoding="utf-8"))
    e = (d.get("errors") or [{}])[0].get("code") or ""
    print("%s\t%s" % (e, (d.get("data") or {}).get("path") or ""))
except Exception:
    pass
' "$CREATED_ROOT/create.json" 2>/dev/null)" || code=""
  CREATED_PATH="${code#*$(printf '\t')}"; code="${code%%$(printf '\t')*}"
  if [ "$rc" -ne 0 ]; then
    [ -d "$PROJECT" ] && REGISTERED="$PROJECT"   # a late failure can leave the registration
    CREATE_WHY="exit $rc${code:+, $code}"; return 1
  fi
  [ -f "$PROJECT/Packages/manifest.json" ] && return 0
  CREATE_WHY="exit 0 but no $PROJECT/Packages/manifest.json"
  return 1
}

UNITY_PID=""
CREATED_ROOT=""
REGISTERED=""
cleanup() {
  local rc
  if [ -n "$UNITY_PID" ] && kill -0 "$UNITY_PID" 2>/dev/null; then
    say "stopping the Editor this script started (pid $UNITY_PID)"
    kill "$UNITY_PID" 2>/dev/null; sleep 3; kill -9 "$UNITY_PID" 2>/dev/null
    wait "$UNITY_PID" 2>/dev/null
  fi
  # The Editor leaves its Roslyn compiler server (dotnet VBCSCompiler.dll) running after it
  # quits. Stop the ones from this Editor install, unless another Editor is up and using one.
  if [ -n "${APP:-}" ] && ! editors_up; then
    pkill -f "$APP/Contents/.*DotNetSdkRoslyn/VBCSCompiler.dll" 2>/dev/null || true
  fi
  if [ -n "$REGISTERED" ] && command -v unity >/dev/null 2>&1; then
    rc=0; unity projects remove "$REGISTERED" --force --non-interactive --format json >/dev/null 2>&1 || rc=$?
    case "$rc" in   # 11: the Hub does not list it, which is the usual case after a failed create
      0|11) ;;
      *) say "note: unity projects remove $REGISTERED exited $rc; remove it from the Hub by hand" ;;
    esac
  fi
  if [ -n "$CREATED_ROOT" ] && [ "$KEEP" = 0 ]; then
    rm -rf "$CREATED_ROOT"
  fi
}
trap cleanup EXIT
trap 'exit 3' INT TERM

if [ -n "$REUSE" ]; then
  PROJECT="$(cd "$REUSE" 2>/dev/null && pwd)" || die3 "--reuse $REUSE: no such directory"
  [ -f "$PROJECT/Packages/manifest.json" ] || die3 "--reuse $PROJECT is not a Unity project"
  KEEP=1
else
  CREATED_ROOT="$(mktemp -d "${TMPDIR:-/tmp}/unity-compile-check.XXXXXX")" || die3 "mktemp failed"
  PROJECT="$CREATED_ROOT/UnityDevCompileCheck"
  say "creating $PROJECT (Unity $EDITOR_VERSION, Universal 2D template, at most ${CREATE_TIMEOUT}s)"
  if create_project; then
    REGISTERED="${CREATED_PATH:-$PROJECT}"
  else
    say "FALLBACK: unity projects create failed ($CREATE_WHY); compiling in a bare project folder, not the Universal 2D template"
    tail -5 "$CREATED_ROOT/create.log" 2>/dev/null | sed 's/^/  /'
    rm -rf "$PROJECT"; mkdir -p "$PROJECT/Packages" "$PROJECT/Assets" "$PROJECT/ProjectSettings"
    printf 'm_EditorVersion: %s\n' "$EDITOR_VERSION" >"$PROJECT/ProjectSettings/ProjectVersion.txt"
    echo '{ "dependencies": {} }' >"$PROJECT/Packages/manifest.json"
  fi
  # A creation step that opened an Editor must be gone before ours starts.
  editors_up && die3 "an Editor is running after project creation"
fi
LOGDIR="$PROJECT/../compile-check-logs"; mkdir -p "$LOGDIR"; LOGDIR="$(cd "$LOGDIR" && pwd)"

# --- the known-good package set, merged over what the template brought ----------------------
python3 -B - "$PROJECT/Packages/manifest.json" <<'PY' || die3 "could not write the manifest"
import json, sys
path = sys.argv[1]
m = json.load(open(path, encoding='utf-8'))
deps = m.setdefault('dependencies', {})
want = {
    'com.unity.inputsystem': '1.20.1',
    'com.unity.cinemachine': '3.1.7',
    'com.unity.render-pipelines.universal': '17.4.0',
    'com.unity.2d.sprite': '1.0.0',
    'com.unity.2d.animation': '14.0.3',
    'com.unity.2d.psdimporter': '13.0.3',
    'com.unity.2d.tilemap': '1.0.0',
    'com.unity.2d.tilemap.extras': '7.0.1',
    'com.unity.localization': '1.5.13',
    'com.unity.addressables': '2.9.1',
    'com.unity.splines': '2.8.4',
    'com.unity.probuilder': '6.1.4',
    'com.unity.pipeline': '1.0.1',
    'com.unity.test-framework': '1.6.0',
    'com.unity.test-framework.performance': '3.4.0',
    'com.unity.collections': '6.4.0',
    'com.unity.mathematics': '1.3.3',
    'com.unity.profiling.core': '1.0.3',
    'com.unity.ai.navigation': '2.0.16',
    'com.unity.ugui': '2.0.0',
    'com.unity.timeline': '1.8.12',
}
for k, v in want.items():
    deps[k] = v
# The template's extras this check does not need slow every import down.
for k in ('com.unity.collab-proxy', 'com.unity.visualscripting',
          'com.unity.2d.aseprite', 'com.unity.2d.spriteshape', 'com.unity.2d.tooling'):
    deps.pop(k, None)
json.dump(m, open(path, 'w', encoding='utf-8'), indent=2)
PY

# --- one Editor run, with a timeout, killing only its own process ---------------------------
run_editor() {   # $1 log file; returns the Editor's exit code, 124 on a timeout
  local log="$1" waited=0 code
  if editors_up; then
    say "an Editor started by someone else is running; not starting another"; return 125
  fi
  TMPDIR="$EDITOR_TMP" "$UNITY_BIN" -batchmode -nographics -quit -projectPath "$PROJECT" \
    -logFile "$log" >/dev/null 2>&1 &
  UNITY_PID=$!
  while kill -0 "$UNITY_PID" 2>/dev/null; do
    if [ "$waited" -ge "$TIMEOUT" ]; then
      say "timed out after ${TIMEOUT}s; stopping pid $UNITY_PID"
      kill "$UNITY_PID" 2>/dev/null; sleep 5; kill -9 "$UNITY_PID" 2>/dev/null
      wait "$UNITY_PID" 2>/dev/null; UNITY_PID=""; return 124
    fi
    sleep 5; waited=$((waited + 5))
  done
  wait "$UNITY_PID"; code=$?
  UNITY_PID=""
  return $code
}

# --- layout: copy the skills and generate the assemblies -------------------------------------
LAYOUT="$LOGDIR/layout.py"
cat >"$LAYOUT" <<'PY'
"""layout.py REPO PROJECT BUILTIN MODE SKILLS... : copy the skills' C# into the project and
write the generated assemblies. MODE is `plain` or `defines`. SKILLS empty means all of them."""
import json, os, pathlib, re, shutil, sys

repo, project, builtin = (pathlib.Path(a) for a in sys.argv[1:4])
mode = sys.argv[4]
only = set(sys.argv[5:])
exclude = {e for e in os.environ.get('UCC_EXCLUDE', '').split(',') if e}
dest = project / 'Assets' / 'UnityDevSkills'
if dest.exists():
    shutil.rmtree(dest)
dest.mkdir(parents=True)

# Package assemblies that resolved: Library/PackageCache and the Editor's built-in packages.
lock = json.load(open(project / 'Packages' / 'packages-lock.json', encoding='utf-8'))['dependencies']
pkg_dirs = []
cache = project / 'Library' / 'PackageCache'
for name in lock:
    hits = sorted(cache.glob(name + '@*')) if cache.is_dir() else []
    if hits:
        pkg_dirs.append(hits[-1])
    elif (builtin / name).is_dir():
        pkg_dirs.append(builtin / name)
TEST_SUITE = re.compile(r'(?:^|\.)Tests?(?:\.|$)|Sample|Example|Demo|Benchmark', re.I)
runtime_refs, editor_refs, test_refs = set(), set(), set()
for d in pkg_dirs:
    for a in d.rglob('*.asmdef'):
        if any(p.endswith('~') or p in ('Tests', 'Samples') for p in a.relative_to(d).parts[:-1]):
            continue
        try:
            j = json.loads(a.read_text(encoding='utf-8-sig'))
        except Exception:
            continue
        name = j.get('name', '')
        if not name:
            continue
        if TEST_SUITE.search(name) and 'TestRunner' not in name and 'PerformanceTesting' not in name:
            continue
        constraints = j.get('defineConstraints') or []
        editor_only = (j.get('includePlatforms') or []) == ['Editor']
        if 'UNITY_INCLUDE_TESTS' in constraints or 'TestRunner' in name or 'PerformanceTesting' in name:
            test_refs.add(name)
            continue
        if constraints:
            continue        # only present under a define this project does not set
        (editor_refs if editor_only else runtime_refs).add(name)

# Only the Unity plugin's skills carry C#; UCC_PLUGIN names another engine plugin to check instead.
plugin = os.environ.get('UCC_PLUGIN', 'unity-dev')
skills_root = repo / 'plugins' / plugin / 'skills'
if not skills_root.is_dir():
    sys.exit(f'layout.py: {skills_root} is not a directory (UCC_PLUGIN={plugin})')
skills = sorted(p for p in skills_root.iterdir() if p.is_dir() and (not only or p.name in only))
mapping = {}            # project-relative path -> repo-relative path
nunit = re.compile(r'^\s*using\s+NUnit\.Framework\s*;', re.M)
for sk in skills:
    for top in ('resources', 'templates'):
        src_root = sk / top
        if not src_root.is_dir():
            continue
        own_asm = {p.parent for p in src_root.rglob('*.asmdef')}
        for f in sorted(src_root.rglob('*')):
            if f.suffix not in ('.cs', '.asmdef') or not f.is_file():
                continue
            rel = f.relative_to(sk)
            if f'{sk.name}/{rel}' in exclude:
                continue
            in_own = any(o == f.parent or o in f.parents for o in own_asm)
            target = dest / sk.name / rel
            if not in_own and f.suffix == '.cs' and nunit.search(f.read_text(encoding='utf-8-sig', errors='replace')):
                target = dest / sk.name / rel.parent / '_Tests' / rel.name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(f, target)
            mapping[str(target.relative_to(project))] = str(f.relative_to(repo))

def asmdef(path, name, refs, platforms=(), extra=None):
    j = {'name': name, 'rootNamespace': '', 'references': sorted(refs),
         'includePlatforms': list(platforms), 'excludePlatforms': [], 'allowUnsafeCode': True,
         'overrideReferences': False, 'precompiledReferences': [], 'autoReferenced': True,
         'defineConstraints': [], 'versionDefines': [], 'noEngineReferences': False}
    j.update(extra or {})
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(j, indent=4), encoding='utf-8')

version_defines = []
if mode == 'defines':
    version_defines = [
        {'name': 'com.unity.addressables', 'expression': '', 'define': 'UNITY_ADDRESSABLES'},
        {'name': 'com.unity.profiling.core', 'expression': '', 'define': 'PERF_PROFILING_CORE'},
        {'name': 'com.unity.pipeline', 'expression': '', 'define': 'HAS_UNITY_PIPELINE'},
    ]
own = {'Game.Sim', 'Game.Presentation'} & {json.loads(p.read_text(encoding='utf-8-sig'))['name']
                                          for p in dest.rglob('*.asmdef')}
asmdef(dest / 'UnityDevSkills.asmdef', 'UnityDevSkills', runtime_refs | own,
       extra={'versionDefines': version_defines})
asmdef(dest / '_Generated' / 'Editor' / 'UnityDevSkills.Editor.asmdef', 'UnityDevSkills.Editor',
       runtime_refs | editor_refs | own | {'UnityDevSkills'}, platforms=['Editor'],
       extra={'versionDefines': version_defines})
asmdef(dest / '_Generated' / 'Tests' / 'UnityDevSkills.Tests.asmdef', 'UnityDevSkills.Tests',
       runtime_refs | editor_refs | test_refs | own | {'UnityDevSkills', 'UnityDevSkills.Editor'},
       platforms=['Editor'],
       extra={'versionDefines': version_defines, 'overrideReferences': True,
              'precompiledReferences': ['nunit.framework.dll'],
              'defineConstraints': ['UNITY_INCLUDE_TESTS'], 'autoReferenced': False})
n_editor = n_tests = 0
for d in sorted({p.parent for p in dest.rglob('*.cs')}):
    if any(q.suffix == '.asmdef' for q in d.iterdir()) or d.parent.name == '_Generated':
        continue
    parts = d.relative_to(dest).parts
    if '_Tests' in parts:
        (d / 'UnityDevSkills.Tests.asmref').write_text(json.dumps({'reference': 'UnityDevSkills.Tests'}))
        n_tests += 1
    elif d.name == 'Editor':
        (d / 'UnityDevSkills.Editor.asmref').write_text(json.dumps({'reference': 'UnityDevSkills.Editor'}))
        n_editor += 1
(project / 'Library').mkdir(exist_ok=True)
json.dump(mapping, open(pathlib.Path(sys.argv[2]).parent / 'compile-check-logs' / 'map.json', 'w'), indent=1)
print(f'{len(skills)} skills, {sum(1 for k in mapping if k.endswith(".cs"))} C# files; '
      f'{n_editor} Editor folders, {n_tests} test folders; package assemblies: '
      f'{len(runtime_refs)} runtime, {len(editor_refs)} editor, {len(test_refs)} test')
PY

REPORT="$LOGDIR/report.py"
cat >"$REPORT" <<'PY'
"""report.py LOG MAP PKGOUT : print each `error CS` in the skills' files once, mapped back under
plugins/<plugin>/skills/; errors inside a package go to PKGOUT instead."""
import json, re, sys
log, mapping = open(sys.argv[1], encoding='utf-8', errors='replace').read(), json.load(open(sys.argv[2]))
seen, out, pkg = set(), [], []
for m in re.finditer(r'^(?P<file>[^\n(]+\.cs)\((?P<pos>\d+,\d+)\): error (?P<code>CS\d+): (?P<msg>[^\n]*)$', log, re.M):
    f = m.group('file').strip()
    key = (f, m.group('pos'), m.group('code'))
    if key in seen:
        continue
    seen.add(key)
    line = f"{mapping.get(f, f)}({m.group('pos')}): {m.group('code')}: {m.group('msg')}"
    (pkg if f.startswith(('Library/', 'Packages/')) else out).append(line)
print('\n'.join(out))
if pkg:
    open(sys.argv[3], 'w').write('\n'.join(pkg) + '\n')
PY

# --- passes ----------------------------------------------------------------------------------
# The generated assemblies reference the package assemblies found on disk, so packages resolve
# in a run of their own, with no skill code in the project, whenever the manifest changed.
resolve_packages() {
  local rc
  if [ -f "$LOGDIR/manifest.resolved.json" ] && [ -f "$PROJECT/Packages/packages-lock.json" ] \
     && cmp -s "$PROJECT/Packages/manifest.json" "$LOGDIR/manifest.resolved.json"; then
    return 0
  fi
  rm -rf "$PROJECT/Assets/UnityDevSkills" "$PROJECT/Assets/UnityDevSkills.meta"
  say "resolving packages (slow on a new project)"
  run_editor "$LOGDIR/resolve.log"; rc=$?
  [ $rc -eq 124 ] && die3 "package resolve timed out"
  [ $rc -eq 125 ] && die3 "an Editor was running"
  [ -f "$PROJECT/Packages/packages-lock.json" ] || die3 "packages did not resolve; see $LOGDIR/resolve.log"
  if grep -q "An error occurred while resolving packages" "$LOGDIR/resolve.log" 2>/dev/null; then
    grep -A8 "An error occurred while resolving packages" "$LOGDIR/resolve.log" | head -20
    die3 "package resolve failed; see $LOGDIR/resolve.log"
  fi
  cp "$PROJECT/Packages/manifest.json" "$LOGDIR/manifest.resolved.json"
}
resolve_packages

TOTAL=0
PKG_ERRORS=0
SUMMARY=""
compile_pass() {   # $1 pass name, $2 mode (plain|defines), $3.. skills (empty = all)
  local name="$1" mode="$2" log rc n np; shift 2
  log="$LOGDIR/compile-$name.log"
  python3 -B "$LAYOUT" "$REPO" "$PROJECT" "$BUILTIN" "$mode" "$@" || die3 "layout failed"
  say "pass $name: compiling"
  run_editor "$log"; rc=$?
  [ $rc -eq 124 ] && die3 "pass $name timed out"
  [ $rc -eq 125 ] && die3 "an Editor was running"
  [ -s "$log" ] || die3 "pass $name left no log"
  rm -f "$LOGDIR/package-errors-$name.txt"
  python3 -B "$REPORT" "$log" "$LOGDIR/map.json" "$LOGDIR/package-errors-$name.txt" \
    >"$LOGDIR/errors-$name.txt"
  n=$(grep -c . "$LOGDIR/errors-$name.txt" | tr -d ' ')
  np=0
  if [ -f "$LOGDIR/package-errors-$name.txt" ]; then
    np=$(grep -c . "$LOGDIR/package-errors-$name.txt" | tr -d ' ')
    say "pass $name: $np error(s) inside packages — the package set is wrong, and every assembly"
    say "  that references the failed one went uncompiled:"
    sed 's/^/  /' "$LOGDIR/package-errors-$name.txt" | cut -c1-240
    PKG_ERRORS=$((PKG_ERRORS + np))
  fi
  if [ "$n" -gt 0 ]; then
    sed 's/^/  /' "$LOGDIR/errors-$name.txt"
  elif [ $rc -ne 0 ] && [ "$np" -eq 0 ]; then
    grep -m3 -A3 "Unhandled exception during build\|Scripts have compiler errors\|error " "$log" | cut -c1-240
    die3 "pass $name: the Editor exited $rc with no error CS to report; see $log"
  fi
  say "pass $name: $n error(s) in skill files, Editor exit $rc"
  TOTAL=$((TOTAL + n))
  SUMMARY="$SUMMARY
  $name: $n error CS"
}

EXCLUDE=""
NOT_COMPILED=""
for entry in $SEPARATE; do EXCLUDE="$EXCLUDE,${entry%%=*}"; done
for entry in $NEEDS_MODULE; do
  if [ ! -d "$ED_DIR/PlaybackEngines/${entry#*=}" ]; then
    EXCLUDE="$EXCLUDE,${entry%%=*}"
    NOT_COMPILED="$NOT_COMPILED
  ${entry%%=*}: needs the ${entry#*=} module, not installed in this Editor"
  fi
done
for mode in plain defines; do
  UCC_EXCLUDE="$EXCLUDE" compile_pass "$mode" "$mode"
done
for entry in $SEPARATE; do
  file="${entry%%=*}"; pkg="${entry#*=}"; skill="${file%%/*}"
  cp "$PROJECT/Packages/manifest.json" "$LOGDIR/manifest.main.json"
  python3 -B - "$PROJECT/Packages/manifest.json" "${pkg%@*}" "${pkg##*@}" <<'PY' || die3 "manifest edit failed"
import json, sys
m = json.load(open(sys.argv[1], encoding='utf-8'))
m['dependencies'][sys.argv[2]] = sys.argv[3]
json.dump(m, open(sys.argv[1], 'w', encoding='utf-8'), indent=2)
PY
  say "separate pass for $file, with $pkg added"
  resolve_packages
  UCC_EXCLUDE="" compile_pass "separate-$skill" plain "$skill"
  cp "$LOGDIR/manifest.main.json" "$PROJECT/Packages/manifest.json"
done
[ -n "$NOT_COMPILED" ] && say "not compiled on this machine:$NOT_COMPILED"

say "summary:$SUMMARY"
if editors_up; then say "note: a Unity Editor is running now (not one this script started)"; fi
if [ "$KEEP" = 1 ]; then say "project kept at $PROJECT (logs in $LOGDIR)"; fi
if [ "$TOTAL" -gt 0 ]; then
  [ "$KEEP" = 1 ] || say "rerun with --keep to look at the logs"
  exit 2
fi
[ "$PKG_ERRORS" -gt 0 ] && die3 "errors only inside packages; fix the package set in this script"
say "no compile errors"
exit 0
