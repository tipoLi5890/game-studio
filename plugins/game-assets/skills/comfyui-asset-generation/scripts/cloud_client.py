#!/usr/bin/env python3
"""cloud_client.py — the cloud backends of backend_config.py's stages: one job (fal, Tripo, Meshy or OpenAI
Images), waited for and downloaded.

  cloud_client.py run STAGE --out DIR [--backend NAME] [--variant NAME] [--input FIELD=PATH ...]
                  [--set FIELD=VALUE ...] [--timeout-seconds 1800] [--poll-seconds 5] [--job-log PATH]
  cloud_client.py fields BACKEND [--variant NAME]      the endpoint's documented input fields, offline
  cloud_client.py --selftest                            fake fal, Tripo, Meshy and OpenAI on 127.0.0.1, no network

`run` resolves STAGE (backend_config.py: --backend, the project's .game-assets layers, the mode) and refuses a
local backend (run the template `resolve --json` names). --input FIELD=PATH sends a local file (or an https://
URL as it is) into a file field; repeat it for a list field (image_urls, reference_image_urls, images). --set
FIELD=VALUE sets any other documented field: VALUE is @file for text, JSON when it parses, else a string. A
field the endpoint does not document is refused before any call. Variants: fal-h3 image (minimax/h3/image-to-
video, the default: image_url, end_image_url), text (text-to-video) and reference (reference-to-video); openai
generate (/v1/images/generations, the default) and edit (/v1/images/edits: images, mask); every other backend
has one endpoint.

Tripo (tripo: /v3/generation/image-to-model, field input; tripo-mv: /v3/generation/multiview-to-model, fields
front, left, back, right, front and one more required): each local file is uploaded first (POST /v3/files,
multipart) and sent as its file_token; the model is [cloud.tripo] model, the host [cloud.tripo] host; the task
is polled at /v3/tasks/<id> (queued, running, success; failed, cancelled, banned and expired fail it) and
output.model_url downloaded. quad is sent only when set (true makes the output FBX). Tripo documents no
cancel: a task past --timeout-seconds is left running. Meshy (meshy: /openapi/v1/image-to-3d, image_url;
meshy-mv: /openapi/v1/multi-image-to-3d, image_urls, 1 to 4, the first the front): inputs as data URIs,
ai_model from [cloud.meshy] ai_model, target_formats ["glb"] unless set; polled at <endpoint>/<id> (PENDING,
IN_PROGRESS, SUCCEEDED; FAILED and CANCELED fail it), every model_urls entry downloaded; a task still PENDING
at the timeout is deleted (Meshy refunds it), one IN_PROGRESS cannot be stopped. OpenAI (openai): one call,
the model [cloud.openai] image_model, the images decoded from data[].b64_json; edit sends its images and
mask as data URLs. Only the mesh is asked of a 3D service: no rig, skin or animation.

The fal queue: POST https://queue.fal.run/<endpoint> with `Authorization: Key <key>`; the status and result
are read from the status_url and response_url that answer names (on the queue's own origin, else refused:
the key is sent nowhere else); IN_QUEUE / IN_PROGRESS are polled until COMPLETED, whose `error` fails the job;
a job past --timeout-seconds is cancelled (its cancel_url). Outputs are downloaded without the key. Inputs go
as base64 data URIs, which fal documents as accepted (and as meant for small files; it documents no REST
upload): a large input makes a large request.

Each key comes from the environment variable [cloud.<provider>] key_env names (FAL_KEY, TRIPO_API_KEY,
MESHY_API_KEY, OPENAI_API_KEY), never from a file or a flag, and is sent only to that provider's own API
(downloads go without it). Nothing printed or recorded holds a key, a URL, a data URI or a prompt: errors are
scrubbed, texts become sha256:<12 hex>, outputs are named by local path and sha256. The report has the
client's shape: request_id (the task id), endpoint, uploads, outputs, output_files, elapsed_seconds, result
(the result's non-file values), arguments, and record (tool, params, inputs, files, licence, verdict) for
art-asset-registry.

Scripts reach an adapter through backend_config.adapter(): ADAPTERS maps each cloud backend to an object with
run(variant, arguments, out_dir), ready(), MODELS and load_models; the image-edit ones (fal-qwen, fal-h3-image)
also have paint(guide, refs, prompt, out_png, ...) and FAMILY (the local backend whose prompts they take).
An error starting "Cloud backend unusable" (no key, a refused key or account, out of credits, the provider
unreachable) cannot be fixed by a retry.

Exit codes: 0 done; 1 usage error, refused configuration or no key; 2 selftest failed; 3 the job failed.
Standard library only.
"""
from __future__ import annotations

import argparse
import base64
import contextlib
import json
import mimetypes
import os
import re
import struct
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import comfy_asset_client as cac  # noqa: E402  (scrub, redact, short_hash, sha256_file, append_job_log)

if __name__ == "__main__":       # backend_config.adapter() hands out this module, not a second copy
    sys.modules.setdefault("cloud_client", sys.modules[__name__])

FAL_QUEUE = "https://queue.fal.run"
ENV_FAL_QUEUE = "GAME_ASSETS_FAL_QUEUE"     # selftests only: a loopback address stands in for the queue
MESHY_API = "https://api.meshy.ai"
OPENAI_API = "https://api.openai.com"
# selftests only: a loopback address stands in for the provider's API (Tripo's host is otherwise [cloud.tripo] host)
ENV_API = {"tripo": "GAME_ASSETS_TRIPO_API", "meshy": "GAME_ASSETS_MESHY_API", "openai": "GAME_ASSETS_OPENAI_API"}
UPLOAD_MAX = {"tripo": 20 * 1024 * 1024, "meshy": 20 * 1024 * 1024}    # bytes per image, as each documents
TASK_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}\Z")
FATAL = "Cloud backend unusable"
LOOPBACK = ("127.0.0.1", "localhost", "[::1]", "::1")
DATA_URI = re.compile(r"data:[\w.+-]+/[\w.+-]+(?:;[\w.+=-]+)*,[A-Za-z0-9+/=%_-]*")

# Field kinds: a file (FILE, FILES: local paths or https URLs, sent as data URIs), free text (TEXT: hashed in
# records), numbers, booleans, a tuple (one of those values), ANY (an enum or an object fal documents loosely).
FILE, FILES, TEXT, INT, NUM, BOOL, ANY = "file", "files", "text", "int", "num", "bool", "any"
SIZES = ("square_hd", "square", "portrait_4_3", "portrait_16_9", "landscape_4_3", "landscape_16_9")
H3_RES = ("480P", "768P", "2K", "4K")
H3_EXPAND = ("disabled", "fast", "balanced", "quality")
H3_ASPECT = ("21:9", "16:9", "4:3", "1:1", "3:4", "9:16")
QUALITY = ("standard", "detailed")

# endpoint -> required fields, documented fields (fal model API pages), the output keys holding files
ENDPOINTS = {
    "fal-ai/qwen-image-edit-2511": {
        "required": ("prompt", "image_urls"),
        "fields": {"prompt": TEXT, "image_urls": FILES, "negative_prompt": TEXT, "image_size": ANY,
                   "num_inference_steps": INT, "guidance_scale": NUM, "seed": INT,
                   "acceleration": ("none", "regular", "high"), "output_format": ("jpeg", "png", "webp"),
                   "num_images": INT, "enable_safety_checker": BOOL},
        "outputs": ("images",)},
    "minimax/h3-image/edit": {
        "required": ("prompt", "image_urls"),
        "fields": {"prompt": TEXT, "image_urls": FILES, "image_size": ANY, "num_images": INT,
                   "output_format": ("jpeg", "png", "webp", "jpg")},
        "outputs": ("images",)},
    "fal-ai/qwen-image-layered": {
        "required": ("image_url",),
        "fields": {"image_url": FILE, "prompt": TEXT, "negative_prompt": TEXT, "num_inference_steps": INT,
                   "guidance_scale": NUM, "seed": INT, "num_layers": INT, "enable_safety_checker": BOOL,
                   "output_format": ("png", "webp"), "acceleration": ("none", "regular", "high")},
        "outputs": ("images",)},
    "fal-ai/birefnet/v2": {
        "required": ("image_url",),
        "fields": {"image_url": FILE, "model": ("General Use (Light)", "General Use (Light 2K)", "General Use (Heavy)",
                                                "Matting", "Portrait", "General Use (Dynamic)"),
                   "operating_resolution": ("1024x1024", "2048x2048", "2304x2304"), "output_mask": BOOL,
                   "refine_foreground": BOOL, "output_format": ("webp", "png", "gif"), "mask_only": BOOL},
        "outputs": ("image", "mask_image")},
    "minimax/h3/image-to-video": {
        "required": ("prompt",),
        "fields": {"prompt": TEXT, "image_url": FILE, "end_image_url": FILE, "duration": INT, "resolution": H3_RES,
                   "seed": INT, "enable_safety_checker": BOOL, "prompt_expansion_mode": H3_EXPAND,
                   "target_audio_url": FILE},
        "outputs": ("video",)},
    "minimax/h3/text-to-video": {
        "required": ("prompt",),
        "fields": {"prompt": TEXT, "duration": INT, "resolution": H3_RES, "seed": INT, "enable_safety_checker": BOOL,
                   "prompt_expansion_mode": H3_EXPAND, "target_audio_url": FILE, "aspect_ratio": H3_ASPECT},
        "outputs": ("video",)},
    "minimax/h3/reference-to-video": {
        "required": ("prompt",),
        "fields": {"prompt": TEXT, "duration": INT, "resolution": H3_RES, "aspect_ratio": ("adaptive",) + H3_ASPECT,
                   "seed": INT, "enable_safety_checker": BOOL, "prompt_expansion_mode": H3_EXPAND,
                   "reference_image_urls": FILES, "reference_video_urls": FILES, "reference_audio_urls": FILES,
                   "target_audio_url": FILE},
        "outputs": ("video",)},
    "minimax/music-3": {
        "required": ("prompt", "lyrics"),
        "fields": {"prompt": TEXT, "lyrics": TEXT, "duration": NUM, "seed": INT, "num_inference_steps": INT,
                   "guidance_scale": NUM, "enable_safety_checker": BOOL},
        "outputs": ("audio",)},
    "fal-ai/stable-audio-3/medium/text-to-audio": {
        "required": ("prompt",),
        "fields": {"prompt": TEXT, "negative_prompt": TEXT, "duration": NUM, "num_inference_steps": INT,
                   "guidance_scale": NUM, "seed": INT, "enable_prompt_expansion": BOOL, "enable_safety_checker": BOOL,
                   "output_format": ("mp3", "wav", "flac", "ogg", "opus", "m4a", "aac"), "bitrate": ANY},
        "outputs": ("audio",)},
    "fal-ai/trellis-2": {
        "required": ("image_url",),
        "fields": {"image_url": FILE, "seed": INT, "resolution": ANY, "texture_size": ANY, "decimation_target": INT,
                   "remesh": BOOL, "remesh_band": NUM, "remesh_project": NUM,
                   **{f"{p}_{k}": NUM for p in ("ss", "shape_slat", "tex_slat")
                      for k in ("guidance_strength", "guidance_rescale", "guidance_interval_start",
                                "guidance_interval_end", "rescale_t")},
                   **{f"{p}_sampling_steps": INT for p in ("ss", "shape_slat", "tex_slat")},
                   "uv_unwrap_angle_threshold_deg": NUM, "uv_unwrap_refine_iterations": INT,
                   "uv_unwrap_global_iterations": INT, "uv_unwrap_smooth_strength": NUM},
        "outputs": ("model_glb",)},
    "tripo3d/h3.1/multiview-to-3d": {
        "required": ("image_urls",),
        "fields": {"image_urls": FILES, "face_limit": INT, "texture": BOOL, "pbr": BOOL, "model_seed": INT,
                   "texture_seed": INT, "texture_quality": QUALITY, "geometry_quality": QUALITY,
                   "texture_alignment": ("original_image", "geometry"), "auto_size": BOOL,
                   "orientation": ("default", "align_image"), "quad": BOOL, "enable_safety_checker": BOOL},
        "outputs": ("model_mesh",)},
}

# Tripo (developers.tripo3d.ai, API v3), Meshy (docs.meshy.ai, openapi v1), OpenAI Images: paths on each API
TRIPO_OPTS = {"texture_alignment": ("original_image", "geometry"), "orientation": ("default", "align_image"),
              "face_limit": INT, "texture": BOOL, "pbr": BOOL, "texture_seed": INT,
              "texture_quality": ("fast", "standard", "detailed", "extreme"),
              "texture_version": ("v3.5-20260815", "v3.0-20250812", "v2.5-20250123"), "delight": BOOL,
              "geometry_quality": ("standard", "detailed"), "auto_size": BOOL, "quad": BOOL, "smart_low_poly": BOOL,
              "generate_parts": BOOL, "compress": ("geometry",), "export_orientation": ("+x", "-x", "-y", "+y"),
              "model_seed": INT, "export_uv": BOOL}
TRIPO_VIEWS = ("front", "left", "back", "right")
MESHY_OPTS = {"should_texture": BOOL, "texture_model": ("meshy-7", "meshy-n1", "meshy-6-lite", "meshy-6"),
              "enable_pbr": BOOL, "texture_resolution": ("2k", "4k", "8k"), "texture_prompt": TEXT,
              "texture_image_url": FILE, "should_remesh": BOOL, "topology": ("triangle", "quad"),
              "decimation_mode": INT, "save_pre_remeshed_model": BOOL, "target_polycount": INT,
              "pose_mode": ("a-pose", "t-pose"), "image_enhancement": BOOL, "remove_lighting": BOOL,
              "moderation": BOOL, "target_formats": ANY, "auto_size": BOOL, "origin_at": ("bottom", "center"),
              "alpha_thumbnail": BOOL, "multi_view_thumbnails": BOOL}
OPENAI_OPTS = {"prompt": TEXT, "background": ("transparent", "opaque", "auto"), "moderation": ("low", "auto"),
               "n": INT, "output_compression": INT, "output_format": ("png", "webp", "jpeg"),
               "quality": ("low", "medium", "high", "xhigh", "max", "auto"), "size": ANY,
               "complexity": ("low", "medium", "high")}
ENDPOINTS.update({
    "/v3/generation/image-to-model": {
        "required": ("input",), "fields": {"input": FILE, "enable_image_autofix": BOOL, **TRIPO_OPTS},
        "outputs": ("model_url",)},
    "/v3/generation/multiview-to-model": {
        "required": ("front",), "fields": {**{v: FILE for v in TRIPO_VIEWS}, **TRIPO_OPTS},
        "outputs": ("model_url",), "min_files": 2},
    "/openapi/v1/image-to-3d": {
        "required": ("image_url",),
        "fields": {"image_url": FILE, "model_type": ("standard", "smart-topology"),
                   "geometry_resolution": ("standard", "2k", "4k"), **MESHY_OPTS},
        "outputs": ("model_urls",)},
    "/openapi/v1/multi-image-to-3d": {
        "required": ("image_urls",),
        "fields": {"image_urls": FILES, "geometry_resolution": ("standard", "2k"), "texture_image_urls": FILES,
                   **MESHY_OPTS},
        "outputs": ("model_urls",), "max_files": {"image_urls": 4, "texture_image_urls": 4}},
    "/v1/images/generations": {"required": ("prompt",), "fields": dict(OPENAI_OPTS), "outputs": ("data",)},
    "/v1/images/edits": {
        "required": ("prompt", "images"),
        "fields": {**OPENAI_OPTS, "images": FILES, "mask": FILE, "input_fidelity": ("high", "low")},
        "outputs": ("data",), "max_files": {"images": 16}},
})

# backend -> its stage(s) and {variant: endpoint}; the first variant is the default
FAL_BACKENDS = {
    "fal-qwen": {"stages": ("texture_repaint", "part_redraw"), "variants": {"edit": "fal-ai/qwen-image-edit-2511"},
                 "family": "qwen"},
    "fal-h3-image": {"stages": ("texture_repaint",), "variants": {"edit": "minimax/h3-image/edit"}, "family": "p-h3"},
    "fal-qwen-layered": {"stages": ("layers",), "variants": {"layers": "fal-ai/qwen-image-layered"}},
    "fal-birefnet": {"stages": ("cutout",), "variants": {"cutout": "fal-ai/birefnet/v2"}},
    "fal-h3": {"stages": ("video",), "variants": {"image": "minimax/h3/image-to-video",
                                                   "text": "minimax/h3/text-to-video",
                                                   "reference": "minimax/h3/reference-to-video"}},
    "fal-music3": {"stages": ("music",), "variants": {"music": "minimax/music-3"}},
    "fal-stable-audio": {"stages": ("sfx",), "variants": {"sfx": "fal-ai/stable-audio-3/medium/text-to-audio"}},
    "fal-trellis2": {"stages": ("mesh_prop",), "variants": {"mesh": "fal-ai/trellis-2"}},
    "fal-tripo-mv": {"stages": ("mesh_character",), "variants": {"mesh": "tripo3d/h3.1/multiview-to-3d"}},
}
for _spec in FAL_BACKENDS.values():
    _spec["provider"] = "fal"
OTHER_BACKENDS = {
    "tripo": {"provider": "tripo", "stages": ("mesh_prop",), "variants": {"mesh": "/v3/generation/image-to-model"}},
    "tripo-mv": {"provider": "tripo", "stages": ("mesh_character",),
                 "variants": {"mesh": "/v3/generation/multiview-to-model"}},
    "meshy": {"provider": "meshy", "stages": ("mesh_prop",), "variants": {"mesh": "/openapi/v1/image-to-3d"}},
    "meshy-mv": {"provider": "meshy", "stages": ("mesh_character",),
                 "variants": {"mesh": "/openapi/v1/multi-image-to-3d"}},
    "openai": {"provider": "openai", "stages": ("concept",),
               "variants": {"generate": "/v1/images/generations", "edit": "/v1/images/edits"}},
}
BACKENDS = {**FAL_BACKENDS, **OTHER_BACKENDS}
H3_IMAGE_AREA = (655360, 20000000)      # minimax/h3-image/edit: output area in pixels, aspect within 1:3..3:1


class CloudError(RuntimeError):
    """A cloud job that did not give its outputs; the text is scrubbed (no key, URL, data URI or prompt)."""


class UsageError(ValueError):
    """Arguments the endpoint does not document, or a missing required one: refused before any call."""


# ------------------------------------------------------------------------------------------- helpers
def backend_config():
    import backend_config as bc
    return bc


def queue_base(env=None) -> str:
    """The fal queue; GAME_ASSETS_FAL_QUEUE replaces it only with a loopback address (the selftests)."""
    env = os.environ if env is None else env
    over = env.get(ENV_FAL_QUEUE)
    if over and urllib.parse.urlsplit(over).hostname in LOOPBACK:
        return over.rstrip("/")
    return FAL_QUEUE


def load_cfg(env=None, cfg=None):
    if cfg is not None:
        return cfg
    try:
        return backend_config().load("auto", os.environ if env is None else env)
    except backend_config().ConfigError as e:
        raise UsageError(f"invalid .game-assets configuration: {e}") from None


def provider_key(provider: str, env=None, cfg=None) -> tuple:
    """(variable name, key) from [cloud.<provider>] key_env; CloudError (FATAL) when the variable is not set."""
    env = os.environ if env is None else env
    name = load_cfg(env, cfg).data["cloud"][provider]["key_env"]
    key = env.get(name, "").strip()
    if not key:
        raise CloudError(f"{FATAL}: {provider} reads its key from {name}, which is not set")
    return name, key


def fal_key(env=None, cfg=None) -> tuple:
    return provider_key("fal", env, cfg)


def api_base(provider: str, env=None, cfg=None) -> str:
    """The provider's API origin: Tripo's [cloud.tripo] host, Meshy's and OpenAI's own; GAME_ASSETS_<P>_API
    replaces it only with a loopback address (the selftests)."""
    env = os.environ if env is None else env
    over = env.get(ENV_API[provider])
    if over and urllib.parse.urlsplit(over).hostname in LOOPBACK:
        return over.rstrip("/")
    if provider == "tripo":
        return load_cfg(env, cfg).data["cloud"]["tripo"]["host"].rstrip("/")
    return {"meshy": MESHY_API, "openai": OPENAI_API}[provider]


class Cleaner:
    """Scrubs every text that leaves this module: the key, data URIs, URLs, and the request's free texts."""

    def __init__(self, key=None, texts=()):
        self.key = key
        self.texts = sorted({t for t in texts if isinstance(t, str) and len(t) >= 4}, key=len, reverse=True)

    def __call__(self, text) -> str:
        text = str(text)
        if self.key:
            text = text.replace(self.key, "<key>")
        text = DATA_URI.sub("<data>", text)
        text = cac.scrub(text, None)
        return cac.redact(text, self.texts)


def png_size(path: Path):
    """(width, height) of a PNG from its header, else by PIL; None when neither reads it."""
    try:
        with open(path, "rb") as f:
            head = f.read(24)
        if head[:8] == b"\x89PNG\r\n\x1a\n" and head[12:16] == b"IHDR":
            return struct.unpack(">II", head[16:24])
    except OSError:
        return None
    try:
        from PIL import Image
        with Image.open(path) as im:
            return im.size
    except Exception:
        return None


def data_uri(path: Path) -> str:
    mime = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    return f"data:{mime};base64," + base64.b64encode(path.read_bytes()).decode("ascii")


def parse_value(raw: str):
    """--set VALUE: @file text, JSON when it parses, else the string."""
    if raw.startswith("@"):
        try:
            return Path(raw[1:]).read_text(encoding="utf-8").strip("\n")
        except OSError as e:
            raise UsageError(f"--set cannot read {raw[1:]}: {e.strerror}") from None
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return raw


def endpoint_of(backend: str, variant=None) -> tuple:
    """(variant, endpoint) of a cloud backend; UsageError for an unknown backend or variant."""
    spec = BACKENDS.get(backend)
    if spec is None:
        raise UsageError(f"{backend!r} is not a cloud backend: {', '.join(BACKENDS)}")
    variants = spec["variants"]
    variant = variant or next(iter(variants))
    if variant not in variants:
        raise UsageError(f"{backend}: variant {variant!r} is not one of {', '.join(variants)}")
    return variant, variants[variant]


def check_arguments(endpoint: str, arguments: dict) -> None:
    """UsageError for a field the endpoint does not document, a value of the wrong kind, a missing required one."""
    spec = ENDPOINTS[endpoint]
    errs = []
    for k, v in arguments.items():
        kind = spec["fields"].get(k)
        if kind is None:
            errs.append(f"{k} is not a field of {endpoint} (fields: {', '.join(spec['fields'])})")
        elif kind == FILES and not (isinstance(v, list) and v and all(isinstance(x, (str, Path)) for x in v)):
            errs.append(f"{k} takes one or more files")
        elif kind == FILE and not isinstance(v, (str, Path)):
            errs.append(f"{k} takes one file")
        elif kind == TEXT and not isinstance(v, str):
            errs.append(f"{k} takes text")
        elif kind == INT and (isinstance(v, bool) or not isinstance(v, int)):
            errs.append(f"{k} takes a whole number")
        elif kind == NUM and (isinstance(v, bool) or not isinstance(v, (int, float))):
            errs.append(f"{k} takes a number")
        elif kind == BOOL and not isinstance(v, bool):
            errs.append(f"{k} takes true or false")
        elif isinstance(kind, tuple) and v not in kind:
            errs.append(f"{k} is one of {' | '.join(kind)}")
        elif kind == FILES and len(v) > spec.get("max_files", {}).get(k, len(v)):
            errs.append(f"{k} takes at most {spec['max_files'][k]} files")
    errs += [f"{k} is required by {endpoint}" for k in spec["required"] if k not in arguments]
    if spec.get("min_files"):
        n = sum(1 for k, v in arguments.items() if spec["fields"].get(k) == FILE)
        if n < spec["min_files"]:
            errs.append(f"{endpoint} takes at least {spec['min_files']} views ({', '.join(TRIPO_VIEWS)}), got {n}")
    if errs:
        raise UsageError("; ".join(errs))


def inputs_of(endpoint: str, arguments: dict) -> list:
    """[(field, index or None, local Path or URL string)] for every file the arguments name."""
    out = []
    for k, v in arguments.items():
        kind = ENDPOINTS[endpoint]["fields"].get(k)
        if kind == FILE:
            out.append((k, None, v))
        elif kind == FILES:
            out += [(k, i, x) for i, x in enumerate(v)]
    return out


def is_url(value) -> bool:
    return isinstance(value, str) and value.startswith("https://")


def payload(endpoint: str, arguments: dict, upload=None, max_bytes=None) -> tuple:
    """(the JSON body, uploads): local files become data URIs (or what upload(path) returns: a provider's
    file token), an https:// URL goes as it is. A file over max_bytes is refused before any call."""
    body, uploads = {}, []
    fields = ENDPOINTS[endpoint]["fields"]
    for k, v in arguments.items():                  # every file checked before the first upload
        for x in (v if fields[k] == FILES else [v] if fields[k] == FILE else []):
            if is_url(x):
                continue
            p = Path(x)
            if not p.is_file():          # an http:// or other URL is named <url>, never echoed
                raise UsageError(f"{k}: not a file or an https:// URL: {cac.scrub(str(x), None)}")
            if max_bytes and p.stat().st_size > max_bytes:
                raise UsageError(f"{k}: {p.name} is {p.stat().st_size} bytes, over the {max_bytes} the provider takes")

    def send(field, x):
        if is_url(x):
            uploads.append({"field": field, "sent": "url", "url_sha256": cac.short_hash(x)})
            return x
        p = Path(x)
        uploads.append({"field": field, "name": p.name, "path": str(p.resolve()), "sha256": cac.sha256_file(p),
                        "bytes": p.stat().st_size, "sent": "upload" if upload else "data-uri"})
        return upload(p) if upload else data_uri(p)

    for k, v in arguments.items():
        kind = fields[k]
        body[k] = [send(k, x) for x in v] if kind == FILES else send(k, v) if kind == FILE else v
    return body, uploads


def describe(endpoint: str, arguments: dict) -> dict:
    """The arguments as records keep them: a local file by its index in the record's inputs, an https:// URL as
    {"url": sha256:<12 hex>}, free text as sha256:<12 hex>, the rest as is (an ANY value with a URL or whitespace
    in it is hashed too)."""
    fields, out, n = ENDPOINTS[endpoint]["fields"], {}, 0

    def ref(x):
        nonlocal n
        if is_url(x):
            return {"url": cac.short_hash(x)}
        n += 1
        return {"input": n - 1}

    for k, v in arguments.items():
        kind = fields[k]
        if kind == FILE:
            out[k] = ref(v)
        elif kind == FILES:
            out[k] = [ref(x) for x in v]
        elif kind == TEXT:
            out[k] = cac.short_hash(v)
        elif kind == ANY and not isinstance(v, (int, float, bool)) and \
                ("://" in json.dumps(v) or re.search(r"\s", json.dumps(v, separators=(",", ":")))):
            out[k] = cac.short_hash(json.dumps(v, sort_keys=True))
        else:
            out[k] = v
    return out


# ------------------------------------------------------------------------------------------- HTTP
class HttpFail(Exception):
    def __init__(self, code, text):
        super().__init__(f"HTTP {code}")
        self.code, self.text = code, text


def http(method: str, url: str, body=None, key=None, timeout=60.0, *, auth="Key", provider="fal", raw=None,
         ctype=None) -> bytes:
    """One request: a JSON body (or raw bytes of ctype), the key as `Authorization: <auth> <key>`; HttpFail
    for an HTTP error, CloudError (FATAL) when the provider cannot be reached."""
    data = raw if raw is not None else json.dumps(body).encode("utf-8") if body is not None else None
    headers = {"Accept": "application/json"}
    if data is not None:
        headers["Content-Type"] = ctype or "application/json"
    if key:
        headers["Authorization"] = f"{auth} {key}"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read()
    except urllib.error.HTTPError as e:
        try:
            text = e.read().decode("utf-8", "replace")
        except OSError:
            text = ""
        raise HttpFail(e.code, text) from None
    except (urllib.error.URLError, OSError) as e:
        raise CloudError(f"{FATAL}: cannot reach {provider} ({type(getattr(e, 'reason', e)).__name__})") from None


def origin(url: str) -> tuple:
    s = urllib.parse.urlsplit(url)
    return s.scheme, s.netloc


def fetch_file(url: str, dest: Path, timeout=300.0, provider="fal") -> Path:
    """Download one output without the key: a data URI decoded, https://, or http:// on loopback (the selftest)."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    if url.startswith("data:"):
        head, _, data = url.partition(",")
        dest.write_bytes(base64.b64decode(data) if ";base64" in head else urllib.parse.unquote_to_bytes(data))
    else:
        s = urllib.parse.urlsplit(url)
        if not (s.scheme == "https" or (s.scheme == "http" and s.hostname in LOOPBACK)):
            raise CloudError(f"{provider} named an output that is neither https:// nor a data URI")
        try:
            dest.write_bytes(http("GET", url, timeout=timeout, provider=provider))
        except HttpFail as e:
            raise CloudError(f"an output download failed (HTTP {e.code})") from None
    if dest.stat().st_size == 0:
        raise CloudError(f"an output downloaded empty: {dest.name}")
    return dest


def suffix_of(item: dict, url: str) -> str:
    for name in (item.get("file_name"), urllib.parse.urlsplit(url).path if not url.startswith("data:") else None):
        suf = Path(name).suffix.lower() if isinstance(name, str) else ""
        if re.fullmatch(r"\.[a-z0-9]{2,5}", suf):
            return suf
    ct = item.get("content_type") or (url[5:].split(";")[0] if url.startswith("data:") else None)
    return (mimetypes.guess_extension(ct) if ct else None) or ".bin"


def fal_job(endpoint: str, body: dict, key: str, clean: Cleaner, *, timeout=1800.0, poll=5.0, base=None) -> tuple:
    """(result, request_id): submit, poll the status_url fal answers, read its response_url; CloudError otherwise."""
    base = base or queue_base()

    def fail(where, e):
        if e.code in (401, 403):
            return CloudError(f"{FATAL}: fal refused the key (HTTP {e.code}) at {where}")
        detail = clean(e.text)[-400:].strip()
        return CloudError(f"fal {where} failed (HTTP {e.code})" + (f": {detail}" if detail else ""))

    try:
        sub = json.loads(http("POST", f"{base}/{endpoint}", body, key) or b"{}")
    except HttpFail as e:
        raise fail("submit", e) from None
    except json.JSONDecodeError:
        raise CloudError("fal submit answered with no JSON") from None
    rid, status_url, response_url = sub.get("request_id"), sub.get("status_url"), sub.get("response_url")
    cancel_url = sub.get("cancel_url")
    if not (isinstance(status_url, str) and isinstance(response_url, str)):
        raise CloudError("fal submit named no status_url and response_url")
    if {origin(status_url), origin(response_url)} != {origin(base)} or \
            (isinstance(cancel_url, str) and origin(cancel_url) != origin(base)):
        raise CloudError("fal named status or result URLs off the queue's own origin; the key is not sent there")
    deadline = time.monotonic() + timeout
    while True:
        try:
            st = json.loads(http("GET", status_url, key=key) or b"{}")
        except HttpFail as e:
            raise fail("status", e) from None
        except json.JSONDecodeError:
            raise CloudError("fal status answered with no JSON") from None
        state = st.get("status")
        if state == "COMPLETED":
            if st.get("error"):
                kind = st.get("error_type") or "error"
                raise CloudError(f"fal job failed ({clean(kind)}): {clean(st['error'])[-400:]}")
            break
        if state not in ("IN_QUEUE", "IN_PROGRESS"):
            raise CloudError(f"fal status {clean(state)!s} is not IN_QUEUE, IN_PROGRESS or COMPLETED")
        if time.monotonic() > deadline:
            cancelled = "not cancelled"
            if isinstance(cancel_url, str):
                try:
                    http("PUT", cancel_url, key=key, timeout=30)
                    cancelled = "cancel requested"
                except (HttpFail, CloudError):
                    cancelled = "cancel refused"
            raise CloudError(f"fal job {rid} timed out after {timeout:.0f} s ({state}; {cancelled})")
        time.sleep(poll)
    try:
        result = json.loads(http("GET", response_url, key=key) or b"{}")
    except HttpFail as e:
        raise fail("result", e) from None
    except json.JSONDecodeError:
        raise CloudError("fal result answered with no JSON") from None
    if not isinstance(result, dict):
        raise CloudError("fal result is not a JSON object")
    return result, rid


PLAIN = re.compile(r"[A-Za-z0-9_.+:-]{1,40}\Z")


def result_meta(result: dict, files: tuple, clean: Cleaner, plain=()) -> dict:
    """The result's non-file values as records keep them: numbers, booleans and their lists as they are, text
    hashed (a key in plain keeps a short enum-like word as it is: a status, a size)."""
    out = {}
    for k, v in result.items():
        if k in files:
            continue
        if k in plain and isinstance(v, str) and PLAIN.match(v) and v not in clean.texts:
            out[k] = v
        elif v is None or isinstance(v, (bool, int, float)):
            out[k] = v
        elif isinstance(v, list) and all(isinstance(x, (bool, int, float)) for x in v):
            out[k] = v
        elif isinstance(v, dict) and all(isinstance(x, (bool, int, float)) for x in v.values()):
            out[k] = v
        elif isinstance(v, str):
            out[k] = cac.short_hash(v)
    return out


# ------------------------------------------------------------------------------------------- run
def run(backend: str, arguments: dict, out_dir: Path, *, variant=None, stem=None, timeout=1800.0, poll=None,
        env=None, cfg=None, stage=None) -> dict:
    """One fal job of a backend: the arguments checked, the key read, submitted, waited for, every output file
    downloaded into out_dir; the report (the client's shape). UsageError before any call, CloudError after.
    poll: seconds between status reads (None: POLL_SECONDS). A Tripo, Meshy or OpenAI backend: run_provider()."""
    if BACKENDS.get(backend, {}).get("provider", "fal") != "fal":
        return run_provider(backend, arguments, out_dir, variant=variant, stem=stem, timeout=timeout, poll=poll,
                            env=env, cfg=cfg, stage=stage)
    poll = POLL_SECONDS if poll is None else poll
    variant, endpoint = endpoint_of(backend, variant)
    arguments = {k: v for k, v in arguments.items() if v is not None}
    check_arguments(endpoint, arguments)
    _, key = fal_key(env, cfg)
    texts = [v for k, v in arguments.items() if ENDPOINTS[endpoint]["fields"][k] == TEXT]
    clean = Cleaner(key, texts)
    body, uploads = payload(endpoint, arguments)
    started = time.monotonic()
    result, rid = fal_job(endpoint, body, key, clean, timeout=timeout, poll=poll, base=queue_base(env))
    elapsed = round(time.monotonic() - started, 1)
    out_dir = Path(out_dir)
    stem = stem or re.sub(r"[^A-Za-z0-9_-]+", "_", backend)
    outputs = []
    for okey in ENDPOINTS[endpoint]["outputs"]:
        val = result.get(okey)
        items = val if isinstance(val, list) else [val] if isinstance(val, dict) else []
        for i, item in enumerate(items):
            url = item.get("url") if isinstance(item, dict) else None
            if not isinstance(url, str):
                continue
            name = f"{stem}_{okey}" + (f"_{i:02d}" if isinstance(val, list) else "") + suffix_of(item, url)
            outputs.append(str(fetch_file(url, out_dir / name)))
    if not outputs:
        raise CloudError(f"fal job {rid} finished with no output file ({', '.join(ENDPOINTS[endpoint]['outputs'])})")
    files = [{"path": str(Path(p).resolve()), "sha256": cac.sha256_file(Path(p)), "bytes": Path(p).stat().st_size}
             for p in outputs]
    described = describe(endpoint, arguments)
    params = {"backend": backend, "provider": "fal", "endpoint": endpoint, "variant": variant,
              "request_id": rid, "arguments": described}
    record = {"tool": {"skill": "comfyui-asset-generation", "script": "cloud_client.py"}, "params": params,
              "inputs": [{"path": u["path"], "sha256": u["sha256"]} for u in uploads if u["sent"] == "data-uri"],
              "files": files, "verdict": "green"}
    if stage is not None:
        record["licence"] = backend_config().licence_of(stage, backend)
    return {"request_id": rid, "backend": backend, "provider": "fal", "endpoint": endpoint, "variant": variant,
            "uploads": [{k: v for k, v in u.items() if k != "path"} for u in uploads], "outputs": outputs,
            "output_files": files, "elapsed_seconds": elapsed,
            "result": result_meta(result, ENDPOINTS[endpoint]["outputs"], clean), "arguments": described,
            "record": record}


# ------------------------------------------------------------------------------------------- Tripo, Meshy, OpenAI
TRIPO_FAILED = ("failed", "cancelled", "banned", "expired")
MESHY_RUNNING = ("PENDING", "IN_PROGRESS")


def as_json(raw: bytes, provider: str, where: str):
    try:
        return json.loads(raw or b"{}")
    except json.JSONDecodeError:
        raise CloudError(f"{provider} {where} answered with no JSON") from None


def error_detail(text, clean: Cleaner) -> str:
    """What an API error body says (Tripo code, message and suggestion; Meshy message; OpenAI error), scrubbed."""
    try:
        doc = json.loads(text) if text else None
    except (json.JSONDecodeError, TypeError):
        doc = None
    if isinstance(doc, dict):
        err = doc["error"] if isinstance(doc.get("error"), dict) else doc
        parts = [f"code {err['code']}" if k == "code" else str(err[k]) for k in ("code", "message", "suggestion")
                 if err.get(k) not in (None, "")]
        text = "; ".join(parts) or json.dumps(doc)
    return clean(text or "")[-400:].strip()


def api_fail(provider: str, where: str, e: HttpFail, clean: Cleaner, fatal=(401, 403)) -> CloudError:
    detail = error_detail(e.text, clean)
    tail = f": {detail}" if detail else ""
    if e.code in fatal:
        return CloudError(f"{FATAL}: {provider} refused the key or the account (HTTP {e.code}) at {where}{tail}")
    return CloudError(f"{provider} {where} failed (HTTP {e.code}){tail}")


def multipart(field: str, path: Path) -> tuple:
    """(body, content type) of one file part; the file goes as input<suffix>, its local name not sent."""
    boundary = "game-assets-" + os.urandom(12).hex()
    mime = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    head = (f'--{boundary}\r\nContent-Disposition: form-data; name="{field}"; filename="input{path.suffix.lower()}"'
            f"\r\nContent-Type: {mime}\r\n\r\n").encode("ascii")
    return head + path.read_bytes() + f"\r\n--{boundary}--\r\n".encode("ascii"), \
        f"multipart/form-data; boundary={boundary}"


def tripo_data(raw: bytes, where: str, clean: Cleaner) -> dict:
    """The `data` of a Tripo answer; CloudError when its `code` is not 0."""
    doc = as_json(raw, "tripo", where)
    if not isinstance(doc, dict) or doc.get("code") != 0 or not isinstance(doc.get("data"), dict):
        code = doc.get("code") if isinstance(doc, dict) else None
        detail = error_detail(json.dumps(doc), clean) if isinstance(doc, dict) else ""
        raise CloudError(f"tripo {where} answered code {code}" + (f": {detail}" if detail else ""))
    return doc["data"]


def tripo_uploader(base: str, key: str, clean: Cleaner, timeout=300.0):
    """upload(path) -> the file_token Tripo's POST /v3/files answers for it."""
    def upload(p: Path) -> str:
        raw, ctype = multipart("file", p)
        try:
            data = tripo_data(http("POST", f"{base}/v3/files", key=key, timeout=timeout, auth="Bearer",
                                   provider="tripo", raw=raw, ctype=ctype), "upload", clean)
        except HttpFail as e:
            raise api_fail("tripo", "upload", e, clean) from None
        token = data.get("file_token")
        if not (isinstance(token, str) and token):
            raise CloudError("tripo upload answered no file_token")
        return token
    return upload


def tripo_job(base: str, endpoint: str, body: dict, key: str, clean: Cleaner, *, timeout, poll) -> tuple:
    """(the task's data, task_id): create it, poll /v3/tasks/<id> until success; CloudError otherwise."""
    try:
        data = tripo_data(http("POST", base + endpoint, body, key, auth="Bearer", provider="tripo"), "submit", clean)
    except HttpFail as e:
        raise api_fail("tripo", "submit", e, clean) from None
    tid = data.get("task_id")
    if not (isinstance(tid, str) and TASK_ID.match(tid)):
        raise CloudError("tripo submit named no task_id")
    deadline = time.monotonic() + timeout
    while True:
        try:
            task = tripo_data(http("GET", f"{base}/v3/tasks/{tid}", key=key, auth="Bearer", provider="tripo"),
                              "status", clean)
        except HttpFail as e:
            raise api_fail("tripo", "status", e, clean) from None
        state = task.get("status")
        if state == "success":
            return task, tid
        if state in TRIPO_FAILED:
            code, msg = task.get("error_code"), task.get("error_message")
            raise CloudError(f"tripo task failed ({state}" + (f", error_code {code}" if isinstance(code, int) else "")
                             + ")" + (f": {clean(msg)[-400:]}" if msg else ""))
        if time.monotonic() > deadline:       # queued, running, or a state Tripo does not document
            raise CloudError(f"tripo task {tid} timed out after {timeout:.0f} s ({clean(state)}; not cancelled: "
                             "Tripo documents no cancel, so it may still finish and be charged)")
        time.sleep(poll)


def meshy_job(base: str, endpoint: str, body: dict, key: str, clean: Cleaner, *, timeout, poll) -> tuple:
    """(the task object, its id): create it, poll <endpoint>/<id> until SUCCEEDED; CloudError otherwise. A task
    still PENDING at the timeout is deleted (Meshy refunds it); one IN_PROGRESS cannot be stopped."""
    fatal = (401, 402, 403)
    try:
        doc = as_json(http("POST", base + endpoint, body, key, auth="Bearer", provider="meshy"), "meshy", "submit")
    except HttpFail as e:
        raise api_fail("meshy", "submit", e, clean, fatal) from None
    tid = doc.get("result") if isinstance(doc, dict) else None
    if not (isinstance(tid, str) and TASK_ID.match(tid)):
        raise CloudError("meshy submit named no task id (result)")
    url = f"{base}{endpoint}/{tid}"
    deadline = time.monotonic() + timeout
    while True:
        try:
            task = as_json(http("GET", url, key=key, auth="Bearer", provider="meshy"), "meshy", "status")
        except HttpFail as e:
            raise api_fail("meshy", "status", e, clean, fatal) from None
        state = task.get("status") if isinstance(task, dict) else None
        if state == "SUCCEEDED":
            return task, tid
        if state in ("FAILED", "CANCELED"):
            err = task.get("task_error") if isinstance(task.get("task_error"), dict) else {}
            kind = "/".join(clean(err[k]) for k in ("type", "code") if isinstance(err.get(k), str))
            raise CloudError(f"meshy task failed ({state}" + (f", {kind}" if kind else "") + ")"
                             + (f": {clean(err['message'])[-400:]}" if err.get("message") else ""))
        if state not in MESHY_RUNNING:
            raise CloudError(f"meshy status {clean(state)!s} is not PENDING, IN_PROGRESS or SUCCEEDED")
        if time.monotonic() > deadline:
            if state == "PENDING":
                try:
                    http("DELETE", url, key=key, timeout=30, auth="Bearer", provider="meshy")
                    stopped = "deleted while pending, which Meshy refunds"
                except (HttpFail, CloudError):
                    stopped = "delete refused"
            else:
                stopped = "not cancelled: Meshy cannot stop a task in progress"
            raise CloudError(f"meshy task {tid} timed out after {timeout:.0f} s ({state}; {stopped})")
        time.sleep(poll)


def openai_call(base: str, endpoint: str, body: dict, key: str, clean: Cleaner, *, timeout) -> dict:
    """One Images API call (no queue); its answer. Out of quota (429 insufficient_quota) is FATAL, a rate limit not."""
    where = endpoint.rsplit("/", 1)[-1]
    try:
        doc = as_json(http("POST", base + endpoint, body, key, timeout=timeout, auth="Bearer", provider="openai"),
                      "openai", where)
    except HttpFail as e:
        quota = e.code == 429 and "insufficient_quota" in (e.text or "")
        raise api_fail("openai", where, e, clean, (401, 403, 429) if quota else (401, 403)) from None
    if not isinstance(doc, dict) or not isinstance(doc.get("data"), list):
        raise CloudError(f"openai {where} answered no data")
    return doc


def run_provider(backend: str, arguments: dict, out_dir: Path, *, variant=None, stem=None, timeout=1800.0,
                 poll=None, env=None, cfg=None, stage=None) -> dict:
    """One job of a Tripo, Meshy or OpenAI backend, with run()'s contract and report."""
    poll = POLL_SECONDS if poll is None else poll
    env = os.environ if env is None else env
    provider = BACKENDS[backend]["provider"]
    variant, endpoint = endpoint_of(backend, variant)
    arguments = {k: v for k, v in arguments.items() if v is not None}
    check_arguments(endpoint, arguments)
    cfg = load_cfg(env, cfg)
    _, key = provider_key(provider, env, cfg)
    base = api_base(provider, env, cfg)
    pcfg = cfg.data["cloud"][provider]
    texts = [v for k, v in arguments.items() if ENDPOINTS[endpoint]["fields"][k] == TEXT]
    clean = Cleaner(key, texts)
    out_dir = Path(out_dir)
    stem = stem or re.sub(r"[^A-Za-z0-9_-]+", "_", backend)
    started = time.monotonic()
    outputs = []
    if provider == "tripo":
        body, uploads = payload(endpoint, arguments, upload=tripo_uploader(base, key, clean),
                                max_bytes=UPLOAD_MAX["tripo"])
        if endpoint == "/v3/generation/multiview-to-model":
            views = [{v: body.pop(v)} for v in TRIPO_VIEWS if v in body]
            body = {"inputs": views, **body}
        body["model"] = model = pcfg["model"]
        task, rid = tripo_job(base, endpoint, body, key, clean, timeout=timeout, poll=poll)
        out = task.get("output") if isinstance(task.get("output"), dict) else {}
        url = out.get("model_url")
        if not isinstance(url, str):
            raise CloudError(f"tripo task {rid} succeeded with no output.model_url (output keys: "
                             f"{', '.join(sorted(out)) or 'none'})")
        outputs.append(str(fetch_file(url, out_dir / f"{stem}_model{suffix_of({}, url)}", provider="tripo")))
        meta = result_meta({k: v for k, v in task.items() if k != "output"}, (), clean,
                           plain=("status", "type", "task_id"))
    elif provider == "meshy":
        body, uploads = payload(endpoint, arguments, max_bytes=UPLOAD_MAX["meshy"])
        body["ai_model"] = model = pcfg["ai_model"]
        body.setdefault("target_formats", ["glb"])
        task, rid = meshy_job(base, endpoint, body, key, clean, timeout=timeout, poll=poll)
        urls = task.get("model_urls") if isinstance(task.get("model_urls"), dict) else {}
        for fmt, url in sorted(urls.items()):
            if isinstance(url, str) and url:
                name = f"{stem}_model_{re.sub(r'[^a-z0-9_]', '', str(fmt).lower())}{suffix_of({}, url)}"
                outputs.append(str(fetch_file(url, out_dir / name, provider="meshy")))
        meta = result_meta({k: v for k, v in task.items() if not k.endswith("_urls")}, (), clean,
                           plain=("status", "type", "id"))
    else:
        body, uploads = payload(endpoint, arguments)
        if "images" in body:
            body["images"] = [{"image_url": u} for u in body["images"]]
        if "mask" in body:
            body["mask"] = {"image_url": body["mask"]}
        body["model"] = model = pcfg["image_model"]
        doc = openai_call(base, endpoint, body, key, clean, timeout=timeout)
        rid = None
        fmt = body.get("output_format", "png")
        ext = ".jpg" if fmt == "jpeg" else f".{fmt}"
        for i, item in enumerate(doc["data"]):
            b64 = item.get("b64_json") if isinstance(item, dict) else None
            if not (isinstance(b64, str) and b64):
                continue
            dest = out_dir / f"{stem}_image_{i:02d}{ext}"
            dest.parent.mkdir(parents=True, exist_ok=True)
            try:
                dest.write_bytes(base64.b64decode(b64, validate=True))
            except ValueError:
                raise CloudError(f"openai answered an image {i} that is not base64") from None
            if dest.stat().st_size == 0:
                raise CloudError(f"an output decoded empty: {dest.name}")
            outputs.append(str(dest))
        usage = doc.get("usage") if isinstance(doc.get("usage"), dict) else {}
        meta = result_meta({**{k: v for k, v in doc.items() if k not in ("data", "usage")},
                            "usage": {k: v for k, v in usage.items()
                                      if isinstance(v, (int, float)) and not isinstance(v, bool)}},
                           (), clean, plain=("size", "quality", "output_format", "background"))
    elapsed = round(time.monotonic() - started, 1)
    if not outputs:
        raise CloudError(f"{provider} job {rid} finished with no output file")
    files = [{"path": str(Path(p).resolve()), "sha256": cac.sha256_file(Path(p)), "bytes": Path(p).stat().st_size}
             for p in outputs]
    described = describe(endpoint, arguments)
    params = {"backend": backend, "provider": provider, "endpoint": endpoint, "variant": variant, "model": model,
              "request_id": rid, "arguments": described}
    record = {"tool": {"skill": "comfyui-asset-generation", "script": "cloud_client.py"}, "params": params,
              "inputs": [{"path": u["path"], "sha256": u["sha256"]} for u in uploads if u["sent"] != "url"],
              "files": files, "verdict": "green"}
    if stage is not None:
        record["licence"] = backend_config().licence_of(stage, backend)
    return {"request_id": rid, "backend": backend, "provider": provider, "endpoint": endpoint, "variant": variant,
            "model": model, "uploads": [{k: v for k, v in u.items() if k != "path"} for u in uploads],
            "outputs": outputs, "output_files": files, "elapsed_seconds": elapsed, "result": meta,
            "arguments": described, "record": record}


class CloudAdapter:
    """What backend_config.adapter() hands a script for one cloud backend (fal, Tripo, Meshy or OpenAI)."""

    def __init__(self, backend: str):
        self.backend = backend
        self.spec = BACKENDS[backend]
        self.provider = self.spec["provider"]
        self.FAMILY = self.spec.get("family")
        self.MODELS = {"endpoint": endpoint_of(backend)[1]}

    def load_models(self, spec=None) -> dict:
        """--models names a ComfyUI server's model files; a cloud backend has none (ValueError when given)."""
        if spec:
            raise ValueError(f"--models names ComfyUI model files; {self.backend} runs on {self.provider} and takes "
                             "none")
        return dict(self.MODELS)

    def ready(self, env=None) -> str:
        """The key's variable name; CloudError (FATAL) before any job when it is not set."""
        return provider_key(self.provider, env)[0]

    def run(self, variant, arguments, out_dir, **kw) -> dict:
        return run(self.backend, arguments, out_dir, variant=variant, **kw)


FalAdapter = CloudAdapter


class FalEdit(CloudAdapter):
    """fal-qwen and fal-h3-image: the paint call of mesh-texture-paint's qwen_paint / ph3_paint."""

    def paint(self, guide, refs, prompt, out_png, server=None, seed=42, models=None, keep_loaded=True, timeout=900,
              upsample=False) -> dict:
        """One edit: picture 1 the guide, then the references; the output at the guide's own size (its layout
        kept), written to out_png. RuntimeError (CloudError) on any failure. server, keep_loaded and upsample are
        the local backends' and have no meaning here."""
        refs = [refs] if isinstance(refs, (str, Path)) else list(refs)
        if self.FAMILY == "qwen" and len(refs) != 1:
            raise CloudError(f"{self.backend} paints with exactly one reference, got {len(refs)}")
        if not refs:
            raise CloudError(f"{self.backend} takes at least one reference after the guide")
        size = png_size(Path(guide))
        if self.FAMILY == "p-h3":     # minimax/h3-image/edit names its inputs "Image 1, Image 2, ..."
            prompt = re.sub(r"<?Picture (\d+)>?", r"Image \1", prompt)
        args = {"prompt": prompt, "image_urls": [Path(guide), *map(Path, refs)], "output_format": "png"}
        if self.FAMILY == "qwen":
            args["seed"] = int(seed)
            if size:
                args["image_size"] = {"width": size[0], "height": size[1]}
        else:       # minimax/h3-image/edit documents no seed; a custom size only inside its area and aspect limits
            if size and H3_IMAGE_AREA[0] <= size[0] * size[1] <= H3_IMAGE_AREA[1] and 1 / 3 <= size[0] / size[1] <= 3:
                args["image_size"] = {"width": size[0], "height": size[1]}
            else:
                args["image_size"] = "auto"
        out_png = Path(out_png)
        tmp = out_png.parent / f".{out_png.stem}_fal"
        try:
            rep = self.run("edit", args, tmp, stem=out_png.stem, timeout=timeout)
        except UsageError as e:
            raise CloudError(str(e)) from None
        first = Path(rep["outputs"][0])
        out_png.parent.mkdir(parents=True, exist_ok=True)
        os.replace(first, out_png)
        for p in rep["outputs"][1:]:
            Path(p).unlink(missing_ok=True)
        with contextlib.suppress(OSError):
            tmp.rmdir()
        rep["outputs"] = [str(out_png)]
        rep["output_files"] = rep["record"]["files"] = [
            {"path": str(out_png.resolve()), "sha256": cac.sha256_file(out_png), "bytes": out_png.stat().st_size}]
        return rep


POLL_SECONDS = 5.0
ADAPTERS = {name: (FalEdit(name) if spec.get("family") else CloudAdapter(name)) for name, spec in BACKENDS.items()}


# ------------------------------------------------------------------------------------------- CLI
class UsageParser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        self.exit(1, f"{self.prog}: error: {message}\n")


def build_parser():
    ap = UsageParser(prog="cloud_client.py", description=__doc__.split("\n")[0])
    ap.add_argument("--selftest", action="store_true")
    sub = ap.add_subparsers(dest="cmd", parser_class=UsageParser)
    r = sub.add_parser("run")
    r.add_argument("stage")
    r.add_argument("--out", type=Path, required=True)
    r.add_argument("--backend", help="the flag layer: else the project's .game-assets stage, else the mode")
    r.add_argument("--variant", help="fal-h3: image (the default), text or reference; openai: generate or edit")
    r.add_argument("--input", action="append", default=[], metavar="FIELD=PATH")
    r.add_argument("--set", action="append", default=[], metavar="FIELD=VALUE")
    r.add_argument("--timeout-seconds", type=float, default=1800.0)
    r.add_argument("--poll-seconds", type=float, default=POLL_SECONDS)
    r.add_argument("--job-log", type=Path, metavar="PATH")
    r.add_argument("--root", type=Path, help="the project root (else GAME_ASSETS_ROOT, else found from here up)")
    f = sub.add_parser("fields")
    f.add_argument("backend")
    f.add_argument("--variant")
    return ap


def cli_arguments(endpoint: str, inputs: list, sets: list) -> dict:
    args = {}
    fields = ENDPOINTS[endpoint]["fields"]
    for item in inputs:
        k, sep, v = item.partition("=")
        if not sep or not k or not v:
            raise UsageError(f"--input expects FIELD=PATH, got {item.split('=')[0]}=...")
        if fields.get(k) == FILES:
            args.setdefault(k, []).append(v)
        elif fields.get(k) == FILE:
            if k in args:
                raise UsageError(f"--input {k} takes one file")
            args[k] = v
        else:
            raise UsageError(f"--input {k}: not a file field of {endpoint}")
    for item in sets:
        k, sep, v = item.partition("=")
        if not sep or not k:
            raise UsageError("--set expects FIELD=VALUE")
        if fields.get(k) in (FILE, FILES):
            raise UsageError(f"--set {k}: a file field; pass --input {k}=PATH")
        args[k] = parse_value(v)
        if fields.get(k) == TEXT and not isinstance(args[k], str):
            args[k] = v
    return args


def cmd_run(a, env=None) -> int:
    env = os.environ if env is None else env
    bc = backend_config()
    log = {"ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "stage": a.stage}
    try:
        res = bc.require(a.stage, a.backend, root=a.root or "auto", env=env, warn_to=sys.stderr)
        if res["where"] != "cloud":
            raise UsageError(f"{a.stage} resolves to the local backend {res['backend']}: run "
                             f"{res.get('template') or res.get('script')} (backend_config.py resolve {a.stage} --json)")
        if res["backend"] not in BACKENDS:
            raise UsageError(f"{a.stage}: {res['backend']} is a {res['provider']} backend this command does not run")
        variant, endpoint = endpoint_of(res["backend"], a.variant)
        arguments = cli_arguments(endpoint, a.input, a.set)
        cfg = bc.load(a.root or "auto", env)
        rep = run(res["backend"], arguments, a.out, variant=variant, timeout=a.timeout_seconds, poll=a.poll_seconds,
                  env=env, cfg=cfg, stage=a.stage)
    except (UsageError, bc.BackendError) as e:
        print(f"cloud_client: refused: {e}", file=sys.stderr)
        return 1
    except CloudError as e:
        print(f"cloud_client: {e}", file=sys.stderr)
        if a.job_log:
            cac.append_job_log(a.job_log, {**log, "exit_code": 1 if str(e).startswith(FATAL) else 3, "error": str(e)})
        return 1 if str(e).startswith(FATAL) else 3
    print(json.dumps(rep, indent=2))
    if a.job_log:
        cac.append_job_log(a.job_log, {**log, "exit_code": 0, **rep})
    return 0


def main(argv=None, env=None) -> int:
    argv = sys.argv[1:] if argv is None else list(argv)
    if argv in (["--selftest"], ["selftest"]):
        return selftest()
    ap = build_parser()
    a = ap.parse_args(argv)
    if a.selftest:
        return selftest()
    if a.cmd == "fields":
        try:
            variant, endpoint = endpoint_of(a.backend, a.variant)
        except UsageError as e:
            ap.error(str(e))
        spec = ENDPOINTS[endpoint]
        print(json.dumps({"backend": a.backend, "variant": variant, "endpoint": endpoint,
                          "provider": BACKENDS[a.backend]["provider"],
                          "variants": list(BACKENDS[a.backend]["variants"]), "required": list(spec["required"]),
                          "fields": {k: (list(v) if isinstance(v, tuple) else v) for k, v in spec["fields"].items()},
                          "outputs": list(spec["outputs"])}, indent=1))
        return 0
    if a.cmd == "run":
        return cmd_run(a, env)
    ap.error("a command is required: run, fields or --selftest")
    return 1


# ------------------------------------------------------------------------------------------- fake fal
def tiny_png(width: int, height: int, rgba=(40, 160, 90, 255)) -> bytes:
    import zlib
    channels = 4 if len(rgba) == 4 else 3
    row = b"\x00" + bytes(rgba[:channels]) * width
    raw = row * height

    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 6 if channels == 4 else 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")


class FakeFal:
    """A fal queue on 127.0.0.1 for the selftests (this module's and the scripts'). mode: ok, error (COMPLETED
    with an error echoing the key, a data URI, a URL and the prompt), never (stays IN_QUEUE), unauthorized
    (401 at submit), reject (422 echoing the body), offsite (a status_url on another host), result_fail
    (500 at the result). Every request is in .requests (method, path, auth header present, body). .custom maps
    an endpoint to fn(body, put) -> its result, put(name, bytes) giving a file's URL; decode() reads a data URI."""

    def __init__(self, key="fal-selftest-key-0123456789"):
        self.key, self.mode, self.requests, self.jobs, self.colour = key, "ok", [], {}, (40, 160, 90, 255)
        self.custom = {}

    @staticmethod
    def decode(uri: str) -> bytes:
        return base64.b64decode(uri.partition(",")[2])

    def result(self, endpoint, body):
        b = self.base
        size = (64, 64)
        isz = body.get("image_size")
        if isinstance(isz, dict):
            size = (int(isz["width"]), int(isz["height"]))
        files = {}

        def put(name, data):
            files[name] = data
            return f"{b}/files/{name}"

        if endpoint in self.custom:
            return self.custom[endpoint](body, put), files
        if endpoint in ("fal-ai/qwen-image-edit-2511", "minimax/h3-image/edit"):
            return {"images": [{"url": put("edit.png", tiny_png(*size, rgba=self.colour)), "width": size[0],
                                "height": size[1], "content_type": "image/png"}], "seed": body.get("seed", 7),
                    "has_nsfw_concepts": [False], "prompt": body.get("prompt"), "timings": {"inference": 1.0}}, files
        if endpoint == "fal-ai/qwen-image-layered":
            n = int(body.get("num_layers", 4))
            return {"images": [{"url": put(f"layer{i}.png", tiny_png(32, 32, (10 * i, 50, 90, 255 if i == 0 else 128))),
                                "file_name": f"layer{i}.png"} for i in range(n)], "seed": 1}, files
        if endpoint == "fal-ai/birefnet/v2":
            return {"image": {"url": put("fg.png", tiny_png(32, 32, (200, 10, 10, 255)))},
                    "mask_image": {"url": put("mask.png", tiny_png(32, 32, (255, 255, 255, 255)))}}, files
        if endpoint.startswith("minimax/h3/"):
            return {"video": {"url": put("clip.mp4", b"FAKEFRAMES 120\n"), "content_type": "image/png"},
                    "expanded_prompt": None}, files
        if endpoint in ("minimax/music-3", "fal-ai/stable-audio-3/medium/text-to-audio"):
            return {"audio": {"url": put("a.wav", b"RIFF0000WAVEfmt "), "file_name": "a.wav"}, "seed": 3,
                    "duration": 12.5}, files
        if endpoint == "fal-ai/trellis-2":
            return {"model_glb": {"url": put("m.glb", b"glTF\x02\x00\x00\x00"), "file_name": "m.glb"}}, files
        return {"model_mesh": {"url": put("mv.glb", b"glTF\x02\x00\x00\x00"), "file_name": "mv.glb"},
                "model_urls": {"glb": {"url": f"{b}/files/mv.glb"}}, "task_id": "t1"}, files

    def __enter__(self):
        import http.server
        import threading
        fake = self

        class H(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def reply(self, code, doc=None, raw=None, ctype="application/json"):
                data = raw if raw is not None else json.dumps(doc).encode()
                self.send_response(code)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def handle_any(self, method):
                n = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(n) if n else b""
                body = json.loads(raw) if raw else None
                auth = self.headers.get("Authorization")
                path = urllib.parse.urlsplit(self.path).path
                fake.requests.append({"method": method, "path": path, "auth": auth is not None, "body": body})
                if path.startswith("/files/"):
                    data = fake.files.get(path[len("/files/"):])
                    return self.reply(200 if data else 404, raw=data or b"", ctype="application/octet-stream")
                if auth != f"Key {fake.key}":
                    return self.reply(401, {"detail": "bad key"})
                m = re.match(r"^/([^/]+/[^/]+)/requests/([^/]+)(/status|/cancel)?$", path)
                if method == "POST" and not m:
                    endpoint = path.strip("/")
                    if fake.mode == "unauthorized":
                        return self.reply(401, {"detail": "Invalid key"})
                    if fake.mode == "reject":
                        return self.reply(422, {"detail": [{"msg": "bad input", "input": body}]})
                    rid = f"req-{len(fake.jobs) + 1}"
                    app = "/".join(endpoint.split("/")[:2])
                    fake.jobs[rid] = {"endpoint": endpoint, "body": body, "polls": 0}
                    host = "http://198.51.100.7" if fake.mode == "offsite" else fake.base
                    return self.reply(200, {"request_id": rid, "queue_position": 0,
                                            "status_url": f"{host}/{app}/requests/{rid}/status",
                                            "response_url": f"{fake.base}/{app}/requests/{rid}",
                                            "cancel_url": f"{fake.base}/{app}/requests/{rid}/cancel"})
                if not m or m.group(2) not in fake.jobs:
                    return self.reply(404, {"detail": "not found"})
                job = fake.jobs[m.group(2)]
                if m.group(3) == "/cancel" and method == "PUT":
                    job["cancelled"] = True
                    return self.reply(202, {"status": "CANCELLATION_REQUESTED"})
                if m.group(3) == "/status":
                    job["polls"] += 1
                    if fake.mode == "never" or job["polls"] == 1:
                        return self.reply(202, {"status": "IN_QUEUE", "queue_position": 1})
                    if job["polls"] == 2:
                        return self.reply(202, {"status": "IN_PROGRESS", "logs": []})
                    doc = {"status": "COMPLETED", "logs": [], "metrics": {"inference_time": 1.2}}
                    if fake.mode == "error":
                        echo = json.dumps(job["body"])[:300]
                        doc.update(error=f"failed for key {fake.key} at {fake.base}/x with {echo}",
                                   error_type="runner_error")
                    return self.reply(200, doc)
                if fake.mode == "result_fail":
                    return self.reply(500, {"detail": f"boom {fake.key} {fake.base}/secret"})
                res, files = fake.result(job["endpoint"], job["body"])
                fake.files.update(files)
                return self.reply(200, res)

            def do_GET(self):
                self.handle_any("GET")

            def do_POST(self):
                self.handle_any("POST")

            def do_PUT(self):
                self.handle_any("PUT")

        self.files = {}
        self.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.base = f"http://127.0.0.1:{self.srv.server_address[1]}"
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.saved = {k: os.environ.get(k) for k in (ENV_FAL_QUEUE, "FAL_KEY")}
        os.environ[ENV_FAL_QUEUE], os.environ["FAL_KEY"] = self.base, self.key
        global POLL_SECONDS
        self.saved_poll, POLL_SECONDS = POLL_SECONDS, 0.01
        return self

    def __exit__(self, *exc):
        global POLL_SECONDS
        POLL_SECONDS = self.saved_poll
        for k, v in self.saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        self.srv.shutdown()
        self.srv.server_close()
        return False


class FakeCloud:
    """Tripo, Meshy and OpenAI on one 127.0.0.1 server for the selftests (this module's and the scripts'). mode:
    ok, failed (the task fails with a message echoing the key, a URL and the prompt), never (stays queued /
    PENDING), unauthorized (401), credits (Tripo 403, Meshy 402, OpenAI 429 insufficient_quota), reject (400
    echoing the body), bad_code (Tripo answers 200 with code 1004), no_output (Tripo success without a model).
    Every request is in .requests (method, path, auth header present, body or the multipart's size)."""

    KEYS = {"tripo": ("TRIPO_API_KEY", "tsk_selftest_tripo_0123456789"),
            "meshy": ("MESHY_API_KEY", "msy_selftest_meshy_0123456789"),
            "openai": ("OPENAI_API_KEY", "sk-selftest-openai-0123456789")}

    def __init__(self):
        self.mode, self.requests, self.tasks, self.files, self.colour = "ok", [], {}, {}, (200, 120, 40, 255)

    def __enter__(self):
        import http.server
        import threading
        fake = self

        class H(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def reply(self, code, doc=None, raw=None, ctype="application/json"):
                data = raw if raw is not None else json.dumps(doc).encode()
                self.send_response(code)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def handle_any(self, method):
                n = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(n) if n else b""
                ctype = self.headers.get("Content-Type") or ""
                body = json.loads(raw) if raw and ctype.startswith("application/json") else None
                auth = self.headers.get("Authorization")
                path = urllib.parse.urlsplit(self.path).path
                fake.requests.append({"method": method, "path": path, "auth": auth is not None, "body": body,
                                      "multipart": len(raw) if ctype.startswith("multipart/") else None,
                                      "raw": raw if ctype.startswith("multipart/") else None})
                if path.startswith("/files/"):
                    data = fake.files.get(path[len("/files/"):])
                    return self.reply(200 if data else 404, raw=data or b"", ctype="application/octet-stream")
                provider = "tripo" if path.startswith("/v3/") else "meshy" if path.startswith("/openapi/") else "openai"
                if auth != f"Bearer {fake.KEYS[provider][1]}" or fake.mode == "unauthorized":
                    return self.reply(401, {"code": 1002, "message": "Authentication failed", "error": {
                        "message": "Incorrect API key provided", "code": "invalid_api_key"}})
                return getattr(fake, provider)(self, method, path, body)

            def do_GET(self):
                self.handle_any("GET")

            def do_POST(self):
                self.handle_any("POST")

            def do_DELETE(self):
                self.handle_any("DELETE")

        self.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.base = f"http://127.0.0.1:{self.srv.server_address[1]}"
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        names = [*ENV_API.values(), *(k for k, _ in self.KEYS.values())]
        self.saved = {k: os.environ.get(k) for k in names}
        for env_api in ENV_API.values():
            os.environ[env_api] = self.base
        for name, key in self.KEYS.values():
            os.environ[name] = key
        global POLL_SECONDS
        self.saved_poll, POLL_SECONDS = POLL_SECONDS, 0.01
        return self

    def __exit__(self, *exc):
        global POLL_SECONDS
        POLL_SECONDS = self.saved_poll
        for k, v in self.saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        self.srv.shutdown()
        self.srv.server_close()
        return False

    def leak(self, provider, body):
        return f"bad input with key {self.KEYS[provider][1]} at {self.base}/secret: {json.dumps(body)[:300]}"

    def put(self, name, data):
        self.files[name] = data
        return f"{self.base}/files/{name}"

    def tripo(self, h, method, path, body):
        if path == "/v3/files" and method == "POST":
            return h.reply(200, {"code": 0, "data": {"file_token": f"file_tok_{len(self.files) + len(self.tasks)}"}})
        if path.startswith("/v3/generation/") and method == "POST":
            if self.mode == "credits":
                return h.reply(403, {"code": 2010, "message": "Insufficient credits", "suggestion": "Top up"})
            if self.mode == "reject":
                return h.reply(400, {"code": 1004, "message": self.leak("tripo", body)})
            if self.mode == "bad_code":
                return h.reply(200, {"code": 1004, "message": "invalid parameter face_limit"})
            tid = f"tripo-task-{len(self.tasks) + 1}"
            self.tasks[tid] = {"kind": path.rsplit("/", 1)[-1], "body": body, "polls": 0}
            return h.reply(200, {"code": 0, "data": {"task_id": tid}})
        m = re.fullmatch(r"/v3/tasks/([^/]+)", path)
        if m and method == "GET" and m.group(1) in self.tasks:
            t = self.tasks[m.group(1)]
            t["polls"] += 1
            data = {"task_id": m.group(1), "type": t["kind"].replace("-", "_"), "progress": 0, "output": {},
                    "credits_consumed": 30.5}
            if self.mode == "never" or t["polls"] == 1:
                return h.reply(200, {"code": 0, "data": {**data, "status": "queued"}})
            if t["polls"] == 2:
                return h.reply(200, {"code": 0, "data": {**data, "status": "running", "progress": 50}})
            if self.mode == "failed":
                return h.reply(200, {"code": 0, "data": {**data, "status": "failed", "error_code": 2008,
                                                         "error_message": self.leak("tripo", t["body"])}})
            ext = ".fbx" if t["body"].get("quad") else ".glb"
            out = {} if self.mode == "no_output" else {
                "model_url": self.put(f"tripo{len(self.files)}{ext}", b"glTF\x02\x00\x00\x00tripo"),
                "rendered_image_url": self.put("preview.png", tiny_png(8, 8))}
            return h.reply(200, {"code": 0, "data": {**data, "status": "success", "progress": 100, "output": out}})
        return h.reply(404, {"code": 4001, "message": "not found"})

    def meshy(self, h, method, path, body):
        m = re.fullmatch(r"(/openapi/v1/(?:multi-)?image-to-3d)(?:/([^/]+))?", path)
        if not m:
            return h.reply(404, {"message": "not found"})
        if method == "POST" and not m.group(2):
            if self.mode == "credits":
                return h.reply(402, {"message": "Insufficient credits"})
            if self.mode == "reject":
                return h.reply(400, {"message": self.leak("meshy", body)})
            tid = f"018a-meshy-{len(self.tasks) + 1}"
            self.tasks[tid] = {"body": body, "polls": 0}
            return h.reply(202, {"result": tid})
        t = self.tasks.get(m.group(2) or "")
        if t is None:
            return h.reply(404, {"message": "task not found"})
        if method == "DELETE":
            t["deleted"] = True
            return h.reply(200, raw=b"")
        t["polls"] += 1
        doc = {"id": m.group(2), "type": "image-to-3d", "progress": 0, "model_urls": {}, "texture_urls": [],
               "thumbnail_url": f"{self.base}/files/thumb.png", "created_at": 1, "task_error": None}
        if self.mode == "never" or t["polls"] == 1:
            return h.reply(200, {**doc, "status": "PENDING", "preceding_tasks": 2})
        if t["polls"] == 2:
            return h.reply(200, {**doc, "status": "IN_PROGRESS", "progress": 40})
        if self.mode == "failed":
            return h.reply(200, {**doc, "status": "FAILED", "task_error": {
                "type": "invalid_input", "code": "image_too_complex", "message": self.leak("meshy", t["body"])}})
        urls = {f: self.put(f"meshy{len(self.files)}.{f}", b"glTF\x02\x00\x00\x00meshy" if f == "glb" else b"x")
                for f in t["body"].get("target_formats", ["glb"])}
        return h.reply(200, {**doc, "status": "SUCCEEDED", "progress": 100, "model_urls": urls,
                             "consumed_credits": 20})

    def openai(self, h, method, path, body):
        if method != "POST" or path not in ("/v1/images/generations", "/v1/images/edits"):
            return h.reply(404, {"error": {"message": "not found"}})
        if self.mode == "credits":
            return h.reply(429, {"error": {"message": "You exceeded your current quota", "type": "insufficient_quota",
                                           "code": "insufficient_quota"}})
        if self.mode == "reject":
            return h.reply(400, {"error": {"message": self.leak("openai", body), "code": "invalid_value"}})
        size = body.get("size")
        w, ht = (int(x) for x in size.split("x")) if isinstance(size, str) and "x" in size else (64, 64)
        png = base64.b64encode(tiny_png(w, ht, self.colour)).decode("ascii")
        return h.reply(200, {"created": 1764000000, "background": "opaque", "output_format": "png",
                             "quality": "medium", "size": f"{w}x{ht}",
                             "data": [{"b64_json": png} for _ in range(int(body.get("n", 1)))],
                             "usage": {"input_tokens": 50, "output_tokens": 4000, "total_tokens": 4050,
                                       "input_tokens_details": {"image_tokens": 0, "text_tokens": 50}}})


# ------------------------------------------------------------------------------------------- selftest
def selftest() -> int:
    import subprocess
    import tempfile
    checks = {}
    saved = {k: os.environ.pop(k) for k in list(os.environ) if k.startswith("GAME_ASSETS_")}
    saved_key = os.environ.pop("FAL_KEY", None)
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        os.environ["GAME_ASSETS_ROOT"] = str(td / "no-project")       # no project configuration in reach
        try:
            bc = backend_config()
            guide, ref = td / "guide.png", td / "ref.png"
            guide.write_bytes(tiny_png(1024, 1024, (128, 128, 128, 255)))
            ref.write_bytes(tiny_png(48, 32))
            # the table matches backend_config's stages: every cloud backend there has an adapter, endpoint for
            # endpoint and provider for provider, and nothing else has one
            clouds = {b: s for st in bc.STAGES.values() for b, s in st["backends"].items() if s["where"] == "cloud"}
            checks["adapters_cover_cloud_stages"] = set(clouds) == set(ADAPTERS) == set(BACKENDS) and all(
                endpoint_of(b)[1] == s["endpoint"] and BACKENDS[b]["provider"] == s["provider"] == ADAPTERS[b].provider
                and all(st in bc.STAGES and b in bc.STAGES[st]["backends"] for st in BACKENDS[b]["stages"])
                for b, s in clouds.items())
            checks["endpoints_documented"] = all(e in ENDPOINTS for s in FAL_BACKENDS.values() for e in s["variants"].values())
            checks["queue_override_loopback_only"] = queue_base({ENV_FAL_QUEUE: "http://127.0.0.1:9"}) == "http://127.0.0.1:9" \
                and queue_base({ENV_FAL_QUEUE: "https://evil.example"}) == FAL_QUEUE and queue_base({}) == FAL_QUEUE
            try:
                fal_key({})
                checks["no_key_fatal"] = False
            except CloudError as e:
                checks["no_key_fatal"] = str(e).startswith(FATAL) and "FAL_KEY" in str(e)
            refused = []
            for args in ({"prompt": "x", "image_urls": [str(guide)], "strength": 1},
                         {"image_urls": [str(guide)]}, {"prompt": "x", "image_urls": [str(guide)], "seed": "7"},
                         {"prompt": "x", "image_urls": [str(guide)], "acceleration": "max"}):
                try:
                    check_arguments("fal-ai/qwen-image-edit-2511", args)
                except UsageError as e:
                    refused.append(str(e))
            checks["arguments_refused"] = len(refused) == 4 and "strength is not a field" in refused[0] \
                and "prompt is required" in refused[1] and "whole number" in refused[2] and "regular" in refused[3]
            try:
                payload("fal-ai/birefnet/v2", {"image_url": "http://studio-gpu.lan/x.png?token=abc"})
                checks["missing_input_no_url"] = False
            except UsageError as e:
                checks["missing_input_no_url"] = "studio-gpu" not in str(e) and "token" not in str(e)
            checks["multiframe_not_offered"] = set(FAL_BACKENDS["fal-h3"]["variants"]) == {"image", "text", "reference"}

            with FakeFal() as fake:
                # the image edit: submit, two polls, the result, the download without the key; the guide's size kept
                q = ADAPTERS["fal-qwen"]
                out = td / "paint" / "v_s1.png"
                rep = q.paint(guide, [ref], "Picture 1 is a grey clay render; paint it", out, "http://ignored", seed=11)
                sub = [r for r in fake.requests if r["method"] == "POST"]
                body = sub[-1]["body"]
                checks["edit_submit"] = sub[-1]["path"] == "/fal-ai/qwen-image-edit-2511" and body["seed"] == 11 \
                    and body["image_size"] == {"width": 1024, "height": 1024} and len(body["image_urls"]) == 2 \
                    and all(u.startswith("data:image/png;base64,") for u in body["image_urls"]) \
                    and body["output_format"] == "png"
                polls = [r for r in fake.requests if r["path"].endswith("/status")]
                result_gets = [r for r in fake.requests if r["method"] == "GET" and r["path"].endswith("/requests/req-1")]
                checks["edit_polled_given_urls"] = len(polls) == 3 and all(r["auth"] for r in polls) \
                    and all(r["path"] == "/fal-ai/qwen-image-edit-2511/requests/req-1/status" for r in polls) \
                    and len(result_gets) == 1 and result_gets[0]["auth"]
                dl = [r for r in fake.requests if r["path"].startswith("/files/")]
                checks["download_without_key"] = len(dl) == 1 and not dl[0]["auth"]
                checks["edit_output"] = out.is_file() and png_size(out) == (1024, 1024) \
                    and rep["outputs"] == [str(out)] and rep["output_files"][0]["sha256"] == cac.sha256_file(out) \
                    and not (out.parent / ".v_s1_fal").exists() and rep["record"]["files"] == rep["output_files"]
                blob = json.dumps(rep)
                checks["edit_record_clean"] = cac.URL.search(blob) is None and fake.key not in blob \
                    and "data:" not in blob and "grey clay" not in blob \
                    and rep["record"]["params"]["arguments"]["prompt"].startswith("sha256:") \
                    and rep["record"]["params"]["endpoint"] == "fal-ai/qwen-image-edit-2511" \
                    and rep["record"]["inputs"][0]["sha256"] == cac.sha256_file(guide) \
                    and rep["uploads"][0]["sent"] == "data-uri" and "path" not in rep["uploads"][0]
                try:
                    q.paint(guide, [ref, ref], "p", td / "x.png")
                    checks["qwen_one_reference"] = False
                except RuntimeError as e:
                    checks["qwen_one_reference"] = "exactly one reference" in str(e)
                checks["models_none"] = q.load_models(None) == {"endpoint": "fal-ai/qwen-image-edit-2511"} \
                    and q.FAMILY == "qwen" and ADAPTERS["fal-h3-image"].FAMILY == "p-h3"
                try:
                    q.load_models('{"unet": "x"}')
                    checks["models_refused"] = False
                except ValueError:
                    checks["models_refused"] = True
                # P-H3-Image on fal: no seed field, two references, the guide's size when inside the limits
                n0 = len(fake.requests)
                ADAPTERS["fal-h3-image"].paint(guide, [ref, ref], "Edit <Picture 1>", td / "h3.png", seed=5)
                b2 = [r for r in fake.requests[n0:] if r["method"] == "POST"][0]["body"]
                small = td / "small.png"
                small.write_bytes(tiny_png(256, 256))
                ADAPTERS["fal-h3-image"].paint(small, [ref], "Edit <Picture 1>", td / "h3s.png")
                b3 = [r for r in fake.requests if r["method"] == "POST"][-1]["body"]
                checks["h3_image_no_seed"] = "seed" not in b2 and b2["prompt"] == "Edit Image 1" and len(b2["image_urls"]) == 3 \
                    and b2["image_size"] == {"width": 1024, "height": 1024} and b3["image_size"] == "auto" \
                    and [r for r in fake.requests[n0:] if r["method"] == "POST"][0]["path"] == "/minimax/h3-image/edit"

                # every other backend: its endpoint, its outputs downloaded and named
                runs = {}
                for name, variant, args in (
                        ("fal-qwen-layered", None, {"image_url": str(guide), "num_layers": 3, "seed": 2}),
                        ("fal-birefnet", None, {"image_url": str(guide), "output_mask": True}),
                        ("fal-h3", "image", {"prompt": "walk in place", "image_url": str(ref), "end_image_url": str(ref),
                                             "duration": 5, "resolution": "768P", "prompt_expansion_mode": "disabled"}),
                        ("fal-h3", "text", {"prompt": "a courier runs", "aspect_ratio": "16:9"}),
                        ("fal-h3", "reference", {"prompt": "Image 1 runs", "reference_image_urls": [str(ref)]}),
                        ("fal-music3", None, {"prompt": "upbeat chiptune", "lyrics": "[verse]\nla la"}),
                        ("fal-stable-audio", None, {"prompt": "door creak", "duration": 2.0, "output_format": "wav"}),
                        ("fal-trellis2", None, {"image_url": str(ref)}),
                        ("fal-tripo-mv", None, {"image_urls": [str(ref)] * 4})):
                    rep = ADAPTERS[name].run(variant, args, td / "runs" / f"{name}_{variant}", stage=FAL_BACKENDS[name]["stages"][0])
                    runs[(name, variant)] = (rep, [r for r in fake.requests if r["method"] == "POST"][-1])
                names = {k: [Path(p).name for p in r[0]["outputs"]] for k, r in runs.items()}
                h3_rid = runs[("fal-h3", "image")][0]["request_id"]
                checks["subpath_status_from_submit"] = any(          # the app's URL, not the endpoint's (fal: 405)
                    r["path"] == f"/minimax/h3/requests/{h3_rid}/status" for r in fake.requests)
                checks["stage_endpoints"] = all(r[1]["path"] == "/" + r[0]["endpoint"] for r in runs.values()) \
                    and runs[("fal-h3", "text")][1]["path"] == "/minimax/h3/text-to-video" \
                    and runs[("fal-h3", "reference")][1]["path"] == "/minimax/h3/reference-to-video" \
                    and runs[("fal-h3", "image")][1]["body"]["end_image_url"].startswith("data:image/png")
                checks["stage_outputs"] = names[("fal-qwen-layered", None)] == [f"fal-qwen-layered_images_{i:02d}.png" for i in range(3)] \
                    and names[("fal-birefnet", None)] == ["fal-birefnet_image.png", "fal-birefnet_mask_image.png"] \
                    and names[("fal-h3", "image")] == ["fal-h3_video.mp4"] and names[("fal-music3", None)] == ["fal-music3_audio.wav"] \
                    and names[("fal-trellis2", None)] == ["fal-trellis2_model_glb.glb"] \
                    and names[("fal-tripo-mv", None)] == ["fal-tripo-mv_model_mesh.glb"]
                checks["stage_licence_stamp"] = runs[("fal-h3", "image")][0]["record"]["licence"] == bc.licence_of("video", "fal-h3") \
                    and runs[("fal-music3", None)][0]["record"]["licence"] == {"source": "fal-music3", "territory": None}
                checks["result_meta"] = runs[("fal-music3", None)][0]["result"] == {"seed": 3, "duration": 12.5} \
                    and runs[("fal-h3", "image")][0]["result"] == {"expanded_prompt": None}
                blob = json.dumps([r[0] for r in runs.values()])
                checks["stage_records_clean"] = cac.URL.search(blob) is None and fake.key not in blob and "data:" not in blob \
                    and "courier runs" not in blob and "la la" not in blob

                # failures: COMPLETED with an error, a timeout (cancelled), a refused key, a 422, an offsite status, a 500
                def failure(mode, timeout=30.0, args=None):
                    fake.mode = mode
                    try:
                        run("fal-qwen", args or {"prompt": "secret prompt text", "image_urls": [str(guide), str(ref)]},
                            td / "fail" / mode, timeout=timeout, poll=0.01)
                        return None
                    except CloudError as e:
                        return str(e)
                    finally:
                        fake.mode = "ok"
                errs = {m: failure(m, 0.2 if m == "never" else 30.0)
                        for m in ("error", "never", "unauthorized", "reject", "offsite", "result_fail")}
                checks["failures_raise"] = all(errs.values())
                checks["failure_completed_error"] = "fal job failed (runner_error)" in (errs["error"] or "")
                last = list(fake.jobs.values())
                checks["timeout_cancels"] = "timed out" in (errs["never"] or "") and "cancel requested" in errs["never"] \
                    and any(j.get("cancelled") for j in last)
                checks["unauthorized_fatal"] = (errs["unauthorized"] or "").startswith(FATAL)
                checks["offsite_refused"] = "off the queue's own origin" in (errs["offsite"] or "") \
                    and not any("198.51.100.7" in r["path"] for r in fake.requests)
                checks["result_fail"] = "fal result failed (HTTP 500)" in (errs["result_fail"] or "")
                every = " ".join(e or "" for e in errs.values())
                checks["errors_redacted"] = fake.key not in every and "127.0.0.1" not in every and "data:" not in every \
                    and "base64" not in every and "secret prompt text" not in every and "<data>" in errs["reject"] \
                    and "<key>" in errs["error"] and "<url>" in errs["error"]
                checks["no_output_files_left"] = not list((td / "fail").rglob("*.png"))

                # the CLI: resolve the stage, refuse a local one, run a cloud one, log without secrets; exit codes
                proj = td / "proj"
                (proj / bc.DIR).mkdir(parents=True)
                (proj / bc.DIR / "config.toml").write_text('[pipeline]\nmode = "cloud"\n', encoding="utf-8")
                env = {k: v for k, v in os.environ.items() if not k.startswith("GAME_ASSETS_") or k == ENV_FAL_QUEUE}
                env["GAME_ASSETS_ROOT"] = str(proj)

                def cli(*args, e=None):
                    pr = subprocess.run([sys.executable, str(Path(__file__).resolve()), *args], capture_output=True,
                                        text=True, env=e or env, cwd=str(td))
                    return pr.returncode, pr.stdout, pr.stderr
                log = td / "jobs.jsonl"
                (td / "lyrics.txt").write_text("[verse]\nsecret lyric line\n", encoding="utf-8")
                code, so, se = cli("run", "music", "--out", str(td / "cli"), "--set", "prompt=calm harp loop",
                                   "--set", f"lyrics=@{td / 'lyrics.txt'}", "--set", "duration=30", "--poll-seconds", "0.01",
                                   "--job-log", str(log))
                doc = json.loads(so) if code == 0 else {}
                logged = log.read_text() if log.is_file() else ""
                checks["cli_run"] = code == 0 and doc.get("endpoint") == "minimax/music-3" and Path(doc["outputs"][0]).is_file() \
                    and doc["record"]["params"]["arguments"]["duration"] == 30 \
                    and doc["record"]["licence"] == {"source": "fal-music3", "territory": None}
                checks["cli_log_clean"] = logged.count("\n") == 1 and fake.key not in logged and "secret lyric" not in logged \
                    and cac.URL.search(logged) is None
                code_l, _, se_l = cli("run", "depth", "--out", str(td / "cli2"))
                code_b, _, se_b = cli("run", "music", "--out", str(td / "cli3"), "--set", "tempo=90")
                code_v, _, se_v = cli("run", "video", "--out", str(td / "cli4"), "--variant", "multiframe")
                no_key = {k: v for k, v in env.items() if k != "FAL_KEY"}
                code_k, _, se_k = cli("run", "sfx", "--out", str(td / "cli5"), "--set", "prompt=boom", e=no_key)
                fake.mode = "error"
                code_f, _, se_f = cli("run", "sfx", "--out", str(td / "cli6"), "--set", "prompt=hidden whoosh",
                                      "--poll-seconds", "0.01")
                fake.mode = "ok"
                checks["cli_exit_codes"] = code_l == 1 and "local backend marigold" in se_l and code_b == 1 \
                    and "tempo is not a field" in se_b and code_v == 1 and "multiframe" in se_v and code_k == 1 \
                    and "FAL_KEY" in se_k and code_f == 3 and "hidden whoosh" not in se_f and fake.key not in se_f
                code_d, so_d, _ = cli("fields", "fal-h3", "--variant", "image")
                checks["cli_fields"] = code_d == 0 and "end_image_url" in json.loads(so_d)["fields"]

                # backend_config hands these adapters out, one module for every call
                res = bc.resolve("texture_repaint", "fal-qwen", root=td / "no-project", env={})
                checks["backend_config_dispatch"] = res["adapter"] == "available" \
                    and bc.adapter(res) is bc.adapter(bc.resolve("part_redraw", "fal-qwen", root=td / "no-project", env={}))

            # Tripo, Meshy, OpenAI: the host and keys, then each provider on a fake server
            dflt = bc.load(td / "no-project", {})
            checks["provider_hosts"] = api_base("tripo", {}, dflt) == "https://openapi.tripo3d.ai" \
                and api_base("tripo", {ENV_API["tripo"]: "https://evil.example"}, dflt) == "https://openapi.tripo3d.ai" \
                and api_base("meshy", {}, dflt) == MESHY_API and api_base("openai", {}, dflt) == OPENAI_API \
                and api_base("openai", {ENV_API["openai"]: "http://127.0.0.1:9/"}, dflt) == "http://127.0.0.1:9"
            no_keys = []
            for b in ("tripo", "meshy-mv", "openai"):
                try:
                    ADAPTERS[b].ready({k: v for k, v in os.environ.items() if k not in
                                       ("TRIPO_API_KEY", "MESHY_API_KEY", "OPENAI_API_KEY")})
                except CloudError as e:
                    no_keys.append(str(e))
            checks["provider_no_key_fatal"] = len(no_keys) == 3 and all(e.startswith(FATAL) for e in no_keys) \
                and "TRIPO_API_KEY" in no_keys[0] and "MESHY_API_KEY" in no_keys[1] and "OPENAI_API_KEY" in no_keys[2]
            with FakeCloud() as fc:
                # Tripo image-to-model: the local file uploaded first (multipart, keyed), sent as its file_token
                rep_t = ADAPTERS["tripo"].run(None, {"input": str(ref), "texture": True}, td / "tripo", stage="mesh_prop")
                posts = [r for r in fc.requests if r["method"] == "POST"]
                up, sub = posts[0], posts[1]
                checks["tripo_upload_token"] = up["path"] == "/v3/files" and up["auth"] and up["multipart"] \
                    and b'name="file"; filename="input.png"' in up["raw"] and tiny_png(48, 32) in up["raw"] \
                    and sub["path"] == "/v3/generation/image-to-model" and sub["body"]["input"].startswith("file_tok_") \
                    and sub["body"]["model"] == "v3.1-20260211" and "quad" not in sub["body"] and sub["body"]["texture"] is True
                polls = [r for r in fc.requests if r["path"].startswith("/v3/tasks/")]
                dl = [r for r in fc.requests if r["path"].startswith("/files/")]
                checks["tripo_polled_downloaded"] = len(polls) == 3 and all(r["auth"] for r in polls) \
                    and polls[0]["path"] == f"/v3/tasks/{rep_t['request_id']}" and len(dl) == 1 and not dl[0]["auth"] \
                    and [Path(p).name for p in rep_t["outputs"]] == ["tripo_model.glb"] \
                    and rep_t["record"]["licence"] == {"source": "tripo-api", "territory": None} \
                    and rep_t["record"]["params"]["model"] == "v3.1-20260211" and rep_t["result"].get("status") == "success" \
                    and rep_t["uploads"][0]["sent"] == "upload" and rep_t["record"]["inputs"][0]["sha256"] == cac.sha256_file(ref)
                # multiview: view-key inputs, front first; an https URL is sent as it is; quad only when set (FBX)
                n0 = len(fc.requests)
                rep_tm = ADAPTERS["tripo-mv"].run(None, {"back": str(ref), "front": str(guide), "quad": True,
                                                         "right": "https://example.com/r.png"}, td / "tripo_mv")
                sub = [r for r in fc.requests[n0:] if r["path"] == "/v3/generation/multiview-to-model"][0]["body"]
                ups = [r for r in fc.requests[n0:] if r["path"] == "/v3/files"]
                checks["tripo_mv_views"] = [list(v) for v in sub["inputs"]] == [["front"], ["back"], ["right"]] \
                    and sub["inputs"][2]["right"] == "https://example.com/r.png" and len(ups) == 2 \
                    and sub["quad"] is True and not {"front", "back", "right"} & set(sub) \
                    and Path(rep_tm["outputs"][0]).suffix == ".fbx"
                refused = []
                for args in ({"front": str(ref)}, {"left": str(ref), "back": str(ref)},
                             {"front": str(ref), "back": str(ref), "top": str(ref)}):
                    try:
                        check_arguments("/v3/generation/multiview-to-model", args)
                    except UsageError as e:
                        refused.append(str(e))
                checks["tripo_mv_front_and_two"] = len(refused) == 3 and "at least 2 views" in refused[0] \
                    and "front is required" in refused[1] and "top is not a field" in refused[2]

                def fail(backend, args, mode, timeout=30.0, variant=None):
                    fc.mode = mode
                    try:
                        run(backend, args, td / "cfail" / f"{backend}_{mode}", variant=variant, timeout=timeout,
                            poll=0.01)
                        return None
                    except CloudError as e:
                        return str(e)
                    finally:
                        fc.mode = "ok"
                modes = ("failed", "never", "unauthorized", "credits", "reject")
                t_err = {m: fail("tripo", {"input": str(ref)}, m, 0.2 if m == "never" else 30.0)
                         for m in (*modes, "bad_code", "no_output")}
                checks["tripo_failures"] = all(t_err.values()) \
                    and "tripo task failed (failed, error_code 2008)" in t_err["failed"] \
                    and "timed out" in t_err["never"] and "not cancelled" in t_err["never"] \
                    and t_err["unauthorized"].startswith(FATAL) and t_err["credits"].startswith(FATAL) \
                    and "Insufficient credits" in t_err["credits"] and "tripo submit failed (HTTP 400)" in t_err["reject"] \
                    and "answered code 1004" in t_err["bad_code"] and "no output.model_url" in t_err["no_output"]

                # Meshy: data URIs, ai_model from the config, glb only unless asked, every model_urls entry
                n0 = len(fc.requests)
                rep_m = ADAPTERS["meshy"].run(None, {"image_url": str(ref), "enable_pbr": True}, td / "meshy",
                                              stage="mesh_prop")
                sub = [r for r in fc.requests[n0:] if r["method"] == "POST"][0]
                polls = [r for r in fc.requests[n0:] if r["method"] == "GET" and r["path"].startswith("/openapi/")]
                dl = [r for r in fc.requests[n0:] if r["path"].startswith("/files/")]
                checks["meshy_image"] = sub["path"] == "/openapi/v1/image-to-3d" and sub["auth"] \
                    and sub["body"]["image_url"].startswith("data:image/png;base64,") and sub["body"]["ai_model"] == "latest" \
                    and sub["body"]["target_formats"] == ["glb"] and sub["body"]["enable_pbr"] is True and len(polls) == 3 \
                    and all(p["auth"] for p in polls) and polls[0]["path"] == f"/openapi/v1/image-to-3d/{rep_m['request_id']}" \
                    and len(dl) == 1 and not dl[0]["auth"] and [Path(p).name for p in rep_m["outputs"]] == ["meshy_model_glb.glb"] \
                    and rep_m["record"]["licence"] == {"source": "meshy-api", "territory": None} \
                    and rep_m["result"].get("status") == "SUCCEEDED" and rep_m["result"].get("consumed_credits") == 20
                n0 = len(fc.requests)
                rep_mm = ADAPTERS["meshy-mv"].run(None, {"image_urls": [str(guide), str(ref)],
                                                         "target_formats": ["glb", "fbx"]}, td / "meshy_mv")
                sub = [r for r in fc.requests[n0:] if r["method"] == "POST"][0]
                try:
                    check_arguments("/openapi/v1/multi-image-to-3d", {"image_urls": [str(ref)] * 5})
                    five = None
                except UsageError as e:
                    five = str(e)
                checks["meshy_multi"] = sub["path"] == "/openapi/v1/multi-image-to-3d" and len(sub["body"]["image_urls"]) == 2 \
                    and sorted(Path(p).name for p in rep_mm["outputs"]) == ["meshy-mv_model_fbx.fbx", "meshy-mv_model_glb.glb"] \
                    and "at most 4" in (five or "")
                m_err = {m: fail("meshy", {"image_url": str(ref)}, m, 0.2 if m == "never" else 30.0) for m in modes}
                checks["meshy_failures"] = all(m_err.values()) \
                    and "meshy task failed (FAILED, invalid_input/image_too_complex)" in m_err["failed"] \
                    and "deleted while pending" in m_err["never"] and sum(1 for t in fc.tasks.values() if t.get("deleted")) == 1 \
                    and m_err["unauthorized"].startswith(FATAL) and m_err["credits"].startswith(FATAL) \
                    and "meshy submit failed (HTTP 400)" in m_err["reject"]

                # OpenAI Images: one call, b64_json decoded, the model from the config, no response_format
                n0 = len(fc.requests)
                rep_o = ADAPTERS["openai"].run(None, {"prompt": "a courier on a rooftop, concept art", "size": "256x192",
                                                      "quality": "high"}, td / "oa", stage="concept")
                sub = [r for r in fc.requests[n0:] if r["method"] == "POST"][0]
                checks["openai_generate"] = sub["path"] == "/v1/images/generations" and sub["auth"] \
                    and sub["body"]["model"] == "gpt-image-2.5-sunburst" and "response_format" not in sub["body"] \
                    and png_size(Path(rep_o["outputs"][0])) == (256, 192) \
                    and Path(rep_o["outputs"][0]).name == "openai_image_00.png" and rep_o["variant"] == "generate" \
                    and rep_o["record"]["licence"] == bc.licence_of("concept", "openai") \
                    and rep_o["result"]["usage"] == {"input_tokens": 50, "output_tokens": 4000, "total_tokens": 4050} \
                    and rep_o["result"]["size"] == "256x192" and rep_o["record"]["params"]["model"] == "gpt-image-2.5-sunburst"
                n0 = len(fc.requests)
                rep_e = ADAPTERS["openai"].run("edit", {"prompt": "Image 1 is the style; paint the courier",
                                                        "images": [str(ref), str(guide)], "mask": str(ref),
                                                        "input_fidelity": "high"}, td / "oe")
                sub = [r for r in fc.requests[n0:] if r["method"] == "POST"][0]
                checks["openai_edit"] = sub["path"] == "/v1/images/edits" \
                    and [list(x) for x in sub["body"]["images"]] == [["image_url"], ["image_url"]] \
                    and sub["body"]["images"][0]["image_url"].startswith("data:image/png;base64,") \
                    and sub["body"]["mask"]["image_url"].startswith("data:image/png;base64,") \
                    and len(rep_e["record"]["inputs"]) == 3 and rep_e["endpoint"] == "/v1/images/edits"
                o_err = {m: fail("openai", {"prompt": "secret concept prompt"}, m) for m in ("unauthorized", "credits", "reject")}
                checks["openai_failures"] = all(o_err.values()) and o_err["unauthorized"].startswith(FATAL) \
                    and o_err["credits"].startswith(FATAL) and "quota" in o_err["credits"] \
                    and "openai generations failed (HTTP 400)" in o_err["reject"]
                blob = json.dumps([rep_t, rep_tm, rep_m, rep_mm, rep_o, rep_e, t_err, m_err, o_err])
                keys = [k for _, k in FakeCloud.KEYS.values()]
                checks["provider_records_clean"] = cac.URL.search(json.dumps([rep_t, rep_tm, rep_m, rep_mm, rep_o, rep_e])) is None \
                    and not any(k in blob for k in keys) and "127.0.0.1" not in blob and "data:" not in blob \
                    and "example.com" not in blob and "courier on a rooftop" not in blob \
                    and "secret concept prompt" not in blob and "base64" not in blob

                # the CLI runs these providers too; a missing key is exit 1 before any call
                env_c = {k: v for k, v in os.environ.items()
                         if not k.startswith("GAME_ASSETS_") or k in ENV_API.values()}
                env_c["GAME_ASSETS_ROOT"] = str(proj)                  # mode = "cloud"
                code_c, so_c, _ = cli("run", "concept", "--out", str(td / "cli_c"), "--set",
                                      "prompt=hidden concept words", "--set", "size=128x128", e=env_c)
                code_t, so_t, _ = cli("run", "mesh_prop", "--backend", "tripo", "--out", str(td / "cli_t"),
                                      "--input", f"input={ref}", "--poll-seconds", "0.01", e=env_c)
                n_before = len(fc.requests)
                code_n, _, se_n = cli("run", "mesh_character", "--out", str(td / "cli_n"), "--input", f"front={ref}",
                                      "--input", f"back={ref}", e={k: v for k, v in env_c.items() if k != "TRIPO_API_KEY"})
                doc_c = json.loads(so_c) if code_c == 0 else {}
                checks["cli_providers"] = code_c == 0 and doc_c.get("provider") == "openai" \
                    and doc_c["record"]["licence"]["source"] == "openai-gpt-image" and "hidden concept" not in so_c \
                    and code_t == 0 and json.loads(so_t)["endpoint"] == "/v3/generation/image-to-model" \
                    and code_n == 1 and "TRIPO_API_KEY" in se_n and len(fc.requests) == n_before
                lines_d, _ = bc.doctor(bc.load(proj, {}), {}, {}, timeout=1)
                checks["doctor_every_adapter"] = not any("no adapter" in m for _, m in lines_d)
        finally:
            os.environ.pop("GAME_ASSETS_ROOT", None)
            os.environ.update(saved)
            if saved_key is not None:
                os.environ["FAL_KEY"] = saved_key
    failed = [k for k, v in checks.items() if not v]
    for k, v in checks.items():
        print(f"{'ok  ' if v else 'FAIL'} {k}")
    print(f"cloud_client selftest: {len(checks) - len(failed)}/{len(checks)} passed")
    return 0 if not failed else 2


if __name__ == "__main__":
    sys.exit(main())
