extends RefCounted
## Tile levels from data: a TileSet built in code from one atlas sheet, and TileMapLayer cells
## filled from text rows, a small JSON level or a Tiled JSON map (.tmj). Static functions only;
## reach them with `const LevelFromData = preload("level_from_data.gd")`.
##
## Physics layer 0 carries full-tile collision on the solid tiles (one-way on the one-way ones);
## navigation layer 0 carries a full-tile polygon on the walkable tiles. A 4x4 block of the sheet
## can be a match-sides terrain: tile (x, y) of the block connects on its top, right, bottom and
## left sides by the bits 1, 2, 4, 8 of x + 4 * y.

const SIDE_BITS: Array[int] = [
	TileSet.CELL_NEIGHBOR_TOP_SIDE,
	TileSet.CELL_NEIGHBOR_RIGHT_SIDE,
	TileSet.CELL_NEIGHBOR_BOTTOM_SIDE,
	TileSet.CELL_NEIGHBOR_LEFT_SIDE,
]
const TILED_FLIP_H: int = 0x80000000
const TILED_FLIP_V: int = 0x40000000
const TILED_FLIP_D: int = 0x20000000
const TILED_FLAGS: int = 0xF0000000


## A TileSet with one atlas source (id 0) holding every tile of the sheet's grid.
static func atlas_tileset(texture: Texture2D, tile_size: Vector2i, solid: Array = [], one_way: Array = [],
		walkable: Array = [], margins: Vector2i = Vector2i.ZERO, separation: Vector2i = Vector2i.ZERO) -> TileSet:
	var tile_set: TileSet = TileSet.new()
	tile_set.tile_size = tile_size
	tile_set.add_physics_layer()
	tile_set.set_physics_layer_collision_layer(0, 1)
	tile_set.set_physics_layer_collision_mask(0, 0)
	if not walkable.is_empty():
		tile_set.add_navigation_layer()
	var source: TileSetAtlasSource = TileSetAtlasSource.new()
	source.texture = texture
	source.texture_region_size = tile_size
	source.margins = margins
	source.separation = separation
	tile_set.add_source(source, 0)
	var grid: Vector2i = source.get_atlas_grid_size()
	var half: Vector2 = Vector2(tile_size) * 0.5
	var square: PackedVector2Array = [Vector2(-half.x, -half.y), Vector2(half.x, -half.y),
			Vector2(half.x, half.y), Vector2(-half.x, half.y)]
	for y in grid.y:
		for x in grid.x:
			var coords: Vector2i = Vector2i(x, y)
			source.create_tile(coords)
			var data: TileData = source.get_tile_data(coords, 0)
			if solid.has(coords) or one_way.has(coords):
				data.add_collision_polygon(0)
				data.set_collision_polygon_points(0, 0, square)
				if one_way.has(coords):
					data.set_collision_polygon_one_way(0, 0, true)
			if walkable.has(coords):
				var nav: NavigationPolygon = NavigationPolygon.new()
				nav.vertices = square
				nav.add_polygon(PackedInt32Array([0, 1, 2, 3]))
				data.set_navigation_polygon(0, nav)
	return tile_set


## Make the 4x4 block of atlas source 0 starting at `block` a match-sides terrain; returns the
## terrain set index. Paint it with TileMapLayer.set_cells_terrain_connect(cells, set, 0).
static func add_side_terrain(tile_set: TileSet, block: Vector2i, terrain_name: String) -> int:
	var terrain_set: int = tile_set.get_terrain_sets_count()
	tile_set.add_terrain_set()
	tile_set.set_terrain_set_mode(terrain_set, TileSet.TERRAIN_MODE_MATCH_SIDES)
	tile_set.add_terrain(terrain_set)
	tile_set.set_terrain_name(terrain_set, 0, terrain_name)
	var source: TileSetAtlasSource = tile_set.get_source(0) as TileSetAtlasSource
	for i in 16:
		var data: TileData = source.get_tile_data(block + Vector2i(i % 4, _div(i, 4)), 0)
		data.terrain_set = terrain_set
		data.terrain = 0
		for bit in 4:
			if i & (1 << bit):
				data.set_terrain_peering_bit(SIDE_BITS[bit], 0)
	return terrain_set


## Fill `layer` from text rows, one character per cell, row 0 at the top. The legend maps a
## character to atlas coords [x, y] (source 0), to {"source": id, "atlas": [x, y], "alt": n},
## or to {"terrain": [set, terrain]} (cells painted together with terrain connect afterwards).
## A character missing from the legend leaves its cell empty. Returns the cells set.
static func fill_rows(layer: TileMapLayer, rows: PackedStringArray, legend: Dictionary,
		origin: Vector2i = Vector2i.ZERO) -> int:
	var count: int = 0
	var terrain_cells: Dictionary = {}
	for y in rows.size():
		var row: String = rows[y]
		for x in row.length():
			var key: String = row[x]
			if not legend.has(key):
				continue
			var entry: Variant = legend[key]
			var cell: Vector2i = origin + Vector2i(x, y)
			if entry is Dictionary and entry.has("terrain"):
				var pair: Vector2i = Vector2i(int(entry.terrain[0]), int(entry.terrain[1]))
				if not terrain_cells.has(pair):
					terrain_cells[pair] = []
				terrain_cells[pair].append(cell)
			elif entry is Dictionary:
				layer.set_cell(cell, int(entry.get("source", 0)), _v2i(entry.atlas), int(entry.get("alt", 0)))
			else:
				layer.set_cell(cell, 0, _v2i(entry))
			count += 1
	for pair: Vector2i in terrain_cells:
		var cells: Array[Vector2i] = []
		cells.assign(terrain_cells[pair])
		layer.set_cells_terrain_connect(cells, pair.x, pair.y)
	return count


## Fill `layer` from JSON text: either {"legend": {...}, "rows": [...]} (see fill_rows), or a
## Tiled map (.tmj, uncompressed CSV tile data), read by fill_tiled. Returns the cells set, or
## -1 when the text is neither.
static func fill_json(layer: TileMapLayer, text: String, tiled_layer: String = "") -> int:
	var data: Variant = JSON.parse_string(text)
	if not data is Dictionary:
		return -1
	if data.has("rows") and data.has("legend"):
		return fill_rows(layer, PackedStringArray(data.rows), data.legend)
	if data.has("layers") and data.has("tilesets"):
		return fill_tiled(layer, data, tiled_layer)
	return -1


## The names of a Tiled map's tile layers, in drawing order: one TileMapLayer each.
static func tiled_layer_names(data: Dictionary) -> PackedStringArray:
	var names: PackedStringArray = []
	for entry: Dictionary in data.get("layers", []):
		if entry.get("type", "") == "tilelayer":
			names.append(String(entry.get("name", "")))
	return names


## Fill `layer` from one tile layer of a parsed Tiled map (the named one, else the first). Tiled
## tileset k (by its firstgid order) is atlas source `sources[k]` (default k); its "columns"
## turns a tile index into atlas coords. Flip bits become TileSetAtlasSource transform flags.
## Returns the cells set, or -1 for data this reader does not take (base64 or compressed).
static func fill_tiled(layer: TileMapLayer, data: Dictionary, layer_name: String = "", sources: Array = []) -> int:
	var tile_layer: Dictionary = {}
	for entry: Dictionary in data.get("layers", []):
		if entry.get("type", "") == "tilelayer" and (layer_name.is_empty() or entry.get("name", "") == layer_name):
			tile_layer = entry
			break
	if tile_layer.is_empty() or tile_layer.get("encoding", "csv") != "csv" or not tile_layer.get("data") is Array:
		return -1
	var sets: Array = data.tilesets.duplicate()
	sets.sort_custom(func(a: Dictionary, b: Dictionary) -> bool: return int(a.firstgid) < int(b.firstgid))
	var width: int = int(tile_layer.get("width", data.get("width", 0)))
	var count: int = 0
	var cells: Array = tile_layer.data
	for i in cells.size():
		var raw: int = int(cells[i])
		var gid: int = raw & ~TILED_FLAGS
		if gid == 0:
			continue
		var k: int = -1
		for j in sets.size():
			if gid >= int(sets[j].firstgid):
				k = j
		if k < 0 or not sets[k].has("columns"):
			continue
		var local: int = gid - int(sets[k].firstgid)
		var columns: int = maxi(int(sets[k].columns), 1)
		var alt: int = 0
		if raw & TILED_FLIP_H:
			alt |= TileSetAtlasSource.TRANSFORM_FLIP_H
		if raw & TILED_FLIP_V:
			alt |= TileSetAtlasSource.TRANSFORM_FLIP_V
		if raw & TILED_FLIP_D:
			alt |= TileSetAtlasSource.TRANSFORM_TRANSPOSE
		var source_id: int = int(sources[k]) if k < sources.size() else k
		layer.set_cell(Vector2i(i % width, _div(i, width)), source_id, Vector2i(local % columns, _div(local, columns)), alt)
		count += 1
	return count


static func _div(a: int, b: int) -> int:
	return floori(float(a) / float(b))


static func _v2i(value: Variant) -> Vector2i:
	if value is Vector2i:
		return value
	return Vector2i(int(value[0]), int(value[1]))
