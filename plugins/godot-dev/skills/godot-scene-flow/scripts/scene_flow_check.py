#!/usr/bin/env python3
"""scene_flow_check.py — inspect a save written by resources/save_store.gd, find a project's
user:// folder, and prove this skill's resources work in a real Godot.

  scene_flow_check.py save-info SAVE.json [--expect-version N]
      Reads one JSON slot (the envelope {"version", "saved_unix", "data"}) without running Godot:
      prints its version, save time and data keys. FAIL when it is not JSON, not an envelope, or
      not at --expect-version.
  scene_flow_check.py user-dir PROJECT_DIR [--godot PATH]
      Prints where user:// is for that project on this machine, as the engine itself reports it
      (OS.get_user_data_dir()), from a temp project carrying only the project's name settings.
  scene_flow_check.py selftest            (or --selftest; needs GODOT_BIN or --godot)
      Builds a temp project with game_state.gd as the GameState autoload, scene_loader.gd,
      save_store.gd and node_pool.gd, then in one Godot process: a change_scene_to_file, a
      threaded change through the loader, a refused missing scene, a change while paused, a
      checkpoint respawn and a pooled spawn that reuses its instance; saves a JSON slot, an old
      version-1 slot, a too-new slot and a Resource slot with a random token. A second process
      loads them back (round trip, migration, refusals); a third, given the wrong token, must
      fail. Then save-info runs on the slot Godot wrote. The temp project and its user:// folder
      are deleted afterwards.

The Godot binary: --godot PATH, else $GODOT_BIN (a macOS Godot.app is taken to
Contents/MacOS/Godot); with neither, exit 3. Godot exits 0 after script errors, so a run counts
only when it printed its own sentinel and no SCRIPT ERROR:/ERROR:/WARNING: line or crash banner.

The last line is `scene-flow-check: PASS|FAIL|UNVERIFIED ...`.
Exit codes: 0 pass · 2 the check ran and failed · 3 harness or IO error (no binary, no sentinel,
a timeout, an unreadable file) · 1 usage error. Standard library only.
"""
import argparse
import json
import os
import pathlib
import re
import secrets
import shutil
import subprocess
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
RESOURCES = HERE.parent / 'resources'
FLOW_FILES = ('game_state.gd', 'node_pool.gd', 'save_store.gd', 'scene_loader.gd')
MARKER = re.compile(r'^\s*(SCRIPT ERROR:|SHADER ERROR:|ERROR:|WARNING:)|handle_crash:|Program crashed with signal')
ANSI = re.compile(r'\x1b\[[0-9;]*m')
TOOL = 'scene-flow-check'


class UsageParser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        print(f'{TOOL}: {message}', file=sys.stderr)
        sys.exit(1)


def verdict(word, text, code):
    print(f'{TOOL}: {word} {text}')
    return code


# ---------------------------------------------------------------- Godot


def find_godot(flag):
    path = flag or os.environ.get('GODOT_BIN') or ''
    if path.rstrip('/').endswith('.app') and os.path.isdir(path):
        path = os.path.join(path.rstrip('/'), 'Contents', 'MacOS', 'Godot')
    if not path or not (os.path.isfile(path) or shutil.which(path)):
        return None
    return path


def run_godot(godot, project, args, timeout=120):
    """(exit code or None on a timeout, stdout + stderr with colours stripped)."""
    cmd = [godot, '--headless', '-l', 'en', '--path', str(project)] + args
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=timeout)
        return r.returncode, ANSI.sub('', (r.stdout + b'\n' + r.stderr).decode('utf-8', 'replace'))
    except subprocess.TimeoutExpired as e:
        return None, ANSI.sub('', ((e.stdout or b'') + b'\n' + (e.stderr or b'')).decode('utf-8', 'replace'))


def marker_lines(out):
    return [line.strip() for line in out.splitlines() if MARKER.search(line)]


# ---------------------------------------------------------------- save-info


def save_info(path, expect_version=None):
    """(code, message) for one JSON save slot."""
    try:
        text = pathlib.Path(path).read_text(encoding='utf-8')
    except OSError as e:
        return 3, f'UNVERIFIED cannot read {path}: {e}'
    try:
        env = json.loads(text)
    except json.JSONDecodeError as e:
        return 2, f'FAIL {path} is not JSON: {e}'
    if not isinstance(env, dict) or not isinstance(env.get('data'), dict):
        return 2, f'FAIL {path} is not a save envelope: no "data" object'
    version = env.get('version')
    if isinstance(version, bool) or not isinstance(version, (int, float)) or int(version) != version:
        return 2, f'FAIL {path} has no whole-number "version" (got {version!r})'
    version = int(version)
    keys = ','.join(sorted(env['data'])) or '(none)'
    saved = env.get('saved_unix', 'unknown')
    if expect_version is not None and version != expect_version:
        return 2, f'FAIL {path} is version {version}, expected {expect_version} (data keys {keys})'
    return 0, f'PASS {path} version={version} saved_unix={saved} data keys={keys}'


# ---------------------------------------------------------------- user-dir

USER_DIR_SCRIPT = '''extends SceneTree

func _initialize() -> void:
\tprint("SCENE_FLOW_USER_DIR ", OS.get_user_data_dir())
\tquit(0)
'''
NAME_KEYS = re.compile(r'^\s*config/(name|use_custom_user_dir|custom_user_dir_name)\s*=.*$')


def user_dir(godot, project_dir):
    """(code, message): the engine's own answer for user:// of project_dir."""
    proj_file = pathlib.Path(project_dir) / 'project.godot'
    if not proj_file.is_file():
        return 1, f'{project_dir} has no project.godot'
    section, kept = '', []
    for line in proj_file.read_text(encoding='utf-8', errors='replace').splitlines():
        s = line.strip()
        if s.startswith('[') and s.endswith(']'):
            section = s
        elif section == '[application]' and NAME_KEYS.match(line):
            kept.append(s)
    tmp = pathlib.Path(tempfile.mkdtemp(prefix='scene-flow-userdir-'))
    try:
        (tmp / 'project.godot').write_text('config_version=5\n\n[application]\n\n' + '\n'.join(kept) + '\n',
                                           encoding='utf-8')
        (tmp / 'user_dir.gd').write_text(USER_DIR_SCRIPT, encoding='utf-8')
        code, out = run_godot(godot, tmp, ['--quit-after', '60', '-s', 'res://user_dir.gd'], 60)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    m = re.search(r'^SCENE_FLOW_USER_DIR (.+)$', out, re.M)
    if code is None or not m:
        return 3, f'UNVERIFIED Godot printed no user dir (exit {code}): {" / ".join(marker_lines(out)[:3])}'
    return 0, f'PASS {m.group(1).strip()}'


# ---------------------------------------------------------------- selftest project

DEPOT_TSCN = '''[gd_scene format=3]

[node name="Depot" type="Node2D"]

[node name="Spawn" type="Marker2D" parent="."]
'''
ROUTE_TSCN = '''[gd_scene format=3]

[node name="Route" type="Node2D"]

[node name="Ledge" type="Marker2D" parent="."]
position = Vector2(64, -32)

[node name="Parcels" type="Node2D" parent="."]
'''
PARCEL_GD = '''extends Node2D

var readies: int = 0
var acquired: int = 0
var released: int = 0
var ticks: int = 0


func _ready() -> void:
\treadies += 1


func _process(_delta: float) -> void:
\tticks += 1


func _on_pool_acquire() -> void:
\tacquired += 1


func _on_pool_release() -> void:
\treleased += 1
'''
PARCEL_TSCN = '''[gd_scene format=3]

[ext_resource type="Script" path="parcel_token.gd" id="1"]

[node name="Parcel" type="Node2D"]
script = ExtResource("1")
'''
TICKER_GD = '''extends Node

var ticks: int = 0


func _process(_delta: float) -> void:
\tticks += 1
'''
RUN_SAVE_GD = '''extends Resource

@export var token: String = ""
@export var spot: Vector2 = Vector2.ZERO
'''
TEST_GD = r'''extends SceneTree
# Driven by scene_flow_check.py: phase "write" or "read TOKEN" after --.

const GameStateScript = preload("res://flow/game_state.gd")
const SaveStore = preload("res://flow/save_store.gd")
const SceneLoader = preload("res://flow/scene_loader.gd")
const NodePool = preload("res://flow/node_pool.gd")
const RunSave = preload("res://run_save.gd")
const Ticker = preload("res://ticker.gd")

var passed: int = 0
var failed: int = 0


func check(name: String, ok: bool, detail: String = "") -> void:
	if ok:
		passed += 1
		print("FLOW PASS ", name)
	else:
		failed += 1
		print("FLOW FAIL ", name, " ", detail)


func wait_until(cond: Callable, max_frames: int = 600) -> bool:
	for i: int in max_frames:
		if cond.call():
			return true
		await process_frame
	return bool(cond.call())


func _initialize() -> void:
	var args: PackedStringArray = OS.get_cmdline_user_args()
	var phase: String = args[0] if args.size() > 0 else "write"
	print("FLOW_USER_DIR ", OS.get_user_data_dir())
	if phase == "write":
		await _write()
	else:
		_read(args[1] if args.size() > 1 else "")
	print("FLOW_DONE phase=%s passed=%d failed=%d" % [phase, passed, failed])
	quit(0 if failed == 0 else 1)


func _write() -> void:
	var gs: GameStateScript = root.get_node("GameState") as GameStateScript
	check("autoload GameState is a node under the root", gs != null)
	# 1. change_scene_to_file: current_scene is null until scene_changed fires.
	var changes: Array[int] = [0]
	scene_changed.connect(func() -> void: changes[0] += 1)
	var err: Error = change_scene_to_file("res://depot.tscn")
	check("change_scene_to_file returns OK", err == OK, error_string(err))
	check("current_scene is null right after the call", current_scene == null)
	var changed: bool = await wait_until(func() -> bool: return changes[0] >= 1)
	check("scene_changed fires and Depot is current", changed and current_scene != null and current_scene.name == &"Depot")
	# 2. threaded change through the loader.
	var loader: SceneLoader = SceneLoader.new()
	root.add_child(loader)
	var ratios: Array[float] = []
	var ready_paths: Array[String] = []
	var failures: Array[String] = []
	loader.progress_changed.connect(func(_p: String, r: float) -> void: ratios.append(r))
	loader.scene_ready.connect(func(p: String, _s: Node) -> void: ready_paths.append(p))
	loader.load_failed.connect(func(p: String, e: Error) -> void: failures.append("%s %d" % [p, e]))
	err = loader.change_scene("res://rooftop_route.tscn")
	check("loader.change_scene returns OK", err == OK, error_string(err))
	check("a second change while busy is refused", loader.change_scene("res://depot.tscn") == ERR_BUSY)
	var done: bool = await wait_until(func() -> bool: return not ready_paths.is_empty() or not failures.is_empty())
	check("threaded change reaches Route", done and failures.is_empty() and current_scene.name == &"Route", str(failures))
	check("progress ends at 1.0", not ratios.is_empty() and is_equal_approx(ratios[-1], 1.0), str(ratios))
	# 3. a missing scene is refused at once.
	failures.clear()
	err = loader.change_scene("res://no_such_route.tscn")
	check("missing scene refused with ERR_FILE_NOT_FOUND", err == ERR_FILE_NOT_FOUND and failures.size() == 1, error_string(err))
	check("loader is free again after a refusal", not loader.is_busy())
	# 4. checkpoint respawn.
	gs.reach_checkpoint("res://rooftop_route.tscn", &"Ledge")
	var marker: Node = gs.respawn_point(current_scene)
	check("respawn_point finds the Ledge marker", marker != null and marker is Marker2D and (marker as Marker2D).position == Vector2(64, -32))
	# 5. pooled spawn.
	var holder: Node = current_scene.get_node("Parcels")
	var pool: NodePool = NodePool.new(load("res://parcel_token.tscn"), holder, 2, 3)
	check("prewarm parks two instances", pool.parked_count() == 2 and holder.get_child_count() == 2)
	var a: Node = pool.acquire()
	var b: Node = pool.acquire()
	var c: Node = pool.acquire()
	check("max_size caps the pool", pool.acquire() == null and pool.active_count() == 3 and holder.get_child_count() == 3)
	var b_id: int = b.get_instance_id()
	pool.release(b)
	check("a released node is parked", b.process_mode == Node.PROCESS_MODE_DISABLED and not (b as Node2D).visible and int(b.get("released")) == 1)
	var again: Node = pool.acquire()
	check("acquire after release returns the same instance", again != null and again.get_instance_id() == b_id)
	check("_ready ran once, _on_pool_acquire twice", int(again.get("readies")) == 1 and int(again.get("acquired")) == 2,
		"readies=%s acquired=%s" % [again.get("readies"), again.get("acquired")])
	var parked_ticks: int = int(c.get("ticks"))
	var live_ticks: int = int(a.get("ticks"))
	pool.release(c)
	parked_ticks = int(c.get("ticks"))
	for i: int in 5:
		await process_frame
	check("a parked instance stops processing, an acquired one goes on", int(c.get("ticks")) == parked_ticks
		and int(a.get("ticks")) > live_ticks, "parked %d->%s live %d->%s" % [parked_ticks, c.get("ticks"), live_ticks, a.get("ticks")])
	pool.release(a)
	# 6. pause: a pausable node stops, an ALWAYS node and a default SceneTreeTimer keep going,
	# and the loader (PROCESS_MODE_ALWAYS) still finishes a change.
	var pausable: Ticker = Ticker.new()
	var always: Ticker = Ticker.new()
	always.process_mode = Node.PROCESS_MODE_ALWAYS
	root.add_child(pausable)
	root.add_child(always)
	await process_frame
	paused = true
	var before: Array[int] = [pausable.ticks, always.ticks]
	var fired: Array[bool] = [false, false]
	create_timer(0.01).timeout.connect(func() -> void: fired[0] = true)
	create_timer(0.01, false).timeout.connect(func() -> void: fired[1] = true)
	ready_paths.clear()
	err = loader.change_scene("res://depot.tscn")
	done = await wait_until(func() -> bool: return not ready_paths.is_empty() and fired[0])
	for i: int in 5:
		await process_frame
	check("paused: the pausable node stops, the ALWAYS node runs", pausable.ticks == before[0] and always.ticks > before[1],
		"pausable %d->%d always %d->%d" % [before[0], pausable.ticks, before[1], always.ticks])
	check("paused: create_timer() fires, create_timer(t, false) waits", fired[0] and not fired[1], str(fired))
	check("the loader finishes while the tree is paused", err == OK and done and current_scene.name == &"Depot")
	paused = false
	done = await wait_until(func() -> bool: return fired[1])
	check("unpaused: the pausable timer fires", done)
	pausable.queue_free()
	always.queue_free()
	loader.queue_free()
	# 7. saves for the read phase.
	var token: String = "%08x" % (randi() & 0x7fffffff)
	var n: int = 3 + (randi() % 40)
	gs.reset_run()
	gs.deliver_parcel(n)
	gs.reach_checkpoint("res://rooftop_route.tscn", &"Ledge")
	gs.route_id = StringName("route_" + token)
	var store: SaveStore = SaveStore.new()
	check("save_json slot1", store.save_json("slot1", GameStateScript.SAVE_VERSION, gs.to_save()) == OK, store.last_message)
	check("no temp file left behind", not FileAccess.file_exists(store.slot_path("slot1") + ".tmp"))
	check("save_json refuses a path as a slot", store.save_json("../escape", 2, {}) == ERR_INVALID_PARAMETER)
	var v1: Dictionary = {"route_id": "route_old", "parcels_delivered": 5, "checkpoint_scene": "res://depot.tscn", "checkpoint_marker": "Spawn"}
	check("save_json old v1 slot", store.save_json("old", 1, v1) == OK)
	check("save_json too-new slot", store.save_json("newer", GameStateScript.SAVE_VERSION + 1, {"x": 1}) == OK)
	var rs: RunSave = RunSave.new()
	rs.token = token
	rs.spot = Vector2(3, 4)
	check("save_resource res_slot", store.save_resource("res_slot", rs) == OK, store.last_message)
	print("FLOW_TOKEN ", token, " ", n)
	print("FLOW_SLOT ", ProjectSettings.globalize_path(store.slot_path("slot1")))


func _read(expect: String) -> void:
	var gs: GameStateScript = root.get_node("GameState") as GameStateScript
	var parts: PackedStringArray = expect.split(":")
	var token: String = parts[0]
	var n: int = int(parts[1]) if parts.size() > 1 else -1
	var store: SaveStore = SaveStore.new()
	check("a fresh process starts with nothing delivered", gs.parcels_delivered == 0)
	var data: Dictionary = store.load_json("slot1", GameStateScript.SAVE_VERSION, GameStateScript.migrate_step)
	check("load_json slot1", not data.is_empty(), store.last_message)
	check("from_save accepts it", gs.from_save(data) == OK)
	check("round trip keeps the token and the count", String(gs.route_id) == "route_" + token and gs.parcels_delivered == n,
		"route_id=%s parcels=%d" % [gs.route_id, gs.parcels_delivered])
	check("parcels_delivered comes back as an int", typeof(gs.parcels_delivered) == TYPE_INT)
	check("checkpoint survives", gs.checkpoint_marker == &"Ledge" and gs.checkpoint_scene == "res://rooftop_route.tscn")
	var old: Dictionary = store.load_json("old", GameStateScript.SAVE_VERSION, GameStateScript.migrate_step)
	check("v1 slot migrates to the nested checkpoint", (old.get("checkpoint", {}) as Dictionary).get("marker", "") == "Spawn"
		and not old.has("checkpoint_scene"), str(old))
	check("migrated data loads", gs.from_save(old) == OK and gs.parcels_delivered == 5)
	var newer: Dictionary = store.load_json("newer", GameStateScript.SAVE_VERSION, GameStateScript.migrate_step)
	check("a slot from a newer build is refused", newer.is_empty() and store.last_error == ERR_INVALID_DATA, store.last_message)
	var missing: Dictionary = store.load_json("nothing_here", GameStateScript.SAVE_VERSION)
	check("a missing slot gives ERR_FILE_NOT_FOUND", missing.is_empty() and store.last_error == ERR_FILE_NOT_FOUND)
	var no_migration: Dictionary = store.load_json("old", GameStateScript.SAVE_VERSION)
	check("an old slot without a migration is refused", no_migration.is_empty() and store.last_error == ERR_INVALID_DATA)
	check("from_save refuses a count that is not a number", gs.from_save({"route_id": "r", "parcels_delivered": "7", "checkpoint": {}}) == ERR_INVALID_DATA)
	var res: Resource = store.load_resource("res_slot")
	check("load_resource keeps the token and the Vector2", res != null and String(res.get("token")) == token and res.get("spot") == Vector2(3, 4))
	# while `res` is still held, a rewrite of the slot must be what the next load returns
	var newer_save: RunSave = RunSave.new()
	newer_save.token = token + "b"
	check("save_resource over the held slot", store.save_resource("res_slot", newer_save) == OK)
	var reread: Resource = store.load_resource("res_slot")
	check("load_resource reads the file, not the cached instance", reread != null and String(reread.get("token")) == token + "b"
		and String(res.get("token")) == token, "got %s" % [reread.get("token") if reread else null])
	check("delete_slot", store.delete_slot("old") == OK and not store.has_slot("old"))
'''


def build_project(root, name):
    root.mkdir(parents=True, exist_ok=True)
    (root / 'project.godot').write_text(
        'config_version=5\n\n[application]\n\n'
        f'config/name="{name}"\n\n[autoload]\n\nGameState="*res://flow/game_state.gd"\n', encoding='utf-8')
    (root / 'flow').mkdir()
    for f in FLOW_FILES:
        shutil.copyfile(RESOURCES / f, root / 'flow' / f)
    for fname, text in (('depot.tscn', DEPOT_TSCN), ('rooftop_route.tscn', ROUTE_TSCN), ('parcel_token.gd', PARCEL_GD),
                        ('parcel_token.tscn', PARCEL_TSCN), ('run_save.gd', RUN_SAVE_GD),
                        ('ticker.gd', TICKER_GD), ('test_flow.gd', TEST_GD)):
        (root / fname).write_text(text, encoding='utf-8')


def judge_run(label, code, out, phase, want_failed_zero=True):
    """(problems, sentinel match)."""
    problems = []
    m = re.search(rf'^FLOW_DONE phase={phase} passed=(\d+) failed=(\d+)$', out, re.M)
    if code is None:
        problems.append(f'{label}: timed out')
    if not m:
        return problems + [f'{label}: no FLOW_DONE sentinel (exit {code}): {" / ".join(marker_lines(out)[:4])}'], None
    if want_failed_zero:
        problems += [f'{label}: {line.strip()}' for line in out.splitlines() if line.startswith('FLOW FAIL')]
        problems += [f'{label}: marker {line}' for line in marker_lines(out)]
    return problems, m


def selftest(godot):
    for f in FLOW_FILES:
        if not (RESOURCES / f).is_file():
            print(f'{TOOL}: missing resource {RESOURCES / f}')
            return 3
    work = pathlib.Path(tempfile.mkdtemp(prefix='scene-flow-check-'))
    name = f'SceneFlowCheck{secrets.token_hex(4)}'
    user = None
    fails, unverified = [], []
    try:
        proj = work / 'project'
        build_project(proj, name)
        code, out = run_godot(godot, proj, ['--quit-after', '3000', '-s', 'res://test_flow.gd', '--', 'write'])
        m_user = re.search(r'^FLOW_USER_DIR (.+)$', out, re.M)
        if m_user and m_user.group(1).strip().endswith(name):
            user = pathlib.Path(m_user.group(1).strip())
        problems, m = judge_run('write', code, out, 'write')
        if m is None:
            unverified += problems
        else:
            fails += problems
            print(f'write phase: passed={m.group(1)} failed={m.group(2)} exit={code}')
        tok = re.search(r'^FLOW_TOKEN (\S+) (\d+)$', out, re.M)
        slot = re.search(r'^FLOW_SLOT (.+)$', out, re.M)
        if m is not None and tok:
            expect = f'{tok.group(1)}:{tok.group(2)}'
            code, out = run_godot(godot, proj, ['--quit-after', '600', '-s', 'res://test_flow.gd', '--', 'read', expect])
            problems, m = judge_run('read', code, out, 'read')
            (unverified if m is None else fails).extend(problems)
            if m is not None:
                print(f'read phase: passed={m.group(1)} failed={m.group(2)} exit={code}')
            # the round trip must be able to fail: the wrong token
            code, out = run_godot(godot, proj, ['--quit-after', '600', '-s', 'res://test_flow.gd', '--', 'read',
                                                f'{tok.group(1)}x:{tok.group(2)}'])
            _, m = judge_run('read-wrong-token', code, out, 'read', want_failed_zero=False)
            if m is None:
                unverified.append('read-wrong-token: no sentinel')
            elif not re.search(r'^FLOW FAIL round trip keeps the token', out, re.M) or code != 1:
                fails.append(f'read-wrong-token: a wrong token did not fail the round trip (exit {code})')
            else:
                print('read-wrong-token: the round trip check failed as it must (exit 1)')
        elif m is not None:
            fails.append('write: no FLOW_TOKEN line')
        # save-info on the slot Godot wrote, and on broken inputs
        if slot and pathlib.Path(slot.group(1).strip()).is_file():
            slot_path = slot.group(1).strip()
            for args, want in (((slot_path, 2), 0), ((slot_path, 1), 2)):
                got, msg = save_info(*args)
                print(f'save-info {pathlib.Path(args[0]).name} --expect-version {args[1]}: exit {got} ({msg})')
                if got != want:
                    fails.append(f'save-info --expect-version {args[1]} gave {got}, expected {want}')
        elif m is not None:
            fails.append('write: the JSON slot was not found on disk')
        bad = work / 'bad.json'
        bad.write_text('{"version": 2, "data": ', encoding='utf-8')
        for path, want in ((bad, 2), (work / 'absent.json', 3)):
            got, msg = save_info(path)
            if got != want:
                fails.append(f'save-info {path.name} gave {got}, expected {want}: {msg}')
        got, msg = user_dir(godot, proj)
        if got != 0 or not msg.rstrip().endswith(name):
            fails.append(f'user-dir gave {got}: {msg}')
        else:
            print(f'user-dir: {msg}')
    finally:
        if user is None and (work / 'project' / 'project.godot').is_file():
            got, msg = user_dir(godot, work / 'project')       # the run died before printing it
            if got == 0:
                user = pathlib.Path(msg.split(' ', 1)[1].strip())
        shutil.rmtree(work, ignore_errors=True)
        if user is not None and user.is_dir() and user.name == name:
            shutil.rmtree(user, ignore_errors=True)
    for p in fails + unverified:
        print(f'FAIL {p}')
    if unverified and not fails:
        return verdict('UNVERIFIED', f'{len(unverified)} runs gave no verdict', 3)
    if fails:
        return verdict('FAIL', f'selftest: {len(fails)} problems', 1)
    return verdict('PASS', 'selftest: scene changes, threaded load, pause, checkpoint, pool, '
                   'save round trip across processes, migration and refusals', 0)


def main(argv):
    if argv and argv[0] in ('selftest', '--selftest'):
        ap = UsageParser(prog=f'{TOOL} selftest')
        ap.add_argument('--godot', metavar='PATH')
        a = ap.parse_args(argv[1:])
        godot = find_godot(a.godot)
        if not godot:
            return verdict('UNVERIFIED', 'no Godot binary: pass --godot PATH or set GODOT_BIN', 3)
        return selftest(godot)
    ap = UsageParser(prog='scene_flow_check.py', description=__doc__.split('\n')[0])
    sub = ap.add_subparsers(dest='cmd', required=True, parser_class=UsageParser)
    s = sub.add_parser('save-info', help='inspect one JSON save slot')
    s.add_argument('save')
    s.add_argument('--expect-version', type=int, metavar='N')
    u = sub.add_parser('user-dir', help="print a project's user:// folder")
    u.add_argument('project')
    u.add_argument('--godot', metavar='PATH')
    a = ap.parse_args(argv)
    if a.cmd == 'save-info':
        code, msg = save_info(a.save, a.expect_version)
        print(f'{TOOL}: {msg}')
        return code
    godot = find_godot(a.godot)
    if not godot:
        return verdict('UNVERIFIED', 'no Godot binary: pass --godot PATH or set GODOT_BIN', 3)
    code, msg = user_dir(godot, a.project)
    if code == 1:
        print(f'{TOOL}: {msg}', file=sys.stderr)
        return 1
    print(f'{TOOL}: {msg}')
    return code


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
