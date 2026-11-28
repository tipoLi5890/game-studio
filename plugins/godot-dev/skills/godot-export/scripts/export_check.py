#!/usr/bin/env python3
"""export_check.py — lint export_presets.cfg, export a pack and run it, find the export templates.

  export_check.py lint PROJECT                                  # standard library, no Godot
  export_check.py pack PROJECT --preset Linux --out build/courier_run.pck \\
      --expect COURIER_READY --forbid-file res://addons/export_probe/plugin.gd.remap
  export_check.py templates PROJECT --preset Linux              # which templates are missing
  export_check.py --selftest [--no-godot]

lint    every [preset.N] numbered from 0 with no gap, a unique name, a known platform (a Godot 3
        name such as HTML5 is dropped by the engine without a word), the keys whose absence prints
        ERROR (export_filter, include_filter, exclude_filter), an export_filter value the engine
        knows (an unknown one silently exports everything), export_files where the filter needs
        them, a non-empty [preset.N.options] (an empty section is dropped and the export prints
        ERROR), and no password typed into the file.
pack    `godot --headless -l en --path PROJECT --export-pack PRESET OUT` (no export template
        needed), then the pack is listed and run with `--main-pack OUT` from an empty folder.
        Fails on a non-zero export, any SCRIPT ERROR / SHADER ERROR / ERROR / WARNING line, a
        missing or empty pack, an --expect line the run never printed, an --expect-file absent
        from the pack or a --forbid-file present in it. The pack runs on the editor binary, so
        OS.has_feature("template") is false there: it proves the content, not an exported game.
templates `--export-debug PRESET` (or --release) into a temp folder: with the templates installed
        the export runs and passes (the output is deleted); without them the engine names each
        template path it looked for, printed as MISSING, and the check fails.

Exit codes: 0 pass · 2 the check ran and failed · 3 nothing verified (no binary: --godot PATH or
GODOT_BIN; a wall-clock timeout; a run with no sentinel; an unreadable file) · 1 usage.
`--selftest` builds a courier project in a temp folder around templates/export_presets.cfg (a
`godot` row); `--selftest --no-godot` runs the lint cases only (a standard-library row).
"""
import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time

TOOL = "export_check"
HERE = os.path.dirname(os.path.abspath(__file__))
MARKER = re.compile(r"^\s*(SCRIPT ERROR:|SHADER ERROR:|ERROR:|WARNING:)|handle_crash:|Program crashed with signal")
ANSI = re.compile(r"\x1b\[[0-9;]*m")
PLATFORMS = ("Linux", "Windows Desktop", "macOS", "Web", "Android", "iOS", "visionOS")
GODOT3_PLATFORMS = {"HTML5": "Web", "Linux/X11": "Linux", "Mac OSX": "macOS", "UWP": "(no Godot 4 exporter)"}
FILTERS = ("all_resources", "scenes", "resources", "exclude", "customized")
NEEDS_FILES = ("scenes", "resources", "exclude")
REQUIRED = ("name", "platform", "export_filter", "include_filter", "exclude_filter")
SECTION = re.compile(r"^\[([^\]]+)\]\s*$")
KEY = re.compile(r"^([A-Za-z0-9_/.\-]+)\s*=\s*(.*)$")
LIST_SCRIPT = """extends SceneTree


func _walk(dir: String, out: PackedStringArray) -> void:
	for f: String in DirAccess.get_files_at(dir):
		out.append(dir.path_join(f))
	for d: String in DirAccess.get_directories_at(dir):
		_walk(dir.path_join(d), out)


func _initialize() -> void:
	var files: PackedStringArray = []
	_walk("res://", files)
	for f: String in files:
		print("PACK_FILE ", f)
	print("PACK_LIST_DONE files=%d" % files.size())
	quit(0)
"""


class UsageParser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        print(f"{TOOL}: usage: {message}", file=sys.stderr)
        sys.exit(1)


# ---------------------------------------------------------------- the file


def _balanced(text):
    depth, quoted, escape = 0, False, False
    for ch in text:
        if quoted:
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == '"':
                quoted = False
        elif ch == '"':
            quoted = True
        elif ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
    return depth <= 0 and not quoted


def parse_cfg(text):
    """[(section, {key: raw value text})] in file order; values may span lines."""
    sections, current, pending = [], None, None
    for raw in text.splitlines():
        if pending is not None:
            key, value = pending
            value += "\n" + raw
            if _balanced(value):
                current[1][key] = value.strip()
                pending = None
            else:
                pending = (key, value)
            continue
        line = raw.strip()
        if not line or line.startswith(";"):
            continue
        m = SECTION.match(line)
        if m:
            current = (m.group(1), {})
            sections.append(current)
            continue
        m = KEY.match(line)
        if m and current is not None:
            if _balanced(m.group(2)):
                current[1][m.group(1)] = m.group(2).strip()
            else:
                pending = (m.group(1), m.group(2))
    return sections


def unquote(value):
    v = (value or "").strip()
    return v[1:-1] if len(v) >= 2 and v[0] == v[-1] == '"' else v


def lint(project):
    """(problems, presets) for PROJECT/export_presets.cfg. Raises OSError when unreadable."""
    path = os.path.join(project, "export_presets.cfg")
    if not os.path.isfile(path):
        return [f"{path} does not exist: create the presets in the editor's Export dialog or start "
                "from templates/export_presets.cfg"], {}
    with open(path, encoding="utf-8") as fh:
        sections = parse_cfg(fh.read())
    problems, presets, names = [], {}, {}
    for name, keys in sections:
        m = re.fullmatch(r"preset\.(\d+)(\.options)?", name)
        if not m:
            problems.append(f"[{name}]: not a preset section ([preset.N] or [preset.N.options])")
            continue
        entry = presets.setdefault(int(m.group(1)), {"keys": None, "options": None})
        entry["options" if m.group(2) else "keys"] = keys
    indices = sorted(presets)
    if indices != list(range(len(indices))):
        problems.append(f"preset numbers {indices}: they must run 0, 1, 2 ... with no gap")
    for i in indices:
        keys, options = presets[i]["keys"], presets[i]["options"]
        where = f"[preset.{i}]"
        if keys is None:
            problems.append(f"{where}: only an options section; the preset itself is missing")
            continue
        for k in REQUIRED:
            if k not in keys:
                problems.append(f"{where}: no {k} (the engine prints an ERROR for it at every export)")
        label = unquote(keys.get("name"))
        if label:
            if label in names:
                problems.append(f"{where}: name {label!r} is also preset {names[label]}; --export-* picks by name")
            names[label] = i
        platform = unquote(keys.get("platform"))
        if platform and platform not in PLATFORMS:
            hint = f" (Godot 3 name; Godot 4 calls it {GODOT3_PLATFORMS[platform]})" if platform in GODOT3_PLATFORMS else ""
            problems.append(f"{where}: platform {platform!r}{hint} is not one of {', '.join(PLATFORMS)}: "
                            "the engine drops the preset without a message")
        flt = unquote(keys.get("export_filter"))
        if flt and flt not in FILTERS:
            problems.append(f"{where}: export_filter {flt!r} is not one of {', '.join(FILTERS)}; "
                            "the engine reads it as all_resources")
        if flt in NEEDS_FILES and "export_files" not in keys:
            problems.append(f"{where}: export_filter {flt} needs export_files=PackedStringArray(...)")
        if not options:
            problems.append(f"{where}: [preset.{i}.options] is missing or empty (ConfigFile drops an empty "
                            "section and the export prints ERROR); keep at least one option")
        for k, v in (options or {}).items():
            if re.search(r"password$", k) and unquote(v):
                problems.append(f"[preset.{i}.options] {k} holds a password: it would be committed; "
                                "leave it empty and pass it through the environment in CI")
        presets[i]["name"], presets[i]["platform"] = label, platform
    return problems, presets


# ---------------------------------------------------------------- Godot runs


def resolve_godot(flag):
    path = flag or os.environ.get("GODOT_BIN") or ""
    if path.rstrip("/").endswith(".app") and os.path.isdir(path):
        path = os.path.join(path.rstrip("/"), "Contents", "MacOS", "Godot")
    return path


def godot_run(cmd, timeout, cwd=None):
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=timeout, cwd=cwd)
        return r.returncode, ANSI.sub("", (r.stdout + b"\n" + r.stderr).decode("utf-8", "replace"))
    except subprocess.TimeoutExpired as e:
        return None, ANSI.sub("", ((e.stdout or b"") + b"\n" + (e.stderr or b"")).decode("utf-8", "replace"))


def marker_lines(text):
    lines, out = text.splitlines(), []
    for i, line in enumerate(lines):
        if MARKER.search(line):
            nxt = lines[i + 1].strip() if i + 1 < len(lines) and lines[i + 1].strip().startswith("at:") else ""
            item = line.strip() + (f" ({nxt})" if nxt else "")
            if item not in out:
                out.append(item)
    return out


def need_godot(a):
    godot = resolve_godot(a.godot)
    if not godot:
        print(f"{TOOL}: UNVERIFIED no Godot binary: pass --godot PATH or set GODOT_BIN")
        return None
    if not (os.path.isfile(godot) or shutil.which(godot)):
        print(f"{TOOL}: UNVERIFIED {godot} is not an executable")
        return None
    return godot


def cmd_pack(a):
    godot = need_godot(a)
    if godot is None:
        return 3
    out = os.path.abspath(a.out)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    if os.path.exists(out):
        os.remove(out)
    problems = []
    t0 = time.monotonic()
    code, text = godot_run([godot, "--headless", "-l", "en", "--path", a.project, "--export-pack", a.preset, out],
                           a.timeout)
    if code is None:
        print(f"{TOOL}: UNVERIFIED --export-pack did not finish within {a.timeout}s")
        return 3
    problems += [f"export: {m}" for m in marker_lines(text)]
    if code != 0:
        problems.append(f"export: --export-pack exited {code}")
    if not os.path.isfile(out) or os.path.getsize(out) == 0:
        problems.append(f"export: {out} was not written")
        for p in problems:
            print(f"FAIL {p}")
        print(f"{TOOL}: FAIL {len(problems)} problems exporting preset {a.preset!r}")
        return 2
    print(f"pack: {out} ({os.path.getsize(out)} bytes)")
    work = tempfile.mkdtemp(prefix="export-check-run-")
    try:
        lister = os.path.join(work, "list_pack.gd")
        with open(lister, "w", encoding="utf-8") as fh:
            fh.write(LIST_SCRIPT)
        empty = os.path.join(work, "cwd")
        os.makedirs(empty)
        code, text = godot_run([godot, "--headless", "-l", "en", "--main-pack", out, "--quit-after", "120",
                                "-s", lister], a.timeout, cwd=empty)
        files = re.findall(r"^PACK_FILE (\S+)$", text, re.M)
        if code is None or not re.search(r"^PACK_LIST_DONE files=\d+$", text, re.M):
            print(f"{TOOL}: UNVERIFIED listing the pack printed no PACK_LIST_DONE (exit {code})")
            return 3
        print(f"pack: {len(files)} files")
        for f in a.expect_file:
            if f not in files:
                problems.append(f"pack: {f} is not in the pack")
        for f in a.forbid_file:
            if f in files:
                problems.append(f"pack: {f} is in the pack")
        code, text = godot_run([godot, "--headless", "-l", "en", "--main-pack", out, "--quit-after",
                                str(a.frames)], a.timeout, cwd=empty)
        if code is None:
            print(f"{TOOL}: UNVERIFIED the pack's run did not quit within {a.timeout}s")
            return 3
        problems += [f"run: {m}" for m in marker_lines(text)]
        if code < 0 or code > 128:
            problems.append(f"run: Godot exited {code}: a crash")
        for line in a.expect:
            if line not in text:
                problems.append(f"run: the pack's run never printed {line!r}")
    finally:
        shutil.rmtree(work, ignore_errors=True)
    for p in problems:
        print(f"FAIL {p}")
    took = time.monotonic() - t0
    if problems:
        print(f"{TOOL}: FAIL {len(problems)} problems with preset {a.preset!r} ({took:.1f}s)")
        return 2
    print(f"{TOOL}: PASS preset {a.preset!r} packed, listed ({len(files)} files) and run "
          f"({len(a.expect)} expected lines, {len(a.expect_file)} expected and {len(a.forbid_file)} "
          f"forbidden files; {took:.1f}s)")
    return 0


def cmd_templates(a):
    godot = need_godot(a)
    if godot is None:
        return 3
    problems, presets = lint(a.project)
    preset = next((p for p in presets.values() if p.get("name") == a.preset), None)
    if preset is None:
        print(f"FAIL no preset named {a.preset!r} in {a.project}/export_presets.cfg")
        print(f"{TOOL}: FAIL the preset does not exist")
        return 2
    work = tempfile.mkdtemp(prefix="export-check-templates-")
    try:
        base = os.path.basename(unquote((preset.get("keys") or {}).get("export_path", ""))) or "export.bin"
        out = os.path.join(work, base)
        mode = "--export-release" if a.release else "--export-debug"
        code, text = godot_run([godot, "--headless", "-l", "en", "--path", a.project, mode, a.preset, out],
                               a.timeout)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    if code is None:
        print(f"{TOOL}: UNVERIFIED {mode} did not finish within {a.timeout}s")
        return 3
    missing = re.findall(r"No export template found at the expected path:\s*\n\s*(\S.*?)\s*$", text, re.M)
    for m in missing:
        print(f"MISSING {m}")
    if missing:
        folders = sorted({os.path.dirname(m) for m in missing})
        print(f"FAIL {len(missing)} export templates missing; the engine looks in {', '.join(folders)}")
        print(f"{TOOL}: FAIL {mode} {a.preset!r} cannot run here without the export templates of this exact "
              "engine version")
        return 2
    bad = marker_lines(text)
    if code != 0 or bad:
        for m in bad:
            print(f"FAIL {m}")
        print(f"{TOOL}: FAIL {mode} {a.preset!r} exited {code} with {len(bad)} marker lines")
        return 2
    print(f"{TOOL}: PASS {mode} {a.preset!r} ran: the templates are installed")
    return 0


def cmd_lint(a):
    try:
        problems, presets = lint(a.project)
    except (OSError, UnicodeDecodeError) as e:
        print(f"{TOOL}: UNVERIFIED cannot read export_presets.cfg: {e}")
        return 3
    for p in problems:
        print(f"FAIL {p}")
    names = ", ".join(f"{p.get('name')} ({p.get('platform')})" for p in presets.values() if p.get("name"))
    if problems:
        print(f"{TOOL}: FAIL {len(problems)} problems in {len(presets)} presets")
        return 2
    print(f"{TOOL}: PASS {len(presets)} presets: {names}")
    return 0


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] in (["selftest"], ["--selftest"]):
        return selftest(godot_cases="--no-godot" not in argv[1:])
    ap = UsageParser(prog="export_check.py", description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True, parser_class=UsageParser)
    p_lint = sub.add_parser("lint", help="check export_presets.cfg (no Godot)")
    p_lint.add_argument("project")
    p_pack = sub.add_parser("pack", help="--export-pack a preset, list the pack and run it")
    p_pack.add_argument("project")
    p_pack.add_argument("--preset", required=True)
    p_pack.add_argument("--out", required=True, help="the .pck (or .zip) to write")
    p_pack.add_argument("--expect", action="append", default=[], metavar="TEXT", help="a line the run must print")
    p_pack.add_argument("--expect-file", action="append", default=[], metavar="RES", help="must be in the pack")
    p_pack.add_argument("--forbid-file", action="append", default=[], metavar="RES", help="must not be in the pack")
    p_pack.add_argument("--frames", type=int, default=120, help="--quit-after for the run (default 120)")
    p_tpl = sub.add_parser("templates", help="try --export-debug and list the templates the engine wanted")
    p_tpl.add_argument("project")
    p_tpl.add_argument("--preset", required=True)
    p_tpl.add_argument("--release", action="store_true", help="--export-release instead of --export-debug")
    for p in (p_pack, p_tpl):
        p.add_argument("--godot", metavar="PATH", help="the Godot binary (default $GODOT_BIN)")
        p.add_argument("--timeout", type=float, default=300.0, help="wall-clock seconds per Godot run")
    a = ap.parse_args(argv)
    if not os.path.isfile(os.path.join(a.project, "project.godot")):
        print(f"{TOOL}: refused: {a.project} has no project.godot", file=sys.stderr)
        return 1
    return {"lint": cmd_lint, "pack": cmd_pack, "templates": cmd_templates}[a.cmd](a)


# ---------------------------------------------------------------- selftest

PROBE_PLUGIN_CFG = """[plugin]

name="export_probe"
description="selftest: prints what the engine read from each preset"
author=""
version="1"
script="plugin.gd"
"""

PROBE_PLUGIN = """@tool
extends EditorPlugin

var probe: EditorExportPlugin


func _enter_tree() -> void:
	probe = preload("probe.gd").new()
	add_export_plugin(probe)


func _exit_tree() -> void:
	remove_export_plugin(probe)
"""

PROBE = """@tool
extends EditorExportPlugin

const KEYS_FILE := "res://addons/export_probe/keys.txt"


func _get_name() -> String:
	return "ExportProbe"


func _export_begin(_features: PackedStringArray, _is_debug: bool, _path: String, _flags: int) -> void:
	var preset: EditorExportPreset = get_export_preset()
	print("EXPORT_PROBE preset=%s filter=%d" % [preset.get_preset_name(), preset.get_export_filter()])
	for key: String in FileAccess.get_file_as_string(KEYS_FILE).split("\\n", false):
		if preset.has(key):
			print("EXPORT_OPTION %s %s" % [key, JSON.stringify(get_option(key))])
		else:
			print("EXPORT_OPTION %s <absent>" % key)
"""

MAIN_GD = """extends Node


func _ready() -> void:
	var parcel: Resource = load("res://parcels/parcel.tres")
	print("COURIER_EXPORT_MAIN parcel=%s" % (parcel != null))
	get_tree().quit(0)
"""

MAIN_TSCN = """[gd_scene format=3]

[ext_resource type="Script" path="main.gd" id="1"]

[node name="Main" type="Node"]
script = ExtResource("1")
"""

RES = """[gd_resource type="Resource" format=3]

[resource]
"""


def build_project(root, presets_text, probe=True):
    os.makedirs(os.path.join(root, "parcels"))
    os.makedirs(os.path.join(root, "secret"))
    os.makedirs(os.path.join(root, "notes"))
    files = {
        "project.godot": 'config_version=5\n\n[application]\n\nconfig/name="GodotExportSelftest"\n'
                         'run/main_scene="res://main.tscn"\n'
                         + ('\n[editor_plugins]\n\nenabled=PackedStringArray("res://addons/export_probe/plugin.cfg")\n'
                            if probe else ""),
        "main.gd": MAIN_GD, "main.tscn": MAIN_TSCN, "parcels/parcel.tres": RES, "secret/key.tres": RES,
        "notes/route.txt": "rooftop route notes\n", "export_presets.cfg": presets_text,
    }
    if probe:
        os.makedirs(os.path.join(root, "addons", "export_probe"))
        files.update({"addons/export_probe/plugin.cfg": PROBE_PLUGIN_CFG,
                      "addons/export_probe/plugin.gd": PROBE_PLUGIN, "addons/export_probe/probe.gd": PROBE})
    for name, text in files.items():
        with open(os.path.join(root, name), "w", encoding="utf-8") as fh:
            fh.write(text)


def selftest(godot_cases=True):
    import contextlib
    import io
    template = os.path.join(os.path.dirname(HERE), "templates", "export_presets.cfg")
    shipped = open(template, encoding="utf-8").read()
    tmp = tempfile.mkdtemp(prefix="export-check-selftest-")

    def call(argv):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            try:
                code = main(argv)
            except SystemExit as e:
                code = e.code
        return code, buf.getvalue()

    def project(name, text, probe=True):
        root = os.path.join(tmp, name)
        os.makedirs(root)
        build_project(root, text, probe)
        return root

    one = ('[preset.0]\n\nname="Linux"\nplatform="Linux"\nrunnable=true\nexport_filter="all_resources"\n'
           'include_filter=""\nexclude_filter=""\nexport_path=""\n\n[preset.0.options]\n\n'
           'binary_format/architecture="x86_64"\n')
    lint_cases = [
        ("the shipped presets lint clean", project("shipped_lint", shipped, probe=False), 0, "PASS 6 presets"),
        ("an empty options section", project("empty_opts", one.split("[preset.0.options]")[0]
                                             + "[preset.0.options]\n\n", probe=False), 2, "missing or empty"),
        ("no include_filter", project("no_include", one.replace('include_filter=""\n', ""), probe=False), 2,
         "no include_filter"),
        ("a Godot 3 platform name", project("html5", one.replace('platform="Linux"', 'platform="HTML5"'),
                                            probe=False), 2, "Godot 4 calls it Web"),
        ("an unknown export_filter", project("bogus_filter", one.replace('"all_resources"', '"everything"'),
                                             probe=False), 2, "reads it as all_resources"),
        ("scenes without export_files", project("scenes", one.replace('"all_resources"', '"scenes"'), probe=False),
         2, "needs export_files"),
        ("two presets with one name", project("dupe", one + "\n" + one.replace("preset.0", "preset.1"),
                                              probe=False), 2, "also preset 0"),
        ("a gap in the numbers", project("gap", one.replace("preset.0", "preset.2"), probe=False), 2,
         "no gap"),
        ("a password in the file", project("password", one + 'keystore/release_password="hunter2"\n',
                                           probe=False), 2, "holds a password"),
        ("no presets file", project("nofile", "", probe=False), 2, "does not exist"),
        ("unknown flag", None, 1, "usage"),
    ]
    os.remove(os.path.join(tmp, "nofile", "export_presets.cfg"))
    failed, total = 0, 0
    for label, root, want, text in lint_cases:
        code, out = call(["lint", root] if root else ["lint", tmp, "--no-such-flag"])
        ok = code == want and text in out
        failed += not ok
        total += 1
        print(f"{'ok  ' if ok else 'FAIL'} {label}: exit {code} (want {want})"
              + ("" if ok else f"; wanted {text!r} in:\n{out}"))
    if godot_cases:
        if not resolve_godot(None):
            print(f"{TOOL}: UNVERIFIED selftest needs a Godot binary in GODOT_BIN (or --no-godot)")
            return 3
        root = project("shipped", shipped)
        sections = parse_cfg(shipped)
        names = [unquote(k["name"]) for s, k in sections if re.fullmatch(r"preset\.\d+", s)]
        options = {int(s.split(".")[1]): k for s, k in sections if s.endswith(".options")}
        with open(os.path.join(root, "addons", "export_probe", "keys.txt"), "w", encoding="utf-8") as fh:
            fh.write("\n".join(sorted({k for o in options.values() for k in o})) + "\n")
        for i, name in enumerate(names):
            out = os.path.join(tmp, "build", f"{i}.pck")
            code, text = call(["pack", root, "--preset", name, "--out", out, "--expect", "COURIER_EXPORT_MAIN parcel=true",
                               "--expect-file", "res://parcels/parcel.tres.remap",
                               "--forbid-file", "res://addons/export_probe/probe.gd.remap"])
            ok = code == 0 and "PASS" in text
            failed += not ok
            total += 1
            print(f"{'ok  ' if ok else 'FAIL'} the shipped preset {name!r} packs, lists and runs: exit {code}"
                  + ("" if ok else f"\n{text[-2500:]}"))
            # every option the template writes for this preset is one the engine read, with its value
            code, text = godot_run([resolve_godot(None), "--headless", "-l", "en", "--path", root, "--export-pack",
                                    name, os.path.join(tmp, "build", f"probe{i}.pck")], 300)
            read = dict(re.findall(r"^EXPORT_OPTION (\S+) (.*)$", text, re.M))
            wrong = [f"{k}: template {v}, engine {read.get(k)}" for k, v in options[i].items() if read.get(k) != v]
            ok = bool(read) and not wrong and f"EXPORT_PROBE preset={name} filter=0" in text
            failed += not ok
            total += 1
            print(f"{'ok  ' if ok else 'FAIL'} the engine read all {len(options[i])} options of {name!r} as written"
                  + ("" if ok else "\n  " + "\n  ".join(wrong or [text[-1500:]])))
        filt = project("filters", one.replace('include_filter=""', 'include_filter="notes/*.txt"')
                       .replace('exclude_filter=""', 'exclude_filter="secret/*, addons/*"'))
        godot_cases_list = [
            ("include and exclude filters reach the pack",
             ["pack", filt, "--preset", "Linux", "--out", os.path.join(tmp, "build", "filt.pck"),
              "--expect-file", "res://notes/route.txt", "--forbid-file", "res://secret/key.tres.remap",
              "--forbid-file", "res://secret/key.tres"], 0, "PASS"),
            ("a forbidden file that is there fails",
             ["pack", filt, "--preset", "Linux", "--out", os.path.join(tmp, "build", "filt2.pck"),
              "--forbid-file", "res://main.tscn.remap"], 2, "res://main.tscn.remap is in the pack"),
            ("an expected line the run never printed fails",
             ["pack", filt, "--preset", "Linux", "--out", os.path.join(tmp, "build", "filt3.pck"),
              "--expect", "COURIER_NEVER_SAID"], 2, "never printed"),
            ("a preset missing a required key fails on its ERROR lines",
             ["pack", project("noinc", one.replace('include_filter=""\n', ""), probe=False), "--preset", "Linux",
              "--out", os.path.join(tmp, "build", "noinc.pck")], 2, 'key "include_filter"'),
            ("an unknown preset fails",
             ["pack", filt, "--preset", "NoSuchPreset", "--out", os.path.join(tmp, "build", "none.pck")], 2,
             "Invalid export preset name"),
            ("templates are found, or each missing one is named",
             ["templates", root, "--preset", names[0]], None, "export_check: "),
        ]
        for label, argv, want, text in godot_cases_list:
            code, out = call(argv)
            if want is None:
                missing = re.findall(r"^MISSING (.+)$", out, re.M)
                ok = (code == 0 and not missing) or (code == 2 and missing and
                                                     not any(os.path.exists(m) for m in missing))
                label += f" ({'templates installed' if code == 0 else f'{len(missing)} missing'})"
            else:
                ok = code == want and text in out
            failed += not ok
            total += 1
            print(f"{'ok  ' if ok else 'FAIL'} {label}: exit {code}" + ("" if ok else f"\n{out[-2500:]}"))
        saved = os.environ.pop("GODOT_BIN", None)
        try:
            code, out = call(["pack", root, "--preset", names[0], "--out", os.path.join(tmp, "build", "x.pck")])
        finally:
            if saved is not None:
                os.environ["GODOT_BIN"] = saved
        ok = code == 3 and "no Godot binary" in out
        failed += not ok
        total += 1
        print(f"{'ok  ' if ok else 'FAIL'} no binary: exit {code} (want 3)")
    shutil.rmtree(tmp, ignore_errors=True)
    print(f"selftest: {'PASS' if not failed else 'FAIL'} {total - failed}/{total} checks"
          + ("" if godot_cases else " (lint only)"))
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())
