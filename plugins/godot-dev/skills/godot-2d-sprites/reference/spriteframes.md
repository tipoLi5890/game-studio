# frames/1 to SpriteFrames, and AnimatedSprite2D playback

> Part of `godot-2d-sprites`. The converter is `scripts/frames_to_spriteframes.py`; its in-engine
> twin is `resources/sprite_frames_builder.gd`.

## 1. What each frames/1 key becomes

A frames/1 folder (from `codex-visual` or `sprite-from-video`) is one clip: equal-canvas PNGs, in
play order, and a `frames.json`. One folder becomes one animation of a `SpriteFrames`.

| frames/1 | Godot | Note |
|---|---|---|
| the folder name, or `DIR=NAME` on the command line | the animation name | letters, digits, `_` |
| `frames[].file`, in order | one frame each, duration 1.0 | `empty` frames stay (transparent) so the timing holds |
| `fps_hint` | `SpriteFrames.set_animation_speed` (frames per second) | one rate per clip |
| `loop` | the animation's loop: `"loop": 1` linear, `0` none in the `.tres` | the text stores the loop mode: `2` is ping-pong |
| `hold_last: true` | `loop: false` | a non-looping animation already stops on its last frame and holds it |
| `canvas`, `pivot_norm` | `centered = false`, `offset = -pivot` on the `AnimatedSprite2D` | section 2 |
| `register.reference_core_height_px` | metadata `core_height_px` | the node's scale, section 4 |
| `pixel.block_px` | metadata `pixel_block_px`, nearest filtering, the pixel `.import` | `reference/pixel-art-import.md` |
| `verdict.ok: false` | refused | the producer's own gate failed; `--accept-failed` overrides with a WARN |
| `key_color`, `register.mode` | not used by the engine | the frame audit on the asset side reads them |

A file stamped `frames/1` that misses a required key is a producer bug and is refused (exit 1);
an unstamped file is read with one `WARN`; any other stamp is refused.

## 2. The pivot: bottom-left y-up to Godot's y-down

`pivot_norm` `[x, y]` is a fraction of the canvas, origin bottom-left, y up. A Godot texture's
origin is its top-left corner and y points down, so the pivot in texture pixels is

```
pivot_px = (x * W, (1 - y) * H)
```

and the sprite is seated with `centered = false` and `offset = -pivot_px`: the drawn rectangle
starts at `-pivot_px`, so the pivot pixel lands on the node's position. A courier canvas of
24 x 32 with `pivot_norm [0.25, 0.125]` has its pivot at (6, 28); `offset = Vector2(-6, -28)`.
With `centered = true` the same seat is `offset = size / 2 - pivot_px`. Forgetting the flip
(using `y * H`) moves the feet by `(1 - 2y) * H`, most of a canvas for a ground set; the selftest
catches it by reading the pixel just above the pivot in every frame.

`SpriteFrames` has no per-animation offset. So:

- **Atlas layout** (the default) packs every frame into one sheet. When the animations differ in
  canvas or pivot, each cell is a common box and every frame is placed so its pivot lands on the
  same point of the box (pivots rounded to whole pixels, with a NOTE when that moves one). One
  `offset` then serves every animation.
- **Files layout** keeps one texture per PNG and refuses a mix of canvases or pivots. Make one
  `SpriteFrames` per canvas, or use the atlas layout.

The pivot and box go on the resource as metadata (`pivot_px`, `box_px`), so code that swaps
`sprite_frames` at runtime can re-seat the node: `SpriteFramesBuilder.seat(sprite, frames)`.

Facing the other way: mirror a parent `Node2D` with `scale.x = -1`. That mirrors about the
parent's origin, which is the pivot, whatever the offset.

## 3. Layouts and sheets

```bash
# atlas: courier.tres + courier.png (+ courier.png.import for a pixel set) + a seated scene
python3 scripts/frames_to_spriteframes.py game/art/courier/courier_run=run game/art/courier/courier_land=land \
    --out game/art/courier/courier.tres --scene game/art/courier/courier.tscn --node-name Courier
# files: each frame PNG is its own texture
python3 scripts/frames_to_spriteframes.py game/art/courier/courier_run=run --layout files --out game/art/courier/run.tres
# a grid sheet drawn by hand, cells in reading order, a one-shot with :once
python3 scripts/frames_to_spriteframes.py --sheet game/art/sentry/sentry.png --cell 32x32 \
    --anim idle=0-3@6 --anim alert=4-6@10:once --pivot 0.5,0 --out game/art/sentry/sentry.tres
```

- Every texture path in the `.tres` is relative to the `.tres` (`path="courier.png"`), which Godot
  resolves against the resource's folder. The textures must be inside the project: the script
  finds `project.godot` above `--out` and refuses a texture outside it.
- Atlas cells are `--padding` px apart (2 by default) and each `AtlasTexture` sets
  `filter_clip = true` unless the set is pixel art, so linear filtering does not pull in a
  neighbour's edge.
- A grid sheet must divide by the cell exactly; spacing between cells is not read.
- PNGs are decoded with the standard library: 8-bit, non-interlaced, any colour type. A large
  set takes seconds per megapixel.

The `.tres` it writes, trimmed:

```
[gd_resource type="SpriteFrames" format=3]

[ext_resource type="Texture2D" path="courier.png" id="1"]

[sub_resource type="AtlasTexture" id="run_0"]
atlas = ExtResource("1")
region = Rect2(0, 0, 40, 34)

[resource]
animations = [{
"frames": [{
"duration": 1.0,
"texture": SubResource("run_0")
}],
"loop": 1,
"name": &"run",
"speed": 12
}]
metadata/pivot_px = Vector2(20, 30)
metadata/box_px = Vector2(40, 34)
```

## 4. Scale: one per character

Godot 2D units are pixels. `reference_core_height_px` is the drawn character height in file
pixels, the same for every set of one character; to draw the courier `H` world pixels tall, scale
the node by `H / core_height_px`, once, on the character's root. Two sets of one character with
different core heights cannot both look right at one scale (the converter warns). A pixel set:
`reference/pixel-art-import.md`.

## 5. Playback

```gdscript
@onready var courier: AnimatedSprite2D = $Courier

func land() -> void:
	courier.play(&"land")                       # a one-shot: loop off in the SpriteFrames
	await courier.animation_finished             # fires once, on the last frame
	courier.play(&"run")
```

| Call or signal | What it does |
|---|---|
| `AnimatedSprite2D.play` | starts an animation (`custom_speed`, `from_end`); playing the current one again does not restart it |
| `AnimatedSprite2D.stop` · `AnimatedSprite2D.pause` | stop resets to frame 0; pause keeps the frame, and `play()` resumes from it |
| `AnimatedSprite2D.set_frame_and_progress` | jump to a frame without resetting the progress |
| `animation_finished` | a non-looping animation reached its end; the node stops on the last frame (`is_playing()` false) |
| `animation_looped` | a looping animation wrapped |
| `frame_changed` | every new frame: footstep sounds, hit frames |
| `speed_scale` | multiplies the animation's speed; a run cycle synced to ground speed sets it every frame |

Headless, an `AnimatedSprite2D` under `--fixed-fps 60` advances by the process delta like any
node: a three-frame one-shot at 8 fps stops on frame 2 with `animation_finished` once, and a
looping four-frame clip at 12 fps emits `animation_looped` within a second.

## 6. Building in the engine

`resources/sprite_frames_builder.gd` (preload it; it claims no global name) builds the same
`SpriteFrames` from folders already imported into the project, for content loaded at runtime or a
tool script:

```gdscript
extends SceneTree
# godot --headless -l en --path game --quit-after 600 -s res://tools/build_courier_frames.gd
const SpriteFramesBuilder = preload("res://tools/sprite_frames_builder.gd")

func _initialize() -> void:
	var frames := SpriteFramesBuilder.build({&"run": "res://art/courier/courier_run"})
	var err := ResourceSaver.save(frames, "res://art/courier/run.tres") if frames else FAILED
	print("BUILD_DONE err=%d" % err)
	quit(0 if err == OK else 1)
```

A `SpriteFrames` created in code starts with an animation named `default`; the builder removes it, and so
should any code that builds one by hand. `build()` returns null (with `push_error`) on a missing
or mis-stamped `frames.json`, a frame that did not load (not imported yet), or a second canvas.
Run the project's `--import` once before a script that loads the PNGs.

## 7. Checking it headless

What proves a conversion, without a window (the selftest does each):

- the `.tres` loads, `SpriteFrames.get_animation_names` and `SpriteFrames.get_frame_count` match
  the folders, and the speed and loop match `fps_hint` and `loop`;
- every `AtlasTexture` region has the box size, and `AtlasTexture.get_image` gives the frame's
  pixels: read the pixel just above the pivot and compare it with the source frame's;
- the scene's `offset` is `-pivot_px`; a `Sprite2D` given the same texture, `centered` and
  `offset` reports `Sprite2D.get_rect` starting at `-pivot_px`.

What it cannot prove: how the frame looks on screen (headless renders nothing), and filtering.

## 8. Failure modes

| Symptom | Cause | Check |
|---|---|---|
| The feet float or sink by most of a canvas | the pivot's y was not flipped | the pixel above `pivot_px` in each frame |
| Sets of one character jump when the animation changes | different canvases or pivots in a files layout, or `offset` not re-seated after swapping `sprite_frames` | atlas layout, or `seat()` after each swap |
| An extra animation called `default` | created in code and `default` never removed | the names list |
| A one-shot loops, or a loop stops | `loop` written from the wrong key, or a ping-pong mode read as a bool | `SpriteFrames.get_animation_loop_mode` |
| `ERROR: ... referenced non-existent resource` on load | a texture outside the project, or moved after conversion | load the `.tres` in a `-s` run and scan for `ERROR:` |
| A sprite bleeds its neighbour's edge | linear filtering across packed cells | padding and `filter_clip`, or nearest filtering |
| Two sets of the courier draw at different sizes | different `reference_core_height_px` | the converter's WARN |
