extends RefCounted
## A layered 2D character in the engine: build it from rig2d.json, check it, switch its swap
## states, add two-bone IK, and make an idle from its sway list. Preload it; no class_name.
##
##   const Rig2D = preload("rig2d_builder.gd")
##   var courier := Rig2D.build("res://art/courier/rig/rig2d.json")   # layer PNGs imported beside it
##   add_child(courier)
##   Rig2D.set_swap(courier, "eyes", "closed")
##
## The same mapping as scripts/rig2d_to_scene.py in mesh mode: rig2d/1 is canvas pixels, y down,
## like Godot 2D, so nothing flips; positions are canvas minus the origin (the root bone's x and
## the lowest vertex: the feet stand on the node's position); each Bone2D sits at its head with
## no rotation at rest, its length and angle from head to tail; parts are added bottom layer
## first, because later siblings draw on top.

const WEIGHT_TOL := 1e-3


static func build(rig_path: String, root_name: String = "Courier") -> Node2D:
	var parsed: Variant = JSON.parse_string(FileAccess.get_file_as_string(rig_path))
	if not parsed is Dictionary or parsed.get("schema", "") != "rig2d/1":
		push_error("%s is not a rig2d/1 file" % rig_path)
		return null
	var rig: Dictionary = parsed
	var dir := rig_path.get_base_dir()
	var bones: Dictionary = {}
	var root_bone: Dictionary = {}
	for b: Dictionary in rig["bones"]:
		bones[b["name"]] = b
		if String(b.get("parent", "")) == "":
			root_bone = b
	var lowest := -INF
	for p: Dictionary in rig["parts"]:
		var verts: Array = p["verts"]
		for i in range(1, verts.size(), 2):
			lowest = maxf(lowest, float(verts[i]))
	var origin := Vector2(float(root_bone["hx"]), lowest if lowest > -INF else float(rig["height"]))
	var root := Node2D.new()
	root.name = root_name
	root.set_meta(&"rig2d_origin", origin)
	root.set_meta(&"rig2d_view", rig["view"])
	for key: String in ["face", "sway"]:
		if rig.has(key):
			root.set_meta(StringName("rig2d_" + key), rig[key])
	var skeleton := Skeleton2D.new()
	skeleton.name = "Skeleton2D"
	_own(root, root, skeleton)
	var nodes: Dictionary = {}
	for b: Dictionary in rig["bones"]:
		_add_bone(String(b["name"]), bones, nodes, skeleton, root, origin)
	var parts_node := Node2D.new()
	parts_node.name = "Parts"
	_own(root, root, parts_node)
	var hidden: Dictionary = {}
	var swaps: Dictionary = {}
	for s: Dictionary in rig.get("swaps", []):
		var layers: Array = s["layers"]
		var labels: Array = s["labels"]
		swaps[s["category"]] = {}
		for i in layers.size():
			if i > 0:
				hidden[layers[i]] = true
			swaps[s["category"]][labels[i] if i < labels.size() else layers[i]] = NodePath("Parts/" + String(layers[i]))
	root.set_meta(&"rig2d_swaps", swaps)
	var order: Array = rig["layers"].duplicate()
	order.reverse()
	for lname: String in order:
		var part: Dictionary = {}
		for p: Dictionary in rig["parts"]:
			if p["name"] == lname:
				part = p
		if part.is_empty() or (part["verts"] as Array).is_empty():
			continue
		var tex := load(dir.path_join(lname + ".png")) as Texture2D
		if tex == null:
			push_error("%s: layer %s.png did not load (is it imported?)" % [rig_path, lname])
			root.free()
			return null
		var poly := Polygon2D.new()
		poly.name = lname
		poly.visible = not hidden.has(lname)
		poly.texture = tex
		var verts: Array = part["verts"]
		var nv := verts.size() / 2
		var pts := PackedVector2Array()
		var uv := PackedVector2Array()
		for v in nv:
			var px := Vector2(float(verts[2 * v]), float(verts[2 * v + 1]))
			uv.append(px)
			pts.append(px - origin)
		poly.polygon = pts
		poly.uv = uv
		var tris: Array = []
		var idx: Array = part["indices"]
		for t in range(0, idx.size(), 3):
			tris.append(PackedInt32Array([idx[t], idx[t + 1], idx[t + 2]]))
		poly.polygons = tris
		var pb: Array = part["bones"]
		var bw: Array = part["bw"]
		var dense: Array[PackedFloat32Array] = []
		for i in pb.size():
			var w := PackedFloat32Array()
			w.resize(nv)
			dense.append(w)
		for v in nv:
			dense[int(bw[4 * v])][v] += float(bw[4 * v + 1])
			dense[int(bw[4 * v + 2])][v] += float(bw[4 * v + 3])
		_own(root, parts_node, poly)
		poly.skeleton = poly.get_path_to(skeleton)
		for i in pb.size():
			poly.add_bone(skeleton.get_path_to(nodes[pb[i]]), dense[i])
	return root


static func _own(root: Node, parent: Node, child: Node) -> void:
	parent.add_child(child)
	child.owner = root


static func _add_bone(bname: String, bones: Dictionary, nodes: Dictionary, skeleton: Skeleton2D,
		root: Node, origin: Vector2) -> Bone2D:
	if nodes.has(bname):
		return nodes[bname]
	var b: Dictionary = bones[bname]
	var parent_name := String(b.get("parent", ""))
	var parent: Node = skeleton
	var parent_head := origin
	if parent_name != "":
		parent = _add_bone(parent_name, bones, nodes, skeleton, root, origin)
		parent_head = Vector2(float(bones[parent_name]["hx"]), float(bones[parent_name]["hy"]))
	var head := Vector2(float(b["hx"]), float(b["hy"]))
	var tail := Vector2(float(b["tx"]), float(b["ty"]))
	var bone := Bone2D.new()
	bone.name = bname
	bone.position = head - parent_head
	bone.rest = bone.transform
	bone.set_autocalculate_length_and_angle(false)
	bone.set_length(maxf(head.distance_to(tail), 1.0))
	bone.set_bone_angle((tail - head).angle())
	_own(root, parent, bone)
	nodes[bname] = bone
	return bone


## Problems with a built or loaded rig; empty when it is sound. Checks every Polygon2D's skeleton
## and bone paths, one weight per vertex per bone summing to 1, the rest pose (vertex + origin is
## its layer pixel), and every Bone2D's rest being set.
static func check(root: Node) -> PackedStringArray:
	var out := PackedStringArray()
	var origin: Vector2 = root.get_meta(&"rig2d_origin", Vector2.ZERO)
	for bone: Bone2D in root.find_children("*", "Bone2D", true, false):
		if is_zero_approx(bone.rest.determinant()):
			out.append("bone %s: rest is not set (skinned parts collapse)" % bone.name)
	for poly: Polygon2D in root.find_children("*", "Polygon2D", true, false):
		var sk := poly.get_node_or_null(poly.skeleton) as Skeleton2D
		if sk == null:
			out.append("part %s: skeleton %s is not a Skeleton2D" % [poly.name, poly.skeleton])
			continue
		var nv := poly.polygon.size()
		var sums := PackedFloat32Array()
		sums.resize(nv)
		for i in poly.get_bone_count():
			if not sk.get_node_or_null(poly.get_bone_path(i)) is Bone2D:
				out.append("part %s: bone path %s is not a Bone2D" % [poly.name, poly.get_bone_path(i)])
			var w := poly.get_bone_weights(i)
			if w.size() != nv:
				out.append("part %s: %d weights for %d vertices" % [poly.name, w.size(), nv])
				continue
			for v in nv:
				sums[v] += w[v]
		var worst := 0.0
		for v in nv:
			worst = maxf(worst, absf(sums[v] - 1.0))
		if poly.get_bone_count() > 0 and worst > WEIGHT_TOL:
			out.append("part %s: weights sum to 1 +- %.4f at worst" % [poly.name, worst])
		if poly.uv.size() == nv:
			for v in nv:
				if (poly.polygon[v] + origin).distance_to(poly.uv[v]) > 0.01:
					out.append("part %s: vertex %d is not on its layer pixel at rest" % [poly.name, v])
					break
	return out


## Shows one state of a swap category (eyes: open, half, closed; mouth: closed, half, open) and
## hides the rest. False when the category or label is not in the rig.
static func set_swap(root: Node, category: String, label: String) -> bool:
	var swaps: Dictionary = root.get_meta(&"rig2d_swaps", {})
	if not swaps.has(category) or not (swaps[category] as Dictionary).has(label):
		return false
	for l: String in swaps[category]:
		var node := root.get_node_or_null(swaps[category][l]) as CanvasItem
		if node:
			node.visible = (l == label)
	return true


## Two-bone IK on a chain (upperarm and forearm, thigh and shin). Paths are relative to the
## skeleton; the target path too ("../Target" for a node beside the Skeleton2D). Call it once the
## skeleton is in the tree: bone indices exist only there.
static func add_two_bone_ik(skeleton: Skeleton2D, upper: NodePath, lower: NodePath, target: NodePath,
		flip_bend: bool = false) -> SkeletonModification2DTwoBoneIK:
	var b1 := skeleton.get_node_or_null(upper) as Bone2D
	var b2 := skeleton.get_node_or_null(lower) as Bone2D
	if b1 == null or b2 == null:
		push_error("add_two_bone_ik: %s or %s is not a Bone2D under %s" % [upper, lower, skeleton.name])
		return null
	var stack := skeleton.get_modification_stack()
	if stack == null:
		stack = SkeletonModificationStack2D.new()
	var ik := SkeletonModification2DTwoBoneIK.new()
	ik.target_nodepath = target
	ik.flip_bend_direction = flip_bend
	ik.set_joint_one_bone2d_node(upper)
	ik.set_joint_one_bone_idx(b1.get_index_in_skeleton())
	ik.set_joint_two_bone2d_node(lower)
	ik.set_joint_two_bone_idx(b2.get_index_in_skeleton())
	stack.add_modification(ik)
	stack.enabled = true
	skeleton.set_modification_stack(stack)
	return ik


## An idle from the rig's sway list: each bone turns by deg * sin(2 pi (t / period + phase)),
## in radians from its rest. Track paths are relative to the character root, so the
## AnimationPlayer goes directly under it (root_node ".."). length 0: the longest period; choose
## periods that divide the length, or that track jumps when the loop wraps.
static func sway_idle(root: Node, length: float = 0.0) -> Animation:
	var sway: Array = root.get_meta(&"rig2d_sway", [])
	if sway.is_empty():
		return null
	if length <= 0.0:
		for s: Dictionary in sway:
			length = maxf(length, float(s.get("period", 2.0)))
	var anim := Animation.new()
	anim.length = length
	anim.loop_mode = Animation.LOOP_LINEAR
	for s: Dictionary in sway:
		var bone := root.find_child(String(s["bone"]), true, false) as Bone2D
		if bone == null:
			push_error("sway_idle: no bone %s" % s["bone"])
			continue
		var period := float(s.get("period", 2.0))
		var phase := float(s.get("phase", 0.0))
		var amp := deg_to_rad(float(s["deg"]))
		var track := anim.add_track(Animation.TYPE_VALUE)
		anim.track_set_path(track, NodePath(String(root.get_path_to(bone)) + ":rotation"))
		anim.track_set_interpolation_type(track, Animation.INTERPOLATION_LINEAR)
		var steps := maxi(1, int(round(length / period * 16.0)))
		for k in steps + 1:
			var t := length * k / steps
			anim.track_insert_key(track, t, bone.rest.get_rotation() + amp * sin(TAU * (t / period + phase)))
	return anim
