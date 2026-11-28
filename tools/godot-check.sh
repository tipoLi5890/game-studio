#!/usr/bin/env bash
# godot-check.sh — load every Godot file the godot-dev plugin's skills ship in one throwaway Godot
# project, headless, and fail on any script, shader or resource error. The Godot counterpart of
# unity-compile-check.sh, but quick (seconds) and with no window, licence or network.
#
#   tools/godot-check.sh --godot /path/to/Godot            # or GODOT_BIN=/path/to/Godot tools/godot-check.sh
#   tools/godot-check.sh --keep                            # keep the temp project and print its path
#   tools/godot-check.sh --skills DIR                      # check another skills folder (a fixture)
#   tools/godot-check.sh --timeout 300 --frames 60         # seconds per Godot run; frames per runnable scene
#
# What it does
#   1. Runs `GODOT --version` and refuses to go on (exit 3) unless it prints a version.
#   2. Creates a project in a new mktemp directory, never inside the repository. Every file under
#      plugins/godot-dev/skills/<skill>/resources/ and templates/ is copied to
#      res://skills/<skill>/resources/... or res://skills/<skill>/templates/..., keeping folders.
#      Not copied: docs and other tools' files (.md .py .sh .cs .csproj .sln), Godot's own
#      generated files (.uid .import), dotfiles, and any project.godot or export_presets.cfg (a
#      folder holding a project.godot is a separate project to Godot, so the folder would vanish).
#      Shipped files reach each other by relative paths (`path="courier.gd"`, `preload("x.gd")`).
#   3. Reads `godot-check:` directives from the first 30 lines of each copied file, in that file's
#      comment syntax (`#` in .gd, `;` in .tscn/.tres, `//` in .gdshader):
#        # godot-check: autoload NAME          .gd: registered as autoload NAME in project.godot
#        ; godot-check: runnable [frames=N]    .tscn: also run N frames (default --frames)
#        # godot-check: run-script [expect=N] [-- ARG...]
#                                              .gd (extends SceneTree): run with -s; exit must be N
#                                              (default 0); ARGs that name a file next to it become
#                                              res:// paths
#        # godot-check: skip REASON            any file: copied, not loaded (say why)
#      class_name and autoload names must be unique across the plugin (one project holds them all).
#      The project treats an untyped declaration as an error (debug/gdscript/warnings/
#      untyped_declaration=2), as a project made by godot-new-project does: a shipped file must
#      load there.
#   4. `--import` once (writes .godot/ and the global class cache, which class_name needs).
#   5. One `-s` run of a generated loader that loads every copied .gd, .tscn, .tres, .res and
#      .gdshader in the project context (autoloads and class_name resolve; a PackedScene is also
#      instantiated and freed; a Shader is compiled by asking for its uniforms, since a shader no
#      scene uses compiles nowhere else), with a Logger catching each error per file. The loader prints a
#      sentinel; no sentinel is no verdict.
#   6. Each runnable scene, added to the tree for N frames by a generated runner (sentinel again);
#      each run-script.
#   Every Godot run has a wall-clock timeout and `-l en`; the scene and loader runs also have a
#   `--quit-after` backstop. Godot exits 0 after parse, runtime, shader and missing-resource errors,
#   so the verdict comes from the output: any `SCRIPT ERROR:`, `SHADER ERROR:`, `ERROR:` or
#   `WARNING:` line, or a crash banner, in any run is a failure, and so is a run killed by a signal
#   (a negative exit), which can come after the sentinel with no marker line at all.
#
# The last line is the verdict: `godot-check: PASS ...` (exit 0), `godot-check: FAIL ...` (exit 2,
# each problem on a FAIL line above it, mapped back to its file under the skills folder) or
# `godot-check: UNVERIFIED ...` (exit 3: no binary, a binary that does not run, a timeout, a
# missing sentinel; nothing was verified). Exit 1: a usage error.
#
# bash 3.2 (macOS's /bin/bash) safe; needs python3. The temp project is deleted unless --keep.
set -u

GODOT="${GODOT_BIN:-}"
SKILLS=""
KEEP=0
TIMEOUT=300
FRAMES=60

usage() { sed -n '2,9p' "$0" | sed 's/^# \{0,1\}//'; }
while [ $# -gt 0 ]; do
  case "$1" in
    --godot) shift; GODOT="${1:-}"; [ -n "$GODOT" ] || { echo "--godot needs a path" >&2; exit 1; } ;;
    --skills) shift; SKILLS="${1:-}"; [ -n "$SKILLS" ] || { echo "--skills needs a directory" >&2; exit 1; } ;;
    --keep) KEEP=1 ;;
    --timeout) shift; TIMEOUT="${1:-}" ;;
    --frames) shift; FRAMES="${1:-}" ;;
    -h|--help) usage; exit 0 ;;
    *) echo "godot-check: unknown argument $1" >&2; usage >&2; exit 1 ;;
  esac
  shift
done
case "$TIMEOUT" in ''|*[!0-9]*) echo "--timeout takes seconds" >&2; exit 1 ;; esac
case "$FRAMES" in ''|*[!0-9]*) echo "--frames takes a whole number" >&2; exit 1 ;; esac

REPO="$(cd "$(dirname "$0")/.." && pwd)"
[ -n "$SKILLS" ] || SKILLS="$REPO/plugins/godot-dev/skills"
[ -d "$SKILLS" ] || { echo "godot-check: $SKILLS is not a directory" >&2; exit 1; }
SKILLS="$(cd "$SKILLS" && pwd)"

if [ -z "$GODOT" ]; then
  echo "godot-check: UNVERIFIED no Godot binary: pass --godot PATH or set GODOT_BIN"
  exit 3
fi
case "$GODOT" in *.app|*.app/) GODOT="${GODOT%/}/Contents/MacOS/Godot" ;; esac
if [ ! -x "$GODOT" ] && ! command -v "$GODOT" >/dev/null 2>&1; then
  echo "godot-check: UNVERIFIED $GODOT is not an executable"
  exit 3
fi
command -v python3 >/dev/null 2>&1 || { echo "godot-check: UNVERIFIED python3 is not on PATH"; exit 3; }

WORK="$(mktemp -d "${TMPDIR:-/tmp}/godot-check.XXXXXX")" || { echo "godot-check: UNVERIFIED mktemp failed"; exit 3; }
WORK="$(cd "$WORK" && pwd -P)"
case "$WORK/" in "$(cd "$REPO" && pwd -P)/"*)
  rm -rf "$WORK"; echo "godot-check: UNVERIFIED the temp directory $WORK is inside the repository (TMPDIR)"; exit 3 ;;
esac
cleanup() { if [ "$KEEP" = 1 ]; then echo "godot-check: kept $WORK/project"; else rm -rf "$WORK"; fi; }
trap cleanup EXIT
trap 'exit 3' INT TERM

DRIVER="$WORK/driver.py"
cat >"$DRIVER" <<'PY'
"""driver.py GODOT SKILLS WORK TIMEOUT FRAMES: lay out, import, load, run; print the verdict."""
import os, pathlib, re, shutil, subprocess, sys, time

godot, skills_root, work = sys.argv[1], pathlib.Path(sys.argv[2]), pathlib.Path(sys.argv[3])
timeout, frames_default = int(sys.argv[4]), int(sys.argv[5])
project = work / 'project'
LOADABLE = {'.gd', '.tscn', '.tres', '.res', '.gdshader'}
NOT_COPIED_SUFFIX = {'.md', '.py', '.pyc', '.sh', '.cs', '.csproj', '.sln', '.uid', '.import'}
NOT_COPIED_NAME = {'project.godot', 'export_presets.cfg'}
DIRECTIVE = re.compile(r'^\s*(?:#|;|//)\s*godot-check:\s*(.*?)\s*$')
CLASS_NAME = re.compile(r'^\s*(?:@\w+(?:\([^)]*\))?\s+)*class_name\s+([A-Za-z_]\w*)', re.M)
MARKER = re.compile(r'^\s*(SCRIPT ERROR:|SHADER ERROR:|ERROR:|WARNING:)|handle_crash:|Program crashed with signal')
ANSI = re.compile(r'\x1b\[[0-9;]*m')

problems, notes = [], []


def say(msg):
    print(msg, flush=True)


def verdict(word, text, code):
    say(f'godot-check: {word} {text}')
    sys.exit(code)


def shown(path_text):
    """res://skills/<skill>/... -> the file under the skills folder, for messages."""
    return re.sub(r'res://skills/([^\s:"\']+)', lambda m: str(skills_root / m.group(1)), path_text)


def run(args, wall):
    cmd = [godot, '--headless', '-l', 'en', '--path', str(project)] + args
    t0 = time.monotonic()
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=wall)
        out = ANSI.sub('', (r.stdout + b'\n' + r.stderr).decode('utf-8', 'replace'))
        return r.returncode, out, time.monotonic() - t0
    except subprocess.TimeoutExpired as e:
        out = ANSI.sub('', ((e.stdout or b'') + b'\n' + (e.stderr or b'')).decode('utf-8', 'replace'))
        return None, out, time.monotonic() - t0
    except OSError as e:
        verdict('UNVERIFIED', f'{godot} did not start: {e}', 3)


def marker_lines(out):
    """Each marker line with the `at:` line after it, deduplicated, in order."""
    lines, found = out.splitlines(), []
    for i, line in enumerate(lines):
        if MARKER.search(line):
            nxt = lines[i + 1].strip() if i + 1 < len(lines) and lines[i + 1].strip().startswith('at:') else ''
            item = line.strip() + (f' ({nxt})' if nxt else '')
            if item not in found:
                found.append(item)
    return found


# 1. the binary
try:
    r = subprocess.run([godot, '--version'], capture_output=True, timeout=60)
    version = r.stdout.decode('utf-8', 'replace').strip().splitlines()[-1] if r.stdout.strip() else ''
except (OSError, subprocess.TimeoutExpired) as e:
    verdict('UNVERIFIED', f'{godot} --version did not run: {e}', 3)
m = re.match(r'^(\d+)\.(\d+)(?:\.\d+)?\.\w+', version)
if r.returncode != 0 or not m:
    verdict('UNVERIFIED', f'{godot} --version exited {r.returncode} and printed {version[:80]!r}, not a Godot version', 3)
feature = f'{m.group(1)}.{m.group(2)}'

# 2. layout
project.mkdir(parents=True)
files, skipped_names, skills_with_files = [], [], set()
for skill in sorted(p for p in skills_root.iterdir() if p.is_dir() and not p.name.startswith(('.', '_'))):
    for top in ('resources', 'templates'):
        base = skill / top
        if not base.is_dir():
            continue
        for f in sorted(base.rglob('*')):
            rel = f.relative_to(skill)
            if not f.is_file() or any(part.startswith('.') or part == '__pycache__' for part in rel.parts):
                continue
            if f.name in NOT_COPIED_NAME:
                skipped_names.append(f'{skill.name}/{rel}')
                continue
            if f.suffix in NOT_COPIED_SUFFIX:
                continue
            dest = project / 'skills' / skill.name / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(f, dest)
            files.append((skill.name, rel, dest, f'res://skills/{skill.name}/{rel.as_posix()}'))
            skills_with_files.add(skill.name)

autoloads, class_names, to_load, scenes, scripts_to_run, skipped = {}, {}, [], [], [], []
for skill, rel, dest, res in files:
    if dest.suffix not in LOADABLE:
        continue
    text = dest.read_text(encoding='utf-8', errors='replace')
    directives = [m.group(1) for line in text.splitlines()[:30] for m in [DIRECTIVE.match(line)] if m]
    skip = False
    for d in directives:
        word, _, rest = d.partition(' ')
        if word == 'skip':
            skip = True
            skipped.append(f'{skill}/{rel} ({rest or "no reason given"})')
        elif word == 'autoload' and dest.suffix == '.gd' and re.fullmatch(r'[A-Za-z_]\w*', rest):
            if rest in autoloads:
                problems.append(f'{skill}/{rel}: autoload {rest} is also declared by {autoloads[rest][0]}')
            autoloads[rest] = (f'{skill}/{rel}', res)
        elif word == 'runnable' and dest.suffix == '.tscn':
            n = re.fullmatch(r'frames=(\d+)', rest.strip()) if rest.strip() else None
            if rest.strip() and not n:
                problems.append(f'{skill}/{rel}: bad directive {d!r} (runnable [frames=N])')
                continue
            scenes.append((skill, rel, res, int(n.group(1)) if n else frames_default))
        elif word == 'run-script' and dest.suffix == '.gd':
            opts, _, argtext = rest.partition('--')
            e = re.fullmatch(r'\s*(?:expect=(\d+))?\s*', opts)
            if not e:
                problems.append(f'{skill}/{rel}: bad directive {d!r} (run-script [expect=N] [-- ARG...])')
                continue
            args = []
            for a in argtext.split():
                near = dest.parent / a
                args.append(f'{res.rsplit("/", 1)[0]}/{a}' if near.exists() else a)
            scripts_to_run.append((skill, rel, res, int(e.group(1) or 0), args))
        else:
            problems.append(f'{skill}/{rel}: unknown or misplaced directive {d!r}')
    if skip:
        continue
    if dest.suffix == '.gd':
        for name in CLASS_NAME.findall(text):
            if name in class_names:
                problems.append(f'{skill}/{rel}: class_name {name} is also declared by {class_names[name]}')
            class_names[name] = f'{skill}/{rel}'
    to_load.append(res)
for name in sorted(set(autoloads) & set(class_names)):
    problems.append(f'{autoloads[name][0]}: autoload {name} has the name of class_name in {class_names[name]}')

# untyped_declaration as an error, the setting godot-new-project gives a new project: a shipped
# file must load there, and an untyped one does not (a `for` over an untyped Array included).
proj_lines = ['config_version=5', '', '[application]', '', 'config/name="GodotCheck"',
              f'config/features=PackedStringArray("{feature}")', '',
              '[debug]', '', 'gdscript/warnings/untyped_declaration=2', '']
if autoloads:
    proj_lines += ['[autoload]', ''] + [f'{n}="*{res}"' for n, (_, res) in sorted(autoloads.items())] + ['']
(project / 'project.godot').write_text('\n'.join(proj_lines), encoding='utf-8')
helper = project / '_godot_check'
helper.mkdir()
(helper / 'load.txt').write_text('\n'.join(to_load) + '\n', encoding='utf-8')
(helper / 'loader.gd').write_text('''extends SceneTree
# Generated by tools/godot-check.sh: load every listed file, report each, then a sentinel.

class Tap extends Logger:
	var lines: PackedStringArray = []
	var mutex := Mutex.new()

	func _log_error(function: String, file: String, line: int, code: String, rationale: String,
			_editor_notify: bool, error_type: int, _backtraces: Array[ScriptBacktrace]) -> void:
		var kind: String = ["ERROR", "WARNING", "SCRIPT ERROR", "SHADER ERROR"][error_type] if error_type < 4 else "ERROR"
		mutex.lock()
		lines.append("%s: %s (%s:%d %s)" % [kind, rationale if not rationale.is_empty() else code, file, line, function])
		mutex.unlock()

	func take() -> PackedStringArray:
		mutex.lock()
		var out := lines.duplicate()
		lines.clear()
		mutex.unlock()
		return out


func _initialize() -> void:
	var tap := Tap.new()
	OS.add_logger(tap)
	var paths := FileAccess.get_file_as_string("res://_godot_check/load.txt").split("\\n", false)
	var bad := 0
	for path in paths:
		tap.take()
		var note := ""
		var res: Resource = ResourceLoader.load(path)
		if res == null:
			note = "load() returned null"
		elif res is PackedScene:
			var node: Node = (res as PackedScene).instantiate()
			if node == null:
				note = "instantiate() returned null"
			else:
				node.free()
		elif res is Shader:
			# load() alone does not compile a shader nothing uses; asking for its uniforms does
			var _uniforms: Array = (res as Shader).get_shader_uniform_list()
		var errors := tap.take()
		if note.is_empty() and errors.is_empty():
			print("GODOT_CHECK OK ", path)
		else:
			bad += 1
			print("GODOT_CHECK BAD ", path, " :: ", note, " :: ", " || ".join(errors))
	OS.remove_logger(tap)
	print("GODOT_CHECK_LOADER_DONE files=%d bad=%d" % [paths.size(), bad])
	quit(0)
''', encoding='utf-8')
(helper / 'scene_runner.gd').write_text('''extends SceneTree
# Generated by tools/godot-check.sh: run one scene for N frames, then a sentinel.

func _initialize() -> void:
	var args := OS.get_cmdline_user_args()
	var path: String = args[0]
	var frames := int(args[1])
	var packed: PackedScene = load(path) as PackedScene
	if packed == null:
		print("GODOT_CHECK_SCENE_NOT_LOADED ", path)
		quit(0)
		return
	var node: Node = packed.instantiate()
	root.add_child(node)
	current_scene = node
	for i in frames:
		await process_frame
	print("GODOT_CHECK_SCENE_DONE ", path, " frames=", frames)
	quit(0)
''', encoding='utf-8')

n_by_type = {}
for res in to_load:
    n_by_type[pathlib.PurePosixPath(res).suffix] = n_by_type.get(pathlib.PurePosixPath(res).suffix, 0) + 1
say(f'godot-check: {version}; {len(files)} files copied from {len(skills_with_files)} skills into {project}')
say(f'godot-check: {len(to_load)} to load ({", ".join(f"{n} {t}" for t, n in sorted(n_by_type.items())) or "none"}), '
    f'{len(autoloads)} autoloads, {len(class_names)} class_name, {len(scenes)} runnable scenes, '
    f'{len(scripts_to_run)} scripts to run, {len(skipped)} skipped')
for s in skipped:
    say(f'SKIP {s}')
for s in skipped_names:
    say(f'NOT COPIED {s} (a project.godot or export_presets.cfg is not loadable here)')


def judge(label, out):
    for line in marker_lines(out):
        problems.append(f'{label}: {shown(line)}')


# 4. import
code, out, took = run(['--import'], timeout)
if code is None:
    verdict('UNVERIFIED', f'--import timed out after {timeout}s', 3)
if code != 0:
    verdict('UNVERIFIED', f'--import exited {code}: {" / ".join(out.strip().splitlines()[-3:])}', 3)
if not (project / '.godot' / 'global_script_class_cache.cfg').is_file():
    verdict('UNVERIFIED', '--import left no .godot/global_script_class_cache.cfg; the editor did not scan the project', 3)
judge('import', out)
say(f'godot-check: import {took:.1f}s')

# 5. load everything
code, out, took = run(['--quit-after', '1000', '-s', 'res://_godot_check/loader.gd'], timeout)
if code is None:
    verdict('UNVERIFIED', f'the loader timed out after {timeout}s', 3)
done = re.search(r'^GODOT_CHECK_LOADER_DONE files=(\d+) bad=(\d+)$', out, re.M)
reported = re.findall(r'^GODOT_CHECK (OK|BAD) (\S+)', out, re.M)
if not done or int(done.group(1)) != len(to_load) or len(reported) != len(to_load):
    verdict('UNVERIFIED', f'the loader gave no complete report (exit {code}; {len(reported)} of {len(to_load)} files '
            f'reported; sentinel {"seen" if done else "missing"}): {" / ".join(marker_lines(out)[:3])}', 3)
for m in re.finditer(r'^GODOT_CHECK BAD (\S+) :: (.*?) :: (.*)$', out, re.M):
    why = '; '.join(x for x in (m.group(2).strip(), m.group(3).strip()) if x)
    problems.append(f'load {shown(m.group(1))}: {shown(why)}')
if not re.search(r'^GODOT_CHECK BAD', out, re.M):
    judge('load', out)          # an error outside any file's load (an autoload at startup, say)
if code < 0:
    problems.append(f'load: the loader exited {code}, killed by a signal (a crash, after its sentinel)')
say(f'godot-check: loaded {len(to_load)} files in {took:.1f}s, {int(done.group(2))} bad')

# 6. runnable scenes and scripts
for skill, rel, res, n in scenes:
    code, out, took = run(['--quit-after', str(n + 600), '-s', 'res://_godot_check/scene_runner.gd', '--', res, str(n)],
                          timeout)
    label = f'run {skill}/{rel}'
    if code is None:
        verdict('UNVERIFIED', f'{label} timed out after {timeout}s', 3)
    judge(label, out)
    if code < 0:
        problems.append(f'{label}: exit {code}, killed by a signal (a crash; at quit when the sentinel came)')
    if re.search(rf'^GODOT_CHECK_SCENE_NOT_LOADED ', out, re.M):
        problems.append(f'{label}: the scene did not load as a PackedScene')
    elif not re.search(rf'^GODOT_CHECK_SCENE_DONE {re.escape(res)} frames={n}$', out, re.M):
        problems.append(f'{label}: the run ended (exit {code}) before {n} frames; a runnable scene must not quit the tree')
    else:
        say(f'godot-check: ran {skill}/{rel} for {n} frames in {took:.1f}s, {len(marker_lines(out))} marker lines')
for skill, rel, res, expect, args in scripts_to_run:
    code, out, took = run(['-s', res] + (['--'] + args if args else []), timeout)
    label = f'run-script {skill}/{rel}'
    if code is None:
        problems.append(f'{label}: did not quit within {timeout}s (an error before quit(), or no quit())')
        continue
    if code != expect:
        problems.append(f'{label}: exit {code}, expected {expect}')
    if expect == 0:
        judge(label, out)
    say(f'godot-check: {label} exit {code} in {took:.1f}s')

for p in problems:
    say(f'FAIL {p}')
summary = (f'{len(to_load)} files loaded ({", ".join(f"{n} {t}" for t, n in sorted(n_by_type.items())) or "none"}) '
           f'from {len(skills_with_files)} skills, {len(autoloads)} autoloads, {len(class_names)} class_name, '
           f'{len(scenes)} scenes run, {len(scripts_to_run)} scripts run, {len(skipped)} skipped; Godot {version}')
if problems:
    verdict('FAIL', f'{len(problems)} problem{"s" if len(problems) != 1 else ""}; {summary}', 2)
verdict('PASS', summary, 0)
PY

python3 -B "$DRIVER" "$GODOT" "$SKILLS" "$WORK" "$TIMEOUT" "$FRAMES"
exit $?
