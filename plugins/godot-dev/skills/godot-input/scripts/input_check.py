#!/usr/bin/env python3
"""input_check.py — every action name the code reads must exist in the project's InputMap.

Godot resolves action names at the moment a line runs: `Input.is_action_pressed("jmup")` returns
false and prints `ERROR: The InputMap action "jmup" doesn't exist.` only when that line executes,
so a typo in a rarely reached branch survives every load check. This reads a project without
running it: the `[input]` section of project.godot, the actions added at runtime with
`InputMap.add_action()`, and every literal action name in .gd, .tscn and .tres files (calls on
`Input`, `InputMap` and `InputEvent`, `get_axis`/`get_vector`, `action = "..."` in scenes, and
`var action_* = &"..."` defaults such as those of input_reader.gd and virtual_stick.gd).

Findings
  FAIL undefined     a name the code reads that no InputMap defines (exit 2)
  WARN no-events     an action in project.godot with no event that no code presses either
  NOTE unused        an action nothing reads
  NOTE shared-event  one key, button or axis bound to two actions
Engine `ui_*` actions count as defined. Names built at runtime (a variable, a format string) are
counted as dynamic and not checked. `.godot/` and `addons/` are skipped (`--include-addons`).

  input_check.py /path/to/project
  input_check.py . --strict                  # warnings fail too
  input_check.py --selftest                  # lint fixtures, then the resources run in Godot

The selftest also runs this skill's resources/ in a temp project under the Godot in $GODOT_BIN
(or --godot PATH): events are injected headless, and it asserts the action state, the jump
buffer, two broken reading patterns against the reader, the virtual stick, pad devices and a
rebinding round trip saved in one process and loaded in another.

The last line is `input_check: PASS|FAIL|UNVERIFIED ...`.
Exit codes: 0 pass · 2 a finding failed the check · 3 not a project, unreadable, or (selftest)
no Godot binary or no sentinel · 1 usage error or a failed selftest.
"""
import argparse
import difflib
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
RESOURCES = HERE.parent / 'resources'

# The ui_* actions the engine defines in every project (its ProjectSettings defaults).
ENGINE_UI = {
    'ui_accept', 'ui_select', 'ui_cancel', 'ui_focus_next', 'ui_focus_prev', 'ui_focus_mode',
    'ui_left', 'ui_right', 'ui_up', 'ui_down', 'ui_page_up', 'ui_page_down', 'ui_home', 'ui_end',
    'ui_menu', 'ui_cut', 'ui_copy', 'ui_paste', 'ui_undo', 'ui_redo', 'ui_close_dialog',
    'ui_swap_input_direction', 'ui_unicode_start', 'ui_accessibility_drag_and_drop',
    'ui_colorpicker_delete_preset', 'ui_filedialog_delete', 'ui_filedialog_find',
    'ui_filedialog_focus_path', 'ui_filedialog_refresh', 'ui_filedialog_show_hidden',
    'ui_filedialog_up_one_level', 'ui_graph_delete', 'ui_graph_duplicate', 'ui_graph_follow_left',
    'ui_graph_follow_right',
}
ENGINE_UI_PREFIX = 'ui_text_'

READ_CALLS = ('is_action_pressed', 'is_action_just_pressed', 'is_action_just_released',
              'is_action_released', 'is_action', 'get_action_strength', 'get_action_raw_strength',
              'is_action_just_pressed_by_event', 'is_action_just_released_by_event',
              'action_get_events', 'action_add_event', 'action_erase_event', 'action_erase_events',
              'action_has_event', 'action_get_deadzone', 'action_set_deadzone')
PRESS_CALLS = ('action_press', 'action_release')
CALL_RE = re.compile(r'\b(' + '|'.join(READ_CALLS + PRESS_CALLS) + r')\(\s*([&^]?(["\'])([^"\'\n]*)\3)?')
MULTI_RE = re.compile(r'\b(get_axis|get_vector)\(([^)]*)\)')
ADD_RE = re.compile(r'\badd_action\(\s*[&^]?(["\'])([^"\'\n]+)\1')
VAR_RE = re.compile(r'\bvar\s+action_\w*\s*(?::\s*\w+\s*)?:?=\s*[&^]?(["\'])([^"\'\n]+)\1')
SCENE_RE = re.compile(r'^\s*action(?:_\w+)?\s*=\s*[&^]?"([^"\n]+)"')
STRING_RE = re.compile(r'[&^]?(["\'])([^"\'\n]*)\1')
EVENT_RE = re.compile(r'Object\((InputEvent\w+),(.*?)"script":null\)', re.S)


class UsageParser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        self.exit(1, f'{self.prog}: error: {message}\n')


def strip_comment(line):
    """GDScript line without its # comment (a # inside a string stays)."""
    quote = None
    for i, ch in enumerate(line):
        if quote:
            if ch == quote and line[i - 1] != '\\':
                quote = None
        elif ch in '"\'':
            quote = ch
        elif ch == '#':
            return line[:i]
    return line


def parse_input_section(text):
    """{action: [event signature, ...]} from the [input] section of project.godot text."""
    actions, section, current, buf = {}, None, None, []
    for line in text.splitlines():
        if current is None:
            m = re.match(r'^\[([^\]]+)\]\s*$', line)
            if m:
                section = m.group(1)
                continue
            if section != 'input':
                continue
            m = re.match(r'^([^=\s;]+)=(\{.*)$', line)
            if not m:
                continue
            current, buf = m.group(1), [m.group(2)]
        else:
            buf.append(line)
        body = '\n'.join(buf)
        if body.count('{') <= body.count('}'):
            actions[current] = [event_signature(kind, fields) for kind, fields in EVENT_RE.findall(body)]
            current = None
    return actions


def event_signature(kind, fields):
    def field(name):
        m = re.search(r'"' + name + r'":(-?[\d.]+)', fields)
        return m.group(1) if m else ''
    if kind == 'InputEventKey':
        code = field('physical_keycode')
        return f'key physical {code}' if code not in ('', '0') else f'key {field("keycode")}'
    if kind == 'InputEventMouseButton':
        return f'mouse button {field("button_index")}'
    if kind == 'InputEventJoypadButton':
        return f'pad {field("device")} button {field("button_index")}'
    if kind == 'InputEventJoypadMotion':
        value = field('axis_value')
        sign = '-' if value.startswith('-') else '+'
        return f'pad {field("device")} axis {field("axis")}{sign}'
    return kind


def scan_project(root, include_addons=False):
    project = root / 'project.godot'
    text = project.read_text(encoding='utf-8', errors='replace')
    defined = parse_input_section(text)
    runtime, reads, presses, dynamic, files = set(), [], set(), 0, 0
    for path in sorted(root.rglob('*')):
        rel = path.relative_to(root)
        if not path.is_file() or path.suffix not in ('.gd', '.tscn', '.tres'):
            continue
        if any(part.startswith('.') for part in rel.parts) or (not include_addons and rel.parts[0] == 'addons'):
            continue
        files += 1
        for number, raw in enumerate(path.read_text(encoding='utf-8', errors='replace').splitlines(), 1):
            where = f'{rel.as_posix()}:{number}'
            if path.suffix != '.gd':
                m = SCENE_RE.match(raw)
                if m:
                    reads.append((m.group(1), where))
                    presses.add(m.group(1))
                continue
            line = strip_comment(raw)
            for m in ADD_RE.finditer(line):
                runtime.add(m.group(2))
            for m in VAR_RE.finditer(line):
                reads.append((m.group(2), where))
                presses.add(m.group(2))
            for m in CALL_RE.finditer(line):
                if m.group(4) is None:
                    dynamic += 1
                    continue
                reads.append((m.group(4), where))
                if m.group(1) in PRESS_CALLS:
                    presses.add(m.group(4))
            for m in MULTI_RE.finditer(line):
                names = [s.group(2) for s in STRING_RE.finditer(m.group(2))]
                if not names:
                    dynamic += 1
                reads.extend((name, where) for name in names)
    return defined, runtime, reads, presses, dynamic, files


def lint(root, strict=False, include_addons=False):
    """Print the findings and the verdict line; return the exit code."""
    if not (root / 'project.godot').is_file():
        print(f'input_check: UNVERIFIED {root} has no project.godot')
        return 3
    try:
        defined, runtime, reads, presses, dynamic, files = scan_project(root, include_addons)
    except OSError as e:
        print(f'input_check: UNVERIFIED cannot read {root}: {e}')
        return 3
    known = set(defined) | runtime
    undefined = []
    for name, where in reads:
        if name in known or name in ENGINE_UI or name.startswith(ENGINE_UI_PREFIX):
            continue
        guess = difflib.get_close_matches(name, sorted(known), n=1, cutoff=0.6)
        undefined.append(name)
        print(f'FAIL undefined action "{name}" ({where})' + (f': did you mean "{guess[0]}"?' if guess else ''))
    warnings = 0
    read_names = {name for name, _ in reads}
    for action, events in sorted(defined.items()):
        if not events and action not in presses:
            warnings += 1
            print(f'WARN no-events "{action}" has no event in project.godot and no code presses it')
        if action not in read_names:
            print(f'NOTE unused "{action}" is defined but nothing in the project reads it')
    owners = {}
    for action, events in defined.items():
        for sig in events:
            owners.setdefault(sig, []).append(action)
    for sig, names in sorted(owners.items()):
        if len(set(names)) > 1:
            print(f'NOTE shared-event {sig} is bound to {", ".join(sorted(set(names)))}')
    failed = bool(undefined) or (strict and warnings)
    summary = (f'{len(defined)} actions in project.godot, {len(runtime)} added at runtime, '
               f'{len(reads)} references in {files} files ({dynamic} dynamic), '
               f'{len(undefined)} undefined, {warnings} warnings')
    print(f'input_check: {"FAIL" if failed else "PASS"} {summary}')
    return 2 if failed else 0


# ----------------------------------------------------------------------------------- selftest

KEY = ('Object(InputEventKey,"resource_local_to_scene":false,"resource_name":"","device":-1,'
       '"window_id":0,"alt_pressed":false,"shift_pressed":false,"ctrl_pressed":false,'
       '"meta_pressed":false,"pressed":false,"keycode":0,"physical_keycode":{code},"key_label":0,'
       '"unicode":0,"location":0,"echo":false,"script":null)')
PAD = ('Object(InputEventJoypadButton,"resource_local_to_scene":false,"resource_name":"",'
       '"device":-1,"button_index":{button},"pressure":0.0,"pressed":false,"script":null)')
AXIS = ('Object(InputEventJoypadMotion,"resource_local_to_scene":false,"resource_name":"",'
        '"device":-1,"axis":{axis},"axis_value":{value},"script":null)')


def action_block(name, events, deadzone=0.2):
    return f'{name}={{\n"deadzone": {deadzone},\n"events": [' + '\n, '.join(events) + '\n]\n}\n'


def project_text(name, extra=''):
    return ('; Engine configuration file.\n\nconfig_version=5\n\n[application]\n\n'
            f'config/name="{name}"\n\n[input]\n\n'
            + action_block('move_left', [KEY.format(code=65), AXIS.format(axis=0, value=-1.0)])
            + action_block('move_right', [KEY.format(code=68), AXIS.format(axis=0, value=1.0)])
            + action_block('move_up', [KEY.format(code=87), AXIS.format(axis=1, value=-1.0)])
            + action_block('move_down', [KEY.format(code=83), AXIS.format(axis=1, value=1.0)])
            + action_block('jump', [KEY.format(code=32), PAD.format(button=0)])
            + action_block('dash', [KEY.format(code=88)])
            + extra)


TESTS_GD = r'''extends SceneTree
## The godot-input selftest: one phase per run, chosen by the first argument after --.

const InputReader = preload("res://input/input_reader.gd")
const RebindStore = preload("res://input/rebind_store.gd")
const VirtualStick = preload("res://input/virtual_stick.gd")

var checks := 0
var failed := 0


func check(name: String, ok: bool, detail: String = "") -> void:
	checks += 1
	if not ok:
		failed += 1
	print("CHECK %s %s %s" % [name, "ok" if ok else "FAIL", detail])


func finish(phase: String) -> void:
	print("USER_DIR %s" % OS.get_user_data_dir())
	print("INPUT_TESTS_DONE phase=%s checks=%d failed=%d" % [phase, checks, failed])
	quit(1 if failed > 0 else 0)


func key(code: Key, down: bool, echo: bool = false) -> InputEventKey:
	var e := InputEventKey.new()
	e.physical_keycode = code
	e.pressed = down
	e.echo = echo
	return e


func frames(n: int) -> void:
	for i in n:
		await process_frame


func ticks(n: int) -> void:
	for i in n:
		await physics_frame


# Patterns that read the jump. Each counts the jumps it would perform.
class Pattern extends Node:
	var jumps := 0
	var want := false


class PollPhysics extends Pattern:
	func _physics_process(_d: float) -> void:
		if Input.is_action_just_pressed("jump"):
			jumps += 1


class AssignInProcess extends Pattern:
	# want = just_pressed every frame, read by the tick, never cleared
	func _process(_d: float) -> void:
		want = Input.is_action_just_pressed("jump")
	func _physics_process(_d: float) -> void:
		if want:
			jumps += 1


class AssignInProcessCleared extends Pattern:
	# the same, but the tick clears the flag after a jump
	func _process(_d: float) -> void:
		want = Input.is_action_just_pressed("jump")
	func _physics_process(_d: float) -> void:
		if want:
			jumps += 1
			want = false


class TwoReaders extends Pattern:
	# an _unhandled_input handler and a poll in the tick, both jumping
	func _unhandled_input(event: InputEvent) -> void:
		if event.is_action_pressed("jump"):
			jumps += 1
	func _physics_process(_d: float) -> void:
		if Input.is_action_just_pressed("jump"):
			jumps += 1


class HeldOnFloor extends Pattern:
	# jumps whenever the button is down and the body is on the floor; airborne for 6 ticks
	var air := 0
	func _physics_process(_d: float) -> void:
		if air > 0:
			air -= 1
		elif Input.is_action_pressed("jump"):
			jumps += 1
			air = 6


class LandingNaive extends Pattern:
	# jumps on a press only if it is on the floor in that same tick
	var air := 0
	func _physics_process(_d: float) -> void:
		if Input.is_action_just_pressed("jump") and air == 0:
			jumps += 1
		air = maxi(air - 1, 0)


class LandingBuffered extends Pattern:
	var air := 0
	var reader: Node
	func _physics_process(_d: float) -> void:
		if air == 0 and reader.consume_jump():
			jumps += 1
		air = maxi(air - 1, 0)


class ReaderUser extends Pattern:
	var reader: Node
	func _physics_process(_d: float) -> void:
		if reader.consume_jump():
			jumps += 1


func _initialize() -> void:
	var args := OS.get_cmdline_user_args()
	var phase := args[0] if args.size() > 0 else ""
	match phase:
		"timing":
			phase_timing(int(args[1]))
		"buffer":
			phase_buffer()
		"devices":
			phase_devices()
		"save":
			phase_save(args[1])
		"load":
			phase_load(args[1])
		"unknown":
			var typo := "jm" + "up"
			print(Input.is_action_pressed(typo))
			finish(phase)
		_:
			print("unknown phase %s" % phase)
			quit(1)


func phase_timing(fps: int) -> void:
	var reader: Node = InputReader.new()
	root.add_child(reader)
	var user := ReaderUser.new()
	user.reader = reader
	var patterns := {"poll": PollPhysics.new(), "assign": AssignInProcess.new(),
		"assign_cleared": AssignInProcessCleared.new(), "two_readers": TwoReaders.new(),
		"reader": user}
	for p: Node in patterns.values():
		root.add_child(p)
	await frames(5)
	# four taps of three frames, starting on frames of both parities
	for start in [0, 11, 22, 33]:
		Input.parse_input_event(key(KEY_SPACE, true))
		await frames(3)
		Input.parse_input_event(key(KEY_SPACE, false))
		await frames(8 + start % 2)
	# a tap shorter than a frame: down and up before the next flush
	var held := HeldOnFloor.new()
	root.add_child(held)
	Input.parse_input_event(key(KEY_SPACE, true))
	Input.parse_input_event(key(KEY_SPACE, false))
	await frames(12)
	var tap_held := held.jumps
	# one long hold, over many ticks
	Input.parse_input_event(key(KEY_SPACE, true))
	await ticks(40)
	Input.parse_input_event(key(KEY_SPACE, false))
	await frames(12)
	var presses := 6
	var counts := {}
	for name: String in patterns:
		counts[name] = (patterns[name] as Pattern).jumps
	var detail := "fps=%d %s" % [fps, str(counts)]
	check("poll_once_per_press", counts["poll"] == presses, detail)
	check("reader_once_per_press", counts["reader"] == presses, detail)
	check("two_readers_double", counts["two_readers"] == 2 * presses, detail)
	check("held_misses_short_tap", tap_held == 0, "tap jumps=%d" % tap_held)
	check("held_rejumps_while_held", held.jumps - tap_held > 1, "hold jumps=%d" % (held.jumps - tap_held))
	if fps < 60:
		check("assign_doubles_below_tick_rate", counts["assign"] == 2 * presses, detail)
		check("assign_cleared_ok_below_tick_rate", counts["assign_cleared"] == presses, detail)
	elif fps == 60:
		check("assign_ok_at_tick_rate", counts["assign"] == presses, detail)
		check("assign_cleared_ok_at_tick_rate", counts["assign_cleared"] == presses, detail)
	else:
		check("assign_misses_above_tick_rate", counts["assign"] < presses, detail)
		check("assign_cleared_misses_above_tick_rate", counts["assign_cleared"] < presses, detail)
	finish("timing")


func phase_buffer() -> void:
	var reader: Node = InputReader.new()
	root.add_child(reader)
	# two bodies in the air for 4 more ticks; the jump is pressed now, before they land
	var naive := LandingNaive.new()
	var buffered := LandingBuffered.new()
	buffered.reader = reader
	root.add_child(naive)
	root.add_child(buffered)
	await ticks(2)
	naive.air = 4
	buffered.air = 4
	Input.action_press("jump")
	await ticks(1)
	Input.action_release("jump")
	await ticks(8)
	check("press_before_landing_lost_without_buffer", naive.jumps == 0, "jumps=%d" % naive.jumps)
	check("press_before_landing_kept_by_buffer", buffered.jumps == 1, "jumps=%d" % buffered.jumps)
	check("buffer_used_once", not reader.consume_jump(), "")
	# pressed 20 ticks before landing: expired
	Input.action_press("jump")
	await ticks(1)
	Input.action_release("jump")
	await ticks(20)
	check("buffer_expires", not reader.jump_buffered(), "")
	# move and held
	Input.action_press("move_right")
	Input.action_press("jump")
	await ticks(2)
	check("move_vector", reader.move.is_equal_approx(Vector2(1, 0)), str(reader.move))
	check("jump_held", reader.jump_held, "")
	Input.action_release("move_right")
	Input.action_release("jump")
	await ticks(2)
	# scripted fill
	reader.from_device = false
	reader.drive(Vector2(3, 0), true)
	check("drive_clamps_move", is_equal_approx(reader.move.length(), 1.0), str(reader.move))
	check("drive_buffers_rising_edge", reader.consume_jump(), "")
	reader.drive(Vector2.ZERO, true)
	check("drive_no_repeat_while_held", not reader.jump_buffered(), "")
	# mouse look
	reader.from_device = true
	reader.look_needs_capture = false
	var motion := InputEventMouseMotion.new()
	motion.screen_relative = Vector2(10, -5)
	Input.parse_input_event(motion)
	await ticks(2)
	check("mouse_look", reader.look.is_equal_approx(Vector2(10, -5) * reader.mouse_sensitivity), str(reader.look))
	await ticks(1)
	check("mouse_look_resets", reader.look == Vector2.ZERO, str(reader.look))
	finish("buffer")


func pad_button(device: int, button: JoyButton, down: bool) -> InputEventJoypadButton:
	var e := InputEventJoypadButton.new()
	e.device = device
	e.button_index = button
	e.pressed = down
	return e


func phase_devices() -> void:
	var reader: Node = InputReader.new()
	root.add_child(reader)
	InputMap.add_action("jump_pad0")
	InputMap.action_add_event("jump_pad0", pad_button(0, JOY_BUTTON_A, false))
	Input.parse_input_event(pad_button(1, JOY_BUTTON_A, true))
	await frames(2)
	check("pad1_on_all_devices_action", Input.is_action_pressed("jump"), "")
	check("pad1_not_on_device0_action", not Input.is_action_pressed("jump_pad0"), "")
	check("last_device_joypad", reader.last_device == 1, str(reader.last_device))
	Input.parse_input_event(pad_button(1, JOY_BUTTON_A, false))
	var stick := InputEventJoypadMotion.new()
	stick.device = 0
	stick.axis = JOY_AXIS_LEFT_X
	stick.axis_value = 0.3
	Input.parse_input_event(stick)
	await frames(2)
	check("deadzone_rescales", is_equal_approx(Input.get_action_strength("move_right"), 0.125) and is_equal_approx(Input.get_action_raw_strength("move_right"), 0.3), "%.3f raw %.3f" % [Input.get_action_strength("move_right"), Input.get_action_raw_strength("move_right")])
	stick.axis_value = 0.0
	Input.parse_input_event(stick)
	Input.parse_input_event(key(KEY_SPACE, true))
	await frames(2)
	Input.parse_input_event(key(KEY_SPACE, true, true))
	await frames(1)
	check("echo_no_new_press", Input.is_action_pressed("jump") and not Input.is_action_just_pressed("jump"), "")
	check("echo_event_not_action_press", not key(KEY_SPACE, true, true).is_action_pressed("jump"), "")
	Input.parse_input_event(key(KEY_SPACE, false))
	await frames(2)
	# the virtual stick
	var layer := CanvasLayer.new()
	root.add_child(layer)
	var pad: Control = VirtualStick.new()
	pad.position = Vector2(0, 0)
	pad.size = Vector2(40, 40)
	pad.radius = 20.0
	layer.add_child(pad)
	await frames(1)
	var touch := InputEventScreenTouch.new()
	touch.index = 0
	touch.position = Vector2(20, 20)
	touch.pressed = true
	Input.parse_input_event(touch)
	var drag := InputEventScreenDrag.new()
	drag.index = 0
	drag.position = Vector2(60, 20)
	Input.parse_input_event(drag)
	await frames(2)
	var v := Input.get_vector("move_left", "move_right", "move_up", "move_down")
	check("stick_full_right", v.is_equal_approx(Vector2(1, 0)), str(v))
	drag.position = Vector2(20, 10)
	Input.parse_input_event(drag)
	await frames(2)
	check("stick_half_up", is_equal_approx(Input.get_action_strength("move_up"), 0.5) and not Input.is_action_pressed("move_right"), "%.3f" % Input.get_action_strength("move_up"))
	var other := InputEventScreenTouch.new()
	other.index = 1
	other.position = Vector2(300, 300)
	other.pressed = true
	Input.parse_input_event(other)
	await frames(2)
	check("stick_ignores_other_finger", is_equal_approx(pad.value.y, -0.5), str(pad.value))
	touch.pressed = false
	Input.parse_input_event(touch)
	await frames(2)
	check("stick_release_zero", Input.get_vector("move_left", "move_right", "move_up", "move_down") == Vector2.ZERO, "")
	finish("devices")


func phase_save(path: String) -> void:
	var store = RebindStore.new(PackedStringArray(["jump", "dash"]), path)
	check("capturable_key", RebindStore.capturable(key(KEY_C, true)), "")
	check("not_capturable_echo", not RebindStore.capturable(key(KEY_C, true, true)), "")
	check("not_capturable_release", not RebindStore.capturable(key(KEY_C, false)), "")
	check("rebind_no_conflict", store.rebind("jump", key(KEY_C, true)) == "", "")
	check("rebind_kept_pad", InputMap.action_get_events("jump").size() == 2, "%d events" % InputMap.action_get_events("jump").size())
	var displaced: String = store.rebind("jump", key(KEY_X, true))
	check("rebind_conflict_swaps", displaced == "dash", displaced)
	check("dash_took_old_key", InputMap.action_has_event("dash", key(KEY_C, false)), "")
	check("save_ok", store.save_bindings() == OK, "")
	finish("save")


func phase_load(path: String) -> void:
	var store = RebindStore.new(PackedStringArray(["jump", "dash"]), path)
	check("fresh_process_has_project_binding", InputMap.action_has_event("jump", key(KEY_SPACE, false)), "")
	var problems: PackedStringArray = store.load_bindings()
	check("load_no_problems", problems.is_empty(), str(problems))
	check("jump_on_x", InputMap.action_has_event("jump", key(KEY_X, false)) and not InputMap.action_has_event("jump", key(KEY_SPACE, false)), "")
	check("dash_on_c", InputMap.action_has_event("dash", key(KEY_C, false)), "")
	check("pad_survived", InputMap.action_get_events("jump").size() == 2, "")
	Input.parse_input_event(key(KEY_X, true))
	await frames(2)
	check("x_presses_jump_not_dash", Input.is_action_pressed("jump") and not Input.is_action_pressed("dash"), "")
	Input.parse_input_event(key(KEY_X, false))
	await frames(2)
	store.reset()
	check("reset_back_to_project", InputMap.action_has_event("jump", key(KEY_SPACE, false)), "")
	var bad := FileAccess.open(path, FileAccess.WRITE)
	bad.store_string('{"format": 1, "bindings": {"jump": [{"type": "key"}], "fly": []}}')
	bad.close()
	problems = store.load_bindings()
	check("bad_file_reports", problems.size() == 2, str(problems))
	check("bad_file_kept_binding", InputMap.action_has_event("jump", key(KEY_SPACE, false)), "")
	finish("load")
'''

GOOD_GD = '''extends Node

@export var action_fire: StringName = &"fire"

func _ready() -> void:
\tInputMap.add_action("fire")


func _physics_process(_delta: float) -> void:
\tvar move := Input.get_vector("move_left", "move_right", "move_up", "move_down")
\tif Input.is_action_just_pressed("jump") or Input.is_action_pressed(action_fire):
\t\tprint(move)
\tif Input.is_action_just_pressed("ui_accept"):  # "jmup" in a comment is fine
\t\tpass
'''

TYPO_GD = GOOD_GD.replace('is_action_just_pressed("jump")', 'is_action_just_pressed("jmup")')

STICK_TSCN = '''[gd_scene format=3]

[node name="Jump" type="TouchScreenButton"]
action = "jump"
'''


def resolve_godot(flag):
    godot = flag or os.environ.get('GODOT_BIN', '')
    if godot.endswith('.app') or godot.endswith('.app/'):
        godot = os.path.join(godot.rstrip('/'), 'Contents', 'MacOS', 'Godot')
    return godot


def run_godot(godot, project, args, timeout=120):
    cmd = [godot, '--headless', '-l', 'en', '--path', str(project)] + args
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=timeout)
        out = (r.stdout + b'\n' + r.stderr).decode('utf-8', 'replace')
        return r.returncode, re.sub(r'\x1b\[[0-9;]*m', '', out)
    except subprocess.TimeoutExpired:
        return None, ''
    except OSError as e:
        return None, str(e)


MARKER = re.compile(r'^\s*(SCRIPT ERROR:|SHADER ERROR:|ERROR:|WARNING:)|handle_crash:|Program crashed with signal', re.M)
EXPECTED_CHECKS = {'timing': 7, 'buffer': 11, 'devices': 10, 'save': 8, 'load': 9}


def godot_phase(godot, project, phase, args, fps, user_dirs, failures, expect_marker=None):
    code, out = run_godot(godot, project, ['--fixed-fps', str(fps), '--quit-after', '3000',
                                           '-s', 'res://tests.gd', '--', phase] + args)
    for m in re.finditer(r'^USER_DIR (.+)$', out, re.M):
        user_dirs.add(m.group(1).strip())
    label = f'{phase} {" ".join(args)} @{fps}fps'.strip()
    for line in out.splitlines():
        if line.startswith('CHECK ') and ' FAIL' in line:
            print(f'  {line}')
    done = re.search(r'^INPUT_TESTS_DONE phase=(\w+) checks=(\d+) failed=(\d+)', out, re.M)
    markers = [line.strip() for line in out.splitlines() if MARKER.search(line)]
    if expect_marker:
        ok = done is not None and any(expect_marker in m for m in markers)
        print(f'{"ok" if ok else "FAIL"}: {label}: expected marker "{expect_marker}"')
        if not ok:
            failures.append(label)
        return done is not None
    if done is None:
        print(f'UNVERIFIED: {label}: no INPUT_TESTS_DONE line (exit {code})')
        print('\n'.join('  ' + l for l in out.splitlines()[-12:]))
        return False
    want = EXPECTED_CHECKS[phase]
    ok = int(done.group(3)) == 0 and int(done.group(2)) == want and not markers and code == 0
    print(f'{"ok" if ok else "FAIL"}: {label}: {done.group(2)}/{want} checks, {done.group(3)} failed, '
          f'{len(markers)} marker lines, exit {code}')
    for m in markers[:6]:
        print(f'  {m}')
    if not ok:
        failures.append(label)
    return True


def selftest(godot_flag):
    failures = []
    tmp = pathlib.Path(tempfile.mkdtemp(prefix='godot-input-check-'))
    user_dirs = set()
    try:
        # 1. the lint, without Godot
        good = tmp / 'lint_good'
        good.mkdir()
        (good / 'project.godot').write_text(project_text('LintGood'), encoding='utf-8')
        (good / 'courier.gd').write_text(GOOD_GD, encoding='utf-8')
        (good / 'jump_button.tscn').write_text(STICK_TSCN, encoding='utf-8')
        (good / 'addons' / 'thing').mkdir(parents=True)
        (good / 'addons' / 'thing' / 'x.gd').write_text('func f() -> void:\n\tInput.is_action_pressed("vendor_only")\n')
        bad = tmp / 'lint_bad'
        shutil.copytree(good, bad)
        (bad / 'courier.gd').write_text(TYPO_GD, encoding='utf-8')
        cases = [('good project', [str(good)], 0), ('typo "jmup"', [str(bad)], 2),
                 ('addons included', [str(good), '--include-addons'], 2),
                 ('not a project', [str(tmp)], 3), ('bad flag', ['--no-such-flag'], 1)]
        for label, argv, want in cases:
            r = subprocess.run([sys.executable, '-B', __file__] + argv, capture_output=True, text=True, timeout=60)
            ok = r.returncode == want
            if label == 'typo "jmup"':
                ok = ok and 'did you mean "jump"' in r.stdout
            if label == 'good project':
                ok = ok and 'NOTE unused' in r.stdout and '"dash"' in r.stdout
            print(f'{"ok" if ok else "FAIL"}: lint {label}: exit {r.returncode} (want {want})')
            if not ok:
                failures.append(f'lint {label}')
                print(r.stdout[-800:] + r.stderr[-400:])
        # 2. the resources, in Godot
        godot = resolve_godot(godot_flag)
        if not godot:
            print('input_check: UNVERIFIED selftest: no Godot binary (set GODOT_BIN or pass --godot)')
            return 3
        project = tmp / 'project'
        (project / 'input').mkdir(parents=True)
        for name in ('input_reader.gd', 'rebind_store.gd', 'virtual_stick.gd'):
            shutil.copyfile(RESOURCES / name, project / 'input' / name)
        (project / 'project.godot').write_text(project_text('GodotInputCheckSelftest'), encoding='utf-8')
        (project / 'tests.gd').write_text(TESTS_GD, encoding='utf-8')
        bindings = project / 'bindings.json'
        ran = 0
        for phase, args, fps in [('timing', ['30'], 30), ('timing', ['60'], 60), ('timing', ['120'], 120),
                                 ('buffer', [], 60), ('devices', [], 60),
                                 ('save', [str(bindings)], 60), ('load', [str(bindings)], 60)]:
            ran += godot_phase(godot, project, phase, args, fps, user_dirs, failures)
        ran += godot_phase(godot, project, 'unknown', [], 60, user_dirs, failures,
                           expect_marker='The InputMap action "jmup" doesn\'t exist.')
        if ran < 8:
            print(f'input_check: UNVERIFIED selftest: {8 - ran} Godot runs printed no sentinel')
            return 3
        lint_project = subprocess.run([sys.executable, '-B', __file__, str(project)], capture_output=True, text=True, timeout=60)
        ok = lint_project.returncode == 0
        print(f'{"ok" if ok else "FAIL"}: lint of the selftest project (resources included): exit {lint_project.returncode}')
        if not ok:
            failures.append('lint selftest project')
            print(lint_project.stdout[-800:])
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
        for d in user_dirs:
            if pathlib.Path(d).name == 'GodotInputCheckSelftest':
                shutil.rmtree(d, ignore_errors=True)
    if failures:
        print(f'input_check: FAIL selftest: {len(failures)} failed: {", ".join(failures)}')
        return 1
    print('input_check: PASS selftest: 5 lint cases, 8 Godot runs')
    return 0


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] == 'selftest':
        argv = ['--selftest'] + argv[1:]
    ap = UsageParser(description=__doc__.split('\n')[0])
    ap.add_argument('project', nargs='?', help='a Godot project folder (holds project.godot)')
    ap.add_argument('--strict', action='store_true', help='warnings fail the check too')
    ap.add_argument('--include-addons', action='store_true', help='also read addons/')
    ap.add_argument('--selftest', action='store_true', help='lint fixtures, then run the resources in Godot')
    ap.add_argument('--godot', metavar='PATH', help='Godot binary for the selftest (default $GODOT_BIN)')
    a = ap.parse_args(argv)
    if a.selftest:
        return selftest(a.godot)
    if not a.project:
        ap.error('a project folder is required (or --selftest)')
    return lint(pathlib.Path(a.project).resolve(), a.strict, a.include_addons)


if __name__ == '__main__':
    sys.exit(main())
