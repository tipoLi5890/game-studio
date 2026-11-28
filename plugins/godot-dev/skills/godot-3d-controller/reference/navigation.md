# Click-to-move over a navigation mesh

`resources/click_to_move_3d.gd` walks a `CharacterBody3D` along the path of its
`NavigationAgent3D` child over a `NavigationRegion3D`. The agent only answers "where next";
the body moves itself with `move_and_slide()`, so collisions, slopes and steps behave as for
any other body.

## The pieces

| Node or call | Job |
|---|---|
| `NavigationRegion3D` with a `NavigationMesh` | the walkable polygons, baked in the editor and saved with the level |
| `NavigationAgent3D` (child of the body) | path queries to `target_position`; `get_next_path_position()`, `is_navigation_finished()` |
| `go_to(point)` | the destination; held until the map has synced once |
| `click(camera, screen_point)` | `Camera3D.project_ray_origin()` and `Camera3D.project_ray_normal()`, a `PhysicsRayQueryParameters3D` on `click_mask`, then `go_to()` the hit |
| `arrived`, `destination_set`, `click_missed` | what the presentation and the game read |

In the probe, headless: `go_to()` set on the first tick, around a 10 m wall across the middle of
a 20 m roof, arrives within 0.3 m of the target after a 14.0 m path (the straight line is
10 m), never inside the wall; a click at the centre of a 320 by 180 view from a camera looking
straight down at (5, 5) sets the destination to (5.0, 0.0, 5.0) and the courier arrives at
(4.99, 4.96). A mover that walks straight at the target instead of along the path sticks on the
wall and fails (a selftest case).

```bash
python3 scripts/motor_probe_3d.py --kind click
```

## The map is not ready on the first frame

The navigation map syncs on a worker thread, after the region enters the tree:

| Case | Result |
|---|---|
| a map query (`NavigationServer3D.map_get_closest_point()`) in the same frame the region is added | `ERROR: NavigationServer navigation map query failed because it was made before first map synchronization.` and a zero result |
| `NavigationServer3D.map_get_iteration_id()` of that map | 0 until the first sync, then above 0 |
| a hand-built `NavigationMesh` assigned before the region enters the tree | synced; paths found |
| `NavigationRegion3D.bake_navigation_mesh(false)` (main thread) in the first frame | the region keeps its empty mesh: the region's iteration stays at 1, no path, no error |
| the same bake ten physics frames later, or `bake_navigation_mesh(true)` then `await bake_finished` | synced; paths found |
| the first-frame main-thread bake with `navigation/world/map_use_async_iterations` and `navigation/world/region_use_async_iterations` both off | synced |
| parsing source geometry from a SceneTree script's `_initialize()`, before the first frame | `ERROR: The root node needs to be inside the SceneTree.` |

So: bake in the editor and ship the mesh. A runtime bake (a procedural route) runs on a thread
and is awaited; a script that queries checks the map's iteration id first, which is what
`go_to()` does. Waiting a fixed number of frames is not the rule: the sync runs on a thread, so
frames are not time.

## Settings that print warnings

- `NavigationMesh.agent_radius` that is not a multiple of `NavigationMesh.cell_size` (0.25 m by
  default): baking prints `WARNING: Property agent_radius is ceiled to cell_size voxel units and
  loses precision.` Use 0.25, 0.5, 0.75.
- The agent's own `NavigationAgent3D.radius` and `NavigationAgent3D.height` are its size for
  avoidance; the baked mesh's `agent_radius` is what keeps the path off the walls. Bake with the
  courier's capsule radius rounded up to the cell size.

## Arrival and the last metre

`NavigationAgent3D.target_desired_distance` (1 m by default) is how close counts as arrived;
`NavigationAgent3D.path_desired_distance` how close counts as having reached a corner. With the
defaults a body walked to (4, 0, 0) finishes 0.98 m short of it; the probe sets 0.3 and 0.5.
Keep both above one tick of travel (`walk_speed / 60`), or a point can be stepped over between
two checks.

## Clicks headless

The ray works without a window: a `Camera3D` in a `SubViewport` projects against the
`SubViewport`'s size. The root window of a headless run is 64 by 64, so a screen point from a
real window size projects wrongly there; tests click inside their own `SubViewport`, or call
`go_to()` directly.
