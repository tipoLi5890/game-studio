#!/usr/bin/env python3
"""version_scan.py — find Godot 3 names and syntax in a Godot 4 project, and check API names.

  version_scan.py scan PATH...              # .gd .tscn .tres .godot .shader .gdshader under each PATH
  version_scan.py scan PATH --hints         # also print the HINT lines (names that may be old)
  version_scan.py api CharacterBody2D Node.queue_redraw deg_to_rad --godot /path/to/Godot
  version_scan.py api --table --godot /path/to/Godot    # every current name in the rename table
  version_scan.py table --left              # the rename table; --left: only rows the converter leaves
  version_scan.py --selftest                # the scanner on fixtures (standard library only)
  version_scan.py --selftest --engine       # the table against the binary: needs GODOT_BIN

scan prints one line per finding:
  HIT  player.gd:1:9 class KinematicBody2D -> CharacterBody2D (converter)
  HINT player.gd:12:6 member update() -> queue_redraw() (suggested) CanvasItem only; a method of
       your own with this name is fine
A HIT is a name or syntax that cannot be right in Godot 4: the old name is not in the engine's
class reference, or the syntax was removed. A HINT is a name Godot 4 still has in some class, so
only the context tells. Where the mapping comes from: (converter) the engine's own
--convert-3to4 rewrites it; (compiler) the engine's error message names the replacement;
(suggested) the converter leaves it, the old name is gone from the class reference and the new
one is there, but the engine does not state the mapping. A line ending in a
`version-scan: ignore` comment is skipped. Strings, comments and node paths ($Sprite) are not
scanned in GDScript.

api dumps the class reference of the binary with --doctool into a temp folder (the current
directory of that run is the temp folder too) and looks each name up: Class, Class.member
(methods, properties and their setters and getters, signals, constants), a global function or
constant (deg_to_rad, KEY_CTRL), an annotation (@export). --table checks every current name the
rename table offers, and that every old name it calls impossible is absent.

--selftest --engine also runs --convert-3to4 on a temp copy of a Godot 3 fixture built from the
table, and checks each row's converter claim (rewritten, or left as it was), compiles every
shader row (old fails, new compiles) and loads every syntax row (old fails, new parses).

The binary is --godot PATH, else $GODOT_BIN (a macOS Godot.app is taken to Contents/MacOS/Godot);
never guessed. Exit codes: 0 clean (scan: no HIT; api: every name found); 2 a HIT, or a name not
found; 3 an IO error, no binary, a dump that failed; 1 usage. Standard library only.
"""
import argparse
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET

TOOL = 'version_scan'
SCANNED = ('.gd', '.tscn', '.tres', '.godot', '.shader', '.gdshader')
IGNORE = re.compile(r'(#|;|//)\s*version-scan:\s*ignore\s*$')

# ------------------------------------------------------------------------------ the rename table
# Each row: kind, old (shown), new (shown), tier (hit|hint), conv (--convert-3to4 rewrites it),
# regex (on GDScript code with strings, comments and node paths blanked), checks for --engine, an
# example line of Godot 3 code for the converter fixture, and a note.

ROWS = []


def row(kind, old, new, tier, conv, regex, need=(), gone=(), example=None, ext='gd', note='', want=None):
    ROWS.append({'kind': kind, 'old': old, 'new': new, 'tier': tier, 'conv': conv, 're': re.compile(regex),
                 'need': list(need), 'gone': list(gone), 'example': example, 'ext': ext, 'note': note,
                 'want': want if want is not None else re.sub(r'\(.*$', '', new.split(' ')[0])})


def cls(old, new, conv=True, note=''):
    row('class', old, new, 'hit', conv, rf'(?<![\w.$%@"]){old}(?!\w)', need=[new], gone=[old],
        example=f'var v: {old}', note=note)


def func(old, new, need=None, conv=True, note='', want=None):
    row('function', f'{old}()', f'{new}()', 'hit', conv, rf'(?<![\w.])(?<!func ){old}\s*\(', need=[need or new],
        gone=[f'@{old}'], example=f'var v = {old}(1.0)', note=note, want=want)


def const(old, new, owner=None, conv=True, note=''):
    row('constant', old, new, 'hit', conv, rf'(?<![\w]){old}(?!\w)', need=[f'{owner}.{new}' if owner else new],
        gone=[f'*{old}'], example=f'var v = {old}', note=note)


def member(old, new, owner, form='call', tier='hit', conv=True, example=None, note='', want=None, need=None):
    regex = rf'(?<![\w$%])(?<!func ){old}\s*\(' if form == 'call' else rf'(?<![\w$%]){old}(?!\w)'
    shown = f'{old}()' if form == 'call' else old
    row('member', shown, new, tier, conv, regex, need=need or [f'{owner}.{re.sub(r"[(].*$", "", new)}'],
        gone=[f'.{old}'] if tier == 'hit' else [], example=example, note=note, want=want)


def qual(old, new, need, conv=True, example=None, note='', want=None):
    c, m = old.split('.')
    row('member', old, new, 'hit', conv, rf'(?<![\w.]){c}\.{m}(?!\w)', need=[need], gone=[old],
        example=example or f'var v = {old}', note=note, want=want)


# classes the converter renames; the old name is gone from the engine
for _old, _new in [
        ('KinematicBody2D', 'CharacterBody2D'), ('KinematicBody', 'CharacterBody3D'), ('Spatial', 'Node3D'),
        ('Sprite', 'Sprite2D'), ('AnimatedSprite', 'AnimatedSprite2D'), ('Particles2D', 'GPUParticles2D'),
        ('CPUParticles', 'CPUParticles3D'), ('Position2D', 'Marker2D'), ('Position3D', 'Marker3D'),
        ('RayCast', 'RayCast3D'), ('Area', 'Area3D'), ('RigidBody', 'RigidBody3D'), ('StaticBody', 'StaticBody3D'),
        ('CollisionShape', 'CollisionShape3D'), ('CollisionPolygon', 'CollisionPolygon3D'),
        ('MeshInstance', 'MeshInstance3D'), ('Camera', 'Camera3D'), ('Light', 'Light3D'),
        ('DirectionalLight', 'DirectionalLight3D'), ('OmniLight', 'OmniLight3D'), ('SpotLight', 'SpotLight3D'),
        ('Path', 'Path3D'), ('PathFollow', 'PathFollow3D'), ('NavigationMeshInstance', 'NavigationRegion3D'),
        ('NavigationPolygonInstance', 'NavigationRegion2D'), ('VisibilityNotifier2D', 'VisibleOnScreenNotifier2D'),
        ('VisibilityEnabler2D', 'VisibleOnScreenEnabler2D'), ('VisibilityNotifier', 'VisibleOnScreenNotifier3D'),
        ('VisibilityEnabler', 'VisibleOnScreenEnabler3D'), ('Listener', 'AudioListener3D'),
        ('Listener2D', 'AudioListener2D'), ('ARVRCamera', 'XRCamera3D'), ('ARVROrigin', 'XROrigin3D'),
        ('ARVRController', 'XRController3D'), ('ARVRAnchor', 'XRAnchor3D'), ('ARVRInterface', 'XRInterface'),
        ('ARVRServer', 'XRServer'), ('ARVRPositionalTracker', 'XRPositionalTracker'), ('Skeleton', 'Skeleton3D'),
        ('BoneAttachment', 'BoneAttachment3D'), ('SoftBody', 'SoftBody3D'), ('VehicleBody', 'VehicleBody3D'),
        ('VehicleWheel', 'VehicleWheel3D'), ('Joint', 'Joint3D'), ('Generic6DOFJoint', 'Generic6DOFJoint3D'),
        ('HingeJoint', 'HingeJoint3D'), ('PinJoint', 'PinJoint3D'), ('SliderJoint', 'SliderJoint3D'),
        ('ConeTwistJoint', 'ConeTwistJoint3D'), ('GIProbe', 'VoxelGI'), ('BakedLightmap', 'LightmapGI'),
        ('ViewportContainer', 'SubViewportContainer'), ('ToolButton', 'Button'), ('Directory', 'DirAccess'),
        ('Reference', 'RefCounted'), ('Quat', 'Quaternion'), ('Transform', 'Transform3D'),
        ('VisualServer', 'RenderingServer'), ('Physics2DServer', 'PhysicsServer2D'),
        ('PhysicsServer', 'PhysicsServer3D'), ('Navigation2DServer', 'NavigationServer2D'),
        ('NavigationServer', 'NavigationServer3D'), ('StreamTexture', 'CompressedTexture2D'),
        ('ProceduralSky', 'Sky'), ('PanoramaSky', 'Sky'), ('SpatialMaterial', 'StandardMaterial3D'),
        ('CubeMesh', 'BoxMesh'), ('Shape', 'Shape3D'), ('BoxShape', 'BoxShape3D'), ('SphereShape', 'SphereShape3D'),
        ('CapsuleShape', 'CapsuleShape3D'), ('CylinderShape', 'CylinderShape3D'),
        ('ConvexPolygonShape', 'ConvexPolygonShape3D'), ('ConcavePolygonShape', 'ConcavePolygonShape3D'),
        ('RayShape', 'SeparationRayShape3D'), ('RayShape2D', 'SeparationRayShape2D'),
        ('PlaneShape', 'WorldBoundaryShape3D'), ('LineShape2D', 'WorldBoundaryShape2D'),
        ('HeightMapShape', 'HeightMapShape3D'), ('NetworkedMultiplayerENet', 'ENetMultiplayerPeer'),
        ('EditorSpatialGizmo', 'EditorNode3DGizmo'), ('EditorSpatialGizmoPlugin', 'EditorNode3DGizmoPlugin'),
        ('Physics2DShapeQueryParameters', 'PhysicsShapeQueryParameters2D'),
        ('Physics2DTestMotionResult', 'PhysicsTestMotionResult2D'),
        ('PhysicsDirectBodyState', 'PhysicsDirectBodyState3D'), ('Physics2DDirectBodyState', 'PhysicsDirectBodyState2D'),
        ('Physics2DDirectSpaceState', 'PhysicsDirectSpaceState2D'), ('PhysicsDirectSpaceState', 'PhysicsDirectSpaceState3D'),
        ('VisualInstance', 'VisualInstance3D'), ('GeometryInstance', 'GeometryInstance3D'),
        ('PopupDialog', 'Popup'), ('WindowDialog', 'Window'), ('AudioStreamOGGVorbis', 'AudioStreamOggVorbis'),
        ('AudioStreamSample', 'AudioStreamWAV'), ('DynamicFont', 'FontFile'), ('DynamicFontData', 'FontFile'),
        ('BitmapFont', 'FontFile'), ('CubeMap', 'Cubemap'), ('TextureArray', 'Texture2DArray'),
        ('EditorSceneImporter', 'EditorSceneFormatImporter'), ('YSort', 'Node2D'), ('ClippedCamera', 'Camera3D'),
        ('InterpolatedCamera', 'Camera3D'), ('ImmediateGeometry', 'ImmediateMesh'),
        ('TextureProgress', 'TextureProgressBar'), ('ResourceInteractiveLoader', 'ResourceLoader'),
        ('JSONParseResult', 'JSON'), ('PHashTranslation', 'OptimizedTranslation'),
        ('RemoteTransform', 'RemoteTransform3D'), ('GradientTexture', 'GradientTexture2D'),
        ('CSGShape', 'CSGShape3D'), ('VisualShaderNodeScalarConstant', 'VisualShaderNodeFloatConstant'),
        ('Occluder', 'OccluderInstance3D'), ('ShortCut', 'Shortcut'), ('AStar', 'AStar3D'),
        ('PoolStringArray', 'PackedStringArray'), ('PoolVector2Array', 'PackedVector2Array'),
        ('PoolIntArray', 'PackedInt32Array'), ('PoolRealArray', 'PackedFloat32Array'),
        ('PoolByteArray', 'PackedByteArray'), ('PoolColorArray', 'PackedColorArray'),
        ('PoolVector3Array', 'PackedVector3Array')]:
    cls(_old, _new)
# classes the converter leaves; the old name is gone, the new one is there
cls('Particles', 'GPUParticles3D', conv=False)
cls('File', 'FileAccess', conv=False, note='FileAccess.open(path, mode) replaces File.new() then open()')
cls('AnimationTreePlayer', 'AnimationTree', conv=False)
cls('GDScriptFunctionState', 'Signal', conv=False, note='a coroutine is awaited directly: await f()')
cls('Navigation2D', 'NavigationRegion2D', conv=False, note='the node is gone: NavigationRegion2D and NavigationAgent2D')
cls('Navigation', 'NavigationRegion3D', conv=False, note='the node is gone: NavigationRegion3D and NavigationAgent3D')

# global functions
for _old, _new in [('rand_range', 'randf_range'), ('stepify', 'snapped'), ('range_lerp', 'remap'),
                   ('deg2rad', 'deg_to_rad'), ('rad2deg', 'rad_to_deg'), ('linear2db', 'linear_to_db'),
                   ('db2linear', 'db_to_linear'), ('str2var', 'str_to_var'), ('var2str', 'var_to_str'),
                   ('inst2dict', 'inst_to_dict'), ('dict2inst', 'dict_to_inst')]:
    func(_old, _new)
func('bytes2var', 'bytes_to_var')
func('var2bytes', 'var_to_bytes')
func('parse_json', 'JSON.parse_string', need='JSON.parse_string', want='JSON.new()',
     note='the converter writes JSON.new() and parse(); JSON.parse_string(text) is one call')
func('to_json', 'JSON.stringify', need='JSON.stringify', want='stringify(')
func('funcref', 'Callable', need='Callable.bind', conv=False, note='Callable(object, "method"), or the method itself: f')
func('ColorN', 'Color.from_string', need='Color.from_string', conv=False, note='or a constant: Color.RED')
func('validate_json', 'JSON.parse', need='JSON.parse', conv=False,
     note='JSON.new().parse(text) returns an Error; get_error_message() says why')

# global and class constants
for _old, _new in [('BUTTON_LEFT', 'MOUSE_BUTTON_LEFT'), ('BUTTON_RIGHT', 'MOUSE_BUTTON_RIGHT'),
                   ('BUTTON_MIDDLE', 'MOUSE_BUTTON_MIDDLE'), ('BUTTON_WHEEL_UP', 'MOUSE_BUTTON_WHEEL_UP'),
                   ('BUTTON_WHEEL_DOWN', 'MOUSE_BUTTON_WHEEL_DOWN'), ('KEY_CONTROL', 'KEY_CTRL'),
                   ('TYPE_REAL', 'TYPE_FLOAT'), ('TYPE_QUAT', 'TYPE_QUATERNION'), ('TYPE_TRANSFORM', 'TYPE_TRANSFORM3D'),
                   ('TYPE_STRING_ARRAY', 'TYPE_PACKED_STRING_ARRAY'), ('TYPE_INT_ARRAY', 'TYPE_PACKED_INT32_ARRAY'),
                   ('TYPE_REAL_ARRAY', 'TYPE_PACKED_FLOAT32_ARRAY'), ('TYPE_RAW_ARRAY', 'TYPE_PACKED_BYTE_ARRAY'),
                   ('TYPE_VECTOR2_ARRAY', 'TYPE_PACKED_VECTOR2_ARRAY'), ('TYPE_VECTOR3_ARRAY', 'TYPE_PACKED_VECTOR3_ARRAY'),
                   ('TYPE_COLOR_ARRAY', 'TYPE_PACKED_COLOR_ARRAY')]:
    const(_old, _new)
const('PAUSE_MODE_PROCESS', 'PROCESS_MODE_ALWAYS', 'Node')
const('PAUSE_MODE_STOP', 'PROCESS_MODE_PAUSABLE', 'Node')
const('PAUSE_MODE_INHERIT', 'PROCESS_MODE_INHERIT', 'Node')
const('MODE_STATIC', 'FREEZE_MODE_STATIC', 'RigidBody2D', note='and set freeze = true; the converter does not')
const('MODE_KINEMATIC', 'FREEZE_MODE_KINEMATIC', 'RigidBody2D', note='and set freeze = true; the converter does not')
const('JOY_BUTTON_0', 'JOY_BUTTON_A', conv=False)
const('JOY_ANALOG_LX', 'JOY_AXIS_LEFT_X', conv=False)
const('VALIGN_CENTER', 'VERTICAL_ALIGNMENT_CENTER', conv=False)
row('constant', 'Color.white (any lower-case colour)', 'Color.WHITE', 'hit', True,
    r'(?<![\w])Color\.(?:white|black|red|green|blue|yellow|gray|transparent|aqua|orange|purple)(?!\w)',
    need=['Color.WHITE', 'Color.BLACK', 'Color.RED'], gone=['Color.white'], example='var v = Color.white',
    note='the parser also says: Did you mean "WHITE"?')

# members: the old name is gone from every class
member('linear_interpolate', 'lerp()', 'Vector2', example='var v = Vector2.ZERO.linear_interpolate(Vector2.ONE, 0.5)')
member('clamped', 'limit_length()', 'Vector2', example='var v = Vector2.ONE.clamped(1.0)')
member('tangent', 'orthogonal()', 'Vector2', example='var v = Vector2.ONE.tangent()')
member('find_last', 'rfind()', 'String', example='var v = "abc".find_last("a")')
member('http_escape', 'uri_encode()', 'String', example='var v = "a b".http_escape()')
member('is_network_master', 'is_multiplayer_authority()', 'Node', example='func f():\n\tvar v = is_network_master()')
member('get_network_master', 'get_multiplayer_authority()', 'Node', example='func f():\n\tvar v = get_network_master()')
member('world_to_map', 'local_to_map()', 'TileMapLayer', example='func f(tm):\n\tvar v = tm.world_to_map(Vector2.ZERO)')
member('map_to_world', 'map_to_local()', 'TileMapLayer', example='func f(tm):\n\tvar v = tm.map_to_world(Vector2.ZERO)')
member('get_world', 'get_world_3d()', 'Node3D', example='func f():\n\tvar v = get_world()')
member('change_scene', 'change_scene_to_file()', 'SceneTree', example='func f():\n\tget_tree().change_scene("res://depot.tscn")')
member('change_scene_to', 'change_scene_to_packed()', 'SceneTree',
       example='func f(p):\n\tget_tree().change_scene_to(p)')
for _old, _new in [('rect_position', 'position'), ('rect_size', 'size'), ('rect_min_size', 'custom_minimum_size'),
                   ('rect_rotation', 'rotation'), ('rect_scale', 'scale'), ('rect_pivot_offset', 'pivot_offset'),
                   ('rect_global_position', 'global_position')]:
    member(_old, _new, 'Control', form='prop', example=f'func f(c):\n\tc.{_old} = Vector2.ZERO')
member('smoothing_enabled', 'position_smoothing_enabled', 'Camera2D', form='prop',
       example='func f(cam):\n\tcam.smoothing_enabled = true')
member('smoothing_speed', 'position_smoothing_speed', 'Camera2D', form='prop',
       example='func f(cam):\n\tcam.smoothing_speed = 5.0')
member('bbcode_text', 'text', 'RichTextLabel', form='prop', example='func f(r):\n\tr.bbcode_text = "x"')
member('pause_mode', 'process_mode', 'Node', form='prop', example='func f():\n\tpause_mode = 0')
member('idle_frame', 'process_frame', 'SceneTree', form='prop', conv=False,
       example='func f():\n\tyield(get_tree(), "idle_frame")', want='process_frame',
       note='the converter writes await get_tree().idle_frame, which parses and fails only when it runs')
member('interpolate_property', 'create_tween().tween_property()', 'Tween', conv=False,
       need=['Node.create_tween', 'Tween.tween_property'],
       example='func f(tw):\n\ttw.interpolate_property(self, "position", Vector2.ZERO, Vector2.ONE, 1.0)',
       note='the Tween node is gone: create_tween() returns a Tween that starts by itself')
member('valign', 'vertical_alignment', 'Label', form='prop', conv=False, example='func f(l):\n\tl.valign = 1')
member('percent_visible', 'visible_ratio', 'Label', form='prop', conv=False, example='func f(l):\n\tl.percent_visible = 1.0')
member('playback_speed', 'speed_scale', 'AnimationPlayer', form='prop', conv=False,
       example='func f(a):\n\ta.playback_speed = 2.0')
member('raise', 'move_to_front()', 'CanvasItem', conv=False, example='func f():\n\traise()')
member('rset', 'rpc()', 'Node', conv=False, example='func f():\n\trset("hp", 1)',
       note='rset is gone: call an @rpc function, or sync the property with a MultiplayerSynchronizer')
qual('OS.get_ticks_msec', 'Time.get_ticks_msec()', 'Time.get_ticks_msec', example='var v = OS.get_ticks_msec()')
qual('OS.get_unix_time', 'Time.get_unix_time_from_system()', 'Time.get_unix_time_from_system',
     example='var v = OS.get_unix_time()')
qual('OS.set_window_title', 'get_window().title', 'Window.title', example='func f():\n\tOS.set_window_title("x")',
     want='get_window()')
qual('OS.window_size', 'get_window().size', 'Window.size', example='func f():\n\tvar v = OS.window_size',
     want='get_window().size')
qual('OS.get_screen_size', 'DisplayServer.screen_get_size()', 'DisplayServer.screen_get_size',
     example='var v = OS.get_screen_size()')
qual('OS.window_fullscreen', 'get_window().mode', 'Window.mode', example='func f():\n\tvar v = OS.window_fullscreen',
     want='get_window().mode')
qual('Engine.editor_hint', 'Engine.is_editor_hint()', 'Engine.is_editor_hint', example='var v = Engine.editor_hint')
qual('Engine.target_fps', 'Engine.max_fps', 'Engine.max_fps', conv=False, example='func f():\n\tEngine.target_fps = 30')

# members that Godot 4 still has somewhere: only a hint
member('update', 'queue_redraw()', 'CanvasItem', tier='hint', conv=False, example='func f():\n\tupdate()',
       note='CanvasItem only; update() on other classes, or a method of your own, is fine')
member('instance', 'instantiate()', 'PackedScene', tier='hint', example='func f(p):\n\tvar v = p.instance()',
       note='PackedScene.instance() is gone')
member('empty', 'is_empty()', 'Array', tier='hint', example='func f(a):\n\tif a.empty():\n\t\tpass')
member('invert', 'reverse()', 'Array', tier='hint', conv=False, example='func f(a):\n\ta.invert()',
       note='Array.invert() is gone; NoiseTexture2D.invert is a property')
member('remove', 'remove_at()', 'Array', tier='hint', conv=False, example='func f(a):\n\ta.remove(0)',
       note='Array.remove(index) is gone; DirAccess.remove(path) is not')
member('get_data', 'get_image()', 'Texture2D', tier='hint', conv=False, example='func f(t):\n\tvar v = t.get_data()',
       note='Texture.get_data() became Texture2D.get_image(); Image.get_data() still exists')
member('filename', 'scene_file_path', 'Node', form='prop', tier='hint', conv=False,
       example='func f():\n\tvar v = filename', note='Node.filename is gone; GLTFState.filename is not')

# syntax the parser rejects in Godot 4
row('syntax', 'export var', '@export var', 'hit', True, r'^\s*export\s*(?:\(|var\b)', need=['@export'],
    example='export var speed = 200')
row('syntax', 'onready var', '@onready var', 'hit', True, r'^\s*onready\s+var\b', need=['@onready'],
    example='onready var label = get_node("Label")',
    note='--validate-conversion-3to4 does not list it; --convert-3to4 does rewrite it')
row('syntax', 'tool', '@tool', 'hit', True, r'^\s*tool\s*$', need=['@tool'], example='tool')
row('syntax', 'yield(obj, "signal")', 'await obj.signal', 'hit', True, r'(?<![\w.])yield\s*\(',
    example='func f():\n\tyield(get_tree().create_timer(1.0), "timeout")', want='await')
row('syntax', 'setget', 'var x: T: set = ..., get = ...', 'hit', True, r'\bsetget\b',
    example='var hp = 10 setget set_hp\nfunc set_hp(v):\n\thp = v', want='set = set_hp')
row('syntax', 'remote/master/puppet func', '@rpc func', 'hit', True,
    r'^\s*(?:remote|master|puppet|remotesync|mastersync|puppetsync|sync)\s+func\b', need=['@rpc'],
    example='remote func ping():\n\tpass', want='@rpc',
    note='the converter turns master func into @rpc and writes a line of prose into the script')
row('syntax', 'connect("signal", target, "method")', 'signal.connect(callable)', 'hit', True,
    r'\bconnect\s*\(\s*"[^"]*"\s*,\s*[\w.]+\s*,\s*"', need=['Signal.connect'],
    example='func f():\n\tconnect("ready", self, "g")\nfunc g():\n\tpass', want='Callable(self, "g")',
    note='the converter writes connect("ready", Callable(self, "g")); ready.connect(g) is the Godot 4 form')
row('syntax', '.method() (call the parent)', 'super.method()', 'hint', True, r'^\s*\.\w+\s*\(',
    example='func _ready():\n\t._ready()', want='super._ready()')

# shaders
row('shader', '.shader file', '.gdshader', 'hit', True, r'.^', example='shader_type canvas_item;', ext='shader',
    want='', note='the converter renames the file; the editor loads .gdshader')
row('shader', 'NORMALMAP', 'NORMAL_MAP', 'hit', True, r'(?<!\w)NORMALMAP(?!\w)', ext='shader',
    example='shader_type spatial;\nvoid fragment() {\n\tvec3 n = NORMALMAP;\n}')
row('shader', 'SCREEN_TEXTURE', 'uniform sampler2D screen_texture : hint_screen_texture;', 'hit', False,
    r'(?<!\w)SCREEN_TEXTURE(?!\w)', ext='shader', want='SCREEN_TEXTURE',
    example='shader_type canvas_item;\nvoid fragment() {\n\tCOLOR = texture(SCREEN_TEXTURE, SCREEN_UV);\n}')
row('shader', 'DEPTH_TEXTURE', 'uniform sampler2D depth_texture : hint_depth_texture;', 'hit', False,
    r'(?<!\w)DEPTH_TEXTURE(?!\w)', ext='shader', want='DEPTH_TEXTURE',
    example='shader_type spatial;\nvoid fragment() {\n\tfloat d = texture(DEPTH_TEXTURE, SCREEN_UV).r;\n}')
row('shader', 'hint_color', 'source_color', 'hit', True, r'(?<!\w)hint_color(?!\w)', ext='shader',
    example='shader_type canvas_item;\nuniform vec4 tint : hint_color;\nvoid fragment() {\n\tCOLOR = tint;\n}')
row('shader', 'WORLD_MATRIX', 'MODEL_MATRIX', 'hit', True, r'(?<!\w)WORLD_MATRIX(?!\w)', ext='shader',
    example='shader_type spatial;\nvoid vertex() {\n\tVERTEX = (WORLD_MATRIX * vec4(VERTEX, 1.0)).xyz;\n}')
row('shader', 'CAMERA_MATRIX', 'INV_VIEW_MATRIX', 'hit', True, r'(?<!\w)CAMERA_MATRIX(?!\w)', ext='shader',
    example='shader_type spatial;\nvoid fragment() {\n\tvec3 c = CAMERA_MATRIX[3].xyz;\n}')

# project.godot and scene text
row('setting', 'config_version=4', 'config_version=5', 'hit', True, r'^config_version\s*=\s*4\s*$', ext='godot',
    example='config_version=4', want='config_version=5', note='a Godot 3 project file')
row('setting', 'window/size/width', 'window/size/viewport_width', 'hit', True, r'^window/size/width\s*=', ext='godot',
    example='config_version=4\n\n[display]\n\nwindow/size/width=640')
row('setting', 'window/size/height', 'window/size/viewport_height', 'hit', True, r'^window/size/height\s*=',
    ext='godot', example='config_version=4\n\n[display]\n\nwindow/size/height=360')
row('scene', 'format=2', 'format=3', 'hint', False, r'^\[gd_(?:scene|resource)\b[^\]]*\bformat=2\b', ext='tscn',
    example='[gd_scene load_steps=1 format=2]\n\n[node name="Depot" type="Node2D"]', want='format=2',
    note='Godot 3 scene text: it still loads, but read the node types and properties in it')

CLASS_ROWS = {r['old']: r for r in ROWS if r['kind'] == 'class'}
SCENE_PROPS = {r['old']: r for r in ROWS if r['kind'] == 'member' and not r['old'].endswith(')') and '.' not in r['old']}


# ------------------------------------------------------------------------------ scanning

def blank_gd(lines):
    """GDScript lines with string contents, comments and node paths replaced by spaces."""
    out, quote = [], None
    for line in lines:
        buf, i = [], 0
        while i < len(line):
            ch = line[i]
            if quote:
                if line.startswith(quote, i):
                    buf.append(quote)
                    i += len(quote)
                    quote = None
                    continue
                if ch == '\\' and len(quote) == 1:
                    buf.append('  ')
                    i += 2
                    continue
                buf.append(' ')
                i += 1
                continue
            if ch == '#':
                break
            if line.startswith('"""', i) or line.startswith("'''", i):
                quote = line[i:i + 3]
                buf.append(quote)
                i += 3
                continue
            if ch in '"\'':
                quote = ch
                buf.append(ch)
                i += 1
                continue
            if ch in '$%' and i + 1 < len(line) and (line[i + 1].isalnum() or line[i + 1] in '_/"'):
                j = i + 1
                if line[j] == '"':
                    k = line.find('"', j + 1)
                    j = len(line) if k < 0 else k + 1
                else:
                    while j < len(line) and (line[j].isalnum() or line[j] in '_/'):
                        j += 1
                buf.append(ch + ' ' * (j - i - 1))
                i = j
                continue
            buf.append(ch)
            i += 1
        if quote and len(quote) == 1:
            quote = None        # a single-quoted string does not span lines
        out.append(''.join(buf))
    return out


def finding(word, path, no, col, r, shown_old=None):
    how = 'converter' if r['conv'] else ('compiler' if r['kind'] == 'shader' else 'suggested')
    note = f' {r["note"]}' if r['note'] else ''
    return (word, f'{word:<4} {path}:{no}:{col} {r["kind"]} {shown_old or r["old"]} -> {r["new"]} ({how}){note}')


def scan_file(path, shown):
    try:
        text = path.read_text(encoding='utf-8', errors='replace')
    except OSError as e:
        raise SystemExit(f'{TOOL}: cannot read {path}: {e}')
    raw = text.splitlines()
    out = []
    ext = path.suffix
    if ext == '.gd':
        code = blank_gd(raw)
        for no, (line, orig) in enumerate(zip(code, raw), 1):
            if IGNORE.search(orig):
                continue
            for r in ROWS:
                if r['ext'] != 'gd':
                    continue
                m = r['re'].search(line)
                if m:
                    out.append(finding('HIT' if r['tier'] == 'hit' else 'HINT', shown, no, m.start() + 1, r))
    elif ext in ('.tscn', '.tres'):
        for no, line in enumerate(raw, 1):
            if IGNORE.search(line) or line.lstrip().startswith(';'):
                continue
            for r in ROWS:
                if r['kind'] == 'scene' and r['re'].search(line):
                    out.append(finding('HINT', shown, no, 1, r))
            for m in re.finditer(r'\btype="(\w+)"', line):
                r = CLASS_ROWS.get(m.group(1))
                if r:
                    out.append(finding('HIT', shown, no, m.start(1) + 1, r))
            m = re.match(r'^(\w+)\s*=', line)
            if m and m.group(1) in SCENE_PROPS:
                r = SCENE_PROPS[m.group(1)]
                out.append(finding('HIT' if r['tier'] == 'hit' else 'HINT', shown, no, 1, r))
    elif ext == '.godot':
        for no, line in enumerate(raw, 1):
            for r in ROWS:
                if r['kind'] == 'setting' and r['re'].search(line):
                    out.append(finding('HIT', shown, no, 1, r))
    elif ext in ('.shader', '.gdshader'):
        if ext == '.shader':
            out.append(finding('HIT', shown, 1, 1, next(r for r in ROWS if r['old'] == '.shader file')))
        code = [re.sub(r'//.*$', '', line) for line in raw]
        for no, line in enumerate(code, 1):
            if IGNORE.search(raw[no - 1]):
                continue
            for r in ROWS:
                if r['kind'] == 'shader':
                    m = r['re'].search(line)
                    if m:
                        out.append(finding('HIT', shown, no, m.start() + 1, r))
    return out


def iter_files(paths):
    for p in paths:
        p = pathlib.Path(p)
        if p.is_file():
            yield p, p.name
        elif p.is_dir():
            for f in sorted(p.rglob('*')):
                rel = f.relative_to(p)
                if f.is_file() and f.suffix in SCANNED and not any(part.startswith('.') for part in rel.parts):
                    yield f, rel.as_posix()
        else:
            raise SystemExit(f'{TOOL}: no such file or folder: {p}')


def cmd_scan(a):
    try:
        found, files = [], 0
        for f, shown in iter_files(a.paths):
            files += 1
            found += scan_file(f, shown)
    except SystemExit as e:
        print(e)
        return 3
    hits = [t for w, t in found if w == 'HIT']
    hints = [t for w, t in found if w == 'HINT']
    for t in hits + (hints if a.hints else []):
        print(t)
    word = 'FAIL' if hits else 'PASS'
    extra = '' if a.hints or not hints else ' (--hints to show them)'
    print(f'{TOOL}: {word} {len(hits)} hits, {len(hints)} hints in {files} files{extra}')
    return 2 if hits else 0


# ------------------------------------------------------------------------------ the class reference

def resolve_godot(flag):
    path = flag or os.environ.get('GODOT_BIN') or None
    if path and path.rstrip('/').endswith('.app') and os.path.isdir(path):
        path = os.path.join(path.rstrip('/'), 'Contents', 'MacOS', 'Godot')
    return path


class Reference:
    """Names from a --doctool dump: classes and their members, global functions and constants."""

    def __init__(self, folder):
        self.classes = {}
        for f in pathlib.Path(folder).rglob('*.xml'):
            try:
                root = ET.parse(f).getroot()
            except ET.ParseError:
                continue
            if root.tag != 'class':
                continue
            names = set()
            for tag in ('method', 'member', 'signal', 'constant', 'annotation'):
                for e in root.iter(tag):
                    names.add(e.get('name'))
                    for attr in ('setter', 'getter'):
                        if e.get(attr):
                            names.add(e.get(attr))
            self.classes[root.get('name')] = (root.get('inherits') or '', names)
        self.everything = set().union(*(n for _, n in self.classes.values())) if self.classes else set()

    def has_member(self, cname, member):
        while cname in self.classes:
            inherits, names = self.classes[cname]
            if member in names:
                return True
            cname = inherits
        return False

    def has(self, name):
        """Class, Class.member, @annotation, a global function or constant."""
        if name.startswith('@') and '.' not in name:
            return self.has_member('@GDScript', name)
        if '.' in name:
            c, m = name.split('.', 1)
            return self.has_member(c, m)
        if name in self.classes:
            return True
        return self.has_member('@GlobalScope', name) or self.has_member('@GDScript', name)

    def gone(self, spec):
        """True when an old name is absent: Class, Class.member, @function, *CONSTANT (any class), .member (any class)."""
        if spec.startswith('@'):
            return not (self.has_member('@GlobalScope', spec[1:]) or self.has_member('@GDScript', spec[1:]))
        if spec.startswith(('*', '.')):
            return spec[1:] not in self.everything
        if '.' in spec:
            c, m = spec.split('.', 1)
            return not self.has_member(c, m)
        return spec not in self.classes


def dump_reference(godot, folder):
    """--doctool into folder, run from an empty current directory. Returns an error text or None."""
    folder.mkdir(parents=True, exist_ok=True)
    cwd = folder.parent / 'doctool-cwd'
    cwd.mkdir(exist_ok=True)
    try:
        r = subprocess.run([godot, '--headless', '--doctool', str(folder)], cwd=cwd, capture_output=True, timeout=300)
    except (OSError, subprocess.TimeoutExpired) as e:
        return f'--doctool did not run: {e}'
    if not list(folder.rglob('*.xml')):
        return f'--doctool exited {r.returncode} and wrote no XML'
    return None


def with_reference(godot, fn):
    tmp = pathlib.Path(tempfile.mkdtemp(prefix='version-scan-doc-'))
    try:
        err = dump_reference(godot, tmp / 'classref')
        if err:
            print(f'{TOOL}: UNVERIFIED {err}')
            return 3
        return fn(Reference(tmp / 'classref'))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def table_problems(ref):
    problems = []
    for r in ROWS:
        for n in r['need']:
            if not ref.has(n):
                problems.append(f'{r["old"]} -> {r["new"]}: {n} is not in the class reference')
        for g in r['gone']:
            if not ref.gone(g):
                problems.append(f'{r["old"]} -> {r["new"]}: the old name {g.lstrip("*.@")} still exists, so it is no HIT')
    return problems


def cmd_table(a):
    rows = [r for r in ROWS if (not a.left or not r['conv']) and (not a.kind or r['kind'] == a.kind)]
    print('| kind | Godot 3 | Godot 4 | tier | converter | note |')
    print('|---|---|---|---|---|---|')
    for r in rows:
        cells = [r['kind'], r['old'], r['new'], r['tier'], 'rewrites' if r['conv'] else 'leaves', r['note']]
        print('| ' + ' | '.join(c.replace('|', '\\|') for c in cells) + ' |')
    print(f'{TOOL}: {len(rows)} rows')
    return 0


def cmd_api(a):
    godot = resolve_godot(a.godot)
    if not godot:
        print(f'{TOOL}: UNVERIFIED no Godot binary: pass --godot PATH or set GODOT_BIN')
        return 3
    if not a.names and not a.table:
        print(f'{TOOL}: api needs names or --table')
        return 1

    def check(ref):
        missing = []
        for n in a.names:
            ok = ref.has(n.rstrip('()'))
            print(f'{"FOUND  " if ok else "MISSING"} {n}')
            if not ok:
                missing.append(n)
        if a.table:
            problems = table_problems(ref)
            for p in problems:
                print(f'MISSING {p}')
            missing += problems
        total = len(a.names) + (len(ROWS) if a.table else 0)
        print(f'{TOOL}: {"FAIL" if missing else "PASS"} {len(missing)} missing of {total} checked '
              f'against {len(ref.classes)} classes')
        return 2 if missing else 0

    return with_reference(godot, check)


# ------------------------------------------------------------------------------ selftest

GD3_PLAYER = '''extends KinematicBody2D

export var speed = 200
onready var sprite = $Sprite
var hp = 3 setget set_hp

func _ready():
\tconnect("hit", self, "_on_hit")
\tyield(get_tree().create_timer(1.0), "timeout")
\tvar a = deg2rad(90)
\tsprite.modulate = Color.white
\tvar f = File.new()
\tupdate()

func set_hp(v):
\thp = v
'''

GD3_SCENE = '''[gd_scene load_steps=2 format=2]

[ext_resource path="res://player.gd" type="Script" id=1]

[node name="Player" type="KinematicBody2D"]
script = ExtResource( 1 )

[node name="Label" type="Label" parent="."]
rect_min_size = Vector2( 10, 10 )
'''

GD4_CLEAN = '''extends CharacterBody2D
## Lookalikes of old names that are all current Godot 4.

@export var speed: float = 200.0
@onready var sprite: Sprite2D = $Sprite
@onready var label: Label = %Label
var path_name: String = "KinematicBody2D Spatial yield( export var"  # yield( and Spatial in a comment
var basis_3d: Transform3D = Transform3D.IDENTITY
var route: Path2D
var hp: int = 3:
\tset(value):
\t\thp = value


func _ready() -> void:
\tsuper._ready()
\tready.connect(_on_ready)
\tawait get_tree().process_frame
\tsprite.modulate = Color.WHITE
\tvar angle: float = deg_to_rad(90.0)
\tvar text: String = """a Godot 3 tool line
tool
onready var x"""
\tvar quat: Quaternion = Quaternion.IDENTITY
\tprint(angle, text, quat, $"Sprite/Camera")
\tvar old_name: String = "Camera"  # version-scan: ignore


func _on_ready() -> void:
\tqueue_redraw()
'''

GD4_SCENE = '''[gd_scene format=3]

[node name="Sprite" type="Sprite2D"]

[node name="Camera" type="Camera2D" parent="."]
'''


def selftest_scan():
    fails = []
    root = pathlib.Path(tempfile.mkdtemp(prefix='version-scan-selftest-'))
    try:
        old = root / 'gd3'
        old.mkdir()
        (old / 'project.godot').write_text('config_version=4\n\n[application]\n\nconfig/name="Courier"\n')
        (old / 'player.gd').write_text(GD3_PLAYER)
        (old / 'depot.tscn').write_text(GD3_SCENE)
        (old / 'glow.shader').write_text('shader_type canvas_item;\nuniform vec4 tint : hint_color;\n'
                                         'void fragment() {\n\tCOLOR = texture(SCREEN_TEXTURE, SCREEN_UV) * tint;\n}\n')
        new = root / 'gd4'
        new.mkdir()
        (new / 'project.godot').write_text('config_version=5\n\n[application]\n\nconfig/name="Courier"\n')
        (new / 'courier.gd').write_text(GD4_CLEAN)
        (new / 'depot.tscn').write_text(GD4_SCENE)
        (new / 'glow.gdshader').write_text('shader_type canvas_item;\nuniform vec4 tint : source_color;\n'
                                           '// SCREEN_TEXTURE was Godot 3\nvoid fragment() {\n\tCOLOR = tint;\n}\n')
        me = [sys.executable, str(pathlib.Path(__file__).resolve())]

        def run(args):
            r = subprocess.run(me + args, capture_output=True, text=True, timeout=60)
            return r.returncode, r.stdout + r.stderr

        code, out = run(['scan', str(old), '--hints'])
        want = ['HIT  player.gd:1:9 class KinematicBody2D -> CharacterBody2D (converter)',
                'player.gd:3:1 syntax export var', 'player.gd:4:1 syntax onready var', 'player.gd:5:12 syntax setget',
                'player.gd:8:2 syntax connect(', 'player.gd:9:2 syntax yield(', 'player.gd:10:10 function deg2rad()',
                'player.gd:11:20 constant Color.white', 'player.gd:12:10 class File -> FileAccess (suggested)',
                'HINT player.gd:13:2 member update()', 'depot.tscn:1:1 scene format=2',
                'depot.tscn:5:', 'class KinematicBody2D', 'depot.tscn:9:1 member rect_min_size',
                'project.godot:1:1 setting config_version=4', 'glow.shader:1:1 shader .shader file',
                'glow.shader:2:', 'hint_color -> source_color', 'glow.shader:4:', 'SCREEN_TEXTURE -> uniform']
        missing = [w for w in want if w not in out]
        ok = code == 2 and not missing and 'Sprite' not in out.replace('Sprite2D', '')
        print(f'{"ok  " if ok else "FAIL"} Godot 3 fixture: exit {code}, {out.strip().splitlines()[-1]}')
        if not ok:
            fails.append('gd3 fixture')
            print('     missing: ' + ' | '.join(missing) + '\n     ' + out.replace('\n', '\n     '))
        code, out = run(['scan', str(new), '--hints'])
        ok = code == 0 and 'HIT' not in out and 'HINT' not in out
        print(f'{"ok  " if ok else "FAIL"} Godot 4 lookalikes: exit {code}, {out.strip().splitlines()[-1]}')
        if not ok:
            fails.append('gd4 lookalikes')
            print('     ' + out.replace('\n', '\n     '))
        code, out = run(['scan', str(old / 'player.gd')])
        ok = code == 2 and 'HINT' not in out.split(f'{TOOL}:')[0] and '1 hints' in out
        print(f'{"ok  " if ok else "FAIL"} hints hidden without --hints: exit {code}')
        if not ok:
            fails.append('hints hidden')
        code, out = run(['scan', str(root / 'nowhere')])
        print(f'{"ok  " if code == 3 else "FAIL"} missing path: exit {code}')
        if code != 3:
            fails.append('missing path')
        code, out = run(['--no-such-flag'])
        print(f'{"ok  " if code == 1 else "FAIL"} usage error: exit {code}')
        if code != 1:
            fails.append('usage error')
        seen = set()
        for r in ROWS:
            key = (r['kind'], r['old'])
            if key in seen or r['old'] == r['new'] or not r['example']:
                fails.append(f'table row {r["old"]}')
                print(f'FAIL table row {r["old"]}: duplicate, unchanged, or no example')
            seen.add(key)
        print(f'ok   table: {len(ROWS)} rows, {sum(r["tier"] == "hit" for r in ROWS)} hits, '
              f'{sum(r["conv"] for r in ROWS)} rewritten by the converter')
    finally:
        shutil.rmtree(root, ignore_errors=True)
    return fails


LOADER = '''extends SceneTree

class Tap extends Logger:
\tvar n: int = 0
\tfunc _log_error(_function: String, _file: String, _line: int, _code: String, _rationale: String,
\t\t\t_editor_notify: bool, _error_type: int, _script_backtraces: Array[ScriptBacktrace]) -> void:
\t\tn += 1

func _initialize() -> void:
\tvar tap: Tap = Tap.new()
\tOS.add_logger(tap)
\tfor path: String in FileAccess.get_file_as_string("res://list.txt").split("\\n", false):
\t\ttap.n = 0
\t\tvar res: Resource = ResourceLoader.load(path)
\t\tif res is Shader:
\t\t\tvar _u: Array = (res as Shader).get_shader_uniform_list()
\t\tprint("LOADED ", path, " errors=", tap.n)
\tOS.remove_logger(tap)
\tprint("LOADER_DONE")
\tquit(0)
'''

NEW_SYNTAX = {
    'export var': 'extends Node\n@export var speed: float = 200.0\n',
    'onready var': 'extends Node\n@onready var label: Node = get_node("Label")\n',
    'tool': '@tool\nextends Node\n',
    'yield(obj, "signal")': 'extends Node\nfunc f() -> void:\n\tawait get_tree().process_frame\n',
    'setget': 'extends Node\nvar hp: int = 10:\n\tset(value):\n\t\thp = value\n',
    'remote/master/puppet func': 'extends Node\n@rpc("any_peer") func ping() -> void:\n\tpass\n',
    'connect("signal", target, "method")': 'extends Node\nfunc f() -> void:\n\tready.connect(g)\nfunc g() -> void:\n\tpass\n',
    '.method() (call the parent)': ('extends Node\nclass Courier:\n\tfunc deliver() -> void:\n\t\tpass\n'
                                    'class NightCourier extends Courier:\n\tfunc deliver() -> void:\n\t\tsuper.deliver()\n'),
}

NEW_SHADER = {
    'NORMALMAP': 'shader_type spatial;\nvoid fragment() {\n\tvec3 n = NORMAL_MAP;\n}\n',
    'SCREEN_TEXTURE': 'shader_type canvas_item;\nuniform sampler2D screen_texture : hint_screen_texture;\n'
                      'void fragment() {\n\tCOLOR = texture(screen_texture, SCREEN_UV);\n}\n',
    'DEPTH_TEXTURE': 'shader_type spatial;\nuniform sampler2D depth_texture : hint_depth_texture;\n'
                     'void fragment() {\n\tfloat d = texture(depth_texture, SCREEN_UV).r;\n}\n',
    'hint_color': 'shader_type canvas_item;\nuniform vec4 tint : source_color;\nvoid fragment() {\n\tCOLOR = tint;\n}\n',
    'WORLD_MATRIX': 'shader_type spatial;\nvoid vertex() {\n\tVERTEX = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;\n}\n',
    'CAMERA_MATRIX': 'shader_type spatial;\nvoid fragment() {\n\tvec3 c = INV_VIEW_MATRIX[3].xyz;\n}\n',
}


def selftest_engine(godot):
    fails = []
    tmp = pathlib.Path(tempfile.mkdtemp(prefix='version-scan-engine-'))
    try:
        # 1. the table against the class reference of this binary
        err = dump_reference(godot, tmp / 'classref')
        if err:
            print(f'selftest: {err}')
            return None
        ref = Reference(tmp / 'classref')
        problems = table_problems(ref)
        for p in problems:
            print(f'FAIL reference: {p}')
        print(f'{"ok  " if not problems else "FAIL"} reference: {len(ROWS)} rows against {len(ref.classes)} classes')
        fails += problems

        # 2. the converter: each row's example in its own file, converted in place in a temp project
        proj = tmp / 'gd3'
        proj.mkdir()
        (proj / 'project.godot').write_text('config_version=4\n\n[application]\n\nconfig/name="VersionScanEngine"\n')
        files = {}
        for i, r in enumerate(ROWS):
            if r['ext'] == 'godot':
                continue
            name = f'r{i:03d}.{r["ext"]}'
            body = r['example'] if r['ext'] != 'gd' else 'extends Node\n\n' + r['example'] + '\n'
            (proj / name).write_text(body + '\n')
            files[i] = name
        settings = [r for r in ROWS if r['ext'] == 'godot']
        sp = tmp / 'gd3-settings'
        sp.mkdir()
        (sp / 'project.godot').write_text('config_version=4\n\n[application]\n\nconfig/name="VersionScanEngine"\n\n'
                                          '[display]\n\nwindow/size/width=640\nwindow/size/height=360\n')
        for p in (proj, sp):
            r = subprocess.run([godot, '--headless', '-l', 'en', '--path', str(p), '--convert-3to4'],
                               cwd=p, capture_output=True, text=True, timeout=300)
            if 'Conversion ended' not in r.stdout:
                print(f'selftest: --convert-3to4 printed no "Conversion ended" in {p.name} (exit {r.returncode})')
                return None
        wrong = []
        for i, name in files.items():
            r = ROWS[i]
            path = proj / name
            if r['ext'] == 'shader':
                moved = proj / (path.stem + '.gdshader')
                if r['old'] == '.shader file':
                    if (moved.exists() and not path.exists()) != r['conv']:
                        wrong.append(f'{r["old"]}: the converter {"did not rename" if r["conv"] else "renamed"} the file')
                    continue
                path = moved if moved.exists() else path
            after = path.read_text(errors='replace')
            code = '\n'.join(blank_gd(after.splitlines())) if r['ext'] == 'gd' else after
            still = bool(r['re'].search(code)) if r['kind'] not in ('scene',) else bool(r['re'].search(after))
            rewritten = (not still) and (r['want'] in after)
            if r['conv'] and not rewritten:
                wrong.append(f'{r["old"]}: expected the converter to write {r["want"]!r}; it wrote: '
                             + ' / '.join(after.strip().splitlines()[-2:]))
            if not r['conv'] and not still:
                wrong.append(f'{r["old"]}: expected the converter to leave it; it wrote: '
                             + ' / '.join(after.strip().splitlines()[-2:]))
        converted = (sp / 'project.godot').read_text()
        for r in settings:
            if r['conv'] and (r['re'].search('\n'.join(converted.splitlines())) or r['want'] not in converted):
                wrong.append(f'{r["old"]}: not rewritten in project.godot')
        for w in wrong:
            print(f'FAIL converter: {w}')
        print(f'{"ok  " if not wrong else "FAIL"} converter: {len(files) + len(settings)} rows checked against '
              f'--convert-3to4 ({sum(r["conv"] for r in ROWS)} rewritten, {sum(not r["conv"] for r in ROWS)} left)')
        fails += wrong

        # 3. old syntax and shaders fail to load or compile; their replacements are clean
        gd4 = tmp / 'gd4'
        gd4.mkdir()
        (gd4 / 'project.godot').write_text('config_version=5\n\n[application]\n\nconfig/name="VersionScanEngine"\n')
        (gd4 / 'loader.gd').write_text(LOADER)
        cases = []
        for i, r in enumerate(ROWS):
            if r['kind'] == 'syntax':
                (gd4 / f'old{i:03d}.gd').write_text('extends Node\n\n' + r['example'] + '\n'
                                                     if r['old'] != 'tool' else 'tool\nextends Node\n')
                (gd4 / f'new{i:03d}.gd').write_text(NEW_SYNTAX[r['old']])
                cases.append((r, f'old{i:03d}.gd', f'new{i:03d}.gd'))
            elif r['kind'] == 'shader' and r['old'] in NEW_SHADER:
                (gd4 / f'old{i:03d}.gdshader').write_text(r['example'] + '\n')
                (gd4 / f'new{i:03d}.gdshader').write_text(NEW_SHADER[r['old']])
                cases.append((r, f'old{i:03d}.gdshader', f'new{i:03d}.gdshader'))
        (gd4 / 'list.txt').write_text('\n'.join(f'res://{f}' for _, o, n in cases for f in (o, n)) + '\n')
        r = subprocess.run([godot, '--headless', '-l', 'en', '--path', str(gd4), '--quit-after', '60',
                            '-s', 'res://loader.gd'], cwd=gd4, capture_output=True, text=True, timeout=300)
        if 'LOADER_DONE' not in r.stdout:
            print(f'selftest: the loader printed no LOADER_DONE (exit {r.returncode})')
            return None
        errors = dict(re.findall(r'^LOADED res://(\S+) errors=(\d+)', r.stdout, re.M))
        bad = []
        for row_, o, n in cases:
            if int(errors.get(o, 0)) == 0:
                bad.append(f'{row_["old"]}: the old form loaded without an error')
            if int(errors.get(n, 1)) != 0:
                bad.append(f'{row_["old"]}: the new form {row_["new"]} did not load cleanly')
        for b in bad:
            print(f'FAIL compile: {b}')
        print(f'{"ok  " if not bad else "FAIL"} compile: {len(cases)} syntax and shader rows, old fails and new loads')
        fails += bad
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return fails


def selftest(argv):
    fails = selftest_scan()
    if '--engine' in argv:
        godot = resolve_godot(next((argv[i + 1] for i, x in enumerate(argv[:-1]) if x == '--godot'), None))
        if not godot:
            print('selftest: --engine needs GODOT_BIN or --godot PATH')
            return 3
        more = selftest_engine(godot)
        if more is None:
            return 3
        fails += more
    print(f'selftest: {"FAIL " + str(len(fails)) + " problems" if fails else "all cases passed"}')
    return 1 if fails else 0


class UsageParser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        self.exit(1, f'{self.prog}: error: {message}\n')


def main(argv):
    if argv and argv[0] in ('selftest', '--selftest'):
        return selftest(argv[1:])
    ap = UsageParser(prog='version_scan.py', description=__doc__.split('\n')[0])
    sub = ap.add_subparsers(dest='cmd', parser_class=UsageParser)
    s = sub.add_parser('scan', help='find Godot 3 names and syntax')
    s.add_argument('paths', nargs='+', help='files or folders')
    s.add_argument('--hints', action='store_true', help='also print HINT lines')
    p = sub.add_parser('api', help='look names up in the class reference of a binary')
    p.add_argument('names', nargs='*', help='Class, Class.member, a global function or constant, @annotation')
    p.add_argument('--table', action='store_true', help='check every name in the rename table')
    p.add_argument('--godot', metavar='PATH', help='the Godot executable (default $GODOT_BIN)')
    t = sub.add_parser('table', help='print the rename table as Markdown')
    t.add_argument('--left', action='store_true', help='only rows the converter leaves as they were')
    t.add_argument('--kind', choices=sorted({r['kind'] for r in ROWS}), help='only one kind of row')
    a = ap.parse_args(argv)
    if a.cmd == 'table':
        return cmd_table(a)
    if a.cmd == 'scan':
        return cmd_scan(a)
    if a.cmd == 'api':
        return cmd_api(a)
    ap.print_usage(sys.stderr)
    return 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
