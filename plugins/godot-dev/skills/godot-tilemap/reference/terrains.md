# Terrains and autotiling

A terrain set lets the layer pick each cell's tile from its neighbours: paint "roof" over a
region and the edges, corners and middle come out right. The tiles declare which of their sides
(or corners) belong to the terrain; `TileMapLayer.set_cells_terrain_connect()` matches them.

## Modes

| `TileSet.set_terrain_set_mode()` | Peering bits a tile declares | Tiles for a full set |
|---|---|---|
| `TERRAIN_MODE_MATCH_SIDES` | the four sides | 16 |
| `TERRAIN_MODE_MATCH_CORNERS` | the four corners | 16 |
| `TERRAIN_MODE_MATCH_CORNERS_AND_SIDES` | all eight | 47 for every case (the "blob" set), fewer if the level never needs some |

Sides suit platforms and walls seen from the side; corners suit ground seen from above, where a
diagonal neighbour changes the edge drawn. The peering-bit names are the `TileSet` cell
neighbour constants: `CELL_NEIGHBOR_RIGHT_SIDE`, `CELL_NEIGHBOR_BOTTOM_SIDE`,
`CELL_NEIGHBOR_LEFT_SIDE`, `CELL_NEIGHBOR_TOP_SIDE` and the corners
(`CELL_NEIGHBOR_TOP_LEFT_CORNER` and so on); a square grid uses those eight.

## The 4x4 sides block

`resources/level_from_data.gd` → `add_side_terrain()` and `scripts/tileset_from_sheet.py
--terrain-sides X,Y=NAME` both read a 4x4 block of the sheet in one fixed order: tile `i = x + 4 * y`
of the block connects on its top, right, bottom and left sides by the bits 1, 2, 4 and 8 of `i`.

| Bits | Tile in the block | Draws |
|---|---|---|
| 0 | (0, 0) | a lone roof tile |
| 2 + 8 = 10 | (2, 2) | a run's middle, seen from the side |
| 2 + 4 = 6 | (2, 1) | a top left corner |
| 2 + 4 + 8 = 14 | (2, 3) | a top edge |
| 1 + 8 = 9 | (1, 2) | a bottom right corner |
| 15 | (3, 3) | a centre with roof all round |

Draw the art in that order and the block is a terrain with no per-tile clicking. A 6 by 2 roof
painted with `set_cells_terrain_connect()` picks (2, 1) for the top left
corner, (2, 3) for a top edge and (1, 2) for the bottom right corner, exactly the tiles whose bits
match their neighbours.

## Painting

```gdscript
func paint_roof(layer: TileMapLayer, cells: Array[Vector2i]) -> void:
	# terrain set 0, terrain 0: every listed cell becomes roof, and the tiles of the cells
	# around it are re-picked so the edges join.
	layer.set_cells_terrain_connect(cells, 0, 0)
```

| Call | Use |
|---|---|
| `TileMapLayer.set_cells_terrain_connect(cells, set, terrain)` | an area: every cell is the terrain, neighbours are updated to join |
| `TileMapLayer.set_cells_terrain_path(path, set, terrain)` | a line in order (a fence, a pipe): each cell joins the one before and after |
| `ignore_empty_terrains` (the last argument, true by default) | true: a side with no terrain neighbour need not be declared empty on the tile |

`fill_rows()` collects every legend entry of the form `{"terrain": [set, terrain]}` and paints
each terrain in one `set_cells_terrain_connect()` call after the plain cells, so every edge is
picked with its whole neighbourhood already known. Do the same in other code: gather the cells,
then make one call per terrain rather than one per cell.

## When a terrain looks wrong

This checklist is guidance: the selftest does not cover an incomplete set.

- **Every tile of the set is in it.** Each needs `TileData.terrain_set` and `TileData.terrain`
  as well as its peering bits; read them back with `TileData.get_terrain_peering_bit()`.
- **Every combination is drawn.** A sides set needs all 16; a cell whose neighbours form a
  combination with no tile cannot get the right edge.
- **The art matches the bits.** The engine matches bits, not pixels: a tile drawn as a left
  edge but declared as a right edge is placed where a right edge belongs. A headless run
  cannot check pixels; look at the level, or render it in a windowed run (`godot-play-harness`).
