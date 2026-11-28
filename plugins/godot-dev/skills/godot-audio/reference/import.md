# Import settings for WAV, Ogg Vorbis and MP3

> Part of `godot-audio`. What each importer's `.import` file holds, what loops a sound, and how
> to check it headless.

## 1. What `--import` writes

Each audio file gets a `<file>.import` beside it. The `[params]` the engine writes for files
imported with defaults:

| File | `importer`, `type` | `[params]` |
|---|---|---|
| `.wav` | `wav`, `AudioStreamWAV` | `force/8_bit=false`, `force/mono=false`, `force/max_rate=false`, `force/max_rate_hz=44100`, `edit/trim=false`, `edit/normalize=false`, `edit/loop_mode=0`, `edit/loop_begin=0`, `edit/loop_end=-1`, `compress/mode=2` |
| `.ogg` | `oggvorbisstr`, `AudioStreamOggVorbis` | `loop=false`, `loop_offset=0`, `bpm=0`, `beat_count=0`, `bar_beats=4` |
| `.mp3` | `mp3`, `AudioStreamMP3` | the same five keys as Ogg |

A partial `.import` written by hand (`[remap]` with `importer` and `type`, and only the `[params]`
you care about) is read by the next `--import`, which keeps your values and fills in the rest:

```
[remap]

importer="wav"
type="AudioStreamWAV"

[params]

edit/loop_mode=2
edit/loop_begin=0
edit/loop_end=-1
```

Commit the `.import` files with the audio; never commit `.godot/`.

## 2. Loops live in the import

| Format | Loop it | Result |
|---|---|---|
| WAV | `edit/loop_mode` (`edit/loop_begin`, `edit/loop_end` in samples, -1 the end) | `edit/loop_mode=2` gives `AudioStreamWAV.loop_mode` forward (1) with `loop_end` at the last sample; the default `0` takes the loop from the WAV file itself, and a file without one does not loop |
| Ogg, MP3 | `loop=true`; `loop_offset` is where, in seconds, the repeat starts | `loop=false` by default (`AudioStreamOggVorbis.loop` false on load) |

A looping stream never ends, so `AudioStreamPlayer.finished` never fires for it; a one-shot
fires it once. Music that should loop and does not is nearly always `loop=false` in its
`.import`.

`bpm`, `beat_count` and `bar_beats` tell an `AudioStreamInteractive` where the beats and bars are,
for transitions that wait for the next beat or bar (`reference/music.md`).

## 3. Compression

The WAV default `compress/mode=2` stores the imported sound compressed: the loaded
`AudioStreamWAV.format` is `FORMAT_QOA` (3), not the file's 16-bit PCM. Ogg and MP3 keep their
own compression. A common split, as guidance: WAV for
short sound effects, Ogg Vorbis for music and long ambience; `force/mono` for effects that a 2D
or 3D player positions anyway. Decode cost and memory per format are outside this skill's checks.

## 4. Loading

- `preload("res://sfx/parcel.wav")` loads when the script loads; `load()` at the moment of
  playing loads then, on the game's thread. Preload what plays in the moment-to-moment game.
- Streams are resources: many players can share one.
- `AudioStreamWAV.load_from_file` and `AudioStreamOggVorbis.load_from_file` read a file that was
  never imported (user content, mods).

## 5. Checking it headless

After `godot --headless -l en --path game --import`:

```gdscript
var music := load("res://music/rooftops.ogg") as AudioStreamOggVorbis
assert(music.loop, "rooftops.ogg: set loop=true in its .import")
var parcel := load("res://sfx/parcel.wav") as AudioStreamWAV
print(parcel.loop_mode, " ", parcel.format, " ", parcel.get_length())
```

and read the `.import` text for the keys you set. Whether a loop's seam clicks is heard, not
measured: listen in a windowed run.
