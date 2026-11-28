# Godot 3 to 4: the renames, the converter, and what it gets wrong

Old names are written plain here and new ones in backticks, because only the new ones exist in
the engine in use. The full table (235 rows: classes, global functions, constants, members,
syntax, shader built-ins, project settings) lives in `scripts/version_scan.py`; print it with
`version_scan.py table`, or only the rows the converter leaves with `table --left`.

## The order of a port

1. **Copy the project** to a scratch folder. `--convert-3to4` rewrites files in place and keeps
   no backup.
2. **Scan the original**, so you have the list before anything changes:
   `version_scan.py scan path/to/project --hints`.
3. **`--validate-conversion-3to4`** lists what the converter would rename, file by file
   (`Line(1), KinematicBody2D -> CharacterBody2D`) and changes nothing. It does create `.godot/`.
4. **`--convert-3to4`** on the copy. It rewrites `.gd`, `.tscn`, `.tres` and `project.godot`,
   renames each `.shader` to `.gdshader`, and sets `config_version=5` with a comment line on top.
5. **Scan the converted copy.** What is left is what the converter missed (below).
6. **Load everything** with `godot-verify`: the parser and the shader compiler are the last word;
   a scan only knows the names in its table.

Both converter commands take optional `[max_file_kb] [max_line_size]` arguments (from `--help`).
Run them `--headless -l en --path <copy>`.

## What the converter rewrites well

Every row of the table marked "rewrites" is checked against the engine's converter by
`version_scan.py --selftest --engine`. The families:

| Godot 3 | Godot 4 |
|---|---|
| 3D nodes without a suffix: Spatial, KinematicBody, Area, RayCast, Camera, MeshInstance, ... | `Node3D`, `CharacterBody3D`, `Area3D`, `RayCast3D`, `Camera3D`, `MeshInstance3D` |
| KinematicBody2D, Sprite, AnimatedSprite, Position2D, Particles2D | `CharacterBody2D`, `Sprite2D`, `AnimatedSprite2D`, `Marker2D`, `GPUParticles2D` |
| Reference, Directory, Quat, Transform, Pool*Array | `RefCounted`, `DirAccess`, `Quaternion`, `Transform3D`, `PackedStringArray` and the other packed arrays |
| VisualServer, Physics2DServer, PhysicsServer, ARVR* | `RenderingServer`, `PhysicsServer2D`, `PhysicsServer3D`, `XRServer` and the XR nodes |
| deg2rad, rad2deg, stepify, range_lerp, rand_range, str2var, var2str, linear2db | `deg_to_rad()`, `rad_to_deg()`, `snapped()`, `remap()`, `randf_range()`, `str_to_var()`, `var_to_str()`, `linear_to_db()` |
| BUTTON_LEFT, KEY_CONTROL, TYPE_REAL, PAUSE_MODE_PROCESS | `MOUSE_BUTTON_LEFT`, `KEY_CTRL`, `TYPE_FLOAT`, `Node.PROCESS_MODE_ALWAYS` |
| Color.white and the other lower-case colours | `Color.WHITE` |
| rect_position, rect_size, rect_min_size on controls | `Control.position`, `Control.size`, `Control.custom_minimum_size` |
| OS.get_ticks_msec, OS.window_size, Engine.editor_hint | `Time.get_ticks_msec`, `Window.size` through `get_window()`, `Engine.is_editor_hint` |
| export, onready, tool, yield, setget, remote func, ._ready() | `@export`, `@onready`, `@tool`, `await`, a property with `set`/`get`, `@rpc`, `super._ready()` |
| connect("signal", self, "method") | `connect("signal", Callable(self, "method"))` (the Godot 4 form is `ready.connect(method)`) |
| move_and_slide(velocity, up) | `velocity` and `up_direction` set first, then `CharacterBody2D.move_and_slide` with no arguments |
| shader NORMALMAP, hint_color, WORLD_MATRIX, CAMERA_MATRIX | `NORMAL_MAP`, `source_color`, `MODEL_MATRIX`, `INV_VIEW_MATRIX` |
| window/size/width and height | `display/window/size/viewport_width` and `viewport_height` |

## What the converter leaves (and the engine still rejects)

`version_scan.py table --left` prints all 28. The ones that come up most:

| Godot 3 | Godot 4 | Why it matters |
|---|---|---|
| File, File.new() then open() | `FileAccess.open` (static, returns the file or null) | parse error: Identifier "File" not declared |
| Particles | `GPUParticles3D` | parse error: Could not find type |
| funcref(obj, "m") | `Callable` (or the method itself) | parse error |
| idle_frame | `SceneTree.process_frame` | the converter writes `await get_tree().idle_frame`, which **parses** and fails only when it runs |
| tween.interpolate_property(...) on a Tween node | `Node.create_tween` then `Tween.tween_property` | the Tween node is gone |
| update() on a CanvasItem | `CanvasItem.queue_redraw` | parse error: Function "update()" not found (a hint in the scan: other classes have an update) |
| raise() | `CanvasItem.move_to_front` | parse error |
| Engine.target_fps | `Engine.max_fps` | parse error |
| playback_speed | `AnimationPlayer.speed_scale` | parses, even on a typed `AnimationPlayer`; the assignment fails only when it runs |
| Label valign, percent_visible | `Label.vertical_alignment`, `Label.visible_ratio` | both parse on a typed `Label`; percent_visible fails when it runs, valign raises nothing at all |
| JOY_BUTTON_0, JOY_ANALOG_LX | `JOY_BUTTON_A`, `JOY_AXIS_LEFT_X` | parse error: Identifier not declared |
| rset("hp", 1) | an `@rpc` function, or a `MultiplayerSynchronizer` | gone |
| shader SCREEN_TEXTURE, DEPTH_TEXTURE | a uniform with `hint_screen_texture` / `hint_depth_texture` | the shader compiler says so: `SCREEN_TEXTURE has been removed in favor of using hint_screen_texture with a uniform.` |
| scene headers `format=2`, `ExtResource( 1 )` | the editor writes `format=3` on save | a `format=2` scene still loads; read its node types |

Also not rewritten, and not in the table because they are call shapes rather than names:
set_cell(x, y, id) (`TileMapLayer.set_cell` takes the cell as a `Vector2i`, then the source id and
the atlas coordinates; `TileMap.set_cell` puts the layer first) and intersect_ray(from, to)
(`PhysicsDirectSpaceState2D.intersect_ray` takes one `PhysicsRayQueryParameters2D`, made with
`PhysicsRayQueryParameters2D.create`). The parser rejects both when the receiver is typed; on an
untyped variable it has nothing to check them against.

Removed properties are the quiet ones: assigning one on a typed node parses. Only a scan or a run
finds them.

## What the converter gets wrong

Why a converted project is never done until it loads clean:

- **It renames node names that look like classes.** `[node name="Sprite" type="Sprite"]` becomes
  `name="Sprite2D"`, and `$Sprite` in code becomes `$Sprite2D` to match. A node named Shape under a
  2D body becomes `Shape3D`. Paths written as strings (`get_node("Player/Sprite")`) are not
  changed, and now point at nothing.
- **It writes code that is wrong but parses.** `yield(get_tree(), "idle_frame")` becomes
  `await get_tree().idle_frame`. `Label.ALIGN_CENTER` becomes `Label.ALIGNMENT_CENTER`, which does
  not exist (`HORIZONTAL_ALIGNMENT_CENTER` does). Directory.new() becomes DirAccess.new(), which
  the parser rejects as abstract (`DirAccess.open` is the call).
- **It writes prose into a script.** For `master func` it inserts the line `The master and
  mastersync rpc behavior is not officially supported anymore...` above the function: a parse
  error until someone deletes it.
- **It renames old names that are still valid Godot 4 classes.** Texture becomes `Texture2D`,
  Viewport becomes `SubViewport`, Light2D becomes `PointLight2D`. Each is often right, but
  `Texture`, `Viewport` and `Light2D` are real Godot 4 base classes, so neither the converter nor a
  scan can know; read those lines.
- **`--validate-conversion-3to4` under-reports.** It does not list `onready var`, which
  `--convert-3to4` then rewrites. It also prints `ERROR: PCRE2 Error: unknown substring`, which does
  not stop it. Trust the converted files and a second scan, not the validation list.

## What the parser tells you for free

Loading Godot 3 code in Godot 4 often names the fix: `The "export" keyword was removed in Godot
4. Use an export annotation ("@export", "@export_range", etc.) instead.`, the same for `onready`,
`tool` and `yield`; `Function "deg2rad()" not found in base self. Did you mean to use
"deg_to_rad()"?`; `Cannot find member "white" in base "Color". Did you mean to use "WHITE"?`.
Renamed classes get no hint (`Could not find base class "KinematicBody2D"`), which is where the
scan's class rows earn their keep.
