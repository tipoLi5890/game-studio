# Painting one view — the graphs, the prompts, the references, the context

One paint call turns one guide render into one painted view. Everything here is what goes **into**
that call; what happens to its output is `gates.md` (accept or reject) and `projection.md` (into
the texture).

`paint_loop.py --backend` picks the edit model: **`p-h3`** (P-H3-Image, the default; §1a) or
**`qwen`** (Qwen-Image-Edit-2511; §1b). The two take different prompts (§2), reference lists
(§3) and default contexts (§5: P-H3 flat grey, Qwen the prior), and carry different licences (§8): P-H3's excludes the US, the EU, the UK and South Korea, so
a game sold there, or worldwide, paints with `--backend qwen`. `report.json` names the backend, its
model files and its `licence_source`; `gates.json` carries the licence into the ledger.

## 1a. The P-H3 graph (`--backend p-h3`)

`scripts/ph3_paint.py` builds it; `templates/p_h3_image_view_paint_api.json` is the same graph with
one reference, for a manual run through `comfyui-asset-generation`'s client: `40.image` the guide,
`41.image` the reference (a second reference: a `LoadImage` `42` wired to `9`'s `images.image_3`),
`9.prompt` the whole text (keep its `Aspect ratio: 1:1\nRequest: ` head before the prompt),
`12.noise_seed` the seed.

| Role | Default file (`--models` overrides; see §7) |
|---|---|
| `unet` | `minimax_h3_fl2va_pruned_int8_convrot.safetensors` |
| `lora` | `p-h3-image_lora_bf16.safetensors`, strength 1.0 |
| `clip` | `p-h3-image_text_encoder_int8_convrot.safetensors` (type `minimax`) |
| `vae` | `p-h3-image_vae_int8_convrot.safetensors` |
| `upsampler` | `p-h3-image_prompt_upsampler_w4a8.safetensors` (type `minimax`; only with `--upsample`) |

The chain: `UNETLoader` → `LoraLoaderModelOnly` → `MiniMaxH3SigmaShift` (video and audio shift
**1.0**) → `BasicGuider` (one conditioning, no negative). `PH3ImageConditioning` takes the text
encoder, the VAE, the prompt as `Aspect ratio: 1:1\nRequest: <prompt>`, width and height **0** (the
guide's own size) and the images as `images.image_1` (the guide) and `images.image_2`, `image_3`
(the references); its second output is the latent. `SamplerCustomAdvanced`: `RandomNoise` (the
seed), `KSamplerSelect` **er_sde**, `ManualSigmas` **8 steps**
(`1.0, 0.984753, 0.967905, 0.951688, 0.925372, 0.881923, 0.810083, 0.528718, 0.0`), then
`VAEDecode` and `SaveImage`. With `--upsample` a second `CLIPLoader` loads the upsampler and
`TextGenerateV2` (sampling off, `max_length` 1536, thinking on, the default template, `mtp` auto,
the same images as `images.image1`, `image2`, …) rewrites the request before the conditioning reads it.

Why each choice holds:

- **The guide is image 1, the references follow.** The output keeps image 1's pixel layout, so
  `align_painted` registers it with a few pixels of shift. The loop passes one or two references
  (§3); the `<Picture N>` tags in the prompt name them in that order.
- **Width and height 0** take the guide's size: keep `--size 1024`. A larger guide adds time, not
  registration.
- **The upsampler is off by default.** It slows every call, and it can rewrite a steep view's
  request into a front pose that the outline gate then refuses.
- Upload names carry a content hash (`mtp_guide_<sha10>.png`, `mtp_ref0_<sha10>.png`), as for Qwen.

```bash
python3 scripts/ph3_paint.py views/v05_y135_p+00_guide.png runner_sheet.png try.png \
  --prompt "$(cat prompt.txt)" --seed 42
python3 scripts/ph3_paint.py g.png near.png sheet.png o.png --prompt x --graph-only   # two references
```

## 1b. The Qwen graph (`--backend qwen`)

`scripts/qwen_paint.py` builds the graph; `templates/qwen_image_edit_2511_view_paint_api.json` is
the same graph as a file, for a manual run through `comfyui-asset-generation`'s client: `7.image`
the guide, `8.image` the reference, `9.prompt` the prompt, `14.seed` the seed. The models:

| Role | Default file (`--models` overrides; see §7) |
|---|---|
| `unet` | `qwen_image_edit_2511_int8_convrot.safetensors` |
| `clip` | `qwen_2.5_vl_7b_fp8_scaled.safetensors` (type `qwen_image`) |
| `vae` | `qwen_image_vae.safetensors` |
| `lora` | `Qwen-Image-Edit-2511-Lightning-4steps-V1.0-bf16.safetensors`, strength 1.0 |

The chain: `UNETLoader` → `LoraLoaderModelOnly` → `ModelSamplingAuraFlow` (shift **3.1**) →
`CFGNorm` (strength **1**) → `KSampler`. Both conditionings are `TextEncodeQwenImageEditPlus` with
`image1` = the guide and `image2` = the reference (the negative has an empty prompt), each through
`FluxKontextMultiReferenceLatentMethod` with `index_timestep_zero`. The latent is
`VAEEncode(guide)`. Sampler: **4 steps, cfg 1, euler / simple, denoise 1.0**, seed per try.

Why each choice holds:

- **Exactly two images — the Qwen rule.** Picture 1 is the canvas whose layout is kept; picture 2
  is the one reference. Add a third image (say the sheet and a single view together) and Qwen leaves
  the guide almost unpainted. (P-H3 takes a third, §1a.)
- **The guide at 1024 × 1024** (`paint_loop.py --size 1024`) and its own VAE encoding as the latent:
  the output keeps the guide's pixel layout, which is what lets `align_painted` register it with a
  few pixels of shift instead of a search.
- **Lightning, 4 steps.** The base model at 20 steps without the LoRA comes back ghostly.
- **Denoise stays 1.0.** Below 1 the sampler returns the guide unchanged — no paint at all.
- Upload names carry a content hash (`mtp_guide_<sha10>.png`): the server serves the first file
  it saw under a name, so a reused name would paint a stale guide.

Run one call by hand to inspect a view:

```bash
python3 scripts/qwen_paint.py views/v03_y090_p+00_guide.png concept/left.png try.png \
  --prompt "$(cat prompt.txt)" --seed 42
python3 scripts/qwen_paint.py g.png r.png o.png --prompt x --graph-only    # print the API graph
```

## 2. The prompts

**P-H3** gets one sentence, the pictures tagged:

> Edit <Picture 1>: paint {what} of a {subject}, seen from the {label}, as the {subject} in
> <Picture 2>{extra}, keeping its exact silhouette, pose, size and position and the pure green
> background.

`{what}`: the first view "this grey clay 3D render", a context view "this partly coloured 3D
render" (`--context flat`, the P-H3 default, and `clay|magenta`; `--context fill`: "this roughly
coloured 3D render"), a detail pass "this close-up 3D render". `{extra}` only with a second reference: ", using <Picture 3> for the colours
of its other sides" (a main view), ", using <Picture 3> for the whole {subject}" (a detail pass).
The long "Picture 1 is …" prompts below, given to P-H3 with two references, drift toward the front
on a back view; the one sentence does not. The courier runner seen from the back three-quarter,
after a failed outline:

```text
Edit <Picture 1>: paint this partly coloured 3D render of a courier runner, seen from the back
three-quarter, as the courier runner in <Picture 2>, using <Picture 3> for the colours of its other
sides, keeping its exact silhouette, pose, size and position and the pure green background.
```

**Qwen** gets three live prompts; `paint_loop.py` picks one per view: **first** (nothing painted yet), **context** (every later view
of the main loop) and **detail** (the head passes). Placeholders: `{subject}` from `--subject`
(default: the `--kind`), `{label}` from the camera, `{refdesc}` from the reference, `{details}`
from the kind.

**First** — the front anchor, a plain clay render on `#00FF00`:

> Picture 1 is a grey clay 3D render of a {subject} on a pure green background, seen from the
> {label}. Picture 2 is {refdesc}. Paint the clay {subject} in Picture 1 as this {subject}: the
> same {details} as in Picture 2. Keep the exact pose, silhouette, size and position of Picture 1,
> pixel for pixel; only add colour and surface detail. Flat even lighting with no cast shadows and
> no highlights. Keep the pure green background. Draw only this one {subject}, no other views or
> copies.

**Context** — what is painted so far in colour, the rest shown with the prior (§5):

> Picture 1 is a 3D render of a {subject} on a pure green background, seen from the {label}.
> Parts of it are only rough colour blocks without the right details. Picture 2 is {refdesc}.
> Repaint the {subject} in Picture 1 so it matches Picture 2 everywhere: the same {details}, in
> the right places for this view. Keep the well-painted areas, and the exact pose, silhouette,
> size and position of Picture 1, pixel for pixel. Flat even lighting with no cast shadows and no
> highlights. Keep the pure green background. Draw only this one {subject}, no other views or
> copies.

**Detail** — a close-up of already coloured surface:

> Picture 1 is a close-up 3D render of part of a coloured {subject} on a pure green background,
> seen from the {label}. Picture 2 is {refdesc}. Repaint Picture 1 with clean, sharp detail so it
> matches the {subject} in Picture 2: the same {details}. Keep the colours already there, and the
> exact silhouette, size and position of Picture 1, pixel for pixel. Flat even lighting with no
> cast shadows and no highlights. Keep the pure green background.

`{details}`: `character` → "face, hair, outfit, colours, materials and details"; `object` →
"colours, materials, markings and details". Pick `--subject` as the noun a reader would use —
`"courier runner"`, `"courier backpack"` — not a file name.

`{label}` comes from the yaw: within 22.5° of 0 "front", then "front three-quarter", "side"
(67.5–112.5°), "back three-quarter", "back"; pitch over 30° adds ", looking down from above",
under −30° ", looking up from below"; a zoomed camera is prefixed "close-up of part of it, ".

A fourth template, the **grey-marker context prompt**, runs only with `--context flat|clay|magenta`
(§5: on Qwen, not its default): "Picture 1 is a partly coloured 3D render … The {grey} areas are not painted yet …
Paint the {grey} areas so they match the {subject} in Picture 2 and continue the existing colours
smoothly. Keep the already coloured areas …".

Worked example, the courier backpack at yaw 90:

```text
Picture 1 is a 3D render of a courier backpack on a pure green background, seen from the side.
Parts of it are only rough colour blocks without the right details. Picture 2 is a turnaround
sheet of that courier backpack (front, left, back and right views). Repaint the courier backpack
in Picture 1 so it matches Picture 2 everywhere: the same colours, materials, markings and
details, in the right places for this view. ...
```

## 3. The reference — sheet first, nearest view as the fallback

Each try's reference goes into `report.json` as a label: `sheet`, `nearest`, `nearest+sheet`
(picture 2 the fitted view, picture 3 the sheet), `front`, `front_head`, `front_head+front`.

| Camera | P-H3: first try | P-H3: after a failed outline | Qwen: first / fallback |
|---|---|---|---|
| a main view | `sheet` | `nearest+sheet` | `sheet` / `nearest` |
| an unzoomed back camera (within 45° of the back, 15° of level) | `nearest` (the back view, fitted) | `nearest+sheet` | `nearest` / `sheet` |
| `--ref nearest` | `nearest` | `nearest+sheet` | `nearest` / `sheet` |
| a detail pass (`--detail`) | `front_<region>` (the cut) | alternating with `front_<region>+front` | `front`, alternating with `front_<region>` |

The rule that moves between them is the same for both backends: after a try that failed only
other gates the first reference comes back with the next seed; after one that failed IoU or the
outline the fallback is tried, then the first again. Detail passes alternate try by try. The
reasons below hold for both models; where P-H3 differs, it is said.

| `{refdesc}` | Picture 2 |
|---|---|
| "a turnaround sheet of that {subject} (front, left, back and right views)" | `--sheet`, the whole 4:1 sheet; without `--sheet`, one composed from the concept views |
| "the concept art of that {subject} seen from the front / back / side" | the concept view nearest the camera's yaw (front 0, left 90, back 180, right 270), scaled and placed onto the guide's silhouette box |
| "concept art of that {subject}" | detail passes: `front.png`, every other try cut to the head; or `--detail-ref` as given |

`--ref sheet` (the default) tries the sheet first, except on a back camera (below). A sheet try that failed only other gates (a
washed-out key, drift, silver) is retried with the sheet and the next seed; one that failed IoU or
the outline distance (a collage, a moved figure) is retried with the nearest view; after a nearest
try the sheet comes back. Each try's reference and failed gates are in `report.json`'s `tries`
(`gates.md` §6). `--ref nearest` starts with the nearest view and switches to the sheet after a try that failed IoU
or the outline, as a back camera does. The two fail in
opposite ways, which is why each is the other's fallback, and why the sheet is the default:

- **The sheet** carries every side's colours, but behind a render seen from the back either model
  often paints the **front** onto it: a face on the back of the head, the front's buttons, the
  breastplate and the shield's emblem. The colours match the concept, so neither the gates nor
  palette ΔE catch it. An unzoomed camera within 45° of the back and 15° of level therefore starts
  with the back concept view, fitted (below), and the sheet is its fallback. A steeper back camera
  keeps the sheet first: the level drawing does not fit its outline (IoU about 0.6) and every try
  of it is refused. Now and then the sheet also makes the model paint a **collage**, several
  small figures side by side. The outline gate catches it (`gates.md` §2). Its layout looks nothing like the guide's, so the model keeps the
  guide's pixel layout: sheet tries register at IoU about 0.99 with no shift or scale.
- **A single view** cannot produce a collage, but the model **redraws that drawing**: its facing
  (a three-quarter render repainted as a straight side) and its framing. A side concept as drawn
  comes back about 3 % larger and a few pixels off (IoU 0.84–0.87 before registration, the scale
  search at its limit), and every already-painted pixel it misses reads as drift. So the nearest
  view goes in **fitted**: scaled so the figure's box matches the guide silhouette's box (one scale,
  the longer side), then a search over a separate x and y scale (0.85–1.15 of that) and a shift
  (±32 px) for the best silhouette IoU, coarse at a quarter of the size and refined at half; on
  black at the guide's size — `views/<name>_ref_nearest.png`, the fit in the view's `ref_fit`. The
  search matters where the drawing's arms, coat or cape spread differently from the mesh: a box fit
  shrinks or shifts the whole figure for them. Fitted, the same seeds still come back several pixels
  off inside the figure: a nearest try that passes projects slightly smeared
  paint, and one that fails mostly fails on drift. That is why a sheet try that failed for another
  reason gets the sheet again. A zoomed camera has no figure box to match; it gets the view as drawn.

**P-H3 and two references.** The fitted single view as picture 2 holds the facing and the framing;
the sheet as picture 3 adds the colours of the sides the view cannot show. That is the fallback for
a main view whose sheet try failed its outline, and the second try of a back camera. A back camera
never starts with the sheet alone: P-H3 paints the front onto a level back render from the sheet
just as Qwen does.

**Without `--sheet`** the loop composes one from the concept views (front, left, back, right, one
scale, side by side on black) and writes it to `views/sheet_composed.png`; `report.json` records
`sheet: composed`. Painting from single views alone is the failure this prevents: the first,
clay view can come back off the concept (a darker skin, a greyer hair than drawn), every later
view that paints the concept right then disagrees with it, and the drift gate rejects one correct
view after another while the redrawn framing adds misregistration on top. Pass the real
sheet when there is one; it keeps the drawing's own spacing and scale.

**The back anchor repaints oblique paint.** By the time the back anchor comes, the back
three-quarter views have painted most of the back at a low weight (`projection.md` §3), often with
the sheet's front colours, and a back with under 2 % unpainted would be skipped. On a back anchor,
the painted texels it sees whose best weight is under 0.5 and that its own weight would replace
under the refine rule show as unpainted: they count for the skip test and the painted share, stay
out of drift and dark-to-light, and take this view's paint instead of blending with the old
(`repaint_texels` in the view's record).

**Detail passes** (`projection.md` §7) alternate too, over `--detail-tries 6` seeds: the front
view, then the same drawing cut to the region as the detail camera frames it — the head: the top
16 % of the figure, centred 2 % of its height lower, 1.3 × its extent (`views/detail_ref_head.png`);
the feet: the bottom 12 %, 1.2 × its extent (`views/detail_ref_feet.png`). That is Qwen's
order; P-H3 starts with the cut alone and alternates it with the cut plus the whole front drawing as
picture 3. The cut alone keeps the close-up's framing but P-H3 often hands it back unchanged
(`gates.md` §2); with the front as picture 3 it often redraws a whole figure, refused on the
outline. A P-H3 detail pass that fails every try leaves the full-body paint. A
`--detail-ref` (a face close-up, say) is used as given on every try. A whole-body drawing behind a
head close-up makes the model redraw the head larger and higher than the render (outline distance
50–200 px) on some subjects; the head cut lands on it there and fails on others (pointed hair redrawn
past the outline gate), so the two alternate. A sheet or a sheet of four heads behind a close-up
gives a collage every time.

```bash
python3 scripts/paint_loop.py runner.glb --concept views/runner --out paint/runner \
  --kind character --detail head --detail-tries 6
```

Every Qwen prompt ends "Draw only this one {subject}, no other views or copies." — it lowers the
collage rate without hurting the single-view case.

## 4. The concept art the reference comes from

`--concept DIR` holds `front.png`, `left.png`, `back.png`, `right.png` on black — the views
`codex-visual`'s `turnaround_to_views.py` cuts from the sheet, one scale for all four. `left.png`
is the subject's **own** left: in that side view the front faces the left image edge. That is the
view yaw 90 sees. A wrong-sided `left.png` gives mirrored straps and pockets on the sides.

## 5. Context: how unpainted surface is shown

After the first view, the guide is a **context render**: painted texels in their colour, the rest
shown in a way the model is asked to repaint. The default follows the backend: **P-H3 gets flat
grey** (`--context flat`), **Qwen the prior** (`--context fill`); `--context` overrides either.
Shown the prior, P-H3 often hands the guide back as it came, the prior still showing, and its next
seed returns the same (refused by `unchanged`, `gates.md` §2); on flat grey it paints, and the clay
and dark-to-light gates refuse the grey it hands back. The rest of this section is the prior, as Qwen
sees it. `--context fill` with `--prior self`
shows the **GLB's own image-to-3D texture** there — the right layout, dull colours — brightness
matched to the painted texels with **one gain and offset for all channels** (gain clipped to
0.6–1.8; applied once more than 2000 texels are painted). `--prior PATH` takes another GLB or an
image on the same UVs; `--prior ''`, or a GLB with no texture, falls back to the nearest painted
colour (mean of four neighbours in 3D). Unpainted specks under 400 px are shown in the nearest
painted colour, so the model sees clean context.

Why Qwen gets a prior and not a marker — each alternative fails in a way that ends up in the texture:

| Shown on unpainted surface | What the model does |
|---|---|
| flat grey (`--context flat`) | reads it as grey material: dark hair comes back silver (P-H3's default all the same: the prior is worse there, see above) |
| shaded clay grey (`--context clay`) | the same |
| magenta (`--context magenta`, as some texturing add-ons do) | bleeds into purple hair, purple socks, anything near that hue |
| nearest painted colour only (`--prior ''`) | spreads wrong colours: a side pocket's orange carried onto the back of the shorts |
| the prior matched per channel | neutral greys turn olive: the fit follows the main colours and tints the rest |
| **the GLB's texture, one brightness gain/offset** | right layout, believable colours to correct; kept |

Because the prior already looks painted, the context prompt asks for a repaint "so it matches
Picture 2 everywhere … keep the well-painted areas" rather than "paint the grey areas".

**Prior recolour, in the finished texture only.** A seeable crevice no view painted would keep the
dull prior. Where texels are both painted and have a prior, the loop learns which painted colour
each prior colour became: prior colours binned in Lab (12 units, a and b scaled up in dark colours),
the painted colours of each bin binned coarser (24); a bin of at least 300 texels maps only when one
painted bin holds 70 % of them, and its unpainted seeable texels then move by that pair's mean
shift. A bin painted several ways (one dull grey under both a sock and a sneaker) keeps the plain
prior. This is not the per-channel prior match in the table above: each bin moves alone, only where
the answer is clear, and never in a context render (the model would read the moved colours as
paint). `report.json` → `recolour`.

## 6. Despill

The background is pure `#00FF00` and a little green bleeds into the figure's edges. When the
concept views contain no key-green hue (green over both red and blue by 25 levels, on under 2 % of
the foreground pixels across the four views), every painted view is despilled before projection:
G is clamped to `max(R, B) + 8` inside the silhouette. A subject that really is green (a green
backpack) is detected and left alone — then pick concept art and a key that differ, as
`codex-visual` → `pick_key.py` does for sprites.

## 7. Model files named differently

The defaults are the file names in §1a and §1b. A server that stores them under other names takes a
JSON map (inline, or a path to a JSON file) on `--models`, on `paint_loop.py` for a run or
`ph3_paint.py` / `qwen_paint.py` for one call. The keys follow the backend: P-H3 `unet`, `lora`,
`clip`, `vae`, `upsampler`; Qwen `unet`, `clip`, `vae`, `lora`. Keys left out keep their default;
an unknown key (a Qwen-only name on a P-H3 run, say) is a usage error (exit 1).

```bash
python3 scripts/paint_loop.py runner.glb --concept views/runner --out paint/runner \
  --models '{"lora": "p-h3-image-lora.safetensors"}'
python3 scripts/paint_loop.py runner.glb --concept views/runner --out paint/runner --backend qwen \
  --models '{"unet": "qwen-edit-2511-int8.safetensors", "lora": "edit-2511-lightning-4step.safetensors"}'
```

Check the names against the server's `/object_info` first (`comfyui-asset-generation` →
`reference/comfyui-api.md`).

## 8. Licences

| Component | Licence | Use here |
|---|---|---|
| P-H3-Image (Pruna AI, on MiniMax H3 FL2VA: the FL2VA model, the P-H3 LoRA and VAE) | MiniMax H3 Community License: not in the US, the EU, the UK or South Korea, outputs included; a commercial product shows "MiniMax H3" in its UI; a licensee over USD 20 M yearly revenue needs MiniMax's written authorization; outputs may not train other models | the default paint model (`--backend p-h3`), `licence_source` `p-h3-image-local` |
| P-H3 text encoder (Qwen3-VL-4B parts) and prompt upsampler (Qwen3.5-9B) | Apache-2.0 | inside the P-H3 graph; the upsampler only with `--upsample` |
| Qwen-Image-Edit-2511 | Apache-2.0 | the worldwide paint model (`--backend qwen`), `licence_source` `qwen-image-edit-2511` |
| Qwen-Image-Edit-2511 Lightning LoRA (4-step) | Apache-2.0 | Qwen's 4-step sampler |
| Qwen Image 2.1 | research / evaluation only, non-commercial | not used; evaluation only |
| nvdiffrast | non-commercial | not used: `mvtex.py` rasterises in numpy |
| StableGen | GPL-3.0 | ideas only, no code |

The territory travels with the texture: `report.json` has `backend` and `licence_source`, and
`gates.json`'s record carries `licence` — `{"source": "p-h3-image-local", "territory": {"excludes":
["US", "EU", "UK", "KR"]}}` or `{"source": "qwen-image-edit-2511", "territory": "worldwide"}` — which
`art-asset-registry` checks against the game's sales territory (`art-asset-registry` → `reference/licences.md`). A
texture painted with P-H3 for a game later sold in one of those territories is repainted with
`--backend qwen`, not relabelled.

The mesh and its prior come from the image-to-3D graph; check each of its components' licences
too (`comfyui-asset-generation` → Boundaries).
