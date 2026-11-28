#!/usr/bin/env python3
"""canvas_check.py — the parts of a 2D look that can be checked without a screen: canvas_item
shaders compiled by Godot headless, the shader parameter names game code and scenes set on them,
and a project's pixel-art settings in project.godot.

  python3 scripts/canvas_check.py shaders resources/outline.gdshader resources/hit_flash.gdshader
  python3 scripts/canvas_check.py shaders game/fx/hit_flash.gdshader --uses game/actors --uses game/fx
  python3 scripts/canvas_check.py pixel-art game
  python3 scripts/canvas_check.py pixel-art game --stretch canvas_items --skip texture-filter
  python3 scripts/canvas_check.py --selftest

shaders: each .gdshader is copied with every .gdshaderinc under --root (default: the nearest
folder above the first shader holding a project.godot, else the shader's own folder and only
the includes directly in it) into a new temp project, at the same relative paths, so res:// and
relative includes resolve. Godot loads
each one headless; a Logger collects what the load printed. FAIL SHADER_ERROR is a shader
language error (with its line), FAIL ENGINE_ERROR any other error printed while it loaded,
FAIL NOT_CANVAS a shader whose shader_type is not canvas_item. --uses FILE|DIR (repeats) scans
.gd, .tscn and .tres files for the parameter names they set: set_shader_parameter(),
get_shader_parameter() and "shader_parameter/NAME" paths in scripts are checked against the
uniforms of every checked shader together; shader_parameter/NAME lines of a ShaderMaterial in a
scene or resource against the uniforms of the shader that material names (materials of other
shaders are skipped); set_instance_shader_parameter() and instance_shader_parameters/NAME
against the instance uniforms. A misspelt name is FAIL UNKNOWN_PARAM: Godot stores it silently.
The dummy renderer of a headless run compiles the shader language and draws nothing: pixels,
GPU pipeline compilation and per-renderer differences are not checked here.

pixel-art: reads project.godot (no Godot needed) for the settings a pixel-perfect 2D game sets:
display/window/stretch/mode viewport (or canvas_items with --stretch canvas_items),
display/window/stretch/scale_mode integer, rendering/textures/canvas_textures/
default_texture_filter 0 (Nearest), and with canvas_items both rendering/2d/snap settings on.
Each miss is a FAIL line with the line to paste; the base size, the window override and feature
overrides are NOTE lines. --skip NAME (stretch-mode, scale-mode, texture-filter, snap-transforms,
snap-vertices) leaves one check out.

Godot: --godot PATH, else $GODOT_BIN (a macOS Godot.app is taken to Contents/MacOS/Godot). Every
run has a wall-clock timeout and --quit-after; the verdict comes from the sentinel and the
collected lines, never from Godot's exit code.
Exit: 0 clean; 2 a check failed (each on a FAIL line); 3 harness or IO (no Godot, a timeout, no
sentinel, a missing or unreadable file); 1 usage, or a failed selftest. Standard library only.
"""
import argparse
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
RESOURCES = HERE.parent / 'resources'
ANSI = re.compile(r'\x1b\[[0-9;]*m')
MARKER = re.compile(r'^\s*(SCRIPT ERROR:|SHADER ERROR:|ERROR:|WARNING:)|handle_crash:|Program crashed with signal')
MODES = {0: 'spatial', 1: 'canvas_item', 2: 'particles', 3: 'sky', 4: 'fog'}
ERROR_TYPE_WARNING = 1
ERROR_TYPE_SHADER = 3
NAME = r'([A-Za-z_]\w*)'
GD_MATERIAL = [re.compile(r'\b(?:set|get)_shader_parameter\(\s*&?["\']' + NAME + r'["\']'),
               re.compile(r'["\'][^"\'\n]*?(?<!instance_)shader_parameter/' + NAME + r'["\']')]
GD_INSTANCE = [re.compile(r'\b(?:set|get)_instance_shader_parameter\(\s*&?["\']' + NAME + r'["\']'),
               re.compile(r'["\'][^"\'\n]*?instance_shader_parameters/' + NAME + r'["\']')]
INSTANCE_UNIFORM = re.compile(r'\binstance\s+uniform\s+(?:(?:lowp|mediump|highp)\s+)?\w+\s+' + NAME)
SECTION = re.compile(r'^\[(\w+)([^\]]*)\]\s*$')
ATTR = re.compile(r'(\w+)="([^"]*)"')

# (name, section, key, default, wanted, fail code)
PIXEL_CHECKS = [
    ('stretch-mode', 'display', 'window/stretch/mode', 'disabled', None, 'STRETCH_MODE'),
    ('scale-mode', 'display', 'window/stretch/scale_mode', 'fractional', 'integer', 'SCALE_MODE'),
    ('texture-filter', 'rendering', 'textures/canvas_textures/default_texture_filter', '1', '0', 'TEXTURE_FILTER'),
    ('snap-transforms', 'rendering', '2d/snap/snap_2d_transforms_to_pixel', 'false', 'true', 'SNAP_TRANSFORMS'),
    ('snap-vertices', 'rendering', '2d/snap/snap_2d_vertices_to_pixel', 'false', 'true', 'SNAP_VERTICES'),
]
PIXEL_INFO = {
    'viewport_width': ('display', 'window/size/viewport_width', '1152'),
    'viewport_height': ('display', 'window/size/viewport_height', '648'),
    'window_width': ('display', 'window/size/window_width_override', '0'),
    'window_height': ('display', 'window/size/window_height_override', '0'),
    'aspect': ('display', 'window/stretch/aspect', 'keep'),
}


class Parser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        self.exit(1, f'{self.prog}: error: {message}\n')


def resolve_godot(flag):
    g = flag or os.environ.get('GODOT_BIN') or ''
    if g.rstrip('/').endswith('.app'):
        g = str(pathlib.Path(g) / 'Contents' / 'MacOS' / 'Godot')
    return g


# ---------------------------------------------------------------- shaders

RUNNER = r'''extends SceneTree
# Generated by canvas_check.py: load each shader, report its mode, uniforms and what the load printed.


class Tap extends Logger:
	var lines: Array = []
	var mutex: Mutex = Mutex.new()

	func _log_error(_function: String, file: String, line: int, code: String, rationale: String,
			_editor_notify: bool, error_type: int, _backtraces: Array[ScriptBacktrace]) -> void:
		mutex.lock()
		lines.append({"type": error_type, "line": line, "file": file,
				"text": rationale if not rationale.is_empty() else code})
		mutex.unlock()

	func take() -> Array:
		mutex.lock()
		var out: Array = lines.duplicate()
		lines.clear()
		mutex.unlock()
		return out


var tap: Tap = Tap.new()


func _initialize() -> void:
	OS.add_logger(tap)
	var paths: Array = JSON.parse_string(FileAccess.get_file_as_string(OS.get_cmdline_user_args()[0]))
	for path: String in paths:
		var stray: Array = tap.take()
		if not stray.is_empty():
			print("CANVAS_STRAY " + JSON.stringify(stray))
		var shader: Shader = load(path) as Shader
		var result: Dictionary = {"path": path, "loaded": shader != null, "mode": -1, "uniforms": []}
		if shader != null:
			result.mode = shader.get_mode()
			for uniform: Dictionary in shader.get_shader_uniform_list():
				result.uniforms.append(uniform.name)
		result.errors = tap.take()
		print("CANVAS_SHADER " + JSON.stringify(result))
	print("CANVAS_CHECK_DONE")
	quit(0)
'''


def shown(path):
    """path relative to the working folder when it is under it, else absolute."""
    try:
        return path.resolve().relative_to(pathlib.Path.cwd().resolve()).as_posix()
    except ValueError:
        return str(path)


def project_root(path):
    for p in [path.parent, *path.parent.parents]:
        if (p / 'project.godot').is_file():
            return p
    return None


def run_godot(godot, proj, script, args, timeout, fixed_fps=False):
    """(output, None) or (None, why): a headless run of script in proj, ANSI stripped."""
    cmd = [godot, '--headless', '-l', 'en', '--path', str(proj), '--quit-after', '3000', '-s', script]
    if fixed_fps:
        cmd[-2:-2] = ['--fixed-fps', '60']
    if args:
        cmd += ['--'] + args
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return None, f'Godot timed out after {timeout}s'
    except OSError as e:
        return None, f'Godot did not run: {e}'
    return ANSI.sub('', (r.stdout + r.stderr).decode('utf-8', 'replace')), None


def load_shaders(godot, root, shaders, timeout, deep=True):
    """{res path: result} from one headless run, or raises Harness. deep: copy every .gdshaderinc
    under root, else only those directly in it."""
    tmp = pathlib.Path(tempfile.mkdtemp(prefix='canvas-check-'))
    try:
        (tmp / 'project.godot').write_text('config_version=5\n\n[application]\n\nconfig/name="CanvasCheck"\n',
                                           encoding='utf-8')
        for inc in (root.rglob if deep else root.glob)('*.gdshaderinc'):
            rel = inc.relative_to(root)
            if any(part.startswith('.') for part in rel.parts):
                continue
            (tmp / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(inc, tmp / rel)
        res = []
        for s in shaders:
            rel = s.relative_to(root)
            (tmp / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(s, tmp / rel)
            res.append('res://' + rel.as_posix())
        (tmp / '_canvas_check').mkdir(exist_ok=True)
        (tmp / '_canvas_check' / 'run.gd').write_text(RUNNER, encoding='utf-8')
        (tmp / '_canvas_check' / 'paths.json').write_text(json.dumps(res), encoding='utf-8')
        out, why = run_godot(godot, tmp, 'res://_canvas_check/run.gd', [str(tmp / '_canvas_check' / 'paths.json')], timeout)
        if out is None:
            raise Harness(why)
        if not re.search(r'^CANVAS_CHECK_DONE$', out, re.M):
            raise Harness('no CANVAS_CHECK_DONE sentinel: ' + ' / '.join(out.strip().splitlines()[-4:]))
        results, stray = {}, []
        for line in out.splitlines():
            if line.startswith('CANVAS_SHADER '):
                r = json.loads(line[len('CANVAS_SHADER '):])
                results[r['path']] = r
            elif line.startswith('CANVAS_STRAY '):
                stray += json.loads(line[len('CANVAS_STRAY '):])
        if any(m for m in out.splitlines() if 'handle_crash:' in m or 'Program crashed' in m):
            raise Harness('Godot crashed')
        return results, stray
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


class Harness(Exception):
    pass


def scan_uses(paths, root):
    """[(file, line, kind, name, shader res path or None)] for every parameter name the files set.
    kind is 'material' or 'instance'; the res path names the shader of a scene's ShaderMaterial."""
    found = []
    files = []
    for p in paths:
        if p.is_dir():
            files += [f for f in sorted(p.rglob('*')) if f.suffix in ('.gd', '.tscn', '.tres')
                      and not any(part.startswith('.') for part in f.relative_to(p).parts)]
        else:
            files.append(p)
    for f in files:
        try:
            text = f.read_text(encoding='utf-8')
        except (OSError, UnicodeDecodeError) as e:
            raise OSError(f'cannot read {f}: {e}')
        if f.suffix == '.gd':
            for n, line in enumerate(text.splitlines(), 1):
                if line.lstrip().startswith('#'):
                    continue
                for pat in GD_MATERIAL:
                    found += [(f, n, 'material', m.group(1), None) for m in pat.finditer(line)]
                for pat in GD_INSTANCE:
                    found += [(f, n, 'instance', m.group(1), None) for m in pat.finditer(line)]
            continue
        shaders, section, shader_of = {}, None, None
        pending = []
        for n, line in enumerate(text.splitlines(), 1):
            m = SECTION.match(line)
            if m:
                found += [(f, ln, 'material', name, shader_of) for ln, name in pending if shader_of]
                pending, shader_of = [], None
                attrs = dict(ATTR.findall(m.group(2)))
                section = m.group(1)
                if section == 'ext_resource' and attrs.get('type') == 'Shader':
                    shaders[attrs.get('id')] = attrs.get('path')
                continue
            m = re.match(r'^shader\s*=\s*ExtResource\(\s*"([^"]+)"\s*\)', line)
            if m:
                shader_of = shaders.get(m.group(1))
                continue
            m = re.match(r'^shader_parameter/' + NAME + r'\s*=', line)
            if m:
                pending.append((n, m.group(1)))
                continue
            m = re.match(r'^instance_shader_parameters/' + NAME + r'\s*=', line)
            if m:
                found.append((f, n, 'instance', m.group(1), None))
        found += [(f, ln, 'material', name, shader_of) for ln, name in pending if shader_of]
    return found


def cmd_shaders(a):
    shaders = [pathlib.Path(s) for s in a.files]
    bad = [s for s in shaders if s.suffix != '.gdshader']
    if bad:
        print(f'canvas_check: error: {bad[0]} is not a .gdshader (pass the shader that includes a .gdshaderinc)',
              file=sys.stderr)
        return 1
    missing = [s for s in shaders + [pathlib.Path(u) for u in a.uses] if not s.exists()]
    if missing:
        print(f'canvas_check: UNVERIFIED {missing[0]} does not exist')
        return 3
    shaders = [s.resolve() for s in shaders]
    found = pathlib.Path(a.root).resolve() if a.root else project_root(shaders[0])
    root = found or shaders[0].parent
    outside = [s for s in shaders if root not in s.parents]
    if outside:
        print(f'canvas_check: error: {outside[0]} is not under --root {root}', file=sys.stderr)
        return 1
    godot = resolve_godot(a.godot)
    if not godot:
        print('canvas_check: UNVERIFIED no Godot binary: pass --godot PATH or set GODOT_BIN')
        return 3
    try:
        results, stray = load_shaders(godot, root, shaders, a.timeout, deep=found is not None)
        uses = scan_uses([pathlib.Path(u).resolve() for u in a.uses], root)
    except Harness as e:
        print(f'canvas_check: UNVERIFIED {e}')
        return 3
    except OSError as e:
        print(f'canvas_check: UNVERIFIED {e}')
        return 3
    fails = 0
    by_res, all_material, all_instance = {}, set(), set()
    for s in shaders:
        res = 'res://' + s.relative_to(root).as_posix()
        name = shown(s)
        r = results.get(res)
        if r is None:
            print(f'FAIL NOT_LOADED {name}: Godot reported nothing for it')
            fails += 1
            continue
        instance = INSTANCE_UNIFORM.findall(s.read_text(encoding='utf-8', errors='replace'))
        by_res[res] = (set(r['uniforms']), set(instance))
        all_material |= set(r['uniforms'])
        all_instance |= set(instance)
        problems = 0
        for e in r['errors']:
            if e['type'] == ERROR_TYPE_SHADER:
                print(f'FAIL SHADER_ERROR {name}:{e["line"]} {e["text"]}')
                problems += 1
            elif e['type'] == ERROR_TYPE_WARNING:
                print(f'NOTE WARNING {name}: {e["text"]}')
            else:
                print(f'FAIL ENGINE_ERROR {name}: {e["text"]} ({e["file"]}:{e["line"]})')
                problems += 1
        if not r['loaded']:
            print(f'FAIL NOT_LOADED {name}: load() returned null')
            problems += 1
        elif r['mode'] != 1:
            print(f'FAIL NOT_CANVAS {name} is a {MODES.get(r["mode"], r["mode"])} shader; a CanvasItem needs '
                  f'shader_type canvas_item')
            problems += 1
        if problems == 0:
            names = ', '.join(r['uniforms']) or 'none'
            extra = f'; instance uniforms {", ".join(instance)}' if instance else ''
            print(f'OK   {name} canvas_item; uniforms {names}{extra}')
        fails += problems
    for e in stray:
        print(f'FAIL ENGINE_ERROR between loads: {e["text"]}')
        fails += 1
    checked = 0
    for f, line, kind, name, shader_res in uses:
        if shader_res is not None and shader_res not in by_res:
            continue
        checked += 1
        if kind == 'instance':
            known = by_res[shader_res][1] if shader_res else all_instance
        else:
            known = by_res[shader_res][0] if shader_res else all_material
        if name not in known:
            whose = shader_res or 'any checked shader'
            listing = ', '.join(sorted(known)) or 'none'
            print(f'FAIL UNKNOWN_PARAM {shown(f)}:{line} "{name}": no {kind} uniform of that name in '
                  f'{whose} ({listing})')
            fails += 1
    verdict = 'FAIL' if fails else 'PASS'
    print(f'canvas_check: {verdict} {len(shaders)} shaders, {fails} failed checks; {checked} parameter names checked')
    return 2 if fails else 0


# ---------------------------------------------------------------- pixel-art

def read_project(path):
    """{(section, key): (value, line)} and [(section, key, tag, value, line)] feature overrides."""
    values, overrides, section = {}, [], ''
    for n, line in enumerate(path.read_text(encoding='utf-8').splitlines(), 1):
        s = line.strip()
        m = re.match(r'^\[([^\]]+)\]$', s)
        if m:
            section = m.group(1)
            continue
        m = re.match(r'^([A-Za-z0-9_/]+)(?:\.([A-Za-z0-9_.]+))?\s*=\s*(.*)$', s)
        if not m:
            continue
        key, tag, value = m.group(1), m.group(2), m.group(3).strip()
        if len(value) >= 2 and value[0] == value[-1] == '"':
            value = value[1:-1]
        if tag:
            overrides.append((section, key, tag, value, n))
        else:
            values[(section, key)] = (value, n)
    return values, overrides


def cmd_pixel_art(a):
    target = pathlib.Path(a.project)
    path = target / 'project.godot' if target.is_dir() else target
    try:
        values, overrides = read_project(path)
    except (OSError, UnicodeDecodeError) as e:
        print(f'canvas_check: UNVERIFIED cannot read {path}: {e}')
        return 3

    def get(section, key, default):
        return values.get((section, key), (default, None))[0]
    fails = 0
    for name, section, key, default, wanted, code in PIXEL_CHECKS:
        if name in a.skip:
            print(f'SKIP {name}')
            continue
        if name == 'stretch-mode':
            wanted = a.stretch
        value = get(section, key, default)
        label = f'{section}/{key}'
        is_default = (section, key) not in values
        paste = f'[{section}] {key}={json.dumps(wanted) if not wanted.isdigit() and wanted not in ("true", "false") else wanted}'
        if name.startswith('snap-') and a.stretch == 'viewport':
            if value != wanted:
                print(f'NOTE {code} {label} is {value}: optional with viewport stretch; try {paste} in a windowed run')
            else:
                print(f'OK   {label} = {value}')
            continue
        if value == wanted:
            print(f'OK   {label} = {value}')
        else:
            print(f'FAIL {code} {label} is {value}{" (the default)" if is_default else ""}: want {wanted}  -> {paste}')
            fails += 1
    info = {k: get(*v) for k, v in PIXEL_INFO.items()}
    try:
        vw, vh, ww, wh = (int(info[k]) for k in ('viewport_width', 'viewport_height', 'window_width', 'window_height'))
    except ValueError:
        vw = vh = ww = wh = 0
    note = ' (the default: set it to the art\'s resolution)' if (vw, vh) == (1152, 648) else ''
    print(f'NOTE BASE_SIZE the game draws at {vw}x{vh}{note}; display/window/stretch/aspect is {info["aspect"]}')
    if ww and wh and vw and vh and not (ww % vw == 0 and wh % vh == 0 and ww // vw == wh // vh):
        print(f'NOTE WINDOW_SIZE the window opens at {ww}x{wh}, not a whole multiple of {vw}x{vh}')
    watched = {(s, k) for _, s, k, _, _, _ in PIXEL_CHECKS}
    for section, key, tag, value, line in overrides:
        if (section, key) in watched:
            print(f'NOTE OVERRIDE {path.name}:{line} {section}/{key}.{tag} = {value} applies on the {tag} feature tag; '
                  f'not judged')
    print(f'canvas_check: {"FAIL" if fails else "PASS"} pixel-art {fails} failed checks ({path})')
    return 2 if fails else 0


# ---------------------------------------------------------------- selftest

FACTS = r'''extends SceneTree
# Generated by canvas_check.py --selftest: the engine facts the skill's reference states.

const PIXEL_DEFAULTS: Dictionary = __DEFAULTS__

var failures: PackedStringArray = []
var tap: Tap = Tap.new()
var errors: Array = tap.lines


class Tap extends Logger:
	var lines: Array = []

	func _log_error(_function: String, _file: String, _line: int, code: String, rationale: String,
			_editor_notify: bool, error_type: int, _backtraces: Array[ScriptBacktrace]) -> void:
		lines.append([error_type, rationale if not rationale.is_empty() else code])


func check(ok: bool, what: String) -> void:
	print("CHECK %s %s" % ["ok" if ok else "BAD", what])
	if not ok:
		failures.append(what)


func _initialize() -> void:
	OS.add_logger(tap)
	# The settings pixel-art reads exist, with the defaults canvas_check.py assumes.
	for key: String in PIXEL_DEFAULTS:
		check(ProjectSettings.has_setting(key) and str(ProjectSettings.get_setting(key)).to_lower() == PIXEL_DEFAULTS[key],
				"%s exists, default %s (want %s)" % [key, ProjectSettings.get_setting(key), PIXEL_DEFAULTS[key]])
	var hints: Dictionary = {}
	for p: Dictionary in ProjectSettings.get_property_list():
		hints[p.name] = p.hint_string
	check("viewport" in hints.get("display/window/stretch/mode", "") and "canvas_items" in hints.get("display/window/stretch/mode", "")
			and "integer" in hints.get("display/window/stretch/scale_mode", ""), "the stretch enums take viewport, canvas_items, integer")
	# z_index outside the range is refused and stays where it was.
	var item: Node2D = Node2D.new()
	item.z_index = RenderingServer.CANVAS_ITEM_Z_MAX + 1
	check(item.z_index == 0 and errors.size() == 1 and "Z index" in str(errors[0][1]),
			"z_index %d refused (now %d, %d errors)" % [RenderingServer.CANVAS_ITEM_Z_MAX + 1, item.z_index, errors.size()])
	errors.clear()
	item.free()
	# Light defaults the reference relies on.
	var light: PointLight2D = PointLight2D.new()
	var occluder: LightOccluder2D = LightOccluder2D.new()
	var lit: Node2D = Node2D.new()
	check(light.texture == null and not light.shadow_enabled and light.range_layer_min == 0 and light.range_layer_max == 0
			and light.range_z_min == -1024 and light.range_z_max == 1024 and light.range_item_cull_mask == 1
			and light.shadow_item_cull_mask == 1 and lit.light_mask == 1 and occluder.occluder == null
			and occluder.occluder_light_mask == 1 and ProjectSettings.get_setting("rendering/2d/shadow_atlas/size") == 2048,
			"a new PointLight2D: no texture, no shadow, layers 0..0, Z -1024..1024, masks 1; a new LightOccluder2D: no polygon, mask 1; shadow atlas 2048")
	light.free()
	occluder.free()
	lit.free()
	# A misspelt parameter is stored without a message.
	var flash: Shader = load("res://fx/hit_flash.gdshader")
	var material: ShaderMaterial = ShaderMaterial.new()
	material.shader = flash
	material.set_shader_parameter("flash_amont", 0.5)
	check(errors.is_empty() and material.get_shader_parameter("flash_amont") == 0.5, "a misspelt set_shader_parameter is silent")
	var typo_scene: Node = (load("res://typo_scene.tscn") as PackedScene).instantiate()
	var typo_material: ShaderMaterial = (typo_scene as CanvasItem).material as ShaderMaterial
	(typo_scene as CanvasItem).set_instance_shader_parameter("pulze", 0.25)
	check(errors.is_empty() and typo_material.get_shader_parameter("flash_amont") == 0.7
			and (typo_scene as CanvasItem).get_instance_shader_parameter("pulze") == 0.25,
			"a misspelt shader_parameter/ line in a scene and a misspelt instance parameter are silent")
	typo_scene.free()
	# A material saved in a scene is shared by its instances unless it is local to the scene.
	var holder: Node2D = Node2D.new()
	for local: bool in [false, true]:
		var sprite: Sprite2D = Sprite2D.new()
		var m: ShaderMaterial = ShaderMaterial.new()
		m.shader = flash
		m.resource_local_to_scene = local
		sprite.material = m
		holder.add_child(sprite)
		sprite.owner = holder
	var packed: PackedScene = PackedScene.new()
	packed.pack(holder)
	var a: Node = packed.instantiate()
	var b: Node = packed.instantiate()
	check(a.get_child(0).material == b.get_child(0).material and a.get_child(1).material != b.get_child(1).material,
			"two instances share a scene's material; resource_local_to_scene gives each its own")
	a.free()
	b.free()
	holder.free()

	# Screen positions: a CanvasLayer ignores the camera, Parallax2D scales its motion.
	var world: Node2D = Node2D.new()
	root.add_child(world)
	var camera: Camera2D = Camera2D.new()
	world.add_child(camera)
	var in_world: Node2D = Node2D.new()
	in_world.position = Vector2(100, 0)
	world.add_child(in_world)
	var hud: CanvasLayer = CanvasLayer.new()
	root.add_child(hud)
	var on_hud: Node2D = Node2D.new()
	on_hud.position = Vector2(100, 0)
	hud.add_child(on_hud)
	var far: Parallax2D = Parallax2D.new()
	far.scroll_scale = Vector2(0.5, 1.0)
	world.add_child(far)
	var on_far: Node2D = Node2D.new()
	on_far.position = Vector2(100, 0)
	far.add_child(on_far)
	for i in 5:
		await process_frame
	camera.make_current()
	var before: Array = [in_world.get_global_transform_with_canvas().origin, on_hud.get_global_transform_with_canvas().origin,
			on_far.get_global_transform_with_canvas().origin]
	camera.position = Vector2(200, 0)
	for i in 5:
		await process_frame
	var moved: Array = [in_world.get_global_transform_with_canvas().origin.x - before[0].x,
			on_hud.get_global_transform_with_canvas().origin.x - before[1].x,
			on_far.get_global_transform_with_canvas().origin.x - before[2].x]
	check(absf(moved[0] + 200.0) < 0.5 and absf(moved[1]) < 0.01 and absf(moved[2] + 100.0) < 0.5,
			"camera +200 px: the world moved %.1f, the CanvasLayer %.1f, Parallax2D at scroll_scale 0.5 %.1f on screen" % moved)
	var top_left: Vector2 = camera.get_screen_center_position() - root.get_visible_rect().size / 2.0
	check(far.screen_offset.distance_to(top_left) < 0.01 and absf(far.position.x - 0.5 * top_left.x) < 0.01
			and absf(far.position.y) < 0.01, "Parallax2D sits at (1 - scroll_scale) x the screen's top-left %s: %s" % [top_left, far.position])
	var on_sprite: Sprite2D = Sprite2D.new()
	var spatial_material: ShaderMaterial = ShaderMaterial.new()
	spatial_material.shader = load("res://fx/spatial.gdshader")
	on_sprite.material = spatial_material
	world.add_child(on_sprite)
	await process_frame
	check(errors.is_empty() and spatial_material.shader.get_mode() == Shader.MODE_SPATIAL,
			"a spatial shader on a Sprite2D's material prints nothing (%s)" % [errors])
	# A tween drives a shader parameter through its property path, once the parameter has been set.
	var sprite2: Sprite2D = Sprite2D.new()
	var m2: ShaderMaterial = ShaderMaterial.new()
	m2.shader = flash
	sprite2.material = m2
	world.add_child(sprite2)
	var early: Tween = sprite2.create_tween()
	var refused: PropertyTweener = early.tween_property(m2, "shader_parameter/flash_amount", 0.0, 0.1)
	early.kill()
	check(refused == null and errors.size() == 1 and "does not exist" in str(errors[0][1]),
			"a tween on a parameter never set on the material is refused (%s)" % [errors])
	errors.clear()
	m2.set_shader_parameter("flash_amount", 0.0)
	var tween: Tween = sprite2.create_tween()
	tween.tween_property(m2, "shader_parameter/flash_amount", 0.0, 0.1).from(1.0)
	await process_frame
	await process_frame
	var mid: float = m2.get_shader_parameter("flash_amount")
	await tween.finished
	check(mid > 0.0 and mid < 1.0 and m2.get_shader_parameter("flash_amount") == 0.0,
			"a tween on shader_parameter/flash_amount went 1 -> %.2f -> %s" % [mid, m2.get_shader_parameter("flash_amount")])
	check(errors.is_empty(), "no other engine message (%s)" % [errors])
	print("CANVAS_FACTS_DONE bad=%d" % failures.size())
	quit(0)
'''

BAD_TYPO = 'shader_type canvas_item;\nuniform float amount = 0.0;\nvoid fragment() {\n\tCOLOR = vec4(amont, 0.0, 0.0, 1.0);\n}\n'
BAD_SPATIAL = 'shader_type spatial;\nvoid fragment() {\n\tALBEDO = vec3(1.0);\n}\n'
BAD_RENDER_MODE = 'shader_type canvas_item;\nrender_mode unshaded, no_such_mode;\nvoid fragment() {\n\tCOLOR = vec4(1.0);\n}\n'
TYPO_SCENE = '''[gd_scene format=3]

[ext_resource type="Shader" path="res://fx/hit_flash.gdshader" id="1_flash"]

[sub_resource type="ShaderMaterial" id="ShaderMaterial_a"]
shader = ExtResource("1_flash")
shader_parameter/flash_amount = 0.0
shader_parameter/flash_amont = 0.7

[node name="Courier" type="Sprite2D"]
material = SubResource("ShaderMaterial_a")
'''
BAD_HINT = 'shader_type canvas_item;\nuniform vec4 tint : source_colour = vec4(1.0);\nvoid fragment() {\n\tCOLOR *= tint;\n}\n'
BAD_SAMPLER_ARG = ('shader_type canvas_item;\nfloat alpha_at(sampler2D tex, vec2 uv) {\n\treturn texture(tex, uv).a;\n}\n'
                   'void fragment() {\n\tCOLOR.a = alpha_at(TEXTURE, UV);\n}\n')
INCLUDE = 'vec3 courier_tint(vec3 c, vec3 t, float a) {\n\treturn mix(c, t, a);\n}\n'
WITH_INCLUDE = ('shader_type canvas_item;\n#include "../lib/tint.gdshaderinc"\nuniform float glow = 0.5;\n'
                'instance uniform float pulse : hint_range(0.0, 1.0) = 0.0;\n'
                'void fragment() {\n\tCOLOR.rgb = courier_tint(COLOR.rgb, vec3(1.0), glow + pulse);\n}\n')
MISSING_INCLUDE = 'shader_type canvas_item;\n#include "res://lib/missing.gdshaderinc"\nvoid fragment() {\n\tCOLOR.rgb = vec3(1.0);\n}\n'
USES_GD = '''extends Sprite2D

func hit() -> void:
	material.set_shader_parameter("flash_amount", 1.0)
	material.set_shader_parameter("flash_amont", 1.0)
	create_tween().tween_property(material, "shader_parameter/flash_amount", 0.0, 0.12)
	create_tween().tween_property(self, "material:shader_parameter/flash_colour", Color.RED, 0.12)
	set_instance_shader_parameter("pulse", 0.5)
	set_instance_shader_parameter("puls", 0.5)
	# material.set_shader_parameter("commented_out", 1.0)
'''
USES_TSCN = '''[gd_scene format=3]

[ext_resource type="Shader" path="res://fx/hit_flash.gdshader" id="1_flash"]
[ext_resource type="Shader" path="res://fx/elsewhere.gdshader" id="2_other"]

[sub_resource type="ShaderMaterial" id="ShaderMaterial_a"]
shader = ExtResource("1_flash")
shader_parameter/flash_amount = 0.0
shader_parameter/flash_amont = 0.7

[sub_resource type="ShaderMaterial" id="ShaderMaterial_b"]
shader = ExtResource("2_other")
shader_parameter/not_checked = 1.0

[node name="Courier" type="Sprite2D"]
material = SubResource("ShaderMaterial_a")
instance_shader_parameters/pulse = 0.25
instance_shader_parameters/pulze = 0.25
'''
PIXEL_GOOD = '''config_version=5

[application]

config/name="Rooftop"

[display]

window/size/viewport_width=320
window/size/viewport_height=180
window/size/window_width_override=1280
window/size/window_height_override=720
window/stretch/mode="viewport"
window/stretch/scale_mode="integer"

[rendering]

textures/canvas_textures/default_texture_filter=0
'''
PIXEL_DEFAULT = 'config_version=5\n\n[application]\n\nconfig/name="Rooftop"\n'
PIXEL_CANVAS = '''config_version=5

[display]

window/size/viewport_width=320
window/size/viewport_height=180
window/size/window_width_override=1000
window/size/window_height_override=600
window/stretch/mode="canvas_items"
window/stretch/scale_mode="integer"

[rendering]

textures/canvas_textures/default_texture_filter=0
textures/canvas_textures/default_texture_filter.mobile=1
2d/snap/snap_2d_transforms_to_pixel=true
'''


def selftest(godot_flag=None):
    failures = []

    def expect(label, ok, detail=''):
        print(f'{"ok  " if ok else "BAD "} {label}{": " + detail if detail else ""}')
        if not ok:
            failures.append(label)
    me = [sys.executable, '-B', str(pathlib.Path(__file__).resolve())]

    def cli(*args):
        r = subprocess.run(me + [str(x) for x in args], capture_output=True, text=True)
        return r.returncode, r.stdout + r.stderr
    tmp = pathlib.Path(tempfile.mkdtemp(prefix='canvas-check-selftest-'))
    try:
        for argv in (['--no-such-flag'], [], ['shaders'], ['pixel-art', str(tmp), '--skip', 'bogus'],
                     ['shaders', str(HERE / 'canvas_check.py')]):
            code, _ = cli(*argv)
            expect(f'usage {" ".join(argv[-2:]) or "(none)"} exits 1', code == 1, f'exit {code}')
        code, _ = cli('shaders', tmp / 'missing.gdshader')
        expect('a missing shader is exit 3', code == 3, f'exit {code}')
        code, _ = cli('pixel-art', tmp / 'nowhere')
        expect('a missing project is exit 3', code == 3, f'exit {code}')

        projects = {}
        for name, text in (('good', PIXEL_GOOD), ('default', PIXEL_DEFAULT), ('canvas', PIXEL_CANVAS)):
            (tmp / name).mkdir()
            (tmp / name / 'project.godot').write_text(text, encoding='utf-8')
            projects[name] = tmp / name
        code, text = cli('pixel-art', projects['good'])
        expect('a pixel-perfect project passes', code == 0 and 'NOTE BASE_SIZE the game draws at 320x180;' in text
               and 'WINDOW_SIZE' not in text, f'exit {code}: {text.strip()}')
        code, text = cli('pixel-art', projects['default'])
        expect('a default project fails stretch, scale and filter', code == 2 and all(
            f'FAIL {c} ' in text for c in ('STRETCH_MODE', 'SCALE_MODE', 'TEXTURE_FILTER'))
            and 'FAIL SNAP' not in text and '(the default: set it' in text, f'exit {code}: {text.strip()}')
        code, text = cli('pixel-art', projects['canvas'])
        expect('canvas_items read as viewport fails the stretch mode', code == 2 and 'FAIL STRETCH_MODE' in text,
               f'exit {code}')
        code, text = cli('pixel-art', projects['canvas'], '--stretch', 'canvas_items')
        expect('canvas_items needs both snap settings', code == 2 and 'FAIL SNAP_VERTICES' in text
               and 'FAIL SNAP_TRANSFORMS' not in text and 'NOTE WINDOW_SIZE' in text and 'NOTE OVERRIDE' in text,
               f'exit {code}: {text.strip()}')
        code, text = cli('pixel-art', projects['canvas'], '--stretch', 'canvas_items', '--skip', 'snap-vertices')
        expect('--skip leaves a check out', code == 0 and 'SKIP snap-vertices' in text, f'exit {code}: {text.strip()}')

        godot = resolve_godot(godot_flag)
        if not godot:
            print('selftest: UNVERIFIED no Godot binary: set GODOT_BIN (or run through tools/run-selftests.py --godot)')
            return 3
        code, text = cli('shaders', RESOURCES / 'outline.gdshader', RESOURCES / 'hit_flash.gdshader', '--godot', godot)
        expect('the shipped shaders compile as canvas_item shaders', code == 0
               and 'uniforms outline_color, width, diagonals, alpha_threshold, strength' in text
               and 'uniforms flash_color, flash_amount' in text, f'exit {code}: {text.strip()}')

        game = tmp / 'game'
        for d in ('fx', 'lib', 'actors'):
            (game / d).mkdir(parents=True)
        (game / 'project.godot').write_text(PIXEL_GOOD, encoding='utf-8')
        shutil.copyfile(RESOURCES / 'hit_flash.gdshader', game / 'fx' / 'hit_flash.gdshader')
        for name, text in (('typo', BAD_TYPO), ('spatial', BAD_SPATIAL), ('hint', BAD_HINT), ('render_mode', BAD_RENDER_MODE),
                           ('sampler_arg', BAD_SAMPLER_ARG), ('glow', WITH_INCLUDE), ('missing_include', MISSING_INCLUDE)):
            (game / 'fx' / f'{name}.gdshader').write_text(text, encoding='utf-8')
        (game / 'lib' / 'tint.gdshaderinc').write_text(INCLUDE, encoding='utf-8')
        (game / 'actors' / 'courier.gd').write_text(USES_GD, encoding='utf-8')
        (game / 'actors' / 'courier.tscn').write_text(USES_TSCN, encoding='utf-8')

        code, text = cli('shaders', game / 'fx' / 'hit_flash.gdshader', game / 'fx' / 'glow.gdshader', '--godot', godot)
        expect('a relative include and an instance uniform resolve', code == 0
               and 'uniforms glow; instance uniforms pulse' in text, f'exit {code}: {text.strip()}')
        for name, want in (('typo', "FAIL SHADER_ERROR fx/typo.gdshader:4 Unknown identifier in expression: 'amont'."),
                           ('spatial', 'FAIL NOT_CANVAS fx/spatial.gdshader is a spatial shader'),
                           ('hint', 'FAIL SHADER_ERROR fx/hint.gdshader:2 '),
                           ('render_mode', "FAIL SHADER_ERROR fx/render_mode.gdshader:2 Invalid render mode: 'no_such_mode'."),
                           ('sampler_arg', 'FAIL ENGINE_ERROR fx/sampler_arg.gdshader: '),
                           ('missing_include', 'FAIL SHADER_ERROR fx/missing_include.gdshader:2 ')):
            r = subprocess.run(me + ['shaders', str(game / 'fx' / f'{name}.gdshader'), '--godot', godot],
                               capture_output=True, text=True, cwd=game)
            expect(f'{name} is caught', r.returncode == 2 and want in r.stdout, f'exit {r.returncode}: {r.stdout.strip()}')
        r = subprocess.run(me + ['shaders', 'fx/hit_flash.gdshader', 'fx/glow.gdshader', '--uses', 'actors', '--godot', godot],
                           capture_output=True, text=True, cwd=game)
        unknown = sorted(re.findall(r'^FAIL UNKNOWN_PARAM (\S+) "(\w+)"', r.stdout, re.M))
        want = sorted([('actors/courier.gd:5', 'flash_amont'), ('actors/courier.gd:7', 'flash_colour'),
                       ('actors/courier.gd:9', 'puls'), ('actors/courier.tscn:9', 'flash_amont'),
                       ('actors/courier.tscn:18', 'pulze')])
        expect('--uses finds exactly the misspelt names', r.returncode == 2 and unknown == want
               and '10 parameter names checked' in r.stdout, f'exit {r.returncode}: {unknown}; {r.stdout.strip()}')

        facts = tmp / 'facts'
        (facts / 'fx').mkdir(parents=True)
        (facts / 'project.godot').write_text(PIXEL_DEFAULT, encoding='utf-8')
        shutil.copyfile(RESOURCES / 'hit_flash.gdshader', facts / 'fx' / 'hit_flash.gdshader')
        (facts / 'fx' / 'spatial.gdshader').write_text(BAD_SPATIAL, encoding='utf-8')
        (facts / 'typo_scene.tscn').write_text(TYPO_SCENE, encoding='utf-8')
        defaults = {f'{s}/{k}': d for _, s, k, d, _, _ in PIXEL_CHECKS}
        defaults.update({f'{s}/{k}': d for s, k, d in PIXEL_INFO.values()})
        (facts / 'facts.gd').write_text(FACTS.replace('__DEFAULTS__', json.dumps(defaults)), encoding='utf-8')
        out, why = run_godot(godot, facts, 'res://facts.gd', [], 120, fixed_fps=True)
        if out is None:
            print(f'selftest: UNVERIFIED {why}')
            return 3
        done = re.search(r'^CANVAS_FACTS_DONE bad=(\d+)$', out, re.M)
        if not done:
            print('selftest: UNVERIFIED no CANVAS_FACTS_DONE sentinel: ' + ' / '.join(out.strip().splitlines()[-4:]))
            return 3
        for line in out.splitlines():
            if line.startswith('CHECK '):
                print('     ' + line)
        expect('Godot confirmed the engine facts', done.group(1) == '0', f'{done.group(1)} checks failed')
        expected = ('Z index must be between', 'does not exist in object')
        markers = [line.strip() for line in out.splitlines() if MARKER.search(line)
                   and not any(e in line for e in expected)]
        expect('no unexpected engine message in the facts run', not markers, ' | '.join(markers[:3]))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    if failures:
        print(f'selftest: FAIL {len(failures)}: {"; ".join(failures)}')
        return 1
    print('selftest: PASS')
    return 0


def build_parser():
    ap = Parser(prog='canvas_check.py', description=__doc__.split('\n')[0])
    ap.add_argument('--selftest', action='store_true')
    ap.add_argument('--godot', help='the Godot binary (default $GODOT_BIN)')
    sub = ap.add_subparsers(dest='cmd', parser_class=Parser)
    s = sub.add_parser('shaders', help='compile canvas_item shaders headless; check parameter names')
    s.add_argument('files', nargs='+', metavar='SHADER')
    s.add_argument('--uses', action='append', default=[], metavar='FILE|DIR')
    s.add_argument('--root', help='the folder res:// stands for (default: the project above the first shader)')
    s.add_argument('--godot', dest='godot_sub', help='the Godot binary (default $GODOT_BIN)')
    s.add_argument('--timeout', type=int, default=120)
    p = sub.add_parser('pixel-art', help='read project.godot for pixel-perfect settings')
    p.add_argument('project', metavar='PROJECT')
    p.add_argument('--stretch', choices=('viewport', 'canvas_items'), default='viewport')
    p.add_argument('--skip', action='append', default=[], choices=[c[0] for c in PIXEL_CHECKS])
    st = sub.add_parser('selftest')
    st.add_argument('--godot', dest='godot_sub', help='the Godot binary (default $GODOT_BIN)')
    return ap


def run(argv):
    ap = build_parser()
    a = ap.parse_args(argv)
    a.godot = getattr(a, 'godot_sub', None) or a.godot
    if a.selftest or a.cmd == 'selftest':
        return selftest(a.godot)
    if a.cmd == 'shaders':
        return cmd_shaders(a)
    if a.cmd == 'pixel-art':
        return cmd_pixel_art(a)
    ap.error('a command is required: shaders, pixel-art or selftest')


if __name__ == '__main__':
    sys.exit(run(sys.argv[1:]))
