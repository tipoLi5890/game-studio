# Levels from data

A level from data is a `TileSet` plus a grid of cell names, turned into `set_cell()` calls. The
collision, one-way flags and navigation come from the tiles, so the data says nothing about
them. `resources/level_from_data.gd` reads three formats; all of them end in the same calls.

| Format | When | Function |
|---|---|---|
| text rows, one character per cell | a level in a test, a puzzle file, a level a designer types | `fill_rows(layer, rows, legend, origin)` |
| JSON `{"legend": {...}, "rows": [...]}` | the same, from a file or a server | `fill_json(layer, text)` |
| a Tiled map (`.tmj`, CSV tile data) | levels drawn in Tiled | `fill_json(layer, text, layer_name)` or `fill_tiled(layer, data, layer_name, sources)` |
| a scene saved from the editor | levels drawn in Godot | none: instance the scene |

## Text rows

Row 0 is the top; a character missing from the legend leaves its cell empty, so `.` is a gap
without saying so.

```gdscript
const LevelFromData = preload("res://lib/level_from_data.gd")

const ROOFTOP: PackedStringArray = [
	"..........",
	"....==....",
	"..........",
	"..######..",
	"..######.c",
]
const LEGEND: Dictionary = {
	"#": {"terrain": [0, 0]},                      # terrain set 0, terrain 0: the roof
	"=": [4, 0],                                   # atlas coords on source 0: a one-way ledge
	"c": {"source": 0, "atlas": [4, 1], "alt": 0}, # the long form: a crate
}

func build(layer: TileMapLayer) -> void:
	layer.clear()
	LevelFromData.fill_rows(layer, ROOFTOP, LEGEND)
```

Those rows set 15 cells, the roof's edges come from the terrain (`reference/terrains.md`), the
same level as JSON sets the same cells, and a body dropped on the roof stands on the tile top
within 0.2 px.

## Tiled maps

`fill_tiled()` takes what a `.tmj` holds when the layer format is CSV: each tile layer's `data`
is an array of global tile ids, row by row.

- **Tilesets.** Tiled numbers tiles across all the map's tilesets from each one's `firstgid`;
  tileset k in `firstgid` order is atlas source `sources[k]` (default k), and its `columns` turn
  the local index into atlas coords. A tileset kept in its own file has no `columns` in the map,
  so its cells are skipped: embed the tilesets in the map, or pass the map through Tiled's
  export with them embedded.
- **Flip bits.** The top bits of a gid are flags: `0x80000000` horizontal, `0x40000000`
  vertical, `0x20000000` diagonal. They become `TileSetAtlasSource.TRANSFORM_FLIP_H`,
  `TileSetAtlasSource.TRANSFORM_FLIP_V` and `TileSetAtlasSource.TRANSFORM_TRANSPOSE` in the
  cell's alternative id; the selftest reads them back with `TileMapLayer.is_cell_flipped_h()`,
  `TileMapLayer.is_cell_flipped_v()` and `TileMapLayer.is_cell_transposed()`. Whether a rotated
  tile looks the same in both editors is guidance: compare one rotated tile by eye.
- **Layers.** `tiled_layer_names(data)` lists the tile layers in drawing order and skips object
  layers. Make one `TileMapLayer` per name, added as siblings in that order, all sharing the
  `TileSet`. Object layers (spawn points, parcels, the courier's drop-off) are read separately
  from their `objects` arrays.
- **Refused data.** Base64 or compressed tile data returns -1 and sets nothing; so does a layer
  name the map does not have.

```gdscript
func load_tiled(path: String, tile_set: TileSet, parent: Node2D) -> void:
	var data: Dictionary = JSON.parse_string(FileAccess.get_file_as_string(path))
	for layer_name in LevelFromData.tiled_layer_names(data):
		var layer: TileMapLayer = TileMapLayer.new()
		layer.name = layer_name
		layer.tile_set = tile_set
		parent.add_child(layer)
		if LevelFromData.fill_tiled(layer, data, layer_name) < 0:
			push_error("%s: layer %s is not CSV tile data" % [path, layer_name])
```

The hand-written map in the selftest is checked; a map saved by Tiled itself is not, so open
the first real one and compare a few cells.

## After the cells are set

- **Wait a frame before physics.** Cell changes are applied at the end of the frame
  (`reference/tileset.md` → "The layer node at run time"); a body or a ray tested in the same
  frame sees the old cells. Call `TileMapLayer.update_internals()` when it cannot wait.
- **Paths come later still.** A path across walkable tiles appears from the navigation map's
  second iteration; poll for it, bounded by a wall clock.
- **Rebuilding.** `TileMapLayer.clear()` empties the layer; `TileMapLayer.erase_cell()` removes
  one cell. Rebuilding a level in place is a clear and a fill.

## Draw order and y-sort

Sibling layers draw in tree order, later over earlier. A top-down level where the courier walks
behind a chimney and in front of its base needs y-sort on the layer and its parent, and the
sorting origin of the tall tiles set: `godot-2d-rendering` → `reference/draw-order.md`. What it
looks like is a judgement by eye in a windowed run.
