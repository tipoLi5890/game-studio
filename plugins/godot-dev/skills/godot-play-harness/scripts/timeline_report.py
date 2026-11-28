#!/usr/bin/env python3
"""timeline_report.py — check one journey's timeline.jsonl against invariants; compare two runs.

Reads a timeline/1 file (`reference/timeline-format.md`): a meta line, one line per sampled
frame, an end line when the run finished. Prints a `[REPORT]` header, one `FAIL` line per
broken rule with the frame and value that broke it, a median/p95/max table for every numeric key
and, with --before, a two-run comparison. The last line is the verdict.

  timeline_report.py RUN/approach-gate/timeline.jsonl --max vel.x:260 --milestone arrival
  timeline_report.py RUN/timeline.jsonl --monotonic state:approach,passed --no-null cam \\
      --ready-before arrival --together gate,gate_shape --min 'speed:150@gateDist>40'
  timeline_report.py AFTER/timeline.jsonl --before BEFORE/timeline.jsonl --max speed:260

Rules (each repeatable):
  --max KEY:VALUE[@EXPR]   KEY <= VALUE on every sample (EXPR narrows it: gateDist<40)
  --min KEY:VALUE[@EXPR]   KEY >= VALUE
  --window EXPR            narrows every --max, --min and --ready-before
  --monotonic KEY:A,B,C    KEY only moves forward through A, B, C (values outside the list fail)
  --ready-before NAME      every readiness member true on every sample up to milestone NAME
  --together A,B           readiness members A and B first turn true on the same sample
  --no-null KEY            KEY is never null
  --milestone NAME         the run reached milestone NAME
  --min-samples N          at least N samples (default 1): samples=0 makes every rule pass vacuously
  --allow-unfinished       a missing end line is not a failure

EXPR is KEY<NUM, KEY<=NUM, KEY>NUM, KEY>=NUM, KEY==VALUE or KEY!=VALUE. Keys resolve in one
order (the shared resolve() below): pos.x|y|z and vel.x|y|z, then a dotted path
(custom.gateDist, ready.gate), then custom.<k>, counts.<k>, ready.<k>, then a top-level field.
A key that resolves to nothing is a violation, never a skipped check.

Exit codes: 0 every rule held · 2 a rule broke, the run did not finish, or the file breaks
timeline/1 · 3 the file is missing or unreadable (nothing verified) · 1 usage, or two runs
that are not the same journey. `timeline_report.py selftest` (or --selftest) builds synthetic
timelines in a temp folder and checks each outcome; standard library only.
"""
import argparse
import json
import math
import os
import re
import sys
import tempfile

MISSING = object()
TOOL = "timeline_report"


class UsageParser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        print(f"{TOOL}: usage: {message}", file=sys.stderr)
        sys.exit(1)


class Refused(Exception):
    """Input that makes the requested comparison meaningless (exit 1)."""


# ---------------------------------------------------------------- loading


def load_timeline(path):
    """(meta, samples, end, problems). Raises OSError when unreadable, ValueError on a line that
    is not a JSON object. `problems` lists the file-level rules the file breaks."""
    meta, samples, end, problems = None, [], None, []
    seen_after_end = False
    with open(path, "r", encoding="utf-8") as fh:
        rows = [(i, line.strip()) for i, line in enumerate(fh, 1) if line.strip()]
    for index, (lineno, text) in enumerate(rows):
        try:
            obj = json.loads(text)
        except json.JSONDecodeError as e:
            raise ValueError(f"{path}:{lineno} is not JSON: {e}")
        if not isinstance(obj, dict):
            raise ValueError(f"{path}:{lineno} is not a JSON object")
        if obj.get("meta") is True:
            if index != 0:
                problems.append(f"{path}:{lineno}: a meta line that is not the first line")
            meta = obj
        elif obj.get("end") is True:
            if end is not None:
                problems.append(f"{path}:{lineno}: a second end line")
            end = obj
        else:
            if end is not None:
                seen_after_end = True
            samples.append(obj)
    if meta is None:
        problems.append(f"{path}: no meta line first")
        meta = {}
    if seen_after_end:
        problems.append(f"{path}: samples after the end line")
    for i, s in enumerate(samples):
        if s.get("n") != i:
            problems.append(f"{path}: sample {i} carries n={s.get('n')!r}; n must count 0, 1, 2, ...")
            break
    warnings, errors = stamp_problems(path, meta, samples, end)
    return meta, samples, end, warnings, problems + errors


# >>> shared:timeline_resolve  (tools/shared-blocks/timeline_resolve.py; edit there, paste here)
def resolve(sample, key):
    """Value of `key` in one timeline/1 sample, or MISSING. One order, pasted unchanged into
    journey_report.py, jump_report.py and camera_jitter.py: pos.x|y|z and vel.x|y|z (or .0 to .2),
    then an exact dotted path (custom.gateDist, ready.laneMesh), then custom.<key>, counts.<key>,
    ready.<key>, then a top-level field."""
    if "." in key:
        head, rest = key.split(".", 1)
        if head in ("pos", "vel"):
            vec = sample.get(head)
            idx = {"x": 0, "y": 1, "z": 2, "0": 0, "1": 1, "2": 2}.get(rest)
            if isinstance(vec, list) and idx is not None and idx < len(vec):
                return vec[idx]
            return MISSING
        container = sample.get(head)
        if isinstance(container, dict) and rest in container:
            return container[rest]
        return MISSING
    for bucket in ("custom", "counts", "ready"):
        container = sample.get(bucket)
        if isinstance(container, dict) and key in container:
            return container[key]
    if key in sample:
        return sample[key]
    return MISSING


def stamp_problems(path, meta, samples, end):
    """(warnings, errors) for the timeline/1 stamp. A meta line stamped "timeline/1" must carry
    what the schema requires (journey; n, frame and t on every sample unless it is
    {"n": k, "playing": false}; samples and milestones on the end line, samples counted right):
    a miss is a writer bug and an error. The 0.34 stamp `"schema": 1` is read as timeline/1 with
    one warning, for one release; no stamp, or another one, is read the same way with a warning."""
    stamp = meta.get("schema") if isinstance(meta, dict) else None
    if stamp == "timeline/1":
        errors = []
        if not meta.get("journey"):
            errors.append("%s: the meta line has no journey" % path)
        for s in samples:
            need = ("n",) if s.get("playing") is False else ("n", "frame", "t")
            lost = [k for k in need if k not in s]
            if lost:
                errors.append("%s: sample n=%s has no %s" % (path, s.get("n"), ", ".join(lost)))
                break
        if end is not None:
            if "samples" not in end or "milestones" not in end:
                errors.append("%s: the end line needs samples and milestones" % path)
            elif end["samples"] != len(samples):
                errors.append("%s: the end line counts %s samples, the file has %d"
                              % (path, end["samples"], len(samples)))
        return [], errors
    if stamp == 1 and not isinstance(stamp, bool):
        return ["WARN %s: old stamp \"schema\": 1, read as timeline/1" % path], []
    return ["WARN %s: no timeline/1 stamp on the meta line (schema=%r), read as timeline/1"
            % (path, stamp)], []
# <<< shared:timeline_resolve


# ---------------------------------------------------------------- rules

EXPR = re.compile(r"^\s*([\w.\-/]+)\s*(<=|>=|==|!=|<|>)\s*(.+?)\s*$")


def number(value):
    if isinstance(value, bool) or value is MISSING or value is None:
        return None
    if isinstance(value, (int, float)) and math.isfinite(value):
        return float(value)
    return None


def parse_expr(text):
    m = EXPR.match(text or "")
    if not m:
        raise Refused(f"bad expression {text!r}: write KEY<NUM, KEY>=NUM, KEY==VALUE ...")
    key, op, rhs = m.groups()
    if op in ("<", "<=", ">", ">="):
        try:
            rhs = float(rhs)
        except ValueError:
            raise Refused(f"bad expression {text!r}: {op} needs a number")
    return key, op, rhs


def expr_holds(sample, expr):
    key, op, rhs = expr
    value = resolve(sample, key)
    if op in ("==", "!="):
        text = "null" if value is None else ("true" if value is True else "false" if value is False else str(value))
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            try:
                same = float(value) == float(rhs)
            except ValueError:
                same = False
        else:
            same = text == rhs
        return same if op == "==" else not same
    v = number(value)
    if v is None:
        return False
    return {"<": v < rhs, "<=": v <= rhs, ">": v > rhs, ">=": v >= rhs}[op]


def parse_bound(text):
    """KEY:VALUE[@EXPR] -> (key, value, expr or None)."""
    body, _, cond = text.partition("@")
    key, sep, value = body.rpartition(":")
    if not sep or not key:
        raise Refused(f"bad bound {text!r}: write KEY:VALUE or KEY:VALUE@EXPR")
    try:
        limit = float(value)
    except ValueError:
        raise Refused(f"bad bound {text!r}: {value!r} is not a number")
    return key, limit, parse_expr(cond) if cond else None


def where(sample):
    return f"n={sample.get('n')} frame={sample.get('frame')} t={sample.get('t')}"


def evaluate(meta, samples, end, args):
    """Every violation, as text, for the rules in args."""
    out = []
    window = parse_expr(args.window) if args.window else None
    if len(samples) < args.min_samples:
        out.append(f"samples={len(samples)}, fewer than --min-samples {args.min_samples}")
    if end is None and not args.allow_unfinished:
        out.append("end=missing: the run did not finish (no end line)")
    milestones = [s.get("milestone") for s in samples if s.get("milestone")]
    for name in args.milestone:
        if name not in milestones:
            out.append(f"milestone {name} never reached (milestones: {', '.join(milestones) or 'none'})")
    for kind, specs in (("max", args.max), ("min", args.min)):
        for spec in specs:
            key, limit, cond = parse_bound(spec)
            for s in samples:
                if window and not expr_holds(s, window):
                    continue
                if cond and not expr_holds(s, cond):
                    continue
                value = resolve(s, key)
                if value is MISSING:
                    out.append(f"{kind} {spec}  {where(s)}  {key} does not exist")
                    break
                v = number(value)
                if v is None or (v > limit if kind == "max" else v < limit):
                    out.append(f"{kind} {spec}  {where(s)}  {key}={value}")
                    break
    for spec in args.monotonic:
        key, sep, order_text = spec.partition(":")
        order = [x for x in order_text.split(",") if x]
        if not sep or not order:
            raise Refused(f"bad --monotonic {spec!r}: write KEY:A,B,C")
        rank = -1
        for s in samples:
            value = resolve(s, key)
            text = "null" if value is None else str(value)
            if value is MISSING or text not in order:
                out.append(f"monotonic {spec}  {where(s)}  {key}={'<missing>' if value is MISSING else text} is not in the list")
                break
            if order.index(text) < rank:
                out.append(f"monotonic {spec}  {where(s)}  {key} went back to {text}")
                break
            rank = order.index(text)
    for name in args.ready_before:
        stop = next((i for i, s in enumerate(samples) if s.get("milestone") == name), None)
        if stop is None:
            out.append(f"ready-before {name}  the milestone never happened")
            continue
        for s in samples[:stop + 1]:
            if window and not expr_holds(s, window):
                continue
            ready = s.get("ready")
            if not isinstance(ready, dict) or not ready:
                out.append(f"ready-before {name}  {where(s)}  no readiness members in the sample")
                break
            down = [k for k, v in ready.items() if v is not True]
            if down:
                out.append(f"ready-before {name}  {where(s)}  not ready: {', '.join(down)}")
                break
    for spec in args.together:
        names = [x for x in spec.split(",") if x]
        if len(names) < 2:
            raise Refused(f"bad --together {spec!r}: name two or more readiness members")
        firsts = {}
        for name in names:
            firsts[name] = next((i for i, s in enumerate(samples)
                                 if resolve(s, f"ready.{name}") is True), None)
        if len(set(firsts.values())) != 1 or None in firsts.values():
            shown = " ".join(f"{k}={'never' if v is None else 'n=%d' % v}" for k, v in firsts.items())
            out.append(f"together {spec}  first true at {shown}")
    for key in args.no_null:
        for s in samples:
            value = resolve(s, key)
            if value is None or value is MISSING:
                out.append(f"no-null {key}  {where(s)}  {key}={'<missing>' if value is MISSING else 'null'}")
                break
    return out


# ---------------------------------------------------------------- tables


def numeric_keys(samples):
    keys = []
    for s in samples:
        for axis, vec in (("pos", s.get("pos")), ("vel", s.get("vel"))):
            if isinstance(vec, list):
                for i, c in enumerate("xyz"[:len(vec)]):
                    if f"{axis}.{c}" not in keys:
                        keys.append(f"{axis}.{c}")
        if number(s.get("speed")) is not None and "speed" not in keys:
            keys.append("speed")
        for bucket in ("custom", "counts"):
            for k, v in (s.get(bucket) or {}).items():
                if number(v) is not None and f"{bucket}.{k}" not in keys:
                    keys.append(f"{bucket}.{k}")
    return keys


def stats(samples, key):
    values = sorted(v for v in (number(resolve(s, key)) for s in samples) if v is not None)
    if not values:
        return None
    pick = lambda q: values[min(len(values) - 1, int(round(q * (len(values) - 1))))]
    return {"median": pick(0.5), "p95": pick(0.95), "max": values[-1], "min": values[0], "n": len(values)}


def print_tables(samples, before):
    keys = numeric_keys(samples)
    if keys:
        width = max(len(k) for k in keys)
        print(f"  {'key'.ljust(width)}  {'median':>10} {'p95':>10} {'max':>10} {'min':>10} {'n':>5}")
        for k in keys:
            st = stats(samples, k)
            if st:
                print(f"  {k.ljust(width)}  {st['median']:10.3f} {st['p95']:10.3f} {st['max']:10.3f} "
                      f"{st['min']:10.3f} {st['n']:5d}")
    if before is not None:
        shared = [k for k in keys if k in numeric_keys(before)]
        if shared:
            width = max(len(k) for k in shared)
            print(f"\n  {'key'.ljust(width)}  {'stat':6} {'before':>10} {'after':>10} {'delta':>10}")
            for k in shared:
                a, b = stats(before, k), stats(samples, k)
                for stat in ("median", "max"):
                    print(f"  {k.ljust(width)}  {stat:6} {a[stat]:10.3f} {b[stat]:10.3f} {b[stat] - a[stat]:+10.3f}")


# ---------------------------------------------------------------- main


def add_rule_arguments(ap):
    """The rule flags, shared with journey_run.py."""
    ap.add_argument("--max", action="append", default=[], metavar="KEY:VALUE[@EXPR]")
    ap.add_argument("--min", action="append", default=[], metavar="KEY:VALUE[@EXPR]")
    ap.add_argument("--window", metavar="EXPR")
    ap.add_argument("--monotonic", action="append", default=[], metavar="KEY:A,B,C")
    ap.add_argument("--ready-before", action="append", default=[], metavar="MILESTONE")
    ap.add_argument("--together", action="append", default=[], metavar="A,B")
    ap.add_argument("--no-null", action="append", default=[], metavar="KEY")
    ap.add_argument("--milestone", action="append", default=[], metavar="NAME")
    ap.add_argument("--min-samples", type=int, default=1, metavar="N")
    ap.add_argument("--allow-unfinished", action="store_true")


def rule_count(args):
    return (len(args.max) + len(args.min) + len(args.monotonic) + len(args.ready_before)
            + len(args.together) + len(args.no_null) + len(args.milestone) + 2)


def report(path, args, before_path=None):
    """Print the report for one timeline; return (exit code, verdict summary)."""
    try:
        meta, samples, end, warnings, problems = load_timeline(path)
    except OSError as e:
        return 3, f"cannot read {path}: {e.strerror or e}"
    except ValueError as e:
        return 2, str(e)
    for w in warnings:
        print(w, file=sys.stderr)
    before = None
    if before_path:
        try:
            bmeta, before, _, bwarn, bprob = load_timeline(before_path)
        except OSError as e:
            return 3, f"cannot read {before_path}: {e.strerror or e}"
        except ValueError as e:
            return 2, str(e)
        for w in bwarn:
            print(w, file=sys.stderr)
        problems += bprob
        for key in ("journey", "situation"):
            if bmeta.get(key) != meta.get(key):
                raise Refused(f"--before is {key} {bmeta.get(key)!r}, the run is {meta.get(key)!r}: "
                              "compare the same journey from the same situation")
    violations = problems + evaluate(meta, samples, end, args)
    engine = meta.get("engine") or ({"name": "unity", "version": meta["unity"]} if "unity" in meta else None)
    print(f"[REPORT] violations={len(violations)} samples={len(samples)} journey={meta.get('journey')} "
          f"situation={meta.get('situation')} end={'ok' if end is not None else 'missing'}"
          + (f" engine={engine.get('name')} {engine.get('version')}" if isinstance(engine, dict) else ""))
    params = meta.get("params") or {}
    if params:
        print("  params: " + " ".join(f"{k}={v}" for k, v in sorted(params.items())))
    for v in violations:
        print(f"FAIL {v}")
    print_tables(samples, before)
    summary = f"{len(violations)} violations in {len(samples)} samples ({rule_count(args)} rules)"
    return (2 if violations else 0), summary


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] in (["selftest"], ["--selftest"]):
        return selftest()
    ap = UsageParser(prog="timeline_report.py", description=__doc__.split("\n")[0])
    ap.add_argument("timeline", nargs="?", help="the run's timeline.jsonl")
    ap.add_argument("--after", help="the run's timeline.jsonl (same as the positional)")
    ap.add_argument("--before", help="an earlier run of the same journey, for a comparison table")
    add_rule_arguments(ap)
    args = ap.parse_args(argv)
    path = args.after or args.timeline
    if not path:
        ap.error("name the timeline (positional or --after)")
    try:
        code, summary = report(path, args, args.before)
    except Refused as e:
        print(f"{TOOL}: refused: {e}", file=sys.stderr)
        return 1
    word = {0: "PASS", 2: "FAIL", 3: "UNVERIFIED"}[code]
    print(f"{TOOL}: {word} {summary}")
    return code


# ---------------------------------------------------------------- selftest


def _sample(n, x, state, ready=True, milestone=None, cam="Camera", speed=200.0):
    return {"n": n, "frame": 10 + n, "t": round(n / 60, 4), "ut": 0.0, "dt": 0.0167, "timeScale": 1.0,
            "scene": "rooftop_route", "situation": "gate-approach", "state": state, "cam": cam,
            "pos": [x, -16.0, 0.0], "vel": [speed, 0.0, 0.0], "speed": speed,
            "ready": {"gate": ready, "gate_shape": ready}, "allReady": ready,
            "counts": {"parcels": 3}, "custom": {"gateDist": 120.0 - x}, "milestone": milestone}


def _write(folder, name, lines):
    path = os.path.join(folder, name)
    with open(path, "w", encoding="utf-8") as fh:
        for line in lines:
            fh.write((line if isinstance(line, str) else json.dumps(line)) + "\n")
    return path


def selftest():
    import contextlib
    import io
    tmp = tempfile.mkdtemp(prefix="timeline-report-selftest-")
    meta = {"meta": True, "schema": "timeline/1", "journey": "approach-gate", "situation": "gate-approach",
            "params": {"seed": "7"}, "startedUtc": "2026-01-01T00:00:00Z", "batch": True,
            "engine": {"name": "godot", "version": "4.0.0.stable"}}
    good = [_sample(i, 10.0 * i, "approach" if i < 12 else "passed", milestone="arrival" if i == 12 else None)
            for i in range(16)]
    clean = _write(tmp, "clean.jsonl", [meta] + good + [{"end": True, "samples": 16, "milestones": ["arrival"]}])
    fast = [dict(s) for s in good]
    fast[5] = dict(fast[5], vel=[300.0, 0.0, 0.0], speed=300.0)
    fast_p = _write(tmp, "fast.jsonl", [meta] + fast + [{"end": True, "samples": 16, "milestones": ["arrival"]}])
    back = [dict(s) for s in good]
    back[14] = dict(back[14], state="approach")
    back_p = _write(tmp, "back.jsonl", [meta] + back + [{"end": True, "samples": 16, "milestones": ["arrival"]}])
    late = [dict(s) for s in good]
    late[0] = dict(late[0], ready={"gate": True, "gate_shape": False}, allReady=False)
    late_p = _write(tmp, "late.jsonl", [meta] + late + [{"end": True, "samples": 16, "milestones": ["arrival"]}])
    nocam = [dict(s) for s in good]
    nocam[3] = dict(nocam[3], cam=None)
    nocam_p = _write(tmp, "nocam.jsonl", [meta] + nocam + [{"end": True, "samples": 16, "milestones": ["arrival"]}])
    unfinished = _write(tmp, "unfinished.jsonl", [meta] + good[:6])
    empty = _write(tmp, "empty.jsonl", [meta, {"end": True, "samples": 0, "milestones": []}])
    miscount = _write(tmp, "miscount.jsonl", [meta] + good + [{"end": True, "samples": 9, "milestones": []}])
    noframe = [dict(s) for s in good]
    del noframe[2]["frame"]
    noframe_p = _write(tmp, "noframe.jsonl", [meta] + noframe + [{"end": True, "samples": 16, "milestones": ["arrival"]}])
    unity_meta = {"meta": True, "schema": "timeline/1", "journey": "approach-gate", "situation": "gate-approach",
                  "params": {}, "startedUtc": "2026-01-01T00:00:00Z", "batch": False, "unity": "6000.0.0f1"}
    unity_p = _write(tmp, "unity.jsonl", [unity_meta] + good + [{"end": True, "samples": 16, "milestones": ["arrival"]}])
    old = dict(meta, schema=1)
    old_p = _write(tmp, "old.jsonl", [old] + good + [{"end": True, "samples": 16, "milestones": ["arrival"]}])
    other = dict(meta, journey="depot-loop")
    other_p = _write(tmp, "other.jsonl", [other] + good + [{"end": True, "samples": 16, "milestones": ["arrival"]}])
    broken = _write(tmp, "broken.jsonl", [json.dumps(meta), '{"n": 0, "frame": 1,'])
    rules = ["--max", "speed:260", "--monotonic", "state:approach,passed", "--ready-before", "arrival",
             "--together", "gate,gate_shape", "--no-null", "cam", "--milestone", "arrival"]
    cases = [
        ("clean run", [clean] + rules, 0, "PASS 0 violations in 16 samples"),
        ("speed bound broken", [fast_p] + rules, 2, "max speed:260"),
        ("bound narrowed by @expr misses it", [fast_p, "--max", "speed:260@gateDist<40"], 0, "PASS"),
        ("state went back", [back_p] + rules, 2, "went back to approach"),
        ("not ready before arrival", [late_p] + rules, 2, "not ready: gate_shape"),
        ("members not together", [late_p, "--together", "gate,gate_shape"], 2, "first true at"),
        ("camera went null", [nocam_p, "--no-null", "cam"], 2, "no-null cam"),
        ("missing key is a violation", [clean, "--max", "custom.noSuchKey:1"], 2, "does not exist"),
        ("missing milestone", [clean, "--milestone", "handoff"], 2, "never reached"),
        ("unfinished run", [unfinished], 2, "end=missing"),
        ("unfinished allowed", [unfinished, "--allow-unfinished"], 0, "PASS"),
        ("zero samples", [empty], 2, "fewer than --min-samples"),
        ("end miscounts samples", [miscount], 2, "counts 9 samples"),
        ("stamped sample without frame", [noframe_p], 2, "has no frame"),
        ("Unity meta line still reads", [unity_p, "--max", "speed:260"], 0, "engine=unity 6000.0.0f1"),
        ("old stamp warns and reads", [old_p], 0, "WARN"),
        ("two runs compared", [clean, "--before", fast_p], 0, "delta"),
        ("different journeys refused", [clean, "--before", other_p], 1, "refused"),
        ("bad JSON line", [broken], 2, "is not JSON"),
        ("missing file", [os.path.join(tmp, "nope.jsonl")], 3, "UNVERIFIED"),
        ("bad expression", [clean, "--max", "speed:12@gateDist~3"], 1, "bad expression"),
        ("unknown flag", [clean, "--no-such-flag"], 1, "usage"),
    ]
    failed = 0
    for label, argv, want_code, want_text in cases:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            try:
                code = main(argv)
            except SystemExit as e:
                code = e.code
        text = buf.getvalue()
        ok = code == want_code and want_text in text
        failed += not ok
        print(f"{'ok  ' if ok else 'FAIL'} {label}: exit {code} (want {want_code})"
              + ("" if ok else f"; wanted {want_text!r} in:\n{text}"))
    print(f"selftest: {'PASS' if not failed else 'FAIL'} {len(cases) - failed}/{len(cases)} cases")
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())
