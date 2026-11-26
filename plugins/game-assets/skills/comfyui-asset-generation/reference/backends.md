# Backends: local, cloud or hybrid

One project file decides which backend each generation stage uses. `scripts/backend_config.py` reads
it; every script that generates asks it before the first job, so a flag, the project file and the
built-in default always agree.

```bash
python3 scripts/backend_config.py init              # .game-assets/config.toml, local.toml, .gitignore
python3 scripts/backend_config.py show              # every value and the layer it came from
python3 scripts/backend_config.py resolve texture_repaint --json
python3 scripts/backend_config.py doctor            # server reachable, keys present, territory
```

## Files and precedence

| File | In version control | Holds |
|---|---|---|
| `<project>/.game-assets/config.toml` | yes | `[pipeline] mode`, `[stages]`, `[cloud.<provider>]` (key variable names, models, hosts) |
| `<project>/.game-assets/local.toml` | no (`init` writes the `.gitignore`) | `[comfyui] server_url`, `server_label`, overrides for this machine |
| environment | — | API keys; `GAME_ASSETS_MODE`, `GAME_ASSETS_STAGE_<STAGE>`, `COMFYUI_SERVER_URL`, `GAME_ASSETS_ROOT` |

First wins: the script's flag (`--backend`, `--server`), the environment, `local.toml`, `config.toml`,
the mode preset, the defaults. The server URL is never allowed in `config.toml`; after `local.toml`
the legacy `~/.codex/comfyui-asset-generation/config.json` still supplies it. The project root is the
first folder from the current one up that holds `.game-assets/` (or `GAME_ASSETS_ROOT`). Without
one every stage runs on its default, exactly as before the file existed. An unknown key, a wrong
type or a backend a stage does not have is refused (`backend_config.py` exit 3; a script refuses
before any job), naming the keys that table knows.

## Modes

| `mode` | Stages |
|---|---|
| `local` | every stage's default (the first local backend below) |
| `cloud` | each stage with a cloud backend takes the first one its list names (`openai`, `fal-qwen`, `fal-qwen-layered`, `fal-birefnet`, `tripo-mv`, `fal-trellis2`, `fal-h3`, `fal-music3`, `fal-stable-audio`); `depth` and `layer_fill` stay local (`local_only`) |
| `hybrid` | `mesh_character`, `mesh_prop`, `video`, `music`, `sfx` as in `cloud`; the image stages local |

Any line in `[stages]` overrides the mode for that stage.

## Stages: which backend for which situation

| Stage | Local (the default first) | Cloud counterpart | Use the cloud one when | Run by |
|---|---|---|---|---|
| `concept` | `codex` (`$imagegen`, ChatGPT login, fixed pixel budget) | `openai` (Images API, `[cloud.openai] image_model`) | a real `size`, `quality` or native transparency is needed; no codex login | `codex-visual` `codex_generate.py` / `openai_generate.py` |
| `texture_repaint` | `p-h3` (repaint default), `qwen` | `fal-qwen` (the same Qwen model), `fal-h3-image` (opt-in, not the P-H3 equivalent) | no GPU; `qwen` or `fal-qwen` for a territory `p-h3` excludes | `mesh-texture-paint` `paint_loop.py` |
| `part_redraw` | `qwen` (default), `p-h3` | `fal-qwen` | no GPU | `part_views.py`, `hand_views.py` |
| `layers` | `qwen-layered` | `fal-qwen-layered` | no GPU | `scene_layers.py` |
| `layer_fill` | `qwen-fill` | — local only | — | `layer_split.py fills`, `portrait_rig.py fills` |
| `cutout` | `birefnet` | `fal-birefnet` | no GPU | `part_views.py views` |
| `depth` | `marigold` | — local only (a cloud preview is not numeric depth) | — | `depth_map.py` |
| `mesh_character` | `pixal3d-mv` (multi-view) | `tripo-mv`, `meshy-mv`, `fal-tripo-mv` | the upgrade track: a person pays for a better whole mesh after the demo; `part_views.py generate` refuses a cloud `mesh_character` (under `cloud` and `hybrid` too): set it to `pixal3d-mv` for parts | `part_views.py generate` (local only), `cloud_client.py run mesh_character` |
| `mesh_prop` | `pixal3d`, `trellis2` | `fal-trellis2` (the same TRELLIS.2), `tripo`, `meshy` | a prop or a held item without a GPU; Pixal3D has no cloud counterpart | the image-to-3D templates, `cloud_client.py run mesh_prop` |
| `video` | `h3` | `fal-h3` | a game sold in a territory local H3 excludes (`fal-h3` is recorded `worldwide`); no GPU | `humanoid-motion` `twocam/film.py`, the H3 templates |
| `music` | `music3` | `fal-music3` | no GPU (it needs lyrics: no instrumental field) | `templates/minimax_music3_api.json`, `cloud_client.py run music` |
| `sfx` | `stable-audio` | `fal-stable-audio` | no GPU | `templates/stable_audio3_medium_api.json`, `cloud_client.py run sfx` |

Texture repaint and part redraw are two stages on purpose: their defaults differ. Rigging, retopology,
motion-capture training and perceptual embeddings are not stages: they are always local, and no cloud
rigging service is a route (`game-character-pipeline` → `reference/start-gate.md`). For a stage an agent
runs by hand (3D, music, sound), `resolve <stage> --json` first, then the template it names or, for a
cloud backend, `cloud_client.py run <stage>`. Choosing by resolution or budget is not automatic: a
person picks the stage line.

## Configuration keys

| Key | Values | Where |
|---|---|---|
| `[pipeline] mode` | `local` \| `cloud` \| `hybrid` | `config.toml` |
| `[stages] <stage>` | one backend of the table above; unset follows the mode | `config.toml`, `local.toml`, `GAME_ASSETS_STAGE_<STAGE>` |
| `[comfyui] server_url`, `server_label` | an `http(s)://` address; a machine name | `local.toml` only |
| `[cloud.fal] key_env` | `FAL_KEY` | `config.toml` |
| `[cloud.openai] key_env`, `image_model` | `OPENAI_API_KEY`; `gpt-image-2.5-sunburst` | `config.toml` |
| `[cloud.tripo] key_env`, `host`, `model` | `TRIPO_API_KEY`; `https://openapi.tripo3d.ai`; `v3.1-20260211` | `config.toml` |
| `[cloud.meshy] key_env`, `ai_model` | `MESHY_API_KEY`; `latest` | `config.toml` |

```toml
# .game-assets/config.toml: 3D, video and audio in the cloud, the character on Meshy, props back on the local GPU
[pipeline]
mode = "hybrid"
[stages]
mesh_character = "meshy-mv"
mesh_prop = "trellis2"          # back to local for props
```

## What resolve returns

A `backends/1` object (`schemas/backends-1.json`): `backend`, `provider`, `where` (`local`|`cloud`),
`source` (the layer that chose it), `local_only`, `licence_source` and `territory` (what the record
stamps), `terms` (`recorded`: `art-asset-registry` licences.md records the source and its territory; `unconfirmed`: no territory recorded; `unrecorded`),
`template` or `script`, `endpoint` and `key_env` for a cloud backend, `adapter`, `notes`, `warnings`.
It never holds an address, a host or a key.

A cloud backend whose adapter is not installed (`adapter: "unavailable"`) is refused by the script
before any job, naming the stage's local backends. A backend whose licence excludes part of the
`Sales territory:` in `ART_DIRECTION.md` is a warning naming the backends licensed there; the
approval check in `art-asset-registry` is what refuses.

## Cloud adapters

`scripts/cloud_client.py` runs every cloud backend: one job (submit, poll, download). The scripts above
call it themselves; for a stage run by hand, `run` it:

```bash
python3 scripts/cloud_client.py fields fal-h3 --variant image      # the endpoint's documented fields
python3 scripts/cloud_client.py run video --out clips/walk --input image_url=ref.png \
    --input end_image_url=last.png --set prompt=@prompt.txt --set duration=5 --set resolution=768P
python3 scripts/cloud_client.py run mesh_character --backend tripo-mv --out mesh \
    --input front=front.png --input left=left.png --input back=back.png --input right=right.png
python3 scripts/cloud_client.py run mesh_prop --backend meshy --out prop --input image_url=crate.png
python3 scripts/cloud_client.py run concept --backend openai --out art --set prompt=@prompt.txt --set size=1536x1024
python3 scripts/cloud_client.py run music --out bgm --set prompt="calm harp loop" --set lyrics=@lyrics.txt
```

| Backend | Endpoint | Notes |
|---|---|---|
| `fal-qwen` | `fal-ai/qwen-image-edit-2511` | the guide's size sent as `image_size`; fal's steps and guidance, not the local Lightning 4-step setup; no mask (the local graph has none) |
| `fal-h3-image` | `minimax/h3-image/edit` | opt-in; no seed field; `<Picture N>` sent as `Image N` (its naming); `image_size` `auto` below its area limit |
| `fal-qwen-layered` | `fal-ai/qwen-image-layered` | `scene_layers.py` scales to `--max-size` before sending; the layer order fal returns is taken as back to front |
| `fal-birefnet` | `fal-ai/birefnet/v2` | `part_views.py views` writes its outputs under the template's names |
| `fal-h3` | `minimax/h3/image-to-video` (variant `image`), `text-to-video`, `reference-to-video` | seconds and a resolution, not a frame count; `film.py` reports `film.frames`; multiframe stays local |
| `fal-music3` | `minimax/music-3` | `lyrics` is required; no instrumental field |
| `fal-stable-audio` | `fal-ai/stable-audio-3/medium/text-to-audio` | |
| `fal-trellis2` | `fal-ai/trellis-2` | |
| `fal-tripo-mv` | `tripo3d/h3.1/multiview-to-3d` | front, left, back, right in that order; the mesh only; `quad` (FBX) only when set; `part_views.py generate` refuses it |
| `tripo` | `/v3/generation/image-to-model` | field `input`; each local file uploaded first (`/v3/files`) and sent as its file token; `[cloud.tripo] model`; `quad` only when set (FBX); no cancel: a timed-out task keeps running |
| `tripo-mv` | `/v3/generation/multiview-to-model` | fields `front` (required), `left`, `back`, `right`, two or more |
| `meshy` | `/openapi/v1/image-to-3d` | field `image_url`; `[cloud.meshy] ai_model`; `target_formats` `["glb"]` unless set; a task still pending at the timeout is deleted (refunded), one in progress cannot be stopped |
| `meshy-mv` | `/openapi/v1/multi-image-to-3d` | `image_urls`, 1 to 4, the front first |
| `openai` | `/v1/images/generations` (variant `generate`), `/v1/images/edits` (`edit`: `images`, `mask`) | `[cloud.openai] image_model`; the images come back as `b64_json`; `codex-visual` `openai_generate.py` gives it `codex_generate.py`'s main flags and output keys |

A 3D service is asked for the mesh only, never its rig, skin or animation. Inputs go as base64 data
URIs (fal documents them as accepted and meant for small files, with no REST upload; Meshy and OpenAI
take them up to their own limits) or, for Tripo, as uploaded file tokens; an `https://` URL passes as
it is. Each key goes only to its provider's API; downloads go without it. The report is the ComfyUI
client's shape with `request_id` (the task id) and `endpoint`; its `record` names inputs and outputs
by local path and sha256, texts by `sha256:<12 hex>`, the model by its id, and never holds a key, a
URL or a data URI. Exit 1 is a refusal before any call (an undocumented field, a local stage, no key,
a refused key, no credits); exit 3 a failed or timed-out job.

## Licences

Every cloud backend stamps its own `licence.source` (`resolve` → `licence_source`; rows in
`art-asset-registry` → `reference/licences.md`). Except `fal-h3` and `openai`, their terms are
`unconfirmed` and their `territory` null: before a record is approved, a person reads the provider's
current terms, writes the territory, and the row is updated. `doctor` lists each one as a note.

## Keys

`[cloud.<provider>] key_env` names the environment variable (`FAL_KEY`, `OPENAI_API_KEY`,
`TRIPO_API_KEY`, `MESHY_API_KEY`); a value that looks like a key is refused. `doctor` reports a
missing variable, never its value.
