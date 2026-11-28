# Music: one player, crossfades, interactive streams, pause

> Part of `godot-audio`. `resources/music_player.gd` is the player; its tests run in
> `scripts/bus_meter.py --selftest`.

## 1. One music player for the game

Music outlives scenes: put one `music_player.gd` node somewhere that survives a scene change (an
autoload, or the game's root; `godot-scene-flow` owns the run's autoloads) and ask it for tracks.

```gdscript
const MusicPlayer = preload("res://audio/music_player.gd")
var music := MusicPlayer.new()

func _ready() -> void:
	add_child(music)
	music.play(preload("res://music/depot.ogg"))           # cuts in

func _on_route_started() -> void:
	music.play(preload("res://music/rooftops.ogg"), 2.0)   # crossfades over 2 s
```

It owns two `AudioStreamPlayer` nodes on the Music bus and alternates between them.

## 2. The crossfade

An equal-power crossfade keeps the loudness steady: at progress x from 0 to 1 the incoming
track's gain is sin(x pi/2) and the outgoing one's cos(x pi/2), so the squares sum to 1. A linear
fade (x and 1 - x) dips by 3 dB in the middle. Headless under `--fixed-fps 60`, a 1 s fade
gives both tracks 0.707 after 30 frames, and after 66 frames the old track has stopped with the
new one at full gain.

- The fade runs in `_process` on the frame delta, so it follows `Engine.time_scale`.
- `play()` with the stream already playing does nothing: no restart when a scene asks again.
- `stop(fade)` fades out; `faded(stream)` is emitted once when a fade completes, with the new
  track, or with null at the end of a fade-out.

## 3. Music under the pause menu

A player pauses with the tree by default: headless, with the tree paused, a pausable player's
`stream_paused` turns true and its position stops, while a player whose process mode is
Always keeps advancing. `music_player.gd` sets its own `process_mode` to Always, so music plays on
under the menu; the sound bank's voices pause with the game. Muffle the music in the menu with a
low-pass effect on the Music bus (`AudioServer.set_bus_effect_enabled`) rather than a second
track.

## 4. AudioStreamInteractive

One stream holding several clips (calm, chase, gate) and a table of how to move between them:

```gdscript
var score := AudioStreamInteractive.new()
score.clip_count = 2
score.set_clip_name(0, &"calm")
score.set_clip_stream(0, preload("res://music/rooftops_calm.ogg"))
score.set_clip_name(1, &"chase")
score.set_clip_stream(1, preload("res://music/rooftops_chase.ogg"))
score.add_transition(0, 1, AudioStreamInteractive.TRANSITION_FROM_TIME_NEXT_BAR,
	AudioStreamInteractive.TRANSITION_TO_TIME_SAME_POSITION, AudioStreamInteractive.FADE_CROSS, 1.0)
music.play(score)
# when a sentry spots the courier:
music.switch_clip(&"chase")
```

- `from_time`: `TRANSITION_FROM_TIME_IMMEDIATE`, `TRANSITION_FROM_TIME_NEXT_BEAT`,
  `TRANSITION_FROM_TIME_NEXT_BAR`, `TRANSITION_FROM_TIME_END`. Beat and bar come from each clip's
  `bpm`, `beat_count` and `bar_beats` import settings (`reference/import.md`).
- `to_time`: `TRANSITION_TO_TIME_SAME_POSITION` keeps the bar position (stems of one piece),
  `TRANSITION_TO_TIME_START` restarts the next clip.
- `fade_mode` and `fade_beats` shape the change; `AudioStreamInteractive.CLIP_ANY` as `from_clip`
  makes one rule for every clip.
- Headless, an interactive stream playing on the Dummy driver reports clip 0
  (`AudioStreamPlaybackInteractive.get_current_clip_index`), and clip 1 after a switch
  (`AudioStreamPlaybackInteractive.switch_to_clip`, or `switch_to_clip_by_name`) through an
  immediate cross-fade transition. `music_player.gd`'s `switch_clip` returns false, with a warning,
  for a clip name the stream does not have. Whether a next-bar transition lands on the bar is
  heard, not measured.

`AudioStreamPlaylist` (tracks in sequence) and `AudioStreamSynchronized` (stems played in step,
each with its own volume) are the other two music streams in the class reference; the shipped
player and its tests use neither.

## 5. Ducking under dialogue

Put voice on its own bus and give Music a compressor whose `sidechain` is that bus
(`reference/buses.md` §4): the duck follows the voice with no code. `bus_meter.py --duck
Music:Voice` measures it.

## 6. Failure modes

| Symptom | Cause |
|---|---|
| The track plays once and stops | `loop=false` in its `.import` |
| The music restarts when the same scene loads again | `play()` called on a fresh player each time, or with a different instance of the stream; load the stream once and call the one music player |
| A dip or bump in the middle of a crossfade | a linear fade, or two fades overlapping |
| The music stops in the pause menu | the player pauses with the tree |
| The chase music never comes in | `switch_clip` called on a stream that is not an `AudioStreamInteractive`, or a clip name that is not in it (it returns false) |
