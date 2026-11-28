# Timeouts: two guards on every run

A Godot run can fail to end in two different ways, and each needs its own guard. Put both on
every `-s` and scene run, and the wall clock on every run, `--import` included.

| Hang | Example | What ends it | What it looks like |
|---|---|---|---|
| **The loop runs, nobody quits** | an error in a `-s` script's `_initialize` before `quit()` (a null call, `assert(false)`); a script that never calls `quit()` | `--quit-after N`: the main loop stops after N iterations | exit **0**, no sentinel. Without the backstop: it runs until killed |
| **The loop never completes an iteration** | `while` with no exit in `_ready`, a blocking call that never returns | only a wall clock outside Godot | killed: no exit code, whatever was printed before the hang |

`--quit-after` is a backstop, not a verdict: it turns the first kind of hang into a fast exit 0,
which is why the caller still requires the sentinel. It cannot help with the second kind,
because it counts iterations, and an iteration that never ends is never counted.

## The wall clock, in Python

macOS ships no `timeout` command, so the wall clock lives in the caller:

```python
import subprocess
try:
    r = subprocess.run([godot, '--headless', '-l', 'en', '--path', project,
                        '--quit-after', '360', '-s', runner, '--', scene, '60'],
                       capture_output=True, timeout=120, cwd=scratch_dir)
    code, out, err = r.returncode, r.stdout, r.stderr
except subprocess.TimeoutExpired as e:
    code, out, err = None, e.stdout or b'', e.stderr or b''     # killed: UNVERIFIED
```

What a killed run prints before the hang is kept: a line printed just before a busy loop is in
the captured stdout after the kill. So print a start line before each long step (`TEST START
...`, the scene path) and the report can say where it hung.

Pass `cwd` explicitly. Editor commands that write files (`--doctool` with no path, the
`--dump-extension-api` family) write into the current directory, and a project-less run looks
for a `project.godot` there.

## Choosing the numbers

- **Frames, not seconds, for scene runs.** `--fixed-fps 60` gives one physics tick per frame and
  no real-time wait: 300 frames run in a few milliseconds with 300 physics ticks. Without it the
  same 300 frames take about two seconds and give only about 126 physics ticks, because physics
  runs on the wall clock. A gate that wants "N frames of game" passes `--fixed-fps` and counts
  frames.
- **Backstop = the frames the script waits for, plus a margin.** A runner that awaits 60 frames
  gets `--quit-after 360`. A backstop smaller than the frames the script waits for ends the run
  before the sentinel; that run reads as UNVERIFIED, and looks like a hang.
- **Wall clock = the slowest honest run, times a few.** Tiny projects import in one to three
  seconds and run a loader or 60 frames in well under one; the first run of a new project name
  takes about two seconds longer. A real project's first `--import` can take minutes (every
  asset is imported); later imports only touch what changed. `scripts/godot_verify.py` defaults to
  300 s per run; raise `--timeout` for the first import of a large project rather than lowering
  the guard elsewhere.
- **A timeout is UNVERIFIED, not FAIL.** The gate cannot tell a hang from a slow machine. When the
  same run also prints markers, those are real and the verdict is FAIL; the timeout is reported
  beside them.

## Where the time goes in the gate

| Stage | Wall clock | Backstop |
|---|---|---|
| `--version` | 60 s | none (it exits at once) |
| `--import` | `--timeout` | none: it exits by itself once the import is done |
| loader (`-s verify_loader.gd`) | `--timeout` | `--quit-after 300`: the work happens in `_initialize`, before the first iteration |
| each scene (`-s scene_runner.gd`) | `--timeout` | `--quit-after` frames + 300 |
