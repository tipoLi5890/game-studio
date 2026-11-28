@tool
extends EditorScenePostImport
## Import script for a rigged humanoid retargeted to SkeletonProfileHumanoid on import.
##
## Set it as the model's import script (`import_script/path`) beside the BoneMap entry in the same
## `.import` file. It runs after the retarget, so it sees the renamed skeleton, and on every
## (re)import it checks that every required profile bone is in the skeleton (a missing one means
## the BoneMap was not applied, or maps a bone the file does not have) and that the rest is upright
## with the character's left at +X, that is facing +Z (Vector3.MODEL_FRONT); then it prints one
## line, `RETARGET_CHECK {json}`, and stores the same dictionary as meta `retarget_check` on the root.
## A failed check is a push_error, so the import log carries an `ERROR:` line a gate can find.
##
## Spring chains are not built here: the import loses a bone-bound collider's offsets, so
## secondary_springs.gd builds them at runtime.

const META: StringName = &"retarget_check"


func _post_import(scene: Node) -> Object:
	var source: String = get_source_file()
	var report: Dictionary = check(scene)
	report["source"] = source
	scene.set_meta(META, report)
	print("RETARGET_CHECK ", JSON.stringify(report))
	if not report["pass"]:
		push_error("retarget_post_import: %s failed: %s" % [source, ", ".join(report["problems"])])
	return scene


## The checks on an imported (retargeted) scene, without side effects.
static func check(scene: Node) -> Dictionary:
	var problems: PackedStringArray = []
	var skeletons: Array[Node] = scene.find_children("*", "Skeleton3D", true, false)
	if skeletons.is_empty():
		return {"pass": false, "problems": ["no Skeleton3D"], "skeleton": "", "bones": 0, "missing": []}
	var skeleton: Skeleton3D = skeletons[0]
	var profile: SkeletonProfileHumanoid = SkeletonProfileHumanoid.new()
	var missing: PackedStringArray = []
	var mapped: int = 0
	for i: int in profile.bone_size:
		var bone: StringName = profile.get_bone_name(i)
		if skeleton.find_bone(bone) >= 0:
			mapped += 1
		elif profile.is_required(i):
			missing.append(bone)
	if not missing.is_empty():
		problems.append("required profile bones missing: " + ",".join(missing))
	else:
		var head_y: float = _rest_origin(skeleton, "Head").y
		var hips_y: float = _rest_origin(skeleton, "Hips").y
		if not (head_y > hips_y and hips_y > _rest_origin(skeleton, "LeftFoot").y):
			problems.append("rest is not upright: Head, Hips and LeftFoot are not in falling order of height")
		if not (_rest_origin(skeleton, "LeftUpperArm").x > _rest_origin(skeleton, "RightUpperArm").x):
			problems.append("LeftUpperArm is not at larger x than RightUpperArm: sides swapped, or the rig faces -Z")
	return {
		"pass": problems.is_empty(), "problems": problems,
		"skeleton": String(scene.get_path_to(skeleton)), "bones": skeleton.get_bone_count(),
		"profile_bones_mapped": mapped, "missing": missing, "motion_scale": skeleton.motion_scale,
		"clips": _clips(scene),
	}


static func _rest_origin(skeleton: Skeleton3D, bone: String) -> Vector3:
	return skeleton.get_bone_global_rest(skeleton.find_bone(bone)).origin


static func _clips(scene: Node) -> PackedStringArray:
	var out: PackedStringArray = []
	for node: Node in scene.find_children("*", "AnimationPlayer", true, false):
		var player: AnimationPlayer = node
		for lib_name: StringName in player.get_animation_library_list():
			for clip: StringName in player.get_animation_library(lib_name).get_animation_list():
				out.append(String(clip) if lib_name == &"" else "%s/%s" % [lib_name, clip])
	return out
