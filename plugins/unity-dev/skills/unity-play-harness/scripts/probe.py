#!/usr/bin/env python3
"""probe.py — read GameProbe from a live Editor, and wait on readiness instead of sleeping.

Wraps:

    unity command script eval 'return GameProbe.Json();' --format json --result-only

With --result-only, stdout is always one JSON document: on exit 0 it is the snippet's return
value, and since GameProbe.Json() returns a string that value is a JSON string holding the
snapshot, so it is decoded twice; on any other exit it is the CLI envelope, whose errors[0].code
(EDITOR_NOT_RUNNING, PIPELINE_UNREACHABLE, COMMAND_FAILED, ...) is reported. The exit code and
that code decide; the CLI's messages follow the machine's locale and are never parsed.

Outside Play mode GameProbe answers {"schema":1,"playing":false} rather than throwing, so a
poll loop keeps polling while the Editor enters Play mode.

Examples:
  probe.py --project-path .                       # pretty-print the snapshot
  probe.py --key state                            # one value, for a shell test
  probe.py --key custom.gateDist                  # dotted paths work
  probe.py --watch 0.5                            # one line per poll until Ctrl-C
  probe.py --wait-ready --timeout 20              # exit 1 naming the members that never arrived
  probe.py --selftest                             # a fake CLI; needs no Unity

Requires the `unity` CLI on PATH and a running Editor with the Pipeline package installed.
Exit codes: 0 fine · 1 not ready / not playing when required · 2 the Editor could not be read.
"""
import argparse
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import time

EXPR = "return GameProbe.Json();"
MISSING = object()

# >>> shared:unity_cli_judge
import json as _unity_json

# The exit codes of the unity CLI 1.1 line, as `unity commands --format json` lists them under
# data.exitCodes: code -> (name, whether the CLI marks it worth retrying). There is no exit 5.
UNITY_CLI_EXIT = {
    0: ('SUCCESS', False), 1: ('ERROR', False), 2: ('BAD_ARGS', False), 3: ('AUTH_ERROR', False),
    4: ('NEEDS_CONFIG', False), 6: ('COMMAND_FAILED', False), 7: ('NETWORK_UNREACHABLE', True),
    8: ('TESTS_FAILED', False), 9: ('INSTALL_LOCKED', True), 10: ('READY_TIMEOUT', True),
    11: ('NOT_FOUND', False), 12: ('EDITOR_UNREACHABLE', True), 13: ('REMOTE_COMMAND_FAILED', False),
    14: ('TIMEOUT', True), 15: ('RUN_FAILED', False), 16: ('JOB_SUSPENDED', True),
    17: ('UNAVAILABLE', True), 18: ('AWAITING_INPUT', True), 130: ('INTERRUPTED', True),
    141: ('OUTPUT_CLOSED', False), 143: ('TERMINATED', True),
}
# Codes after which nothing ran that could be judged: not signed in, setup missing, no such
# project or Editor, nobody reading stdout. Retryable codes are in the same position.
UNITY_CLI_NO_RUN = (3, 4, 11, 141)


def unity_cli_output(text):
    """What a `unity ... --format json` stdout holds, as a dict: 'records', every JSON document
    in it in order; 'envelope', the last record shaped like the CLI's own envelope (an object with
    a boolean `success`, a `command` and an `errors` list) or None; 'value', the last record or
    None; 'noise', the lines that are not JSON. One document may span many lines (pretty-printed);
    NDJSON gives one record per line; a bare result may be a scalar. Message text is never read."""
    found = {'records': [], 'envelope': None, 'value': None, 'noise': []}
    text = (text or '').lstrip('\ufeff')
    decoder, pos, n = _unity_json.JSONDecoder(), 0, len(text)
    while pos < n:
        eol = text.find('\n', pos)
        eol = n if eol < 0 else eol + 1
        line = text[pos:eol]
        stripped = line.strip()
        start = pos + len(line) - len(line.lstrip())
        if stripped[:1] in ('{', '['):
            try:
                doc, end = decoder.raw_decode(text, start)
            except ValueError:
                end = None
            if end is not None:
                found['records'].append(doc)
                nl = text.find('\n', end)
                nl = n if nl < 0 else nl + 1
                if text[end:nl].strip():
                    found['noise'].append(text[end:nl].strip())
                pos = nl
                continue
        if stripped:
            try:
                found['records'].append(_unity_json.loads(stripped))
            except ValueError:
                found['noise'].append(stripped)
        pos = eol
    for doc in found['records']:
        if (isinstance(doc, dict) and isinstance(doc.get('success'), bool) and 'command' in doc
                and isinstance(doc.get('errors'), list)):
            found['envelope'] = doc
    if found['records']:
        found['value'] = found['records'][-1]
    return found


def unity_cli_error_code(envelope):
    """errors[0].code of an envelope, or None."""
    errors = envelope.get('errors') if isinstance(envelope, dict) else None
    if isinstance(errors, list) and errors and isinstance(errors[0], dict) and errors[0].get('code'):
        return str(errors[0]['code'])
    return None


def unity_cli_judge(exit_code, envelope=None):
    """(verdict, reason, retryable) of one CLI exit, before any evidence is weighed. PASS: exit 0
    and no envelope with success false. UNVERIFIED: no exit code at all (never started, or ended
    by a timeout), a code the CLI marks retryable, a code after which nothing ran, or a code the
    table lacks. FAIL: every other code. A PASS here still needs the evidence the caller wants."""
    if exit_code is None:
        return 'UNVERIFIED', 'the CLI gave no exit code', False
    name, retryable = UNITY_CLI_EXIT.get(exit_code, (None, False))
    code = unity_cli_error_code(envelope)
    label = f'exit {exit_code} {name or "UNKNOWN"}' + (f' ({code})' if code else '')
    if exit_code == 0:
        if isinstance(envelope, dict) and envelope.get('success') is False:
            return 'FAIL', f'{label} but the envelope says success false', False
        return 'PASS', label, False
    if name is None:
        return 'UNVERIFIED', f'{label}: not an exit code of the 1.1 table', False
    if retryable:
        return 'UNVERIFIED', f'{label}: the CLI marks it retryable', True
    if exit_code in UNITY_CLI_NO_RUN:
        return 'UNVERIFIED', f'{label}: nothing ran', False
    return 'FAIL', label, False
# <<< shared:unity_cli_judge


def run_eval(unity, project_path, expression, timeout):
    cmd = [unity, "command", "script", "eval", expression,
           "--format", "json", "--result-only", "--non-interactive", "--no-banner"]
    if project_path:
        cmd += ["--project-path", project_path]
    try:
        proc = subprocess.run(cmd, capture_output=True, stdin=subprocess.DEVNULL, timeout=timeout)
    except subprocess.TimeoutExpired:
        return None, "the eval did not return within %ss" % timeout
    except OSError as e:
        return None, "could not run %s: %s" % (unity, e.__class__.__name__)

    out = unity_cli_output(proc.stdout.decode("utf-8", "replace"))
    if proc.returncode != 0:
        name = UNITY_CLI_EXIT.get(proc.returncode, ("UNKNOWN", False))
        code = unity_cli_error_code(out["envelope"]) or "-"
        return None, "the Editor could not be read: exit %d %s [%s]%s" % (
            proc.returncode, name[0], code, ", worth retrying" if name[1] else "")
    if not out["records"]:
        return None, "`unity command script eval` exited 0 and printed no result"
    payload = out["value"]
    if isinstance(payload, str):
        try:
            payload = json.loads(payload)
        except ValueError:
            return None, "the eval returned a string that is not a probe snapshot: %r" % payload[:200]
    if payload is None:
        return None, "the eval returned null: is GameProbe.cs in a Runtime assembly?"
    if not isinstance(payload, dict):
        return None, "the eval returned a value that is not a probe snapshot: %r" % (payload,)
    return payload, None


def resolve(snapshot, key):
    """Value of a dotted or bare key, or MISSING when the key is absent.

    A key that is present and null is NOT missing: `cam` goes null on the frame the camera
    disappears, and that is the answer, not a failure to read it.
    """
    if "." in key:
        head, rest = key.split(".", 1)
        if head in ("pos", "vel"):
            vec = snapshot.get(head)
            index = {"x": 0, "y": 1, "z": 2}.get(rest)
            if isinstance(vec, list) and index is not None and index < len(vec):
                return vec[index]
            return MISSING
        container = snapshot.get(head)
        if isinstance(container, dict) and rest in container:
            return container[rest]
        return MISSING
    for bucket in ("custom", "counts", "ready"):
        container = snapshot.get(bucket)
        if isinstance(container, dict) and key in container:
            return container[key]
    return snapshot[key] if key in snapshot else MISSING


def missing_members(snapshot):
    ready = snapshot.get("ready")
    if not isinstance(ready, dict) or not ready:
        return ["(no readiness members registered)"]
    return sorted(name for name, ok in ready.items() if not ok)


def one_line(snapshot):
    if not snapshot.get("playing"):
        return "playing=false"
    ready = snapshot.get("ready") or {}
    ok = sum(1 for v in ready.values() if v)
    parts = [
        "frame=%s" % snapshot.get("frame"),
        "t=%s" % snapshot.get("t"),
        "state=%s" % snapshot.get("state"),
        "situation=%s" % snapshot.get("situation"),
        "speed=%s" % snapshot.get("speed"),
        "ready=%d/%d" % (ok, len(ready)),
    ]
    if ok != len(ready):
        parts.append("missing=" + ",".join(missing_members(snapshot)))
    return " ".join(parts)


def build_parser():
    p = argparse.ArgumentParser(
        prog="probe.py",
        description="Read GameProbe from a live Editor; wait on readiness rather than on a clock.",
        epilog="Exit 0 fine, 1 not ready, 2 the Editor could not be read.",
    )
    p.add_argument("--project-path", metavar="PATH", help="passed through to `unity command`")
    p.add_argument("--unity", default="unity", metavar="BIN", help="the CLI to call (default: unity)")
    p.add_argument("--key", metavar="KEY",
                   help="print one value instead of the snapshot: state, speed, custom.gateDist")
    p.add_argument("--watch", type=float, metavar="SECONDS",
                   help="poll forever at this interval, one line per poll")
    p.add_argument("--wait-ready", action="store_true",
                   help="poll until allReady; exit 1 naming the members that never arrived")
    p.add_argument("--timeout", type=float, default=20.0, metavar="SECONDS",
                   help="budget for --wait-ready (default 20)")
    p.add_argument("--interval", type=float, default=0.5, metavar="SECONDS",
                   help="poll interval for --wait-ready (default 0.5)")
    p.add_argument("--eval-timeout", type=float, default=30.0, metavar="SECONDS",
                   help="give up on one eval after this long (default 30)")
    p.add_argument("--raw", action="store_true", help="print the snapshot as one JSON line")
    p.add_argument("--selftest", action="store_true", help="run the built-in cases against a fake CLI")
    return p


def main(argv=None):
    args = build_parser().parse_args(argv)
    if args.selftest:
        return selftest()

    if not shutil.which(args.unity):
        print("ERROR %r is not on PATH" % args.unity, file=sys.stderr)
        return 2

    def read():
        return run_eval(args.unity, args.project_path, EXPR, args.eval_timeout)

    if args.wait_ready:
        deadline = time.time() + args.timeout
        missing, snapshot = ["(never read the probe)"], None
        while time.time() < deadline:
            snapshot, error = read()
            if error:
                missing = ["(%s)" % error]
            elif not snapshot.get("playing"):
                missing = ["(not in play mode)"]
            elif snapshot.get("allReady"):
                print("[PROBE] ready " + one_line(snapshot))
                return 0
            else:
                missing = missing_members(snapshot)
            time.sleep(args.interval)
        print("[PROBE] NOT READY after %.1fs: %s" % (args.timeout, ", ".join(missing)),
              file=sys.stderr)
        return 1

    if args.watch:
        while True:
            snapshot, error = read()
            print(("ERROR " + error) if error else one_line(snapshot), flush=True)
            time.sleep(args.watch)

    snapshot, error = read()
    if error:
        print("ERROR " + error, file=sys.stderr)
        return 2

    if args.key:
        value = resolve(snapshot, args.key)
        if value is MISSING:
            print("ERROR key %r is not in the snapshot; keys: %s"
                  % (args.key, ",".join(sorted(snapshot))), file=sys.stderr)
            return 1
        print(value if isinstance(value, str) else json.dumps(value, separators=(",", ":")))
        return 0

    if args.raw:
        print(json.dumps(snapshot, separators=(",", ":")))
    else:
        print(json.dumps(snapshot, indent=2, sort_keys=True))
    return 0 if snapshot.get("playing") else 1


# A stand-in for the unity CLI, answering `command script eval` from FAKE_PROBE_CASE.
FAKE_CLI = r'''
import json, os, sys
argv = sys.argv[1:]
with open(os.environ["FAKE_PROBE_ARGV"], "w", encoding="utf-8") as f:
    json.dump(argv, f)
case = os.environ.get("FAKE_PROBE_CASE", "playing")
snap = {"schema": 1, "playing": True, "frame": 120, "t": 2.0, "state": "Running", "situation": "harbour",
        "speed": 4.5, "allReady": True, "ready": {"player": True, "camera": True},
        "custom": {"gateDist": 3.25}, "pos": [1.0, 0.0, 2.0], "cam": None}
if case == "playing":
    print(json.dumps(json.dumps(snap), indent=2))
elif case == "noise":
    print("\u6ce8\u610f")
    print(json.dumps(json.dumps(snap)))
elif case == "object":
    print(json.dumps(dict(snap, playing=False), indent=2))
elif case == "waiting":
    print(json.dumps(json.dumps(dict(snap, allReady=False, ready={"player": True, "camera": False}))))
elif case == "null":
    print("null")
elif case == "down":
    print(json.dumps({"success": False, "command": "command", "data": None,
                      "errors": [{"code": "EDITOR_NOT_RUNNING", "message": "\u7121"}], "warnings": []}, indent=2))
    sys.exit(12)
elif case == "throws":
    print(json.dumps({"success": False, "command": "command", "data": None,
                      "errors": [{"code": "COMMAND_FAILED", "message": "x"}], "warnings": []}))
    sys.exit(6)
'''


def selftest():
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="probe-selftest-"))
    fails, total = [], 0
    try:
        fake = tmp / "unity"
        fake.write_text("#!%s\n%s" % (sys.executable, FAKE_CLI), encoding="utf-8")
        fake.chmod(0o755)
        me = [sys.executable, str(pathlib.Path(__file__).resolve()), "--unity", str(fake)]

        def run(args, case):
            env = dict(os.environ, FAKE_PROBE_CASE=case, FAKE_PROBE_ARGV=str(tmp / "argv.json"))
            r = subprocess.run(me + args, capture_output=True, text=True, encoding="utf-8",
                               errors="replace", timeout=60, env=env)
            return r.returncode, r.stdout, r.stderr

        def case(name, ok, out):
            nonlocal total
            total += 1
            print("%s %s" % ("ok  " if ok else "FAIL", name))
            if not ok:
                fails.append(name)
                print("     " + out.strip().replace("\n", "\n     "))

        code, out, err = run(["--project-path", "CourierRun", "--raw"], "playing")
        argv = json.loads((tmp / "argv.json").read_text(encoding="utf-8"))
        case("a snapshot returned as a JSON string is decoded twice; script eval with --result-only",
             code == 0 and json.loads(out)["state"] == "Running" and argv[:3] == ["command", "script", "eval"]
             and "--result-only" in argv and argv[argv.index("--project-path") + 1] == "CourierRun", out + err)
        code, out, err = run(["--key", "custom.gateDist"], "noise")
        case("a localized line before the result is skipped; dotted keys", code == 0 and out.strip() == "3.25", out + err)
        code, out, err = run(["--key", "cam"], "playing")
        case("a present null key prints null", code == 0 and out.strip() == "null", out + err)
        code, out, err = run(["--key", "playing"], "playing")
        case("a boolean key prints JSON true", code == 0 and out.strip() == "true", out + err)
        code, out, err = run(["--key", "nosuch"], "playing")
        case("a missing key is exit 1", code == 1 and "nosuch" in err, out + err)
        code, out, err = run([], "object")
        case("an object result is the snapshot; not playing is exit 1", code == 1 and '"playing": false' in out, out + err)
        code, out, err = run(["--wait-ready", "--timeout", "1", "--interval", "0.2"], "waiting")
        case("--wait-ready names the member that never arrived", code == 1 and "camera" in err, out + err)
        code, out, err = run(["--wait-ready", "--timeout", "5"], "playing")
        case("--wait-ready on a ready snapshot is exit 0", code == 0 and "[PROBE] ready" in out, out + err)
        code, out, err = run([], "down")
        case("no Editor is exit 2 with its exit code and errors[0].code",
             code == 2 and "exit 12" in err and "EDITOR_NOT_RUNNING" in err, out + err)
        code, out, err = run([], "throws")
        case("a failed eval is exit 2 with COMMAND_FAILED", code == 2 and "COMMAND_FAILED" in err, out + err)
        code, out, err = run([], "null")
        case("a null result is exit 2", code == 2 and "null" in err, out + err)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print("probe selftest: %s %d/%d" % ("PASS" if not fails else "FAIL", total - len(fails), total))
    return 0 if not fails else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)
