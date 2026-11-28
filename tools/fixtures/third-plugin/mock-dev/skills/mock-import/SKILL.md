---
name: mock-import
description: Fixture skill of the mock engine plugin. Imports a courier-run character and its clips from game-assets. Only tools/test-third-plugin.py loads it.
---

# mock-import

Imports the engine-neutral files an assets plugin hands over.

## Start here

- The steps: `reference/import-steps.md`.
- The bone names the clips are keyed on: `blender-retarget` → `reference/humanoid-contract.md`.
- `Runtime/ParcelCounter.cs` sits in the global namespace on purpose: C# outside a Unity
  engine plugin is not held to the Unity rules.

## Related skills

- `mock-scenes`: where the imported courier goes next.
- `humanoid-motion` (`game-assets` plugin): the clips this skill imports.
