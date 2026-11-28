# The lane runner

`resources/lane_runner_3d.gd` is a `CharacterBody3D` that runs forward on its own; the player
only shifts lanes and jumps. The forward speed never comes from input, so the level, not the
stick, sets the pace.

## The model

| Part | Rule | Default |
|---|---|---|
| run | `forward * run_speed`, every tick, on the floor and in the air | -Z, 9 m/s |
| lanes | `lane_count` centre lines `lane_width` apart, centred where the body starts; lane 0 is leftmost | 3 lanes, 2 m |
| change | `shift_lane(-1 or 1)`; across at up to `lane_width / lane_change_time`, clamped so it stops on the line | 0.18 s |
| edges | a shift past the outer lanes returns false and emits `lane_refused`; the lane does not change | |
| jump | apex height and times, the same rule as the main motor, with a buffer | 1.4 m, 0.38 s |
| input | a new press of `action_left` / `action_right` shifts once; holding does not repeat | `ui_left`, `ui_right`, `ui_accept` |

The lateral speed is clamped to `offset / delta`, so the last tick of a change lands exactly on
the centre line instead of overshooting and correcting: with the defaults, one lane over (2 m)
takes 11 ticks against a limit of `ceil(0.18 * 60) + 2` = 13, then the body holds the line to
0.001 m, the run speed a constant 9.00 m/s throughout.

## What the probe checks

```bash
python3 scripts/motor_probe_3d.py --kind lane
python3 scripts/motor_probe_3d.py --kind lane --set lane_count=5 --set lane_width=1.6
```

| Check | Holds when |
|---|---|
| lane-change | one lane over within `lane_change_time` plus 2 ticks, on the centre line after, run speed never below `run_speed` |
| lane-edge | from the middle: right, right (refused), left, left, left (refused) ends in lane 0 with two `lane_refused` |
| lane-jump | the jump rises above 1 m, lands, and the lane line is unchanged |
| lane-input | the actions shift the lane and jump, through `Input` |

A runner that lets the lane index past the edges fails `lane-edge` (a selftest case).

## Design decisions the script leaves to the game

- **A lane change into an obstacle.** The body is blocked by the collider and stays between
  lines; the index has already changed. Decide whether that is a crash (the obstacle's
  `Area3D` ends the run), a bounce back (`shift_lane` the other way on contact), or a refusal
  (test the target lane with a shape cast before calling `shift_lane`).
- **Speed-up over a run.** Raise `run_speed` from the game's state, never from the runner's
  own clock, so a journey replays at the same speed.
- **Curved tracks.** `forward` is a constant here; a track that turns supplies a new `forward`
  each tick from its path (and the lanes follow the path's sideways axis).
- **The level moves, the courier does not.** An endless runner that keeps the courier at the
  origin and scrolls the track has no floating-point drift on long runs; it is also two
  writers of the relative motion, so pick one model and keep it.
