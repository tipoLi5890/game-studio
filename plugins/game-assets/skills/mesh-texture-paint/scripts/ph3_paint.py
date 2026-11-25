#!/usr/bin/env python3
"""Paint one guide render with P-H3-Image (on MiniMax H3 FL2VA) on a ComfyUI server.

Image 1 is the guide (its layout is kept); the images after it are references, tagged
<Picture 2>, <Picture 3> in the prompt. paint_loop.py passes one or two references. The
prompt goes in as "Aspect ratio: 1:1\\nRequest: <prompt>"; width and height 0 take the
guide's size, and the conditioning node returns the latent the sampler starts from. Sampling:
the P-H3 LoRA at 1.0 on the FL2VA model, MiniMaxH3SigmaShift 1.0 / 1.0, er_sde over eight
manual sigmas, one BasicGuider (no negative). --upsample puts the prompt upsampler (a
TextGenerateV2 pass that sees the images) in front of the conditioning: slower, and it
can rewrite a steep view into a front pose, so it is off by default.
Submission goes through comfyui-asset-generation's client.

  python3 ph3_paint.py guide.png ref.png [ref2.png ...] out.png --prompt "..." [--server URL] [--models m.json]
  python3 ph3_paint.py guide.png ref.png out.png --prompt "..." --graph-only
  python3 ph3_paint.py --selftest      graph wiring and the template, no network

--models maps any of unet / lora / clip / vae / upsampler to the file names on your server (a
JSON file or inline JSON). Licence: the MiniMax H3 Community License, which excludes the US, the
EU, the UK and South Korea, outputs included (reference/painting.md §8); paint_loop.py
--backend qwen is the worldwide route. Exit codes: 0 done or selftest passed, 1 usage error,
2 selftest failed, 3 paint job failed.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
CLIENT = HERE.parent.parent / "comfyui-asset-generation" / "scripts" / "comfy_asset_client.py"
TEMPLATE = HERE.parent / "templates" / "p_h3_image_view_paint_api.json"
TEMPLATE_ARGS = (["REPLACE_WITH_GUIDE_RENDER.png", "REPLACE_WITH_REFERENCE.png"], "REPLACE_WITH_PROMPT")

MODELS = {
    "unet": "minimax_h3_fl2va_pruned_int8_convrot.safetensors",
    "lora": "p-h3-image_lora_bf16.safetensors",
    "clip": "p-h3-image_text_encoder_int8_convrot.safetensors",
    "vae": "p-h3-image_vae_int8_convrot.safetensors",
    "upsampler": "p-h3-image_prompt_upsampler_w4a8.safetensors",
}
SIGMAS = "1.0, 0.984753, 0.967905, 0.951688, 0.925372, 0.881923, 0.810083, 0.528718, 0.0"
MAX_IMAGES = 9   # PH3ImageConditioning takes image_1 .. image_9
IMAGE_NODE = 40  # LoadImage node ids: 40 the guide, 41, 42, ... the references


def load_models(spec: str | None) -> dict:
    """MODELS with overrides from a JSON file path or inline JSON object; ValueError if invalid."""
    if not spec:
        return dict(MODELS)
    text = spec if spec.lstrip().startswith("{") else Path(spec).read_text(encoding="utf-8")
    try:
        over = json.loads(text)
    except json.JSONDecodeError as e:
        raise ValueError(f"--models is not valid JSON: {e}") from None
    if not isinstance(over, dict):
        raise ValueError("--models must be a JSON object")
    bad = sorted(set(over) - set(MODELS))
    if bad:
        raise ValueError(f"--models: unknown key(s) {bad}; known: {sorted(MODELS)}")
    if not all(isinstance(v, str) and v for v in over.values()):
        raise ValueError("--models: every value must be a non-empty file name")
    return {**MODELS, **over}


def request(prompt: str) -> str:
    """The text the conditioning (or the upsampler) reads: a square frame, then the instruction."""
    return f"Aspect ratio: 1:1\nRequest: {prompt}"


def graph(images: list, prompt: str, seed=42, prefix="mesh-texture-paint/view", models=MODELS,
          upsample=False) -> dict:
    """ComfyUI API graph: images[0] = the guide (image_1, kept), the rest references (image_2, ...)."""
    if not 1 <= len(images) <= MAX_IMAGES:
        raise ValueError(f"P-H3 takes 1 to {MAX_IMAGES} images, got {len(images)}")
    g = {
        "1": {"class_type": "UNETLoader", "inputs": {"unet_name": models["unet"], "weight_dtype": "default"}},
        "2": {"class_type": "LoraLoaderModelOnly", "inputs": {"model": ["1", 0], "lora_name": models["lora"],
                                                              "strength_model": 1.0}},
        "3": {"class_type": "MiniMaxH3SigmaShift", "inputs": {"model": ["2", 0], "shift_video": 1.0, "shift_audio": 1.0}},
        "4": {"class_type": "CLIPLoader", "inputs": {"clip_name": models["clip"], "type": "minimax", "device": "default"}},
        "5": {"class_type": "VAELoader", "inputs": {"vae_name": models["vae"]}},
    }
    loads = {}
    for i, name in enumerate(images):
        nid = str(IMAGE_NODE + i)
        g[nid] = {"class_type": "LoadImage", "inputs": {"image": name}}
        loads[i + 1] = [nid, 0]
    text = request(prompt)
    if upsample:
        g["6"] = {"class_type": "CLIPLoader", "inputs": {"clip_name": models["upsampler"], "type": "minimax",
                                                        "device": "default"}}
        g["7"] = {"class_type": "TextGenerateV2", "inputs": {
            "clip": ["6", 0], "prompt": text, "max_length": 1536, "sampling_mode": "off", "thinking": True,
            "use_default_template": True, "mtp": "auto", **{f"images.image{i}": ln for i, ln in loads.items()}}}
        text = ["7", 0]
    g["9"] = {"class_type": "PH3ImageConditioning", "inputs": {
        "clip": ["4", 0], "vae": ["5", 0], "prompt": text, "width": 0, "height": 0,
        **{f"images.image_{i}": ln for i, ln in loads.items()}}}
    g["10"] = {"class_type": "BasicGuider", "inputs": {"model": ["3", 0], "conditioning": ["9", 0]}}
    g["11"] = {"class_type": "KSamplerSelect", "inputs": {"sampler_name": "er_sde"}}
    g["12"] = {"class_type": "RandomNoise", "inputs": {"noise_seed": seed}}
    g["13"] = {"class_type": "ManualSigmas", "inputs": {"sigmas": SIGMAS}}
    g["14"] = {"class_type": "SamplerCustomAdvanced", "inputs": {"noise": ["12", 0], "guider": ["10", 0],
                                                                 "sampler": ["11", 0], "sigmas": ["13", 0],
                                                                 "latent_image": ["9", 1]}}
    g["15"] = {"class_type": "VAEDecode", "inputs": {"samples": ["14", 0], "vae": ["5", 0]}}
    g["16"] = {"class_type": "SaveImage", "inputs": {"images": ["15", 0], "filename_prefix": prefix}}
    return g


def _hashed_copy(src: Path, tmp: Path, tag: str) -> Path:
    """Upload names carry a content hash: the server keeps the first file under a name."""
    h = hashlib.sha256(src.read_bytes()).hexdigest()[:10]
    dst = tmp / f"mtp_{tag}_{h}{src.suffix}"
    shutil.copyfile(src, dst)
    return dst


def paint(guide: Path, refs: list, prompt: str, out_png: Path, server: str | None = None, seed=42,
          keep_loaded=True, timeout=900, models=MODELS, upsample=False) -> dict:
    """Run one paint job (the guide, then refs in order); writes out_png and returns the client's JSON."""
    refs = [Path(r) for r in refs]
    if not refs:
        raise ValueError("P-H3 paint needs at least one reference")
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        ups = [_hashed_copy(Path(guide), tmp, "guide")] + [_hashed_copy(r, tmp, f"ref{i}") for i, r in enumerate(refs)]
        wf = tmp / "workflow.json"
        wf.write_text(json.dumps({"client_id": "mesh-texture-paint",
                                  "prompt": graph([u.name for u in ups], prompt, seed=seed, models=models,
                                                  upsample=upsample)}))
        cmd = [sys.executable, str(CLIENT), "--workflow", str(wf), "--output-dir", str(tmp / "out"),
               "--timeout-seconds", str(timeout)]
        for u in ups:
            cmd += ["--upload", str(u)]
        if server:
            cmd += ["--server", server]
        if keep_loaded:
            cmd.append("--keep-loaded")
        r = subprocess.run(cmd, capture_output=True, text=True)
        outs = sorted((tmp / "out").glob("**/*.png")) if (tmp / "out").exists() else []
        if r.returncode != 0 or not outs:
            raise RuntimeError(f"paint job failed (exit {r.returncode}): {r.stderr[-400:]}")
        out_png.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(outs[0], out_png)
        try:
            return json.loads(r.stdout)
        except json.JSONDecodeError:
            return {}


def selftest() -> int:
    """Check the graph's wiring and that the shipped template matches graph(); no network."""
    checks = {}
    g = graph(["guide.png", "near.png", "sheet.png"], "Edit <Picture 1>: paint it", seed=7)
    loads = {n["inputs"]["image"]: k for k, n in g.items() if n["class_type"] == "LoadImage"}
    cond = next(n for n in g.values() if n["class_type"] == "PH3ImageConditioning")["inputs"]
    imgs = {k: v for k, v in cond.items() if k.startswith("images.")}
    checks["images_in_order"] = imgs == {"images.image_1": [loads["guide.png"], 0], "images.image_2": [loads["near.png"], 0],
                                         "images.image_3": [loads["sheet.png"], 0]}
    checks["prompt_wrapped"] = cond["prompt"] == "Aspect ratio: 1:1\nRequest: Edit <Picture 1>: paint it" \
        and (cond["width"], cond["height"]) == (0, 0) and cond["clip"] == ["4", 0] and cond["vae"] == ["5", 0]
    ks = next(n for n in g.values() if n["class_type"] == "SamplerCustomAdvanced")["inputs"]
    checks["latent_from_conditioning"] = ks["latent_image"] == ["9", 1]
    checks["sampler"] = (g[ks["sampler"][0]]["inputs"]["sampler_name"] == "er_sde"
                         and g[ks["noise"][0]]["inputs"]["noise_seed"] == 7
                         and g[ks["sigmas"][0]]["inputs"]["sigmas"] == SIGMAS
                         and len(SIGMAS.split(",")) == 9
                         and g[ks["guider"][0]]["class_type"] == "BasicGuider")
    shift = next(n for n in g.values() if n["class_type"] == "MiniMaxH3SigmaShift")["inputs"]
    lora = next(n for n in g.values() if n["class_type"] == "LoraLoaderModelOnly")["inputs"]
    clips = [n["inputs"] for n in g.values() if n["class_type"] == "CLIPLoader"]
    checks["model_chain"] = (lora["model"] == ["1", 0] and lora["lora_name"] == MODELS["lora"]
                             and lora["strength_model"] == 1.0 and shift["model"] == ["2", 0]
                             and (shift["shift_video"], shift["shift_audio"]) == (1.0, 1.0)
                             and g["10"]["inputs"]["model"] == ["3", 0]
                             and [c["clip_name"] for c in clips] == [MODELS["clip"]]
                             and all(c["type"] == "minimax" for c in clips))
    checks["no_upsampler_default"] = not any(n["class_type"] == "TextGenerateV2" for n in g.values())
    gu = graph(["guide.png", "near.png"], "p", upsample=True)
    tg = next(n for n in gu.values() if n["class_type"] == "TextGenerateV2")["inputs"]
    uclip = gu[tg["clip"][0]]["inputs"]
    checks["upsampler"] = (gu["9"]["inputs"]["prompt"] == ["7", 0] and tg["prompt"] == "Aspect ratio: 1:1\nRequest: p"
                           and uclip["clip_name"] == MODELS["upsampler"] and uclip["type"] == "minimax"
                           and (tg["sampling_mode"], tg["max_length"], tg["thinking"], tg["use_default_template"],
                                tg["mtp"]) == ("off", 1536, True, True, "auto")
                           and {k: v for k, v in tg.items() if k.startswith("images.")}
                           == {"images.image1": ["40", 0], "images.image2": ["41", 0]})
    links = [v for gr in (g, gu) for n in gr.values() for v in n["inputs"].values() if isinstance(v, list)]
    checks["links_resolve"] = all(v[0] in g or v[0] in gu for v in links) and all(
        v[0] in gr for gr in (g, gu) for n in gr.values() for v in n["inputs"].values() if isinstance(v, list))
    try:
        graph([], "p")
        checks["image_count"] = False
    except ValueError:
        checks["image_count"] = len([n for n in graph(["a.png"] * MAX_IMAGES, "p").values()
                                     if n["class_type"] == "LoadImage"]) == MAX_IMAGES
    m = load_models('{"unet": "my_unet.safetensors", "upsampler": "my_up.safetensors"}')
    gm = graph(["a.png", "b.png"], "p", models=m, upsample=True)
    checks["models_override"] = (gm["1"]["inputs"]["unet_name"] == "my_unet.safetensors"
                                 and gm["6"]["inputs"]["clip_name"] == "my_up.safetensors"
                                 and gm["5"]["inputs"]["vae_name"] == MODELS["vae"])
    try:
        load_models('{"text_encoder": "x"}')
        checks["models_unknown_key"] = False
    except ValueError:
        checks["models_unknown_key"] = True
    try:
        tpl = json.loads(TEMPLATE.read_text(encoding="utf-8"))
        checks["template_matches"] = (set(tpl) == {"client_id", "prompt"}
                                      and tpl["prompt"] == graph(*TEMPLATE_ARGS))
    except (OSError, json.JSONDecodeError):
        checks["template_matches"] = False
    ok = all(checks.values())
    print(json.dumps({"checks": checks, "pass": ok}))
    return 0 if ok else 2


class UsageParser(argparse.ArgumentParser):
    """Usage errors exit 1, never 2."""

    def error(self, message):
        self.print_usage(sys.stderr)
        self.exit(1, f"{self.prog}: error: {message}\n")


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv in (["--selftest"], ["selftest"]):
        return selftest()
    ap = UsageParser(prog="ph3_paint.py", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("images", type=Path, nargs="+",
                    help="the guide render (picture 1, its layout is kept), one or more references, then the output PNG")
    ap.add_argument("--prompt", required=True)
    ap.add_argument("--server", default=os.environ.get("COMFYUI_SERVER_URL"),
                    help="ComfyUI URL (default: the COMFYUI_SERVER_URL environment variable)")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--models", help="JSON file or inline JSON mapping unet/lora/clip/vae/upsampler to file names")
    ap.add_argument("--upsample", action="store_true", help="run the prompt upsampler first (slower; off by default)")
    ap.add_argument("--graph-only", action="store_true", help="print the API graph and exit")
    ap.add_argument("--selftest", action="store_true", help="check graph wiring and the template, no network")
    a = ap.parse_args(argv)
    if a.selftest:
        return selftest()
    if len(a.images) < 3:
        ap.error("give the guide, at least one reference and the output path")
    if len(a.images) - 1 > MAX_IMAGES:
        ap.error(f"at most {MAX_IMAGES} input images (the guide and {MAX_IMAGES - 1} references)")
    guide, refs, out = a.images[0], a.images[1:-1], a.images[-1]
    try:
        models = load_models(a.models)
    except (ValueError, OSError) as e:
        ap.error(str(e))
    if a.graph_only:
        print(json.dumps(graph([p.name for p in [guide, *refs]], a.prompt, a.seed, models=models,
                               upsample=a.upsample), indent=1))
        return 0
    for p in (guide, *refs):
        if not p.is_file():
            ap.error(f"image not found: {p}")
    try:
        paint(guide, refs, a.prompt, out, a.server, a.seed, models=models, upsample=a.upsample)
    except RuntimeError as e:
        print(e, file=sys.stderr)
        return 3
    print(out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
