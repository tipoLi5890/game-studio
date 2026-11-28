extends RefCounted
## Builds a SpriteFrames from frames/1 folders that are already inside the project and imported,
## and seats an AnimatedSprite2D on the set's pivot. The in-engine twin of
## scripts/frames_to_spriteframes.py --layout files: same names, speeds, loops and pivot.
##
##   const SpriteFramesBuilder = preload("sprite_frames_builder.gd")
##   var frames := SpriteFramesBuilder.build({&"run": "res://art/courier/courier_run"})
##   SpriteFramesBuilder.seat($Courier, frames)
##   ResourceSaver.save(frames, "res://art/courier/courier.tres")   # from an editor or -s script
##
## frames/1 pivot_norm [x, y] has its origin bottom-left and y up; Godot 2D is y down, so the
## pivot in texture pixels is (x * W, (1 - y) * H), and seat() sets offset = -pivot with
## centered off. One SpriteFrames holds one canvas and pivot here: build() refuses a mix (the
## Python converter's atlas layout packs a mix into one box instead).

const REQUIRED: PackedStringArray = ["schema", "tool", "canvas", "pivot_norm", "key_color", "fps_hint",
	"loop", "register", "verdict", "frames"]


static func read_frames_json(dir: String) -> Dictionary:
	var path := dir.path_join("frames.json")
	if not FileAccess.file_exists(path):
		push_error("frames.json not found: %s" % path)
		return {}
	var parsed: Variant = JSON.parse_string(FileAccess.get_file_as_string(path))
	if not parsed is Dictionary:
		push_error("frames.json is not a JSON object: %s" % path)
		return {}
	var d: Dictionary = parsed
	if d.get("schema", "") != "frames/1":
		push_error("%s: schema %s, this builder takes frames/1" % [path, d.get("schema", "(none)")])
		return {}
	for key in REQUIRED:
		if not d.has(key):
			push_error("%s: frames/1 without %s (a producer bug)" % [path, key])
			return {}
	return d


static func pivot_px(d: Dictionary) -> Vector2:
	var canvas: Array = d["canvas"]
	var pn: Array = d["pivot_norm"]
	return Vector2(float(pn[0]) * float(canvas[0]), (1.0 - float(pn[1])) * float(canvas[1]))


## dirs: animation name -> res:// folder holding frames.json and its PNGs. Null on any problem
## (each one reported with push_error).
static func build(dirs: Dictionary) -> SpriteFrames:
	var frames := SpriteFrames.new()
	frames.remove_animation(&"default")
	var pivot := Vector2.INF
	var canvas := Vector2.ZERO
	var block := 0
	for anim: StringName in dirs:
		var dir: String = dirs[anim]
		var d := read_frames_json(dir)
		if d.is_empty():
			return null
		var c := Vector2(float(d["canvas"][0]), float(d["canvas"][1]))
		var p := pivot_px(d)
		if pivot == Vector2.INF:
			pivot = p
			canvas = c
		elif not p.is_equal_approx(pivot) or c != canvas:
			push_error("one SpriteFrames holds one canvas and pivot: %s is %s pivot %s, the first was %s pivot %s"
				% [dir, c, p, canvas, pivot])
			return null
		if d.get("pixel") is Dictionary:
			block = maxi(block, int(d["pixel"].get("block_px", 1)))
		frames.add_animation(anim)
		frames.set_animation_speed(anim, float(d["fps_hint"]))
		frames.set_animation_loop(anim, bool(d["loop"]))
		for f: Dictionary in d["frames"]:
			var tex := load(dir.path_join(String(f["file"]))) as Texture2D
			if tex == null:
				push_error("%s: frame %s did not load (is it imported?)" % [dir, f["file"]])
				return null
			frames.add_frame(anim, tex)
	frames.set_meta(&"pivot_px", pivot)
	frames.set_meta(&"box_px", canvas)
	if block > 0:
		frames.set_meta(&"pixel_block_px", block)
	return frames


## Puts the pivot on the node's position: centered off, offset = -pivot. Nearest filtering for a
## pixel set. To face the other way, mirror a parent with scale.x = -1 (it mirrors about the
## origin, which is the pivot).
static func seat(sprite: AnimatedSprite2D, frames: SpriteFrames) -> void:
	sprite.sprite_frames = frames
	sprite.centered = false
	sprite.offset = -(frames.get_meta(&"pivot_px", Vector2.ZERO) as Vector2)
	if int(frames.get_meta(&"pixel_block_px", 0)) > 0:
		sprite.texture_filter = CanvasItem.TEXTURE_FILTER_NEAREST
