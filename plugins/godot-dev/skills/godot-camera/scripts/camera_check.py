#!/usr/bin/env python3
"""camera_check.py — flag the camera set-ups that jitter or clip, and test this skill's cameras.

Reads the .tscn files of a project without running it:
  WARN idle-smoothing   physics interpolation off: a Camera2D with position smoothing on the idle
                        tick (the default process_callback) under a physics body; the body moves
                        on ticks, the camera every frame, and the body shakes against the screen
  WARN idle-with-interpolation
                        physics interpolation on: a Camera2D on the idle tick; the engine runs it
                        on the physics tick anyway and prints "WARNING: Camera2D overridden to
                        physics process mode due to use of physics interpolation." when it enters
                        the tree, which fails any gate that counts WARNING lines
  NOTE arm-on-body      a SpringArm3D under a physics body with no script: nothing excludes the
                        body, so a cast that crosses it pulls the camera in
A camera or arm with a script attached is skipped (the script may set these at runtime).

  camera_check.py /path/to/project
  camera_check.py . --strict                 # warnings fail
  camera_check.py --selftest                 # lint fixtures, then the resources run in Godot

The selftest runs this skill's resources/ headless in a temp project under the Godot in
$GODOT_BIN (or --godot PATH): the follow after N ticks, the jitter of idle against physics
smoothing (reversals of the target's offset from the camera centre), look-ahead, limits from a
rectangle and a TileMapLayer, snap, shake decay and restore, the spring arm against a wall and the
body's own capsule, the 3D follow with and without physics interpolation, the 2D centre with it,
and the engine's WARNING for an idle Camera2D under interpolation.

The last line is `camera_check: PASS|FAIL|UNVERIFIED ...`.
Exit codes: 0 pass · 2 a warning under --strict · 3 not a project, unreadable, or (selftest) no
Godot binary or no sentinel · 1 usage error or a failed selftest.
"""
import argparse
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
RESOURCES = HERE.parent / 'resources'

BODIES_2D = {'CharacterBody2D', 'RigidBody2D', 'AnimatableBody2D'}
BODIES_3D = {'CharacterBody3D', 'RigidBody3D', 'AnimatableBody3D', 'StaticBody3D', 'VehicleBody3D'}
NODE_RE = re.compile(r'^\[node\s+(.*)\]\s*$')
ATTR_RE = re.compile(r'(\w+)="([^"]*)"')


class UsageParser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        self.exit(1, f'{self.prog}: error: {message}\n')


def parse_nodes(text):
    """[(path, type, {prop: value})] for each [node] of a .tscn, in file order."""
    nodes, current = [], None
    for line in text.splitlines():
        m = NODE_RE.match(line)
        if m:
            attrs = dict(ATTR_RE.findall(m.group(1)))
            parent = attrs.get('parent')
            name = attrs.get('name', '')
            path = '.' if parent is None else (name if parent == '.' else f'{parent}/{name}')
            current = (path, attrs.get('type', ''), {})
            nodes.append(current)
            continue
        if line.startswith('['):
            current = None
            continue
        if current is not None and ' = ' in line:
            key, _, value = line.partition(' = ')
            current[2][key.strip()] = value.strip()
    return nodes


def ancestors(path):
    parts = path.split('/') if path != '.' else []
    return ['.'] + ['/'.join(parts[:i]) for i in range(1, len(parts))] if parts else []


def interpolation_on(project_text):
    section = None
    for line in project_text.splitlines():
        m = re.match(r'^\[([^\]]+)\]', line)
        if m:
            section = m.group(1)
        elif section == 'physics' and re.match(r'^common/physics_interpolation\s*=\s*true', line):
            return True
    return False


def lint(root, strict=False):
    project = root / 'project.godot'
    if not project.is_file():
        print(f'camera_check: UNVERIFIED {root} has no project.godot')
        return 3
    try:
        interp = interpolation_on(project.read_text(encoding='utf-8', errors='replace'))
        scenes = [p for p in sorted(root.rglob('*.tscn'))
                  if not any(part.startswith('.') for part in p.relative_to(root).parts)]
        texts = [(p, p.read_text(encoding='utf-8', errors='replace')) for p in scenes]
    except OSError as e:
        print(f'camera_check: UNVERIFIED cannot read {root}: {e}')
        return 3
    warnings = notes = cameras = 0
    for path, text in texts:
        rel = path.relative_to(root).as_posix()
        nodes = parse_nodes(text)
        types = {p: t for p, t, _ in nodes}
        for node_path, kind, props in nodes:
            if kind not in ('Camera2D', 'SpringArm3D', 'Camera3D'):
                continue
            cameras += 1
            if 'script' in props:
                continue
            up = [types.get(a, '') for a in ancestors(node_path)]
            idle = kind == 'Camera2D' and props.get('process_callback', '1') == '1'
            if idle and interp:
                warnings += 1
                print(f'WARN idle-with-interpolation {rel}: Camera2D "{node_path}" is on the idle tick with physics '
                      'interpolation on; the engine overrides it with a WARNING: set process_callback = 0')
            elif idle and props.get('position_smoothing_enabled') == 'true' and BODIES_2D & set(up):
                body = next(t for t in reversed(up) if t in BODIES_2D)
                warnings += 1
                print(f'WARN idle-smoothing {rel}: Camera2D "{node_path}" smooths on the idle tick under a {body}; '
                      'set process_callback = 0 (physics) or turn physics interpolation on')
            if kind == 'SpringArm3D' and BODIES_3D & set(up):
                notes += 1
                body = next(t for t in reversed(up) if t in BODIES_3D)
                print(f'NOTE arm-on-body {rel}: SpringArm3D "{node_path}" under a {body} with no script; '
                      'exclude the body with add_excluded_object(body.get_rid())')
    failed = strict and warnings
    print(f'camera_check: {"FAIL" if failed else "PASS"} {len(texts)} scenes, {cameras} cameras and arms, '
          f'{warnings} warnings, {notes} notes')
    return 2 if failed else 0


# ----------------------------------------------------------------------------------- selftest

SCENE_JITTER = '''[gd_scene format=3]

[sub_resource type="RectangleShape2D" id="1"]

[node name="Courier" type="CharacterBody2D"]

[node name="Shape" type="CollisionShape2D" parent="."]
shape = SubResource("1")

[node name="Rig" type="Node2D" parent="."]

[node name="Camera" type="Camera2D" parent="Rig"]
position_smoothing_enabled = true
'''
SCENE_STEADY = SCENE_JITTER.replace('position_smoothing_enabled = true',
                                    'position_smoothing_enabled = true\nprocess_callback = 0')
SCENE_ARM = '''[gd_scene format=3]

[node name="Courier" type="CharacterBody3D"]

[node name="SpringArm3D" type="SpringArm3D" parent="."]
spring_length = 4.0

[node name="Camera3D" type="Camera3D" parent="SpringArm3D"]
'''

TESTS_GD = r'''extends SceneTree
## The godot-camera selftest: one phase per run, chosen by the first argument after --.

const FollowCamera2D = preload("res://camera/follow_camera_2d.gd")
const OrbitCamera3D = preload("res://camera/orbit_camera_3d.gd")
const CameraShake = preload("res://camera/camera_shake.gd")

var checks := 0
var failed := 0


func check(name: String, ok: bool, detail: String = "") -> void:
	checks += 1
	if not ok:
		failed += 1
	print("CHECK %s %s %s" % [name, "ok" if ok else "FAIL", detail])


func finish(phase: String) -> void:
	print("USER_DIR %s" % OS.get_user_data_dir())
	print("CAMERA_TESTS_DONE phase=%s checks=%d failed=%d" % [phase, checks, failed])
	quit(1 if failed > 0 else 0)


func frames(n: int) -> void:
	for i in n:
		await process_frame


func ticks(n: int) -> void:
	for i in n:
		await physics_frame


class Runner2D extends CharacterBody2D:
	func _physics_process(_d: float) -> void:
		move_and_slide()


class Runner3D extends CharacterBody3D:
	func _physics_process(_d: float) -> void:
		move_and_slide()


## Per rendered frame: the target's x minus the camera centre's x, after everything moved.
class RelativeSampler extends Node:
	var target: Node2D
	var camera: Camera2D
	var rel: Array[float] = []
	func _process(_d: float) -> void:
		rel.append(target.global_position.x - camera.get_screen_center_position().x)


## How often the per-frame change of a series turns round: 0 for steady motion, high for a
## target that shakes against the camera.
static func reversals(series: Array[float]) -> int:
	var count := 0
	var last_sign := 0
	for i in range(1, series.size()):
		var d := series[i] - series[i - 1]
		if absf(d) < 0.01:
			continue
		var s := 1 if d > 0.0 else -1
		if last_sign != 0 and s != last_sign:
			count += 1
		last_sign = s
	return count


func runner_2d(at: Vector2, speed: float) -> Runner2D:
	var body := Runner2D.new()
	body.motion_mode = CharacterBody2D.MOTION_MODE_FLOATING
	body.collision_layer = 0
	body.collision_mask = 0
	body.position = at
	body.velocity = Vector2(speed, 0)
	root.add_child(body)
	return body


func follow_camera(target: Node2D) -> Camera2D:
	var cam: Camera2D = FollowCamera2D.new()
	cam.target_path = target.get_path()
	root.add_child(cam)
	cam.make_current()
	return cam


func sample_jitter(target: Node2D, cam: Camera2D, n: int) -> int:
	var sampler := RelativeSampler.new()
	sampler.target = target
	sampler.camera = cam
	sampler.process_priority = 100
	root.add_child(sampler)
	await frames(n)
	var count := reversals(sampler.rel.slice(int(n / 2.0)))
	sampler.queue_free()
	return count


func _initialize() -> void:
	var args := OS.get_cmdline_user_args()
	var phase := args[0] if args.size() > 0 else ""
	match phase:
		"follow2d":
			phase_follow2d()
		"shake":
			phase_shake()
		"orbit":
			phase_orbit()
		"smooth3d":
			phase_smooth3d(args[1] == "on")
		"smooth2d":
			phase_smooth2d()
		"idle_override":
			phase_idle_override()
		_:
			print("unknown phase %s" % phase)
			quit(1)


func phase_follow2d() -> void:
	await process_frame
	# 1. follows exactly, on the tick the target moved
	var body := runner_2d(Vector2(100, 50), 600.0)
	var cam := follow_camera(body)
	await ticks(10)
	await frames(1)
	check("follow_exact_after_ticks", cam.get_screen_center_position().is_equal_approx(body.global_position), "%s vs %s" % [cam.get_screen_center_position(), body.global_position])
	cam.queue_free()
	body.queue_free()
	await frames(2)
	# 2. the jitter: a smoothed child camera on the idle tick against a body on the physics tick
	body = runner_2d(Vector2.ZERO, 600.0)
	var child := Camera2D.new()
	child.position_smoothing_enabled = true
	body.add_child(child)
	child.make_current()
	var idle_reversals: int = await sample_jitter(body, child, 120)
	check("idle_smoothing_jitters", idle_reversals > 10, "reversals=%d" % idle_reversals)
	child.process_callback = Camera2D.CAMERA2D_PROCESS_PHYSICS
	child.reset_smoothing()
	var physics_reversals: int = await sample_jitter(body, child, 120)
	check("physics_smoothing_steady", physics_reversals == 0, "reversals=%d" % physics_reversals)
	body.queue_free()
	await frames(2)
	body = runner_2d(Vector2.ZERO, 600.0)
	cam = follow_camera(body)
	cam.position_smoothing_enabled = true
	cam.look_ahead_time = 0.2
	var follow_reversals: int = await sample_jitter(body, cam, 288)
	check("follow_camera_smoothing_steady", follow_reversals == 0, "reversals=%d" % follow_reversals)
	# 3. look-ahead: 600 px/s * 0.2 s = 120, capped at 96
	var lead := cam.global_position.x - body.global_position.x
	check("look_ahead_capped", absf(lead - cam.look_ahead_max) < 1.0, "lead=%.2f" % lead)
	cam.queue_free()
	body.queue_free()
	await frames(2)
	# 4. limits clamp the centre to the limit minus half the visible size over the zoom
	body = runner_2d(Vector2(5000, 5000), 0.0)
	cam = follow_camera(body)
	cam.fit_limits(Rect2(0, 0, 1000, 500))
	for zoom in [1.0, 2.0]:
		cam.zoom = Vector2(zoom, zoom)
		await ticks(2)
		await frames(1)
		var half := cam.get_viewport_rect().size / cam.zoom / 2.0
		var want := Vector2(1000, 500) - half
		check("limit_clamp_zoom_%d" % int(zoom), cam.get_screen_center_position().is_equal_approx(want), "%s want %s" % [cam.get_screen_center_position(), want])
	# 5. limits from a TileMapLayer's used cells
	var layer := TileMapLayer.new()
	var tiles := TileSet.new()
	tiles.tile_size = Vector2i(32, 32)
	layer.tile_set = tiles
	layer.position = Vector2(64, 0)
	root.add_child(layer)
	layer.set_cell(Vector2i(0, 0), 0, Vector2i.ZERO)
	layer.set_cell(Vector2i(9, 4), 0, Vector2i.ZERO)
	cam.fit_limits_to_layer(layer)
	check("limits_from_layer", cam.limit_left == 64 and cam.limit_top == 0 and cam.limit_right == 64 + 320 and cam.limit_bottom == 160, "%d %d %d %d" % [cam.limit_left, cam.limit_top, cam.limit_right, cam.limit_bottom])
	layer.queue_free()
	# 6. snap: a teleport lands at once even with smoothing on
	cam.limit_left = -10000000
	cam.limit_top = -10000000
	cam.limit_right = 10000000
	cam.limit_bottom = 10000000
	cam.position_smoothing_enabled = true
	cam.zoom = Vector2.ONE
	await ticks(30)
	body.global_position = Vector2(-3000, 200)
	cam.snap()
	await ticks(1)
	await frames(1)
	check("snap_teleport", cam.get_screen_center_position().is_equal_approx(body.global_position), "%s" % cam.get_screen_center_position())
	finish("follow2d")


func phase_shake() -> void:
	await process_frame
	var cam := Camera2D.new()
	cam.offset = Vector2(5, -3)
	root.add_child(cam)
	var shake: Node = CameraShake.new()
	shake.max_offset = Vector2(12, 8)
	shake.decay = 1.5
	cam.add_child(shake)
	await frames(1)
	shake.add_trauma(0.6)
	shake.add_trauma(0.6)
	check("trauma_clamped", is_equal_approx(shake.trauma, 1.0), "%.3f" % shake.trauma)
	var moved := false
	var bounded := true
	for i in 24:
		await frames(1)
		var o: Vector2 = shake.current_offset()
		var limit: Vector2 = shake.max_offset * shake.trauma * shake.trauma + Vector2(0.001, 0.001)
		if absf(o.x) > limit.x or absf(o.y) > limit.y:
			bounded = false
		if o.length() > 0.5:
			moved = true
	check("shake_moves", moved, "")
	check("shake_bounded_by_trauma_squared", bounded, "")
	check("trauma_decays_linearly", absf(shake.trauma - (1.0 - 1.5 * 24.0 / 60.0)) < 0.03, "%.3f" % shake.trauma)
	await frames(40)
	check("trauma_reaches_zero", shake.trauma == 0.0, "%.3f" % shake.trauma)
	check("offset_restored_2d", cam.offset == Vector2(5, -3), str(cam.offset))
	cam.queue_free()
	var cam3 := Camera3D.new()
	cam3.h_offset = 0.25
	root.add_child(cam3)
	var shake3: Node = CameraShake.new()
	shake3.max_offset = Vector2(0.3, 0.2)
	cam3.add_child(shake3)
	await frames(1)
	shake3.add_trauma(1.0)
	var moved3 := false
	for i in 10:
		await frames(1)
		if absf(cam3.h_offset - 0.25) > 0.01 or absf(cam3.v_offset) > 0.01:
			moved3 = true
	check("shake_moves_3d", moved3, "")
	await frames(60)
	check("offset_restored_3d", cam3.h_offset == 0.25 and cam3.v_offset == 0.0, "%.3f %.3f" % [cam3.h_offset, cam3.v_offset])
	finish("shake")


func capsule_body(at: Vector3) -> Runner3D:
	var body := Runner3D.new()
	var shape := CollisionShape3D.new()
	shape.shape = CapsuleShape3D.new()
	body.add_child(shape)
	body.position = at
	root.add_child(body)
	return body


func orbit_rig(target: Node3D, exclude: bool) -> Node3D:
	var rig: Node3D = OrbitCamera3D.new()
	rig.target_path = target.get_path()
	rig.exclude_target = exclude
	rig.min_pitch_degrees = -85.0
	root.add_child(rig)
	return rig


func phase_orbit() -> void:
	await process_frame
	var body := capsule_body(Vector3.ZERO)
	var rig := orbit_rig(body, true)
	rig.pitch = 0.0
	rig.apply_look(Vector2.ZERO)
	await ticks(3)
	check("arm_full_length_in_open", is_equal_approx(rig.arm.get_hit_length(), 4.0), "%.3f" % rig.arm.get_hit_length())
	check("pivot_above_target", rig.global_position.is_equal_approx(Vector3(0, 1.5, 0)), str(rig.global_position))
	var wall := StaticBody3D.new()
	var wall_shape := CollisionShape3D.new()
	var box := BoxShape3D.new()
	box.size = Vector3(10, 10, 0.2)
	wall_shape.shape = box
	wall.add_child(wall_shape)
	wall.position = Vector3(0, 1.5, 2.5)
	root.add_child(wall)
	await ticks(3)
	var hit: float = rig.arm.get_hit_length()
	check("wall_pulls_camera_in", hit < 2.4 - 0.19 and hit > 2.0, "%.3f" % hit)
	check("camera_at_hit", is_equal_approx(rig.camera.position.z, hit), "%.3f" % rig.camera.position.z)
	wall.queue_free()
	# a camera pitched low, under the pivot, sends the cast down through the body's own capsule
	var open_rig := orbit_rig(body, false)
	for r: Node3D in [rig, open_rig]:
		r.max_pitch_degrees = 80.0
		r.pitch = deg_to_rad(80.0)
		r.apply_look(Vector2.ZERO)
	await ticks(3)
	check("excluded_target_not_hit", is_equal_approx(rig.arm.get_hit_length(), 4.0), "%.3f" % rig.arm.get_hit_length())
	check("own_capsule_pulls_in_without_exclusion", open_rig.arm.get_hit_length() < 2.0, "%.3f" % open_rig.arm.get_hit_length())
	open_rig.queue_free()
	# pitch is clamped, yaw wraps
	rig.apply_look(Vector2(0, -10))
	check("pitch_clamped", is_equal_approx(rig.pitch, deg_to_rad(rig.max_pitch_degrees)), "%.3f" % rig.pitch)
	rig.yaw = 0.0
	rig.apply_look(Vector2(-PI / 2.0, 0))
	await frames(1)
	var forward: Vector3 = -(rig.camera as Camera3D).global_basis.z
	forward.y = 0.0
	var dir: Vector3 = rig.move_direction(Vector2(0, -1))
	check("stick_up_walks_away_from_camera", dir.is_equal_approx(forward.normalized()), "%s vs %s" % [dir, forward.normalized()])
	finish("orbit")


class PivotSampler extends Node:
	var rig: Node3D
	var last := 0.0
	var deltas: Array[float] = []
	func _process(_d: float) -> void:
		deltas.append(rig.global_position.x - last)
		last = rig.global_position.x


func phase_smooth3d(interpolate: bool) -> void:
	physics_interpolation = interpolate
	await process_frame
	var body := capsule_body(Vector3.ZERO)
	body.collision_layer = 0
	body.motion_mode = CharacterBody3D.MOTION_MODE_FLOATING
	body.velocity = Vector3(6, 0, 0)
	var rig := orbit_rig(body, true)
	var sampler := PivotSampler.new()
	sampler.rig = rig
	sampler.process_priority = 100
	root.add_child(sampler)
	await frames(60)
	var d := sampler.deltas.slice(20)
	var lo: float = d.min()
	var hi: float = d.max()
	if interpolate:
		check("interpolated_follow_even", lo > 0.0 and hi / lo < 1.05, "min=%.4f max=%.4f" % [lo, hi])
	else:
		check("raw_follow_uneven", lo < 0.001 and hi > 0.05, "min=%.4f max=%.4f" % [lo, hi])
	finish("smooth3d")


class CentreSampler extends Node:
	var camera: Camera2D
	var last := 0.0
	var deltas: Array[float] = []
	func _process(_d: float) -> void:
		var x := camera.get_screen_center_position().x
		deltas.append(x - last)
		last = x


func phase_smooth2d() -> void:
	physics_interpolation = true
	await process_frame
	var body := runner_2d(Vector2.ZERO, 600.0)
	var cam := follow_camera(body)
	var sampler := CentreSampler.new()
	sampler.camera = cam
	sampler.process_priority = 100
	root.add_child(sampler)
	await frames(60)
	var d := sampler.deltas.slice(20)
	var lo: float = d.min()
	var hi: float = d.max()
	check("interpolated_camera2d_centre_even", lo > 0.0 and hi / lo < 1.05, "min=%.4f max=%.4f" % [lo, hi])
	finish("smooth2d")


func phase_idle_override() -> void:
	physics_interpolation = true
	await process_frame
	var body := runner_2d(Vector2.ZERO, 600.0)
	var child := Camera2D.new()
	body.add_child(child)
	child.make_current()
	var sampler := CentreSampler.new()
	sampler.camera = child
	sampler.process_priority = 100
	root.add_child(sampler)
	await frames(60)
	var d := sampler.deltas.slice(20)
	var lo: float = d.min()
	var hi: float = d.max()
	# the property still reads idle; the engine runs it on the physics tick and warns once
	check("idle_camera_runs_interpolated", child.process_callback == Camera2D.CAMERA2D_PROCESS_IDLE and lo > 0.0 and hi / lo < 1.05, "min=%.4f max=%.4f" % [lo, hi])
	finish("idle_override")
'''

MARKER = re.compile(r'^\s*(SCRIPT ERROR:|SHADER ERROR:|ERROR:|WARNING:)|handle_crash:|Program crashed with signal', re.M)
PHASES = [  # phase, args, --fixed-fps, checks expected, the one marker line expected
    ('follow2d', [], 144, 9, None),
    ('shake', [], 60, 8, None),
    ('orbit', [], 60, 8, None),
    ('smooth3d', ['on'], 144, 1, None),
    ('smooth3d', ['off'], 144, 1, None),
    ('smooth2d', [], 144, 1, None),
    ('idle_override', [], 144, 1,
     'WARNING: Camera2D overridden to physics process mode due to use of physics interpolation.'),
]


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


def selftest(godot_flag):
    failures = []
    tmp = pathlib.Path(tempfile.mkdtemp(prefix='godot-camera-check-'))
    user_dirs = set()
    try:
        # 1. the lint, without Godot
        cases = []
        for label, scene, extra, argv, want, needle in [
                ('idle smoothing under a body', SCENE_JITTER, '', ['--strict'], 2, 'WARN idle-smoothing'),
                ('physics smoothing', SCENE_STEADY, '', ['--strict'], 0, '0 warnings'),
                ('idle with interpolation', SCENE_STEADY.replace('process_callback = 0', ''), '[physics]\n\ncommon/physics_interpolation=true\n', ['--strict'], 2, 'WARN idle-with-interpolation'),
                ('physics with interpolation', SCENE_STEADY, '[physics]\n\ncommon/physics_interpolation=true\n', ['--strict'], 0, '0 warnings'),
                ('arm on a body', SCENE_ARM, '', ['--strict'], 0, 'NOTE arm-on-body')]:
            d = tmp / f'lint_{len(cases)}'
            d.mkdir()
            (d / 'project.godot').write_text(f'config_version=5\n\n[application]\n\nconfig/name="Lint"\n\n{extra}', encoding='utf-8')
            (d / 'courier.tscn').write_text(scene, encoding='utf-8')
            cases.append((label, [str(d)] + argv, want, needle))
        cases += [('not a project', [str(tmp)], 3, 'UNVERIFIED'), ('bad flag', ['--no-such-flag'], 1, '')]
        for label, argv, want, needle in cases:
            r = subprocess.run([sys.executable, '-B', __file__] + argv, capture_output=True, text=True, timeout=60)
            ok = r.returncode == want and needle in r.stdout
            print(f'{"ok" if ok else "FAIL"}: lint {label}: exit {r.returncode} (want {want})')
            if not ok:
                failures.append(f'lint {label}')
                print(r.stdout[-600:] + r.stderr[-300:])
        # 2. the resources, in Godot
        godot = resolve_godot(godot_flag)
        if not godot:
            print('camera_check: UNVERIFIED selftest: no Godot binary (set GODOT_BIN or pass --godot)')
            return 3
        project = tmp / 'project'
        (project / 'camera').mkdir(parents=True)
        for name in ('follow_camera_2d.gd', 'orbit_camera_3d.gd', 'camera_shake.gd'):
            shutil.copyfile(RESOURCES / name, project / 'camera' / name)
        (project / 'project.godot').write_text(
            'config_version=5\n\n[application]\n\nconfig/name="GodotCameraCheckSelftest"\n', encoding='utf-8')
        (project / 'tests.gd').write_text(TESTS_GD, encoding='utf-8')
        sentinels = 0
        for phase, args, fps, want, expected in PHASES:
            label = f'{phase} {" ".join(args)} @{fps}fps'.replace('  ', ' ')
            code, out = run_godot(godot, project, ['--fixed-fps', str(fps), '--quit-after', '4000',
                                                   '-s', 'res://tests.gd', '--', phase] + args)
            for m in re.finditer(r'^USER_DIR (.+)$', out, re.M):
                user_dirs.add(m.group(1).strip())
            for line in out.splitlines():
                if line.startswith('CHECK ') and ' FAIL' in line:
                    print(f'  {line}')
            done = re.search(r'^CAMERA_TESTS_DONE phase=(\w+) checks=(\d+) failed=(\d+)', out, re.M)
            markers = [line.strip() for line in out.splitlines() if MARKER.search(line)]
            if done is None:
                print(f'UNVERIFIED: {label}: no CAMERA_TESTS_DONE line (exit {code})')
                print('\n'.join('  ' + l for l in out.splitlines()[-12:]))
                continue
            sentinels += 1
            if expected:
                unexpected = [m for m in markers if expected not in m]
                ok = int(done.group(3)) == 0 and int(done.group(2)) == want and len(markers) == 1 and not unexpected
            else:
                unexpected = markers
                ok = int(done.group(3)) == 0 and int(done.group(2)) == want and not markers and code == 0
            print(f'{"ok" if ok else "FAIL"}: {label}: {done.group(2)}/{want} checks, {done.group(3)} failed, '
                  f'{len(markers)} marker lines' + (f' (expected: {expected})' if expected else f', exit {code}'))
            for m in unexpected[:6]:
                print(f'  {m}')
            if not ok:
                failures.append(label)
        if sentinels < len(PHASES):
            print(f'camera_check: UNVERIFIED selftest: {len(PHASES) - sentinels} Godot runs printed no sentinel')
            return 3
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
        for d in user_dirs:
            if pathlib.Path(d).name == 'GodotCameraCheckSelftest':
                shutil.rmtree(d, ignore_errors=True)
    if failures:
        print(f'camera_check: FAIL selftest: {len(failures)} failed: {", ".join(failures)}')
        return 1
    print(f'camera_check: PASS selftest: {len(cases)} lint cases, {len(PHASES)} Godot runs')
    return 0


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] == 'selftest':
        argv = ['--selftest'] + argv[1:]
    ap = UsageParser(description=__doc__.split('\n')[0])
    ap.add_argument('project', nargs='?', help='a Godot project folder (holds project.godot)')
    ap.add_argument('--strict', action='store_true', help='warnings fail the check')
    ap.add_argument('--selftest', action='store_true', help='lint fixtures, then run the resources in Godot')
    ap.add_argument('--godot', metavar='PATH', help='Godot binary for the selftest (default $GODOT_BIN)')
    a = ap.parse_args(argv)
    if a.selftest:
        return selftest(a.godot)
    if not a.project:
        ap.error('a project folder is required (or --selftest)')
    return lint(pathlib.Path(a.project).resolve(), a.strict)


if __name__ == '__main__':
    sys.exit(main())
