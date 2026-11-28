#!/usr/bin/env python3
"""physics_probe.py — run a scene headless and say which collision signals can never fire.

Runs resources/collision_probe.gd (from this skill, by absolute path, so nothing is copied into
the project) against one scene of a Godot project: it lists every collision object with its
layer and mask, every pair where one object's mask holds the other's layer, the connected signals
that cannot fire as the scene is set up, and how often each connected signal did fire in N
physics ticks.

  physics_probe.py /path/to/project res://levels/rooftop_route.tscn
  physics_probe.py . res://gate_room.tscn --ticks 300 --pairs
  physics_probe.py --selftest

Findings (each a FAIL line, exit 2): monitoring-off, contact-monitor-off, no-shape, mask-empty,
mask-direction, not-monitorable (reference/layers.md says what each means and the fix). An engine
error printed while the scene loaded or ran (a missing resource, a script error) also fails the
check. Scripts with class_name need the project imported once (`godot --headless --import`) or
they fail to load here. --pairs prints the PAIR lines too.

The selftest needs Godot ($GODOT_BIN or --godot PATH). It probes a scene holding each mis-set-up
signal (5 findings) and the same scene corrected (0 findings, every signal fires), then runs the
cases of this skill headless in temp projects: each "never fires" cause beside its fix in 2D and
in 3D under GodotPhysics3D and Jolt, tunnelling with and without continuous collision detection,
one-way masks between moving bodies, pinning and pushing rigid bodies, ray queries, and changing
`monitoring` or adding a collision object inside a signal (the engine error, then the deferred
call).

The last line is `physics_probe: PASS|FAIL|UNVERIFIED ...`.
Exit codes: 0 pass · 2 a finding or an engine error · 3 no Godot binary, no project, or the probe
printed no sentinel · 1 usage error or a failed selftest.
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
PROBE = HERE.parent / 'resources' / 'collision_probe.gd'
MARKER = re.compile(r'^\s*(SCRIPT ERROR:|SHADER ERROR:|ERROR:|WARNING:)|handle_crash:|Program crashed with signal')


class UsageParser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        self.exit(1, f'{self.prog}: error: {message}\n')


def resolve_godot(flag):
    godot = flag or os.environ.get('GODOT_BIN', '')
    if godot.endswith('.app') or godot.endswith('.app/'):
        godot = os.path.join(godot.rstrip('/'), 'Contents', 'MacOS', 'Godot')
    return godot


def run_godot(godot, project, args, timeout=180):
    cmd = [godot, '--headless', '-l', 'en', '--path', str(project)] + args
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=timeout)
        out = (r.stdout + b'\n' + r.stderr).decode('utf-8', 'replace')
        return r.returncode, re.sub(r'\x1b\[[0-9;]*m', '', out)
    except subprocess.TimeoutExpired as e:
        out = ((e.stdout or b'') + b'\n' + (e.stderr or b'')).decode('utf-8', 'replace')
        return None, re.sub(r'\x1b\[[0-9;]*m', '', out)
    except OSError as e:
        return None, str(e)


def probe(godot, project, scene, ticks, pairs=False, quiet=False):
    """Run the probe; print its facts and the verdict; return (exit code, findings, fired)."""
    say = (lambda *_: None) if quiet else print
    if not godot:
        say('physics_probe: UNVERIFIED no Godot binary: set GODOT_BIN or pass --godot PATH')
        return 3, [], {}
    if not (pathlib.Path(project) / 'project.godot').is_file():
        say(f'physics_probe: UNVERIFIED {project} has no project.godot')
        return 3, [], {}
    code, out = run_godot(godot, project, ['--fixed-fps', '60', '--quit-after', str(ticks + 600),
                                           '-s', str(PROBE), '--', scene, str(ticks)])
    done = re.search(r'^COLLISION_PROBE_DONE objects=(\d+) findings=(\d+) ticks=(\d+)', out, re.M)
    findings = re.findall(r'^FINDING (\S+) (\S+) (.*)$', out, re.M)
    fired = {f'{m[0]} {m[1]}': int(m[2]) for m in re.findall(r'^FIRED (\S+) (\S+) (\d+)$', out, re.M)}
    markers = []
    for line in out.splitlines():
        if MARKER.search(line) and line.strip() not in markers:
            markers.append(line.strip())
    for line in out.splitlines():
        if line.startswith(('OBJECT ', 'NOTE ')) or (pairs and line.startswith('PAIR ')):
            say(line)
    for key, count in fired.items():
        say(f'FIRED {key} {count}')
    for kind, where, why in findings:
        say(f'FAIL {kind} {where}: {why}')
    for m in markers[:10]:
        say(f'FAIL engine: {m}')
    if done is None:
        say(f'physics_probe: UNVERIFIED the probe printed no COLLISION_PROBE_DONE line (exit {code})')
        for line in out.splitlines()[-8:]:
            say(f'  {line}')
        return 3, findings, fired
    failed = bool(findings) or bool(markers)
    say(f'physics_probe: {"FAIL" if failed else "PASS"} {scene}: {done.group(1)} collision objects, '
        f'{len(findings)} findings, {len(markers)} engine errors, {len(fired)} connected signals over {done.group(3)} ticks')
    return (2 if failed else 0), findings, fired


# ----------------------------------------------------------------------------------- selftest

HOOKS_GD = '''extends Node2D
## Receives the fixture's signals.

func _on_body(_body: Node) -> void:
\tpass


func _on_area(_area: Area2D) -> void:
\tpass
'''


def fixture_scene(broken):
    """The courier on a rooftop, with each connected signal set up wrong (broken) or right."""
    def flag(bad, good):
        return bad if broken else good
    return f'''[gd_scene format=3]

[ext_resource type="Script" path="hooks.gd" id="1"]

[sub_resource type="RectangleShape2D" id="box"]
size = Vector2(32, 32)

[sub_resource type="RectangleShape2D" id="floor"]
size = Vector2(200, 20)

[node name="Rooftop" type="Node2D"]
script = ExtResource("1")

[node name="Courier" type="CharacterBody2D" parent="."]
collision_layer = 2
collision_mask = 36

[node name="Shape" type="CollisionShape2D" parent="Courier"]
shape = SubResource("box")

[node name="Gate" type="Area2D" parent="."]
collision_layer = 128
collision_mask = 2
monitoring = {flag("false", "true")}

[node name="Shape" type="CollisionShape2D" parent="Gate"]
shape = SubResource("box")

[node name="Sensor" type="Area2D" parent="."]
collision_layer = 4
collision_mask = {flag("1", "2")}

[node name="Shape" type="CollisionShape2D" parent="Sensor"]
shape = SubResource("box")

[node name="Parcel" type="Area2D" parent="."]
position = Vector2(200, 0)
collision_layer = 256
collision_mask = 16

[node name="Shape" type="CollisionShape2D" parent="Parcel"]
shape = SubResource("box")

[node name="Beacon" type="Area2D" parent="."]
position = Vector2(200, 0)
collision_layer = 16
collision_mask = 0
monitoring = false
monitorable = {flag("false", "true")}

[node name="Shape" type="CollisionShape2D" parent="Beacon"]
shape = SubResource("box")

[node name="Crate" type="RigidBody2D" parent="."]
position = Vector2(400, 0)
collision_layer = 8
collision_mask = 32
contact_monitor = {flag("false", "true")}
max_contacts_reported = {flag("0", "4")}

[node name="Shape" type="CollisionShape2D" parent="Crate"]
shape = SubResource("box")

[node name="Ledge" type="StaticBody2D" parent="."]
position = Vector2(400, 60)
collision_layer = 32
collision_mask = 0

[node name="Shape" type="CollisionShape2D" parent="Ledge"]
shape = SubResource("floor")

[node name="Sentry" type="StaticBody2D" parent="."]
position = Vector2(600, 0)
collision_layer = 64
collision_mask = 0

[node name="Shape" type="CollisionShape2D" parent="Sentry"]
shape = SubResource("box")
disabled = {flag("true", "false")}

[connection signal="body_entered" from="Gate" to="." method="_on_body"]
[connection signal="body_entered" from="Sensor" to="." method="_on_body"]
[connection signal="area_entered" from="Parcel" to="." method="_on_area"]
[connection signal="body_entered" from="Crate" to="." method="_on_body"]
'''

CASES_GD = r'''extends SceneTree
## The godot-physics selftest: each "never fires" cause next to its fix, run headless.
## Phases: 2d, 3d ENGINE, queries, blocked and add_blocked (each expects one engine error),
## deferred, add_deferred.

var checks := 0
var failed := 0
var counts: Dictionary = {}


func check(name: String, ok: bool, detail: String = "") -> void:
	checks += 1
	if not ok:
		failed += 1
	print("CHECK %s %s %s" % [name, "ok" if ok else "FAIL", detail])


func finish(phase: String) -> void:
	print("USER_DIR %s" % OS.get_user_data_dir())
	print("PHYSICS_TESTS_DONE phase=%s checks=%d failed=%d" % [phase, checks, failed])
	quit(1 if failed > 0 else 0)


func ticks(n: int) -> void:
	for i in n:
		await physics_frame


func counter(key: String) -> Callable:
	counts[key] = 0
	return func(_x: Variant = null) -> void: counts[key] += 1


# ---------------------------------------------------------------- builders, 2D and 3D

var dim := 2


func shape(size: float) -> Node:
	if dim == 2:
		var c2 := CollisionShape2D.new()
		var r := RectangleShape2D.new()
		r.size = Vector2(size, size)
		c2.shape = r
		return c2
	var c3 := CollisionShape3D.new()
	var b := BoxShape3D.new()
	b.size = Vector3(size, size, size) / 32.0
	c3.shape = b
	return c3


func slab(wide: float, thin: float) -> Node:
	if dim == 2:
		var c2 := CollisionShape2D.new()
		var r := RectangleShape2D.new()
		r.size = Vector2(thin, wide)
		c2.shape = r
		return c2
	var c3 := CollisionShape3D.new()
	var b := BoxShape3D.new()
	b.size = Vector3(thin, wide, wide) / 32.0
	c3.shape = b
	return c3


func at(node: Node, x: float, y: float = 0.0) -> Node:
	if dim == 2:
		(node as Node2D).position = Vector2(x, y)
	else:
		(node as Node3D).position = Vector3(x, -y, 0.0) / 32.0
	return node


func px(node: Node) -> float:
	return (node as Node2D).position.x if dim == 2 else (node as Node3D).position.x * 32.0


func make(kind: String, layer: int, mask: int, size: float = 32.0) -> Node:
	var n: Node
	match kind:
		"area":
			n = Area2D.new() if dim == 2 else Area3D.new()
		"static":
			n = StaticBody2D.new() if dim == 2 else StaticBody3D.new()
		"rigid":
			n = RigidBody2D.new() if dim == 2 else RigidBody3D.new()
		"character":
			n = CharacterBody2D.new() if dim == 2 else CharacterBody3D.new()
	n.collision_layer = layer
	n.collision_mask = mask
	if size > 0.0:
		n.add_child(shape(size))
	return n


func holder() -> Node:
	var h: Node = Node2D.new() if dim == 2 else Node3D.new()
	root.add_child(h)
	return h


func drop(h: Node) -> void:
	h.queue_free()
	await process_frame


func set_velocity(body: Node, x: float) -> void:
	if dim == 2:
		(body as RigidBody2D).linear_velocity = Vector2(x, 0)
	else:
		(body as RigidBody3D).linear_velocity = Vector3(x / 32.0, 0, 0)


func no_gravity(body: Node) -> void:
	body.gravity_scale = 0.0


# ---------------------------------------------------------------- the causes and fixes

func area_sees_body(monitoring: bool, area_mask: int, body_layer: int, body_mask: int) -> int:
	var h := holder()
	var a := make("area", 1 << 9, area_mask, 64.0)
	a.monitoring = monitoring
	a.body_entered.connect(counter("entered"))
	h.add_child(a)
	h.add_child(make("character", body_layer, body_mask, 16.0))
	await ticks(3)
	var n: int = counts["entered"]
	await drop(h)
	return n


func area_sees_area(monitorable: bool) -> Array:
	var h := holder()
	var a := make("area", 1, 1, 64.0)
	a.area_entered.connect(counter("area"))
	a.body_entered.connect(counter("body"))
	h.add_child(a)
	var other := make("area", 1, 0, 16.0)
	other.monitoring = false
	other.monitorable = monitorable
	h.add_child(other)
	await ticks(3)
	var out := [counts["area"], counts["body"]]
	await drop(h)
	return out


func rigid_reports(contact_monitor: bool, max_contacts: int) -> int:
	var h := holder()
	h.add_child(at(make("static", 1, 0, 0.0), 0, 40))
	h.get_child(0).add_child(slab(20.0, 400.0))
	var r := make("rigid", 2, 1, 16.0)
	r.contact_monitor = contact_monitor
	r.max_contacts_reported = max_contacts
	r.body_entered.connect(counter("hit"))
	h.add_child(r)
	await ticks(60)
	var n: int = counts["hit"]
	await drop(h)
	return n


## A fast body against a thin wall: where is it after the run?
func tunnel(ccd: Variant) -> float:
	var h := holder()
	var wall := at(make("static", 1, 0, 0.0), 200)
	wall.add_child(slab(400.0, 4.0))
	h.add_child(wall)
	var r := at(make("rigid", 2, 1, 8.0), -130)
	no_gravity(r)
	r.continuous_cd = ccd
	h.add_child(r)
	set_velocity(r, 12000.0)
	await ticks(10)
	var x := px(r)
	await drop(h)
	return x


## A fast body through a thin area: does the area see it, and does a swept ray see it?
func fast_through_area(sweep: bool) -> int:
	var h := holder()
	var a := at(make("area", 1 << 3, 2, 0.0), 200)
	a.add_child(slab(400.0, 4.0))
	a.body_entered.connect(counter("area_hit"))
	h.add_child(a)
	var r := at(make("rigid", 2, 0, 8.0), -130)
	no_gravity(r)
	r.continuous_cd = RigidBody2D.CCD_MODE_CAST_RAY if dim == 2 else true
	h.add_child(r)
	set_velocity(r, 12000.0)
	var swept := 0
	var last := px(r)
	for i in 10:
		await physics_frame
		var now := px(r)
		if sweep and dim == 2:
			var q := PhysicsRayQueryParameters2D.create(Vector2(last, 0), Vector2(now, 0), 1 << 3)
			q.collide_with_areas = true
			q.collide_with_bodies = false
			if not root.get_world_2d().direct_space_state.intersect_ray(q).is_empty():
				swept += 1
		last = now
	var n: int = counts["area_hit"] + swept
	await drop(h)
	return n


## Body A moves into body B; each one's mask says whether it reacts to the other.
func one_way(a_sees_b: bool, b_sees_a: bool) -> Array:
	var h := holder()
	var a := make("rigid", 1, 2 if a_sees_b else 0, 20.0)
	var b := at(make("rigid", 2, 1 if b_sees_a else 0, 20.0), 100)
	no_gravity(a)
	no_gravity(b)
	h.add_child(a)
	h.add_child(b)
	set_velocity(a, 300.0)
	await ticks(60)
	var out := [px(a), px(b)]
	await drop(h)
	return out


func character_into_rigid() -> Array:
	var h := holder()
	var c := make("character", 1, 2, 20.0)
	c.motion_mode = 1  # floating, in 2D and 3D
	var r := at(make("rigid", 2, 1, 20.0), 100)
	no_gravity(r)
	h.add_child(c)
	h.add_child(r)
	var slides := 0
	for i in 60:
		if dim == 2:
			(c as CharacterBody2D).velocity = Vector2(300, 0)
		else:
			(c as CharacterBody3D).velocity = Vector3(300.0 / 32.0, 0, 0)
		c.move_and_slide()
		slides += c.get_slide_collision_count()
		await physics_frame
	var out := [px(c), px(r), slides]
	await drop(h)
	return out


class Pinned2D extends RigidBody2D:
	var mode := 0  # 0: position written in _physics_process, 1: transform set in _integrate_forces
	func _physics_process(_d: float) -> void:
		if mode == 0:
			position = Vector2.ZERO
	func _integrate_forces(state: PhysicsDirectBodyState2D) -> void:
		if mode == 1:
			state.transform = Transform2D(0.0, Vector2.ZERO)
			state.linear_velocity = Vector2.ZERO


func pinned(mode: int) -> Array:
	var r := Pinned2D.new()
	r.mode = mode
	r.add_child(shape(16.0))
	root.add_child(r)
	await ticks(60)
	var out := [r.position.y, r.linear_velocity.y]
	r.queue_free()
	await process_frame
	return out


func pushed_by_impulse() -> float:
	var h := holder()
	var c := make("character", 1, 2, 20.0) as CharacterBody2D
	c.motion_mode = CharacterBody2D.MOTION_MODE_FLOATING
	var r := at(make("rigid", 2, 1, 20.0), 100) as RigidBody2D
	r.gravity_scale = 0.0
	h.add_child(c)
	h.add_child(r)
	for i in 60:
		c.velocity = Vector2(300, 0)
		c.move_and_slide()
		for k in c.get_slide_collision_count():
			var hit := c.get_slide_collision(k)
			if hit.get_collider() is RigidBody2D:
				(hit.get_collider() as RigidBody2D).apply_central_impulse(-hit.get_normal() * 20.0)
		await physics_frame
	var x := r.position.x
	await drop(h)
	return x


func phase_bodies(label: String) -> void:
	await process_frame
	var n: int = await area_sees_body(true, 1, 1, 1)
	check(label + "_area_default_detects", n == 1, str(n))
	n = await area_sees_body(false, 1, 1, 1)
	check(label + "_monitoring_off_never_fires", n == 0, str(n))
	n = await area_sees_body(true, 1 << 5, 1 << 1, 1 << 9)
	check(label + "_mask_wrong_direction_never_fires", n == 0, str(n))
	n = await area_sees_body(true, 1 << 1, 1 << 1, 0)
	check(label + "_mask_right_direction_fires", n == 1, str(n))
	var off: Array = await area_sees_area(false)
	var on: Array = await area_sees_area(true)
	check(label + "_area_not_monitorable_never_fires", off[0] == 0, str(off))
	check(label + "_area_monitorable_fires_area_entered_only", on[0] == 1 and on[1] == 0, str(on))
	n = await rigid_reports(false, 0)
	check(label + "_rigid_contact_monitor_off_silent", n == 0, str(n))
	n = await rigid_reports(true, 0)
	check(label + "_rigid_max_contacts_zero_silent", n == 0, str(n))
	n = await rigid_reports(true, 4)
	check(label + "_rigid_reports_with_both", n == 1, str(n))
	var through: float = await tunnel(0 if dim == 2 else false)
	var stopped: float = await tunnel(RigidBody2D.CCD_MODE_CAST_RAY if dim == 2 else true)
	check(label + "_no_ccd_tunnels", through > 1000.0, "x=%.1f" % through)
	check(label + "_ccd_stops", stopped < 200.0, "x=%.1f" % stopped)
	var both: Array = await one_way(true, true)
	var a_only: Array = await one_way(true, false)
	var b_only: Array = await one_way(false, true)
	var neither: Array = await one_way(false, false)
	check(label + "_mover_mask_blocks_mover_only", a_only[0] < 90.0 and absf(a_only[1] - 100.0) < 1.0, str(a_only))
	check(label + "_other_mask_pushes_other", b_only[1] > 150.0, str(b_only))
	check(label + "_no_mask_passes_through", neither[0] > 150.0 and absf(neither[1] - 100.0) < 1.0, str(neither))
	check(label + "_both_masks_both_move", both[1] > 100.5, str(both))
	var push: Array = await character_into_rigid()
	check(label + "_character_stops_at_rigid_without_pushing", push[0] < 90.0 and absf(push[1] - 100.0) < 1.0 and push[2] > 0, str(push))
	if dim == 2:
		var written: Array = await pinned(0)
		var integrated: Array = await pinned(1)
		check("2d_position_write_does_not_pin_rigid", written[1] > 500.0, str(written))
		check("2d_integrate_forces_pins_rigid", integrated[0] == 0.0 and integrated[1] == 0.0, str(integrated))
		var fast := make("character", 1, 1, 8.0) as CharacterBody2D
		fast.motion_mode = CharacterBody2D.MOTION_MODE_FLOATING
		var h := holder()
		var wall := at(make("static", 1, 0, 0.0), 200)
		wall.add_child(slab(400.0, 4.0))
		h.add_child(wall)
		h.add_child(at(fast, -130))
		for i in 10:
			fast.velocity = Vector2(12000, 0)
			fast.move_and_slide()
			await physics_frame
		check("2d_character_slide_does_not_tunnel", fast.position.x < 200.0, "x=%.1f" % fast.position.x)
		await drop(h)
		var pushed: float = await pushed_by_impulse()
		check("2d_character_pushes_with_impulse", pushed > 150.0, "rigid x=%.1f" % pushed)
		n = await fast_through_area(false)
		check("2d_thin_area_misses_fast_body", n == 0, str(n))
		n = await fast_through_area(true)
		check("2d_swept_ray_catches_it", n > 0, str(n))
	finish(label)


# ---------------------------------------------------------------- queries (2D)

func cast_ray(from: Vector2, to: Vector2, mask: int = 0xFFFFFFFF, exclude: Array[RID] = [], areas: bool = false, inside: bool = false) -> Dictionary:
	var q := PhysicsRayQueryParameters2D.create(from, to, mask, exclude)
	q.collide_with_areas = areas
	q.hit_from_inside = inside
	return root.get_world_2d().direct_space_state.intersect_ray(q)


func phase_queries() -> void:
	await process_frame
	var h := holder()
	var wall := at(make("static", 1, 0, 0.0), 100)
	wall.add_child(slab(200.0, 20.0))
	h.add_child(wall)
	check("query_sees_body_added_this_frame", cast_ray(Vector2.ZERO, Vector2(200, 0)).get("collider") == wall)
	await ticks(1)
	check("query_hits_after_tick", cast_ray(Vector2.ZERO, Vector2(200, 0)).get("collider") == wall)
	check("exclude_takes_rids", cast_ray(Vector2.ZERO, Vector2(200, 0), 0xFFFFFFFF, [wall.get_rid()]).is_empty())
	check("mask_filters", cast_ray(Vector2.ZERO, Vector2(200, 0), 1 << 1).is_empty())
	var zone := at(make("area", 1, 0, 0.0), 50)
	zone.add_child(slab(200.0, 10.0))
	h.add_child(zone)
	await ticks(1)
	check("areas_skipped_by_default", cast_ray(Vector2.ZERO, Vector2(200, 0)).get("collider") == wall)
	check("collide_with_areas_finds_area", cast_ray(Vector2.ZERO, Vector2(200, 0), 0xFFFFFFFF, [], true).get("collider") == zone)
	check("ray_from_inside_misses_that_shape", cast_ray(Vector2(100, 0), Vector2(300, 0)).is_empty())
	var inside: Dictionary = cast_ray(Vector2(100, 0), Vector2(300, 0), 0xFFFFFFFF, [], false, true)
	check("hit_from_inside_hits_with_zero_normal", inside.get("collider") == wall and inside.get("normal") == Vector2.ZERO, str(inside.get("normal")))
	wall.position = Vector2(5000, 0)
	check("moved_body_still_at_old_place_this_frame", cast_ray(Vector2.ZERO, Vector2(200, 0)).get("collider") == wall)
	await ticks(1)
	check("moved_body_gone_after_tick", cast_ray(Vector2.ZERO, Vector2(200, 0)).is_empty())
	wall.position = Vector2(100, 0)
	var high := at(make("static", 1 << 1, 0, 0.0), 150)
	high.add_child(slab(200.0, 20.0))
	h.add_child(high)
	wall.collision_layer = 1 << 2
	var cast := RayCast2D.new()
	cast.target_position = Vector2(200, 0)
	h.add_child(cast)
	await ticks(2)
	check("raycast2d_mask_defaults_to_layer_1", not cast.is_colliding() and cast_ray(Vector2.ZERO, Vector2(200, 0)).get("collider") == wall, "colliding=%s" % cast.is_colliding())
	cast.collision_mask = 1 << 1
	cast.force_raycast_update()
	check("raycast2d_force_update", cast.get_collider() == high)
	# overlaps are filled by the next tick, not when the node is added
	var a := make("area", 1, 1 << 2, 64.0)
	h.add_child(at(a, 100))
	var same_frame: int = a.get_overlapping_bodies().size()
	await ticks(2)
	check("overlaps_empty_until_a_tick", same_frame == 0 and a.get_overlapping_bodies().size() == 1, "%d then %d" % [same_frame, a.get_overlapping_bodies().size()])
	finish("queries")


# ---------------------------------------------------------------- changing monitoring in the callback

func phase_blocked(deferred: bool) -> void:
	await process_frame
	var h := holder()
	var a := make("area", 1, 1, 64.0)
	a.body_entered.connect(func(_b: Node) -> void:
		if deferred:
			a.set_deferred("monitoring", false)
		else:
			a.monitoring = false)
	h.add_child(a)
	h.add_child(make("static", 1, 0, 16.0))
	await ticks(3)
	check("monitoring_after_callback", a.monitoring == (not deferred), "monitoring=%s" % a.monitoring)
	finish("deferred" if deferred else "blocked")


func phase_add_in_callback(deferred: bool) -> void:
	await process_frame
	var h := holder()
	var a := make("area", 1, 1, 64.0)
	var added: Array[Node] = []
	a.body_entered.connect(func(_b: Node) -> void:
		if not added.is_empty():
			return
		var extra := make("area", 1, 0, 8.0)
		added.append(extra)
		if deferred:
			a.add_child.call_deferred(extra)
		else:
			a.add_child(extra))
	h.add_child(a)
	h.add_child(make("static", 1, 0, 16.0))
	await ticks(3)
	check("child_added_from_callback", added.size() == 1 and added[0].is_inside_tree(), "")
	finish("add_deferred" if deferred else "add_blocked")


func _initialize() -> void:
	var args := OS.get_cmdline_user_args()
	var phase := args[0] if args.size() > 0 else ""
	match phase:
		"2d":
			dim = 2
			phase_bodies("2d")
		"3d":
			dim = 3
			phase_bodies("3d_" + args[1])
		"queries":
			phase_queries()
		"blocked":
			phase_blocked(false)
		"deferred":
			phase_blocked(true)
		"add_blocked":
			phase_add_in_callback(false)
		"add_deferred":
			phase_add_in_callback(true)
		_:
			print("unknown phase %s" % phase)
			quit(1)
'''

CASES = [  # phase args, 3D engine (None: not set), checks expected, expected engine error
    (['2d'], None, 22, None),
    (['3d', 'godot'], 'GodotPhysics3D', 16, None),
    (['3d', 'jolt'], 'Jolt Physics', 16, None),
    (['queries'], None, 13, None),
    (['deferred'], None, 1, None),
    (['blocked'], None, 1, 'Function blocked during in/out signal. Use set_deferred("monitoring", true/false).'),
    (['add_deferred'], None, 1, None),
    (['add_blocked'], None, 1, "Can't change this state while flushing queries. Use call_deferred() or set_deferred() to change monitoring state instead."),
]
PROJECT_NAME = 'GodotPhysicsProbeSelftest'


def project_text(engine=None):
    text = f'config_version=5\n\n[application]\n\nconfig/name="{PROJECT_NAME}"\n'
    if engine:
        text += f'\n[physics]\n\n3d/physics_engine="{engine}"\n'
    return text


def selftest(godot_flag):
    godot = resolve_godot(godot_flag)
    if not godot:
        print('physics_probe: UNVERIFIED selftest: no Godot binary (set GODOT_BIN or pass --godot)')
        return 3
    failures, missing = [], 0
    tmp = pathlib.Path(tempfile.mkdtemp(prefix='godot-physics-probe-'))
    user_dirs = set()
    try:
        project = tmp / 'project'
        project.mkdir()
        (project / 'project.godot').write_text(project_text(), encoding='utf-8')
        (project / 'hooks.gd').write_text(HOOKS_GD, encoding='utf-8')
        (project / 'broken.tscn').write_text(fixture_scene(True), encoding='utf-8')
        (project / 'fixed.tscn').write_text(fixture_scene(False), encoding='utf-8')
        (project / 'cases.gd').write_text(CASES_GD, encoding='utf-8')
        # 1. the probe on the fixture scenes
        want_broken = {('monitoring-off', 'Gate'), ('mask-direction', 'Sensor'), ('not-monitorable', 'Parcel'),
                       ('contact-monitor-off', 'Crate'), ('no-shape', 'Sentry')}
        code, findings, fired = probe(godot, project, 'res://broken.tscn', 60, quiet=True)
        got = {(kind, where) for kind, where, _ in findings}
        ok = code == 2 and got == want_broken
        print(f'{"ok" if ok else "FAIL"}: probe broken.tscn: exit {code}, findings {sorted(got)}')
        missing += code == 3
        if not ok:
            failures.append('probe broken')
        code, findings, fired = probe(godot, project, 'res://fixed.tscn', 60, quiet=True)
        silent = [k for k, v in fired.items() if v < 1]
        ok = code == 0 and not findings and len(fired) == 4 and not silent
        print(f'{"ok" if ok else "FAIL"}: probe fixed.tscn: exit {code}, {len(findings)} findings, fired {fired}')
        missing += code == 3
        if not ok:
            failures.append('probe fixed')
        code, _, _ = probe(godot, project, 'res://missing.tscn', 10, quiet=True)
        ok = code == 3
        print(f'{"ok" if ok else "FAIL"}: probe of a missing scene: exit {code} (want 3)')
        if not ok:
            failures.append('probe missing scene')
        # 2. the causes beside their fixes
        for args, engine, want, error in CASES:
            (project / 'project.godot').write_text(project_text(engine), encoding='utf-8')
            label = ' '.join(args)
            code, out = run_godot(godot, project, ['--fixed-fps', '60', '--quit-after', '6000',
                                                   '-s', 'res://cases.gd', '--'] + args)
            for m in re.finditer(r'^USER_DIR (.+)$', out, re.M):
                user_dirs.add(m.group(1).strip())
            for line in out.splitlines():
                if line.startswith('CHECK ') and ' FAIL' in line:
                    print(f'  {line}')
            done = re.search(r'^PHYSICS_TESTS_DONE phase=(\w+) checks=(\d+) failed=(\d+)', out, re.M)
            markers = [line.strip() for line in out.splitlines() if MARKER.search(line)]
            if done is None:
                missing += 1
                print(f'UNVERIFIED: cases {label}: no PHYSICS_TESTS_DONE line (exit {code})')
                print('\n'.join('  ' + l for l in out.splitlines()[-10:]))
                continue
            if error:
                ok = int(done.group(3)) == 0 and bool(markers) and all(error in m for m in markers)
            else:
                ok = int(done.group(3)) == 0 and int(done.group(2)) == want and not markers and code == 0
            print(f'{"ok" if ok else "FAIL"}: cases {label}: {done.group(2)}/{want} checks, {done.group(3)} failed, '
                  f'{len(markers)} marker lines' + (f' (expected: {error})' if error else ''))
            for m in markers[:6]:
                if not error:
                    print(f'  {m}')
            if not ok:
                failures.append(f'cases {label}')
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
        for d in user_dirs:
            if pathlib.Path(d).name == PROJECT_NAME:
                shutil.rmtree(d, ignore_errors=True)
    if missing:
        print(f'physics_probe: UNVERIFIED selftest: {missing} Godot runs printed no sentinel')
        return 3
    if failures:
        print(f'physics_probe: FAIL selftest: {len(failures)} failed: {", ".join(failures)}')
        return 1
    print(f'physics_probe: PASS selftest: 3 probe runs, {len(CASES)} case runs')
    return 0


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] == 'selftest':
        argv = ['--selftest'] + argv[1:]
    ap = UsageParser(description=__doc__.split('\n')[0])
    ap.add_argument('project', nargs='?', help='a Godot project folder (holds project.godot)')
    ap.add_argument('scene', nargs='?', help='the scene to probe, as res://...')
    ap.add_argument('--ticks', type=int, default=120, help='physics ticks to run the scene (default 120)')
    ap.add_argument('--pairs', action='store_true', help='also print the PAIR lines')
    ap.add_argument('--selftest', action='store_true', help='probe the fixtures and run the cases in Godot')
    ap.add_argument('--godot', metavar='PATH', help='Godot binary (default $GODOT_BIN)')
    a = ap.parse_args(argv)
    if a.selftest:
        return selftest(a.godot)
    if not a.project or not a.scene:
        ap.error('a project folder and a res:// scene are required (or --selftest)')
    if not a.scene.startswith('res://'):
        ap.error('the scene is a res:// path inside the project')
    code, _, _ = probe(resolve_godot(a.godot), pathlib.Path(a.project).resolve(), a.scene, max(a.ticks, 1), a.pairs)
    return code


if __name__ == '__main__':
    sys.exit(main())
