#!/usr/bin/env python3
"""tileset_from_sheet.py — write a Godot TileSet .tres from a tile sheet PNG, no editor needed.

One atlas source (id 0) over the sheet's grid, every cell a tile; physics layer 0 with a
full-tile square on the solid tiles (one-way on the one-way ones); navigation layer 0 with a
full-tile polygon on the walkable tiles; optionally a 4x4 block as a match-sides terrain (tile
(x, y) of the block connects on its top, right, bottom and left sides by the bits 1, 2, 4, 8 of
x + 4 * y). The text is the shape Godot's own ResourceSaver writes for the same TileSet.

  python3 scripts/tileset_from_sheet.py art/rooftop_tiles.png --tile 16 \\
      --texture-path res://art/rooftop_tiles.png --out art/rooftop_tiles.tres \\
      --solid-block 0,0,4,4 --one-way 4,0 --walkable 5,0 --terrain-sides 0,0=Roof
  python3 scripts/tileset_from_sheet.py sheet.png --tile 16 --margin 1 --separation 1 --solid-all \\
      --texture-path res://art/sheet.png --out sheet_tiles.tres
  python3 scripts/tileset_from_sheet.py --selftest

Coordinates are atlas cells X,Y (column, row from the top left). --solid X,Y, --one-way X,Y and
--walkable X,Y repeat; --solid-block X,Y,W,H marks a rectangle; --solid-all and --walkable-all
mark every tile. The PNG is only read for its size (the IHDR chunk); the .tres refers to it by
--texture-path, the path the sheet has in the Godot project.

Exit: 0 written; 1 usage or refused input (no tile fits, a cell outside the grid, a terrain block
that does not fit); 3 the sheet cannot be read as a PNG, or the output cannot be written. The
selftest needs Godot (--godot PATH or $GODOT_BIN) and exits 3 without one. Standard library only.
"""
import argparse
import os
import pathlib
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import zlib

HERE = pathlib.Path(__file__).resolve().parent
RESOURCES = HERE.parent / 'resources'
# (bit, side): bit 0 top (1), 1 right (2), 2 bottom (4), 3 left (8); listed in the order Godot
# writes the peering lines (the CellNeighbor order: right, bottom, left, top).
PEERING_ORDER = [(1, 'right_side'), (2, 'bottom_side'), (3, 'left_side'), (0, 'top_side')]
MARKER = re.compile(r'^\s*(SCRIPT ERROR:|SHADER ERROR:|ERROR:|WARNING:)|handle_crash:|Program crashed with signal')
ANSI = re.compile(r'\x1b\[[0-9;]*m')


class Refused(Exception):
    pass


class Parser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        self.exit(1, f'{self.prog}: error: {message}\n')


def png_size(path):
    """(width, height) from a PNG's IHDR chunk."""
    with open(path, 'rb') as f:
        head = f.read(33)
    if len(head) < 33 or head[:8] != b'\x89PNG\r\n\x1a\n' or head[12:16] != b'IHDR':
        raise OSError(f'{path} is not a PNG')
    return struct.unpack('>II', head[16:24])


def grid_size(size, tile, margin, separation):
    """Tiles that fit along one axis, the way TileSetAtlasSource counts them."""
    room = size - margin
    return 0 if room < tile else 1 + (room - tile) // (tile + separation)


def cell(text):
    m = re.fullmatch(r'\s*(\d+)\s*,\s*(\d+)\s*', text)
    if not m:
        raise argparse.ArgumentTypeError(f'{text!r} is not X,Y')
    return int(m.group(1)), int(m.group(2))


def block(text):
    m = re.fullmatch(r'\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*', text)
    if not m:
        raise argparse.ArgumentTypeError(f'{text!r} is not X,Y,W,H')
    return tuple(int(g) for g in m.groups())


def terrain(text):
    m = re.fullmatch(r'\s*(\d+)\s*,\s*(\d+)\s*=\s*([^"\\\n]+?)\s*', text)
    if not m:
        raise argparse.ArgumentTypeError(f'{text!r} is not X,Y=NAME')
    return (int(m.group(1)), int(m.group(2))), m.group(3)


def build(width, height, tile, margin, separation, texture_path, solid, one_way, walkable, terrains):
    """The .tres text. Raises Refused when an input cannot make a TileSet."""
    tw, th = tile
    cols, rows = grid_size(width, tw, margin[0], separation[0]), grid_size(height, th, margin[1], separation[1])
    if cols == 0 or rows == 0:
        raise Refused(f'no {tw}x{th} tile fits a {width}x{height} sheet with margin {margin} and separation {separation}')
    every = {(x, y) for y in range(rows) for x in range(cols)}
    for name, cells in (('--solid', solid), ('--one-way', one_way), ('--walkable', walkable)):
        outside = sorted(set(cells) - every)
        if outside:
            raise Refused(f'{name} {outside[0][0]},{outside[0][1]} is outside the {cols}x{rows} grid')
    peering = {}
    for k, ((bx, by), _) in enumerate(terrains):
        if bx + 4 > cols or by + 4 > rows:
            raise Refused(f'--terrain-sides {bx},{by} needs a 4x4 block; the grid is {cols}x{rows}')
        for i in range(16):
            c = (bx + i % 4, by + i // 4)
            if c in peering:
                raise Refused(f'terrain blocks overlap at {c[0]},{c[1]}')
            peering[c] = (k, [side for bit, side in PEERING_ORDER if i & (1 << bit)])
    hx, hy = tw / 2, th / 2
    square = f'PackedVector2Array({fmt(-hx)}, {fmt(-hy)}, {fmt(hx)}, {fmt(-hy)}, {fmt(hx)}, {fmt(hy)}, {fmt(-hx)}, {fmt(hy)})'
    out = ['[gd_resource type="TileSet" format=3]', '',
           f'[ext_resource type="Texture2D" path="{texture_path}" id="1_sheet"]', '']
    if walkable:
        out += ['[sub_resource type="NavigationPolygon" id="NavigationPolygon_tile"]',
                f'vertices = {square}',
                'polygons = Array[PackedInt32Array]([PackedInt32Array(0, 1, 2, 3)])', '']
    out += ['[sub_resource type="TileSetAtlasSource" id="TileSetAtlasSource_sheet"]', 'texture = ExtResource("1_sheet")']
    if margin != (0, 0):
        out.append(f'margins = Vector2i({margin[0]}, {margin[1]})')
    if separation != (0, 0):
        out.append(f'separation = Vector2i({separation[0]}, {separation[1]})')
    if (tw, th) != (16, 16):
        out.append(f'texture_region_size = Vector2i({tw}, {th})')
    solid_set, one_way_set, walk_set = set(solid) | set(one_way), set(one_way), set(walkable)
    for y in range(rows):
        for x in range(cols):
            key = f'{x}:{y}/0'
            out.append(f'{key} = 0')
            if (x, y) in peering:
                k, sides = peering[(x, y)]
                out += [f'{key}/terrain_set = {k}', f'{key}/terrain = 0']
            if (x, y) in solid_set:
                out.append(f'{key}/physics_layer_0/polygon_0/points = {square}')
                if (x, y) in one_way_set:
                    out.append(f'{key}/physics_layer_0/polygon_0/one_way = true')
            if (x, y) in peering:
                out += [f'{key}/terrains_peering_bit/{s} = 0' for s in peering[(x, y)][1]]
            if (x, y) in walk_set:
                out.append(f'{key}/navigation_layer_0/polygon = SubResource("NavigationPolygon_tile")')
    out += ['', '[resource]']
    if (tw, th) != (16, 16):
        out.append(f'tile_size = Vector2i({tw}, {th})')
    out += ['physics_layer_0/collision_layer = 1', 'physics_layer_0/collision_mask = 0']
    for k, (_, name) in enumerate(terrains):
        out += [f'terrain_set_{k}/mode = 2', f'terrain_set_{k}/terrain_0/name = "{name}"',
                f'terrain_set_{k}/terrain_0/color = Color(0.5, 0.34375, 0.25, 1)']
    if walkable:
        out.append('navigation_layer_0/layers = 1')
    out += ['sources/0 = SubResource("TileSetAtlasSource_sheet")', '']
    return '\n'.join(out), (cols, rows)


def fmt(v):
    return str(int(v)) if float(v).is_integer() else repr(float(v))


def build_parser():
    ap = Parser(prog='tileset_from_sheet.py', description=__doc__.split('\n')[0])
    ap.add_argument('sheet', nargs='?', help='the tile sheet PNG (its size is read, nothing else)')
    ap.add_argument('--tile', type=int, help='tile width in px (and height, unless --tile-height)')
    ap.add_argument('--tile-height', type=int)
    ap.add_argument('--margin', type=int, default=0, help='px of border around the whole sheet')
    ap.add_argument('--separation', type=int, default=0, help='px between tiles')
    ap.add_argument('--texture-path', help='the sheet\'s path in the Godot project, res://...')
    ap.add_argument('--out', help='the .tres to write')
    ap.add_argument('--solid', action='append', type=cell, default=[], metavar='X,Y')
    ap.add_argument('--solid-block', action='append', type=block, default=[], metavar='X,Y,W,H')
    ap.add_argument('--solid-all', action='store_true')
    ap.add_argument('--one-way', action='append', type=cell, default=[], metavar='X,Y')
    ap.add_argument('--walkable', action='append', type=cell, default=[], metavar='X,Y')
    ap.add_argument('--walkable-all', action='store_true')
    ap.add_argument('--terrain-sides', action='append', type=terrain, default=[], metavar='X,Y=NAME')
    ap.add_argument('--godot', help='selftest: the Godot binary (default $GODOT_BIN)')
    ap.add_argument('--selftest', action='store_true')
    return ap


def run(argv, out=print):
    ap = build_parser()
    a = ap.parse_args(argv)
    if a.selftest or a.sheet == 'selftest':
        return selftest(a.godot)
    missing = [f for f, v in (('SHEET', a.sheet), ('--tile', a.tile), ('--texture-path', a.texture_path),
                              ('--out', a.out)) if not v]
    if missing:
        ap.error(f'{", ".join(missing)} required')
    if a.tile <= 0 or (a.tile_height is not None and a.tile_height <= 0) or a.margin < 0 or a.separation < 0:
        ap.error('--tile and --tile-height take a positive size; --margin and --separation zero or more')
    if not re.fullmatch(r'res://[^"\\\n]+', a.texture_path):
        ap.error('--texture-path is the sheet\'s res:// path in the project')
    try:
        width, height = png_size(a.sheet)
    except OSError as e:
        out(f'tileset_from_sheet: cannot read the sheet: {e}')
        return 3
    tile = (a.tile, a.tile_height or a.tile)
    cols, rows = grid_size(width, tile[0], a.margin, a.separation), grid_size(height, tile[1], a.margin, a.separation)
    solid = list(a.solid)
    for bx, by, bw, bh in a.solid_block:
        solid += [(x, y) for y in range(by, by + bh) for x in range(bx, bx + bw)]
    if a.solid_all:
        solid += [(x, y) for y in range(rows) for x in range(cols)]
    walkable = list(a.walkable) + ([(x, y) for y in range(rows) for x in range(cols)] if a.walkable_all else [])
    try:
        text, (cols, rows) = build(width, height, tile, (a.margin, a.margin), (a.separation, a.separation),
                                   a.texture_path, solid, a.one_way, walkable, a.terrain_sides)
    except Refused as e:
        out(f'tileset_from_sheet: refused: {e}')
        return 1
    try:
        pathlib.Path(a.out).write_text(text, encoding='utf-8')
    except OSError as e:
        out(f'tileset_from_sheet: cannot write {a.out}: {e}')
        return 3
    out(f'tileset_from_sheet: wrote {a.out}: {cols}x{rows} tiles of {tile[0]}x{tile[1]} px, '
        f'{len(set(solid) | set(a.one_way))} solid ({len(set(a.one_way))} one-way), {len(set(walkable))} walkable, '
        f'{len(a.terrain_sides)} terrain blocks')
    return 0


# ---------------------------------------------------------------- selftest

def write_png(path, w, h):
    rows = b''.join(b'\x00' + bytes(((x * 7) % 256, (y * 5) % 256, 96, 255)[i] for x in range(w) for i in range(4))
                    for y in range(h))

    def chunk(kind, data):
        return struct.pack('>I', len(data)) + kind + data + struct.pack('>I', zlib.crc32(kind + data) & 0xffffffff)
    pathlib.Path(path).write_bytes(b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, 6, 0, 0, 0))
                                   + chunk(b'IDAT', zlib.compress(rows)) + chunk(b'IEND', b''))


TILED = '''{"width": 4, "height": 2, "tilewidth": 16, "tileheight": 16, "orientation": "orthogonal",
 "layers": [
  {"type": "tilelayer", "name": "Rooftop", "width": 4, "height": 2,
   "data": [5, 0, 2147483654, 0, 0, 1073741827, 0, 536870913]},
  {"type": "objectgroup", "name": "Parcels", "objects": []},
  {"type": "tilelayer", "name": "Trim", "width": 4, "height": 2, "data": [0, 0, 0, 0, 0, 0, 0, 0]}
 ],
 "tilesets": [{"firstgid": 1, "columns": 6, "tilecount": 24, "tilewidth": 16, "tileheight": 16, "name": "rooftop"}]}
'''

RUNNER = r'''extends SceneTree
# Generated by tileset_from_sheet.py --selftest: judge a written TileSet and build levels with it.

const LevelFromData = preload("res://lib/level_from_data.gd")

var failures: PackedStringArray = []


func check(ok: bool, what: String) -> void:
	print("CHECK %s %s" % ["ok" if ok else "BAD", what])
	if not ok:
		failures.append(what)


func _initialize() -> void:
	var written: TileSet = load("res://art/rooftop_tiles.tres")
	var tex: Texture2D = load("res://art/rooftop_tiles.png")
	check(written != null and tex != null, "the written TileSet and its sheet load")
	if written == null or tex == null:
		_finish()
		return
	var src: TileSetAtlasSource = written.get_source(0) as TileSetAtlasSource
	check(src.get_atlas_grid_size() == Vector2i(6, 4) and src.get_tiles_count() == 24,
			"grid %s, %d tiles (want 6x4, 24)" % [src.get_atlas_grid_size(), src.get_tiles_count()])
	check(src.margins == Vector2i(1, 1) and src.separation == Vector2i(1, 1) and src.texture_region_size == Vector2i(16, 16),
			"margins %s separation %s region %s" % [src.margins, src.separation, src.texture_region_size])
	var built: TileSet = LevelFromData.atlas_tileset(tex, Vector2i(16, 16), _block(Vector2i(0, 0), 4, 4),
			[Vector2i(4, 0)], [Vector2i(5, 0), Vector2i(5, 1)], Vector2i(1, 1), Vector2i(1, 1))
	LevelFromData.add_side_terrain(built, Vector2i(0, 0), "Roof")
	var bsrc: TileSetAtlasSource = built.get_source(0) as TileSetAtlasSource
	var same: int = 0
	for y in 4:
		for x in 6:
			if _describe(src.get_tile_data(Vector2i(x, y), 0)) == _describe(bsrc.get_tile_data(Vector2i(x, y), 0)):
				same += 1
			else:
				print("DIFF %d,%d written %s built %s" % [x, y, _describe(src.get_tile_data(Vector2i(x, y), 0)),
						_describe(bsrc.get_tile_data(Vector2i(x, y), 0))])
	check(same == 24, "%d of 24 tiles match the TileSet level_from_data.gd builds" % same)
	check(written.get_terrain_sets_count() == 1 and written.get_terrain_set_mode(0) == TileSet.TERRAIN_MODE_MATCH_SIDES
			and written.get_terrain_name(0, 0) == "Roof", "one match-sides terrain named Roof")

	# A level from text rows: a roof run painted by terrain, a one-way ledge, a crate.
	var layer: TileMapLayer = TileMapLayer.new()
	layer.tile_set = written
	root.add_child(layer)
	var rows: PackedStringArray = ["..........", "....==....", "..........", "..######..", "..######.c"]
	var legend: Dictionary = {"#": {"terrain": [0, 0]}, "=": [4, 0], "c": [4, 1]}
	var n: int = LevelFromData.fill_rows(layer, rows, legend)
	check(n == 15 and layer.get_used_cells().size() == 15, "fill_rows set %d cells, %d used (want 15)" % [n, layer.get_used_cells().size()])
	check(layer.get_cell_atlas_coords(Vector2i(2, 3)) == Vector2i(2, 1) and layer.get_cell_atlas_coords(Vector2i(4, 3)) == Vector2i(2, 3)
			and layer.get_cell_atlas_coords(Vector2i(7, 4)) == Vector2i(1, 2),
			"terrain connect picked %s %s %s for a top left corner, a top edge, a bottom right corner (want (2, 1) (2, 3) (1, 2))" % [
			layer.get_cell_atlas_coords(Vector2i(2, 3)), layer.get_cell_atlas_coords(Vector2i(4, 3)),
			layer.get_cell_atlas_coords(Vector2i(7, 4))])

	var json_layer: TileMapLayer = TileMapLayer.new()
	json_layer.tile_set = written
	json_layer.position = Vector2(-2000, 0)
	root.add_child(json_layer)
	var m: int = LevelFromData.fill_json(json_layer, JSON.stringify({"legend": legend, "rows": rows}))
	var equal: bool = m == n
	for c: Vector2i in layer.get_used_cells():
		equal = equal and json_layer.get_cell_atlas_coords(c) == layer.get_cell_atlas_coords(c)
	check(equal, "the JSON level matches the rows level (%d cells)" % m)

	var tiled_layer: TileMapLayer = TileMapLayer.new()
	tiled_layer.tile_set = written
	tiled_layer.position = Vector2(-4000, 0)
	root.add_child(tiled_layer)
	var tiled: Dictionary = JSON.parse_string(FileAccess.get_file_as_string("res://levels/rooftop.tmj"))
	var names: PackedStringArray = LevelFromData.tiled_layer_names(tiled)
	var t: int = LevelFromData.fill_tiled(tiled_layer, tiled, "Rooftop")
	check(names == PackedStringArray(["Rooftop", "Trim"]) and t == 4, "Tiled: layers %s, %d cells (want Rooftop, Trim; 4)" % [names, t])
	check(tiled_layer.get_cell_atlas_coords(Vector2i(0, 0)) == Vector2i(4, 0) and tiled_layer.get_cell_atlas_coords(Vector2i(2, 0)) == Vector2i(5, 0)
			and tiled_layer.is_cell_flipped_h(Vector2i(2, 0)) and tiled_layer.is_cell_flipped_v(Vector2i(1, 1))
			and tiled_layer.is_cell_transposed(Vector2i(3, 1)) and not tiled_layer.is_cell_flipped_h(Vector2i(0, 0)),
			"Tiled gids to atlas coords and flip flags")
	var scratch: TileMapLayer = TileMapLayer.new()
	scratch.tile_set = written
	var via_json: int = LevelFromData.fill_json(scratch, FileAccess.get_file_as_string("res://levels/rooftop.tmj"), "Rooftop")
	var no_layer: int = LevelFromData.fill_tiled(scratch, tiled, "NoSuchLayer")
	var packed: Dictionary = tiled.duplicate(true)
	packed.layers[0].encoding = "base64"
	packed.layers[0].data = "BQAAAAAAAAA="
	var as_base64: int = LevelFromData.fill_tiled(scratch, packed, "Rooftop")
	var external: Dictionary = tiled.duplicate(true)
	external.tilesets = [{"firstgid": 1, "source": "rooftop.tsj"}]
	var from_external: int = LevelFromData.fill_tiled(scratch, external, "Rooftop")
	check(via_json == 4 and no_layer == -1 and as_base64 == -1 and from_external == 0
			and LevelFromData.fill_json(scratch, "[1, 2]") == -1,
			"fill_json reads a Tiled map (%d); an unknown layer %d, base64 data %d, JSON that is neither -1; an external tileset sets %d cells" % [
			via_json, no_layer, as_base64, from_external])
	scratch.free()

	# A body falls onto the roof run and stands on it; another onto the one-way ledge.
	await process_frame
	var roof_top: float = layer.map_to_local(Vector2i(4, 3)).y - 8.0
	var ledge_top: float = layer.map_to_local(Vector2i(4, 1)).y - 8.0
	var on_roof: CharacterBody2D = _body(layer.map_to_local(Vector2i(3, 0)) + Vector2(0, -20))
	var on_ledge: CharacterBody2D = _body(Vector2(layer.map_to_local(Vector2i(4, 0)).x + 8.0, -40.0))
	for i in 90:
		await physics_frame
		for b: CharacterBody2D in [on_roof, on_ledge]:
			if not b.is_on_floor():
				b.velocity.y += 980.0 / 60.0
			b.move_and_slide()
	check(on_roof.is_on_floor() and absf(on_roof.position.y - (roof_top - 6.0)) < 0.2,
			"a body stands on the roof run at y=%.2f (tile top %.1f)" % [on_roof.position.y, roof_top])
	var hit: KinematicCollision2D = on_roof.get_last_slide_collision()
	var quadrant: Vector2i = layer.get_coords_for_body_rid(hit.get_collider_rid()) if hit != null else Vector2i(-1, -1)
	var under: Vector2i = layer.local_to_map(layer.to_local(hit.get_position() - hit.get_normal() * 0.5)) if hit != null else Vector2i(-1, -1)
	check(hit != null and hit.get_collider() == layer and quadrant == Vector2i(0, 0) and under == Vector2i(3, 3),
			"the collision names the layer; get_coords_for_body_rid gives quadrant %s, the contact point gives cell %s (want (0, 0), (3, 3))" % [quadrant, under])
	check(on_ledge.is_on_floor() and absf(on_ledge.position.y - (ledge_top - 6.0)) < 0.2,
			"a body stands on the one-way ledge at y=%.2f (tile top %.1f)" % [on_ledge.position.y, ledge_top])

	# Navigation: walkable floor tiles with a wall of non-walkable tiles across the middle.
	var nav_layer: TileMapLayer = TileMapLayer.new()
	nav_layer.tile_set = written
	nav_layer.position = Vector2(0, 400)
	root.add_child(nav_layer)
	for y in 8:
		for x in 9:
			nav_layer.set_cell(Vector2i(x, y), 0, Vector2i(0, 3) if x == 4 and y < 6 else Vector2i(5, 1))
	await process_frame
	var map: RID = nav_layer.get_world_2d().navigation_map
	var from: Vector2 = nav_layer.to_global(nav_layer.map_to_local(Vector2i(1, 1)))
	var to: Vector2 = nav_layer.to_global(nav_layer.map_to_local(Vector2i(7, 1)))
	var path: PackedVector2Array = []
	var start_ms: int = Time.get_ticks_msec()
	var first_iteration: int = -1
	while Time.get_ticks_msec() - start_ms < 5000:
		await physics_frame
		if NavigationServer2D.map_get_iteration_id(map) == 0:
			continue
		path = NavigationServer2D.map_get_path(map, from, to, true)
		if first_iteration < 0:
			first_iteration = NavigationServer2D.map_get_iteration_id(map)
		if path.size() >= 2 and path[path.size() - 1].distance_to(to) < 1.0:
			break
	print("NAV regions=%d first_iteration=%d iteration=%d" % [NavigationServer2D.map_get_regions(map).size(), first_iteration,
			NavigationServer2D.map_get_iteration_id(map)])
	var length: float = 0.0
	for i in range(1, path.size()):
		length += path[i - 1].distance_to(path[i])
	check(path.size() >= 3 and length > from.distance_to(to) * 1.5 and path[path.size() - 1].distance_to(to) < 1.0,
			"a path around the wall: %d points, %.0f px against %.0f straight" % [path.size(), length, from.distance_to(to)])
	_finish()


func _finish() -> void:
	print("TILESET_SELFTEST_DONE bad=%d" % failures.size())
	quit(0)


func _block(origin: Vector2i, w: int, h: int) -> Array:
	var out: Array = []
	for y in h:
		for x in w:
			out.append(origin + Vector2i(x, y))
	return out


func _describe(data: TileData) -> String:
	var parts: PackedStringArray = []
	parts.append("t%d/%d" % [data.terrain_set, data.terrain])
	for side: int in [TileSet.CELL_NEIGHBOR_TOP_SIDE, TileSet.CELL_NEIGHBOR_RIGHT_SIDE, TileSet.CELL_NEIGHBOR_BOTTOM_SIDE, TileSet.CELL_NEIGHBOR_LEFT_SIDE]:
		parts.append(str(data.get_terrain_peering_bit(side)) if data.terrain_set >= 0 else "-")
	var polys: int = data.get_collision_polygons_count(0)
	parts.append("p%d" % polys)
	if polys > 0:
		parts.append(str(data.get_collision_polygon_points(0, 0)))
		parts.append("ow" if data.is_collision_polygon_one_way(0, 0) else "solid")
	var nav: NavigationPolygon = data.get_navigation_polygon(0)
	parts.append("nav" if nav != null else "nonav")
	return " ".join(parts)


func _body(at: Vector2) -> CharacterBody2D:
	var body: CharacterBody2D = CharacterBody2D.new()
	var shape: CollisionShape2D = CollisionShape2D.new()
	var rect: RectangleShape2D = RectangleShape2D.new()
	rect.size = Vector2(10, 12)
	shape.shape = rect
	body.add_child(shape)
	body.position = at
	root.add_child(body)
	return body
'''


def resolve_godot(flag):
    g = flag or os.environ.get('GODOT_BIN') or ''
    if g.rstrip('/').endswith('.app'):
        g = str(pathlib.Path(g) / 'Contents' / 'MacOS' / 'Godot')
    return g


def selftest(godot_flag=None):
    failures = []

    def expect(label, ok, detail=''):
        print(f'{"ok  " if ok else "BAD "} {label}{": " + detail if detail else ""}')
        if not ok:
            failures.append(label)
    tmp = pathlib.Path(tempfile.mkdtemp(prefix='tileset-from-sheet-selftest-'))
    try:
        sheet = tmp / 'rooftop_tiles.png'
        write_png(sheet, 1 + 6 * 16 + 5 + 1, 1 + 4 * 16 + 3 + 1)
        me = [sys.executable, '-B', str(pathlib.Path(__file__).resolve())]

        def cli(*args):
            r = subprocess.run(me + list(args), capture_output=True, text=True)
            return r.returncode, r.stdout + r.stderr
        good = ['--tile', '16', '--margin', '1', '--separation', '1', '--texture-path', 'res://art/rooftop_tiles.png',
                '--solid-block', '0,0,4,4', '--one-way', '4,0', '--walkable', '5,0', '--walkable', '5,1',
                '--terrain-sides', '0,0=Roof']
        tres = tmp / 'rooftop_tiles.tres'
        code, text = cli(str(sheet), '--out', str(tres), *good)
        expect('writes the TileSet', code == 0 and tres.is_file() and '6x4 tiles' in text, f'exit {code}: {text.strip()}')
        code, text = cli(str(sheet), '--out', str(tmp / 'x.tres'), '--tile', '16', '--texture-path', 'res://x.png',
                         '--solid', '9,9')
        expect('a cell outside the grid is refused', code == 1, f'exit {code}')
        code, text = cli(str(sheet), '--out', str(tmp / 'x.tres'), '--tile', '200', '--texture-path', 'res://x.png')
        expect('a tile larger than the sheet is refused', code == 1, f'exit {code}')
        code, text = cli(str(sheet), '--out', str(tmp / 'x.tres'), '--tile', '16', '--texture-path', 'res://x.png',
                         '--terrain-sides', '4,2=Roof')
        expect('a terrain block past the grid is refused', code == 1, f'exit {code}')
        code, text = cli(str(tmp / 'missing.png'), '--out', str(tmp / 'x.tres'), '--tile', '16', '--texture-path', 'res://x.png')
        expect('a missing sheet is an IO error', code == 3, f'exit {code}')
        (tmp / 'not.png').write_text('not a png', encoding='utf-8')
        code, text = cli(str(tmp / 'not.png'), '--out', str(tmp / 'x.tres'), '--tile', '16', '--texture-path', 'res://x.png')
        expect('a file that is not a PNG is an IO error', code == 3, f'exit {code}')
        for argv in (['--no-such-flag'], [str(sheet), '--tile', '16'], [str(sheet), '--tile', '16', '--out', 'x.tres',
                                                                         '--texture-path', 'art/x.png']):
            code, _ = cli(*argv)
            expect(f'usage {" ".join(argv[-2:])} exits 1', code == 1, f'exit {code}')

        godot = resolve_godot(godot_flag)
        if not godot:
            print('selftest: UNVERIFIED no Godot binary: set GODOT_BIN (or run through tools/run-selftests.py --godot)')
            return 3
        proj = tmp / 'project'
        for d in ('art', 'lib', 'levels'):
            (proj / d).mkdir(parents=True)
        shutil.copyfile(sheet, proj / 'art' / 'rooftop_tiles.png')
        shutil.copyfile(tres, proj / 'art' / 'rooftop_tiles.tres')
        shutil.copyfile(RESOURCES / 'level_from_data.gd', proj / 'lib' / 'level_from_data.gd')
        (proj / 'levels' / 'rooftop.tmj').write_text(TILED, encoding='utf-8')
        (proj / 'project.godot').write_text('config_version=5\n\n[application]\n\nconfig/name="TilesetFromSheetSelftest"\n',
                                            encoding='utf-8')
        (proj / 'run.gd').write_text(RUNNER, encoding='utf-8')
        base = [godot, '--headless', '-l', 'en', '--path', str(proj)]
        try:
            r = subprocess.run(base + ['--import'], capture_output=True, timeout=180)
            imp = ANSI.sub('', (r.stdout + r.stderr).decode('utf-8', 'replace'))
            r = subprocess.run(base + ['--fixed-fps', '60', '--quit-after', '1500', '-s', 'res://run.gd'],
                               capture_output=True, timeout=180)
        except (OSError, subprocess.TimeoutExpired) as e:
            print(f'selftest: UNVERIFIED Godot did not run: {e}')
            return 3
        out = ANSI.sub('', (r.stdout + r.stderr).decode('utf-8', 'replace'))
        done = re.search(r'^TILESET_SELFTEST_DONE bad=(\d+)$', out, re.M)
        if not done:
            print('selftest: UNVERIFIED no TILESET_SELFTEST_DONE sentinel: ' + ' / '.join(out.strip().splitlines()[-4:]))
            return 3
        for line in out.splitlines():
            if line.startswith(('CHECK ', 'DIFF ', 'NAV ')):
                print('     ' + line)
        markers = [line.strip() for line in (imp + '\n' + out).splitlines() if MARKER.search(line)]
        expect('Godot judged the TileSet and the levels', done.group(1) == '0', f'{done.group(1)} checks failed')
        expect('no engine or script error in the import and the run', not markers, ' | '.join(markers[:3]))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    if failures:
        print(f'selftest: FAIL {len(failures)}: {"; ".join(failures)}')
        return 1
    print('selftest: PASS')
    return 0


if __name__ == '__main__':
    sys.exit(run(sys.argv[1:]))
