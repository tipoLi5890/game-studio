# A standing portrait that moves (`portrait_rig.py`)

A character picture kept in the pose it was drawn in, made to breathe, sway, blink and talk: the
figure of a versus screen, a dialogue bust, a title card. Nothing is redrawn but the eyes and the
mouth, so a three-quarter view, a raised arm and long hair are all fine; a held prop can be cut
out to move on its own, and an arm or a ponytail can sway (§3). The engine's 2D rig that drives a
layered character drives it too (`unity-dev` or `godot-dev`: `reference/engine-handoff.md`).

| The picture is | Use |
|---|---|
| a figure that walks, waves, runs, looks around | `layer_split.py` (`layered-2d.md`): a front or side view drawn for cutting |
| an illustration in its own pose that idles on a screen | `portrait_rig.py`, this file |

## 1. Run it

```bash
S=<skills>/comfyui-asset-generation/scripts
# the picture on a flat key field (codex-visual); the head box is a square round the head, hair and chin
python3 $S/portrait_rig.py fills courier_vs.png --head-box 320,10,840,530 --out vs/fills
python3 $S/depth_map.py run vs/fills/source_keyed.png --head-box 320,10,840,530 --out vs/depth
python3 $S/portrait_rig.py rig vs/fills/source_keyed.png --fills vs/fills/fills.json \
    --depth vs/depth/depth.npy --neck 590,480 --out vs/layers --psb CourierVS.psb
```

Then the engine's 2D rig builder on the PSB with `vs/layers/rig2d.json` beside it, as for a layered
character (`reference/engine-handoff.md`).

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
| `eyes_open`, `eyes_half`, `eyes_closed` | one patch: where the `eyes_closed` and `mouth_open` fills differ from each other, the pieces above the widest gap down the face, grown 1.2 % of the head box. Each state's layer is what it draws that the skin-painted body does not, grown 0.6 %, fading in at its edge; the mesh is the whole patch |
| `mouth_closed`, `mouth_half`, `mouth_open` | the largest piece below that gap, without its thin spurs, plus the rest of the picture's own mouth where it reaches past it (a wide smile); absent with no mouth fill |
| `part_<name>_hand`, `part_<name>`, … | the cut parts (§3), in `--order` |
| `body` | the whole picture, painted skin under the two patches, the fill under a cut part |

Bones: `hips` at the figure's foot, `chest` 55 % of the way to the neck, `head` at the neck,
`face` (the patches) and, with a depth map that passed its gate, `head_fwd`.

- The body is **one mesh** weighted smoothly up the hips-to-neck axis: `hips` to `chest` over the
  trunk, `chest` to `head` across the neck. The breath and the sway bend the picture; nothing
  hinges, and no seam can open. A raised hand at head height rides the head.
- With depth, the head's vertices lean on `head_fwd` by how far forward they stand, so
  `angleX` / `angleY` move the face more than the outline. Without it the head turns as one piece.
- `rig2d.json` carries `face` with an empty `gaze`: a portrait has no iris layers, so the eyes
  blink and do not look around.

## 3. Parts that move on their own

```bash
python3 $S/portrait_rig.py fills courier_vs.png --head-box 320,10,840,530 --out vs/fills --parts-only \
    --prop "racket=a blue tennis racket"            # and --arm "swing=the bare arm at the left of the picture"
python3 $S/portrait_rig.py rig vs/fills/source_keyed.png --fills vs/fills/fills.json … \
    --prop racket@455,920:60,460 --soft swing:330,600:140,1000:400,960 --soft tail:400,90:230,760
```

| Option (`rig`) | Points, read off the picture | What moves |
|---|---|---|
| `--prop NAME@GX,GY:TX,TY` | the grip, the far tip | the prop is the layer `part_NAME`, rigid on a bone at the grip |
| `--arm NAME:SX,SY:EX,EY:WX,WY` | shoulder, elbow, wrist | `part_NAME` (one mesh that bends at the elbow) and `part_NAME_hand` over the prop; the prop rides the hand |
| `--soft NAME:RX,RY:TX,TY` | root, tip | nothing is cut: the body's own vertices lean on a bone, more toward the tip (a ponytail, a ribbon). It hangs on a spring |
| `--soft NAME:SX,SY:EX,EY:WX,WY` | shoulder, elbow, wrist | an arm bent in place: the elbow moves, the hand stays where it rests |

- **`fills`** makes, per prop, `matte_NAME` (the prop painted one flat colour: its mask, where it
  stands, with the gaps between a racket's strings open) and `under_NAME` (the picture without
  it); per arm, `under_NAME` (the picture so far without that arm). Each is an edit of the one
  before, in the order given, props first. `--parts-only` adds them to fills already made.
- **The body** takes the fill only under a part and 1 px round it. Everything else, what shows
  between the strings included, stays the picture's own, so the figure at rest is the source.
- **Order**, top first: hands, props, arms, body. `--order racket,swing_hand,swing` gives another.
- **A part that cannot be cut is not cut.** A prop with no fill, or one whose matte is in pieces
  off its grip-to-tip line, sways inside the body like a `--soft` part, at half the swing. An arm
  whose fill leaves part of it standing (a hand resting on the hip often comes back as a stump)
  bends in place. A part after one that was not cut is not cut either: its fill lacks the earlier
  part. `portrait.part_whole` fails and the notes say which; pass the part as `--soft` to accept.
- **Names** are one plain word of the person's own. `arm`, `hand`, `upperarm`, `forearm`, `prop`,
  `hair` and the body's own names are refused: they are kept for the layered character's parts
  (`reference/engine-handoff.md`).
- **Swing** (`rig2d.json` `sway`): the upper arm 1.2°, the forearm 1.6°, a prop 2.5°, a soft part
  1.5°, each at its own period; `--sway 0.5` halves them all.

## 4. Gates (`portrait.gate.json`, gate/1)

| Gate | Passes when |
|---|---|
| `fill.*` | as in `layered-2d.md`; a failed `eyes_closed` fails the run, a failed mouth or half state drops that state |
| `portrait.composite` | the shown layers put back differ from the source by more than 40 on ≤ 0.005 of it |
| `portrait.swap_visible` | every hidden state changes ≥ 0.03 of its patch by more than 40 |
| `portrait.face_under` | a patch shifted by `max_shift` uncovers old feature on ≤ 0.02 of the patches |
| `portrait.mesh_cover` | 0 solid pixels outside the meshes |
| `portrait.part_whole` | with parts: ≥ 0.95 of a prop's matte lies in pieces along its grip-to-tip line, and ≥ 0.95 of an arm's line lies inside its mask |
| `portrait.part_under` | a cut part turned to the end of its swing uncovers itself, still drawn on the body and standing out from what is round it, on ≤ 0.02 of its pixels |
| `portrait.part_order` | where the cut parts stand, the layers put back differ from the source by more than 40 on ≤ 0.02 |
| `portrait.patch_skin` | report only: the largest share of a state's layer that is plain skin, with each layer's share before and after |

Exit 0 every gate passed; 2 a gate failed (the files are written); 3 an unreadable input or a
failed job; 1 a usage error.

## 5. In the game

- At rest the figure idles: breath and a slow head sway, each part's `sway` at its own period,
  and a blink.
- A line of dialogue: the talk motion, or the mouth driven by the voice level, while the line shows.
- A reaction: an expression, or `angleZ` and `bodyAngleX` keyed for a tilt and a lean.
- Keep `angleX` / `angleY` for small moves. The shift is a few pixels; it reads as attention,
  not as a turned head.

The components that do this, per engine: `reference/engine-handoff.md`.

## 6. Limits

- No gaze, no separate hair: the hair moves with the head and the body, and a `--soft` ponytail
  bends the picture where it hangs. Hair that should swing freely needs a layered character.
- A cut prop turns a few degrees about its grip. What it covered is the edit model's drawing: a
  wide swing shows it.
- An arm is cut only when the fill removes it whole. Otherwise it bends in place.
- The eye fills are an edit of the head crop. A face under heavy shadow, a tiny head (under a
  fifth of the picture's height) or eyes mostly hidden give fills that fail `fill.aligned`; a
  closer crop of the same character is the fix.
