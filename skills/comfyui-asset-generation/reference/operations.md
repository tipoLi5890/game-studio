# GPU scheduling and model lifetime

## Invariants

1. Keep one running or pending workflow at a time.
2. Poll `/history/{prompt_id}` to a terminal state before the next submission.
3. Same model family: keep it loaded between consecutive known jobs.
4. Different model family: empty queue → `/free` → submit the next job.
5. No known next job: empty queue → `/free`.

The queue is empty only when both `queue_running` and `queue_pending` have length
zero. Never unload while either array contains an item.

```text
P-H3 edit A → wait → P-H3 edit B → wait → empty queue → unload/free
→ H3 FL2VA A → wait → H3 FL2VA B → wait
→ empty queue → unload/free
→ H3 REF2VA A → wait
→ empty queue → unload/free
→ MiniMax Music 3 A → wait → empty queue → unload/free
```

Do not pre-submit a whole batch. Sequential submission prevents a model-family
switch or cleanup from racing the next job.

## Model-family identity

- H3 T2V and I2V use the FL2VA diffusion model and may share one loaded model.
- H3 R2V and multi-frame reference use the REF2VA diffusion model and may share
  one loaded model.
- MiniMax Music 3 and Stable Audio 3 are separate families.
- Common VAE or text-encoder filenames do not make two jobs the same family: the
  diffusion model decides, and the two H3 families stay separate.
- P-H3-Image is the exception the other way: it loads the H3 FL2VA diffusion file,
  but with its own LoRA, text encoder and VAE, so it is its own family. Free before
  switching between it and H3 video, Qwen image edit, Qwen-Image-Layered or 3D. Every
  P-H3 edit of a run (part redraws, a paint loop's views) shares one load; the paint
  scripts' `--backend` picks the family (`paint_loop.py`: `p-h3` default; `part_views.py`
  and the hand redraws: `qwen` default, `p-h3` opt-in).
- Image-to-3D is the one explicit exception. Pixal3D, Pixal3D multi-view and
  TRELLIS.2 share the image encoder and both VAEs and count as one family: run
  them back to back with `--keep-loaded` and no `/free`; a switch costs one
  diffusion-model reload. Call `/free` before leaving for audio or video.

## Recovery

- Queue busy with someone else's job (`Refusing to submit: ComfyUI has a running
  or pending job`): wait for an empty queue. Never work around it — no
  interrupt, no queue clearing, no `/free`, no second submission.
- Validation failure: correct the graph once or report the missing model.
- Runtime failure: wait for the queue to settle, then unload unless a same-model
  retry was explicitly chosen.
- Lost WebSocket: use `/history` and `/queue` as authoritative polling sources.
- `/free` can return before VRAM telemetry settles. Read `/system_stats` once more;
  do not loop indefinitely for a particular free-VRAM value.
