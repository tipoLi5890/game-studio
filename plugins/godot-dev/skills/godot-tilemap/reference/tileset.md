# TileSet and TileMapLayer

A `TileSet` is the library: tile size, sources, and the layers of data every tile can carry
(physics, navigation, occlusion, terrains, custom data). A `TileMapLayer` is one grid of cells
that each name a tile from it. A level is several `TileMapLayer` nodes sharing one `TileSet`.

## TileMap is the old node

The engine still has `TileMap`, and creating one from a script still works, but the class reference's own
description of `TileMapLayer` calls `TileMap` deprecated and says several `TileMapLayer` nodes
do what one `TileMap` did. Write new levels with `TileMapLayer`; move an old one layer by layer:

| `TileMap` (one node, layers by index) | `TileMapLayer` (one node per layer) |
|---|---|
| `TileMap.set_cell(layer, coords, source_id, atlas_coords, alternative_tile)` | `TileMapLayer.set_cell(coords, source_id, atlas_coords, alternative_tile)` |
| `TileMap.get_cell_atlas_coords(layer, coords)` | `TileMapLayer.get_cell_atlas_coords(coords)` |
| `TileMap.get_used_cells(layer)` | `TileMapLayer.get_used_cells()` |
| `TileMap.add_layer(to_position)`, `TileMap.get_layers_count()` | add a sibling `TileMapLayer` |
| `TileMap.get_layer_z_index(layer)`, `TileMap.get_layer_y_sort_origin(layer)` | the layer node's own `z_index`, `y_sort_enabled`, `TileMapLayer.y_sort_origin` |
| `TileMap.get_coords_for_body_rid(body)` with `TileMap.get_layer_for_body_rid(body)` | `TileMapLayer.get_coords_for_body_rid(body)` on the layer that was hit |

Code that indexes layers by number becomes code that holds node references, which is the point:
a layer can now be hidden, moved, y-sorted or given its own collision without an index.

## Building a TileSet

From an atlas sheet, three ways that end in the same resource:

| Way | When | Tool |
|---|---|---|
| the editor's TileSet panel | hand-made art, a few sheets | the editor |
| `scripts/tileset_from_sheet.py` | a sheet that arrives from a pipeline; a `.tres` in version control without opening the editor | writes the `.tres` text |
| `resources/level_from_data.gd` → `atlas_tileset()` | a TileSet built at run time (a procedural sheet, a mod) | code |

The selftest builds the same TileSet both ways from one sheet and compares every tile's data
(terrain, peering bits, collision polygon, one-way flag, navigation polygon): 24 of 24 match.

```bash
python3 scripts/tileset_from_sheet.py art/rooftop_tiles.png --tile 16 --margin 1 --separation 1 \
    --texture-path res://art/rooftop_tiles.png --out art/rooftop_tiles.tres \
    --solid-block 0,0,4,4 --one-way 4,0 --walkable 5,0 --terrain-sides 0,0=Roof
```

The atlas grid counts like the engine: along each axis, `1 + (size - margin - tile) / (tile +
separation)` whole tiles. A 103 by 69 px sheet with 16 px tiles, a 1 px margin and 1 px
separation is 6 by 4.

## What a tile carries

| Layer | Set up on the TileSet | Per tile | Notes |
|---|---|---|---|
| physics | `TileSet.add_physics_layer()`, `TileSet.set_physics_layer_collision_layer()` | `TileData.add_collision_polygon()`, `TileData.set_collision_polygon_points()`, `TileData.set_collision_polygon_one_way()` | polygon points are relative to the tile's centre: a 16 px tile is (-8, -8) to (8, 8) |
| navigation | `TileSet.add_navigation_layer()` | `TileData.set_navigation_polygon()` | each walkable cell becomes its own navigation region (67 walkable cells in the world give 67 regions), and a path crosses them |
| terrain | `TileSet.add_terrain_set()`, `TileSet.set_terrain_set_mode()`, `TileSet.add_terrain()` | `TileData.terrain_set`, `TileData.terrain`, `TileData.set_terrain_peering_bit()` | `reference/terrains.md` |
| custom data | `TileSet.add_custom_data_layer()`, `TileSet.set_custom_data_layer_name()`, `TileSet.set_custom_data_layer_type()` | `TileData.set_custom_data()`, read with `TileData.get_custom_data()` | "surface" = "gravel", "hazard" = true: gameplay reads it from `TileMapLayer.get_cell_tile_data()` |
| occlusion | `TileSet.add_occlusion_layer()` | `TileData.set_occluder_polygon()` | 2D light shadows: `godot-2d-rendering` |

## The `.tres` text

What Godot's own `ResourceSaver` writes for a TileSet, and what `tileset_from_sheet.py` writes
(lines picked from several tiles):

```
[gd_resource type="TileSet" format=3]

[ext_resource type="Texture2D" path="res://art/rooftop_tiles.png" id="1_sheet"]

[sub_resource type="TileSetAtlasSource" id="TileSetAtlasSource_sheet"]
texture = ExtResource("1_sheet")
margins = Vector2i(1, 1)
separation = Vector2i(1, 1)
0:0/0 = 0
0:0/0/terrain_set = 0
0:0/0/terrain = 0
0:0/0/physics_layer_0/polygon_0/points = PackedVector2Array(-8, -8, 8, -8, 8, 8, -8, 8)
1:0/0/physics_layer_0/polygon_0/one_way = true
3:0/0/terrains_peering_bit/right_side = 0
5:0/0/navigation_layer_0/polygon = SubResource("NavigationPolygon_tile")

[resource]
physics_layer_0/collision_layer = 1
terrain_set_0/mode = 2
sources/0 = SubResource("TileSetAtlasSource_sheet")
```

A tile exists when its `x:y/0 = 0` line does (alternative 0); every other key hangs off that
prefix. Values equal to the default are left out (`texture_region_size` 16, `tile_size` 16).
The sheet must be imported before the `.tres` loads: `load()` of a PNG in a project never
imported prints `ERROR: No loader found for resource` and returns null (`--import` once in a
script, or open the project in the editor).

## The layer node at run time

- **Updates are batched.** The class reference says `TileMapLayer` applies cell changes at the
  end of the frame; `TileMapLayer.update_internals()` forces them. The selftest waits one frame
  after filling before it drops a body on the tiles.
- **Which tile was hit.** `KinematicCollision2D.get_collider()` is the `TileMapLayer` itself.
  `TileMapLayer.get_coords_for_body_rid()` returns the physics quadrant, not the cell: with the
  default `TileMapLayer.physics_quadrant_size` of 16 it returns (0, 0) for a body on cell
  (3, 3). The cell is `local_to_map(to_local(point - normal * 0.5))` of the contact point, which
  gives (3, 3); a quadrant size of 1 makes the RID exact at the cost of one body per cell.
- **Navigation map.** `TileMapLayer.get_navigation_map()` is an empty RID until the layer is in
  the tree; after that it is the world's map. A path across the cells exists only from the
  map's second iteration, so poll for the path, bounded by a wall clock, instead of waiting a
  fixed number of frames.
- **Moving tiles.** The class reference says `TileMapLayer.use_kinematic_bodies` makes the
  cells' collision kinematic bodies, which a moving layer (a lift made of tiles) needs; a moving
  platform is more often one `AnimatableBody2D` (`godot-2d-controller`).
- **Sizes.** `TileMapLayer.rendering_quadrant_size` and `TileMapLayer.physics_quadrant_size`
  group cells into batches; leave them at 16 unless the profiler says otherwise.
