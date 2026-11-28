# Frames: what a run can capture

> Part of `godot-play-harness`. The timeline is the record a test asserts on; a picture is for a
> person. This file says which runs can produce one.

## Headless renders nothing

`--headless` runs the dummy renderer:

| Attempt under `--headless` | Result |
|---|---|
| `get_viewport().get_texture().get_image()` | null, with `ERROR: Parameter "t" is null.` (the dummy texture storage) |
| `--write-movie out.png` or `.avi` | **crash**: `handle_crash: Program crashed with signal 11`, only a few bytes written |
| `Engine.get_frames_drawn()` | always 0 |
| `RenderingServer.get_current_rendering_driver_name()` | still names the desktop driver, so it proves nothing about pixels |

So a headless journey records numbers only. `journey_recorder.gd`'s `capture()` returns `""` at
once under headless (it checks `DisplayServer.get_name()`), and `journey_run.py` refuses
`--capture` and `--movie` without `--windowed` (exit 1) rather than crash or record nothing.
Shaders still compile in the shader language headless, so a shader error shows as
`SHADER ERROR:`; whether the GPU back end accepts the shader is never checked there.

## A small window captures, unattended

Drop `--headless` and ask for a small window at a fixed place:

```bash
godot -l en --path . --resolution 64x48 --position 0,0 --fixed-fps 60 --quit-after 3600 -- \
    --journey=res://journeys/approach_gate_journey.gd --journey-out=/tmp/journeys --capture
```

or, with the same verdict rules as a headless run:

```bash
python3 scripts/journey_run.py --project . --journey res://journeys/approach_gate_journey.gd \
    --out /tmp/journeys --windowed --capture --seed 7
```

The template journey calls `await recorder.capture(get_viewport(), "arrival")` on its milestone
frame; `capture()` waits for `RenderingServer.frame_post_draw` (an image read before the frame is
drawn is black or stale) and saves `01_arrival.png` beside the timeline, printing
`[JOURNEY] FRAME <path> <w>x<h>`. The run needs no interaction and takes about a second; the saved
image can be 64x64 when 64x48 is asked for, so read the size from the file, not from the flag.

`--write-movie` works in a windowed run: `--write-movie /tmp/movie/route.png` writes one PNG per
frame (`route00000000.png` ...) plus a `.wav` (an `.avi` path is guidance; headless it crashes).
`--write-movie` forces a fixed frame rate of its own, and `--quit-after` sets how many frames it
writes.

`journey_run.py --selftest --windowed` exercises both (a milestone PNG, a PNG movie); the default
selftest stays headless and opens no window.

## Where a window exists

A window opens on the screen of a desktop session. Keep windowed runs out of CI and out of any
selftest that runs by default. A windowed run on a CI machine without a display, on Linux or
Windows, under a virtual display server, or with a GPU other than the desktop's own is guidance:
check that it captures before relying on it. The OpenGL compatibility driver
(`--rendering-driver opengl3`) also captures pixels on a macOS desktop.

## What a frame is for

- **A pair, same milestone, before and after**: named so the pairing is obvious, sent with the
  numbers from `timeline_report.py --before`. The numbers prove the change did what it claims;
  whether it now looks right is the person's call, so ask.
- **Not a test oracle.** Pixel comparison across machines, drivers and window sizes is not
  something this skill checks; assert on the timeline.
- **A black frame in a 3D scene**: check `cam` in that frame's sample before suspecting the
  renderer; null means no current `Camera3D`.
