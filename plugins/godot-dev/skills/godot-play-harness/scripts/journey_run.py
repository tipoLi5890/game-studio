#!/usr/bin/env python3
"""journey_run.py — run one Godot journey under a timeout and judge it from what it printed.

  journey_run.py --project . --journey res://journeys/approach_gate_journey.gd --out /tmp/journeys \\
      --seed 7 --max vel.x:260 --milestone arrival --monotonic state:approach,passed
  journey_run.py --project . --journey res://journeys/approach_gate_journey.gd --out /tmp/j \\
      --windowed --capture               # a small window on a desktop session: milestone PNGs
  journey_run.py --selftest [--windowed] # builds a courier route in a temp project (a `godot` row)

The run is `godot --headless -l en --path PROJECT --fixed-fps 60 --quit-after FRAMES --
--journey=RES --journey-out=OUT ...`: the Situations autoload (resources/situations.gd) loads the
journey, which enters its situation, drives input, records `OUT/<journey>/timeline.jsonl` and
prints `JOURNEY_DONE journey=... samples=N violations=V timeline=PATH`. Godot exits 0 after
script errors, so the exit code decides nothing alone:

  FAIL (2)        any SCRIPT ERROR / SHADER ERROR / ERROR / WARNING line (a WARNING containing an
                  --allow-warning text is shown as WARN instead), a crash (a signal exit, or
                  a negative code, even after the sentinel), a journey violation, a timeline that
                  breaks timeline/1, or a broken report rule (the rules of timeline_report.py)
  UNVERIFIED (3)  no binary (--godot PATH or GODOT_BIN), a wall-clock timeout, or no JOURNEY_DONE
                  line: the journey did not finish before --quit-after, so nothing was judged
  PASS (0)        the sentinel, no marker, no violation, every rule held
  1               usage, or refused input (--movie or --capture without --windowed: headless
                  renders nothing and --write-movie crashes there)

A windowed run (--windowed) opens a window of --resolution at 0,0 on a desktop session; keep it
out of CI. --movie FILE adds --write-movie FILE (a PNG sequence for a .png path).
Standard library only; it imports timeline_report.py from this folder.
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import timeline_report  # noqa: E402  (beside this file)

TOOL = "journey_run"
MARKER = re.compile(r"^\s*(SCRIPT ERROR:|SHADER ERROR:|ERROR:|WARNING:)|handle_crash:|Program crashed with signal")
ANSI = re.compile(r"\x1b\[[0-9;]*m")
SENTINEL = re.compile(r"^JOURNEY_DONE journey=(\S+) samples=(\d+) violations=(\d+) timeline=(.*)$", re.M)
OPENED = re.compile(r"^\[JOURNEY\] OPEN (\S+) (.+)$", re.M)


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


def markers(text, allowed):
    """(failing marker lines, allowed warning lines), each with its `at:` line, in order."""
    lines, bad, warn = text.splitlines(), [], []
    for i, line in enumerate(lines):
        if not MARKER.search(line):
            continue
        nxt = lines[i + 1].strip() if i + 1 < len(lines) and lines[i + 1].strip().startswith("at:") else ""
        item = line.strip() + (f" ({nxt})" if nxt else "")
        target = warn if line.strip().startswith("WARNING:") and any(a in line for a in allowed) else bad
        if item not in target:
            target.append(item)
    return bad, warn


def build_command(godot, a):
    cmd = [godot] + ([] if a.windowed else ["--headless"]) + ["-l", "en", "--path", a.project]
    if a.fixed_fps:
        cmd += ["--fixed-fps", str(a.fixed_fps)]
    cmd += ["--quit-after", str(a.frames)]
    if a.windowed:
        cmd += ["--resolution", a.resolution, "--position", "0,0"]
    if a.movie:
        cmd += ["--write-movie", os.path.abspath(a.movie)]
    user = [f"--journey={a.journey}", f"--journey-out={os.path.abspath(a.out)}"]
    if a.seed is not None:
        user.append(f"--seed={a.seed}")
    if a.capture:
        user.append("--capture")
    return cmd + ["--"] + user + list(a.extra)


def run(a):
    """Run and judge one journey; print the verdict line; return the exit code."""
    godot = resolve_godot(a.godot)
    if not godot:
        print(f"{TOOL}: UNVERIFIED no Godot binary: pass --godot PATH or set GODOT_BIN")
        return 3
    if not (os.path.isfile(godot) or shutil.which(godot)):
        print(f"{TOOL}: UNVERIFIED {godot} is not an executable")
        return 3
    if not os.path.isfile(os.path.join(a.project, "project.godot")):
        print(f"{TOOL}: refused: {a.project} has no project.godot", file=sys.stderr)
        return 1
    cmd = build_command(godot, a)
    os.makedirs(a.out, exist_ok=True)
    t0 = time.monotonic()
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=a.timeout)
        code, out = r.returncode, (r.stdout + b"\n" + r.stderr)
    except subprocess.TimeoutExpired as e:
        code, out = None, (e.stdout or b"") + b"\n" + (e.stderr or b"")
    except OSError as e:
        print(f"{TOOL}: UNVERIFIED {godot} did not start: {e}")
        return 3
    text = ANSI.sub("", out.decode("utf-8", "replace"))
    took = time.monotonic() - t0
    for line in text.splitlines():
        if line.startswith(("[JOURNEY]", "[SITUATION]", "JOURNEY_DONE")):
            print(line)
    bad, warn = markers(text, a.allow_warning)
    for w in warn:
        print(f"WARN {w}")
    problems = [f"marker: {m}" for m in bad]
    done = SENTINEL.search(text)
    opened = OPENED.search(text)
    timeline = done.group(4).strip() if done else (opened.group(2).strip() if opened else "")
    if code is None:
        print(f"{TOOL}: UNVERIFIED Godot did not quit within {a.timeout}s (wall clock)")
        return 3
    if code < 0 or code > 128:
        problems.append(f"Godot exited {code}: a crash{' after the sentinel' if done else ''}")
    elif done and code not in (0, 1):
        problems.append(f"Godot exited {code} after JOURNEY_DONE (the journey quits 0 or 1)")
    if timeline and os.path.isfile(timeline):
        # An unfinished run is UNVERIFIED, not FAIL: its missing end line is the reason, so only
        # the rules it broke in what it did record count against it.
        unfinished_ok = a.allow_unfinished
        a.allow_unfinished = unfinished_ok or not done
        try:
            report_code, summary = timeline_report.report(timeline, a)
        except timeline_report.Refused as e:
            print(f"{TOOL}: refused: {e}", file=sys.stderr)
            return 1
        finally:
            a.allow_unfinished = unfinished_ok
        if report_code == 2:
            problems.append(f"report: {summary}")
    elif done:
        problems.append(f"JOURNEY_DONE names {timeline!r}, which does not exist")
    if done and int(done.group(3)) > 0:
        problems.append(f"the journey reported {done.group(3)} violations")
    if a.capture and a.windowed and done and not any(p.endswith(".png") for p in _pngs(timeline)):
        problems.append("--capture was given, but the journey saved no PNG beside the timeline")
    for p in problems:
        print(f"FAIL {p}")
    if problems:
        print(f"{TOOL}: FAIL {len(problems)} problems; exit {code} in {took:.1f}s")
        return 2
    if not done:
        print(f"{TOOL}: UNVERIFIED no JOURNEY_DONE line (exit {code} in {took:.1f}s): the journey did not "
              f"finish before --quit-after {a.frames}, or never started")
        return 3
    print(f"{TOOL}: PASS journey={done.group(1)} samples={done.group(2)} violations=0 "
          f"rules={timeline_report.rule_count(a)} in {took:.1f}s")
    return 0


def _pngs(timeline):
    folder = os.path.dirname(timeline) if timeline else ""
    return [os.path.join(folder, f) for f in sorted(os.listdir(folder))] if folder and os.path.isdir(folder) else []


def parse(argv):
    ap = UsageParser(prog="journey_run.py", description=__doc__.split("\n")[0])
    ap.add_argument("--project", help="the Godot project folder (holds project.godot)")
    ap.add_argument("--journey", help="the journey's Node script, as a res:// path")
    ap.add_argument("--out", help="where timelines go; the journey writes OUT/<journey>/timeline.jsonl")
    ap.add_argument("--godot", metavar="PATH", help="the Godot binary (default $GODOT_BIN)")
    ap.add_argument("--frames", type=int, default=3600, help="--quit-after backstop in frames (default 3600)")
    ap.add_argument("--timeout", type=float, default=120.0, help="wall-clock seconds (default 120)")
    ap.add_argument("--fixed-fps", type=int, default=60, help="--fixed-fps (default 60; 0 for real time)")
    ap.add_argument("--seed", help="passed to the journey as --seed=N")
    ap.add_argument("--windowed", action="store_true", help="a windowed run (no --headless): frames exist")
    ap.add_argument("--resolution", default="64x48", help="window size for --windowed (default 64x48)")
    ap.add_argument("--capture", action="store_true", help="ask the journey to save milestone PNGs (needs --windowed)")
    ap.add_argument("--movie", metavar="FILE", help="--write-movie FILE (needs --windowed)")
    ap.add_argument("--allow-warning", action="append", default=[], metavar="TEXT",
                    help="a WARNING line containing TEXT is shown, not failed (repeatable)")
    timeline_report.add_rule_arguments(ap)
    ap.add_argument("extra", nargs="*", help="after --: more arguments for the journey")
    a = ap.parse_args(argv)
    if not (a.project and a.journey and a.out):
        ap.error("--project, --journey and --out are required")
    if not a.journey.startswith("res://"):
        ap.error("--journey takes a res:// path")
    a.before = None
    return a


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] in (["selftest"], ["--selftest"]):
        return selftest(windowed="--windowed" in argv[1:])
    a = parse(argv)
    if (a.movie or a.capture) and not a.windowed:
        print(f"{TOOL}: refused: --movie and --capture need --windowed (a headless run renders nothing, "
              "and --write-movie crashes under --headless)", file=sys.stderr)
        return 1
    return run(a)


# ---------------------------------------------------------------- selftest

FIXTURE_PROJECT = """config_version=5

[application]

config/name="GodotPlayHarnessSelftest"
run/main_scene="res://rooftop_route.tscn"

[autoload]

Situations="*res://harness/situations.gd"

[debug]

gdscript/warnings/untyped_declaration=2

[harness]

situations_script="res://journeys/courier_situations.gd"

[input]

move_right={
"deadzone": 0.2,
"events": [Object(InputEventKey,"device":-1,"physical_keycode":68)]
}
jump={
"deadzone": 0.2,
"events": [Object(InputEventKey,"device":-1,"physical_keycode":32)]
}
"""

FIXTURE_ROUTE = """extends Node2D

var phase: String = "depot"
var parcels: int = 3


func _ready() -> void:
	var gate: Area2D = $Gate
	gate.body_entered.connect(_on_gate_body_entered)
	for raw: String in OS.get_cmdline_user_args():
		if raw == "--fixture-gate=far":
			gate.position.x = 5000.0
		elif raw == "--fixture-break=shape":
			($Gate/Shape as CollisionShape2D).disabled = true
		elif raw == "--fixture-break=probe":
			var gone: Node = null
			Situations.probe.register("broken", func() -> int: return gone.get_child_count())


func start_at(marker: String) -> void:
	var courier: CharacterBody2D = $Courier
	courier.global_position = (get_node(NodePath(marker)) as Marker2D).global_position
	courier.velocity = Vector2.ZERO
	phase = "approach" if marker == "GateApproach" else "depot"


func _on_gate_body_entered(body: Node2D) -> void:
	if body.name == &"Courier" and phase == "approach":
		phase = "passed"
"""

FIXTURE_COURIER = """extends CharacterBody2D

const RUN_SPEED := 200.0
const JUMP_SPEED := 320.0
const GRAVITY := 980.0


func _physics_process(delta: float) -> void:
	velocity.x = Input.get_axis("ui_left", "move_right") * RUN_SPEED
	if is_on_floor() and Input.is_action_just_pressed("jump"):
		velocity.y = -JUMP_SPEED
	else:
		velocity.y += GRAVITY * delta
	move_and_slide()
"""

FIXTURE_SCENE = """[gd_scene format=3]

[ext_resource type="Script" path="route.gd" id="1"]
[ext_resource type="Script" path="courier.gd" id="2"]

[sub_resource type="RectangleShape2D" id="body"]
size = Vector2(16, 32)

[sub_resource type="RectangleShape2D" id="ledge"]
size = Vector2(12000, 20)

[sub_resource type="RectangleShape2D" id="gate"]
size = Vector2(20, 60)

[node name="Route" type="Node2D"]
script = ExtResource("1")

[node name="Depot" type="Marker2D" parent="."]
position = Vector2(0, -20)

[node name="GateApproach" type="Marker2D" parent="."]
position = Vector2(280, -20)

[node name="Ledge" type="StaticBody2D" parent="."]
position = Vector2(0, 10)

[node name="Shape" type="CollisionShape2D" parent="Ledge"]
shape = SubResource("ledge")

[node name="Gate" type="Area2D" parent="."]
position = Vector2(400, -40)

[node name="Shape" type="CollisionShape2D" parent="Gate"]
shape = SubResource("gate")

[node name="Courier" type="CharacterBody2D" parent="."]
position = Vector2(0, -20)
script = ExtResource("2")

[node name="Shape" type="CollisionShape2D" parent="Courier"]
shape = SubResource("body")

[node name="Camera" type="Camera2D" parent="Courier"]
"""


def build_fixture(root):
    """A courier route project holding the skill's shipped resources and templates, unchanged."""
    skill = os.path.dirname(HERE)
    os.makedirs(os.path.join(root, "harness"))
    os.makedirs(os.path.join(root, "journeys"))
    for name in ("situations.gd", "game_probe.gd", "journey_recorder.gd"):
        shutil.copyfile(os.path.join(skill, "resources", name), os.path.join(root, "harness", name))
    for name in ("courier_situations.gd", "approach_gate_journey.gd"):
        shutil.copyfile(os.path.join(skill, "templates", name), os.path.join(root, "journeys", name))
    for name, text in (("project.godot", FIXTURE_PROJECT), ("route.gd", FIXTURE_ROUTE),
                       ("courier.gd", FIXTURE_COURIER), ("rooftop_route.tscn", FIXTURE_SCENE)):
        with open(os.path.join(root, name), "w", encoding="utf-8") as fh:
            fh.write(text)


def contract_out():
    folder = (os.environ.get("GAME_STUDIO_CONTRACT_OUT") or os.environ.get("UNITY_DEV_CONTRACT_OUT")
              or os.path.join(tempfile.gettempdir(), "game-studio-contract-samples"))
    os.makedirs(folder, exist_ok=True)
    return folder


def _samples_without_clock(path):
    rows = [json.loads(line) for line in open(path, encoding="utf-8") if line.strip()]
    return [{k: v for k, v in r.items() if k != "ut"} for r in rows if "n" in r]


def selftest(windowed=False):
    import contextlib
    import io
    godot = resolve_godot(None)
    if not godot:
        print(f"{TOOL}: UNVERIFIED selftest needs a Godot binary in GODOT_BIN (or run journey_run.py with --godot)")
        return 3
    tmp = tempfile.mkdtemp(prefix="journey-run-selftest-")
    project = os.path.join(tmp, "project")
    os.makedirs(project)
    build_fixture(project)
    journey = "res://journeys/approach_gate_journey.gd"

    def call(*extra, out="out", env_godot=True):
        argv = ["--project", project, "--journey", journey, "--out", os.path.join(tmp, out)] + list(extra)
        saved = os.environ.get("GODOT_BIN")
        if not env_godot:
            os.environ.pop("GODOT_BIN", None)
        buf = io.StringIO()
        try:
            with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
                try:
                    code = main(argv)
                except SystemExit as e:
                    code = e.code
        finally:
            if saved is not None:
                os.environ["GODOT_BIN"] = saved
        return code, buf.getvalue()

    timeline = lambda out: os.path.join(tmp, out, "approach-gate", "timeline.jsonl")
    rules = ["--max", "vel.x:260", "--milestone", "arrival", "--monotonic", "state:approach,passed",
             "--no-null", "cam", "--together", "gate,gate_shape"]
    cases = [
        ("a clean journey passes", ("--seed", "7", *rules), "a7", 0, "journey_run: PASS journey=approach-gate"),
        ("the same seed again", ("--seed", "7"), "b7", 0, "PASS"),
        ("another seed", ("--seed", "8"), "c8", 0, "PASS"),
        ("a report rule broken", ("--seed", "7", "--max", "speed:250"), "rule", 2, "max speed:250"),
        ("the gate never reached", ("--seed", "7", "--", "--fixture-gate=far"), "far", 2,
         "never passed the gate"),
        ("a readiness member never true", ("--", "--fixture-break=shape"), "shape", 2,
         "TIMEOUT gate-approach not ready after"),
        ("a script error in a probe value", ("--seed", "7", "--", "--fixture-break=probe"), "probe", 2,
         "marker: SCRIPT ERROR: Cannot call method 'get_child_count' on a null value."),
        ("the backstop ends an unfinished run", ("--frames", "200", "--", "--fixture-gate=far"), "cut", 3,
         "UNVERIFIED no JOURNEY_DONE line"),
        ("no binary", (), "nobin", 3, "UNVERIFIED no Godot binary"),
        ("a movie needs a window", ("--movie", os.path.join(tmp, "m.png")), "movie", 1, "need --windowed"),
        ("unknown flag", ("--no-such-flag",), "x", 1, "usage"),
    ]
    if windowed:
        cases.append(("windowed capture and movie", ("--windowed", "--capture", "--seed", "7",
                                                     "--movie", os.path.join(tmp, "movie", "route.png")),
                      "win", 0, "[JOURNEY] FRAME"))
        os.makedirs(os.path.join(tmp, "movie"))
    failed = 0
    for label, extra, out, want, text in cases:
        code, output = call(*extra, out=out, env_godot=(out != "nobin"))
        ok = code == want and text in output
        failed += not ok
        print(f"{'ok  ' if ok else 'FAIL'} {label}: exit {code} (want {want})"
              + ("" if ok else f"; wanted {text!r} in:\n{output[-3000:]}"))
    checks = []
    try:
        a7, b7, c8 = (_samples_without_clock(timeline(o)) for o in ("a7", "b7", "c8"))
        checks.append(("seed 7 twice gives the same samples (ut aside)", a7 == b7 and len(a7) > 0))
        checks.append(("seed 8 gives other samples", a7 != c8))
        cut = open(timeline("cut"), encoding="utf-8").read().splitlines()
        checks.append(("the cut run kept its meta line and has no end line",
                       '"meta":true' in cut[0] and '"end":true' not in cut[-1]))
    except (OSError, ValueError) as e:
        checks.append((f"timelines readable ({e})", False))
    if windowed:
        shots = [f for f in os.listdir(os.path.join(tmp, "win", "approach-gate")) if f.endswith(".png")]
        frames = [f for f in os.listdir(os.path.join(tmp, "movie")) if f.endswith(".png")]
        png = lambda p: open(p, "rb").read(8) == b"\x89PNG\r\n\x1a\n"
        checks.append(("a milestone PNG was saved", bool(shots) and png(os.path.join(tmp, "win", "approach-gate", shots[0]))))
        checks.append(("--write-movie wrote PNG frames", len(frames) > 10))
    for label, ok in checks:
        failed += not ok
        print(f"{'ok  ' if ok else 'FAIL'} {label}")
    if os.path.isfile(timeline("a7")):
        sample = os.path.join(contract_out(), "journey_run__approach-gate.timeline.jsonl")
        shutil.copyfile(timeline("a7"), sample)
        print(f"selftest-output: {sample}")
    shutil.rmtree(tmp, ignore_errors=True)
    total = len(cases) + len(checks)
    print(f"selftest: {'PASS' if not failed else 'FAIL'} {total - failed}/{total} checks")
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())
