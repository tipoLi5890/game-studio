extends SceneTree
## Load one scene headless, list who collides with whom, flag the set-ups that can never fire,
## then run it for N physics ticks and count the signals that did fire.
##
##   godot --headless -l en --path <project> --fixed-fps 60 --quit-after 900 \
##       -s res://tools/collision_probe.gd -- res://levels/rooftop_route.tscn 120
##
## (or run it from outside the project with an absolute path after -s; physics_probe.py does).
## Output, one fact per line:
##   OBJECT <path> <class> layer=<bits> mask=<bits> [monitoring= monitorable= contact_monitor=
##          max_contacts= ccd=] shapes=<enabled shapes>
##   PAIR <a> -> <b> detects|collides [one-way]     a's mask holds a layer of b
##   FINDING <kind> <path> <why>                    a connected signal that cannot fire
##   FIRED <path> <signal> <count>                  emitted while the scene ran
##   COLLISION_PROBE_DONE objects=<n> findings=<n> ticks=<n>
## Findings: monitoring-off, contact-monitor-off, no-shape, mask-empty, mask-direction (the
## area's mask misses every body, but some body's mask holds the area's layer: the area decides
## what it detects, by its own mask), not-monitorable (every area the mask matches has
## monitorable off). Bodies spawned later are not in the scene, so an empty match is only a NOTE.

const AREA_SIGNALS: Array[StringName] = [&"body_entered", &"body_exited", &"body_shape_entered",
	&"body_shape_exited", &"area_entered", &"area_exited", &"area_shape_entered", &"area_shape_exited"]
const BODY_SIGNALS: Array[StringName] = [&"body_entered", &"body_exited", &"body_shape_entered",
	&"body_shape_exited"]

var fired: Dictionary = {}
var findings: int = 0


func _initialize() -> void:
	var args := OS.get_cmdline_user_args()
	if args.is_empty():
		printerr("usage: -s collision_probe.gd -- res://scene.tscn [ticks]")
		quit(1)
		return
	var packed := load(args[0]) as PackedScene
	if packed == null:
		printerr("collision_probe: cannot load %s" % args[0])
		quit(1)
		return
	var ticks := int(args[1]) if args.size() > 1 else 120
	run(packed, ticks)


func run(packed: PackedScene, ticks: int) -> void:
	var scene := packed.instantiate()
	root.add_child(scene)
	await process_frame
	var objects: Array = []
	collect(scene, objects)
	for node: Variant in objects:
		describe(node, scene)
	for a: Variant in objects:
		for b: Variant in objects:
			if a != b and a.collision_mask & b.collision_layer != 0:
				var kind := "detects" if is_area(a) else "collides"
				var one_way := "" if b.collision_mask & a.collision_layer != 0 else " one-way"
				print("PAIR %s -> %s %s%s" % [scene.get_path_to(a), scene.get_path_to(b), kind, one_way])
	for node: Variant in objects:
		judge(node, objects, scene)
	for node: Variant in objects:
		var names := AREA_SIGNALS if is_area(node) else BODY_SIGNALS
		for sig in names:
			if node.has_signal(sig) and not node.get_signal_connection_list(sig).is_empty():
				var key := "%s %s" % [scene.get_path_to(node), sig]
				fired[key] = 0
				node.connect(sig, _count.bind(key).unbind(4 if String(sig).contains("shape") else 1))
	for i in ticks:
		await physics_frame
	for key: String in fired:
		print("FIRED %s %d" % [key, fired[key]])
	print("COLLISION_PROBE_DONE objects=%d findings=%d ticks=%d" % [objects.size(), findings, ticks])
	quit(0)


func _count(key: String) -> void:
	fired[key] += 1


func collect(node: Node, out: Array) -> void:
	if node is CollisionObject2D or node is CollisionObject3D:
		out.append(node)
	for child in node.get_children():
		collect(child, out)


func is_area(node: Variant) -> bool:
	return node is Area2D or node is Area3D


func is_rigid(node: Variant) -> bool:
	return node is RigidBody2D or node is RigidBody3D


func enabled_shapes(node: Variant) -> int:
	var count := 0
	for owner_id: int in node.get_shape_owners():
		if node.is_shape_owner_disabled(owner_id):
			continue
		for i: int in node.shape_owner_get_shape_count(owner_id):
			if node.shape_owner_get_shape(owner_id, i) != null:
				count += 1
	return count


func connected(node: Variant, names: Array[StringName]) -> Array[StringName]:
	var out: Array[StringName] = []
	for sig in names:
		if node.has_signal(sig) and not node.get_signal_connection_list(sig).is_empty():
			out.append(sig)
	return out


func describe(node: Variant, scene: Node) -> void:
	var extra := ""
	if is_area(node):
		extra = " monitoring=%s monitorable=%s" % [node.monitoring, node.monitorable]
	elif is_rigid(node):
		extra = " contact_monitor=%s max_contacts=%d ccd=%s" % [node.contact_monitor, node.max_contacts_reported, node.continuous_cd]
	print("OBJECT %s %s layer=%d mask=%d%s shapes=%d" % [scene.get_path_to(node), node.get_class(),
		node.collision_layer, node.collision_mask, extra, enabled_shapes(node)])


func finding(kind: String, node: Variant, scene: Node, why: String) -> void:
	findings += 1
	print("FINDING %s %s %s" % [kind, scene.get_path_to(node), why])


func judge(node: Variant, objects: Array, scene: Node) -> void:
	var where := scene.get_path_to(node)
	if enabled_shapes(node) == 0:
		finding("no-shape", node, scene, "no enabled CollisionShape or CollisionPolygon with a shape: it touches nothing")
	if is_rigid(node):
		var used := connected(node, BODY_SIGNALS)
		if not used.is_empty() and (not node.contact_monitor or node.max_contacts_reported < 1):
			finding("contact-monitor-off", node, scene, "%s connected but contact_monitor=%s max_contacts_reported=%d (needs true and > 0)" % [used[0], node.contact_monitor, node.max_contacts_reported])
		return
	if not is_area(node):
		return
	var body_sigs := connected(node, [&"body_entered", &"body_exited", &"body_shape_entered", &"body_shape_exited"])
	var area_sigs := connected(node, [&"area_entered", &"area_exited", &"area_shape_entered", &"area_shape_exited"])
	if body_sigs.is_empty() and area_sigs.is_empty():
		return
	if not node.monitoring:
		finding("monitoring-off", node, scene, "%s connected but monitoring is off" % (body_sigs + area_sigs)[0])
		return
	if node.collision_mask == 0:
		finding("mask-empty", node, scene, "collision_mask is 0: it detects nothing")
		return
	if not body_sigs.is_empty():
		var bodies := objects.filter(func(o: Variant) -> bool: return not is_area(o) and o != node)
		var seen := bodies.filter(func(o: Variant) -> bool: return node.collision_mask & o.collision_layer != 0)
		var reverse := bodies.filter(func(o: Variant) -> bool: return o.collision_mask & node.collision_layer != 0)
		if seen.is_empty() and not reverse.is_empty():
			finding("mask-direction", node, scene, "its mask %d holds no body's layer, but %s has the area's layer in its own mask; put the body's layer in the area's mask" % [node.collision_mask, scene.get_path_to(reverse[0])])
		elif seen.is_empty():
			print("NOTE %s no body in the scene has a layer in its mask %d (fine if they are spawned later)" % [where, node.collision_mask])
	if not area_sigs.is_empty():
		var areas := objects.filter(func(o: Variant) -> bool: return is_area(o) and o != node and node.collision_mask & o.collision_layer != 0)
		var visible := areas.filter(func(o: Variant) -> bool: return o.monitorable)
		if not areas.is_empty() and visible.is_empty():
			finding("not-monitorable", node, scene, "every area its mask matches has monitorable off, e.g. %s" % scene.get_path_to(areas[0]))
		elif areas.is_empty():
			print("NOTE %s no area in the scene has a layer in its mask %d" % [where, node.collision_mask])
