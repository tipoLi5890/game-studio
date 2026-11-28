#!/usr/bin/env python3
"""perf_run.py — sample one scene with perf_sampler.gd, headless and under a timeout.

  perf_run.py --project . --scene res://rooftop_route.tscn --out /tmp/perf/before.json --repeat 3
  perf_run.py --project . --scene res://rooftop_route.tscn --out /tmp/perf/after.json --repeat 3
  compare_runs.py --before /tmp/perf/before-*.json --after /tmp/perf/after-*.json --max-regress frame_usec:10
  perf_run.py --selftest          # a light and a heavy scene in a temp project (a `godot` row)

Each run is `godot --headless -l en --path PROJECT --fixed-fps 60 --quit-after N -s SAMPLER --
--scene=... --warmup=... --frames=... --out=... --label=...`; SAMPLER is the project's copy of
resources/perf_sampler.gd (--sampler, default res://perf/perf_sampler.gd). With --repeat K the
windows are OUT-1.json ... OUT-K.json. Godot exits 0 after script errors, so:

  PASS (0)        every run printed PERF_DONE, no marker line, exit 0, and wrote its window
  FAIL (2)        a SCRIPT ERROR / SHADER ERROR / ERROR / WARNING line (one containing an
                  --allow-warning text is shown, not failed), PERF_ERROR, or a crash: a signal or
                  negative exit, also after PERF_DONE (a custom monitor still registered at quit
                  does this)
  UNVERIFIED (3)  no binary (--godot PATH or GODOT_BIN), a wall-clock timeout, or no PERF_DONE
  1               usage

A headless run measures the CPU only: the dummy renderer draws nothing, so the render monitors
read 0 there. Standard library only.
"""
import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time

TOOL = "perf_run"
MARKER = re.compile(r"^\s*(SCRIPT ERROR:|SHADER ERROR:|ERROR:|WARNING:)|handle_crash:|Program crashed with signal")
ANSI = re.compile(r"\x1b\[[0-9;]*m")
DONE = re.compile(r"^PERF_DONE frames=(\d+) wall_s=(\S+) out=(.*)$", re.M)
ERROR = re.compile(r"^PERF_ERROR (.*)$", re.M)
HERE = os.path.dirname(os.path.abspath(__file__))


class UsageParser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        print(f"{TOOL}: usage: {message}", file=sys.stderr)
        sys.exit(1)


def resolve_godot(flag):
    path = flag or os.environ.get("GODOT_BIN") or ""
    if path.rstrip("/").endswith(".app") and os.path.isdir(path):
        path = os.path.join(path.rstrip("/"), "Contents", "MacOS", "Godot")
    return path


def outputs(out, repeat):
    if repeat == 1:
        return [os.path.abspath(out)]
    stem, ext = os.path.splitext(os.path.abspath(out))
    return [f"{stem}-{i}{ext or '.json'}" for i in range(1, repeat + 1)]


def one_run(godot, a, out):
    quit_after = a.quit_after or (a.warmup + a.frames + 600)
    cmd = [godot, "--headless", "-l", "en", "--path", a.project]
    if a.fixed_fps:
        cmd += ["--fixed-fps", str(a.fixed_fps)]
    cmd += ["--quit-after", str(quit_after), "-s", a.sampler, "--",
            f"--scene={a.scene}", f"--warmup={a.warmup}", f"--frames={a.frames}", f"--out={out}",
            f"--label={a.label or os.path.splitext(os.path.basename(out))[0]}"]
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=a.timeout)
        code, raw = r.returncode, r.stdout + b"\n" + r.stderr
    except subprocess.TimeoutExpired as e:
        code, raw = None, (e.stdout or b"") + b"\n" + (e.stderr or b"")
    return code, ANSI.sub("", raw.decode("utf-8", "replace"))


def run(a):
    godot = resolve_godot(a.godot)
    if not godot:
        print(f"{TOOL}: UNVERIFIED no Godot binary: pass --godot PATH or set GODOT_BIN")
        return 3
    if not (os.path.isfile(godot) or shutil.which(godot)):
        print(f"{TOOL}: UNVERIFIED {godot} is not an executable")
        return 3
    problems, unverified, written = [], [], []
    t0 = time.monotonic()
    for out in outputs(a.out, a.repeat):
        if os.path.exists(out):
            os.remove(out)
        code, text = one_run(godot, a, out)
        label = os.path.basename(out)
        if code is None:
            unverified.append(f"{label}: no quit within {a.timeout}s (wall clock)")
            continue
        lines = text.splitlines()
        for i, line in enumerate(lines):
            if MARKER.search(line):
                at = lines[i + 1].strip() if i + 1 < len(lines) and lines[i + 1].strip().startswith("at:") else ""
                item = line.strip() + (f" ({at})" if at else "")
                if line.strip().startswith("WARNING:") and any(t in line for t in a.allow_warning):
                    print(f"WARN {label}: {item}")
                else:
                    problems.append(f"{label}: marker: {item}")
        err = ERROR.search(text)
        done = DONE.search(text)
        if err:
            problems.append(f"{label}: PERF_ERROR {err.group(1)}")
        if code < 0 or code > 128:
            problems.append(f"{label}: Godot exited {code}: a crash{' after PERF_DONE' if done else ''}")
        elif done and code != 0:
            problems.append(f"{label}: exit {code} after PERF_DONE")
        if done and not err:
            if not os.path.isfile(out):
                problems.append(f"{label}: PERF_DONE, but {out} was not written")
            else:
                written.append(out)
                print(f"{label}: {done.group(1)} frames in {float(done.group(2)):.3f}s wall -> {out}")
        elif not err:
            unverified.append(f"{label}: no PERF_DONE line (exit {code})")
    took = time.monotonic() - t0
    for p in problems:
        print(f"FAIL {p}")
    if problems:
        print(f"{TOOL}: FAIL {len(problems)} problems in {a.repeat} runs ({took:.1f}s)")
        return 2
    if unverified:
        for u in unverified:
            print(f"UNVERIFIED {u}")
        print(f"{TOOL}: UNVERIFIED {len(unverified)} of {a.repeat} runs gave no window")
        return 3
    print(f"{TOOL}: PASS {len(written)} windows of {a.frames} frames ({took:.1f}s)")
    return 0


def parse(argv):
    ap = UsageParser(prog="perf_run.py", description=__doc__.split("\n")[0])
    ap.add_argument("--project", help="the Godot project folder")
    ap.add_argument("--scene", help="the scene to sample, as a res:// path")
    ap.add_argument("--out", help="the window file (with --repeat K: OUT-1.json ... OUT-K.json)")
    ap.add_argument("--sampler", default="res://perf/perf_sampler.gd", help="the project's copy of perf_sampler.gd")
    ap.add_argument("--frames", type=int, default=600, help="frames in the window (default 600)")
    ap.add_argument("--warmup", type=int, default=120, help="frames run before sampling (default 120)")
    ap.add_argument("--repeat", type=int, default=1, help="windows to take (default 1)")
    ap.add_argument("--label", help="written into each window (default its file name)")
    ap.add_argument("--fixed-fps", type=int, default=60, help="--fixed-fps (default 60; 0 for real time)")
    ap.add_argument("--quit-after", type=int, default=0, help="the backstop (default warmup + frames + 600)")
    ap.add_argument("--timeout", type=float, default=120.0, help="wall-clock seconds per run (default 120)")
    ap.add_argument("--godot", metavar="PATH", help="the Godot binary (default $GODOT_BIN)")
    ap.add_argument("--allow-warning", action="append", default=[], metavar="TEXT")
    a = ap.parse_args(argv)
    if not (a.project and a.scene and a.out):
        ap.error("--project, --scene and --out are required")
    if a.frames < 1 or a.repeat < 1 or a.warmup < 0:
        ap.error("--frames and --repeat must be at least 1, --warmup at least 0")
    return a


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] in (["selftest"], ["--selftest"]):
        return selftest()
    return run(parse(argv))


# ---------------------------------------------------------------- selftest

PROJECT = """config_version=5

[application]

config/name="GodotProfilingSelftest"

[debug]

gdscript/warnings/untyped_declaration=2
"""

SPARKS = """extends Node2D

@export var count: int = 10
@export var leak_monitor: bool = false
var total: float = 0.0


func _ready() -> void:
	for i: int in count:
		var spark := Node2D.new()
		spark.name = "Parcel%d" % i
		add_child(spark)
	Performance.add_custom_monitor(&"courier/parcels_active", func() -> int: return get_child_count())


func _exit_tree() -> void:
	if not leak_monitor and Performance.has_custom_monitor(&"courier/parcels_active"):
		Performance.remove_custom_monitor(&"courier/parcels_active")


func _process(delta: float) -> void:
	for child: Node in get_children():
		total += sin(float(child.get_index()) * delta)
"""


def scene(count, leak=False):
    return f"""[gd_scene format=3]

[ext_resource type="Script" path="sparks.gd" id="1"]

[node name="Route" type="Node2D"]
script = ExtResource("1")
count = {count}
leak_monitor = {'true' if leak else 'false'}
"""


def selftest():
    import contextlib
    import io
    import json
    godot = resolve_godot(None)
    if not godot:
        print(f"{TOOL}: UNVERIFIED selftest needs a Godot binary in GODOT_BIN")
        return 3
    tmp = tempfile.mkdtemp(prefix="perf-run-selftest-")
    project = os.path.join(tmp, "project")
    os.makedirs(os.path.join(project, "perf"))
    shutil.copyfile(os.path.join(os.path.dirname(HERE), "resources", "perf_sampler.gd"),
                    os.path.join(project, "perf", "perf_sampler.gd"))
    files = {"project.godot": PROJECT, "sparks.gd": SPARKS, "light.tscn": scene(10),
             "heavy.tscn": scene(3000), "leak.tscn": scene(10, leak=True)}
    for name, text in files.items():
        with open(os.path.join(project, name), "w", encoding="utf-8") as fh:
            fh.write(text)
    sys.path.insert(0, HERE)
    import compare_runs

    def call(fn, argv):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            try:
                code = fn(argv)
            except SystemExit as e:
                code = e.code
        return code, buf.getvalue()

    base = ["--project", project, "--frames", "200", "--warmup", "30"]
    light, heavy = os.path.join(tmp, "light.json"), os.path.join(tmp, "heavy.json")
    cases = [
        ("a light scene samples", main, base + ["--scene", "res://light.tscn", "--out", light, "--repeat", "2"],
         0, "PASS 2 windows"),
        ("a heavy scene samples", main, base + ["--scene", "res://heavy.tscn", "--out", heavy, "--repeat", "2"],
         0, "PASS 2 windows"),
        ("a monitor left registered crashes at quit", main,
         base + ["--scene", "res://leak.tscn", "--out", os.path.join(tmp, "leak.json")], 2, "a crash after PERF_DONE"),
        ("a missing scene", main, base + ["--scene", "res://nowhere.tscn", "--out", os.path.join(tmp, "x.json")],
         2, "PERF_ERROR cannot load the scene"),
        ("the backstop cuts the window", main,
         base + ["--scene", "res://light.tscn", "--out", os.path.join(tmp, "cut.json"), "--quit-after", "50"],
         3, "no PERF_DONE"),
        ("unknown flag", main, ["--no-such-flag"], 1, "usage"),
    ]
    failed = 0
    for label, fn, argv, want, text in cases:
        code, out = call(fn, argv)
        ok = code == want and text in out
        failed += not ok
        print(f"{'ok  ' if ok else 'FAIL'} {label}: exit {code} (want {want})"
              + ("" if ok else f"; wanted {text!r} in:\n{out[-2500:]}"))
    lw = [os.path.join(tmp, f"light-{i}.json") for i in (1, 2)]
    hw = [os.path.join(tmp, f"heavy-{i}.json") for i in (1, 2)]
    checks = []
    try:
        w = json.load(open(hw[0], encoding="utf-8"))
        series = w["series"]
        checks.append(("a window holds every frame of every series",
                       all(len(v) == 200 for v in series.values()) and w["fixed_fps"] == 60))
        checks.append(("the scene's custom monitor is sampled",
                       set(series.get("custom:courier/parcels_active", [])) == {3000}))
        checks.append(("headless draws nothing", set(series["render_total_draw_calls_in_frame"]) == {0}))
        checks.append(("the time monitors have not refreshed in a short window",
                       w["wall_s"] < 1.0 and set(series["time_process"]) == {0}))
    except (OSError, ValueError, KeyError) as e:
        checks.append((f"windows readable ({e})", False))
    for label, argv, want, text in (
        # light and heavy are two scenes standing in for before and after a change: --allow-mismatch
        ("compare: heavier is slower", ["--before", *lw, "--after", *hw, "--allow-mismatch",
                                        "--max-regress", "frame_usec:25"], 2,
         "max-regress frame_usec:25"),
        ("compare: node count grew", ["--before", *lw, "--after", *hw, "--allow-mismatch",
                                      "--max-regress", "object_node_count:0"], 2,
         "object_node_count"),
        ("compare: the same scene holds its node count", ["--before", lw[0], "--after", lw[1], "--max-regress",
                                                           "object_node_count:0"], 0, "PASS"),
        ("compare: time_process from a short window is refused", ["--before", *lw, "--after", *hw,
                                                                  "--allow-mismatch",
                                                                  "--max-regress", "time_process:10"], 1,
         "once per wall-clock second"),
    ):
        code, out = call(compare_runs.main, argv)
        checks.append((label, code == want and text in out))
    for label, ok in checks:
        failed += not ok
        print(f"{'ok  ' if ok else 'FAIL'} {label}")
    shutil.rmtree(tmp, ignore_errors=True)
    total = len(cases) + len(checks)
    print(f"selftest: {'PASS' if not failed else 'FAIL'} {total - failed}/{total} checks")
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())
