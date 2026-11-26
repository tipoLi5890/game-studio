#!/usr/bin/env python3
"""openai_generate.py — the concept stage on the OpenAI Images API: one call, codex_generate.py's printed shape.

codex_generate.py stays the default (stage concept = codex). This runs when the project's .game-assets
configuration resolves concept to openai (stages.concept = "openai", or mode = "cloud"), or with --backend
openai. It goes through comfyui-asset-generation's backend_config.py and cloud_client.py: the model is
[cloud.openai] image_model, the key comes from the variable [cloud.openai] key_env names (OPENAI_API_KEY),
never from a file or a flag. With -i the call is an edit (/v1/images/edits: the images in prompt order,
--mask optional), else a generation (/v1/images/generations).

usage:
    openai_generate.py --prompt-file prompt.txt --out DEST.png [-i anchor.png ...] [--mask m.png]
        [--size 1536x1024] [--quality high] [--background transparent] [--expect-size WxH] [--job-log PATH]

A leading `$imagegen` (codex's tool tag) is dropped. --size is the API's: auto, 1024x1024, 1536x1024,
1024x1536, or WxH (both edges multiples of 16, ratio up to 3:1, at most 3840x2160 for the GPT Image 2
family); without it --expect-size is sent when it is such a size (else refused: pass --size), else nothing
(the API's auto). The format follows --out's suffix (.png, .webp, .jpg); --expect-size needs a .png.
Shared with codex_generate.py: --prompt / --prompt-file, --out, -i, --expect-size, --size-tolerance,
--timeout, --job-log; codex's -m, --no-probe, --shared-home and --keep-home have no meaning here.

Prints one JSON object with codex_generate.py's keys: out, size, alpha, images, new_images, elapsed_seconds,
model (the written file's C2PA softwareAgent, null when it carries none: never guessed), api_model (the
model id the call named), backend, endpoint, prompt_sha256, inputs, out_sha256, result (the answer's
non-image values: size, quality, usage) and record (tool, params {model, api_model, backend, endpoint,
prompt_sha256, options}, inputs, files, licence, verdict) for art-asset-registry. --job-log appends it with
ts and exit_code, no prompt text and no URL in it.

Exit codes: 0 one image written to --out; 1 a usage error, the stage resolving to codex (run
codex_generate.py), an invalid configuration, no key or a refused one (out of quota included), or
comfyui-asset-generation not installed beside this skill; 3 the API failed the call; 5 more than one image
(all written, see "images"); 6 the image is not --expect-size (written anyway). `--selftest` runs offline
against a fake API on 127.0.0.1 (exit 0 passed, 2 failed). Standard library only.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import codex_generate as cg  # noqa: E402  (the same skill: parse_size, png_info, image_model, emit, numbered)

CONFIG_DIR = HERE.parents[1] / "comfyui-asset-generation" / "scripts"
STAGE = "concept"
FORMATS = {".png": "png", ".webp": "webp", ".jpg": "jpeg", ".jpeg": "jpeg"}


def backend_config():
    """comfyui-asset-generation's backend_config.py; None when that skill is not installed beside this one."""
    if not (CONFIG_DIR / "backend_config.py").is_file():
        return None
    if str(CONFIG_DIR) not in sys.path:
        sys.path.append(str(CONFIG_DIR))
    import backend_config as bc
    return bc


def api_size(w: int, h: int) -> bool:
    """WxH the GPT Image 2 family takes: both edges multiples of 16, ratio up to 3:1, at most 3840x2160."""
    return w % 16 == 0 and h % 16 == 0 and max(w, h) <= 3 * min(w, h) and max(w, h) <= 3840 and min(w, h) <= 2160


def make_record(params: dict, inputs: list, files: list, verdict: str, licence=None) -> dict:
    rec = {"tool": {"skill": "codex-visual", "script": "openai_generate.py"}, "params": params, "inputs": inputs,
           "files": files, "verdict": verdict}
    if licence is not None:
        rec["licence"] = licence
    return rec


def build_parser():
    p = cg.UsageParser(prog="openai_generate.py", description=__doc__.split("\n")[0])
    source = p.add_mutually_exclusive_group(required=True)
    source.add_argument("--prompt")
    source.add_argument("--prompt-file", type=Path)
    p.add_argument("--out", required=True, type=Path, help="Where the image is written (.png, .webp, .jpg)")
    p.add_argument("-i", "--image", action="append", type=Path, default=[], help="Reference image; repeat in prompt order")
    p.add_argument("--mask", type=Path, help="An edit's mask (needs -i)")
    p.add_argument("--size", help="auto, 1024x1024, 1536x1024, 1024x1536 or WxH (default: --expect-size, else auto)")
    p.add_argument("--quality", choices=("low", "medium", "high", "xhigh", "max", "auto"))
    p.add_argument("--background", choices=("transparent", "opaque", "auto"))
    p.add_argument("--expect-size", type=cg.parse_size, metavar="WxH", help="Exit 6 when the image is not this size")
    p.add_argument("--size-tolerance", type=int, default=1, metavar="PX")
    p.add_argument("--backend", help="The flag layer of stage concept: openai (codex runs codex_generate.py)")
    p.add_argument("--timeout", type=float, default=600.0)
    p.add_argument("--root", type=Path, help="The project root (else GAME_ASSETS_ROOT, else found from here up)")
    p.add_argument("--job-log", type=Path, metavar="PATH")
    return p


def main(argv=None, env=None) -> int:
    args = build_parser().parse_args(argv)
    env = os.environ if env is None else env
    if args.mask and not args.image:
        build_parser().error("--mask needs at least one -i image to edit")
    missing = [str(p) for p in [*args.image, *([args.mask] if args.mask else [])] if not p.is_file()]
    if missing:
        build_parser().error(f"image not found: {', '.join(missing)}")
    fmt = FORMATS.get(args.out.suffix.lower())
    if fmt is None:
        build_parser().error(f"--out must end in {', '.join(FORMATS)}")
    if args.expect_size and fmt != "png":
        build_parser().error("--expect-size reads a PNG's size: write a .png --out")
    if args.expect_size and not args.size and not api_size(*args.expect_size):
        build_parser().error(f"--expect-size {args.expect_size[0]}x{args.expect_size[1]} is not a size the API "
                             "takes (both edges multiples of 16, ratio up to 3:1, at most 3840x2160): pass --size")
    raw = args.prompt if args.prompt is not None else args.prompt_file.read_text(encoding="utf-8")
    prompt_sha256 = hashlib.sha256(
        args.prompt.encode("utf-8", "surrogateescape") if args.prompt is not None
        else args.prompt_file.read_bytes()).hexdigest()
    prompt = re.sub(r"^\$imagegen\b\s*", "", raw.strip())
    secrets = cg.prompt_texts(raw, prompt)
    sent = [*args.image, *([args.mask] if args.mask else [])]
    inputs = [{"path": str(p.resolve()), "sha256": cg.sha256_file(p)} for p in sent]
    base = {"model": None, "api_model": None, "backend": None, "prompt_sha256": prompt_sha256, "inputs": inputs}

    def refuse(msg, code, verdict="harness", **extra):
        params = {"model": None, "api_model": base["api_model"], "backend": base["backend"],
                  "prompt_sha256": prompt_sha256}
        return cg.emit({"error": msg, **base, **extra, "record": make_record(params, inputs, [], verdict)},
                       code, args.job_log, secrets)

    bc = backend_config()
    if bc is None:
        return refuse("comfyui-asset-generation is not installed beside codex-visual: the OpenAI route needs its "
                      "backend_config.py and cloud_client.py; codex_generate.py needs neither", 1)
    try:
        res = bc.require(STAGE, args.backend, root=args.root or "auto", env=env, warn_to=sys.stderr)
    except bc.BackendError as e:
        return refuse(f"refused: {e}", 1)
    base["backend"] = res["backend"]
    if res["backend"] != "openai":
        return refuse(f"concept resolves to {res['backend']} ({res['source']}): run codex_generate.py; "
                      'stages.concept = "openai" in .game-assets/config.toml, mode = "cloud" or --backend openai '
                      "runs this one", 1)
    cc = bc.cloud_client()
    adapter = bc.adapter(res)
    base["api_model"] = bc.load(args.root or "auto", env).data["cloud"]["openai"]["image_model"]
    size = args.size or ("x".join(map(str, args.expect_size)) if args.expect_size else None)
    options = {"size": size, "quality": args.quality, "background": args.background, "output_format": fmt}
    arguments = {"prompt": prompt, **options}
    if args.image:
        arguments["images"] = [str(p) for p in args.image]
    if args.mask:
        arguments["mask"] = str(args.mask)
    variant = "edit" if args.image else "generate"
    work = Path(tempfile.mkdtemp(prefix="openai-generate-"))
    started = time.monotonic()
    try:
        try:
            rep = adapter.run(variant, arguments, work, stem="image", timeout=args.timeout, stage=STAGE, env=env)
        except cc.UsageError as e:
            return refuse(f"refused: {e}", 1)
        except cc.CloudError as e:
            fatal = str(e).startswith(cc.FATAL)
            return refuse(str(e), 1 if fatal else 3, "harness" if fatal else "failed")
        elapsed = round(time.monotonic() - started, 1)
        out = args.out.resolve()
        out.parent.mkdir(parents=True, exist_ok=True)
        written = []
        for k, src in enumerate(rep["outputs"]):
            dest = cg.numbered(out, k)
            shutil.move(src, dest)
            dims, alpha = cg.png_info(dest)
            written.append({"out": str(dest), "size": dims, "alpha": alpha,
                            "size_ok": cg.size_ok(dims, args.expect_size, args.size_tolerance),
                            "model": cg.image_model(dest)})
    finally:
        shutil.rmtree(work, ignore_errors=True)
    first = written[0]
    status = 5 if len(written) > 1 else 6 if first["size_ok"] is False else 0
    files = [{"path": w["out"], "sha256": cg.sha256_file(Path(w["out"])), "bytes": Path(w["out"]).stat().st_size}
             for w in written]
    params = {"model": first["model"], "api_model": rep["model"], "backend": "openai", "endpoint": rep["endpoint"],
              "prompt_sha256": prompt_sha256, "options": {k: v for k, v in options.items() if v is not None}}
    result = {"out": first["out"], "size": first["size"], "alpha": first["alpha"], "new_images": len(written),
              "elapsed_seconds": elapsed, "images": written, **base, "model": first["model"],
              "api_model": rep["model"], "endpoint": rep["endpoint"], "out_sha256": files[0]["sha256"],
              "result": rep["result"],
              "record": make_record(params, inputs, files, "green" if status == 0 else "failed",
                                    rep["record"].get("licence"))}
    if args.expect_size is not None:
        result["expect_size"] = list(args.expect_size)
        result["size_tolerance"] = args.size_tolerance
    if status == 5:
        result["error"] = f"the call produced {len(written)} images; all were written (see images) and none was chosen"
    elif status == 6:
        result["error"] = f"the image is {first['size']}, not {list(args.expect_size)}"
    return cg.emit(result, status, args.job_log, secrets, indent=2)


def selftest() -> int:
    import contextlib
    import io
    checks = {}
    bc = backend_config()
    if bc is None:
        print("openai_generate selftest: comfyui-asset-generation is not installed beside codex-visual; skipped")
        return 0
    cc = bc.cloud_client()
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        bare = td / "bare"
        bare.mkdir()
        proj = td / "proj"
        (proj / ".game-assets").mkdir(parents=True)
        (proj / ".game-assets" / "config.toml").write_text('[stages]\nconcept = "openai"\n', encoding="utf-8")
        ref = td / "anchor.png"
        ref.write_bytes(cc.tiny_png(32, 32))
        base_env = {k: v for k, v in os.environ.items() if not k.startswith("GAME_ASSETS_")
                    and k not in ("OPENAI_API_KEY",)}

        def call(argv, root=bare, drop=()):
            env = {**{k: v for k, v in os.environ.items() if k not in drop}, "GAME_ASSETS_ROOT": str(root)}
            for k in [k for k in env if k.startswith("GAME_ASSETS_") and k not in
                      ("GAME_ASSETS_ROOT", *cc.ENV_API.values())]:
                env.pop(k)
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                try:
                    code = main(argv, env)
                except SystemExit as e:
                    code = e.code
            text = out.getvalue()
            try:
                doc = json.loads(text) if text.strip() else {}
            except json.JSONDecodeError:
                doc = {}
            return code, doc, err.getvalue()

        saved_env = dict(os.environ)
        os.environ.clear()
        os.environ.update(base_env)
        try:
            with cc.FakeCloud() as fake:
                n0 = len(fake.requests)
                code, doc, _ = call(["--prompt", "$imagegen a courier", "--out", str(td / "z.png")])
                checks["zero_config_is_codex"] = code == 1 and "codex_generate.py" in doc.get("error", "") \
                    and doc.get("backend") == "codex" and len(fake.requests) == n0
                log = td / "jobs.jsonl"
                code, doc, _ = call(["--prompt", "$imagegen a hidden courier prompt", "--out", str(td / "g.png"),
                                     "--backend", "openai", "--expect-size", "256x192", "--quality", "high",
                                     "--job-log", str(log)])
                body = [r for r in fake.requests if r["method"] == "POST"][-1]["body"]
                checks["generate"] = code == 0 and Path(doc["out"]).is_file() and doc["size"] == [256, 192] \
                    and doc["api_model"] == "gpt-image-2.5-sunburst" and doc["backend"] == "openai" \
                    and doc["endpoint"] == "/v1/images/generations" and body["size"] == "256x192" \
                    and body["quality"] == "high" and not body["prompt"].startswith("$imagegen") \
                    and "response_format" not in body and doc["model"] is None \
                    and doc["out_sha256"] == cg.sha256_file(Path(doc["out"]))
                rec = doc.get("record", {})
                checks["record"] = rec.get("tool") == {"skill": "codex-visual", "script": "openai_generate.py"} \
                    and rec.get("licence") == bc.licence_of(STAGE, "openai") and rec.get("verdict") == "green" \
                    and rec["params"]["api_model"] == "gpt-image-2.5-sunburst" \
                    and rec["params"]["options"] == {"size": "256x192", "quality": "high", "output_format": "png"} \
                    and rec["files"][0]["sha256"] == doc["out_sha256"]
                logged = log.read_text(encoding="utf-8") if log.is_file() else ""
                checks["log_clean"] = logged.count("\n") == 1 and "hidden courier" not in logged \
                    and "127.0.0.1" not in logged and not any(k in logged for _, k in cc.FakeCloud.KEYS.values())
                code, doc, _ = call(["--prompt", "Image 1 is the style. Paint the courier", "--out", str(td / "e.webp"),
                                     "-i", str(ref)], root=proj)
                body = [r for r in fake.requests if r["method"] == "POST"][-1]
                checks["edit_from_config"] = code == 0 and body["path"] == "/v1/images/edits" \
                    and len(body["body"]["images"]) == 1 and body["body"]["output_format"] == "webp" \
                    and "size" not in body["body"] and doc["inputs"][0]["sha256"] == cg.sha256_file(ref) \
                    and Path(doc["out"]).suffix == ".webp"
                code, doc, _ = call(["--prompt", "x", "--out", str(td / "s.png"), "--backend", "openai",
                                     "--size", "128x128", "--expect-size", "256x256"])
                checks["size_mismatch_exit_6"] = code == 6 and Path(doc["out"]).is_file() \
                    and doc["record"]["verdict"] == "failed"
                code, doc, _ = call(["--prompt", "x", "--out", str(td / "k.png"), "--backend", "openai"],
                                    drop=("OPENAI_API_KEY",))
                checks["no_key_exit_1"] = code == 1 and "OPENAI_API_KEY" in doc.get("error", "")
                fake.mode = "unauthorized"
                code_u, doc_u, _ = call(["--prompt", "x", "--out", str(td / "u.png"), "--backend", "openai"])
                fake.mode = "reject"
                code_r, doc_r, _ = call(["--prompt", "a secret rejected prompt", "--out", str(td / "r.png"),
                                         "--backend", "openai"])
                fake.mode = "ok"
                checks["api_errors"] = code_u == 1 and doc_u["error"].startswith(cc.FATAL) and code_r == 3 \
                    and "secret rejected" not in json.dumps(doc_r) and "127.0.0.1" not in json.dumps(doc_r) \
                    and doc_r["record"]["verdict"] == "failed"
                code, _, err = call(["--prompt", "x", "--out", str(td / "m.png"), "--mask", str(ref)])
                checks["mask_needs_image"] = code == 1 and "--mask" in err
                n0 = len(fake.requests)
                code_a, _, err_a = call(["--prompt", "x", "--out", str(td / "a.png"), "--backend", "openai",
                                         "--expect-size", "1672x941"])
                code_w, _, err_w = call(["--prompt", "x", "--out", str(td / "w.webp"), "--backend", "openai",
                                         "--expect-size", "256x256"])
                code_s, doc_s, _ = call(["--prompt", "x", "--out", str(td / "s2.png"), "--backend", "openai",
                                         "--size", "1536x864", "--expect-size", "1536x864"])
                checks["expect_size_checked_locally"] = code_a == 1 and "pass --size" in err_a and code_w == 1 \
                    and ".png" in err_w and len(fake.requests) == n0 + 1 and code_s == 0 \
                    and doc_s["size"] == [1536, 864] and api_size(1536, 864) and not api_size(1254, 1254) \
                    and not api_size(4000, 1344)
        finally:
            os.environ.clear()
            os.environ.update(saved_env)
        global CONFIG_DIR
        saved_dir, CONFIG_DIR = CONFIG_DIR, td / "absent"
        try:
            code, doc, _ = call(["--prompt", "x", "--out", str(td / "a.png"), "--backend", "openai"])
        finally:
            CONFIG_DIR = saved_dir
        checks["without_comfyui_skill"] = code == 1 and "not installed" in doc.get("error", "")
    failed = [k for k, v in checks.items() if not v]
    for k, v in checks.items():
        print(f"{'ok  ' if v else 'FAIL'} {k}")
    print(f"openai_generate selftest: {len(checks) - len(failed)}/{len(checks)} passed")
    return 0 if not failed else 2


if __name__ == "__main__":
    if sys.argv[1:] in (["--selftest"], ["selftest"]):
        sys.exit(selftest())
    sys.exit(main())
