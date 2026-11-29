# Hand-off to an engine — what codex-visual hands over

> Part of the `codex-visual` skill. Everything it writes is an engine-neutral file, and an engine
> plugin imports it: `unity-dev`, `godot-dev` or `unreal-dev`. Each row is one artefact, the
> contract it keeps, what the engine does with it, and the skill of each plugin that does it.

## Hand-off to an engine

| Artefact | Contract | What the engine does | `unity-dev` skill | `godot-dev` skill | `unreal-dev` skill |
|---|---|---|---|---|---|
| A normalised PNG: sprite, icon, tile, background, one member of a set | RGBA at the path and size the spec defines, keyed by `key_unmix.py` (a soft rim over un-mixed colour, an opaque interior); a set at one size and centring (`normalize_set.py`) | imports it as a sprite: texture type, pixels per unit, pivot, 9-slice borders, sub-assets | `unity-2d-sprites` | `godot-2d-sprites`; a tile, `godot-tilemap` → `reference/tileset.md` | — (no 2D receiver) |
| Animation frames and `frames.json` | frames/1 (`reference/animation-scripts.md` §4): one canvas, `pivot_norm`, `fps_hint`, `loop` and `hold_last`, `key_color`, `register.reference_core_height_px` | builds one clip from the folder: one pivot for every frame, one pixels-per-unit per character, the rate from `fps_hint`, loop or one-shot playback; re-measures the shipped PNGs in its own frame audit | `unity-2d-sprites` → `reference/sprite-animation.md` | `godot-2d-sprites` → `reference/spriteframes.md` | — (no 2D receiver) |
| A pixel-art set | the sidecar's `pixel` block and one palette (`reference/pixel-grid.md`) | imports with point filtering and no compression, at a pixels-per-unit that `block_px` divides | `unity-2d-sprites` | `godot-2d-sprites` → `reference/pixel-art-import.md` | — (no 2D receiver) |
| HUD and UI art | the sizes and palette the spec defines | places it in the HUD, sets type sizes, checks contrast | `unity-game-ui` | `godot-ui` | — |
| A 3D source image | `reference/image-to-3d-input.md`; `comfyui-asset-generation` converts it to a GLB, its budget row from `comfyui-asset-generation` → `reference/budgets.md` | imports the mesh to its class's conventions and audits the class folder against the picked row | `unity-3d-models` → `reference/asset-classes.md`, `reference/model-audit.md` | `godot-3d-models` | `unreal-asset-import` → `reference/budget-check.md` |
| A GIF, APNG or WebP preview; the onion skin | review artefacts only, written outside the frame folder | nothing: they are previews, never the engine's animation asset | — | — | — |
