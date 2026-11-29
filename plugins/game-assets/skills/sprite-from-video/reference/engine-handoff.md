# Hand-off to an engine — what sprite-from-video hands over

> Part of the `sprite-from-video` skill. Everything it writes is an engine-neutral file, and an
> engine plugin imports it: `unity-dev`, `godot-dev` or `unreal-dev`. Each row is one artefact, the
> contract it keeps, what the engine does with it, and the skill of each plugin that does it. The
> stage itself is `reference/pipeline.md` §7.

## Hand-off to an engine

| Artefact | Contract | What the engine does | `unity-dev` skill | `godot-dev` skill | `unreal-dev` skill |
|---|---|---|---|---|---|
| The frame folder `OUT/NAME/`: `NAME_000.png …` and `frames.json` | frames/1 with `producer` `sprite-from-video`: one canvas, `pivot_norm` at the foot centre, `fps_hint` (never 24), `loop` and `hold_last` (a `once` cut is `loop: false, hold_last: true`), `key_color`, `register` `ground` or `keep` | imports every frame with one pivot and one pixels-per-unit per character, builds the clip at `fps_hint`, plays it as a loop or a one-shot, and runs its own frame audit (the slip test on the feet when the set is `ground`) | `unity-2d-sprites` → `reference/sprite-animation.md` | `godot-2d-sprites` → `reference/spriteframes.md` | — (no 2D receiver) |
| Frames, or a rig instead | frames from this skill; a layered character for bones (the choice is `game-character-pipeline`'s) | plays the frames, or rigs and skins a 2D character | `unity-2d-animation` → `reference/skeletal-vs-frames.md` | `godot-2d-sprites`; `godot-2d-rig` | — (no 2D receiver) |
| `OUT/NAME.gif` and `OUT/NAME.report.json` | outside the frame folder, so a folder import picks up frames only | nothing: the GIF is a preview, the report the record of the cut | — | — | — |
