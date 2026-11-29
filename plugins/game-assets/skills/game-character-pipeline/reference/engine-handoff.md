# Hand-off to an engine — what the character pipeline leaves, and who takes it

> Part of the `game-character-pipeline` skill. Every file below is engine-neutral; the engine
> plugins are `unity-dev`, `godot-dev` and `unreal-dev`, whose rigged-character skills take the
> character at S12 (`unity-rigged-character`, `unity-dev` plugin; `godot-rigged-character`,
> `godot-dev` plugin; `unreal-rigged-character`, `unreal-dev` plugin). The last three columns name
> each plugin's skill for each artefact.

## Hand-off to an engine

| Artefact | Contract | What the engine does | `unity-dev` skill | `godot-dev` skill | `unreal-dev` skill |
|---|---|---|---|---|---|
| S0: the asset at every preset up to the class's baseline | the ladder and the `3D budgets` row: `comfyui-asset-generation` → `reference/budgets.md` | places **static** copies under the game camera and records one frame window (`perf-window/1`) per rung; a **person** picks, the row gets its `calibrated` date | `unity-3d-models` → `reference/budgets.md`; `unity-profiling` → `reference/frame-windows.md` | `godot-3d-models` → `reference/budget-audit.md`; `godot-profiling` | `unreal-asset-import` → `reference/budget-check.md` (the audit against the row; no frame window) |
| S11: the character FBX (deform skeleton, skin, scale applied), the prop, the idle and one action, then the rest; the PBR maps | the humanoid contract, `blender-retarget` → `reference/humanoid-contract.md`; the round trip green | S12 in a throwaway project: Generic (Humanoid only for a mask or IK), `avatar.isValid`, File Scale 1, bones matching Blender, PBR maps rebuilt, spring chains set up; a screenshot under the game camera and a frame window; a **person** approves | `unity-rigged-character` → `reference/unity-import.md`, `reference/textures.md`; `unity-profiling` → `reference/frame-windows.md` | `godot-rigged-character` → `reference/retarget.md`; `godot-profiling` | `unreal-asset-import` → `reference/fbx-options.md`; `unreal-rigged-character` → `reference/role-map-to-ik-rig.md` |
| S7–S9: clips on the contract skeleton, with their loop speeds and contact points | `humanoid-motion` → `reference/pipeline.md` | states, events, root motion and IK on the clips; gameplay numbers freeze against the measured speeds | `unity-animation`; `unity-gameplay` → `reference/genre-timing-sports.md` §0 | `godot-animation` → `reference/trees.md`; `godot-gameplay` | `unreal-animation` → `reference/montages.md`, `reference/notifies.md` (root motion and events; no IK method) |
| The character in play | the imported character and its clips | the controller and the Animator bridge that move it | `unity-3d-controller` | `godot-3d-controller` | `unreal-gameplay-framework` → `reference/framework-map.md`; `unreal-animation` → `reference/anim-instance.md` |
| A prop, or anything with no skeleton (a GLB) | `comfyui-asset-generation` → `reference/budgets.md` | import, scale, pivot, the class's budget | `unity-3d-models` | `godot-3d-models` → `reference/import-settings.md` | `unreal-asset-import` → `reference/interchange.md`, `reference/budget-check.md` |
| A 2D character: sprite sheets, frames and `frames.json` | `codex-visual`, `sprite-from-video` | sprite animation | `unity-2d-sprites` | `godot-2d-sprites` → `reference/spriteframes.md` | — (no 2D receiver) |
| G0's answers and `ART_DIRECTION.md` | the brief or the ledger's `note` | the game's visual direction and its locked decisions; the preview track's timed gameplay preview and reel | `unity-game-brief` → `reference/preview-before-code.md` | — | — |

For Godot the S11 character can also go out as a GLB (`blender-retarget` → `reference/engine-handoff.md`,
The GLB for Godot), for Unreal as the add-on's FBX in its Unreal mode (the same file, The FBX for
Unreal); the S12 checks in the third column are Unity's names for them, and
`godot-rigged-character` and `unreal-rigged-character` hold Godot's and Unreal's.
