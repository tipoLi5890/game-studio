# A standing portrait that moves (`portrait_rig.py`)

A character picture kept in the pose it was drawn in, made to breathe, sway, blink and talk: the
figure of a versus screen, a dialogue bust, a title card. Nothing is cut apart and nothing is
redrawn but the eyes and the mouth, so a three-quarter view, a raised arm, a held racket and
long hair are all fine. The same Unity side as the layered character drives it
(`unity-2d-animation` → `reference/auto-rig-2d.md`).

| The picture is | Use |
|---|---|
| a figure that walks, waves, runs, looks around | `layer_split.py` (`layered-2d.md`): a front or side view drawn for cutting |
| an illustration in its own pose that idles on a screen | `portrait_rig.py`, this file |

## 1. Run it

```bash
S=skills/comfyui-asset-generation/scripts
# the picture on a flat key field (codex-visual); the head box is a square round the head, hair and chin
python3 $S/portrait_rig.py fills courier_vs.png --head-box 320,10,840,530 --out vs/fills
python3 $S/depth_map.py run vs/fills/source_keyed.png --head-box 320,10,840,530 --out vs/depth
python3 $S/portrait_rig.py rig vs/fills/source_keyed.png --fills vs/fills/fills.json \
    --depth vs/depth/depth.npy --neck 590,480 --out vs/layers --psb CourierVS.psb
```

Then `AutoRig2D` on the PSB with `vs/layers/rig2d.json` beside it, as for a layered character.

- `--head-box` is read off the picture in any viewer; a hand on the hat or a ponytail inside it
  is fine. The edit model sees only that square.
- `--neck X,Y` is where the head pivots: the base of the neck. Without it the pivot sits under
  the head box, which is wrong for a head drawn tilted or off the body's axis.
- `--hips X,Y` is where the whole figure pivots; by default the middle of its bottom edge, which
  suits a figure cropped at the thighs.
- `--shift` is the head turn's largest shift in head widths (0.025). A portrait has no blank
  face under its features, so it stays small.
- `--no-mouth` for a figure that never speaks; `--no-half` for two-state swaps.
- The edit model redraws the whole crop in its own line (a painted picture comes back with ink
  outlines). The fills are therefore compared with each other, not with the picture, and only
  the two patches are taken from them. With `--no-mouth` there is no second fill to compare
  with: use it only where the edit keeps the picture's style.
- A head not drawn from the front: gate its depth with `depth_map.py run … --view side`, which
  leaves the symmetry gate out.

## 2. What comes out

| Layer, top first | Is |
|---|---|
| `eyes_open`, `eyes_half`, `eyes_closed` | one patch: where the `eyes_closed` and `mouth_open` fills differ from each other, the pieces above the widest gap down the face, grown 1.2 % of the head box. A fill's patch fades in at its edge |
| `mouth_closed`, `mouth_half`, `mouth_open` | the largest piece below that gap, without its thin spurs, plus the rest of the picture's own mouth where it reaches past it (a wide smile); absent with no mouth fill |
| `body` | the whole picture, painted skin under the two patches |

Bones: `hips` at the figure's foot, `chest` 55 % of the way to the neck, `head` at the neck,
`face` (the patches) and, with a depth map that passed its gate, `head_fwd`.

- The body is **one mesh** weighted smoothly up the hips-to-neck axis: `hips` to `chest` over the
  trunk, `chest` to `head` across the neck. The breath and the sway bend the picture; nothing
  hinges, and no seam can open. A raised hand at head height rides the head.
- With depth, the head's vertices lean on `head_fwd` by how far forward they stand, so
  `angleX` / `angleY` move the face more than the outline. Without it the head turns as one piece.
- `rig2d.json` carries `face` with an empty `gaze`: a portrait has no iris layers, so the eyes
  blink and do not look around.

## 3. Gates (`portrait.gate.json`, gate/1)

| Gate | Passes when |
|---|---|
| `fill.*` | as in `layered-2d.md`; a failed `eyes_closed` fails the run, a failed mouth or half state drops that state |
| `portrait.composite` | the shown layers put back differ from the source by more than 40 on ≤ 0.005 of it |
| `portrait.swap_visible` | every hidden state changes ≥ 0.03 of its patch by more than 40 |
| `portrait.face_under` | a patch shifted by `max_shift` uncovers old feature on ≤ 0.02 of the patches |
| `portrait.mesh_cover` | 0 solid pixels outside the meshes |

Exit 0 every gate passed; 2 a gate failed (the files are written); 3 an unreadable input or a
failed job; 1 a usage error.

## 4. In the game

- The variant prefab carries `RigDriver2D` (`motion = Idle`: breath and a slow head sway) and
  `FaceDriver2D` (blink, `idleMotion`, the mouth by voice level or `motion = Talk`).
- A line of dialogue: set `motion = Talk` (or feed `voiceLevel`) while the line shows.
- A reaction: `SetExpression`, or key `angleZ` and `bodyAngleX` for a tilt and a lean.
- Keep `angleX` / `angleY` for small moves. The shift is a few pixels; it reads as attention,
  not as a turned head.

## 5. Limits

- No gaze, no separate hair: the hair moves with the head and the body. A ponytail that should
  swing on its own needs a layered character.
- The arms and whatever they hold move with the trunk only.
- The eye fills are an edit of the head crop. A face under heavy shadow, a tiny head (under a
  fifth of the picture's height) or eyes mostly hidden give fills that fail `fill.aligned`; a
  closer crop of the same character is the fix.
