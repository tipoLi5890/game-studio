# Engine hand-off — what an engine does with each output

> Part of the `comfyui-asset-generation` skill. Every file this skill writes is engine-neutral and
> validated on disk before it leaves; the engine plugin today is `unity-dev`, and the last column
> names the skill of it that takes each file.

## Hand-off to an engine

| Artefact | Contract | What the engine does | `unity-dev` skill |
|---|---|---|---|
| BGM, a jingle or a sound effect | The audio file, checked for codec, duration and sample properties; a bed passes `check_instrumental.py` or a listen; the client's partial ledger `record` | Import settings per clip (load type, sample rate, compression, mono or stereo), import rules for a folder, the playback layer (playlists, crossfades, pause behaviour) | `unity-audio` |
| A video clip (H3) | The media file, checked for codec, duration and dimensions; the client's `record` | Plays it as a delivered media file; no skill covers in-game video playback yet | — |
| A GLB prop or character mesh | `inspect_glb.py` JSON (gate/1 with `record`) against the class's `3D budgets` row | Imports the mesh, sets scale, pivot and rotation, wires it into the game object, culls it, audits the class folder against the row | `unity-3d-models` → `reference/import-and-decimate.md` |
| The rungs of the preset ladder and the class's row | `reference/budgets.md`: the rung GLBs, their inspect JSON, the `3D asset classes` and `3D budgets` tables | Places static copies of each rung in the game's scene, records a frame window per rung, passes the picked row to its import audit | `unity-3d-models` → `reference/budgets.md` |
| A layered 2D character: PSB/PSD and `rig2d.json` | rig2d/1, its split report gate/1 (`reference/layered-2d.md`) | Imports the layers, puts bones, meshes, weights and swaps on them, drives the face parameters | `unity-2d-animation` → `reference/auto-rig-2d.md` |
| A standing portrait: PSB and `rig2d.json` | rig2d/1 with `face`, its gate/1 report (`reference/portrait-2d.md`) | The same 2D rig: breath, sway, blink and talk | `unity-2d-animation` → `reference/auto-rig-2d.md` |
| A Cubism-ready PSD | The PSD and its layer names, its gate/1 report (`reference/layered-2d.md` §5) | A person rigs it in the Cubism Editor; the engine loads the export through the Live2D SDK | `unity-2d-animation` → `reference/live2d-import.md` |
| A 2D scene in depth layers | The layer PNGs, `scene.json` (each layer's scroll speed, the props layer) and its gate/1 report (`reference/layered-2d.md` §3) | A parallax rig scrolls each layer at its speed; props are placed as sprites, never tiled | `unity-2d-rendering` → `reference/parallax-layers.md` |
