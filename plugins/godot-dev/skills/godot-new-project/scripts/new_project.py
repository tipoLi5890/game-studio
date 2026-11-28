#!/usr/bin/env python3
"""new_project.py — write a minimal Godot project, import it in place, and check that it is sound.

  new_project.py create DIR [--name "Courier Run"] [--renderer forward_plus|mobile|gl_compatibility]
                            [--root Node2D|Node3D|Control] [--no-strict] [--no-input]
                            [--features MAJOR.MINOR] [--godot PATH | --no-godot]
  new_project.py check DIR [--godot PATH] [--frames 30]
  new_project.py --selftest [--no-godot]

create  writes project.godot from templates/project.godot (the engine's own header, config_version=5,
        the name, the main scene, config/features with the engine's MAJOR.MINOR, untyped
        declarations as errors, a WASD/arrow/space/E input map, the renderer), main/main.tscn and
        main/main.gd (prints MAIN_READY), icon.svg, .gitignore and .gitattributes from the
        templates, then runs `check` on it unless --no-godot. DIR must be empty or absent and must
        not be inside a folder holding .claude-plugin (a plugin or this repository).
check   no Godot first: project.godot has config_version=5 and a main scene, .gitignore ignores
        .godot/ and does not ignore *.uid or *.import. Then `--import`, and an outside `-s` script
        that reads the settings back, presses every mapped key through InputMap.event_is_action(),
        and runs the main scene for --frames frames. Then every .gd and .gdshader has its .uid
        and every asset its .import; in a git work tree, `git check-ignore` agrees.
        Fails on any SCRIPT ERROR / SHADER ERROR / ERROR / WARNING line, a crash, or a CHECK FAIL.

Every Godot run is `--headless -l en` under a wall-clock timeout (the scene run also under
--quit-after). Exit codes: 0 pass · 2 the check ran and failed · 3 nothing verified (no binary:
--godot PATH or GODOT_BIN; a timeout; no sentinel) · 1 usage or refused.
`--selftest` creates projects in a temp folder and checks them (a `godot` row); `--selftest
--no-godot` runs the writing, refusal and static cases only (a standard-library row).
"""
import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile

TOOL = "new_project"
HERE = os.path.dirname(os.path.abspath(__file__))
TEMPLATES = os.path.join(os.path.dirname(HERE), "templates")
MARKER = re.compile(r"^\s*(SCRIPT ERROR:|SHADER ERROR:|ERROR:|WARNING:)|handle_crash:|Program crashed with signal")
ANSI = re.compile(r"\x1b\[[0-9;]*m")
SECTION = re.compile(r"^\[([^\]]+)\]\s*$")
KEY = re.compile(r"^([A-Za-z0-9_/.\-]+)\s*=\s*(.*)$")
RENDERERS = ("forward_plus", "mobile", "gl_compatibility")
ROOTS = ("Node2D", "Node3D", "Control")
# Assets whose import writes an .import file beside them (images, audio, glTF, fonts). Not listed:
# formats whose import depends on an editor setting or an outside tool (.blend, .fbx).
ASSET_EXT = (".png", ".jpg", ".jpeg", ".webp", ".svg", ".tga", ".bmp", ".wav", ".ogg", ".mp3", ".glb",
             ".gltf", ".ttf", ".otf")
SENTINEL = "NEW_PROJECT_CHECK_DONE"

MAIN_GD = """extends {root}
## The main scene's script. Replace the body with the game's own; keep a ready line until
## another check proves the project boots.


func _ready() -> void:
	print("MAIN_READY")
"""

MAIN_TSCN = """[gd_scene format=3]

[ext_resource type="Script" path="res://main/main.gd" id="1_main"]

[node name="Main" type="{root}"]
script = ExtResource("1_main")
"""

ICON_SVG = ('<svg xmlns="http://www.w3.org/2000/svg" width="128" height="128" viewBox="0 0 128 128">'
            '<rect x="8" y="8" width="112" height="112" rx="16" fill="#2f4f6f"/>'
            '<path d="M30 40h68l-10-14H40z" fill="#e0b07a"/><rect x="30" y="40" width="68" height="56" '
            'fill="#c8945a"/><rect x="58" y="40" width="12" height="56" fill="#8a5a2e"/></svg>\n')

CHECK_GD = """extends SceneTree
## new_project.py's check, run with -s from outside the project: settings read back, every mapped
## key pressed through the input map, the main scene run for a number of frames.

const SENTINEL := "%s"
const KEYS: Array[String] = [
	"application/config/name",
	"application/run/main_scene",
	"application/config/features",
	"application/config/icon",
	"rendering/renderer/rendering_method",
	"rendering/renderer/rendering_method.mobile",
	"rendering/renderer/rendering_method.web",
	"debug/gdscript/warnings/untyped_declaration",
]

var _frames_left: int = 30
var _failures: int = 0
var _running: bool = false
var _done: bool = false


func _fail(text: String) -> void:
	_failures += 1
	print("CHECK FAIL ", text)


func _initialize() -> void:
	for arg: String in OS.get_cmdline_user_args():
		if arg.begins_with("--frames="):
			_frames_left = maxi(1, arg.trim_prefix("--frames=").to_int())
	for key: String in KEYS:
		print("CHECK SETTING ", key, " = ", var_to_str(ProjectSettings.get_setting(key, null)))
	for action: StringName in InputMap.get_actions():
		if String(action).begins_with("ui_"):
			continue
		var keys: PackedStringArray = []
		for event: InputEvent in InputMap.action_get_events(action):
			var key := event as InputEventKey
			if key == null:
				keys.append(event.get_class())
				continue
			var press := InputEventKey.new()
			press.physical_keycode = key.physical_keycode
			press.keycode = key.keycode
			press.pressed = true
			if not InputMap.event_is_action(press, action):
				_fail("pressing %%s does not trigger %%s" %% [key.as_text(), action])
			var code: Key = key.physical_keycode if key.physical_keycode != KEY_NONE else key.keycode
			keys.append(OS.get_keycode_string(code))
		print("CHECK INPUT ", action, " = ", ",".join(keys))
	var main_scene: String = ProjectSettings.get_setting("application/run/main_scene", "")
	if main_scene.is_empty():
		_fail("application/run/main_scene is not set")
	elif not ResourceLoader.exists(main_scene):
		_fail("the main scene %%s does not exist" %% main_scene)
	elif change_scene_to_file(main_scene) != OK:
		_fail("change_scene_to_file(%%s) did not start" %% main_scene)
	else:
		_running = true


func _process(_delta: float) -> bool:
	if _done:
		return false
	if _running:
		_frames_left -= 1
		if _frames_left > 0:
			return false
		if current_scene == null:
			_fail("the main scene did not become the current scene")
		else:
			print("CHECK SCENE ", current_scene.scene_file_path, " root=", current_scene.get_class())
	_done = true
	print("%%s failures=%%d" %% [SENTINEL, _failures])
	quit(0 if _failures == 0 else 2)
	return false
""" % SENTINEL


class UsageParser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        print(f"{TOOL}: usage: {message}", file=sys.stderr)
        sys.exit(1)


class Refused(Exception):
    pass


# ---------------------------------------------------------------- files


def parse_cfg(text):
    """{section: {key: raw value}}; keys before the first section go under ""; values may span lines."""
    out, current, pending = {"": {}}, "", None
    for raw in text.splitlines():
        if pending is not None:
            pending[1] += "\n" + raw
            if pending[1].count("{") <= pending[1].count("}") and pending[1].count("[") <= pending[1].count("]"):
                out[current][pending[0]] = pending[1].strip()
                pending = None
            continue
        line = raw.strip()
        if not line or line.startswith(";") or line.startswith("#"):
            continue
        m = SECTION.match(line)
        if m:
            current = m.group(1)
            out.setdefault(current, {})
            continue
        m = KEY.match(line)
        if m:
            value = m.group(2)
            if value.count("{") > value.count("}") or value.count("[") > value.count("]"):
                pending = [m.group(1), value]
            else:
                out[current][m.group(1)] = value.strip()
    return out


def drop_section(text, name):
    lines, out, skipping = text.split("\n"), [], False
    for line in lines:
        m = SECTION.match(line.strip())
        if m:
            skipping = m.group(1) == name
        if not skipping:
            out.append(line)
    return "\n".join(out).replace("\n\n\n", "\n\n")


def replace_once(text, old, new):
    if text.count(old) != 1:
        raise RuntimeError(f"templates/project.godot no longer holds {old!r} exactly once")
    return text.replace(old, new)


def project_text(name, renderer, strict, with_input, features):
    text = open(os.path.join(TEMPLATES, "project.godot"), encoding="utf-8").read()
    text = replace_once(text, 'config/name="Courier Run"', f'config/name="{name}"')
    extra = (f'\nconfig/features=PackedStringArray("{features}")' if features else "") + '\nconfig/icon="res://icon.svg"'
    text = replace_once(text, 'run/main_scene="res://main/main.tscn"', 'run/main_scene="res://main/main.tscn"' + extra)
    method = 'renderer/rendering_method="forward_plus"'
    if renderer == "gl_compatibility":
        text = replace_once(text, method, 'renderer/rendering_method="gl_compatibility"\n'
                                          'renderer/rendering_method.mobile="gl_compatibility"')
    else:
        text = replace_once(text, method, f'renderer/rendering_method="{renderer}"')
    if not strict:
        text = drop_section(text, "debug")
    if not with_input:
        text = drop_section(text, "input")
    return text


def ignore_text(template):
    text = open(os.path.join(TEMPLATES, template), encoding="utf-8").read()
    lines = text.split("\n")
    while lines and (lines[0].startswith("# Copy to the project root") or not lines[0].strip()):
        lines.pop(0)
    return "\n".join(lines)


def inside_plugin(path):
    p = os.path.abspath(path)
    while True:
        if os.path.isdir(os.path.join(p, ".claude-plugin")):
            return p
        parent = os.path.dirname(p)
        if parent == p:
            return None
        p = parent


def write_project(a):
    """Write the skeleton; returns the files written. Raises Refused."""
    if not a.name or any(c in a.name for c in '"\\\n'):
        raise Refused(f"--name {a.name!r}: give a name without quotes, backslashes or line breaks")
    if a.features and not re.fullmatch(r"\d+\.\d+", a.features):
        raise Refused(f"--features {a.features!r}: give the engine's MAJOR.MINOR, as in the first field of --version")
    owner = inside_plugin(a.dir)
    if owner:
        raise Refused(f"{a.dir} is inside {owner}, which holds .claude-plugin: create the project outside "
                      "the plugin and the repository (Godot would treat it as the repository's project)")
    if os.path.exists(a.dir) and (not os.path.isdir(a.dir) or os.listdir(a.dir)):
        raise Refused(f"{a.dir} exists and is not an empty folder")
    files = {
        "project.godot": project_text(a.name, a.renderer, not a.no_strict, not a.no_input, a.features),
        "main/main.gd": MAIN_GD.format(root=a.root),
        "main/main.tscn": MAIN_TSCN.format(root=a.root),
        "icon.svg": ICON_SVG,
        ".gitignore": ignore_text("gitignore"),
        ".gitattributes": ignore_text("gitattributes"),
    }
    for rel, text in files.items():
        path = os.path.join(a.dir, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
    return list(files)


# ---------------------------------------------------------------- Godot


def resolve_godot(flag):
    path = flag or os.environ.get("GODOT_BIN") or ""
    if path.rstrip("/").endswith(".app") and os.path.isdir(path):
        path = os.path.join(path.rstrip("/"), "Contents", "MacOS", "Godot")
    return path


def find_godot(flag):
    godot = resolve_godot(flag)
    if not godot:
        print(f"{TOOL}: UNVERIFIED no Godot binary: pass --godot PATH or set GODOT_BIN")
        return None
    if not (os.path.isfile(godot) or shutil.which(godot)):
        print(f"{TOOL}: UNVERIFIED {godot} is not an executable")
        return None
    return godot


def godot_run(cmd, timeout):
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=timeout)
        return r.returncode, ANSI.sub("", (r.stdout + b"\n" + r.stderr).decode("utf-8", "replace"))
    except subprocess.TimeoutExpired as e:
        return None, ANSI.sub("", ((e.stdout or b"") + b"\n" + (e.stderr or b"")).decode("utf-8", "replace"))


def marker_lines(text):
    lines, out = text.splitlines(), []
    for i, line in enumerate(lines):
        if MARKER.search(line):
            nxt = lines[i + 1].strip() if i + 1 < len(lines) and lines[i + 1].strip().startswith("at:") else ""
            item = line.strip() + (f" ({nxt})" if nxt else "")
            if item not in out:
                out.append(item)
    return out


def engine_minor(godot, timeout):
    code, text = godot_run([godot, "--headless", "--version"], timeout)
    for line in text.splitlines():
        m = re.match(r"^\s*(\d+)\.(\d+)\.", line)
        if m:
            return f"{m.group(1)}.{m.group(2)}"
    return None


# ---------------------------------------------------------------- check


def static_check(project):
    """The checks that need no Godot; a list of failure texts."""
    fails = []
    cfg = parse_cfg(open(os.path.join(project, "project.godot"), encoding="utf-8").read())
    if cfg.get("", {}).get("config_version") != "5":
        fails.append("project.godot: config_version is not 5 (a Godot 3 project, or no header)")
    if not cfg.get("application", {}).get("run/main_scene"):
        fails.append("project.godot: [application] has no run/main_scene; a plain run opens nothing")
    ignore = os.path.join(project, ".gitignore")
    if not os.path.isfile(ignore):
        fails.append(".gitignore: missing; .godot/ would be committed")
    else:
        rules = [ln.strip() for ln in open(ignore, encoding="utf-8").read().splitlines()
                 if ln.strip() and not ln.strip().startswith("#")]
        if not any(r.strip("/") == ".godot" for r in rules):
            fails.append(".gitignore: no .godot/ line; the editor's cache would be committed")
        for r in rules:
            if re.search(r"\*\.(uid|import)$", r):
                fails.append(f".gitignore: {r!r} ignores files the project needs: commit every .uid and .import")
    return fails


def generated_gaps(project):
    """.uid beside every script and shader, .import beside every asset (outside .godot/ and addons/)."""
    gaps = []
    for root, dirs, files in os.walk(project):
        dirs[:] = [d for d in dirs if not d.startswith(".") and not (root == project and d == "addons")]
        if ".gdignore" in files:
            dirs[:] = []
            continue
        for f in files:
            path = os.path.join(root, f)
            rel = os.path.relpath(path, project)
            low = f.lower()
            if low.endswith((".gd", ".gdshader")) and not os.path.isfile(path + ".uid"):
                gaps.append(f"no {rel}.uid beside the script: the import did not reach it")
            if low.endswith(ASSET_EXT) and not os.path.isfile(path + ".import"):
                gaps.append(f"no {rel}.import beside the asset: the import did not reach it")
    return gaps


def git_check(project):
    """None when the project is not in a git work tree, else (lines, fails)."""
    if not shutil.which("git"):
        return None
    r = subprocess.run(["git", "-C", project, "rev-parse", "--is-inside-work-tree"], capture_output=True, text=True)
    if r.returncode != 0 or r.stdout.strip() != "true":
        return None
    keep = []
    for root, dirs, files in os.walk(project):
        dirs[:] = [d for d in dirs if d not in (".git", ".godot")]
        keep += [os.path.relpath(os.path.join(root, f), project) for f in files if f.endswith((".uid", ".import"))]
    lines, fails = [], []
    cache = os.path.join(".godot", "uid_cache.bin")
    r = subprocess.run(["git", "-C", project, "check-ignore", "--no-index", "-q", cache], capture_output=True)
    if r.returncode == 0:
        lines.append("git: .godot/ is ignored")
    else:
        fails.append("git: .godot/ is not ignored here; the editor's cache would be committed")
    if keep:
        r = subprocess.run(["git", "-C", project, "check-ignore", "--no-index", "--stdin"], input="\n".join(keep),
                           capture_output=True, text=True)
        ignored = [p for p in r.stdout.splitlines() if p.strip()]
        for p in ignored:
            fails.append(f"git: {p} is ignored; commit every .uid and .import file")
        if not ignored:
            lines.append(f"git: {len(keep)} .uid/.import files are not ignored")
    return lines, fails


def cmd_check(a):
    project = os.path.abspath(a.dir)
    if not os.path.isfile(os.path.join(project, "project.godot")):
        print(f"{TOOL}: refused: {a.dir} has no project.godot", file=sys.stderr)
        return 1
    owner = inside_plugin(project)
    if owner:
        print(f"{TOOL}: refused: {a.dir} is inside {owner}, which holds .claude-plugin; never import a project "
              "rooted inside a plugin or the repository", file=sys.stderr)
        return 1
    fails = static_check(project)
    for f in fails:
        print(f"FAIL {f}")
    if fails:
        print(f"{TOOL}: FAIL {len(fails)} problem(s) before Godot ran")
        return 2
    godot = find_godot(a.godot)
    if not godot:
        return 3
    code, text = godot_run([godot, "--headless", "-l", "en", "--path", project, "--import"], a.timeout)
    if code is None:
        print(f"{TOOL}: UNVERIFIED --import did not finish within {a.timeout:g}s")
        return 3
    marks = marker_lines(text)
    crashed = code < 0 or "handle_crash:" in text
    if not os.path.isdir(os.path.join(project, ".godot")):
        print(f"{TOOL}: UNVERIFIED --import exited {code} and left no .godot/")
        return 3
    tmp = tempfile.mkdtemp(prefix="new-project-check-")
    try:
        script = os.path.join(tmp, "new_project_check.gd")
        with open(script, "w", encoding="utf-8") as fh:
            fh.write(CHECK_GD)
        code2, text2 = godot_run([godot, "--headless", "-l", "en", "--path", project, "--quit-after",
                                  str(a.frames + 600), "-s", script, "--", f"--frames={a.frames}"], a.timeout)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    for line in text2.splitlines():
        if line.startswith(("CHECK SETTING ", "CHECK INPUT ", "CHECK SCENE ", "MAIN_READY")):
            print(line)
    marks += [m for m in marker_lines(text2) if m not in marks]
    crashed = crashed or (code2 is not None and code2 < 0) or "handle_crash:" in text2
    fails = [ln[len("CHECK FAIL "):] for ln in text2.splitlines() if ln.startswith("CHECK FAIL ")]
    done = re.search(rf"^{SENTINEL} failures=(\d+)", text2, re.M)
    fails += [m for m in generated_gaps(project)]
    g = git_check(project)
    if g is None:
        print("NOTE not a git work tree: the ignore rules were read from .gitignore only")
    else:
        for line in g[0]:
            print(line)
        fails += g[1]
    for m in marks:
        print(f"MARKER {m}")
    for f in fails:
        print(f"FAIL {f}")
    if marks or crashed or fails:
        why = ", ".join(w for w, on in (("a crash", crashed), (f"{len(marks)} marker line(s)", marks),
                                         (f"{len(fails)} failed check(s)", fails)) if on)
        print(f"{TOOL}: FAIL {why}")
        return 2
    if code2 is None or not done:
        print(f"{TOOL}: UNVERIFIED the check run printed no {SENTINEL} line"
              + (f" within {a.timeout:g}s" if code2 is None else ""))
        return 3
    print(f"{TOOL}: PASS imported clean, settings read back, input map resolves, main scene ran {a.frames} frames")
    return 0


def cmd_create(a):
    godot = None
    if not a.no_godot:
        godot = find_godot(a.godot)
        if godot and not a.features:
            a.features = engine_minor(godot, a.timeout)
    try:
        files = write_project(a)
    except Refused as e:
        print(f"{TOOL}: refused: {e}", file=sys.stderr)
        return 1
    except RuntimeError as e:
        print(f"{TOOL}: UNVERIFIED {e}")
        return 3
    for rel in files:
        print(f"WROTE {os.path.join(a.dir, rel)}")
    if not a.features:
        print("NOTE config/features left out: the editor writes it on its first save; --features MAJOR.MINOR pins it")
    if a.no_godot:
        print(f"{TOOL}: NOT CHECKED --no-godot: run `new_project.py check {a.dir}` with a Godot binary")
        return 0
    if not godot:
        print(f"{TOOL}: UNVERIFIED wrote the project but could not import it")
        return 3
    a.godot = godot
    return cmd_check(a)


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] in (["selftest"], ["--selftest"]):
        return selftest(godot_cases="--no-godot" not in argv[1:])
    ap = UsageParser(prog="new_project.py", description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True, parser_class=UsageParser)
    p_create = sub.add_parser("create", help="write a project skeleton, then check it")
    p_create.add_argument("dir")
    p_create.add_argument("--name", default="Courier Run", help="application/config/name")
    p_create.add_argument("--renderer", choices=RENDERERS, default="forward_plus")
    p_create.add_argument("--root", choices=ROOTS, default="Node2D", help="the main scene's root type")
    p_create.add_argument("--no-strict", action="store_true", help="leave untyped declarations as the default")
    p_create.add_argument("--no-input", action="store_true", help="no input map")
    p_create.add_argument("--features", metavar="MAJOR.MINOR", help="config/features (default: from --version)")
    p_create.add_argument("--no-godot", action="store_true", help="write only; no import, no check")
    p_check = sub.add_parser("check", help="import a project in place and check it")
    p_check.add_argument("dir")
    for p in (p_create, p_check):
        p.add_argument("--godot", metavar="PATH", help="the Godot binary (default $GODOT_BIN)")
        p.add_argument("--timeout", type=float, default=180.0, help="wall-clock seconds per Godot run")
        p.add_argument("--frames", type=int, default=30, help="frames the main scene runs (default 30)")
    a = ap.parse_args(argv)
    if a.frames < 1:
        ap.error("--frames must be at least 1")
    return {"create": cmd_create, "check": cmd_check}[a.cmd](a)


# ---------------------------------------------------------------- selftest

KEYCODES = {"move_left": ["65", "4194319"], "move_right": ["68", "4194321"], "move_up": ["87", "4194320"],
            "move_down": ["83", "4194322"], "jump": ["32"], "interact": ["69"]}


def selftest(godot_cases=True):
    import contextlib
    import io
    tmp = tempfile.mkdtemp(prefix="new-project-selftest-")
    name = "GodotNewProjectSelftest"
    results = []

    def call(argv):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            try:
                code = main(argv)
            except SystemExit as e:
                code = e.code
        return code, buf.getvalue()

    def case(label, argv, want, *needles, absent=()):
        code, out = call(argv)
        ok = code == want and all(n in out for n in needles) and not any(n in out for n in absent)
        results.append(ok)
        print(f"{'ok  ' if ok else 'FAIL'} {label}: exit {code} (want {want})")
        if not ok:
            print("     " + out.strip().replace("\n", "\n     "))
        return out

    def path(*parts):
        return os.path.join(tmp, *parts)

    def read(*parts):
        return open(path(*parts), encoding="utf-8").read()

    def edit(rel_dir, rel, old, new):
        p = path(rel_dir, rel)
        text = open(p, encoding="utf-8").read()
        assert old in text, (rel, old)
        with open(p, "w", encoding="utf-8") as fh:
            fh.write(text.replace(old, new))

    # the template itself
    tpl = parse_cfg(open(os.path.join(TEMPLATES, "project.godot"), encoding="utf-8").read())
    codes = {k: re.findall(r'"physical_keycode":(\d+)', v) for k, v in tpl.get("input", {}).items()}
    ok = (tpl[""].get("config_version") == "5" and codes == KEYCODES
          and tpl["application"].get("run/main_scene") == '"res://main/main.tscn"'
          and tpl["debug"].get("gdscript/warnings/untyped_declaration") == "2"
          and all('"device":-1' in v for v in tpl["input"].values()))
    results.append(ok)
    print(f"{'ok  ' if ok else 'FAIL'} templates/project.godot: config_version 5, main scene, strict, input map")

    # writing, refusals and static checks (no Godot)
    base = ["--name", name]
    case("create --no-godot writes the skeleton", ["create", path("plain"), "--no-godot", "--features", "4.7"] + base,
         0, "WROTE", "NOT CHECKED")
    text = read("plain", "project.godot")
    cfg = parse_cfg(text)
    ok = (text.startswith("; Engine configuration file.") and cfg["application"].get("config/name") == f'"{name}"'
          and cfg["application"].get("config/features") == 'PackedStringArray("4.7")'
          and cfg["application"].get("config/icon") == '"res://icon.svg"'
          and cfg["rendering"].get("renderer/rendering_method") == '"forward_plus"'
          and set(cfg["input"]) == set(KEYCODES) and "untyped_declaration=2" in text
          and "extends Node2D" in read("plain", "main", "main.gd") and 'type="Node2D"' in read("plain", "main", "main.tscn")
          and ".godot/" in read("plain", ".gitignore").splitlines() and "Copy to" not in read("plain", ".gitignore")
          and "* text=auto eol=lf" in read("plain", ".gitattributes") and os.path.isfile(path("plain", "icon.svg")))
    results.append(ok)
    print(f"{'ok  ' if ok else 'FAIL'} the written files: header, name, features, icon, renderer, input, strict, ignores")
    case("variants: gl_compatibility, Control root, no strict, no input",
         ["create", path("variant"), "--no-godot", "--renderer", "gl_compatibility", "--root", "Control",
          "--no-strict", "--no-input"] + base, 0, "NOTE config/features left out")
    vtext = read("variant", "project.godot")
    ok = ('rendering_method="gl_compatibility"' in vtext and 'rendering_method.mobile="gl_compatibility"' in vtext
          and "[debug]" not in vtext and "[input]" not in vtext and "config/features" not in vtext
          and "\n\n\n" not in vtext and "extends Control" in read("variant", "main", "main.gd"))
    results.append(ok)
    print(f"{'ok  ' if ok else 'FAIL'} the variant's project.godot has no [debug], no [input], two renderer keys")
    os.makedirs(path("busy"))
    open(path("busy", "notes.txt"), "w").close()
    case("a folder that is not empty is refused", ["create", path("busy"), "--no-godot"], 1, "not an empty folder")
    os.makedirs(path("fakeplugin", ".claude-plugin"))
    case("a folder inside a plugin is refused", ["create", path("fakeplugin", "game"), "--no-godot"], 1,
         "holds .claude-plugin")
    ok = not os.path.exists(path("fakeplugin", "game"))
    results.append(ok)
    print(f"{'ok  ' if ok else 'FAIL'} the refused folder was not created")
    if inside_plugin(HERE):  # a copy of the skill outside its plugin has nothing to refuse here
        case("this skill's own folder is refused", ["create", os.path.join(HERE, "selftest-never"), "--no-godot"],
             1, "holds .claude-plugin")
    case("a name with a quote is refused", ["create", path("quoted"), "--no-godot", "--name", 'Courier "Run"'], 1,
         "without quotes")
    case("an unknown renderer is a usage error", ["create", path("r"), "--renderer", "vulkan"], 1, "invalid choice")
    case("check needs a project.godot", ["check", path("busy")], 1, "has no project.godot")
    shutil.copytree(path("plain"), path("noignore"))
    edit("noignore", ".gitignore", ".godot/\n", "")
    case("a .gitignore without .godot/ fails", ["check", path("noignore"), "--godot", "/nonexistent/godot"], 2,
         "no .godot/ line")
    shutil.copytree(path("plain"), path("uidignore"))
    edit("uidignore", ".gitignore", ".godot/\n", ".godot/\n*.uid\n")
    case("a .gitignore that ignores *.uid fails", ["check", path("uidignore"), "--godot", "/nonexistent/godot"], 2,
         "ignores files the project needs")
    case("a sound project with no binary is unverified", ["check", path("plain"), "--godot", "/nonexistent/godot"], 3,
         "UNVERIFIED")

    if godot_cases:
        godot = resolve_godot(None)
        if not godot or not (os.path.isfile(godot) or shutil.which(godot)):
            print(f"{TOOL}: UNVERIFIED --selftest needs a Godot binary (GODOT_BIN); --no-godot runs the rest")
            shutil.rmtree(tmp, ignore_errors=True)
            return 3
        minor = engine_minor(godot, 60)
        out = case("create imports and checks a new project", ["create", path("courier")] + base, 0,
                   "PASS", "MAIN_READY", 'CHECK SETTING application/config/features = PackedStringArray("%s")' % minor,
                   "CHECK SETTING rendering/renderer/rendering_method = \"forward_plus\"",
                   "CHECK SETTING rendering/renderer/rendering_method.web = \"gl_compatibility\"",
                   "CHECK SETTING debug/gdscript/warnings/untyped_declaration = 2",
                   "CHECK INPUT move_right = D,Right", "CHECK INPUT jump = Space",
                   "CHECK SCENE res://main/main.tscn root=Node2D", "NOTE not a git work tree")
        ok = all(os.path.isfile(path("courier", *p)) for p in
                 (("main", "main.gd.uid"), ("icon.svg.import",), (".godot", "uid_cache.bin")))
        results.append(ok)
        print(f"{'ok  ' if ok else 'FAIL'} the import wrote main/main.gd.uid, icon.svg.import and .godot/")
        case("the variant project checks clean", ["check", path("variant")], 0, "PASS",
             'rendering_method = "gl_compatibility"', 'rendering_method.mobile = "gl_compatibility"',
             "untyped_declaration = 0", "root=Control", absent=("CHECK INPUT move_",))
        case("create --no-godot then git init", ["create", path("gitproj"), "--no-godot"] + base, 0, "WROTE")
        subprocess.run(["git", "-C", path("gitproj"), "init", "-q"], check=True)
        case("check in a git work tree asks git", ["check", path("gitproj")], 0, "git: .godot/ is ignored",
             "git: 2 .uid/.import files are not ignored", "PASS")
        st = subprocess.run(["git", "-C", path("gitproj"), "status", "--porcelain", "--untracked-files=all"],
                            capture_output=True, text=True).stdout.split("\n")
        listed = {ln[3:] for ln in st if ln.strip()}
        ok = ({"main/main.gd.uid", "icon.svg.import", "project.godot", ".gitignore", ".gitattributes"} <= listed
              and not any(p.startswith(".godot") for p in listed))
        results.append(ok)
        print(f"{'ok  ' if ok else 'FAIL'} git status lists the .uid and .import files and nothing under .godot/")
        shutil.copytree(path("plain"), path("untyped"))
        edit("untyped", "main/main.gd", 'func _ready() -> void:', 'var speed = 1\n\n\nfunc _ready() -> void:')
        case("an untyped declaration fails the strict project", ["check", path("untyped")], 2,
             "MARKER SCRIPT ERROR", "has no static type", absent=("MAIN_READY",))
        shutil.copytree(path("plain"), path("baduid"))
        edit("baduid", "main/main.tscn", '[ext_resource type="Script" path', '[ext_resource type="Script" '
             'uid="uid://courierbogus1" path')
        case("a scene with a stale uid fails on the fallback warning", ["check", path("baduid")], 2,
             "MARKER WARNING", "invalid UID", "MAIN_READY")
        shutil.copytree(path("plain"), path("nomain"))
        edit("nomain", "project.godot", "res://main/main.tscn", "res://main/missing.tscn")
        case("a main scene that does not exist fails", ["check", path("nomain")], 2,
             "the main scene res://main/missing.tscn does not exist")
        shutil.copytree(path("plain"), path("missingasset"))
        with open(path("missingasset", "main", "main.tscn"), "a", encoding="utf-8") as fh:
            fh.write('\n[node name="Badge" type="Sprite2D" parent="."]\n')
        edit("missingasset", "main/main.tscn", '[node name="Main"',
             '[ext_resource type="Texture2D" path="res://art/parcel.png" id="2_tex"]\n\n[node name="Main"')
        case("a scene that names a missing file fails", ["check", path("missingasset")], 2, "MARKER ERROR")

    passed = sum(results)
    shutil.rmtree(tmp, ignore_errors=True)
    print(f"selftest: {'PASS' if passed == len(results) else 'FAIL'} {passed}/{len(results)} checks"
          + ("" if godot_cases else " (no Godot)"))
    return 0 if passed == len(results) else 2


if __name__ == "__main__":
    sys.exit(main())
