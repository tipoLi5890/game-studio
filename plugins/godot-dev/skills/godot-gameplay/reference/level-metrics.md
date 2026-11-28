# Level metrics: numbers before levels

Decide the numbers a player sees, derive the rest, and only then build a level. A level built
first fixes the jump by accident, and every later change to the jump breaks a level.

## 1. Three numbers decide the jump

| Decide | Courier example (2D, 32 px tiles) |
|---|---|
| apex height `h` | 96 px (3 tiles) |
| time to apex `t` | 0.4 s |
| run speed `s` | 300 px/s |

| Derived | Formula | Courier |
|---|---|---|
| rise gravity | `g = 2h / t²` | 1200 px/s² |
| take-off speed | `v0 = 2h / t` (up is −y in 2D, +y in 3D) | 480 px/s |
| fall gravity, if the fall is faster | `g_fall = 2h / t_fall²` | 0.3 s down: 2133 px/s² |
| air time on level ground | `t + sqrt(2h / g_fall)` | 0.8 s = 48 ticks at 60 |
| reach on level ground | `s × air time` | 240 px (7.5 tiles) |

The motor carries its own gravity derived from these numbers. The project's
`physics/2d/default_gravity` (980 px/s²) and `physics/3d/default_gravity` (9.8 m/s²) reach a
character body only through `get_gravity()` (a rigid body gets them from the solver); a motor that
derives 1200 px/s² and also adds `get_gravity()` falls at 2180. The same formulas hold in metres for 3D. The motor that implements them, with jump
cut, coyote time and buffer: `godot-2d-controller` → `reference/platformer.md`.

## 2. Reach to a higher or lower landing

A landing `d` above the take-off (negative below), for `d < h`:

```
air time = t + sqrt(2 (h - d) / g_fall)
reach    = s × air time
```

Courier, `g_fall = g`:

| Landing | Air time | Centre travel | Tiles |
|---|---|---|---|
| 2 tiles up (64 px) | 0.631 s | 189 px | 5.9 |
| 1 tile up | 0.727 s | 218 px | 6.8 |
| level | 0.800 s | 240 px | 7.5 |
| 1 tile down | 0.862 s | 259 px | 8.1 |
| 2 tiles down | 0.916 s | 275 px | 8.6 |

Centre travel is not the gap. A box-shaped `CharacterBody2D` 20 px wide, walking off a ledge at
300 px/s, still reports `is_on_floor()` with its centre 10 px past the edge and leaves the floor on
the next tick; one falling beside a platform lands with only 5 px of its width over it. So the
widest gap, edge to edge, is about **centre travel + body width**, plus `s × coyote time` when the
motor has one. Keep the main path to **centre travel − body width** (a jump taken a body width
early still makes it); anything between the two is a deliberate challenge.

## 3. The fixed step moves the apex

Physics advances in ticks of `dt = 1 / physics_ticks_per_second`, so the jump the game performs
is not the one the formulas describe, and the direction of the error depends on the order of the
motor's tick. Headless, `h` 96 px, `t` 0.4 s, 300 px/s:

| Tick order | Apex at 30 / 60 / 120 ticks | Air ticks (formula 24 / 48 / 96) | Reach (formula 240) |
|---|---|---|---|
| gravity only while off the floor, before the jump sets `velocity.y`; then `move_and_slide()` | 104.0 / 100.0 / 98.1 px: `h + v0·dt/2` | 26 / 50 / 98 | 260 / 250 / 245 px |
| the jump sets `velocity.y`, then gravity every tick, then `move_and_slide()` | 88.0 / 92.0 / 94.1 px: `h − v0·dt/2` | 24 / 48 / 96 | 240 px |

Air ticks count from the take-off tick to the landing tick, both included. The first order skips
gravity on the take-off tick (the body is still on the floor), so its first step is a full `v0·dt`; the second takes `g·dt` off before the first move. Neither is wrong. A jump
cut, a separate fall gravity or a capped fall speed moves the numbers further. Fill the recipe's
"In the game" column from a measurement, never from the formulas.

## 4. Measure the jump the game performs

Run a journey that jumps once from level ground (`godot-play-harness` → `reference/journeys.md`),
sampling every physics tick with the courier's grounded flag in `custom`. `pos` in a 2D run is
`[x, y, 0]` with y down (`godot-play-harness` → `reference/timeline-format.md`):

```python
import json, sys

rows = [json.loads(line) for line in open(sys.argv[1])]
rows = [r for r in rows if 'n' in r]
lift = next(i for i, r in enumerate(rows) if not r['custom']['grounded'])
land = next(i for i in range(lift, len(rows)) if rows[i]['custom']['grounded'])
start = rows[lift - 1]['pos']
apex = start[1] - min(r['pos'][1] for r in rows[lift:land + 1])      # 2D: y down
print(f'apex {apex:.1f}  air ticks {land - lift + 1}  reach {rows[land]["pos"][0] - start[0]:.1f}')
```

For 3D, the apex is `max(pos[1]) − start[1]`. Run it once per tick rate the game ships with:
a project that changes `physics/common/physics_ticks_per_second` changes every number above.

## 5. Clearances from the body

| Opening | At least | Courier (20 × 40 px) |
|---|---|---|
| a door or a tunnel walked through | body height + a margin you choose (the motor's `floor_snap_length` and `safe_margin`, 0.08 px, are not margins) | 48 px: 1.5 tiles |
| a ceiling over a full jump | body height + the apex the game performs (section 3) | 40 + 100 px: 4.4 tiles |
| a landing platform | body width + the distance to stop from run speed | the motor's deceleration decides it |
| a corridor seen from above | body width + room to turn; two bodies passing need twice that | |
| a slope walked up | under `floor_max_angle` (45 degrees by default, in `CharacterBody2D` and `CharacterBody3D`): steeper is a wall | |

Kerbs, stairs and step height in 3D are the motor's: `godot-3d-controller`. Tile-sized numbers go
in the recipe's reach table in tiles, so a level designer reads them in the unit of the level.
