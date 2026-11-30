#!/usr/bin/env python3
"""Run every shipped script's selftest; the exit code is the verdict.

Each row of SELFTESTS below is one script: how its selftest is called and what it needs.
A row whose dependency is missing prints `SKIP (missing dep: ...)` and does not count as a
failure; a row that runs passes on exit 0 and fails on anything else (or a timeout). A
script under any plugin's skills/ that defines a selftest but has no row fails the run too, so a new
selftest cannot be left out by accident.

Dependencies: stdlib, numpy, pillow, scipy, cv2 and torch must import in this interpreter;
ffmpeg must be on PATH; bpy rows run inside Blender, and only when --blender PATH is given
(`blender -b --factory-startup --python-exit-code 1 -P SCRIPT -- ARGS`: without that flag Blender
exits 0 after an uncaught Python error, and a crashed selftest would pass).

godot rows run only when a Godot binary is given: --godot PATH, or the GODOT_BIN this runner
was started with (a macOS `Godot.app` is taken to its `Contents/MacOS/Godot`). A godot row is a
Python script run by this interpreter like any other row, with GODOT_BIN set in its environment
to that binary; the script starts Godot itself (headless, under a timeout, in a temp project
outside the repository) and turns what Godot printed into its exit code, since Godot exits 0
after script errors. Before the rows a canary runs the binary (`--version`, then a headless
SceneTree script in a temp project that must print a sentinel). A canary that fails fails the
run, and so does a given binary with every godot row skipped on another dependency.

unity rows need the unity CLI and start no Editor: --unity PATH, else the UNITY_CLI this runner
was started with, else `unity` on PATH; the row gets UNITY_CLI set to it. Its canary runs
`unity version --format json`, which must parse and name 1.1.0 or later. A canary that fails
fails the run when the CLI was named (--unity or UNITY_CLI); one found on PATH that fails it
only makes the unity rows skip. With no CLI the unity rows skip.

  python3 tools/run-selftests.py                          # every row this machine can run
  python3 tools/run-selftests.py --only codex-visual      # rows whose path contains this
  python3 tools/run-selftests.py --blender /path/to/blender
  python3 tools/run-selftests.py --godot /path/to/Godot   # or GODOT_BIN=/path/to/Godot
  python3 tools/run-selftests.py --unity ~/.unity/bin/unity   # or UNITY_CLI=..., or unity on PATH

Exit codes: 0 every row that ran passed; 1 a row failed, a selftest has no row, the Godot
canary or a named unity CLI's canary failed, or a usage error. Standard library only.
"""
import argparse
import importlib.util
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import time

import plugins

ROOT = pathlib.Path(__file__).resolve().parent.parent

TIMEOUT = 900

# path (`<skill>/<path>`, resolved in whichever plugin carries the skill), argv, dependencies.
# Keep it sorted by path.
SELFTESTS = [
    ('art-asset-registry/scripts/registry.py', ['selftest'], ['stdlib']),
    ('art-asset-registry/scripts/registry_adopt.py', ['selftest'], ['stdlib']),
    ('art-asset-registry/scripts/registry_ingest.py', ['selftest'], ['stdlib']),
    ('blender-character-rig/scripts/assemble_parts.py', ['--selftest'], ['bpy', 'numpy']),
    ('blender-character-rig/scripts/eye_fit.py', ['--selftest'], ['numpy', 'pillow']),
    ('blender-character-rig/scripts/hand_parts.py', ['--selftest'], ['numpy']),
    ('blender-character-rig/scripts/part_math.py', ['--selftest'], ['numpy', 'pillow']),
    ('blender-character-rig/scripts/rest_gate.py', ['--selftest'], ['bpy', 'numpy']),
    ('blender-character-rig/scripts/bcr_weight_donor.py', ['--selftest'], ['bpy', 'numpy']),
    ('blender-character-rig/scripts/bcr_rest_bake.py', ['--selftest'], ['bpy', 'numpy']),
    ('blender-character-rig/scripts/ship_merge.py', ['--selftest'], ['bpy', 'numpy']),
    ('blender-character-rig/scripts/shell_strip.py', ['--selftest'], ['numpy', 'pillow', 'scipy']),
    ('blender-character-rig/scripts/game_mesh.py', ['--selftest'], ['numpy']),
    ('blender-character-rig/scripts/game_mesh.py', ['--selftest-blender'], ['bpy', 'numpy']),
    ('blender-character-rig/scripts/tests/test_bcr_attach.py', ['--selftest'], ['bpy', 'numpy']),
    ('blender-retarget/scripts/bakeoff_report.py', ['selftest'], ['stdlib']),
    ('blender-retarget/scripts/clip_metrics.py', ['selftest'], ['numpy']),
    ('blender-retarget/scripts/contract_map.py', ['selftest'], ['numpy']),
    ('blender-retarget/scripts/motion_metrics.py', ['--selftest'], ['numpy']),
    ('blender-retarget/scripts/tests/test_arp_clip.py', [], ['bpy', 'numpy']),
    ('blender-retarget/scripts/tests/test_arp_export.py', [], ['bpy', 'numpy']),
    ('blender-retarget/scripts/tests/test_arp_export_engines.py', [], ['bpy', 'numpy']),
    ('blender-retarget/scripts/tests/test_audit_exit.py', [], ['bpy', 'numpy']),
    ('blender-retarget/scripts/tests/test_blender_common.py', [], ['bpy', 'numpy']),
    ('blender-retarget/scripts/tests/test_drift_rotation.py', [], ['bpy', 'numpy']),
    ('blender-retarget/scripts/tests/test_library_resolve.py', [], ['bpy', 'numpy']),
    ('blender-retarget/scripts/tests/test_retarget_conjugation.py', [], ['bpy', 'numpy']),
    ('blender-retarget/scripts/tests/test_retarget_translation.py', [], ['bpy', 'numpy']),
    ('blender-retarget/scripts/tests/test_weights_numpy.py', [], ['bpy', 'numpy']),
    ('character-autorig/scripts/arp_markers.py', ['--selftest'], ['numpy']),
    ('character-autorig/scripts/arp_markers.py', ['--selftest'], ['bpy', 'numpy']),
    ('character-autorig/scripts/arp_smart.py', ['--selftest'], ['stdlib']),
    ('character-autorig/scripts/autorig.py', ['--selftest'], ['stdlib']),
    ('character-autorig/scripts/deform_gate.py', ['--selftest'], ['bpy', 'numpy']),
    ('character-autorig/scripts/mesh_check.py', ['--selftest'], ['numpy']),
    ('character-autorig/scripts/rig_exam.py', ['--selftest'], ['numpy', 'pillow']),
    ('character-autorig/scripts/rig_exam_blender.py', ['--selftest'], ['bpy', 'numpy']),
    ('character-autorig/scripts/secondary_chains.py', ['--selftest'], ['bpy', 'numpy']),
    ('codex-visual/scripts/audit_3d_source.py', ['--selftest'], ['numpy', 'pillow']),
    ('codex-visual/scripts/audit_frames.py', ['--selftest'], ['numpy', 'pillow']),
    ('codex-visual/scripts/breathe.py', ['--selftest'], ['numpy', 'pillow']),
    ('codex-visual/scripts/codex_generate.py', ['--selftest'], ['stdlib']),
    ('codex-visual/scripts/contact_sheet.py', ['--selftest'], ['pillow']),
    ('codex-visual/scripts/embed.py', ['--selftest'], ['numpy', 'pillow']),
    ('codex-visual/scripts/audit_identity.py', ['--selftest'], ['numpy', 'pillow']),
    ('codex-visual/scripts/prereview.py', ['--selftest'], ['pillow']),
    ('codex-visual/scripts/key_unmix.py', ['--selftest'], ['numpy', 'pillow']),
    ('codex-visual/scripts/openai_generate.py', ['--selftest'], ['stdlib']),
    ('codex-visual/scripts/overview_sheet.py', ['--selftest'], ['pillow']),
    ('codex-visual/scripts/pick_key.py', ['--selftest'], ['numpy', 'pillow']),
    ('codex-visual/scripts/pixel_ops.py', ['--selftest'], ['numpy', 'pillow']),
    ('codex-visual/scripts/sheet_to_frames.py', ['--selftest'], ['numpy', 'pillow']),
    ('codex-visual/scripts/slice_grid.py', ['--selftest'], ['pillow']),
    ('comfyui-asset-generation/scripts/backend_config.py', ['--selftest'], ['stdlib']),
    ('comfyui-asset-generation/scripts/camera_gate.py', ['selftest'], ['numpy', 'pillow']),
    ('comfyui-asset-generation/scripts/cloud_client.py', ['--selftest'], ['stdlib']),
    ('comfyui-asset-generation/scripts/cubism_psd.py', ['--selftest'], ['numpy', 'pillow', 'scipy']),
    ('comfyui-asset-generation/scripts/depth_map.py', ['--selftest'], ['numpy', 'pillow', 'scipy']),
    ('comfyui-asset-generation/scripts/face_split.py', ['--selftest'], ['numpy', 'pillow', 'scipy']),
    ('comfyui-asset-generation/scripts/graph_diff.py', ['--selftest'], ['stdlib']),
    ('comfyui-asset-generation/scripts/hand_views.py', ['--selftest'], ['numpy', 'pillow', 'scipy']),
    ('comfyui-asset-generation/scripts/layer_split.py', ['--selftest'], ['numpy', 'pillow', 'scipy']),
    ('comfyui-asset-generation/scripts/portrait_rig.py', ['--selftest'], ['numpy', 'pillow', 'scipy']),
    ('comfyui-asset-generation/scripts/layout_map.py', ['selftest'], ['numpy', 'pillow']),
    ('comfyui-asset-generation/scripts/part_views.py', ['--selftest'], ['numpy', 'pillow', 'scipy']),
    ('comfyui-asset-generation/scripts/psd_write.py', ['--selftest'], ['numpy', 'pillow']),
    ('comfyui-asset-generation/scripts/scene_layers.py', ['--selftest'], ['numpy', 'pillow', 'scipy']),
    ('godot-2d-controller/scripts/motor_probe_2d.py', ['--selftest'], ['godot']),
    ('godot-2d-rendering/scripts/canvas_check.py', ['--selftest'], ['godot']),
    ('godot-2d-rig/scripts/rig2d_to_scene.py', ['--selftest'], ['godot']),
    ('godot-2d-sprites/scripts/frames_to_spriteframes.py', ['--selftest'], ['godot']),
    ('godot-3d-controller/scripts/motor_probe_3d.py', ['--selftest'], ['godot']),
    ('godot-3d-models/scripts/model_audit.py', ['--selftest'], ['bpy', 'godot']),
    ('godot-animation/scripts/tree_probe.py', ['--selftest'], ['godot']),
    ('godot-audio/scripts/bus_meter.py', ['--selftest'], ['godot']),
    ('godot-camera/scripts/camera_check.py', ['--selftest'], ['godot']),
    ('godot-cli/scripts/godot_run.py', ['--selftest'], ['godot']),
    ('godot-export/scripts/export_check.py', ['--selftest', '--no-godot'], ['stdlib']),
    ('godot-export/scripts/export_check.py', ['--selftest'], ['godot']),
    ('godot-gameplay/scripts/fingerprint.py', ['--selftest'], ['stdlib']),
    ('godot-gdscript/scripts/gdscript_strict.py', ['--selftest'], ['godot']),
    ('godot-input/scripts/input_check.py', ['--selftest'], ['godot']),
    ('godot-new-project/scripts/new_project.py', ['--selftest', '--no-godot'], ['stdlib']),
    ('godot-new-project/scripts/new_project.py', ['--selftest'], ['godot']),
    ('godot-physics/scripts/physics_probe.py', ['--selftest'], ['godot']),
    ('godot-play-harness/scripts/journey_run.py', ['--selftest'], ['godot']),
    ('godot-play-harness/scripts/timeline_report.py', ['--selftest'], ['stdlib']),
    ('godot-profiling/scripts/compare_runs.py', ['--selftest'], ['stdlib']),
    ('godot-profiling/scripts/perf_run.py', ['--selftest'], ['godot']),
    ('godot-rendering-3d/scripts/renderer_check.py', ['--selftest'], ['godot']),
    ('godot-rigged-character/scripts/bone_map.py', ['--selftest'], ['bpy', 'godot']),
    ('godot-scene-files/scripts/scene_lint.py', ['selftest'], ['stdlib']),
    ('godot-scene-files/scripts/scene_tree.py', ['--selftest'], ['godot']),
    ('godot-scene-flow/scripts/scene_flow_check.py', ['--selftest'], ['godot']),
    ('godot-testing/scripts/run_tests.py', ['--selftest'], ['godot']),
    ('godot-tilemap/scripts/tileset_from_sheet.py', ['--selftest'], ['godot']),
    ('godot-ui/scripts/ui_probe.py', ['--selftest'], ['godot']),
    ('godot-verify/scripts/godot_verify.py', ['--selftest'], ['godot']),
    ('godot-version-guard/scripts/version_scan.py', ['--selftest'], ['stdlib']),
    ('godot-version-guard/scripts/version_scan.py', ['--selftest', '--engine'], ['godot']),
    ('humanoid-motion/scripts/bvh_io.py', ['--selftest'], ['numpy']),
    ('humanoid-motion/scripts/contact_bake.py', ['--selftest'], ['numpy']),
    ('humanoid-motion/scripts/contact_bake.py', ['--selftest-blender'], ['bpy', 'numpy']),
    ('humanoid-motion/scripts/twocam/blender/apply_motion.py', ['--selftest'], ['bpy', 'numpy']),
    ('humanoid-motion/scripts/twocam/blender/prepare_rig.py', ['--selftest'], ['bpy', 'numpy']),
    ('humanoid-motion/scripts/twocam/blender/render_baked.py', ['--selftest'], ['bpy', 'numpy']),
    ('humanoid-motion/scripts/twocam/blender/render_dataset.py', ['--selftest'], ['bpy', 'numpy']),
    ('humanoid-motion/scripts/twocam/blender/render_ref.py', ['--selftest'], ['bpy', 'numpy']),
    ('humanoid-motion/scripts/twocam/detect.py', ['--selftest'], ['numpy', 'cv2', 'torch']),
    ('humanoid-motion/scripts/twocam/exam.py', ['--selftest'], ['numpy']),
    ('humanoid-motion/scripts/twocam/film.py', ['--selftest'], ['numpy', 'cv2']),
    ('humanoid-motion/scripts/twocam/layout.py', ['--selftest'], ['numpy']),
    ('humanoid-motion/scripts/twocam/make_prompt.py', ['--selftest'], ['numpy']),
    ('humanoid-motion/scripts/twocam/prop_track.py', ['--selftest'], ['numpy', 'cv2', 'torch']),
    ('humanoid-motion/scripts/twocam/skeleton.py', ['--selftest'], ['numpy']),
    ('humanoid-motion/scripts/twocam/solve.py', ['--selftest'], ['numpy', 'torch']),
    ('humanoid-motion/scripts/twocam/train.py', ['--selftest'], ['numpy', 'cv2', 'torch']),
    ('humanoid-motion/scripts/twocam/twocam.py', ['--selftest'], ['numpy']),
    ('mesh-texture-paint/scripts/concept_match.py', ['--selftest'], ['numpy', 'pillow', 'scipy']),
    ('mesh-texture-paint/scripts/mvtex.py', ['--selftest'], ['numpy', 'pillow', 'scipy']),
    ('mesh-texture-paint/scripts/paint_loop.py', ['--selftest'], ['numpy', 'pillow', 'scipy']),
    ('mesh-texture-paint/scripts/ph3_paint.py', ['--selftest'], ['stdlib']),
    ('mesh-texture-paint/scripts/qwen_paint.py', ['--selftest'], ['stdlib']),
    ('sprite-from-video/scripts/video_canvas.py', ['--selftest'], ['numpy', 'pillow']),
    ('sprite-from-video/scripts/video_frames.py', ['--selftest'], ['numpy', 'pillow', 'ffmpeg']),
    ('sprite-from-video/scripts/video_loop.py', ['--selftest'], ['numpy', 'pillow']),
    ('unity-2d-level/scripts/level_validate.py', ['selftest'], ['stdlib']),
    ('unity-audio/scripts/spectrum_check.py', ['selftest'], ['numpy']),
    ('unity-camera/scripts/camera_jitter.py', ['selftest'], ['stdlib']),
    ('unity-cli/scripts/unity_run.py', ['--selftest'], ['stdlib']),
    ('unity-cli/scripts/unity_run.py', ['--selftest', '--real'], ['unity']),
    ('unity-debug/scripts/merge_results.py', ['selftest'], ['stdlib']),
    ('unity-game-brief/scripts/examples/courier_run_preview.py', ['selftest'], ['numpy', 'pillow', 'ffmpeg']),
    ('unity-game-brief/scripts/preview_compose.py', ['selftest'], ['numpy', 'pillow', 'ffmpeg']),
    ('unity-game-brief/scripts/preview_reel.py', ['selftest'], ['numpy', 'pillow', 'ffmpeg']),
    ('unity-game-feel/scripts/screen_smoothness.py', ['selftest'], ['stdlib']),
    ('unity-gameplay/scripts/jump_report.py', ['selftest'], ['stdlib']),
    ('unity-new-project/scripts/pure_tests.py', ['selftest'], ['stdlib']),
    ('unity-play-harness/scripts/journey_report.py', ['selftest'], ['stdlib']),
    ('unity-play-harness/scripts/probe.py', ['--selftest'], ['stdlib']),
    ('unity-profiling/scripts/compare_windows.py', ['selftest'], ['stdlib']),
    ('unity-rigged-character/scripts/fbx_textures.py', ['--selftest'], ['stdlib']),
    ('unreal-asset-import/scripts/import_plan.py', ['--selftest'], ['stdlib']),
    ('unreal-automation-tests/scripts/test_report.py', ['--selftest'], ['stdlib']),
    ('unreal-blueprint-boundary/scripts/bp_surface.py', ['--selftest'], ['stdlib']),
    ('unreal-compile-loop/scripts/build_run.py', ['--selftest'], ['stdlib']),
    ('unreal-config-logs/scripts/ini_resolve.py', ['--selftest'], ['stdlib']),
    ('unreal-config-logs/scripts/log_scan.py', ['--selftest'], ['stdlib']),
    ('unreal-cpp-reflection/scripts/reflection_lint.py', ['--selftest'], ['stdlib']),
    ('unreal-editor-python/scripts/editor_run.py', ['--selftest'], ['stdlib']),
    ('unreal-enhanced-input/scripts/input_lint.py', ['--selftest'], ['stdlib']),
    ('unreal-gameplay-framework/scripts/framework_check.py', ['--selftest'], ['stdlib']),
    ('unreal-gas/scripts/gas_check.py', ['--selftest'], ['stdlib']),
    ('unreal-mcp/scripts/mcp_config_check.py', ['--selftest'], ['stdlib']),
    ('unreal-modules-build/scripts/module_graph.py', ['--selftest'], ['stdlib']),
    ('unreal-packaging/scripts/uat_run.py', ['--selftest'], ['stdlib']),
    ('unreal-project/scripts/project_probe.py', ['--selftest'], ['stdlib']),
    ('unreal-replication/scripts/rep_lint.py', ['--selftest'], ['stdlib']),
    ('unreal-rigged-character/scripts/role_map_chains.py', ['--selftest'], ['stdlib']),
]

MODULES = {'numpy': 'numpy', 'pillow': 'PIL', 'scipy': 'scipy', 'cv2': 'cv2', 'torch': 'torch'}
HAS_SELFTEST = re.compile(r'^def (?:selftest|cmd_selftest|selftest_host)\(', re.M)


def run(cmd: list, timeout: int, extra_env: dict | None = None) -> tuple:
    """(exit code, stdout + stderr) of cmd; the code is None on a timeout. Reuses check-registry's run()."""
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE='1', PYTHONUTF8='1', **(extra_env or {}))
    try:
        r = subprocess.run(cmd, cwd=ROOT, env=env, capture_output=True, text=True,
                           encoding='utf-8', errors='replace', timeout=timeout)
    except subprocess.TimeoutExpired:
        return None, f'timed out after {timeout}s'
    return r.returncode, r.stdout + r.stderr


def tail(out: str, n: int = 15) -> str:
    lines = out.rstrip().splitlines()[-n:]
    return ''.join(f'\n    {line}' for line in lines)


def resolve_godot(flag: str | None) -> str | None:
    """The Godot binary from --godot, else $GODOT_BIN; a macOS .app bundle becomes its executable."""
    path = flag or os.environ.get('GODOT_BIN') or None
    if path and path.rstrip('/').endswith('.app') and os.path.isdir(path):
        path = os.path.join(path.rstrip('/'), 'Contents', 'MacOS', 'Godot')
    return path


def resolve_unity(flag: str | None) -> tuple:
    """(the unity CLI from --unity, else $UNITY_CLI, else `unity` on PATH, or None; whether it was named)."""
    named = flag or os.environ.get('UNITY_CLI') or None
    if named:
        return shutil.which(named) or named, True
    return shutil.which('unity'), False


def missing_deps(deps: list, blender: str | None, godot: str | None = None, unity: str | None = None) -> list:
    """The deps this machine lacks. godot None means $GODOT_BIN and unity None the CLI resolve_unity
    finds, so callers that predate them see them too."""
    missing = []
    for dep in deps:
        if dep == 'stdlib':
            continue
        if dep == 'ffmpeg':
            ok = shutil.which('ffmpeg') is not None
        elif dep == 'bpy':
            ok = bool(blender)
        elif dep == 'godot':
            ok = bool(godot if godot is not None else resolve_godot(None))
        elif dep == 'unity':
            ok = bool(unity if unity is not None else resolve_unity(None)[0])
        else:
            ok = importlib.util.find_spec(MODULES[dep]) is not None
        if not ok:
            missing.append({'bpy': 'bpy (no --blender)', 'godot': 'godot (no --godot or GODOT_BIN)',
                            'unity': 'unity (no --unity, UNITY_CLI or unity CLI 1.1+ on PATH)'}.get(dep, dep))
    return missing


CANARY_SCRIPT = """extends SceneTree

func _initialize() -> void:
\tprint("GODOT_CANARY_OK ", Engine.get_version_info()["string"])
\tquit(0)
"""


def godot_canary(godot: str) -> tuple:
    """(ok, message): the binary prints a version, then runs a headless SceneTree script in a temp
    project and prints its sentinel. A binary that only starts, or exits 0 without the sentinel,
    fails."""
    code, out = run([godot, '--version'], 60)
    version = out.strip().splitlines()[-1] if out.strip() else ''
    if code != 0 or not re.match(r'^\d+\.\d+(?:\.\d+)?\.\w+', version):
        return False, f'{godot} --version exited {code} and printed {version[:80]!r}, not a Godot version'
    tmp = tempfile.mkdtemp(prefix='game-studio-godot-canary-')
    try:
        pathlib.Path(tmp, 'project.godot').write_text('config_version=5\n\n[application]\n\n'
                                                       'config/name="GodotCanary"\n', encoding='utf-8')
        pathlib.Path(tmp, 'canary.gd').write_text(CANARY_SCRIPT, encoding='utf-8')
        code, out = run([godot, '--headless', '-l', 'en', '--path', tmp, '--quit-after', '120',
                         '-s', 'res://canary.gd'], 120)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    m = re.search(r'^GODOT_CANARY_OK (\S+)', out, re.M)
    if code != 0 or not m:
        return False, f'{godot} did not run a headless script (exit {code}){tail(out, 6)}'
    return True, f'{godot} runs headless scripts ({version})'


UNITY_MIN = (1, 1, 0)


def unity_canary(unity: str) -> tuple:
    """(ok, message): `unity version --format json` prints the CLI's envelope with data.version
    1.1.0 or later. A pre-release (1.0.0-beta.9) sorts below its release."""
    code, out = run([unity, 'version', '--format', 'json', '--non-interactive', '--no-banner'], 60)
    version = None
    start = out.find('{')
    try:
        doc = json.JSONDecoder().raw_decode(out, start)[0] if start >= 0 else {}
        version = (doc.get('data') or {}).get('version') if isinstance(doc, dict) else None
    except ValueError:
        pass
    m = re.match(r'^(\d+)\.(\d+)\.(\d+)(\S*)$', str(version or ''))
    if code != 0 or not m:
        return False, f'{unity} version --format json exited {code} and named no version{tail(out, 4)}'
    parts = tuple(int(g) for g in m.groups()[:3]) + ((-1,) if m.group(4) else ())
    if parts < UNITY_MIN:
        return False, f'{unity} is CLI {version}; the unity rows need 1.1.0 or later'
    return True, f'{unity} is CLI {version}'


def unlisted() -> list:
    """Scripts that define a selftest but have no row."""
    listed = {path for path, _, _ in SELFTESTS}
    out = []
    for f in sorted(p for d in plugins.skill_dirs() for p in d.rglob('*.py')):
        if '__pycache__' in f.parts:
            continue
        rel = plugins.rel_to_skills(f)
        if rel not in listed and HAS_SELFTEST.search(f.read_text(encoding='utf-8', errors='replace')):
            out.append(rel)
    return out


class UsageParser(argparse.ArgumentParser):
    def error(self, message):   # a usage error is exit 1, like a failed row
        self.print_usage(sys.stderr)
        self.exit(1, f'{self.prog}: error: {message}\n')


def main() -> int:
    ap = UsageParser(description=__doc__.split('\n')[0])
    ap.add_argument('--blender', metavar='PATH', help='a Blender executable: also run the bpy rows')
    ap.add_argument('--godot', metavar='PATH', help='a Godot executable (default $GODOT_BIN): also run the godot rows')
    ap.add_argument('--unity', metavar='PATH',
                    help='the unity CLI (default $UNITY_CLI, else unity on PATH): run the unity rows')
    ap.add_argument('--only', metavar='TEXT', help='only the rows whose path contains TEXT')
    ap.add_argument('--timeout', type=int, default=TIMEOUT, help=f'seconds per script (default {TIMEOUT})')
    a = ap.parse_args()
    if a.blender and not (os.path.isfile(a.blender) or shutil.which(a.blender)):
        print(f'--blender {a.blender}: no such executable')
        return 1
    godot = resolve_godot(a.godot)
    if godot and not (os.path.isfile(godot) or shutil.which(godot)):
        print(f'{"--godot" if a.godot else "GODOT_BIN"} {godot}: no such executable')
        return 1
    unity, unity_named = resolve_unity(a.unity)
    if unity_named and not (os.path.isfile(unity) or shutil.which(unity)):
        print(f'{"--unity" if a.unity else "UNITY_CLI"} {unity}: no such executable')
        return 1

    considered = ran = passed = skipped = 0
    godot_considered = godot_ran = 0
    failures = []
    if godot:
        ok, message = godot_canary(godot)
        print(f'{"PASS" if ok else "FAIL"} godot canary: {message}')
        if not ok:
            failures.append('godot canary')
    if unity:
        ok, message = unity_canary(unity)
        if ok or unity_named:
            print(f'{"PASS" if ok else "FAIL"} unity canary: {message}')
        else:
            print(f'SKIP unity canary (found on PATH, so the unity rows skip): {message}')
        if not ok:
            failures += ['unity canary'] if unity_named else []
            unity = None
    for path, argv, deps in SELFTESTS:
        if a.only and a.only not in path:
            continue
        considered += 1
        label = (f'{path} {" ".join(argv)}' + (' (Blender)' if 'bpy' in deps else '')
                 + (' (Godot)' if 'godot' in deps else '') + (' (unity CLI)' if 'unity' in deps else ''))
        godot_considered += 'godot' in deps
        script = plugins.skill_path(path)
        if not script.is_file():
            failures.append(label)
            print(f'FAIL {label}: the script is missing')
            continue
        missing = missing_deps(deps, a.blender, godot or '', unity or '')
        if missing:
            skipped += 1
            print(f'SKIP (missing dep: {", ".join(missing)}) {label}')
            continue
        if 'bpy' in deps:
            cmd = [a.blender, '-b', '--factory-startup', '--python-exit-code', '1', '-P', str(script), '--', *argv]
        else:
            cmd = [sys.executable, str(script), *argv]
        ran += 1
        godot_ran += 'godot' in deps
        start = time.monotonic()
        code, out = run(cmd, a.timeout, {**({'GODOT_BIN': godot} if godot else {}),
                                         **({'UNITY_CLI': unity} if unity else {})})
        took = time.monotonic() - start
        if code == 0:
            passed += 1
            print(f'PASS {label} ({took:.1f}s)')
        else:
            failures.append(label)
            print(f'FAIL {label}: exit {code} ({took:.1f}s){tail(out)}')

    if godot and godot_considered and not godot_ran:
        failures.append('godot rows')
        print(f'FAIL a Godot binary was given, but all {godot_considered} godot rows skipped on another dependency')
    missing_rows = [] if a.only else unlisted()
    for rel in missing_rows:
        print(f'FAIL {rel}: defines a selftest but has no row in tools/run-selftests.py')
    print(f'{considered} selftests: {ran} ran, {passed} passed, {len(failures)} failed, {skipped} skipped'
          + (f'; {len(missing_rows)} without a row' if missing_rows else ''))
    return 1 if failures or missing_rows else 0


if __name__ == '__main__':
    sys.exit(plugins.guarded(main))
