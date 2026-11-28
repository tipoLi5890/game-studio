@tool
extends EditorScenePostImport
## Import script that counts what an import produced and says so in the import log.
##
## Set it as a model's import script (`import_script/path` in the model's `.import`). On every
## (re)import it walks the scene the importer built and prints one line,
## `IMPORT_AUDIT {json}`, with triangles, surfaces, distinct materials, the largest texture side,
## bones, collision shapes and clip names; the same dictionary is stored as meta `import_audit` on
## the scene root, so game code and tests can read it from the imported scene.
##
## `audit(root)` is static: a headless check can preload this file and count a scene that is
## already imported without running an import (scripts/model_audit.py does).

const META: StringName = &"import_audit"


func _post_import(scene: Node) -> Object:
	var report: Dictionary = audit(scene)
	report["source"] = get_source_file()
	scene.set_meta(META, report)
	print("IMPORT_AUDIT ", JSON.stringify(report))
	return scene


static func audit(root: Node) -> Dictionary:
	var tris: int = 0
	var slots: int = 0
	var other_primitives: int = 0
	var meshes: int = 0
	var materials: Dictionary = {}
	var tex_px: int = 0
	var tex_path: String = ""
	var bones: int = 0
	var skeletons: int = 0
	var shapes: int = 0
	var clips: PackedStringArray = []
	var nodes: Array[Node] = [root]
	nodes.append_array(root.find_children("*", "", true, false))
	for node: Node in nodes:
		if node is MeshInstance3D:
			var mi: MeshInstance3D = node
			if mi.mesh == null:
				continue
			meshes += 1
			for s: int in mi.mesh.get_surface_count():
				slots += 1
				var counted: Vector2i = _surface_triangles(mi.mesh, s)
				tris += counted.x
				other_primitives += counted.y
				var mat: Material = mi.get_active_material(s)
				if mat != null:
					materials[mat] = true
		elif node is Skeleton3D:
			skeletons += 1
			bones = maxi(bones, (node as Skeleton3D).get_bone_count())
		elif node is CollisionShape3D:
			shapes += 1
		elif node is AnimationPlayer:
			var player: AnimationPlayer = node
			for lib_name: StringName in player.get_animation_library_list():
				for clip: StringName in player.get_animation_library(lib_name).get_animation_list():
					clips.append(String(clip) if lib_name == &"" else "%s/%s" % [lib_name, clip])
	for mat: Material in materials:
		for tex: Texture2D in _material_textures(mat):
			var side: int = maxi(tex.get_width(), tex.get_height())
			if side > tex_px:
				tex_px = side
				tex_path = tex.resource_path
	return {
		"root": String(root.name), "root_type": root.get_class(),
		"tris": tris, "surfaces": slots, "non_triangle_surfaces": other_primitives,
		"meshes": meshes, "materials": materials.size(), "tex_px": tex_px, "tex_path": tex_path,
		"bones": bones, "skeletons": skeletons, "collision_shapes": shapes, "clips": clips,
	}


## (triangles, 1 if the surface is not a triangle list) for one surface of any Mesh.
static func _surface_triangles(mesh: Mesh, surface: int) -> Vector2i:
	if mesh is ArrayMesh:
		var am: ArrayMesh = mesh
		if am.surface_get_primitive_type(surface) != Mesh.PRIMITIVE_TRIANGLES:
			return Vector2i(0, 1)
		var indexed: int = am.surface_get_array_index_len(surface)
		return Vector2i((indexed if indexed > 0 else am.surface_get_array_len(surface)) / 3, 0)
	var arrays: Array = mesh.surface_get_arrays(surface)
	var indices: PackedInt32Array = arrays[Mesh.ARRAY_INDEX] if arrays[Mesh.ARRAY_INDEX] != null else PackedInt32Array()
	if indices.size() > 0:
		return Vector2i(indices.size() / 3, 0)
	var verts: PackedVector3Array = arrays[Mesh.ARRAY_VERTEX]
	return Vector2i(verts.size() / 3, 0)


static func _material_textures(mat: Material) -> Array[Texture2D]:
	var found: Array[Texture2D] = []
	if mat is BaseMaterial3D:
		for param: int in BaseMaterial3D.TEXTURE_MAX:
			var tex: Texture2D = (mat as BaseMaterial3D).get_texture(param)
			if tex != null:
				found.append(tex)
	elif mat is ShaderMaterial and (mat as ShaderMaterial).shader != null:
		var sm: ShaderMaterial = mat
		for uniform: Dictionary in sm.shader.get_shader_uniform_list():
			var value: Variant = sm.get_shader_parameter(uniform["name"])
			if value is Texture2D:
				found.append(value)
	if mat.next_pass != null:
		found.append_array(_material_textures(mat.next_pass))
	return found
