# Buses, effects and the mix

> Part of `godot-audio`. The layout to start from is `templates/default_bus_layout.tres`; the gate
> that measures any layout is `scripts/bus_meter.py`.

## 1. The layout is a resource

Every player sends its sound to a bus by name (`AudioStreamPlayer.bus`, default "Master"); buses
send on to other buses and finally to Master. The engine loads the layout named by
`audio/buses/default_bus_layout` in `project.godot` (default `res://default_bus_layout.tres`) at
start-up; `AudioServer.set_bus_layout` swaps one in at run time, `AudioServer.generate_bus_layout`
captures the current one for `ResourceSaver`.

```
[resource]
bus/0/effect/0/effect = SubResource("master_limiter")
bus/0/effect/0/enabled = true
bus/1/name = &"Music"
bus/1/volume_db = -6.0
bus/1/send = &"Master"
bus/1/effect/0/effect = SubResource("music_duck")
```

The courier layout: Master (a hard limiter at -1 dBFS) < Music (-6 dB, ducked by Voice), SFX, UI,
Voice. Bus names are the contract between the layout and every scene that names a bus.

## 2. Volumes and the dB maths

| Call | Note |
|---|---|
| `AudioServer.set_bus_volume_db` · `AudioServer.get_bus_volume_db` | the fader, in dB |
| `AudioServer.set_bus_volume_linear` | a 0-1 settings slider without the maths |
| `AudioServer.set_bus_mute` · `AudioServer.set_bus_solo` · `AudioServer.set_bus_bypass_effects` | mute, solo, effects off |
| `AudioServer.get_bus_index` | -1 for a name that is not a bus |

`linear_to_db(0.5)` is -6.02 dB and `db_to_linear(-6)` is 0.501. On the bus meters, headless,
a -6 dBFS tone reads -6.00 on a bus at 0 dB and -12.00 on Music at -6 dB; two equal
players in phase read 6 dB over one; a muted bus reads -200 dB (the meter's floor). A settings
slider should drive the linear value (or `linear_to_db(slider)`): a slider in dB spends most of
its travel where nothing is audible.

## 3. Routing traps (each one shows headless)

- **An unknown bus name on a player plays on Master.** A player given `bus = &"Missing"` reads
  its `bus` back as "Master" and is heard there; the SFX slider no longer touches it.
  `bus_meter.py` scans every `.tscn`, `.tres` and `.gd` for bus names assigned as literals
  (`bus = &"SFX"`, `p.bus = "SFX"`, `var bus: StringName = &"SFX"`) and fails on names the layout
  lacks (`UNKNOWN_BUS`); a name built at run time is not seen.
- **A send to a missing bus plays on Master** too: a bus sending to "NoSuchBus" reaches Master at
  full level (`SEND_MISSING`).
- **A muted bus or a soloed sibling** silences everything routed through it: with one bus
  soloed, a tone on any other bus never reaches Master. **A bus at -80 dB**, the fader's floor,
  is not silent on the meter (a -12 dBFS tone reads -92 dBFS on Master) but is off to a listener.
  `bus_meter.py` fails all three as `SILENT` (never reaching Master, or reaching it 60 dB or more
  down), with the reason.

## 4. Effects

| Effect | Use |
|---|---|
| `AudioEffectHardLimiter` on Master (`ceiling_db`) | nothing that reaches the output clips: four hot tones summed on Master are held at -1.00 dBFS with `ceiling_db = -1` |
| `AudioEffectCompressor` with `sidechain` | ducking: Music's compressor listens to the Voice bus |
| `AudioEffectLowPassFilter`, `AudioEffectReverb`, `AudioEffectEQ` | muffling under water or behind a gate, rooms |
| `AudioEffectCapture` | read the bus's samples in code (it sits in the effect chain, so it sees the signal before the bus fader: on a -6 dB bus it reads full scale while the meter reads -6.02) |
| `AudioEffectSpectrumAnalyzer` | levels per frequency band for a visualiser |

**Ducking**: with the template's compressor on Music (threshold -24 dB, ratio 6,
sidechain "Voice") and a -6 dBFS tone on each bus, Music drops by about 30 dB while Voice plays,
and the bus order (Voice before or after Music) makes no difference. Tune the threshold, ratio and
release by ear; `bus_meter.py --duck Music:Voice` only proves the duck happens.

## 5. What headless can and cannot tell

Headless runs use the Dummy audio driver (`AudioServer.get_driver_name` says "Dummy"). It still
mixes, in real time on its own thread, so bus meters, `AudioStreamPlayer.get_playback_position`,
captures and interactive-stream clip changes all move. That is enough to measure routing, gains,
mute, clipping, the limiter, ducking, pausing and 2D distance attenuation. Not measurable
headless: the device's output, output latency, the OS mixer, and what a person hears.

```bash
python3 scripts/bus_meter.py --project game --duck Music:Voice --tone-db -6
```

```
BUS 1 Music send=Master volume=-6.00 mute=false solo=false bypass=false effects=AudioEffectCompressor
ROUTE Music > Master gain -6.00 dB (tone -6.0 dBFS: Music -12.00, Master -12.00)
ROUTE SFX > Master gain -0.00 dB (tone -6.0 dBFS: SFX -6.00, Master -6.00)
MIX master=-1.00 dBFS with 4 buses at -6.0 dBFS
DUCK Music under Voice 30.91 dB (alone -12.31, with Voice -43.22)
bus_meter: PASS 5 buses, 1 bus references scanned
```

The meter reads wall-clock windows (about half a second per bus, plus a pause for a
compressor to release before `--duck`); `--fixed-fps` frames run far faster than the mixer.

## 6. Silent, late or clipping

| Symptom | Causes, most likely first | Check |
|---|---|---|
| Silent | the bus or a bus it sends through is muted, at -80 dB, or another is soloed; the player's bus name is misspelt (it plays on Master, outside its slider); `stream` is null; a 2D or 3D player past its `max_distance` (a 2D player 2500 px from the camera, default 2000, reads -200 dB; at 500 px it is panned, about 8 dB down on the far side); the tree is paused and the player pauses with it | `bus_meter.py`; the player's `playing` and `get_playback_position` |
| Starts late, or stutters | `play()` called every frame (each call starts the sound again from 0); a stream loaded at the moment of playing instead of preloaded; the output latency, `audio/driver/output_latency` | is `play()` guarded; is the stream preloaded |
| Clipping, crackle | many players summed on Master with no limiter (two equal sounds in phase are +6 dB); a bus above 0 dB; one sound started many times in a frame (ten parcels at once) | `bus_meter.py` `MIX` and `CLIPS`; `sound_bank.gd`'s per-frame cap |
| Cut off | `AudioStreamPlayer.max_polyphony` at 1 (the default): a second `play()` stops the first; a pooled voice stolen | raise the polyphony, or the pool's voices |
| Music stops in the pause menu | the music player pauses with the tree | `process_mode` Always (`music_player.gd`) |
