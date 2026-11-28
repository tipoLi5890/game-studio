#!/usr/bin/env python3
"""compare_runs.py — before and after windows of perf_sampler.gd in, a verdict on the change out.

  compare_runs.py --before b1.json b2.json b3.json --after a1.json a2.json a3.json \\
      --max-regress frame_usec:10 --max-regress object_node_count:0
  compare_runs.py --before b1.json b2.json --after a1.json a2.json --expect-drop frame_usec:20
  compare_runs.py --after a1.json --budget frame_usec:2000

A window is the JSON `perf_sampler.gd` writes (format perf-window/1): per-frame series of
`frame_usec`, the Performance monitors and `custom:<id>` monitors. Each window gives one number
per monitor (--stat, default the median of its frames); a side's value is the median of its
windows, and its spread (largest minus smallest window) is the noise the delta must clear.

Rules (each repeatable):
  --max-regress MON:PCT   after may exceed before by at most PCT percent. A larger rise fails only
                          when it is also larger than the spread of either side: within the noise it
                          passes with a NOTE that says so
  --expect-drop MON:PCT   after is at least PCT percent below before and the drop clears the noise;
                          needs two or more windows per side (a claim of a speed-up from one run
                          each is refused)
  --budget MON:VALUE      every after window's --budget-stat (default p95) is at most VALUE

Refused (exit 1): windows of different scenes, frame counts, warm-ups, displays or fixed steps
(unless --allow-mismatch); a time_* monitor (time_fps, time_process, time_physics_process) from a
window shorter than 2 s of wall time, since the engine refreshes those once a second and they read
1.0 or 0.0 before the first refresh; a rule with no window to judge.

Exit codes: 0 every rule held · 2 a rule broke, or a monitor a rule names is missing · 3 a file
is missing or not a perf window (nothing verified) · 1 usage or refused input.
`compare_runs.py selftest` (or --selftest) builds synthetic windows; standard library only.
"""
import argparse
import json
import os
import statistics
import sys
import tempfile

TOOL = "compare_runs"
TIME_MONITORS = ("time_fps", "time_process", "time_physics_process", "time_navigation_process")
MATCH_KEYS = ("scene", "frames", "warmup", "display", "fixed_fps")


class UsageParser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        print(f"{TOOL}: usage: {message}", file=sys.stderr)
        sys.exit(1)


class Refused(Exception):
    pass


class Unreadable(Exception):
    pass


def load_window(path):
    try:
        with open(path, encoding="utf-8") as fh:
            w = json.load(fh)
    except OSError as e:
        raise Unreadable(f"cannot read {path}: {e.strerror or e}")
    except json.JSONDecodeError as e:
        raise Unreadable(f"{path} is not JSON: {e}")
    if not isinstance(w, dict) or w.get("format") != "perf-window/1":
        raise Unreadable(f"{path} is not a perf window (format perf-window/1)")
    series = w.get("series")
    if not isinstance(series, dict) or not isinstance(w.get("frames"), int):
        raise Unreadable(f"{path}: a perf window needs frames and series")
    for name, values in series.items():
        if not isinstance(values, list) or len(values) != w["frames"]:
            raise Unreadable(f"{path}: series {name} has {len(values) if isinstance(values, list) else '?'} "
                             f"values for {w['frames']} frames")
    w["_path"] = path
    return w


def window_stat(values, stat):
    nums = sorted(float(v) for v in values if isinstance(v, (int, float)) and not isinstance(v, bool))
    if not nums:
        return None
    if stat == "median":
        return statistics.median(nums)
    if stat == "mean":
        return statistics.fmean(nums)
    if stat == "max":
        return nums[-1]
    if stat == "p95":
        return nums[min(len(nums) - 1, int(round(0.95 * (len(nums) - 1))))]
    raise Refused(f"unknown stat {stat}")


def side(windows, monitor, stat):
    """(value, spread, per-window values) or None when a window lacks the monitor."""
    per = []
    for w in windows:
        if monitor not in w["series"]:
            return None
        v = window_stat(w["series"][monitor], stat)
        if v is None:
            return None
        per.append(v)
    return statistics.median(per), (max(per) - min(per)) if len(per) > 1 else 0.0, per


def split_rule(text, what):
    mon, sep, value = text.rpartition(":")
    if not sep or not mon:
        raise Refused(f"bad {what} {text!r}: write MONITOR:NUMBER")
    try:
        return mon, float(value)
    except ValueError:
        raise Refused(f"bad {what} {text!r}: {value!r} is not a number")


def check_time_monitor(monitor, windows):
    if monitor in TIME_MONITORS:
        short = [w for w in windows if float(w.get("wall_s") or 0.0) < 2.0]
        if short:
            raise Refused(f"{monitor} refreshes once per wall-clock second; {short[0]['_path']} lasted "
                          f"{short[0].get('wall_s')} s. Judge frame_usec, or sample at least 2 s of wall time")


def compare(a):
    before = [load_window(p) for p in a.before]
    after = [load_window(p) for p in a.after]
    every = before + after
    if not after:
        raise Refused("pass --after with at least one window")
    if not a.allow_mismatch:
        for key in MATCH_KEYS:
            values = {json.dumps(w.get(key)) for w in every}
            if len(values) > 1:
                raise Refused(f"the windows differ in {key} ({', '.join(sorted(values))}): compare the same "
                              "moment, sampled the same way, or pass --allow-mismatch")
    problems, notes, rows = [], [], []
    for spec in a.max_regress + a.expect_drop:
        mon, _ = split_rule(spec, "rule")
        check_time_monitor(mon, every)
    for spec in a.max_regress:
        mon, pct = split_rule(spec, "--max-regress")
        if not before:
            raise Refused("--max-regress needs --before windows")
        b, ab = side(before, mon, a.stat), side(after, mon, a.stat)
        if b is None or ab is None:
            problems.append(f"max-regress {spec}: {mon} is missing from a window")
            continue
        delta, allowed, noise = ab[0] - b[0], abs(b[0]) * pct / 100.0, max(b[1], ab[1])
        rows.append((mon, b, ab))
        if delta > allowed and delta > noise:
            problems.append(f"max-regress {spec}: {mon} {a.stat} {b[0]:.3f} -> {ab[0]:.3f} "
                            f"({delta:+.3f}, allowed {allowed:.3f}, noise {noise:.3f})")
        elif delta > allowed:
            notes.append(f"max-regress {spec}: {mon} rose {delta:+.3f}, past {pct}% but within the noise "
                         f"({noise:.3f}): not shown to be a regression; run more windows")
    for spec in a.expect_drop:
        mon, pct = split_rule(spec, "--expect-drop")
        if len(before) < 2 or len(after) < 2:
            raise Refused(f"--expect-drop {spec} needs two or more windows on each side: one run each "
                          "cannot separate a speed-up from noise")
        b, ab = side(before, mon, a.stat), side(after, mon, a.stat)
        if b is None or ab is None:
            problems.append(f"expect-drop {spec}: {mon} is missing from a window")
            continue
        drop, wanted, noise = b[0] - ab[0], abs(b[0]) * pct / 100.0, max(b[1], ab[1])
        rows.append((mon, b, ab))
        if drop < wanted or drop <= noise:
            problems.append(f"expect-drop {spec}: {mon} {a.stat} {b[0]:.3f} -> {ab[0]:.3f} "
                            f"(drop {drop:.3f}, wanted {wanted:.3f}, noise {noise:.3f})")
    for spec in a.budget:
        mon, limit = split_rule(spec, "--budget")
        check_time_monitor(mon, after)
        for w in after:
            if mon not in w["series"]:
                problems.append(f"budget {spec}: {mon} is missing from {w['_path']}")
                break
            v = window_stat(w["series"][mon], a.budget_stat)
            if v is None or v > limit:
                problems.append(f"budget {spec}: {w['_path']} {a.budget_stat} {v}")
                break
    return before, after, problems, notes, rows


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] in (["selftest"], ["--selftest"]):
        return selftest()
    ap = UsageParser(prog="compare_runs.py", description=__doc__.split("\n")[0])
    ap.add_argument("--before", nargs="+", default=[], metavar="WINDOW")
    ap.add_argument("--after", nargs="+", default=[], metavar="WINDOW")
    ap.add_argument("--max-regress", action="append", default=[], metavar="MON:PCT")
    ap.add_argument("--expect-drop", action="append", default=[], metavar="MON:PCT")
    ap.add_argument("--budget", action="append", default=[], metavar="MON:VALUE")
    ap.add_argument("--stat", default="median", choices=("median", "mean", "p95", "max"))
    ap.add_argument("--budget-stat", default="p95", choices=("median", "mean", "p95", "max"))
    ap.add_argument("--allow-mismatch", action="store_true")
    a = ap.parse_args(argv)
    try:
        before, after, problems, notes, rows = compare(a)
    except Refused as e:
        print(f"{TOOL}: refused: {e}", file=sys.stderr)
        return 1
    except Unreadable as e:
        print(f"{TOOL}: UNVERIFIED {e}")
        return 3
    if rows:
        width = max(len(r[0]) for r in rows)
        print(f"  {'monitor'.ljust(width)}  {'before':>12} {'after':>12} {'delta':>12} {'delta%':>8} "
              f"{'spread b':>10} {'spread a':>10}  ({a.stat} of each window, median of windows)")
        for mon, b, ab in dict(((r[0], r) for r in rows)).values():
            pct = (ab[0] - b[0]) / b[0] * 100.0 if b[0] else float("nan")
            print(f"  {mon.ljust(width)}  {b[0]:12.3f} {ab[0]:12.3f} {ab[0] - b[0]:+12.3f} {pct:+7.1f}% "
                  f"{b[1]:10.3f} {ab[1]:10.3f}")
    for n in notes:
        print(f"NOTE {n}")
    for p in problems:
        print(f"FAIL {p}")
    n_rules = len(a.max_regress) + len(a.expect_drop) + len(a.budget)
    summary = f"{n_rules} rules, {len(before)} before and {len(after)} after windows"
    if problems:
        print(f"{TOOL}: FAIL {len(problems)} of {summary}")
        return 2
    print(f"{TOOL}: PASS {summary}")
    return 0


# ---------------------------------------------------------------- selftest


def _window(folder, name, frame_usec, nodes=100, wall_s=0.05, scene="res://rooftop_route.tscn", custom=None):
    frames = len(frame_usec)
    series = {"frame_usec": frame_usec, "time_process": [0.0] * frames,
              "object_node_count": [float(nodes)] * frames}
    if custom is not None:
        series["custom:courier/parcels_active"] = [custom] * frames
    w = {"format": "perf-window/1", "label": name, "scene": scene, "frames": frames, "warmup": 60,
         "wall_s": wall_s, "display": "headless", "fixed_fps": 60,
         "engine": {"name": "godot", "version": "4.0.0.stable"}, "units": {"frame_usec": "usec"},
         "series": series}
    path = os.path.join(folder, name + ".json")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(w, fh)
    return path


def selftest():
    import contextlib
    import io
    tmp = tempfile.mkdtemp(prefix="compare-runs-selftest-")
    flat = lambda base: [base + (i % 5) for i in range(40)]
    b = [_window(tmp, f"b{i}", flat(100 + i)) for i in range(3)]
    same = [_window(tmp, f"s{i}", flat(101 + i)) for i in range(3)]
    slow = [_window(tmp, f"slow{i}", flat(160 + i), nodes=2100) for i in range(3)]
    fast = [_window(tmp, f"fast{i}", flat(60 + i)) for i in range(3)]
    noisy_b = [_window(tmp, f"nb{i}", flat(v)) for i, v in enumerate((80, 100, 140))]
    noisy_a = [_window(tmp, f"na{i}", flat(v)) for i, v in enumerate((90, 125, 150))]
    other = _window(tmp, "other", flat(100), scene="res://depot.tscn")
    long_b = _window(tmp, "longb", flat(100), wall_s=3.0)
    long_a = _window(tmp, "longa", flat(100), wall_s=3.0)
    short = _window(tmp, "short", flat(100), wall_s=0.05)
    bad = os.path.join(tmp, "bad.json")
    with open(bad, "w") as fh:
        fh.write("{not json")
    cases = [
        ("no change passes", ["--before", *b, "--after", *same, "--max-regress", "frame_usec:10"], 0, "PASS 1 rules"),
        ("a slower frame fails", ["--before", *b, "--after", *slow, "--max-regress", "frame_usec:10"], 2,
         "max-regress frame_usec:10"),
        ("more nodes fail a zero-growth rule", ["--before", *b, "--after", *slow, "--max-regress",
                                                "object_node_count:0"], 2, "object_node_count"),
        ("a rise inside the noise passes with a note", ["--before", *noisy_b, "--after", *noisy_a,
                                                        "--max-regress", "frame_usec:10"], 0, "NOTE"),
        ("a real speed-up is accepted", ["--before", *b, "--after", *fast, "--expect-drop", "frame_usec:20"], 0,
         "PASS"),
        ("a claimed speed-up that is noise fails", ["--before", *noisy_b, "--after", *noisy_a[::-1],
                                                     "--expect-drop", "frame_usec:5"], 2, "expect-drop"),
        ("a speed-up from one window each is refused", ["--before", b[0], "--after", fast[0], "--expect-drop",
                                                         "frame_usec:20"], 1, "two or more windows"),
        ("a budget holds", ["--after", *same, "--budget", "frame_usec:200"], 0, "PASS"),
        ("a budget breaks", ["--after", *slow, "--budget", "frame_usec:150"], 2, "budget frame_usec:150"),
        ("a missing monitor fails", ["--before", *b, "--after", *same, "--max-regress",
                                     "custom:courier/parcels_active:0"], 2, "missing"),
        ("different scenes are refused", ["--before", b[0], "--after", other, "--max-regress", "frame_usec:10"], 1,
         "differ in scene"),
        ("a time monitor from a short window is refused", ["--before", b[0], "--after", short,
                                                            "--max-regress", "time_process:10"], 1,
         "once per wall-clock second"),
        ("a time monitor from long windows is judged", ["--before", long_b, "--after", long_a,
                                                         "--max-regress", "time_process:10"], 0, "PASS"),
        ("an unreadable window", ["--before", bad, "--after", *same, "--max-regress", "frame_usec:10"], 3,
         "UNVERIFIED"),
        ("a missing window", ["--before", os.path.join(tmp, "nope.json"), "--after", *same], 3, "cannot read"),
        ("unknown flag", ["--no-such-flag"], 1, "usage"),
    ]
    failed = 0
    for label, argv, want, text in cases:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            try:
                code = main(argv)
            except SystemExit as e:
                code = e.code
        out = buf.getvalue()
        ok = code == want and text in out
        failed += not ok
        print(f"{'ok  ' if ok else 'FAIL'} {label}: exit {code} (want {want})"
              + ("" if ok else f"; wanted {text!r} in:\n{out}"))
    print(f"selftest: {'PASS' if not failed else 'FAIL'} {len(cases) - failed}/{len(cases)} cases")
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())
