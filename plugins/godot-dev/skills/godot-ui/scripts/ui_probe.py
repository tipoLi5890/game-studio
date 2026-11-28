#!/usr/bin/env python3
"""ui_probe.py — run a UI scene headless and check what a player would hit: controls off the
screen at a window size, focus a gamepad cannot reach or loses, and keys left untranslated.

  ui_probe.py --project game --scene res://ui/courier_hud.tscn --show HudRoot/PauseMenu \\
      --sizes 1152x648,1920x1080,720x1280 --locales en,fr,ja --pseudo 0.4

It writes a SceneTree probe into a temp folder (never into the project), runs it with
`-s <absolute path>` against the project, and reads its lines:

  RECT <WxH> <path> <x,y,w,h>       (--rects) every visible Control's on-screen rectangle
  TEXT <locale> <path> <text>        (--texts) every Label and Button text, per locale
  FAIL OFFSCREEN <WxH> <path> ...    a visible Control that leaves the visible rect at that size
  FAIL UNTRANSLATED <locale> <path>  a Label or Button whose text is a KEY_LIKE_THIS that the
                                     locale does not translate (auto-translating nodes only)
  FOCUS_ORDER <action>: A > B > ...  the walk from the start control by one action
  FAIL FOCUS_UNREACHABLE <path>      a focusable control no ui_* action leads to from the start
  FAIL FOCUS_LOST <path> <action>    the action left nothing focused

Focus is walked as a graph: from every control reached, each of ui_up, ui_down, ui_left,
ui_right, ui_focus_next and ui_focus_prev is pushed into the viewport as an InputEventAction (the
GUI handles it at once, the same path a gamepad's ui_* events take), at the first size and
locale. The start is --focus-start, else whatever the scene focused itself, else the first
focusable control. Sizes set the root window's size, so what the visible rect becomes follows
the project's display/window/stretch settings; default: the project's viewport size. `--pseudo
R` adds a pass with pseudolocalisation at expansion ratio R (text R times longer), for long
translations. Controls inside a ScrollContainer are not checked for the screen edge.

Run the project's `--import` once first if it uses class_name or imported assets.

Exit codes: 0 every check held · 2 a check failed, or the scene printed an engine or script
error (each on a FAIL line) · 3 nothing verified: no Godot binary, a timeout, no sentinel ·
1 usage, or a failed selftest. `ui_probe.py selftest` (or --selftest) needs GODOT_BIN or --godot:
it builds a project from the skill's templates and resources, imports a CSV and a PO
translation, and checks a passing HUD and menu, the HUD's text switching with the locale, the
top bar following the window edge at two sizes, and three failing scenes (an unreachable button,
a label off the screen, an untranslated key).
"""
import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile

PROBE_GD = r'''extends SceneTree
var args: Dictionary = {}
var scene: Node
var n := 0
var fails := 0
var controls := 0
var focusable_count := 0
const ACTIONS: Array[StringName] = [&"ui_up", &"ui_down", &"ui_left", &"ui_right", &"ui_focus_next", &"ui_focus_prev"]

func _initialize() -> void:
	var user := OS.get_cmdline_user_args()
	for i in range(0, user.size() - 1, 2):
		args[user[i].trim_prefix("--")] = user[i + 1]
	var packed := load(args["scene"]) as PackedScene
	if packed == null:
		print("FAIL LOAD %s did not load as a scene" % args["scene"])
		print("UI_PROBE_DONE sizes=0 locales=0 controls=0 focusable=0 fails=1")
		quit(1)
		return
	scene = packed.instantiate()
	root.add_child.call_deferred(scene)
	process_frame.connect(_tick)

func _sizes() -> Array[Vector2i]:
	var out: Array[Vector2i] = []
	for s in String(args.get("sizes", "")).split(",", false):
		var p := s.split("x")
		out.append(Vector2i(int(p[0]), int(p[1])))
	if out.is_empty():
		out.append(Vector2i(int(ProjectSettings.get_setting("display/window/size/viewport_width")),
			int(ProjectSettings.get_setting("display/window/size/viewport_height"))))
	return out

func _locales() -> PackedStringArray:
	return String(args.get("locales", "")).split(",", false)

func _path(c: Node) -> String:
	return str(scene.get_path_to(c)) if c != scene else "."

func _visible_controls() -> Array[Control]:
	var out: Array[Control] = []
	for c: Control in scene.find_children("*", "Control", true, false):
		if c.is_visible_in_tree():
			out.append(c)
	if scene is Control and (scene as Control).is_visible_in_tree():
		out.push_front(scene as Control)
	return out

func _in_scroll(c: Node) -> bool:
	var p := c.get_parent()
	while p != null and p != scene.get_parent():
		if p is ScrollContainer:
			return true
		p = p.get_parent()
	return false

func _check_layout(size: Vector2i) -> void:
	var vis := root.get_visible_rect().grow(0.5)
	var tag := "%dx%d" % [size.x, size.y]
	for c in _visible_controls():
		var r := c.get_global_transform_with_canvas() * Rect2(Vector2.ZERO, c.size)
		if args.get("rects", "0") == "1":
			print("RECT %s %s %d,%d,%d,%d" % [tag, _path(c), r.position.x, r.position.y, r.size.x, r.size.y])
		if r.get_area() > 0.0 and not _in_scroll(c) and not vis.encloses(r):
			fails += 1
			print("FAIL OFFSCREEN %s %s rect %d,%d,%d,%d visible %d,%d" % [tag, _path(c), r.position.x, r.position.y, r.size.x, r.size.y, vis.size.x, vis.size.y])

func _check_text(locale: String) -> void:
	var key := RegEx.create_from_string("^[A-Z][A-Z0-9_]{2,}$")
	for c in _visible_controls():
		if not (c is Label or c is Button):
			continue
		var text: String = c.get("text")
		if args.get("texts", "0") == "1":
			print("TEXT %s %s %s" % [locale, _path(c), text if c.auto_translate_mode == Node.AUTO_TRANSLATE_MODE_DISABLED else c.atr(text)])
		if c.can_auto_translate() and key.search(text) != null and c.atr(text) == text:
			fails += 1
			print("FAIL UNTRANSLATED %s %s %s" % [locale, _path(c), text])

func _press(action: StringName) -> void:
	var e := InputEventAction.new()
	e.action = action
	e.pressed = true
	root.push_input(e)
	var r := InputEventAction.new()
	r.action = action
	root.push_input(r)

func _check_focus() -> void:
	var all: Array[Control] = []
	for c in _visible_controls():
		if c.focus_mode != Control.FOCUS_NONE:
			all.append(c)
	focusable_count = all.size()
	if all.is_empty():
		print("FOCUS none: no focusable control in the scene")
		return
	var start: Control = root.gui_get_focus_owner()
	if args.has("focus-start"):
		start = scene.get_node_or_null(NodePath(args["focus-start"])) as Control
		if start == null:
			fails += 1
			print("FAIL FOCUS_START %s is not a Control" % args["focus-start"])
			return
	if start == null:
		start = all[0]
	print("FOCUS start %s" % _path(start))
	var seen: Dictionary = {start: true}
	var queue: Array[Control] = [start]
	while not queue.is_empty():
		var c: Control = queue.pop_front()
		for a in ACTIONS:
			c.grab_focus()
			_press(a)
			var to := root.gui_get_focus_owner()
			if to == null:
				fails += 1
				print("FAIL FOCUS_LOST %s %s" % [_path(c), a])
			elif not seen.has(to):
				seen[to] = true
				queue.append(to)
	for c in all:
		if not seen.has(c):
			fails += 1
			print("FAIL FOCUS_UNREACHABLE %s" % _path(c))
	for a: StringName in [&"ui_down", &"ui_right", &"ui_focus_next"]:
		var order: PackedStringArray = [_path(start)]
		start.grab_focus()
		for i in all.size():
			_press(a)
			var to := root.gui_get_focus_owner()
			order.append(_path(to) if to else "(none)")
			if to == start or to == null:
				break
		print("FOCUS_ORDER %s: %s" % [a, " > ".join(order)])

func _tick() -> void:
	n += 1
	if n == 2:
		for p in String(args.get("show", "")).split(",", false):
			var node := scene.get_node_or_null(NodePath(p)) as CanvasItem
			if node == null:
				fails += 1
				print("FAIL SHOW %s is not a CanvasItem in the scene" % p)
			else:
				node.visible = true
	elif n == 4:
		var sizes := _sizes()
		var locales := _locales()
		var first := true
		for size in sizes:
			root.size = size
			await process_frame
			await process_frame
			_check_layout(size)
			if first:
				if not locales.is_empty():
					TranslationServer.set_locale(locales[0])
					await process_frame
				if args.get("focus", "1") == "1":
					_check_focus()
				first = false
		for locale in locales:
			TranslationServer.set_locale(locale)
			await process_frame
			await process_frame
			_check_text(locale)
			_check_layout(sizes[0])
		if args.has("pseudo"):
			ProjectSettings.set_setting("internationalization/pseudolocalization/expansion_ratio", float(args["pseudo"]))
			TranslationServer.pseudolocalization_enabled = true
			TranslationServer.reload_pseudolocalization()
			for size in sizes:
				root.size = size
				await process_frame
				await process_frame
				_check_layout(size)
			TranslationServer.pseudolocalization_enabled = false
		controls = _visible_controls().size()
		print("UI_PROBE_DONE sizes=%d locales=%d controls=%d focusable=%d fails=%d" % [sizes.size(), locales.size(), controls, focusable_count, fails])
		scene.queue_free()
		await process_frame
		quit(0 if fails == 0 else 2)
'''

MARKER = re.compile(r"^\s*(SCRIPT ERROR:|SHADER ERROR:|ERROR:|WARNING:)|handle_crash:|Program crashed with signal")
ANSI = re.compile(r"\x1b\[[0-9;]*m")


class Parser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        print(f"ui_probe: error: {message}", file=sys.stderr)
        sys.exit(1)


def resolve_godot(arg):
    g = arg or os.environ.get("GODOT_BIN")
    if not g:
        return None
    if g.endswith(".app") and os.path.isdir(g):
        g = os.path.join(g, "Contents", "MacOS", "Godot")
    return g


def run_godot(godot, proj, args, timeout):
    try:
        r = subprocess.run([godot, "--headless", "-l", "en", "--path", proj] + args,
                           capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return None, "timeout"
    except OSError as e:
        return None, str(e)
    return r.returncode, ANSI.sub("", r.stdout + "\n" + r.stderr)


def probe(a):
    """(exit code, output lines) of one probe run; prints the report."""
    godot = resolve_godot(a.godot)
    if not godot:
        print("ui_probe: UNVERIFIED no Godot binary: pass --godot PATH or set GODOT_BIN")
        return 3
    if not os.path.isfile(os.path.join(a.project, "project.godot")):
        print(f"ui_probe: UNVERIFIED {a.project} has no project.godot")
        return 3
    for s in (a.sizes.split(",") if a.sizes else []):
        if not re.fullmatch(r"\d+x\d+", s):
            print(f"ui_probe: error: --sizes takes WxH,WxH (got {s!r})", file=sys.stderr)
            return 1
    tmp = tempfile.mkdtemp(prefix="ui_probe_")
    try:
        script = os.path.join(tmp, "ui_probe.gd")
        with open(script, "w") as f:
            f.write(PROBE_GD)
        user = ["--scene", a.scene, "--sizes", a.sizes or "", "--locales", a.locales or "",
                "--show", a.show or "", "--rects", "1" if a.rects else "0", "--texts", "1" if a.texts else "0",
                "--focus", "0" if a.no_focus else "1"]
        if a.focus_start:
            user += ["--focus-start", a.focus_start]
        if a.pseudo is not None:
            user += ["--pseudo", str(a.pseudo)]
        code, text = run_godot(godot, a.project, ["--quit-after", "3000", "-s", script, "--"] + user, a.timeout)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    if code is None:
        print(f"ui_probe: UNVERIFIED Godot did not finish ({text})")
        return 3
    fails = []
    for line in text.splitlines():
        s = line.strip()
        if s.startswith(("RECT ", "TEXT ", "FOCUS")) or s.startswith("FAIL "):
            print(s)
        if s.startswith("FAIL "):
            fails.append(s)
        elif MARKER.search(line):
            fails.append(s)
            print(f"FAIL ENGINE {s}")
    done = re.search(r"UI_PROBE_DONE sizes=(\d+) locales=(\d+) controls=(\d+) focusable=(\d+) fails=(\d+)", text)
    if not done:
        print(text[-2000:])
        print("ui_probe: UNVERIFIED no UI_PROBE_DONE sentinel (the probe did not finish)")
        return 3
    summary = (f"{a.scene}: {done.group(1)} sizes, {done.group(2)} locales, {done.group(3)} controls, "
               f"{done.group(4)} focusable")
    if fails:
        print(f"ui_probe: FAIL {len(fails)} problems in {summary}")
        return 2
    print(f"ui_probe: PASS {summary}")
    return 0


# ---------------------------------------------------------------- selftest

CSV = ("keys,en,fr\nHUD_PARCELS,Parcels: %d,Colis : %d\nHUD_TIME,%d:%02d,%d:%02d\n"
       "MENU_RESUME,Resume,Reprendre\nMENU_OPTIONS,Options,Options\nMENU_QUIT,Quit,Quitter\n")
PO_JA = ('msgid ""\nmsgstr ""\n"Language: ja\\n"\n"Content-Type: text/plain; charset=UTF-8\\n"\n\n'
         'msgid "HUD_PARCELS"\nmsgstr "荷物: %d"\n\nmsgid "HUD_TIME"\nmsgstr "%d:%02d"\n\n'
         'msgid "MENU_RESUME"\nmsgstr "再開"\n\nmsgid "MENU_OPTIONS"\nmsgstr "設定"\n\nmsgid "MENU_QUIT"\nmsgstr "終了"\n')
TRAPPED = '''[gd_scene format=3]

[node name="Trapped" type="VBoxContainer"]
offset_left = 100.0
offset_top = 100.0
offset_right = 300.0
offset_bottom = 300.0

[node name="Resume" type="Button" parent="."]
layout_mode = 2
focus_neighbor_top = NodePath(".")
focus_neighbor_bottom = NodePath(".")
focus_neighbor_left = NodePath(".")
focus_neighbor_right = NodePath(".")
focus_next = NodePath(".")
focus_previous = NodePath(".")
text = "Resume"

[node name="Quit" type="Button" parent="."]
layout_mode = 2
text = "Quit"
'''
OFFSCREEN = '''[gd_scene format=3]

[node name="Hud" type="Control"]
layout_mode = 3
anchors_preset = 15
anchor_right = 1.0
anchor_bottom = 1.0

[node name="Parcels" type="Label" parent="."]
layout_mode = 0
offset_left = 1100.0
offset_top = 20.0
offset_right = 1260.0
offset_bottom = 44.0
text = "Parcels: 0"
'''
UNTRANSLATED = '''[gd_scene format=3]

[node name="Menu" type="VBoxContainer"]
offset_right = 200.0
offset_bottom = 100.0

[node name="Deliver" type="Button" parent="."]
layout_mode = 2
text = "MENU_DELIVER"
'''
PROJECT = '''config_version=5

[application]

config/name="ui_probe_selftest"

[display]

window/stretch/mode="canvas_items"
window/stretch/aspect="expand"
'''


def call(argv):
    try:
        return main(argv)
    except SystemExit as e:
        return e.code


def selftest(godot_arg):
    import contextlib
    import io
    ok = True

    def expect(label, got, want, out=""):
        nonlocal ok
        good = got == want
        ok &= good
        print(f"{'ok  ' if good else 'FAIL'} {label}: exit {got} (want {want})")
        if not good and out:
            print(out)

    def captured(argv):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = call(argv)
        return code, buf.getvalue()

    expect("bad flag", call(["--project", ".", "--scene", "res://x.tscn", "--no-such-flag"]), 1)
    godot = resolve_godot(godot_arg)
    if not godot:
        print("ui_probe selftest: UNVERIFIED no Godot binary (set GODOT_BIN or pass --godot)")
        return 3
    skill = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
    tmp = tempfile.mkdtemp(prefix="g_ui_")
    try:
        proj = os.path.join(tmp, "proj")
        ui = os.path.join(proj, "ui")
        for sub in ("resources", "templates"):
            shutil.copytree(os.path.join(skill, sub), os.path.join(ui, sub),
                            ignore=shutil.ignore_patterns("*.md", "*.uid", "*.import", ".*"))
        os.makedirs(os.path.join(proj, "i18n"))
        open(os.path.join(proj, "project.godot"), "w").write(PROJECT)
        open(os.path.join(proj, "i18n", "courier.csv"), "w").write(CSV)
        open(os.path.join(proj, "i18n", "ja.po"), "w", encoding="utf-8").write(PO_JA)
        for name, body in (("trapped", TRAPPED), ("offscreen", OFFSCREEN), ("untranslated", UNTRANSLATED)):
            open(os.path.join(proj, f"{name}.tscn"), "w").write(body)
        # import first, with no translations listed: listing .translation files that the import
        # has not written yet prints ERROR lines on the first import
        code, text = run_godot(godot, proj, ["--import"], 240)
        if code is None:
            print("ui_probe selftest: UNVERIFIED the import timed out")
            return 3
        made = sorted(f for f in os.listdir(os.path.join(proj, "i18n")) if f.endswith(".translation"))
        good = made == ["courier.en.translation", "courier.fr.translation"] and not MARKER.search(text)
        ok &= good
        print(f"{'ok  ' if good else 'FAIL'} the CSV imports to {made}")
        with open(os.path.join(proj, "project.godot"), "a") as f:
            f.write('\n[internationalization]\n\nlocale/translations=PackedStringArray("res://i18n/courier.en.translation", '
                    '"res://i18n/courier.fr.translation", "res://i18n/ja.po")\n')
        base = ["--godot", godot, "--project", proj]
        code, out = captured(base + ["--scene", "res://ui/templates/courier_hud.tscn", "--show", "HudRoot/PauseMenu",
                                     "--sizes", "1152x648,1600x600", "--locales", "en,fr,ja", "--pseudo", "0.3",
                                     "--rects", "--texts"])
        expect("the HUD and pause menu pass", code, 0, out)
        texts = dict(re.findall(r"^TEXT (\w+) HudRoot/Margin/TopBar/Parcels (.*)$", out, re.M))
        good = texts == {"en": "Parcels: 0", "fr": "Colis : 0", "ja": "荷物: 0"}
        ok &= good
        print(f"{'ok  ' if good else 'FAIL'} the parcels label follows the locale: {texts}")
        good = "FOCUS_ORDER ui_down: HudRoot/PauseMenu/Panel/Menu/Resume > HudRoot/PauseMenu/Panel/Menu/Options > " \
               "HudRoot/PauseMenu/Panel/Menu/Quit > HudRoot/PauseMenu/Panel/Menu/Resume" in out
        ok &= good
        print(f"{'ok  ' if good else 'FAIL'} ui_down walks Resume > Options > Quit and wraps to Resume")
        right = {m[0]: int(m[1]) + int(m[2]) for m in
                 re.findall(r"^RECT (\d+x\d+) HudRoot/Margin/TopBar/Time (-?\d+),-?\d+,(\d+),\d+$", out, re.M)}
        width = {m[0]: int(m[1]) for m in re.findall(r"^RECT (\d+x\d+) HudRoot 0,0,(\d+),\d+$", out, re.M)}
        good = (len(right) == 2 and width.keys() == right.keys() and width["1152x648"] != width["1600x600"]
                and all(width[k] - v == 24 for k, v in right.items()))
        ok &= good
        print(f"{'ok  ' if good else 'FAIL'} the timer's right edge sits 24 px in from the visible edge at both sizes: "
              f"right {right}, visible width {width}")
        code, out = captured(base + ["--scene", "res://trapped.tscn"])
        expect("a button no action reaches fails", code, 2, out)
        good = "FAIL FOCUS_UNREACHABLE Quit" in out
        ok &= good
        print(f"{'ok  ' if good else 'FAIL'} ... and names it")
        code, out = captured(base + ["--scene", "res://offscreen.tscn", "--sizes", "1600x600,1152x648", "--no-focus"])
        expect("a label past the screen edge fails", code, 2, out)
        good = "FAIL OFFSCREEN 1152x648 Parcels" in out and "OFFSCREEN 1600x600" not in out
        ok &= good
        print(f"{'ok  ' if good else 'FAIL'} ... at 1152x648 and not at the wider 1600x600")
        code, out = captured(base + ["--scene", "res://untranslated.tscn", "--locales", "en,fr"])
        expect("an untranslated key fails", code, 2, out)
        good = "FAIL UNTRANSLATED fr Deliver MENU_DELIVER" in out
        ok &= good
        print(f"{'ok  ' if good else 'FAIL'} ... and names the key")
        code, out = captured(base + ["--scene", "res://missing.tscn"])
        expect("a scene that does not load fails", code, 2, out)
        # no translations at all, pseudolocalised: the HUD falls back instead of a format error
        bare = os.path.join(tmp, "bare")
        shutil.copytree(ui, os.path.join(bare, "ui"))
        open(os.path.join(bare, "project.godot"), "w").write(PROJECT.replace("ui_probe_selftest", "ui_probe_selftest_bare"))
        code, out = captured(["--godot", godot, "--project", bare, "--scene", "res://ui/templates/courier_hud.tscn",
                              "--pseudo", "0.5", "--no-focus"])
        expect("the HUD with no translations, pseudolocalised", code, 0, out)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print(f"ui_probe selftest: {'PASS' if ok else 'FAIL'}")
    return 0 if ok else 1


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] in ("selftest", "--selftest"):
        p = Parser(prog="ui_probe.py selftest")
        p.add_argument("--godot", help="the Godot binary (else GODOT_BIN)")
        return selftest(p.parse_args(argv[1:]).godot)
    p = Parser(prog="ui_probe.py", description=__doc__.split("\n")[0])
    p.add_argument("--project", required=True, help="the Godot project folder")
    p.add_argument("--scene", required=True, help="the UI scene, res://...")
    p.add_argument("--sizes", help="window sizes WxH,WxH (default: the project's viewport size)")
    p.add_argument("--locales", help="locales to switch through, e.g. en,fr,ja")
    p.add_argument("--pseudo", type=float, help="also a pass with pseudolocalisation at this expansion ratio")
    p.add_argument("--show", help="node paths (from the scene root) to make visible first, comma-separated")
    p.add_argument("--focus-start", help="the control the focus walk starts from")
    p.add_argument("--no-focus", action="store_true", help="skip the focus walk")
    p.add_argument("--rects", action="store_true", help="print every visible Control's rectangle")
    p.add_argument("--texts", action="store_true", help="print every Label and Button text per locale")
    p.add_argument("--timeout", type=float, default=120.0, help="seconds for the Godot run (default 120)")
    p.add_argument("--godot", help="the Godot binary (else GODOT_BIN)")
    return probe(p.parse_args(argv))


if __name__ == "__main__":
    sys.exit(main())
