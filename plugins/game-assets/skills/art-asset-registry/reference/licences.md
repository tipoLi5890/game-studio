# Licences and the sales territory

Some models may be used commercially only outside certain countries. An asset made with one
carries that limit, and so does everything made from it: a clip solved from a generated video, a
mesh rigged from it. The ledger records the limit on the asset that brought it in, and `check`
follows `parent` and `depends-on` links to find it again downstream. Where the game is sold is
written once, in `ART_DIRECTION.md`.

## The `licence` object

```json
"licence": {"source": "minimax-h3-local", "id": "runner-run-take-2",
            "territory": {"excludes": ["US", "EU", "UK", "KR"]}}
```

| Key | Req. | Meaning |
|---|---|---|
| `source` | Y | a slug naming the licence the asset was made under; the known ones are below |
| `id` | N | which use of it: a job, a take, an order or a pack, so the terms can be found again |
| `territory` | Y | `"worldwide"`, or `{"excludes": [codes]}` with at least one code |

A code is ISO 3166-1 alpha-2 (`US`, `GB`, `KR`, `JP`), or `EU` for every EU member state. `UK` is
read as `GB` and `EL` as `GR`, since licences write them that way. `licence` is not `license`:
`license` is the string a purchased or third-party file already carries (`purchased:<pack>`,
`cc0`); `licence` says where the asset may be sold. A record may carry both.

Record `licence` on the asset where a model, a service or footage entered the project, and on
anything recorded from a producer that knows its model. A downstream asset made only by the
project's own tools needs none: its `parent` or `depends-on` link carries the limit to it. A
revision recorded without `licence` keeps the previous one.

## The sales territory: one line in `ART_DIRECTION.md`

`check` reads `ART_DIRECTION.md` at the project root (`--root`), the first line outside a code
fence that reads:

```markdown
Sales territory: worldwide
Sales territory: JP, TW, EU
Sales territory: undecided
```

The key is case-insensitive and may be bold or a list item (`- **Sales territory:** JP, TW`).
The value is `worldwide`, a list of codes separated by commas or spaces, or `undecided`.

| Declared | An approved asset whose licence, or an upstream one, excludes a code |
|---|---|
| `worldwide` | ERROR `territory-excluded`: any exclusion blocks it |
| a list of codes | ERROR `territory-excluded` when the exclusions meet the list (`EU` meets `DE`, `DE` meets `EU`, `UK` meets `GB`) |
| `undecided`, or no line, or no file | WARN `territory-undeclared` naming the licence and what it excludes |
| a word that is no code (`Narnia`, `USA`) | WARN `territory-unknown` for the word; the other codes are still checked |

The ERROR applies to approved records only: `approved` is the version the game loads, the ship
status. `status ID approved` and `record --status approved` refuse the same asset (exit 2). A
candidate is never refused for its territory, so work goes on while the territory is undecided.
The message names the chain, e.g. `licence minimax-h3-local via artdirection/clips/runner-run ->
artdirection/motion/runner-run-h3 excludes EU, GB, KR, US`.

To answer "can this ship there?" before deciding, write the candidate line in `ART_DIRECTION.md`,
run `check`, and put the line back.

## Known sources

| `licence.source` | What | `territory` |
|---|---|---|
| `minimax-h3-local` | MiniMax H3 video generated on local open weights under the H3 community licence | `{"excludes": ["US", "EU", "UK", "KR"]}` |
| `fal-h3` | H3 or H3 Max run on fal, under fal's terms | `"worldwide"` |
| `phone-footage` | footage the team shot itself, of performers who agreed to it | `"worldwide"` |
| `auto-rig-pro` | a rig or weights made with Auto-Rig Pro (a paid add-on by Artell, on the user's own licence; its optional AI files are licensed per device and never redistributed: not in a project, a repository, CI or another machine). The rig is the user's | `"worldwide"` |
| `hy-motion` | HY-Motion text-to-motion | `{"excludes": ["EU", "UK", "KR"]}` |
| `p-h3-image-local` | a texture or a view repainted by `mesh-texture-paint` (`paint_loop.py`, the default backend) or redrawn by `comfyui-asset-generation` `part_views.py` / `hand_views.py` with P-H3-Image on local weights. P-H3-Image is built on MiniMax H3 and is under the MiniMax H3 Community License: its rights stop at the excluded territories, and its outputs may not be used there either. A commercial product must display "MiniMax H3" in its user interface; above USD 20 million yearly revenue it needs MiniMax's prior written authorization; an output may not be used to improve another AI model. Its Qwen3-VL-4B text-encoder parts and Qwen3.5-9B prompt upsampler are Apache-2.0 | `{"excludes": ["US", "EU", "UK", "KR"]}` |
| `qwen-image-edit-2511` | a texture or a view repainted the same way with `--backend qwen`: Qwen-Image-Edit-2511 and its Lightning LoRA on local weights, both Apache-2.0. The route for a game sold worldwide or in a territory `p-h3-image-local` excludes | `"worldwide"` |
| `qwen-image-layered` | a scene split into depth layers by `comfyui-asset-generation` `scene_layers.py` with Qwen-Image-Layered on local weights; the model card states Apache 2.0 and names no territory | `"worldwide"` |
| `marigold-v2` | a depth map or a normal map estimated by `comfyui-asset-generation` `depth_map.py` with Marigold v2 on local weights (its LoRAs, VAE decoders and stored conditioning on Qwen-Image-Edit-2509), and a 2D rig whose head turn is weighted by that depth. The weights and the base are Apache-2.0 and name no territory. The upstream card says the depth model was trained on Hypersim and Virtual KITTI 2 and the normal model on Hypersim; the datasets' own terms are CC BY-SA 3.0 for Hypersim and CC BY-NC-SA 3.0 for Virtual KITTI 2 (non-commercial use of the dataset), and the card is silent on them. Whether that reaches the weights or a map made with them is a legal call for the project, not a territory: record the map with this source so the call can be found and revisited. A split run without `--depth` keeps the grouped head turn and uses none of it | `"worldwide"` |
| `birefnet` | a view cut out by BiRefNet (`comfyui-asset-generation`'s four-view background removal and the single-image 3D templates; ComfyUI's core node loads only BiRefNet). The weights are MIT, but their card says they were trained on DIS5K, whose terms allow only non-commercial research or educational use of the dataset, "even after ... processing". Whether that reaches the weights or what they cut out is a legal call for the project, not a territory: record the cut-out with this source so the call can be found and revisited. BEN2 is no way out: its card names DIS5K too | `"worldwide"` |
| `openai-gpt-image` | an image rendered by gpt-image through `codex-visual` (`codex_generate.py`; the model is read from the file's C2PA manifest), or through the Images API (`openai_generate.py`, stage `concept` = `openai`; the record also names the model id). OpenAI's Terms of Use: as between the user and OpenAI, the user owns the Output, and OpenAI assigns its rights in it, if any; the terms name no country where Output may not be used | `"worldwide"` |
| `fal-qwen-image-edit-2511` | a texture or a view repainted with `fal-qwen` (`comfyui-asset-generation` `backend_config.py` stages `texture_repaint`, `part_redraw`): Qwen-Image-Edit-2511, Apache-2.0 weights, run on fal under fal's terms. fal's terms for this output are not checked | unconfirmed: none recorded |
| `fal-h3-image` | a texture repainted with `fal-h3-image`: MiniMax H3-Image run on fal. Not checked: fal's terms, and whether the MiniMax H3 licence's territory exclusion reaches an output made through fal | unconfirmed: none recorded |
| `fal-qwen-image-layered` | a scene split into layers with `fal-qwen-layered`: Qwen-Image-Layered (Apache-2.0) on fal; fal's terms not checked | unconfirmed: none recorded |
| `fal-birefnet` | a view cut out with `fal-birefnet`: BiRefNet on fal; the dataset note of `birefnet` concerns the same weights; fal's terms not checked | unconfirmed: none recorded |
| `fal-trellis-2` | a prop mesh from `fal-trellis2`: TRELLIS.2 (MIT) on fal; fal's terms not checked | unconfirmed: none recorded |
| `fal-tripo` | a character mesh from `fal-tripo-mv`: Tripo's model on fal. Not checked: fal's terms and Tripo's terms for outputs made through fal | unconfirmed: none recorded |
| `fal-music3` | music from `fal-music3`: MiniMax Music 3 on fal. Not checked: fal's terms, and whether the Music3 licence's display and revenue conditions reach an output made through fal | unconfirmed: none recorded |
| `fal-stable-audio-3` | a sound from `fal-stable-audio`: Stable Audio 3 Medium on fal. Not checked: fal's terms, and whether the Stability AI Community License's revenue threshold reaches an output made through fal | unconfirmed: none recorded |
| `tripo-api` | a mesh from Tripo's API (`tripo`, `tripo-mv`), on the user's own Tripo account and plan; the mesh only. Tripo's commercial and territory terms for API output are not checked | unconfirmed: none recorded |
| `meshy-api` | a mesh from Meshy's API (`meshy`, `meshy-mv`), on the user's own Meshy account and plan; the mesh only. Meshy's commercial and territory terms for API output are not checked | unconfirmed: none recorded |

**A row whose territory reads unconfirmed.** The cloud backend stamps its source with no territory,
so `record` refuses the record (`licence.territory: required`) until a person reads the provider's
current terms for that output, writes the territory they name on the record, and updates the row
here (and `terms` in `comfyui-asset-generation` `backend_config.py`). Terms that stay unclear stop the
record; a local backend is the route meanwhile.

Not shippable, so never a `licence.source` on an approved asset: Qwen Image 2.1 is released for
research and evaluation only (non-commercial), and nvdiffrast is non-commercial; `mesh-texture-paint`
uses neither. A repainted texture also carries the licence of the mesh it was painted onto: link it
`depends-on` the generated GLB.

**A repainted texture's source is the paint run's.** `paint_loop.py` writes the backend it painted
with as `licence_source` in its `report.json` (`p-h3-image-local` or `qwen-image-edit-2511`), and its
`gates.json` `record` carries the matching `licence` (source and territory), so `ingest` records it
unchanged. A view redrawn by `part_views.py` / `hand_views.py` names its `licence_source` in the gate
report and the plan's `views.redraw`: record the redrawn views with that source and the row's
`territory` and link the part mesh `depends-on` them, or, when only the mesh is recorded, give the
mesh that `licence`; never a source typed from memory. Repainting an approved texture with the other
backend is a new revision with the new `licence`; `check` then reads the new territory.

**A depth map's source is the depth run's.** `depth_map.py` writes `licence_source` (`marigold-v2`) and the
matching `licence` in `depth.gate.json`. The picture the depth was read from keeps its own source:
link the depth map `depends-on` it.

Before a source here is relied on for a shipped asset, confirm its current licence text still says
the same; if it changed, record the new `territory` on a new revision and run `check`. A source
not in the table: read its licence, write the exclusions it names, and add a row here. Footage of
a person needs that person's written release before it is recorded `worldwide`; without one,
record it as a candidate and do not approve it.

## Worked example: the courier run

The runner's run comes from `humanoid-motion`'s two cameras: a front and a side view of the runner
become a two-view video on local H3 (`licence` `minimax-h3-local`), and the clip is solved from it
onto the contract skeleton (a `depends-on` link to the video, no `licence` of its own). With
`Sales territory: undecided`, `check` warns once per approved clip. When the publisher settles on
`Sales territory: JP, TW`, the warnings go and nothing fails. If it becomes `worldwide`, `check`
fails every clip whose chain reaches the H3 video: regenerate those videos on fal (`fal-h3`,
`worldwide`) from the same reference and prompt, record the new clips, approve them, and
supersede the old ones.
