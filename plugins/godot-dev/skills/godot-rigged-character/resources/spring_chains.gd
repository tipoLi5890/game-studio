extends RefCounted
## Builds a SpringBoneSimulator3D under a Skeleton3D from a secondary/2 file (a rigged character's
## `<name>.secondary.json`): one setting per chain, one SpringBoneCollision3D child per collider.
##
##     const SpringChains = preload("spring_chains.gd")
##     var sim: SpringBoneSimulator3D = SpringChains.build(skeleton, spec, names, owner)
##
## `spec` is the parsed secondary/2 dictionary. `names` maps a contract role ("Head", "Hand.L") to
## the bone this skeleton calls it (the `engine` column of a bone-names/1 file); a bone the file
## names that the skeleton lacks is looked up through its role, so a skeleton the import retargeted
## (bones renamed to the humanoid profile) still resolves. Call it with the skeleton in the scene
## tree (secondary_springs.gd does, in _ready): built in an import script, the colliders' bone
## offsets are not kept when the imported scene is saved. `owner`, when not null, becomes the new
## nodes' owner so a scene packed from them keeps the nodes.
##
## Carried over: root and end bone, stiffness, drag, gravity (downwards), radius, colliders (sphere,
## capsule, `inset`, a sphere's rest `center`). Not carried: `max_angle_deg`, `wind`, `inertia`
## (the simulator has no per-chain equivalent); they are listed in the simulator's meta
## `spring_chains_dropped`. The two solvers differ, so the numbers are a starting point to tune.

const SIM_NAME: String = "SecondarySprings"


static func build(skeleton: Skeleton3D, spec: Dictionary, names: Dictionary, owner: Node) -> SpringBoneSimulator3D:
	var chains: Array = spec.get("chains", [])
	var colliders: Array = spec.get("colliders", [])
	var sim: SpringBoneSimulator3D = SpringBoneSimulator3D.new()
	sim.name = SIM_NAME
	skeleton.add_child(sim)
	if owner != null:
		sim.owner = owner
	var collider_paths: Dictionary = {}
	for c: Dictionary in colliders:
		var node: SpringBoneCollision3D = _collider(sim, skeleton, c, names)
		if node == null:
			push_error("spring_chains: collider %s: bone %s not in the skeleton" % [c.get("name"), c.get("a")])
			continue
		if owner != null:
			node.owner = owner
		collider_paths[String(c["name"])] = sim.get_path_to(node)
	var dropped: PackedStringArray = []
	sim.setting_count = chains.size()
	for i: int in chains.size():
		var chain: Dictionary = chains[i]
		var bones: Array = chain.get("bones", [])
		var root_bone: String = resolve(skeleton, String(bones[0]), "", names)
		var end_bone: String = resolve(skeleton, String(bones[-1]), "", names)
		if root_bone == "" or end_bone == "":
			push_error("spring_chains: chain %s: bones %s not in the skeleton" % [chain.get("name"), bones])
			continue
		sim.set_root_bone_name(i, root_bone)
		sim.set_end_bone_name(i, end_bone)
		sim.set_stiffness(i, float(chain.get("stiffness", 1.0)))
		sim.set_drag(i, float(chain.get("drag", 0.4)))
		sim.set_gravity(i, float(chain.get("gravity", 0.0)))
		sim.set_gravity_direction(i, Vector3.DOWN)
		sim.set_radius(i, float(chain.get("radius", 0.02)))
		var wanted: Array = chain.get("colliders", [])
		if wanted.is_empty():
			sim.set_enable_all_child_collisions(i, true)
		else:
			sim.set_enable_all_child_collisions(i, false)
			var paths: Array[NodePath] = []
			for collider_name: Variant in wanted:
				if collider_paths.has(String(collider_name)):
					paths.append(collider_paths[String(collider_name)])
			sim.set_collision_count(i, paths.size())
			for k: int in paths.size():
				sim.set_collision_path(i, k, paths[k])
		for key: String in ["max_angle_deg", "wind", "inertia"]:
			if chain.has(key):
				dropped.append("%s.%s" % [chain.get("name"), key])
	sim.set_meta(&"spring_chains_dropped", dropped)
	return sim


## The skeleton's name for a bone of the exported file: the name itself, else the bone the role
## (or the bone's own role in `names`) maps to. "" when neither is in the skeleton.
static func resolve(skeleton: Skeleton3D, bone: String, role: String, names: Dictionary) -> String:
	if bone != "" and skeleton.find_bone(bone) >= 0:
		return bone
	for key: String in [role, bone]:
		if key != "" and names.has(key) and skeleton.find_bone(String(names[key])) >= 0:
			return String(names[key])
	return ""


## A skeleton/1 point (metres, +Z up, facing -Y) in the imported skeleton's space (+Y up, facing +Z).
static func from_skeleton1(p: Array) -> Vector3:
	return Vector3(float(p[0]), float(p[2]), -float(p[1]))


static func _collider(sim: SpringBoneSimulator3D, skeleton: Skeleton3D, c: Dictionary, names: Dictionary) -> SpringBoneCollision3D:
	var a: String = resolve(skeleton, String(c.get("a", "")), String(c.get("a_role", "")), names)
	if a == "":
		return null
	var a_rest: Transform3D = skeleton.get_bone_global_rest(skeleton.find_bone(a))
	var radius: float = float(c.get("radius", 0.1))
	var node: SpringBoneCollision3D
	var offset: Vector3 = Vector3.ZERO
	var turn: Quaternion = Quaternion.IDENTITY
	if String(c.get("shape", "sphere")) == "capsule":
		var b: String = resolve(skeleton, String(c.get("b", "")), String(c.get("b_role", "")), names)
		if b == "":
			return null
		var to_b: Vector3 = (a_rest.affine_inverse() * skeleton.get_bone_global_rest(skeleton.find_bone(b))).origin
		var inset: float = clampf(float(c.get("inset", 0.0)), 0.0, 0.5)
		var capsule: SpringBoneCollisionCapsule3D = SpringBoneCollisionCapsule3D.new()
		capsule.radius = radius
		capsule.height = to_b.length() * (1.0 - 2.0 * inset) + 2.0 * radius
		offset = to_b * 0.5
		if to_b.length() > 0.0001:
			turn = Quaternion(Vector3.UP, to_b.normalized())
		node = capsule
	else:
		var sphere: SpringBoneCollisionSphere3D = SpringBoneCollisionSphere3D.new()
		sphere.radius = radius
		if c.has("center"):
			offset = a_rest.affine_inverse() * from_skeleton1(c["center"])
		node = sphere
	node.name = String(c["name"])
	sim.add_child(node)
	node.bone_name = a
	node.position_offset = offset
	node.rotation_offset = turn
	return node
