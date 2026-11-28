#!/usr/bin/env python3
"""tree_probe.py — drive a scene's AnimationTree headless, frame by frame, and check which state it
is in, how far its root motion carried the character, and which clip events fired.

  python3 tree_probe.py --project . --scene res://courier_3d.tscn --tree Courier/AnimationTree \\
      --set 1:parameters/Locomotion/blend_position=1.5 --travel 30:Jump --expect 31:Jump \\
      --expect 70:Locomotion --frames 120
  python3 tree_probe.py --project . --scene res://courier_3d.tscn --tree Courier/AnimationTree \\
      --bridge Courier/AnimationBridge --set 1:parameters/Locomotion/blend_position=2 \\
      --frames 121 --expect-moved 0,0,4 --tolerance 0.05 --json-out /tmp/probe.json
  python3 tree_probe.py --selftest

The scene is loaded from the project (which must already be imported) by a probe script written to
a temp folder outside it, so the project gains no file. The probe sets the tree to manual updates
and advances it by 1/--fps per frame itself, so a run is the same on every machine; scheduled
`--set FRAME:PARAM=JSON` and `--travel FRAME:STATE` happen before that frame's update. Each frame
it reads the state machine's current state (`--playback`, default parameters/playback) and the root
motion; with --bridge (a node running animation_bridge.gd) it also records the bridge's
`animation_event` signals and integrates root_motion_velocity() as `moved_world`.

  --expect FRAME:STATE     the current state after that frame's update
  --expect-moved X,Y,Z     the summed root motion, in the tree's space, within --tolerance (m)
  --expect-events N        the number of animation_event signals (needs --bridge)
  --yaw DEG                turn the scene's root about +Y before the run

Godot: --godot PATH, else $GODOT_BIN (a macOS Godot.app is taken to Contents/MacOS/Godot). Each run
has a wall-clock timeout and --quit-after; the verdict comes from the probe's sentinel line and the
marker lines, never from Godot's exit code.
Exit: 0 every expectation held; 2 an expectation failed, or the run printed an error or warning line
(each on a FAIL line); 3 harness: no Godot, no sentinel, a timeout, a scene or tree that did not load;
1 usage, or a failed selftest. Standard library only.
"""
import argparse
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
BRIDGE_GD = HERE.parent / 'resources' / 'animation_bridge.gd'
ANSI = re.compile(r'\x1b\[[0-9;]*m')
MARKER = re.compile(r'^\s*(SCRIPT ERROR:|SHADER ERROR:|ERROR:|WARNING:)|handle_crash:|Program crashed with signal')

PROBE = r'''extends SceneTree
## Written by tree_probe.py. Arguments: a JSON plan after `--`.

var plan: Dictionary
var scene: Node3D
var tree: AnimationTree
var bridge: Node
var playback_path: String
var frame: int = 0
var states: Array = []
var events: Array = []
var moved: Vector3 = Vector3.ZERO
var moved_world: Vector3 = Vector3.ZERO
var steps: Array = []


func _initialize() -> void:
	plan = JSON.parse_string(OS.get_cmdline_user_args()[0])
	var packed: PackedScene = load(plan["scene"]) as PackedScene
	if packed == null:
		_stop("the scene %s did not load" % plan["scene"])
		return
	scene = packed.instantiate() as Node3D
	if scene == null:
		_stop("the scene root is not a Node3D")
		return
	scene.rotate_y(deg_to_rad(float(plan["yaw"])))
	root.add_child(scene)
	playback_path = plan["playback"]


func _stop(reason: String) -> void:
	print("TREE_PROBE_ERROR ", reason)
	quit(3)


func _value(v: Variant) -> Variant:
	if v is Array and v.size() == 2:
		return Vector2(v[0], v[1])
	return v


func _on_event(event: StringName) -> void:
	events.append([frame, String(event)])


func _process(_delta: float) -> bool:
	frame += 1
	if frame == 1:
		tree = scene.get_node_or_null(NodePath(plan["tree"])) as AnimationTree
		if tree == null:
			_stop("no AnimationTree at %s" % plan["tree"])
			return true
		tree.callback_mode_process = AnimationMixer.ANIMATION_CALLBACK_MODE_PROCESS_MANUAL
		if plan["bridge"] != "":
			bridge = scene.get_node_or_null(NodePath(plan["bridge"]))
			if bridge == null or not bridge.has_signal("animation_event"):
				_stop("no animation bridge at %s" % plan["bridge"])
				return true
			bridge.set_physics_process(false)
			bridge.connect("animation_event", _on_event)
	var key: String = str(frame)
	for change: Array in plan["set"].get(key, []):
		tree.set(change[0], _value(change[1]))
	for state: String in plan["travel"].get(key, []):
		if bridge != null:
			bridge.call("travel", StringName(state))
		else:
			(tree.get(playback_path) as AnimationNodeStateMachinePlayback).travel(state)
	var dt: float = 1.0 / float(plan["fps"])
	tree.advance(dt)
	var step: Vector3 = tree.get_root_motion_position()
	moved += step
	steps.append([step.x, step.y, step.z])
	if bridge != null:
		moved_world += (bridge.call("root_motion_velocity", dt) as Vector3) * dt
	var pb: AnimationNodeStateMachinePlayback = tree.get(playback_path)
	var now: String = String(pb.get_current_node()) if pb != null else ""
	if states.is_empty() or states[-1][1] != now:
		states.append([frame, now])
	if frame >= int(plan["frames"]):
		var out: Dictionary = {"frames": frame, "states": states, "events": events,
			"moved": [moved.x, moved.y, moved.z], "moved_world": [moved_world.x, moved_world.y, moved_world.z],
			"steps": steps}
		print("TREE_SUMMARY ", JSON.stringify(out))
		print("TREE_PROBE_DONE")
		scene.queue_free()
		quit(0)
	return false
'''


class UsageParser(argparse.ArgumentParser):
    def error(self, message):           # a usage error is exit 1; 2 is the verdict
        self.print_usage(sys.stderr)
        self.exit(1, f'{self.prog}: error: {message}\n')


def resolve_godot(flag):
    path = flag or os.environ.get('GODOT_BIN') or None
    if path and path.rstrip('/').endswith('.app') and os.path.isdir(path):
        path = os.path.join(path.rstrip('/'), 'Contents', 'MacOS', 'Godot')
    return path


def frame_spec(text, what):
    """'30:Jump' -> (30, 'Jump')."""
    frame, sep, rest = text.partition(':')
    if not sep or not frame.isdigit() or int(frame) < 1 or not rest:
        raise ValueError(f'{what} {text!r}: expected FRAME:{what.upper()} with FRAME >= 1')
    return int(frame), rest


def build_plan(a):
    plan = {'scene': a.scene, 'tree': a.tree, 'bridge': a.bridge or '', 'playback': a.playback,
            'fps': a.fps, 'frames': a.frames, 'yaw': a.yaw, 'set': {}, 'travel': {}}
    for s in a.set or []:
        frame, rest = frame_spec(s, 'set')
        param, eq, value = rest.partition('=')
        if not eq:
            raise ValueError(f'--set {s!r}: expected FRAME:PARAM=JSON')
        try:
            parsed = json.loads(value)
        except json.JSONDecodeError:
            raise ValueError(f'--set {s!r}: {value!r} is not JSON (true, 1.5, [0, 1])')
        plan['set'].setdefault(str(frame), []).append([param, parsed])
    for t in a.travel or []:
        frame, state = frame_spec(t, 'travel')
        plan['travel'].setdefault(str(frame), []).append(state)
    return plan


def run_probe(godot, project, plan, timeout):
    """(summary dict or None, marker lines, harness reason or None)."""
    tmp = pathlib.Path(tempfile.mkdtemp(prefix='godot-tree-probe-'))
    try:
        script = tmp / 'tree_probe_run.gd'
        script.write_text(PROBE, encoding='utf-8')
        cmd = [godot, '--headless', '-l', 'en', '--path', str(project), '--quit-after', str(plan['frames'] + 300),
               '-s', str(script), '--', json.dumps(plan)]
        try:
            r = subprocess.run(cmd, capture_output=True, timeout=timeout)
        except subprocess.TimeoutExpired:
            return None, [], f'Godot timed out after {timeout}s'
        except OSError as e:
            return None, [], f'Godot did not start: {e}'
        out = ANSI.sub('', r.stdout.decode('utf-8', 'replace') + '\n' + r.stderr.decode('utf-8', 'replace'))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    err = re.search(r'^TREE_PROBE_ERROR (.*)$', out, re.M)
    if err:
        return None, [], err.group(1)
    m = re.search(r'^TREE_SUMMARY (\{.*\})\s*$', out, re.M)
    if not m or not re.search(r'^TREE_PROBE_DONE', out, re.M):
        return None, [], 'the probe printed no TREE_PROBE_DONE sentinel:\n' + '\n'.join(out.strip().splitlines()[-8:])
    markers = []
    lines = out.splitlines()
    for i, line in enumerate(lines):
        if MARKER.search(line) and 'ObjectDB instances were leaked' not in line:
            markers.append(line.strip())
    return json.loads(m.group(1)), markers, None


def state_at(states, frame):
    now = ''
    for f, s in states:
        if f <= frame:
            now = s
    return now


def judge(summary, markers, a):
    fails = [f'the run printed {m}' for m in markers]
    for e in a.expect or []:
        frame, want = frame_spec(e, 'expect')
        got = state_at(summary['states'], frame)
        if got != want:
            fails.append(f'frame {frame}: state {got!r}, expected {want!r}')
    if a.expect_moved:
        want = [float(x) for x in a.expect_moved.split(',')]
        got = summary['moved']
        if len(want) != 3 or any(abs(g - w) > a.tolerance for g, w in zip(got, want)):
            fails.append(f'moved {[round(g, 4) for g in got]}, expected {want} +- {a.tolerance}')
    if a.expect_events is not None and len(summary['events']) != a.expect_events:
        fails.append(f'{len(summary["events"])} animation events, expected {a.expect_events}')
    total = summary['moved']
    length = sum(c * c for c in total) ** 0.5
    back = 0
    if length > 1e-6:
        back = sum(1 for s in summary['steps'] if sum(c * t for c, t in zip(s, total)) / length < -1e-4)
    summary['backsteps'] = back
    if back:
        fails.append(f'{back} frames moved backwards against the run\'s direction (a loop that does not wrap)')
    return fails


def probe(argv, godot):
    """The whole command for parsed args; returns (exit code, summary)."""
    ap = parser()
    a = ap.parse_args(argv)
    return probe_args(a, godot)


def probe_args(a, godot):
    if not godot:
        print('tree_probe: UNVERIFIED no Godot: pass --godot PATH or set GODOT_BIN')
        return 3, None
    if not (pathlib.Path(a.project) / 'project.godot').is_file():
        print(f'tree_probe: UNVERIFIED {a.project} has no project.godot')
        return 3, None
    try:
        plan = build_plan(a)
        for e in a.expect or []:
            frame_spec(e, 'expect')
    except ValueError as e:
        print(f'tree_probe: refused: {e}')
        return 1, None
    summary, markers, harness = run_probe(godot, a.project, plan, a.timeout)
    if harness:
        print(f'tree_probe: UNVERIFIED {harness}')
        return 3, None
    fails = judge(summary, markers, a)
    for f, s in summary['states']:
        print(f'frame {f}: {s}')
    for f, name in summary['events']:
        print(f'event {name} at frame {f}')
    print(f'moved {[round(c, 4) for c in summary["moved"]]} (tree space), '
          f'{[round(c, 4) for c in summary["moved_world"]]} (world, through the bridge)')
    for f in fails:
        print(f'FAIL {f}')
    if a.json_out:
        pathlib.Path(a.json_out).write_text(json.dumps(dict(summary, fails=fails), indent=1) + '\n', encoding='utf-8')
    checks = len(a.expect or []) + bool(a.expect_moved) + (a.expect_events is not None)
    print(f'tree_probe: {"FAIL" if fails else "PASS"} {summary["frames"]} frames, {len(summary["states"])} states, '
          f'{checks} expectations, {len(fails)} failed')
    return (2 if fails else 0), summary


# ----------------------------------------------------------------------------- selftest

FIXTURE_GD = r'''extends Node3D
## A courier whose clips and tree are built in code: idle, walk (1 m/s), run (2 m/s) in a
## BlendSpace1D "Locomotion" keyed by speed; "Jump" (0.5 s, plays once, back at its end); "Sprint"
## (loops, its only way out is at its end, which a looping clip never reaches).

const Bridge = preload("animation_bridge.gd")

@export var start_auto: bool = true


func _clip(length: float, loop: int, metres: float, steps: bool) -> Animation:
	var clip: Animation = Animation.new()
	clip.length = length
	clip.loop_mode = loop
	var track: int = clip.add_track(Animation.TYPE_POSITION_3D)
	clip.track_set_path(track, NodePath("Skeleton3D:Root"))
	clip.position_track_insert_key(track, 0.0, Vector3.ZERO)
	clip.position_track_insert_key(track, length, Vector3(0, 0, metres))
	if steps:
		var calls: int = clip.add_track(Animation.TYPE_METHOD)
		clip.track_set_path(calls, NodePath("AnimationBridge"))
		clip.track_insert_key(calls, 0.25, {"method": "anim_event", "args": [&"foot_left"]})
		clip.track_insert_key(calls, 0.75, {"method": "anim_event", "args": [&"foot_right"]})
	return clip


func _ready() -> void:
	var skeleton: Skeleton3D = Skeleton3D.new()
	skeleton.name = "Skeleton3D"
	skeleton.add_bone("Root")
	add_child(skeleton)
	var player: AnimationPlayer = AnimationPlayer.new()
	player.name = "AnimationPlayer"
	add_child(player)
	var lib: AnimationLibrary = AnimationLibrary.new()
	lib.add_animation(&"idle", _clip(1.0, Animation.LOOP_LINEAR, 0.0, false))
	lib.add_animation(&"walk", _clip(1.0, Animation.LOOP_LINEAR, 1.0, true))
	lib.add_animation(&"run", _clip(1.0, Animation.LOOP_LINEAR, 2.0, true))
	lib.add_animation(&"jump", _clip(0.5, Animation.LOOP_NONE, 0.0, false))
	player.add_animation_library(&"", lib)
	var locomotion: AnimationNodeBlendSpace1D = AnimationNodeBlendSpace1D.new()
	for point: Array in [[&"idle", 0.0], [&"walk", 1.0], [&"run", 2.0]]:
		var node: AnimationNodeAnimation = AnimationNodeAnimation.new()
		node.animation = point[0]
		locomotion.add_blend_point(node, point[1], -1, point[0])
	locomotion.min_space = 0.0
	locomotion.max_space = 2.0
	var machine: AnimationNodeStateMachine = AnimationNodeStateMachine.new()
	machine.add_node(&"Locomotion", locomotion)
	for state: Array in [[&"Jump", &"jump"], [&"Sprint", &"run"]]:
		var anim: AnimationNodeAnimation = AnimationNodeAnimation.new()
		anim.animation = state[1]
		machine.add_node(state[0], anim)
	var start: AnimationNodeStateMachineTransition = AnimationNodeStateMachineTransition.new()
	if start_auto:
		start.advance_mode = AnimationNodeStateMachineTransition.ADVANCE_MODE_AUTO
	machine.add_transition(&"Start", &"Locomotion", start)
	for pair: Array in [[&"Locomotion", &"Jump"], [&"Locomotion", &"Sprint"]]:
		machine.add_transition(pair[0], pair[1], AnimationNodeStateMachineTransition.new())
	for back: StringName in [&"Jump", &"Sprint"]:
		var at_end: AnimationNodeStateMachineTransition = AnimationNodeStateMachineTransition.new()
		at_end.switch_mode = AnimationNodeStateMachineTransition.SWITCH_MODE_AT_END
		at_end.advance_mode = AnimationNodeStateMachineTransition.ADVANCE_MODE_AUTO
		machine.add_transition(back, &"Locomotion", at_end)
	var tree: AnimationTree = AnimationTree.new()
	tree.name = "AnimationTree"
	tree.tree_root = machine
	tree.anim_player = NodePath("../AnimationPlayer")
	tree.root_motion_track = NodePath("Skeleton3D:Root")
	add_child(tree)
	var bridge: Node = Bridge.new()
	bridge.name = "AnimationBridge"
	bridge.tree = tree
	add_child(bridge)
'''

SCENE_TSCN = '''[gd_scene format=3]

[ext_resource type="Script" path="courier_anim_fixture.gd" id="1"]

[node name="Courier" type="Node3D"]
script = ExtResource("1")
start_auto = {start_auto}
'''


def selftest(godot):
    if not godot:
        print('tree_probe: UNVERIFIED no Godot for the selftest: pass --godot PATH or set GODOT_BIN')
        return 3
    tmp = pathlib.Path(tempfile.mkdtemp(prefix='godot-tree-probe-selftest-'))
    failed = []

    def check(name, cond, detail=''):
        if not cond:
            failed.append(f'{name} {detail}'.strip())
        print(f'{"ok  " if cond else "FAIL"} {name} {detail}'.rstrip())

    try:
        proj = tmp / 'proj'
        proj.mkdir()
        (proj / 'project.godot').write_text('config_version=5\n\n[application]\n\nconfig/name="GodotTreeProbeSelftest"\n',
                                           encoding='utf-8')
        shutil.copy2(BRIDGE_GD, proj / 'animation_bridge.gd')
        (proj / 'courier_anim_fixture.gd').write_text(FIXTURE_GD, encoding='utf-8')
        (proj / 'courier_anim.tscn').write_text(SCENE_TSCN.format(start_auto='true'), encoding='utf-8')
        (proj / 'courier_stuck.tscn').write_text(SCENE_TSCN.format(start_auto='false'), encoding='utf-8')
        base = ['--project', str(proj), '--scene', 'res://courier_anim.tscn', '--tree', 'AnimationTree',
                '--bridge', 'AnimationBridge']
        blend = 'parameters/Locomotion/blend_position'

        code, s = probe(base + ['--set', f'1:{blend}=0', '--travel', '30:Jump', '--frames', '90',
                                '--expect', '10:Locomotion', '--expect', '30:Jump', '--expect', '70:Locomotion'], godot)
        check('a one-shot state plays and comes back at its end', code == 0, f'exit {code} {s and s["states"]}')

        # the update that enters a state carries no root motion: 2 s of motion takes 121 updates
        code, s = probe(base + ['--set', f'1:{blend}=2', '--frames', '121', '--expect-moved', '0,0,4', '--tolerance', '0.01',
                                '--expect-events', '4'], godot)
        check('run root motion: 2 m/s for 2 s across a loop, no backward frame', code == 0 and s and s['backsteps'] == 0,
              f'exit {code} moved {s and s["moved"]}')
        check('method-track events reach the bridge signal, two per loop', bool(s) and len(s['events']) == 4,
              f'{s and s["events"]}')

        code, s = probe(base + ['--set', f'1:{blend}=1.5', '--frames', '61', '--expect-moved', '0,0,1.5', '--tolerance',
                                '0.01'], godot)
        check('a blend between walk and run moves at the blended speed', code == 0, f'exit {code} moved {s and s["moved"]}')

        code, s = probe(base + ['--set', f'1:{blend}=2', '--frames', '61', '--yaw', '90'], godot)
        world = s['moved_world'] if s else [0, 0, 0]
        check('the bridge turns root motion into world space (yaw 90: +Z becomes +X)',
              code == 0 and abs(world[0] - 2.0) < 0.01 and abs(world[2]) < 0.01, f'{world} tree {s and s["moved"]}')

        code, s = probe(base + ['--set', f'1:{blend}=2', '--travel', '20:Sprint', '--frames', '200',
                                '--expect', '200:Locomotion'], godot)
        check('a looping state whose only exit is at its end never leaves (exit 2)', code == 2
              and bool(s) and state_at(s['states'], 200) == 'Sprint', f'exit {code} {s and s["states"]}')

        stuck = ['--project', str(proj), '--scene', 'res://courier_stuck.tscn', '--tree', 'AnimationTree']
        code, s = probe(stuck + ['--frames', '30', '--expect', '30:Locomotion'], godot)
        check('a Start transition left on Enabled never leaves Start (exit 2)', code == 2
              and bool(s) and state_at(s['states'], 30) == 'Start', f'exit {code} {s and s["states"]}')

        code, _ = probe(['--project', str(proj), '--scene', 'res://missing.tscn', '--tree', 'AnimationTree'], godot)
        check('a scene that does not load is a harness error', code == 3, f'exit {code}')
        code, _ = probe(['--project', str(proj), '--scene', 'res://courier_anim.tscn', '--tree', 'NoTree'], godot)
        check('a missing tree is a harness error', code == 3, f'exit {code}')
        code, _ = probe(base, None)
        check('no Godot is a harness error', code == 3, f'exit {code}')
        code, _ = probe(base + ['--set', 'zero:x=1'], godot)
        check('a malformed --set is refused', code == 1, f'exit {code}')
        try:
            probe(['--no-such-flag'], godot)
            usage = 0
        except SystemExit as e:
            usage = e.code
        check('an unknown flag exits 1', usage == 1, f'exit {usage}')
        for leftover in ('.godot', 'animation_bridge.gd.uid'):
            check(f'the probe wrote no {leftover} into the project', not (proj / leftover).exists())
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print(json.dumps({'selftest': 'pass' if not failed else 'fail', 'failed': failed}))
    return 0 if not failed else 1


def parser():
    ap = UsageParser(prog='tree_probe.py', description=__doc__.split('\n')[0])
    ap.add_argument('--project', default='.', help='the Godot project folder (imported)')
    ap.add_argument('--scene', help='res:// path of the scene to load')
    ap.add_argument('--tree', help='the AnimationTree, relative to the scene root')
    ap.add_argument('--bridge', help='a node running animation_bridge.gd, relative to the scene root')
    ap.add_argument('--playback', default='parameters/playback', help='the state machine playback parameter')
    ap.add_argument('--frames', type=int, default=120)
    ap.add_argument('--fps', type=int, default=60)
    ap.add_argument('--yaw', type=float, default=0.0)
    ap.add_argument('--set', action='append', metavar='FRAME:PARAM=JSON')
    ap.add_argument('--travel', action='append', metavar='FRAME:STATE')
    ap.add_argument('--expect', action='append', metavar='FRAME:STATE')
    ap.add_argument('--expect-moved', metavar='X,Y,Z')
    ap.add_argument('--expect-events', type=int)
    ap.add_argument('--tolerance', type=float, default=0.05)
    ap.add_argument('--json-out', metavar='FILE')
    ap.add_argument('--timeout', type=int, default=300, help='seconds for the Godot run (default 300)')
    ap.add_argument('--godot', metavar='PATH', help='the Godot binary (default $GODOT_BIN)')
    ap.add_argument('--selftest', action='store_true')
    return ap


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ['selftest']:
        argv = ['--selftest', *argv[1:]]
    a = parser().parse_args(argv)
    godot = resolve_godot(a.godot)
    if a.selftest:
        return selftest(godot)
    if not a.scene or not a.tree:
        parser().error('--scene and --tree are required')
    if a.frames < 1 or a.fps < 1:
        parser().error('--frames and --fps are at least 1')
    code, _ = probe_args(a, godot)
    return code


if __name__ == '__main__':
    sys.exit(main())
