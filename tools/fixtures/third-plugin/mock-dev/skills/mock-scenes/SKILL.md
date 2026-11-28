---
name: mock-scenes
description: Fixture skill of the mock engine plugin. Places a courier-run character from game-assets in a scene. Only tools/test-third-plugin.py loads it.
---

# mock-scenes

The smallest engine skill the gates must accept beside an assets plugin: a courier walks a
delivery route in a scene.

## Start here

- The skeleton the courier is rigged to: `blender-retarget` → `reference/humanoid-contract.md`.
- Bringing the files in: `mock-import` → `reference/import-steps.md`.
- The route board: `scripts/route_board.gd`, a script of this engine that no Unity rule reads.

## Related skills

- `game-character-pipeline` (`game-assets` plugin): the rigged courier this scene places.
- `mock-import`: the import before the scene.
