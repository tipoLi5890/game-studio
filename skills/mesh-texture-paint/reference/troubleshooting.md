# Troubleshooting — symptom → cause → fix

Read `report.json` and the view's three files in `views/` (`_guide.png`, `_s<seed>.png`,
`_aligned.png`) before changing anything. Change one thing per run.

## The paint call

| Symptom | Cause | Fix |
|---|---|---|
| A view refused `unchanged`: the try came back as its guide, the prior still showing | the model returned the guide instead of painting it; projected, the prior would count as paint. P-H3 does it often when shown the prior (`--context fill`), and its next seed returns the same; Qwen now and then | P-H3: `--context flat` (its default); another seed or reference rarely helps. Qwen: the next seed usually paints. Never raise `--max-unchanged` to let one through. Every try of a camera unchanged: the loop moves on; on a by-hand Qwen graph check denoise (below) |
| Detail passes refused `unchanged` on every seed | P-H3 hands a close-up back nearly as it came (its cut-plus-front try redraws a whole figure instead, refused on the outline) | the full-body paint stays; on a face that needs the pass, `--backend qwen` for the run (`--detail head`). Never raise `--max-unchanged-detail` to let one through |
| Qwen: every output is the guide, unchanged | denoise below 1 | denoise 1.0; the guide survives through the VAE-encoded latent, not through denoise (`painting.md` §1b) |
| Qwen: the guide comes back almost unpainted | a third image in the call | exactly two: guide, then one reference (P-H3 takes two references, `painting.md` §1a) |
| Qwen: ghostly, half-transparent output | 20 steps without the Lightning LoRA | the LoRA at strength 1, 4 steps, cfg 1, euler / simple |
| P-H3 with `--upsample`: a steep or close-up view redrawn as a whole figure in a front pose, refused on IoU and the outline | the prompt upsampler rewrote the request from the images | leave `--upsample` off (the default) |
| Output shifted or rescaled far past ±16 px / ±3 % | the guide was not 1024 × 1024, or the latent is an empty latent | `--size 1024`; latent = `VAEEncode(guide)` |
| `paint job failed`, a missing model in `/object_info` | the server stores the model files under other names | `paint_loop.py --models '{"unet": "…"}'` with the server's names: P-H3 unet / lora / clip / vae / upsampler, Qwen unet / clip / vae / lora (`painting.md` §7) |
| `paint job failed`, out of memory, or another model family loaded | P-H3 shares its FL2VA model file with H3 video but not its text encoder or LoRA | `/free` before switching between them and before Pixal3D (`pipeline.md` §6) |
| A view paints a stale or wrong guide | an upload name reused | leave the hashed upload names alone (`mtp_guide_<sha10>.png`) |

## What the model drew

| Symptom | Cause | Fix |
|---|---|---|
| Several small figures side by side (a collage); `edge_p90` 70+ | the whole turnaround sheet as picture 2 | the outline gate rejects it and the next try uses the nearest view; on a subject that does it often, `--ref nearest` |
| A three-quarter camera repainted as a straight side | a single concept view copied with its facing | the next try uses the sheet (P-H3: the view with the sheet as picture 3); keep `--ref sheet` |
| The **front painted onto a back view**: a face on the back of the head, the front's buttons or emblem | the sheet alone behind a render seen from behind — P-H3 does it as Qwen does; the colours match, so no gate catches it | a level back camera already starts with the fitted back view (P-H3: then that view with the sheet as picture 3, `painting.md` §3); a steep back camera keeps the sheet; if the back three-quarters show it in `turntable.png`, repaint with `--ref nearest` |
| Mirrored straps or pockets on the sides | `left.png` and `right.png` swapped | `left.png` is the subject's own left, front toward the left image edge; recut with `turnaround_to_views.py --order` |
| Dark hair or fabric came back **silver / grey** | unpainted surface shown flat or clay grey: Qwen reads it as grey material | on Qwen `--context fill` (its default) with `--prior self`; `--max-lighten` rejects what still slips through, on P-H3's flat default too |
| **Purple** spreading into hair, socks or trim | a magenta marker on unpainted surface | the backend's default context; never a hue-coded marker |
| Wrong colours carried across: a side pocket's orange on the back of the shorts | `--prior ''`: the nearest painted colour as context | `--prior self`, or `--prior PATH` to a texture on the same UVs |
| Neutral greys turned **olive** or tinted | the prior matched per channel | the shipped one-gain match (`painting.md` §5); do not swap in a per-channel fit |
| A **green fringe** on edges | key bleed; despill switched off because the concept views contain key-green | if the subject is not green, check the concept views for a green background or rim; a green subject wants another key |
| A pale, washed-out figure; `bg_dev` over 40 | the model washed out the whole image | rejected by the background gate; the next seed usually returns a saturated key |
| A strap or flap colour smeared onto the body | the strap drawn a few pixels off | the 6 px outline band keeps it out; check the view was not accepted with `edge_p90` near the limit |
| The face is soft or blurry | painted at full-body scale only | `--detail head` (three close-ups that win the refine test) |
| Shoes in the skin's or sock's colour, a sock stripe in the wrong place | painted at full-body scale only: a shoe is a few dozen pixels there | `--detail head,feet` (`projection.md` §7): three close-ups on the feet, picture 2 alternating the front drawing and its cut to the feet |
| One part in a colour no concept view has (a pink braid on a blue coat), accepted | `off_palette` is a reading on characters (sheen) | the blob gate (`--max-off-blob`, `gates.md` §2) refuses it; the next seed paints it again. The flagged pixels are in `views/<name>_s<seed>_offpal.png` |
| A hand's first views refused one after another; the outputs grey clay or only the glove painted | the model hands back the clay guide for some framings (a mirrored pose more often), whatever the sheet or the side named in the prompt | grey left as given is not projected and not counted off palette; a grey return is refused `clay` (`gates.md` §2); the loop moves to the next camera. Fingers re-shaded to a dark grey the glove also has still count as painted on a clay guide and match the palette (`gates.md` §2): look for grey fingertips in `turntable.png` |
| The back a different shade or carrying the front's details | the back three-quarter views paint most of the back at a low weight, often from the sheet | a back anchor repaints what only oblique cameras painted (`painting.md` §3, `repaint_texels`); check the back in `turntable.png` |
| Crevices (under a collar, between fingers) in the dull image-to-3D colours | no view painted them; they keep the prior | the prior recolour moves the prior colours that map clearly to one painted colour (`painting.md` §5, `recolour` in `report.json`); the rest keep the brightness-matched prior |
| A good front repainted dull by later views | refine off | `--refine 1.5` (default); `0` blends every view |
| Visible seams between views; `seam_delta` high | colour match skipped or off | check `match: skipped` in the views (that view painted different content there) and `--no-match` in `settings`; a seam the turntable still shows: rerun without that camera in `--anchors` |

## Cameras

| Symptom | Cause | Fix |
|---|---|---|
| Side views rejected on IoU | a narrow side silhouette scores low IoU for a small shift | read `edge_p90`: under 24 means the drawing fits; `--min-iou 0.87` for that subject |
| Low-angle or top-down views rejected | the model redraws steep views at eye level | keep `--pitch-range -40 50`; the bottom stays on the prior |
| Zoomed views of a thin prop come back unrecognisable | a crop of a thin shape has no recognisable outline | zoom is automatic only when the smallest extent is at least 15 % of the largest, and for objects only up to ±30° pitch; for a borderline prop pass `--no-zoom` |
| A thin prop (strings, a frame with holes) fails IoU around the holes | holes too small for the 6 px band and the mask opening | `--min-iou 0.85`; keep `--max-edge` |
| A flat prop (a shield, a board) keeps the wrong colours on one face: the image-to-3D texture's, or the other face's emblem | after the first view every view is a context render, and the model keeps what the prior shows there; `--prior ''` shows the other face's colours (the nearest painted texels lie through the slab) | paint the wrong face first, as a clay render: `--anchors 180:0,0:0,45:0,315:0,135:0,225:0,90:0,270:0 --no-zoom` for a wrong back (a thin prop over 15 % thick still zooms without `--no-zoom`) |
| One camera keeps failing all tries | the model cannot read that view (a narrow edge-on side, a crevice) | it is logged `rejected` and the loop moves on; if it is an anchor, drop it from `--anchors` and let NBV find a nearby angle |
| Inside of a double-shell mesh painted, or stays dark | the inner shell faces inward | the 75° facing cut excludes most of it; what passes the depth tolerance or shows through a cuff from a direction or two is left out of seeable and takes the colour of the outer sheet behind it (`projection.md` §6) |

## The loop

| Symptom | Cause | Fix |
|---|---|---|
| Coverage stops early, well under the target | `--max-views` reached (rejections count), 3 next-best views rejected in a row once past the coverage floor (a part: its `--target`), 3 next-best views in a row with nothing unpainted, or the next view adds under `--min-gain 0.003` — `stop` in `report.json` says which | read the last views' `fails` and their `tries`; fix what rejects them, then `--resume` with a larger `--max-views` |
| Views that look right are rejected for `drift`, one after another | the first view came back off the concept (a darker skin, another hair colour) and correct views disagree with it — typical of a run painted from single views (`sheet` null in `report.json`) | pass `--sheet`, or leave it out and let the loop compose one from the concept views (`painting.md` §3); repaint the whole run — the first view is the anchor every later view is measured against |
| A `nearest` try comes back larger and a few pixels off (`scale` at a search limit, `iou_after` under `--min-iou`) | the model redrew the single concept view at its own framing | the nearest view already goes in fitted to the guide's silhouette box (`views/<name>_ref_nearest.png`); after a failed outline the next try uses the sheet, on a back camera too — keep `--ref sheet` |
| Feet detail passes rejected, `edge_p90` 200+ | on a chibi Qwen redraws a close-up of the feet as a whole small figure | the gates refuse it and the full-body paint stays; leave `feet` out of `--detail` on a chibi. P-H3 keeps the close-up's framing but often hands the pass back unchanged (the `unchanged` row above) |
| Head detail passes rejected, `edge_p90` 50–200 | the model redrew the head larger and higher than the render, or drew the whole figure | the tries alternate the front drawing and its head cut (`views/detail_ref_head.png`); for a hard face `--detail-tries 8`; a face with a seam down the middle in `turntable.png` means every pass failed |
| Coverage stops low and it is not clear why | — | `unpainted.causes` in `report.json` splits the seeable unpainted texels: `never_seen` (no used or rejected camera saw them: a pitch or view budget question), `rejected_only` (fix what rejects those cameras), `outside_drawing` (the drawing misses that surface), `outline_band` (near where the drawing's outline and the render's disagree), `edge_ramp` (silhouette and depth-step pixels). A hand part also gets `coverage_plane`: the same past its wrist plane, without the forearm stub the sleeve hides |
| Thin parts (a frame, strings, straps) stay on the prior | they are a few pixels wide on screen, all edge | unpainted texels already take a narrow 0.5–2 px edge ramp (`projection.md` §3); check `coverage_screen` and the turntable before adding views |
| A hand's coverage stops low with the next-best views used up | the inner shell seen through the cuff or wrist opening | it is left out of seeable (`projection.md` §6); `coverage_seeable_all` gives the old count |
| Coverage stays near 0.7–0.8 on a prop | bottoms and inner faces are outside the pitch band or behind other surface | expected; they keep the matched prior. Check `coverage.png`: dark grey = seeable unpainted |
| The run stopped (network, server restart) | — | rerun the same command with `--resume`; `state.npz` and `report.json` carry the used cameras |
| Exit 3, `no view was painted` or `paint server error` | no `--server` / `COMFYUI_SERVER_URL`, the server is down, or a model file name is wrong (`errors` in `report.json`) | fix the server or `--models`, then rerun; views that fail with no output count as rejections, so three in a row stop the run |
| `no prior texture found` | the GLB has no base-colour image | expected for a white mesh; context falls back to the nearest painted colour, and the painted GLB gets a new base-colour texture |
| A black slab or sheet in the mesh shows up in every view | the four views went into Pixal3D multi-view with their backgrounds | regenerate the mesh after `four_view_background_removal_api.json` (`pipeline.md` §3) |
| The GPU stays busy after the run | the model left loaded (`--keep-loaded` between views) | `/free` once the queue is empty (`pipeline.md` §6) |
