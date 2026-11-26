#!/usr/bin/env python3
"""backend_config.py — which backend each generation stage uses: the local ComfyUI, a cloud API, or a mix.

  backend_config.py init    [--root DIR]            write .game-assets/config.toml, local.toml and .gitignore
  backend_config.py show    [--root DIR] [--json]   the merged configuration, each value with its source
  backend_config.py resolve STAGE --json [--backend NAME] [--root DIR]
  backend_config.py doctor  [--root DIR] [--timeout 5]
  backend_config.py --selftest                      offline: layers, presets, validation, CLI, a fake server

Files: <root>/.game-assets/config.toml (committed: mode, stages, the cloud providers' non-secret
settings) and <root>/.game-assets/local.toml (gitignored: [comfyui] server_url and server_label,
local overrides). The root is --root, else GAME_ASSETS_ROOT, else the first folder from the current
one up that holds .game-assets/. Without one every stage resolves to the built-in default.

Precedence, first wins: the script's flag (--backend, --server), the environment (GAME_ASSETS_MODE,
GAME_ASSETS_STAGE_<STAGE>, COMFYUI_SERVER_URL), local.toml, config.toml, the mode preset, DEFAULTS.
The server URL comes from --server, COMFYUI_SERVER_URL, local.toml, then the legacy
~/.codex/comfyui-asset-generation/config.json; it is never allowed in config.toml. Tables merge key by
key; a list or a scalar replaces. Any [stages] line overrides the mode. Modes: local (every stage's
default), cloud (each stage with a cloud backend takes the first one its list names; the others
stay local and resolve says local_only), hybrid (mesh_character, mesh_prop, video, music and sfx
as in cloud; the image stages local).

`resolve` prints one backends/1 object: stage, backend, provider, where (local|cloud), source,
mode, local_only, licence_source, territory, terms (recorded: art-asset-registry licences.md records
the source and its territory; unconfirmed: no territory recorded; unrecorded), template or script (local), endpoint and key_env (cloud),
adapter (local | available | unavailable) and warnings. A backend whose licence excludes part of
the Sales territory ART_DIRECTION.md declares is a warning naming the stage's compliant
alternatives; it never refuses (art-asset-registry's approval check does).

API keys are read from the variables key_env names, never from a file; no command prints a key,
the server URL or a cloud host. A script reaches a cloud backend through adapter(): None for a
local backend (the script runs its own ComfyUI graph), else what cloud_client.py registers in
ADAPTERS for that backend; without one it raises BackendUnavailable before any job.

Exit codes: 0 done; 1 usage error; 2 doctor found a problem, or the selftest failed; 3 the
configuration is invalid (an unknown key, a wrong type, an unknown backend), each error naming the
keys that layer knows. Standard library only (tomllib when present, else a small TOML reader).
"""
from __future__ import annotations

import argparse
import copy
import importlib.util
import json
import os
import re
import shutil
import sys
import tempfile
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILL = HERE.parent
TEMPLATE = SKILL / "resources" / "config.template.toml"
DIR = ".game-assets"
LEGACY_CONFIG = Path.home() / ".codex" / "comfyui-asset-generation" / "config.json"
SCHEMA = "backends/1"
MODES = ("local", "cloud", "hybrid")
HYBRID_CLOUD = ("mesh_character", "mesh_prop", "video", "music", "sfx")
ENV_MODE, ENV_STAGE, ENV_ROOT, ENV_SERVER = "GAME_ASSETS_MODE", "GAME_ASSETS_STAGE_", "GAME_ASSETS_ROOT", "COMFYUI_SERVER_URL"
LOCAL_ONLY_TABLES = ("comfyui",)          # an address never goes into version control

GITIGNORE = "# written by backend_config.py init: machine-local settings stay out of version control\nlocal.toml\n"
LOCAL_STUB = """# .game-assets/local.toml — this machine only (gitignored). Overrides config.toml key by key.
[comfyui]
# server_url   = ""           # http://host:port of your ComfyUI; else COMFYUI_SERVER_URL or --server
# server_label = ""           # a name for the machine (studio-gpu), recorded instead of its address
"""

# DEFAULTS is the schema: a key not here is unknown, a value of another type is refused. A stage
# left "" follows the mode.
DEFAULTS = {
    "pipeline": {"mode": "local"},
    "stages": {},                                       # filled from STAGES below
    "comfyui": {"server_url": "", "server_label": ""},
    "cloud": {
        "fal": {"key_env": "FAL_KEY"},
        "openai": {"key_env": "OPENAI_API_KEY", "image_model": "gpt-image-2.5-sunburst"},
        "tripo": {"key_env": "TRIPO_API_KEY", "host": "https://openapi.tripo3d.ai", "model": "v3.1-20260211"},
        "meshy": {"key_env": "MESHY_API_KEY", "ai_model": "latest"},
    },
}

H3_TERRITORY = {"excludes": ["US", "EU", "UK", "KR"]}


def _local(licence_source, territory, terms="recorded", **where):
    return {"provider": "comfyui", "where": "local", "licence_source": licence_source, "territory": territory,
            "terms": terms, **where}


def _cloud(provider, endpoint, licence_source=None, territory=None, terms="unconfirmed", **extra):
    return {"provider": provider, "where": "cloud", "endpoint": endpoint, "licence_source": licence_source,
            "territory": territory, "terms": terms, **extra}


T = "comfyui-asset-generation/templates/"
_PH3 = _local("p-h3-image-local", H3_TERRITORY, script="mesh-texture-paint/scripts/ph3_paint.py")
_QWEN = _local("qwen-image-edit-2511", "worldwide", script="mesh-texture-paint/scripts/qwen_paint.py")
_FAL_QWEN = _cloud("fal", "fal-ai/qwen-image-edit-2511", "fal-qwen-image-edit-2511")
# stage -> its default (the backend a script uses today with no configuration) and its backends, in
# the order the template lists them: local first, then cloud. A cloud backend names its licences.md
# source; its territory stays None and its terms "unconfirmed" until a person confirms the provider's
# terms and licences.md records the territory (a record without a territory is not approved).
STAGES = {
    "concept": {"default": "codex", "backends": {
        "codex": {"provider": "codex", "where": "local", "licence_source": "openai-gpt-image", "territory": "worldwide",
                  "terms": "recorded", "script": "codex-visual/scripts/codex_generate.py"},
        "openai": _cloud("openai", "/v1/images/generations", "openai-gpt-image", "worldwide", "recorded")}},
    "texture_repaint": {"default": "p-h3", "backends": {
        "p-h3": _PH3, "qwen": _QWEN, "fal-qwen": _FAL_QWEN,
        "fal-h3-image": _cloud("fal", "minimax/h3-image/edit", "fal-h3-image",
                               note="not the P-H3-Image equivalent; whether the H3 territory exclusion reaches it "
                                    "is unconfirmed")}},
    "part_redraw": {"default": "qwen", "backends": {"qwen": _QWEN, "p-h3": _PH3, "fal-qwen": _FAL_QWEN}},
    "layers": {"default": "qwen-layered", "backends": {
        "qwen-layered": _local("qwen-image-layered", "worldwide", template=T + "qwen_image_layered_api.json"),
        "fal-qwen-layered": _cloud("fal", "fal-ai/qwen-image-layered", "fal-qwen-image-layered")}},
    "layer_fill": {"default": "qwen-fill", "backends": {
        "qwen-fill": _local("qwen-image-edit-2511", "worldwide", template=T + "qwen_image_edit_2511_fill_api.json")}},
    "cutout": {"default": "birefnet", "backends": {
        "birefnet": _local("birefnet", "worldwide", template=T + "four_view_background_removal_api.json"),
        "fal-birefnet": _cloud("fal", "fal-ai/birefnet/v2", "fal-birefnet")}},
    "depth": {"default": "marigold", "backends": {
        "marigold": _local("marigold-v2", "worldwide", template=T + "marigold_v2_depth_api.json",
                           note="no cloud backend: fal returns a coloured preview, not numeric depth")}},
    "mesh_character": {"default": "pixal3d-mv", "backends": {
        "pixal3d-mv": _local(None, None, "unrecorded", template=T + "pixal3d_multiview_to_model_api.json"),
        "tripo-mv": _cloud("tripo", "/v3/generation/multiview-to-model", "tripo-api",
                           note="mesh only; quad=true turns the output into FBX"),
        "meshy-mv": _cloud("meshy", "/openapi/v1/multi-image-to-3d", "meshy-api", note="mesh only"),
        "fal-tripo-mv": _cloud("fal", "tripo3d/h3.1/multiview-to-3d", "fal-tripo", note="mesh only")}},
    "mesh_prop": {"default": "pixal3d", "backends": {
        "pixal3d": _local(None, None, "unrecorded", template=T + "pixal3d_image_to_model_api.json"),
        "trellis2": _local(None, None, "unrecorded", template=T + "trellis2_image_to_model_api.json"),
        "fal-trellis2": _cloud("fal", "fal-ai/trellis-2", "fal-trellis-2"),
        "tripo": _cloud("tripo", "/v3/generation/image-to-model", "tripo-api",
                        note="mesh only; quad=true turns the output into FBX"),
        "meshy": _cloud("meshy", "/openapi/v1/image-to-3d", "meshy-api", note="mesh only")}},
    "video": {"default": "h3", "backends": {
        "h3": _local("minimax-h3-local", H3_TERRITORY, template=T + "minimax_h3_i2v_api.json"),
        "fal-h3": _cloud("fal", "minimax/h3/image-to-video", "fal-h3", "worldwide", "recorded",
                         note="also minimax/h3/text-to-video and reference-to-video; first and last frame by "
                              "end_image_url; the multiframe template has no cloud counterpart")}},
    "music": {"default": "music3", "backends": {
        "music3": _local(None, None, "unrecorded", template=T + "minimax_music3_api.json"),
        "fal-music3": _cloud("fal", "minimax/music-3", "fal-music3")}},
    "sfx": {"default": "stable-audio", "backends": {
        "stable-audio": _local(None, None, "unrecorded", template=T + "stable_audio3_medium_api.json"),
        "fal-stable-audio": _cloud("fal", "fal-ai/stable-audio-3/medium/text-to-audio", "fal-stable-audio-3")}},
}
DEFAULTS["stages"] = {stage: "" for stage in STAGES}

URL = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*://[^\s\"'<>]*")
ENV_NAME = re.compile(r"[A-Z_][A-Z0-9_]*\Z")
EU_MEMBERS = ("AT", "BE", "BG", "CY", "CZ", "DE", "DK", "EE", "ES", "FI", "FR", "GR", "HR", "HU",
              "IE", "IT", "LT", "LU", "LV", "MT", "NL", "PL", "PT", "RO", "SE", "SI", "SK")
TERRITORY_ALIASES = {"UK": "GB", "EL": "GR"}
TERRITORY_LINE = re.compile(r"^\s*(?:[-*+]\s+)?\**\s*sales territory\s*\**\s*:\s*\**\s*(.*?)\s*\**\s*$", re.I)


class BackendError(Exception):
    """Either error below: what a script catches to refuse a stage before any job."""


class ConfigError(BackendError):
    """The configuration is invalid (exit 3)."""


class BackendUnavailable(BackendError):
    """The resolved backend cannot run here: a cloud backend whose adapter is not installed."""


# ------------------------------------------------------------------------------------------ TOML
def _mini_toml(text: str) -> dict:
    """The TOML this file needs, for Python < 3.11: [tables], bare and dotted keys, basic and literal
    strings, integers, floats, booleans, arrays, comments. Anything else is a ValueError."""
    data: dict = {}
    cur = data
    for n, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("["):
            if line.startswith("[["):
                raise ValueError(f"line {n}: arrays of tables are not supported")
            end = line.find("]")
            rest = line[end + 1:].strip() if end > 0 else "x"
            if end < 0 or (rest and not rest.startswith("#")):
                raise ValueError(f"line {n}: bad table header")
            cur = data
            for part in line[1:end].split("."):
                part = part.strip()
                if not re.fullmatch(r"[A-Za-z0-9_-]+", part):
                    raise ValueError(f"line {n}: bad table name {part!r}")
                cur = cur.setdefault(part, {})
                if not isinstance(cur, dict):
                    raise ValueError(f"line {n}: {part} is not a table")
            continue
        key, eq, rest = line.partition("=")
        if not eq:
            raise ValueError(f"line {n}: expected key = value")
        parts = [p.strip() for p in key.split(".")]
        if not all(re.fullmatch(r"[A-Za-z0-9_-]+", p) for p in parts):
            raise ValueError(f"line {n}: bad key {key.strip()!r}")
        value, tail = _toml_value(rest.strip(), n)
        tail = tail.strip()
        if tail and not tail.startswith("#"):
            raise ValueError(f"line {n}: unexpected {tail!r} after the value")
        target = cur
        for p in parts[:-1]:
            target = target.setdefault(p, {})
            if not isinstance(target, dict):
                raise ValueError(f"line {n}: {p} is not a table")
        if parts[-1] in target:
            raise ValueError(f"line {n}: {parts[-1]} is defined twice")
        target[parts[-1]] = value
    return data


def _toml_value(s: str, n: int):
    """(value, the rest of the line)."""
    if not s:
        raise ValueError(f"line {n}: missing value")
    if s.startswith('"""') or s.startswith("'''"):
        raise ValueError(f"line {n}: multi-line strings are not supported")
    if s[0] == '"':
        j = 1
        while j < len(s) and s[j] != '"':
            j += 2 if s[j] == "\\" else 1
        if j >= len(s):
            raise ValueError(f"line {n}: unterminated string")
        return json.loads(s[:j + 1]), s[j + 1:]
    if s[0] == "'":
        j = s.find("'", 1)
        if j < 0:
            raise ValueError(f"line {n}: unterminated string")
        return s[1:j], s[j + 1:]
    if s[0] == "[":
        out, rest = [], s[1:].lstrip()
        while not rest.startswith("]"):
            if not rest or rest.startswith("#"):
                raise ValueError(f"line {n}: arrays must close on their line")
            v, rest = _toml_value(rest, n)
            out.append(v)
            rest = rest.lstrip()
            if rest.startswith(","):
                rest = rest[1:].lstrip()
            elif not rest.startswith("]"):
                raise ValueError(f"line {n}: expected , or ] in an array")
        return out, rest[1:]
    if s[0] == "{":
        raise ValueError(f"line {n}: inline tables are not supported")
    m = re.match(r"[^\s,\]#]+", s)
    tok = m.group(0)
    if tok in ("true", "false"):
        return tok == "true", s[len(tok):]
    try:
        return int(tok.replace("_", "")), s[len(tok):]
    except ValueError:
        pass
    try:
        return float(tok.replace("_", "")), s[len(tok):]
    except ValueError:
        raise ValueError(f"line {n}: cannot read the value {tok!r}") from None


def parse_toml(text: str) -> dict:
    try:
        import tomllib
    except ImportError:
        return _mini_toml(text)
    return tomllib.loads(text)


# ----------------------------------------------------------------------------------- validation
def _type_name(v) -> str:
    return {bool: "boolean", int: "integer", float: "number", str: "string", list: "array", dict: "table"}.get(
        type(v), type(v).__name__)


def validate(doc: dict, label: str, layer: str) -> list:
    """The errors of one layer (config.toml, local.toml or env) against DEFAULTS: unknown keys (naming the
    keys that table knows), wrong types, unknown modes and backends, an address in config.toml."""
    errs = []

    def walk(have, schema, path):
        for key, value in have.items():
            dotted = f"{path}{key}"
            if key not in schema:
                known = ", ".join(sorted(schema)) or "none"
                where = f"[{path[:-1]}]" if path else "the top level"
                errs.append(f"{label}: unknown key {dotted}; {where} knows {known}")
                continue
            want = schema[key]
            if isinstance(want, dict):
                if not isinstance(value, dict):
                    errs.append(f"{label}: {dotted} must be a table, got {_type_name(value)}")
                elif path == "" and key in LOCAL_ONLY_TABLES and layer == "config.toml":
                    errs.append(f"{label}: [{key}] belongs in {DIR}/local.toml (gitignored): the server address "
                                "and label never go into version control")
                else:
                    walk(value, want, dotted + ".")
            elif type(value) is not type(want):
                errs.append(f"{label}: {dotted} must be a {_type_name(want)}, got {_type_name(value)}")
            else:
                errs.extend(f"{label}: {URL.sub('<url>', e)}" for e in value_errors(dotted, value))

    walk(doc, DEFAULTS, "")
    return errs


def value_errors(dotted: str, value) -> list:
    if dotted == "pipeline.mode" and value not in MODES:
        return [f"pipeline.mode {value!r} is not one of {' | '.join(MODES)}"]
    if dotted.startswith("stages.") and value:
        stage = dotted.split(".", 1)[1]
        names = tuple(STAGES[stage]["backends"])
        if value not in names:
            return [f"{dotted} {value!r} is not a backend of {stage}: {' | '.join(names)}"]
    if dotted.endswith(".key_env") and not ENV_NAME.match(value):
        return [f"{dotted} names the environment variable that holds the key (FAL_KEY), never the key itself"]
    if dotted == "comfyui.server_url" and value and not re.match(r"https?://[^\s/]+", value):
        return ["comfyui.server_url must be an http:// or https:// address"]
    if dotted == "comfyui.server_label" and "://" in value:
        return ["comfyui.server_label names the machine (studio-gpu), never its address"]
    if dotted == "cloud.tripo.host" and not re.match(r"https://[^\s/]+", value):
        return ["cloud.tripo.host must be an https:// address"]
    return []


# -------------------------------------------------------------------------------------- loading
def project_root(root="auto", env=None, start=None) -> Path | None:
    """--root, else GAME_ASSETS_ROOT, else the first folder from start (the current one) up holding .game-assets/.
    A root without .game-assets/ has no project configuration."""
    env = os.environ if env is None else env
    if root not in ("auto", None):
        return Path(root)
    if root is None:
        return None
    if env.get(ENV_ROOT):
        return Path(env[ENV_ROOT])
    here = Path(start or os.getcwd()).resolve()
    for d in (here, *here.parents):
        if (d / DIR).is_dir():
            return d
    return None


class Config:
    """The merged configuration: data (DEFAULTS filled in by config.toml, local.toml and the environment),
    sources {dotted key: layer}, root, and the files read."""

    def __init__(self, root, data, sources, files):
        self.root, self.data, self.sources, self.files = root, data, sources, files

    @property
    def mode(self) -> str:
        return self.data["pipeline"]["mode"]

    def get(self, dotted: str):
        v = self.data
        for k in dotted.split("."):
            v = v[k]
        return v


def _merge(base: dict, over: dict, sources: dict, layer: str, path="") -> None:
    for k, v in over.items():
        if isinstance(v, dict) and isinstance(base.get(k), dict):
            _merge(base[k], v, sources, layer, f"{path}{k}.")
        else:
            base[k] = copy.deepcopy(v)
            sources[f"{path}{k}"] = layer


def _flat(d: dict, path="") -> dict:
    out = {}
    for k, v in d.items():
        if isinstance(v, dict):
            out.update(_flat(v, f"{path}{k}."))
        else:
            out[f"{path}{k}"] = v
    return out


def env_layer(env) -> dict:
    """GAME_ASSETS_MODE, GAME_ASSETS_STAGE_<STAGE> and COMFYUI_SERVER_URL as a layer; an unknown stage
    variable is an error."""
    doc, errs = {}, []
    if env.get(ENV_MODE):
        doc["pipeline"] = {"mode": env[ENV_MODE]}
    for name, value in env.items():
        if name.startswith(ENV_STAGE) and value:
            stage = name[len(ENV_STAGE):].lower()
            if stage not in STAGES:
                errs.append(f"environment: unknown stage in {name}; stages: {', '.join(STAGES)}")
            else:
                doc.setdefault("stages", {})[stage] = value
    errs += validate(doc, "environment", "env")
    if env.get(ENV_SERVER):           # taken as it is, as before the project files existed
        doc["comfyui"] = {"server_url": env[ENV_SERVER]}
    return doc, errs


def read_layer(path: Path, layer: str) -> dict:
    if not path.is_file():
        return {}
    try:
        doc = parse_toml(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError) as exc:     # the small reader quotes the bad token
        raise ConfigError(f"{path}: {URL.sub('<url>', str(exc))}") from None
    errs = validate(doc, str(path), layer)
    if errs:
        raise ConfigError("; ".join(errs))
    return doc


def load(root="auto", env=None) -> Config:
    """The configuration of the project at root ("auto": discovered; None: none, the built-in defaults)."""
    env = os.environ if env is None else env
    root = project_root(root, env)
    data = copy.deepcopy(DEFAULTS)
    sources = {k: "default" for k in _flat(DEFAULTS)}
    files = []
    if root is not None:
        for name, layer in (("config.toml", "config.toml"), ("local.toml", "local.toml")):
            path = root / DIR / name
            doc = read_layer(path, layer)
            if path.is_file():
                files.append(str(path))
            _merge(data, doc, sources, layer)
    doc, errs = env_layer(env)
    if errs:
        raise ConfigError("; ".join(errs))
    _merge(data, doc, sources, "env")
    return Config(root, data, sources, files)


def legacy_config(path=None) -> dict:
    """The legacy client config (~/.codex/comfyui-asset-generation/config.json), {} when absent or unreadable."""
    p = Path(path) if path else LEGACY_CONFIG
    try:
        v = json.loads(p.read_text(encoding="utf-8")) if p.is_file() else {}
    except (OSError, ValueError):
        return {}
    return v if isinstance(v, dict) else {}


def server_source(flag=None, legacy=None, cfg: Config | None = None, root="auto", env=None) -> tuple:
    """(server URL, its source) by --server, COMFYUI_SERVER_URL, local.toml, the legacy config; (None, None)
    when none names one. legacy is the legacy config's dict (None: read it from its default path)."""
    if flag:
        return flag.rstrip("/"), "flag"
    cfg = cfg or load(root, env)
    url = cfg.data["comfyui"]["server_url"]
    if url:
        return url.rstrip("/"), cfg.sources["comfyui.server_url"]
    legacy = legacy_config() if legacy is None else legacy
    value = legacy.get("server_url")
    if isinstance(value, str) and value.strip():
        return value.strip().rstrip("/"), "legacy"
    return None, None


def server_url(flag=None, legacy=None, cfg: Config | None = None, root="auto", env=None) -> str | None:
    return server_source(flag, legacy, cfg, root, env)[0]


def server_label(flag=None, cfg: Config | None = None, root="auto", env=None) -> str | None:
    """--server-label, else local.toml [comfyui] server_label; None when neither names the machine."""
    if flag:
        return flag
    cfg = cfg or load(root, env)
    return cfg.data["comfyui"]["server_label"] or None


# ------------------------------------------------------------------------------------ resolving
def backend_names(stage: str) -> tuple:
    return tuple(STAGES[stage]["backends"])


def local_backends(stage: str) -> tuple:
    return tuple(b for b, s in STAGES[stage]["backends"].items() if s["where"] == "local")


def cloud_backends(stage: str) -> tuple:
    return tuple(b for b, s in STAGES[stage]["backends"].items() if s["where"] == "cloud")


def preset(mode: str, stage: str) -> str:
    """The backend the mode gives a stage: its default, or under cloud (and hybrid, for the GPU-heavy
    stages) the first cloud backend its list names when it has one."""
    clouds = cloud_backends(stage)
    if clouds and (mode == "cloud" or (mode == "hybrid" and stage in HYBRID_CLOUD)):
        return clouds[0]
    return STAGES[stage]["default"]


def licence_of(stage: str, backend: str) -> dict:
    """{source, territory} a record stamps for this backend's output (copied, never shared)."""
    spec = STAGES[stage]["backends"][backend]
    return {"source": spec["licence_source"], "territory": copy.deepcopy(spec["territory"])}


def resolve(stage: str, flag=None, cfg: Config | None = None, root="auto", env=None) -> dict:
    """The backend a stage uses here, as the backends/1 object `resolve --json` prints."""
    if stage not in STAGES:
        raise ConfigError(f"unknown stage {stage!r}; stages: {', '.join(STAGES)}")
    cfg = cfg or load(root, env)
    names = backend_names(stage)
    if flag:
        if flag not in names:
            raise ConfigError(f"--backend {flag!r} is not a backend of {stage}: {' | '.join(names)}")
        backend, source = flag, "flag"
    elif cfg.data["stages"][stage]:
        backend, source = cfg.data["stages"][stage], cfg.sources[f"stages.{stage}"]
    else:
        backend = preset(cfg.mode, stage)
        source = "default" if cfg.mode == "local" else f"mode {cfg.mode}"
    spec = STAGES[stage]["backends"][backend]
    local_only = not cloud_backends(stage)
    out = {"schema": SCHEMA, "stage": stage, "backend": backend, "provider": spec["provider"], "where": spec["where"],
           "source": source, "mode": cfg.mode, "local_only": local_only,
           "licence_source": spec["licence_source"], "territory": copy.deepcopy(spec["territory"]),
           "terms": spec["terms"]}
    for key in ("template", "script", "endpoint"):
        if key in spec:
            out[key] = spec[key]
    if spec["where"] == "cloud":
        out["key_env"] = cfg.data["cloud"][spec["provider"]]["key_env"]
    out["adapter"] = adapter_state(out)
    notes = [spec["note"]] if spec.get("note") else []
    if local_only and cfg.mode != "local" and source.startswith("mode"):
        notes.append(f"{stage} has no cloud backend: it stays local under mode {cfg.mode}")
    if spec["terms"] == "unconfirmed":
        notes.append("the provider's commercial and territory terms for this output are unconfirmed: check them "
                     "before shipping")
    out["notes"] = notes
    out["warnings"] = territory_warnings(stage, backend, read_territory(cfg.root))
    return out


def cloud_client():
    """cloud_client.py beside this file, loaded once (every adapter and its state shared); None when absent."""
    path = HERE / "cloud_client.py"
    if not path.is_file():
        return None
    mod = sys.modules.get("cloud_client")
    if mod is not None and Path(getattr(mod, "__file__", "") or "").resolve() == path:
        return mod
    spec = importlib.util.spec_from_file_location("cloud_client", path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["cloud_client"] = mod
    try:
        spec.loader.exec_module(mod)
    except BaseException:
        sys.modules.pop("cloud_client", None)
        raise
    return mod


_cloud_client = cloud_client


def adapter_state(res: dict) -> str:
    if res["where"] == "local":
        return "local"
    try:
        adapter(res)
    except BackendUnavailable:
        return "unavailable"
    return "available"


def adapter(res: dict):
    """None for a local backend (the caller runs its own graph); for a cloud backend the object cloud_client.py
    registers for it in ADAPTERS. BackendUnavailable when there is none, naming the local backends."""
    if res["where"] == "local":
        return None
    mod = _cloud_client()
    found = getattr(mod, "ADAPTERS", {}).get(res["backend"]) if mod is not None else None
    if found is None:
        stage = res["stage"]
        raise BackendUnavailable(
            f"{stage}: {res['backend']} is a cloud backend ({res['provider']}) and its adapter is not available in "
            f"this version (comfyui-asset-generation scripts/cloud_client.py); use a local backend "
            f"({' | '.join(local_backends(stage))}) with --backend, stages.{stage} in {DIR}/config.toml, "
            f"or mode = \"local\"")
    return found


def require(stage: str, flag=None, root="auto", env=None, warn_to=None) -> dict:
    """resolve() for a script about to run a stage: BackendError (ConfigError, BackendUnavailable for a cloud
    backend without an adapter) before any job. With warn_to (a stream), the backend's territory warnings are
    written there, the built-in default's included."""
    res = resolve(stage, flag, root=root, env=env)
    adapter(res)
    if warn_to is not None:
        for w in res["warnings"]:
            print(f"warning: {w}", file=warn_to)
    return res


# ------------------------------------------------------------------------------------ territory
def territory_codes(codes) -> set:
    out = set()
    for c in codes:
        c = TERRITORY_ALIASES.get(c, c) if isinstance(c, str) else None
        if c == "EU":
            out.update(EU_MEMBERS)
        elif c is not None and re.fullmatch(r"[A-Z]{2}", c):
            out.add(c)
    return out


def read_territory(root) -> dict | None:
    """The `Sales territory:` line of <root>/ART_DIRECTION.md outside code fences, first wins, read as
    art-asset-registry reads it: {"worldwide": bool, "codes": set} or None (no file, no line, undecided)."""
    if root is None:
        return None
    try:
        text = (Path(root) / "ART_DIRECTION.md").read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError):
        return None
    fence = None
    for line in text.splitlines():
        mark = re.match(r"\s*(`{3,}|~{3,})", line)
        if mark:
            ch = mark.group(1)[0]
            fence = ch if fence is None else (None if fence == ch else fence)
            continue
        m = None if fence else TERRITORY_LINE.match(line)
        if not m:
            continue
        words = [w for w in re.split(r"[\s,;/]+", m.group(1).strip("`*_ ")) if w]
        worldwide = any(w.lower() == "worldwide" for w in words)
        codes = territory_codes([w.upper() for w in words if w.lower() != "worldwide"])
        return {"worldwide": worldwide, "codes": codes} if worldwide or codes else None
    return None


def excluded(territory) -> set:
    if isinstance(territory, dict) and isinstance(territory.get("excludes"), list):
        return territory_codes(territory["excludes"])
    return set()


def conflict(territory, sold) -> set:
    ex = excluded(territory)
    return ex if sold["worldwide"] else ex & sold["codes"]


def territory_warnings(stage: str, backend: str, sold) -> list:
    """A warning when the backend's licence excludes part of the declared Sales territory, naming the stage's
    backends whose recorded licence allows it and those whose terms are unconfirmed."""
    if sold is None:
        return []
    spec = STAGES[stage]["backends"][backend]
    hit = conflict(spec["territory"], sold)
    if not hit:
        return []
    ok = [b for b, s in STAGES[stage]["backends"].items()
          if b != backend and s["terms"] == "recorded" and not conflict(s["territory"], sold)]
    unsure = [b for b, s in STAGES[stage]["backends"].items() if b != backend and s["terms"] != "recorded"]
    msg = (f"{stage}: {backend}'s licence ({spec['licence_source']}) excludes {', '.join(sorted(hit))}, inside the "
           f"Sales territory ART_DIRECTION.md declares; "
           + (f"licensed there: {', '.join(ok)}" if ok else "no backend of this stage is recorded as licensed there"))
    if unsure:
        msg += f"; terms unconfirmed: {', '.join(unsure)}"
    return [msg]


# ----------------------------------------------------------------------------------------- CLI
def cmd_init(root: Path) -> int:
    d = root / DIR
    d.mkdir(parents=True, exist_ok=True)
    for name, text in (("config.toml", TEMPLATE.read_text(encoding="utf-8")), ("local.toml", LOCAL_STUB),
                       (".gitignore", GITIGNORE)):
        path = d / name
        if path.exists():
            print(f"kept    {path} (exists)")
        else:
            path.write_text(text, encoding="utf-8")
            print(f"wrote   {path}")
    return 0


def shown(dotted: str, value):
    if dotted == "comfyui.server_url":
        return "(set)" if value else "(unset)"
    if dotted.startswith("stages.") and not value:
        return "(mode)"
    if dotted == "cloud.tripo.host":
        return "(default)" if value == DEFAULTS["cloud"]["tripo"]["host"] else "(set)"
    return value


def show_doc(cfg: Config, legacy=None, env=None) -> dict:
    env = os.environ if env is None else env
    values = {}
    for dotted, value in _flat(cfg.data).items():
        entry = {"value": shown(dotted, value), "source": cfg.sources.get(dotted, "default")}
        if dotted.endswith(".key_env"):
            entry["key_present"] = bool(env.get(value))
        values[dotted] = entry
    url, src = server_source(None, legacy, cfg)
    values["comfyui.server_url"] = {"value": "(set)" if url else "(unset)", "source": src or "default"}
    stages = {s: {k: r[k] for k in ("backend", "where", "source", "adapter")}
              for s, r in ((s, resolve(s, cfg=cfg)) for s in STAGES)}
    return {"root": str(cfg.root) if cfg.root else None, "files": cfg.files, "mode": cfg.mode,
            "values": values, "stages": stages}


def cmd_show(cfg: Config, as_json: bool, legacy=None, env=None) -> int:
    doc = show_doc(cfg, legacy, env)
    if as_json:
        print(json.dumps(doc, indent=1, default=str))
        return 0
    print(f"project: {doc['root'] or 'none (built-in defaults)'}")
    for dotted, e in doc["values"].items():
        extra = "" if "key_present" not in e else ("  [set]" if e["key_present"] else "  [not set]")
        print(f"  {dotted:28} = {str(e['value']):24} {e['source']}{extra}")
    print("stages:")
    for s, r in doc["stages"].items():
        print(f"  {s:16} {r['backend']:18} {r['where']:6} {r['source']}" +
              ("" if r["adapter"] in ("local", "available") else f"  (adapter {r['adapter']})"))
    return 0


def doctor(cfg: Config, legacy=None, env=None, timeout=5.0) -> tuple:
    """([(level, message)], problems): ok / note / warn / PROBLEM lines. Prints no address and no key."""
    env = os.environ if env is None else env
    if str(HERE) not in sys.path:
        sys.path.insert(0, str(HERE))
    from comfy_asset_client import scrub          # imported here: the client imports this module too
    lines, problems = [], 0
    res = {s: resolve(s, cfg=cfg) for s in STAGES}
    lines.append(("ok", f"configuration valid ({', '.join(cfg.files) or 'no project files: built-in defaults'})"))
    comfy = [s for s, r in res.items() if r["provider"] == "comfyui"]
    if comfy:
        url, src = server_source(None, legacy, cfg)
        if not url:
            problems += 1
            lines.append(("PROBLEM", f"no ComfyUI server for {', '.join(comfy)}: --server, {ENV_SERVER}, "
                                     f"{DIR}/local.toml [comfyui] server_url or the legacy config"))
        else:
            try:
                with urllib.request.urlopen(url + "/system_stats", timeout=timeout) as r:
                    json.loads(r.read())
                lines.append(("ok", f"ComfyUI answers /system_stats (address from {src})"))
            except (urllib.error.URLError, OSError, ValueError) as exc:
                problems += 1
                reason = getattr(exc, "reason", exc)
                lines.append(("PROBLEM", f"ComfyUI (address from {src}) does not answer /system_stats: "
                                         f"{scrub(str(reason), url)}"))
    if res["concept"]["provider"] == "codex" and not shutil.which("codex"):
        lines.append(("warn", "concept uses codex, and no codex command is on PATH"))
    for s, r in res.items():
        if r["where"] != "cloud":
            continue
        if not env.get(r["key_env"]):
            problems += 1
            lines.append(("PROBLEM", f"{s}: {r['backend']} reads its key from {r['key_env']}, which is not set"))
        if r["adapter"] == "unavailable":
            problems += 1
            lines.append(("PROBLEM", f"{s}: {r['backend']} has no adapter in this version (cloud_client.py)"))
        for n in r["notes"]:
            lines.append(("note", f"{s}: {r['backend']}: {n}"))
    for s, r in res.items():
        for w in r["warnings"]:
            lines.append(("warn", w))
    return lines, problems


class UsageParser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        self.exit(1, f"{self.prog}: error: {message}\n")


def build_parser():
    ap = UsageParser(prog="backend_config.py", description=__doc__.split("\n")[0])
    ap.add_argument("--selftest", action="store_true")
    sub = ap.add_subparsers(dest="cmd", parser_class=UsageParser)
    i = sub.add_parser("init")
    s = sub.add_parser("show")
    s.add_argument("--json", action="store_true")
    r = sub.add_parser("resolve")
    r.add_argument("stage")
    r.add_argument("--backend", help="the flag layer: what a script's --backend would say")
    r.add_argument("--json", action="store_true")
    d = sub.add_parser("doctor")
    d.add_argument("--timeout", type=float, default=5.0)
    for p in (i, s, r, d):
        p.add_argument("--root", type=Path, help="the project root (else GAME_ASSETS_ROOT, else found from here up)")
        p.add_argument("--legacy-config", type=Path, help="the legacy client config (default ~/.codex/...)")
    return ap


def main(argv=None, env=None) -> int:
    argv = sys.argv[1:] if argv is None else list(argv)
    if argv in (["--selftest"], ["selftest"]):
        return selftest()
    ap = build_parser()
    a = ap.parse_args(argv)
    if a.selftest:
        return selftest()
    if not a.cmd:
        ap.error("a command is required: init, show, resolve, doctor or --selftest")
    env = os.environ if env is None else env
    if a.cmd == "init":
        return cmd_init(a.root or project_root("auto", env) or Path.cwd())
    legacy = legacy_config(a.legacy_config)
    try:
        cfg = load(a.root if a.root else "auto", env)
        if a.cmd == "show":
            return cmd_show(cfg, a.json, legacy, env)
        if a.cmd == "resolve":
            res = resolve(a.stage, a.backend, cfg=cfg)
            if a.json:
                print(json.dumps(res, indent=1))
            else:
                print(f"{res['stage']}: {res['backend']} ({res['where']}, {res['provider']}; {res['source']})")
            for w in res["warnings"]:
                print(f"warning: {w}", file=sys.stderr)
            return 0
        lines, problems = doctor(cfg, legacy, env, a.timeout)
    except ConfigError as exc:
        print(f"backend_config: invalid configuration: {exc}", file=sys.stderr)
        return 3
    for level, msg in lines:
        print(f"{level:8} {msg}")
    return 2 if problems else 0


# -------------------------------------------------------------------------------------- selftest
def contract_out(name: str, doc: dict) -> None:
    """Hand one selftest sample to tools/check-contracts.py: written to $UNITY_DEV_CONTRACT_OUT (else a
    fixed folder in the temp dir) and named on stdout as `selftest-output: <path>`."""
    out = os.environ.get("UNITY_DEV_CONTRACT_OUT") or os.path.join(tempfile.gettempdir(), "unity-dev-contract-out")
    os.makedirs(out, exist_ok=True)
    path = os.path.join(out, name)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(doc, handle, indent=1)
    print(f"selftest-output: {path}")


def selftest() -> int:
    import contextlib
    import http.server
    import io
    import subprocess
    import threading

    checks = {}
    E = {}                                     # an empty environment: nothing from this shell leaks in
    TODAY = {"concept": "codex", "texture_repaint": "p-h3", "part_redraw": "qwen", "layers": "qwen-layered",
             "layer_fill": "qwen-fill", "cutout": "birefnet", "depth": "marigold", "mesh_character": "pixal3d-mv",
             "mesh_prop": "pixal3d", "video": "h3", "music": "music3", "sfx": "stable-audio"}
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)

        def project(name, config=None, local=None, art=None):
            p = td / name
            (p / DIR).mkdir(parents=True, exist_ok=True)
            if config is not None:
                (p / DIR / "config.toml").write_text(config, encoding="utf-8")
            if local is not None:
                (p / DIR / "local.toml").write_text(local, encoding="utf-8")
            if art is not None:
                (p / "ART_DIRECTION.md").write_text(art, encoding="utf-8")
            return p

        def error_of(fn):
            try:
                fn()
            except ConfigError as e:
                return str(e)
            return None

        # zero configuration: every stage is today's default, local, from the default layer; no server
        bare = td / "bare"
        bare.mkdir()
        zero = {s: resolve(s, root=bare, env=E) for s in STAGES}
        checks["zero_config_today"] = {s: r["backend"] for s, r in zero.items()} == TODAY \
            and all(r["source"] == "default" and r["where"] == "local" and r["adapter"] == "local"
                    and r["warnings"] == [] for r in zero.values()) and set(STAGES) == set(TODAY)
        checks["zero_config_no_root"] = project_root("auto", E, start=bare) is None or \
            not (project_root("auto", E, start=bare) / DIR).is_dir()
        checks["zero_config_server"] = server_source(None, {}, root=bare, env=E) == (None, None) \
            and server_url(None, {"server_url": "http://legacy:1/"}, root=bare, env=E) == "http://legacy:1"
        # the licence stamps the scripts write today, literally
        checks["licence_parity"] = (
            licence_of("texture_repaint", "p-h3") == {"source": "p-h3-image-local",
                                                      "territory": {"excludes": ["US", "EU", "UK", "KR"]}}
            and licence_of("texture_repaint", "qwen") == {"source": "qwen-image-edit-2511", "territory": "worldwide"}
            and licence_of("part_redraw", "qwen")["source"] == "qwen-image-edit-2511"
            and licence_of("part_redraw", "p-h3")["source"] == "p-h3-image-local"
            and licence_of("depth", "marigold") == {"source": "marigold-v2", "territory": "worldwide"}
            and licence_of("video", "h3") == {"source": "minimax-h3-local",
                                              "territory": {"excludes": ["US", "EU", "UK", "KR"]}})
        lic = licence_of("video", "h3")
        lic["territory"]["excludes"].append("JP")
        checks["licence_copied"] = STAGES["video"]["backends"]["h3"]["territory"] == H3_TERRITORY \
            and H3_TERRITORY == {"excludes": ["US", "EU", "UK", "KR"]}
        # a cloud backend names its source, and claims no territory while its terms are unconfirmed
        clouds = [s for st in STAGES.values() for s in st["backends"].values() if s["where"] == "cloud"]
        checks["cloud_sources_unconfirmed"] = all(
            isinstance(s["licence_source"], str) and re.fullmatch(r"[a-z][a-z0-9-]*", s["licence_source"])
            and s.get("endpoint") and (s["terms"] == "recorded" or s["territory"] is None) for s in clouds) \
            and licence_of("mesh_character", "tripo-mv") == {"source": "tripo-api", "territory": None}
        checks["templates_exist"] = all((SKILL.parent / s["template"]).is_file()
                                        for st in STAGES.values() for s in st["backends"].values() if s.get("template"))

        # the template: both readers agree, it validates, and its comments list each stage's backends in order
        text = TEMPLATE.read_text(encoding="utf-8")
        mini = _mini_toml(text)
        try:
            import tomllib
            checks["template_mini_equals_tomllib"] = mini == tomllib.loads(text)
        except ImportError:
            checks["template_mini_equals_tomllib"] = True         # Python 3.10: the mini reader is the reader
        checks["template_valid"] = validate(mini, "template", "config.toml") == []
        listed = {m.group(1): tuple(x.strip() for x in m.group(3).split("(")[0].split("|"))
                  for m in re.finditer(r"^# (\w+)\s*= \"([\w-]+)\"\s*# (.+)$", text, re.M)}
        checks["template_lists_stages"] = listed == {s: backend_names(s) for s in STAGES} \
            and all(re.search(rf'^# {s}\s*= "{STAGES[s]["default"]}"', text, re.M) for s in STAGES)
        checks["mini_toml_values"] = _mini_toml('a = 1\nb = -2.5\nc = true\nd = "x\\"y" # c\ne = \'l\'\n'
                                                'f = [1, "two", [3]]\n[t.u]\ng = "h"\nt2.k = 3\n') == \
            {"a": 1, "b": -2.5, "c": True, "d": 'x"y', "e": "l", "f": [1, "two", [3]], "t": {"u": {"g": "h", "t2": {"k": 3}}}}
        bad_toml = []
        for src in ("a = {x = 1}\n", "a = \"open\n", "[[x]]\n", "a = 1\na = 2\n", "a = 1 b\n", "a = [1,\n2]\n"):
            try:
                _mini_toml(src)
                bad_toml.append(src)
            except ValueError:
                pass
        checks["mini_toml_refuses"] = bad_toml == []

        # each layer, lowest to highest: default < mode < config.toml < local.toml < env < flag
        p = project("layers", config='[pipeline]\nmode = "cloud"\n')
        r_mode = resolve("texture_repaint", root=p, env=E)
        p = project("layers2", config='[pipeline]\nmode = "cloud"\n[stages]\ntexture_repaint = "qwen"\n')
        r_cfg = resolve("texture_repaint", root=p, env=E)
        p = project("layers3", config='[stages]\ntexture_repaint = "qwen"\n',
                    local='[stages]\ntexture_repaint = "fal-h3-image"\n')
        r_loc = resolve("texture_repaint", root=p, env=E)
        env_l = {"GAME_ASSETS_STAGE_TEXTURE_REPAINT": "fal-qwen"}
        r_env = resolve("texture_repaint", root=p, env=env_l)
        r_flag = resolve("texture_repaint", "p-h3", root=p, env=env_l)
        checks["layer_mode"] = (r_mode["backend"], r_mode["source"], r_mode["where"]) == ("fal-qwen", "mode cloud", "cloud")
        checks["layer_config"] = (r_cfg["backend"], r_cfg["source"]) == ("qwen", "config.toml")
        checks["layer_local"] = (r_loc["backend"], r_loc["source"]) == ("fal-h3-image", "local.toml")
        checks["layer_env"] = (r_env["backend"], r_env["source"]) == ("fal-qwen", "env")
        checks["layer_flag"] = (r_flag["backend"], r_flag["source"]) == ("p-h3", "flag")
        r_envmode = resolve("video", root=bare, env={ENV_MODE: "hybrid"})
        checks["layer_env_mode"] = (r_envmode["backend"], r_envmode["source"]) == ("fal-h3", "mode hybrid")
        # the server: legacy < config is refused < local.toml < env < flag
        p = project("server", local='[comfyui]\nserver_url = "http://local-toml:8188/"\nserver_label = "studio-gpu"\n')
        legacy = {"server_url": "http://legacy:1"}
        checks["server_local_over_legacy"] = server_source(None, legacy, root=p, env=E) == ("http://local-toml:8188", "local.toml")
        checks["server_env_over_local"] = server_source(None, legacy, root=p, env={ENV_SERVER: "http://env:2"}) == ("http://env:2", "env")
        checks["server_flag_first"] = server_source("http://flag:3/", legacy, root=p, env={ENV_SERVER: "http://env:2"}) == ("http://flag:3", "flag")
        checks["server_legacy_last"] = server_source(None, legacy, root=project("server2", config=""), env=E) == ("http://legacy:1", "legacy")
        checks["server_label"] = server_label(None, root=p, env=E) == "studio-gpu" and server_label("x", root=p, env=E) == "x" \
            and server_label(None, root=bare, env=E) is None

        # presets: cloud takes the first cloud backend, local-only stages stay local and say so; hybrid the heavy ones
        cloud = {s: resolve(s, root=bare, env={ENV_MODE: "cloud"}) for s in STAGES}
        hybrid = {s: resolve(s, root=bare, env={ENV_MODE: "hybrid"}) for s in STAGES}
        checks["preset_cloud"] = all(r["where"] == "cloud" for s, r in cloud.items() if cloud_backends(s)) \
            and cloud["texture_repaint"]["backend"] == "fal-qwen" and cloud["mesh_character"]["backend"] == "tripo-mv" \
            and cloud["concept"]["backend"] == "openai"
        checks["preset_cloud_local_only"] = all(
            cloud[s]["local_only"] and cloud[s]["where"] == "local" and any("no cloud backend" in n for n in cloud[s]["notes"])
            for s in ("depth", "layer_fill"))
        checks["preset_hybrid"] = {s for s, r in hybrid.items() if r["where"] == "cloud"} == set(HYBRID_CLOUD) \
            and hybrid["texture_repaint"]["backend"] == "p-h3"
        checks["stages_override_mode"] = resolve("video", root=project("ov", config='[pipeline]\nmode = "cloud"\n'
                                                 '[stages]\nvideo = "h3"\n'), env=E)["backend"] == "h3"

        # validation: unknown keys name the known ones, types, values, the address outside config.toml, exit 3
        errs = {
            "unknown_key": error_of(lambda: load(project("u1", config='[pipeline]\nmood = "x"\n'), E)),
            "unknown_table": error_of(lambda: load(project("u2", config='[pipline]\nmode = "x"\n'), E)),
            "type": error_of(lambda: load(project("u3", config='[pipeline]\nmode = 3\n'), E)),
            "mode": error_of(lambda: load(project("u4", config='[pipeline]\nmode = "remote"\n'), E)),
            "backend": error_of(lambda: load(project("u5", config='[stages]\ndepth = "fal-depth"\n'), E)),
            "stage": error_of(lambda: load(project("u6", config='[stages]\nrig = "x"\n'), E)),
            "address": error_of(lambda: load(project("u7", config='[comfyui]\nserver_url = "http://x:1"\n'), E)),
            "key": error_of(lambda: load(project("u8", local='[cloud.fal]\nkey_env = "abc-123-secret"\n'), E)),
            "env_stage": error_of(lambda: load(bare, {"GAME_ASSETS_STAGE_RIG": "x"})),
            "env_value": error_of(lambda: load(bare, {"GAME_ASSETS_STAGE_VIDEO": "sora"})),
            "flag": error_of(lambda: resolve("video", "sora", root=bare, env=E)),
            "toml": error_of(lambda: load(project("u9", config='[pipeline\n'), E)),
            "label": error_of(lambda: load(project("u10", local='[comfyui]\nserver_label = "http://x"\n'), E)),
        }
        checks["validation_errors"] = all(errs.values()) and "knows mode" in errs["unknown_key"] \
            and "knows cloud, comfyui, pipeline, stages" in errs["unknown_table"] and "must be a string, got integer" in errs["type"] \
            and "local | cloud | hybrid" in errs["mode"] and "marigold" in errs["backend"] and "knows concept" in errs["stage"] \
            and "local.toml" in errs["address"] and "never the key" in errs["key"] and "abc-123-secret" not in errs["key"]
        real_parse = globals()["parse_toml"]
        globals()["parse_toml"] = _mini_toml          # Python 3.10's reader quotes the token it cannot read
        try:
            e_url = error_of(lambda: load(project("u11", local='[comfyui]\nserver_url = http://studio-gpu.lan:8188\n'), E))
        finally:
            globals()["parse_toml"] = real_parse
        checks["toml_error_no_address"] = e_url is not None and "studio-gpu" not in e_url and "<url>" in e_url
        checks["local_toml_may_hold_server"] = error_of(lambda: load(project("server"), E)) is None
        bad = project("cli_bad", config='[pipeline]\nmood = "x"\n')
        runs = {}
        for name, args in (("bad", ["resolve", "video", "--json", "--root", str(bad)]),
                           ("ok", ["resolve", "texture_repaint", "--json", "--root", str(bare)]),
                           ("usage", ["resolve"]),
                           ("show", ["show", "--root", str(project("server")), "--legacy-config", str(td / "none.json")])):
            env = {k: v for k, v in os.environ.items() if not k.startswith("GAME_ASSETS_") and k != ENV_SERVER}
            pr = subprocess.run([sys.executable, str(Path(__file__).resolve()), *args], capture_output=True, text=True,
                                env=env, cwd=str(bare))
            runs[name] = pr
        checks["cli_invalid_exit_3"] = runs["bad"].returncode == 3 and "knows mode" in runs["bad"].stderr
        ok_doc = json.loads(runs["ok"].stdout) if runs["ok"].returncode == 0 else {}
        checks["cli_resolve_json"] = ok_doc.get("schema") == SCHEMA and ok_doc.get("backend") == "p-h3"
        checks["cli_usage_exit_1"] = runs["usage"].returncode == 1
        checks["show_hides_address"] = runs["show"].returncode == 0 and "local-toml" not in runs["show"].stdout \
            and "(set)" in runs["show"].stdout and "studio-gpu" in runs["show"].stdout
        contract_out("backend_config__resolve.json", ok_doc)
        contract_out("backend_config__resolve_cloud.json", cloud["mesh_character"])

        # no record-bound output carries an address or a host: the resolve objects and show --json
        blob = json.dumps([zero, cloud, hybrid, show_doc(load(project("server"), E), {}, E)])
        checks["no_url_in_output"] = URL.search(blob) is None

        # the dispatch seam: a local backend needs no adapter; a cloud one without cloud_client.py is refused
        try:
            adapter(cloud["texture_repaint"])
            refused = None
        except BackendUnavailable as e:
            refused = str(e)
        checks["adapter_local_none"] = adapter(zero["texture_repaint"]) is None
        mod = cloud_client()
        have = set(getattr(mod, "ADAPTERS", {}))
        checks["adapter_cloud_refused"] = (refused is None) == ("fal-qwen" in have) and (
            refused is None or ("not available" in refused and "p-h3 | qwen" in refused
                                and cloud["texture_repaint"]["adapter"] == "unavailable"))
        missing = [r for r in cloud.values() if r["where"] == "cloud" and r["backend"] not in have]
        refusals = []
        for r in missing:
            try:
                adapter(r)
            except BackendUnavailable as e:
                refusals.append(str(e))
        checks["adapter_state_matches_registry"] = all(
            (r["adapter"] == "available") == (r["backend"] in have) for r in cloud.values() if r["where"] == "cloud") \
            and len(refusals) == len(missing) and all("not available" in e for e in refusals)
        checks["cloud_client_loaded_once"] = mod is None or cloud_client() is mod

        # the Sales territory: warn, never refuse, naming what is licensed there and what is unconfirmed
        def terr(line, stage="texture_repaint", backend=None):
            p = project("terr", art=f"# Art\n\n```\nSales territory: KR\n```\n\n{line}\n")
            return resolve(stage, backend, root=p, env=E)["warnings"]
        w_us = terr("Sales territory: US")
        checks["territory_warns"] = len(w_us) == 1 and "licensed there: qwen" in w_us[0] \
            and "terms unconfirmed: fal-qwen, fal-h3-image" in w_us[0] and "US" in w_us[0]
        checks["territory_eu_uk"] = "DE" in terr("- **Sales territory:** JP, DE")[0] \
            and "GB" in terr("Sales territory: GB")[0] and terr("Sales territory: JP, TW") == []
        checks["territory_worldwide"] = len(terr("Sales territory: worldwide")) == 1 \
            and terr("Sales territory: undecided") == [] and terr("Sales territory: US", "part_redraw") == []
        checks["territory_fence_ignored"] = read_territory(project("fence", art="```\nSales territory: US\n```\n")) is None
        checks["territory_video"] = "licensed there: fal-h3" in terr("Sales territory: US", "video")[0]

        # init: writes the three files, keeps what exists, the gitignore covers local.toml
        ip = td / "fresh"
        ip.mkdir()
        with contextlib.redirect_stdout(io.StringIO()):
            cmd_init(ip)
            (ip / DIR / "config.toml").write_text('[pipeline]\nmode = "hybrid"\n', encoding="utf-8")
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                cmd_init(ip)
        checks["init_writes_and_keeps"] = (ip / DIR / "local.toml").is_file() \
            and "local.toml" in (ip / DIR / ".gitignore").read_text() \
            and load(ip, E).mode == "hybrid" and buf.getvalue().count("kept") == 3
        fresh = td / "fresh2"
        fresh.mkdir()
        with contextlib.redirect_stdout(io.StringIO()):
            cmd_init(fresh)
        checks["init_files_valid"] = error_of(lambda: load(fresh, E)) is None \
            and {s: resolve(s, root=fresh, env=E)["backend"] for s in STAGES} == TODAY

        # doctor against a fake ComfyUI: reachable, then down; missing key and missing adapter are problems
        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                body = b'{"devices": []}' if self.path == "/system_stats" else b"{}"
                self.send_response(200 if self.path == "/system_stats" else 404)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        srv = http.server.HTTPServer(("127.0.0.1", 0), Handler)
        th = threading.Thread(target=srv.serve_forever, daemon=True)
        th.start()
        try:
            url = f"http://127.0.0.1:{srv.server_address[1]}"
            dp = project("doc", local=f'[comfyui]\nserver_url = "{url}"\n')
            lines, probs = doctor(load(dp, E), {}, E, timeout=5)
            checks["doctor_reachable"] = probs == 0 and any(l == "ok" and "answers" in m for l, m in lines)
            hp = project("doc2", config='[pipeline]\nmode = "hybrid"\n', local=f'[comfyui]\nserver_url = "{url}"\n')
            lines_h, probs_h = doctor(load(hp, E), {}, {"FAL_KEY": "x"}, timeout=5)
            missing = [m for l, m in lines_h if l == "PROBLEM" and "is not set" in m]
            checks["doctor_cloud_problems"] = probs_h > 0 and len(missing) == 1 and "TRIPO_API_KEY" in missing[0] \
                and ("tripo-mv" in have) != any("no adapter" in m and "tripo-mv" in m for l, m in lines_h) \
                and not any("no adapter" in m and m.split(":")[1].strip().startswith("fal-") for l, m in lines_h)
        finally:
            srv.shutdown()
            srv.server_close()
        lines_d, probs_d = doctor(load(dp, E), {}, E, timeout=2)
        checks["doctor_down_no_address"] = probs_d == 1 and not any(url in m or "127.0.0.1" in m for _, m in lines_d)
        lines_n, probs_n = doctor(load(bare, E), {}, E, timeout=2)
        checks["doctor_no_server"] = probs_n == 1 and any("no ComfyUI server" in m for _, m in lines_n)

    failed = [k for k, v in checks.items() if not v]
    for k, v in checks.items():
        print(f"{'ok  ' if v else 'FAIL'} {k}")
    print(f"backend_config selftest: {len(checks) - len(failed)}/{len(checks)} passed")
    return 0 if not failed else 2


if __name__ == "__main__":
    sys.exit(main())
