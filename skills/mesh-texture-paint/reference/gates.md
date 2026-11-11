# Gates — accepting or rejecting a painted view

A painted view is evidence, not paint. Each try is registered to the render, measured, and either
projected or thrown away. A camera gets `--tries 3` tries (a head detail pass `--detail-tries 6`);
seeds are `--seed (42) + 1000 × try + view index`, and the reference follows what the last try
failed (`painting.md` §3). The first try that passes every gate is used; when none passes, the best
by `(passed, iou_after × filled)` is saved as `_aligned.png` for inspection, the view is logged
`rejected` with the gates it failed, and it counts against `--max-views`. Three failures in a row
(a rejected **next-best view**, or any view with no output) end the main loop once coverage is at
its floor (a part, which has none, uses `--target`; under it only three views with no output do;
`projection.md` §6); a rejected anchor
does not count toward them — the remaining anchors and the next-best
views still get their turn.

## 1. Registration first

`align_painted` searches a similarity transform on a half-resolution mask: scale **0.97–1.03**
(±3 %, five steps) and shift **±16 px** (2 px steps) at 1024, maximising silhouette IoU against
the render. The painted view is warped by the winner; every gate below reads the warped image.
The output is key-masked against `#00FF00` before and after.

## 2. The gates

| Gate | Flag (default) | Measures | Catches |
|---|---|---|---|
| Silhouette IoU | `--min-iou 0.90` | IoU of the registered painted silhouette and the render's | a redrawn pose, a turned head, a figure the model moved or resized past the search |
| Outline distance | `--max-edge 24` | p90 of the symmetric distance between the two outlines, px at 1024 | a **collage** (extra figures beside the guide put long stretches of outline far away; collages score 70+); a strap or ear drawn elsewhere |
| Painted share | `--min-share 0.3` | share of the guide's unpainted pixels that land inside the painted silhouette | an output that left the new surface empty or keyed it out |
| Brightness drift | `--max-drift 0.08` | share of already-painted pixels whose brightness changed by more than 60 levels | a view that repainted good areas in another palette or lighting |
| Dark to light | `--max-lighten 0.06` | share of already-painted pixels darker than 70 in the guide that came back over 60 levels lighter | dark hair or fabric turned **silver** |
| Background | `--max-bg-dev 40` | median max-channel distance of the background (12 px clear of the figure) from the key | a washed-out pale key — it comes with a washed-out figure |
| Off-palette blob | `--max-off-blob 0.03`, every kind | the largest connected region (4-neighbour) of the off-palette pixels below, inside the pixels this view paints for the first time (a detail pass: every pixel it repaints), as a share of those pixels | one object drawn in a colour no concept view has: a pink braid on a blue coat, a navy glove. Hair sheen and small tints scatter into many small regions and stay under it |
| Clay return | fixed: a quarter of the concept's coloured share, on a grey guide (the first view; `--context flat` or `clay`) | share of the registered figure with colour (max − min channel over 20), against the same share over the concept views' figures, or over the concept view nearest the camera when that is lower (a dark coat's back is held to the back drawing, not the colourful front; a view drawn with almost no colour cannot fail it) | the guide handed back as grey clay, often re-shaded: a brightness move alone counts as painted, so painted share and off palette alone can pass it. A hand seen from one framing comes back as clay on most seeds; another camera or seed paints it. A grey re-shade on part of the view (grey fingertips) passes |
| Unchanged | `--max-unchanged 0.65`, every backend, every view after the first; a detail pass `--max-unchanged-detail 0.75` | share of the pixels showing the prior (unpainted surface, or the flat grey standing for it; not a back anchor's repaint texels, which show old paint), outside the disagreement band, that came back within 10 levels of the guide on every channel; a detail pass reads its whole registered figure, so its limit is higher: a close-up repaint keeps most of the coat and cap colours by design, a handed-back one keeps nearly all; a main view showing no prior is not read; read before despill | a try handed back as its guide: the prior returned as it was, which every other gate passes and the projection would write in as paint. P-H3 does it often when shown the prior (`--context fill`), and another seed rarely changes that: its default context is `flat`. Qwen does it now and then in `fill`, its default, and the next seed usually paints. P-H3 detail passes often come back unchanged on every seed; the full-body paint then stays. `1` turns either off (and accepts those tries as paint); `--backend qwen` with `--max-unchanged 1 --max-unchanged-detail 1` paints as before this gate |
| Off palette | `--max-off-palette` (off: reported only; the parts route sets 0.03) | share of the pixels the view projects (outside the disagreement band; on a clay guide, clay the model left grey is not projected and not counted) whose colour is more than 15 from every concept colour, in Lab with a and b scaled up in dark colours, after a 2 px opening; the concept's colours are its figure pixels, the rarest 3 % dropped | a navy palm on a black glove, a silver or grey-streaked hand: colours no concept view has. Not a concept colour in the wrong place (a side panel's teal on the forearm). Off by default: hair sheen and small tints on whole characters and objects read off the flat concept; read `off_palette` and the pictures there |

Notes on reading them:

- **IoU and outline distance are complementary.** IoU depends on how much of the frame the figure
  fills, so a thin side view and a wide front view score differently for the same error; the
  outline p90 is on one pixel scale for both, and a collage fails it even when its IoU passes.
- **Painted share in the `fill` context** (Qwen's default) counts unpainted pixels covered by the painted
  silhouette, because the prior already looks painted and no colour test can tell old from new.
  With a grey or magenta marker (`--context flat|clay|magenta`) it counts only pixels that no
  longer show the marker.
- The **first view** skips drift, dark-to-light and unchanged (nothing is painted yet; a clay guide
  handed back is the clay gate's); **detail passes** skip drift and painted share (they repaint
  painted surface on purpose) and read unchanged over the whole figure, at `--max-unchanged-detail`.
- **Unchanged and painted share** read the unpainted pixels two ways: painted share asks
  whether the drawing covers them, unchanged whether it changed the prior on them. In the `fill`
  context the prior already looks painted, so a try that hands the guide back covers every unpainted
  pixel and passes painted share; only unchanged refuses it. A view that repaints a small unpainted
  patch and keeps the rest (a forearm stub on a finished glove) passes: the patch is what it reads.
- **Off palette and the blob read the same pixels two ways.** The share counts every off-palette
  pixel the view projects, so on a whole character it sums sheen and tints and stays a reading; the
  blob counts the one largest region against what the view newly paints, so a single wrong object
  fails it while scattered sheen does not. The parts route gates both.
- **Drift reads disagreement, not registration.** A sheet try lands within a pixel of the render;
  a single-view try that the model redrew moves features inside the figure, which neither a wider
  scale and shift search nor per-block shifts of a few pixels undo. High drift on views that look
  right means they disagree with what is already painted: look at the first view's
  `_aligned.png` against the concept before loosening `--max-drift`.

## 3. The outline-disagreement band

Pixels within **6 px** of any place where the painted silhouette and the render disagree (their
XOR, dilated) are not projected and are left out of the drift and dark-to-light tests. A strap or
a backpack flap drawn a few pixels off would otherwise smear its colour onto the body behind it
and count as drift.

## 4. Before projection

When the view passes: despill (`painting.md` §6) if the concept has no key-green, the colour match
(`projection.md` §4), then the weighted back-projection. A view where under 2 % of the visible
silhouette is unpainted is skipped before painting (`skipped: nothing unpainted in view`); detail
passes are never skipped this way. Three next-best views in a row skipped this way end the main loop.

## 5. Tuning

| Want | Change | Price |
|---|---|---|
| Thin props with holes keep failing IoU | `--min-iou 0.85`; leave `--max-edge` | the outline gate still blocks collages |
| A side view of a narrow subject fails IoU at 0.88–0.90 | `--min-iou 0.87` for that run | slightly looser registration |
| Collages slip through | `--max-edge 18`, or `--ref nearest` | more rejections, more single-view facing copies |
| Good views rejected for drift on a high-contrast subject | `--max-drift 0.12` | more palette wander between views |
| Silver hair still reaches the texture | `--max-lighten 0.03` | dark-coloured views reject more often |
| More views per camera before giving up | `--tries 4` | one more paint job per hard camera |

Change one threshold per run and read the per-view numbers in `report.json` before and after: a
gate whose rejected values sit just past the limit is a threshold question; values far past it
mean the view really is wrong.

## 6. report.json

Mid-run the file is `{"views": [...]}`, rewritten after every view — that is what `--resume`
reads. At the end it gains the totals:

| Field | Meaning |
|---|---|
| `coverage_seeable` | painted share of the seeable surface (`projection.md` §6) |
| `coverage_seeable_all` | the same over every texel an in-band direction sees, inner shell and few-direction texels included (report only) |
| `seeable` | `seeable_texels_all`, `seeable_texels`, `left_out` (`inner_shell`, `few_dirs`, shares of the first) and `partner_filled_texels` |
| `recolour` | the prior recolour (`painting.md` §5): mapped prior bins (`pairs`) and the unpainted seeable texels it moved (`texels`); null without a prior |
| `coverage_screen` | painted share of the rendered pixels from the turntable cameras |
| `seam_delta` | mean colour step across neighbouring texels owned by different views |
| `views_used`, `rejected` | views projected; views rejected or failed |
| `stop` | why the main loop ended (`projection.md` §6) |
| `sheet` | picture 2's sheet: `given` (`--sheet`), `composed` (from the concept views, `painting.md` §3) or null |
| `backend`, `edit_model`, `model_files`, `licence_source` | the edit model the run painted with (`p-h3` P-H3-Image or `qwen` Qwen-Image-Edit-2511), the server file of each model role, and the licence source for `art-asset-registry` (`p-h3-image-local` or `qwen-image-edit-2511`; `painting.md` §8) |
| `texture_written` | `--write-texture`: where the finished base colour was also copied, else null |
| `unpainted` | report only: `seeable_texels`, `unpainted` (1 − `coverage_seeable`) and `causes`, the unpainted share split by the first cause that holds: `never_seen` (no used or rejected camera saw it), `rejected_only`, `outside_drawing` (a used view saw it outside the model's drawing), `outline_band` (§3), `edge_ramp` (on a silhouette or depth-step pixel), `other`; `causes` is null after `--resume` of a state saved before these records |
| `coverage_plane` | `--coverage-plane` only, report only: `plane`, `coverage_seeable`, `coverage_seeable_all` and `unpainted` counted on the kept side of the plane (a hand past its wrist) |
| `minutes` | wall time of this run |
| `settings` | every flag as run |
| `views[]` | one record per camera, in order |

Per view:

| Field | Meaning |
|---|---|
| `name` | `v<NN>_y<yaw>_p<pitch>[z]`, `z` for a zoomed camera; the prefix of its files in `views/` |
| `yaw`, `pitch`, `source`, `zoom` | the camera; `source` is `anchor`, `nbv` or `detail` |
| `unpainted_share` | share of the render that was unpainted |
| `prompt_mode` | `first`, `context` or `detail` |
| `seed`, `ref`, `paint_s` | the try kept: its seed, its reference label (`sheet`, `nearest`, `nearest+sheet`, `front`, `front_head`, `front_head+front`; `painting.md` §3), seconds |
| `iou_before`, `iou_after`, `scale`, `shift`, `edge_p90` | registration (§1) and the outline gate |
| `filled`, `drift`, `lighten`, `bg_dev`, `off_palette`, `off_blob`, `coloured`, `unchanged` | the other gates' values (`coloured` on a grey guide only, `unchanged` after the first view); a try flagging over 1.5 % leaves `views/<name>_s<seed>_offpal.png` with the flagged colours in magenta, gated or not |
| `match_gain`, `match_offset` or `match` | the colour match, or why it was skipped |
| `texels`, `new_texels` | texels written; of those, newly painted |
| `coverage`, `gain` | coverage after this view and what it added |
| `status` | `used`, `rejected`, `skipped: …` or `failed: no output` (counts as a rejection) |
| `fails` | a rejected view: the gates its kept try failed (`iou`, `edge`, `filled`, `drift`, `lighten`, `bg_dev`, `off_palette`, `off_blob`, `clay`, `unchanged`) |
| `tries` | every try in order: `seed`, `ref`, `iou_after`, `edge_p90`, `scale`, `shift`, `filled`, `drift`, `lighten`, `bg_dev`, `off_palette`, `off_blob`, `coloured` (a grey guide), `unchanged` (after the first view) and its `fails` (empty when it passed) |
| `region` | a detail pass: `head` or `feet` |
| `ref_fit` | a fitted nearest reference: its silhouette `iou`, x and y `scale` against the box fit and `shift` (`painting.md` §3) |
| `repaint_texels` | a back anchor: painted texels it shows as unpainted and repaints (`painting.md` §3) |
| `errors` | the tail of a failed paint call |

`turntable.png` is the eye check that goes with it: eight yaws at pitch 10 (`--compare GLB` adds
the original texture as a first row for a before/after).

## 7. gates.json

Written beside `report.json` when the run painted at least one view: the run as a gate/1 report
(`schemas/gate-1.json` in the plugin repo), the file `art-asset-registry` ingests. A run first
removes any earlier `gates.json` from `--out`, so a run that paints nothing leaves none.

| Gate | Value | Limit |
|---|---|---|
| `paint.coverage` | `coverage_seeable` | `>= --min-coverage`, with its `margin` (+ safe, − short); the default follows `--coverage-for`: `character` 0.85, `prop` 0.75, `part` reported only |
| `paint.seam_delta` | `seam_delta` | reported only |
| `paint.views_refused` | `rejected` | reported only |

A reported-only gate has `limit: null`, `pass: true` and `report_only: true`. `--coverage-for`
defaults to `character` for `--kind character` and `prop` for `--kind object`; a part painted
alone (a hand, a head) passes `--coverage-for part`. A coverage under the floor shows as `pass:
false` here and on stderr; the exit code stays the run's, so a caller that reads the exit code
reads the paint, and the registry reads the gate.

The report also carries `path` (the painted GLB) and `record`: the tool, the painted GLB,
`basecolor.png` and `report.json` as files, the GLB, the sheet and the concept views as inputs,
as params the kind, `coverage_for`, the backend, the models and the seed of every used view, and
`licence` — the backend's source and territory (`painting.md` §8), so a P-H3 texture carries its
excluded territories into the ledger. Like the other per-try gates, `unchanged` stays in
`report.json` (each try's value and `fails`); `gates.json` gates the run, not the views.

```bash
python3 scripts/paint_loop.py prop.glb --concept views/backpack --out paint/backpack \
  --kind object --coverage-for prop --min-coverage 0.75
```
