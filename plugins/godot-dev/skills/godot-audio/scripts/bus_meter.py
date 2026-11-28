#!/usr/bin/env python3
"""bus_meter.py — measure a Godot project's bus graph headless: which buses reach Master and at
what gain, whether the full mix clips, whether ducking ducks, and which bus names the scenes and
scripts use that the layout does not have.

  bus_meter.py --project game                         # the layout audio/buses/default_bus_layout names
  bus_meter.py --project game --duck Music:Voice --tone-db -12
  bus_meter.py --project game --layout res://audio/menu_bus_layout.tres --allow-silent Muted

Headless runs use the Dummy audio driver. Nothing is heard, but the driver still mixes in real
time, so AudioServer's bus peak meters read the real mix. The probe (a SceneTree script written to
a temp folder, run with `-s <absolute path>` against the project) plays a 441 Hz square tone at
--tone-db dBFS:

  BUS <i> <name> send=<bus> volume=<dB> mute=.. solo=.. bypass=.. effects=<Class,...>
  ROUTE <bus> > ... > Master gain <dB>        the tone alone on that bus, read on Master
  MIX master=<dBFS> with every bus playing    the tone on every bus at once
  DUCK <bus> under <bus> <dB>                 (--duck A:B) A's level alone minus A's level with B
  FAIL SILENT <bus> ... (<reasons>)           the tone on that bus never reached Master, or reached
                                              it 60 dB or more down; reasons: a muted bus, a bus
                                              at -80 dB, another bus soloed
  FAIL SEND_MISSING <bus> sends to <name>     the send names no bus (observed: it plays on Master)
  FAIL CLIPS master=<dBFS>                    the full mix is over 0 dBFS on Master
  FAIL NO_DUCK <bus> under <bus> <dB>         less than --duck-min dB of ducking
  FAIL UNKNOWN_BUS <file>:<line> <name>       a bus name assigned as a literal in a .tscn, .tres
                                              or .gd (`bus = &"SFX"`, `p.bus = "SFX"`,
                                              `var bus: StringName = &"SFX"`) that the layout
                                              lacks (observed: such a player reports and plays
                                              on Master); names built at run time are not seen

Peaks are read every frame for a window of wall-clock time per measurement, so the run takes
about half a second per bus. Levels are what the bus meters report after each bus's effects and
volume; they say nothing about the speakers, the OS mixer, latency or what a person hears.

Exit codes: 0 every check held · 2 a check failed, or the probe printed an engine or script
error · 3 nothing verified: no Godot binary, a timeout, no sentinel · 1 usage, or a failed
selftest. `bus_meter.py selftest` (or --selftest) needs GODOT_BIN or --godot: it measures the
skill's templates/default_bus_layout.tres (every bus reaches Master, Music at -6 dB, the
limiter holds the full mix under -1 dBFS, Voice ducks Music, SFX does not duck under Voice), a
broken layout (a muted bus, a send to a missing bus, a +12 dB bus with no limiter, misspelt buses
in a scene and a script: exit 2), a soloed bus and a bus at -80 dB, and the skill's
resources/sound_bank.gd and resources/music_player.gd (the per-frame cap, voice stealing, the
equal-power crossfade, the faded signal, fading out, clip switches in an AudioStreamInteractive,
music running under a paused tree).
"""
import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile

PROBE_GD = r'''extends SceneTree
var args: Dictionary = {}
var fails := 0
var square: AudioStreamWAV
var players: Array[AudioStreamPlayer] = []

func _initialize() -> void:
	var user := OS.get_cmdline_user_args()
	for i in range(0, user.size() - 1, 2):
		args[user[i].trim_prefix("--")] = user[i + 1]
	_run.call_deferred()

func _square(db: float) -> AudioStreamWAV:
	var w := AudioStreamWAV.new()
	w.format = AudioStreamWAV.FORMAT_16_BITS
	w.mix_rate = 44100
	var amp := int(round(db_to_linear(db) * 32767.0))
	var d := PackedByteArray()
	d.resize(200)
	for i in 100:
		d.encode_s16(i * 2, amp if i < 50 else -amp)
	w.data = d
	w.loop_mode = AudioStreamWAV.LOOP_FORWARD
	w.loop_end = 100
	return w

func _wait_ms(ms: int) -> void:
	var end := Time.get_ticks_msec() + ms
	while Time.get_ticks_msec() < end:
		await process_frame

func _measure(buses: Array[int], window_ms: int) -> Dictionary:
	# start a player per bus, let the mix settle, then keep the highest reading of every bus
	for b in buses:
		var p := AudioStreamPlayer.new()
		p.stream = square
		p.bus = AudioServer.get_bus_name(b)
		root.add_child(p)
		players.append(p)
		p.play()
	await _wait_ms(120)
	var peak: Dictionary = {}
	for i in AudioServer.bus_count:
		peak[i] = -200.0
	var end := Time.get_ticks_msec() + window_ms
	while Time.get_ticks_msec() < end:
		for i in AudioServer.bus_count:
			peak[i] = maxf(peak[i], maxf(AudioServer.get_bus_peak_volume_left_db(i, 0), AudioServer.get_bus_peak_volume_right_db(i, 0)))
		await process_frame
	for p in players:
		p.stop()
		p.stream = null
	await _wait_ms(80)
	for p in players:
		p.queue_free()
	players.clear()
	await _wait_ms(60)
	return peak

func _route(b: int) -> String:
	var names: PackedStringArray = [AudioServer.get_bus_name(b)]
	var cur := b
	var guard := 0
	while cur != 0 and guard < 64:
		var send := AudioServer.get_bus_send(cur)
		var to := AudioServer.get_bus_index(send)
		cur = to if to > -1 else 0
		names.append(AudioServer.get_bus_name(cur))
		guard += 1
	return " > ".join(names)

func _run() -> void:
	var layout_path: String = args.get("layout", "")
	if layout_path == "":
		layout_path = String(ProjectSettings.get_setting("audio/buses/default_bus_layout", "res://default_bus_layout.tres"))
	if ResourceLoader.exists(layout_path):
		var layout := load(layout_path) as AudioBusLayout
		if layout == null:
			fails += 1
			print("FAIL LAYOUT %s is not an AudioBusLayout" % layout_path)
		else:
			AudioServer.set_bus_layout(layout)
		print("LAYOUT %s" % layout_path)
	else:
		print("LAYOUT none: %s does not exist, Master only" % layout_path)
	var tone := float(args.get("tone-db", "-12"))
	var allow := String(args.get("allow-silent", "")).split(",", false)
	square = _square(tone)
	print("DRIVER %s mix_rate=%d" % [AudioServer.get_driver_name(), AudioServer.get_mix_rate()])
	for i in AudioServer.bus_count:
		var fx: PackedStringArray = []
		for e in AudioServer.get_bus_effect_count(i):
			fx.append(AudioServer.get_bus_effect(i, e).get_class() + ("" if AudioServer.is_bus_effect_enabled(i, e) else "(off)"))
		var send := String(AudioServer.get_bus_send(i)) if i > 0 else "-"
		print("BUS %d %s send=%s volume=%.2f mute=%s solo=%s bypass=%s effects=%s" % [i, AudioServer.get_bus_name(i), send,
			AudioServer.get_bus_volume_db(i), AudioServer.is_bus_mute(i), AudioServer.is_bus_solo(i),
			AudioServer.is_bus_bypassing_effects(i), ",".join(fx) if fx.size() else "-"])
		if i > 0 and send != "" and AudioServer.get_bus_index(AudioServer.get_bus_send(i)) == -1:
			fails += 1
			print("FAIL SEND_MISSING %s sends to %s, which is not a bus (it plays on Master)" % [AudioServer.get_bus_name(i), send])
	for i in AudioServer.bus_count:
		var peak: Dictionary = await _measure([i], 250)
		var name := AudioServer.get_bus_name(i)
		# a bus 60 dB or more down is off in practice: -80 dB, the fader's floor, still reads on the meter
		if peak[0] < -100.0 or peak[0] - tone <= -60.0:
			if name in allow:
				print("ROUTE %s silent (allowed)" % _route(i))
			else:
				fails += 1
				var why: PackedStringArray = []
				var cur := i
				while true:
					if AudioServer.is_bus_mute(cur):
						why.append("%s is muted" % AudioServer.get_bus_name(cur))
					if AudioServer.get_bus_volume_db(cur) <= -79.0:
						why.append("%s is at %.0f dB" % [AudioServer.get_bus_name(cur), AudioServer.get_bus_volume_db(cur)])
					if cur == 0:
						break
					var to := AudioServer.get_bus_index(AudioServer.get_bus_send(cur))
					cur = to if to > -1 else 0
				for j in AudioServer.bus_count:
					if AudioServer.is_bus_solo(j) and j != i:
						why.append("%s is soloed" % AudioServer.get_bus_name(j))
				var heard := "never reached Master" if peak[0] < -100.0 else "reached Master at %.2f dB" % (peak[0] - tone)
				print("FAIL SILENT %s: the tone on %s %s (%s)" % [_route(i), name, heard, ", ".join(why) if why.size() else "an effect silences it"])
		else:
			print("ROUTE %s gain %.2f dB (tone %.1f dBFS: %s %.2f, Master %.2f)" % [_route(i), peak[0] - tone, tone, name, peak[i], peak[0]])
	var all: Array[int] = []
	for i in range(1, AudioServer.bus_count):
		all.append(i)
	if all.is_empty():
		all.append(0)
	var mix: Dictionary = await _measure(all, 300)
	print("MIX master=%.2f dBFS with %d buses at %.1f dBFS" % [mix[0], all.size(), tone])
	if mix[0] > 0.01:
		fails += 1
		print("FAIL CLIPS master=%.2f dBFS with every bus playing (add a limiter on Master or lower the buses)" % mix[0])
	if args.has("duck"):
		var pair := String(args["duck"]).split(":")
		var a := AudioServer.get_bus_index(pair[0])
		var b := AudioServer.get_bus_index(pair[1]) if pair.size() > 1 else -1
		if a == -1 or b == -1:
			fails += 1
			print("FAIL DUCK %s: both buses must exist" % args["duck"])
		else:
			await _wait_ms(1500)        # let a compressor that the full mix triggered release first
			var alone: Dictionary = await _measure([a], 300)
			var under: Dictionary = await _measure([a, b], 500)
			var drop: float = alone[a] - under[a]
			print("DUCK %s under %s %.2f dB (alone %.2f, with %s %.2f)" % [pair[0], pair[1], drop, alone[a], pair[1], under[a]])
			if drop < float(args.get("duck-min", "3")):
				fails += 1
				print("FAIL NO_DUCK %s under %s %.2f dB, under %s dB" % [pair[0], pair[1], drop, args.get("duck-min", "3")])
	square = null
	print("BUS_METER_DONE buses=%d fails=%d" % [AudioServer.bus_count, fails])
	quit(0 if fails == 0 else 2)
'''

MARKER = re.compile(r"^\s*(SCRIPT ERROR:|SHADER ERROR:|ERROR:|WARNING:)|handle_crash:|Program crashed with signal")
ANSI = re.compile(r"\x1b\[[0-9;]*m")
# `bus = "X"`, `bus = &"X"`, `p.bus = "X"`, `var bus: StringName = &"X"`, `bus := &"X"`; a name built
# at run time or passed to a function is not seen
BUS_LINE = re.compile(r'''\bbus\s*(?::\s*\w*\s*)?=\s*&?"([^"]*)"''')
SKIP_DIRS = {".godot", ".git", ".import", "addons"}


class Parser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        print(f"bus_meter: error: {message}", file=sys.stderr)
        sys.exit(1)


def resolve_godot(arg):
    g = arg or os.environ.get("GODOT_BIN")
    if not g:
        return None
    if g.endswith(".app") and os.path.isdir(g):
        g = os.path.join(g, "Contents", "MacOS", "Godot")
    return g


def run_godot(godot, proj, args, timeout):
    try:
        r = subprocess.run([godot, "--headless", "-l", "en", "--path", proj] + args,
                           capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return None, "timeout"
    except OSError as e:
        return None, str(e)
    return r.returncode, ANSI.sub("", r.stdout + "\n" + r.stderr)


def scan_bus_names(project, layout_rel):
    """(file, line, name) for every `bus = "..."` in the project's scenes, resources and scripts."""
    out = []
    for dirpath, dirnames, files in os.walk(project):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS and not d.startswith(".")]
        for f in files:
            if not f.endswith((".tscn", ".tres", ".gd")):
                continue
            path = os.path.join(dirpath, f)
            rel = os.path.relpath(path, project).replace(os.sep, "/")
            if rel == layout_rel:
                continue
            try:
                lines = open(path, encoding="utf-8", errors="replace").read().splitlines()
            except OSError:
                continue
            for i, line in enumerate(lines, 1):
                s = line.strip()
                if s.startswith(("#", ";")):
                    continue
                for m in BUS_LINE.finditer(s):
                    out.append((rel, i, m.group(1)))
    return out


def meter(a):
    godot = resolve_godot(a.godot)
    if not godot:
        print("bus_meter: UNVERIFIED no Godot binary: pass --godot PATH or set GODOT_BIN")
        return 3
    if not os.path.isfile(os.path.join(a.project, "project.godot")):
        print(f"bus_meter: UNVERIFIED {a.project} has no project.godot")
        return 3
    if a.duck and not re.fullmatch(r"[^:]+:[^:]+", a.duck):
        print("bus_meter: error: --duck takes BUS:SIDECHAIN, e.g. Music:Voice", file=sys.stderr)
        return 1
    tmp = tempfile.mkdtemp(prefix="bus_meter_")
    try:
        script = os.path.join(tmp, "bus_meter.gd")
        with open(script, "w") as f:
            f.write(PROBE_GD)
        user = ["--tone-db", str(a.tone_db), "--duck-min", str(a.duck_min), "--allow-silent", ",".join(a.allow_silent)]
        if a.layout:
            user += ["--layout", a.layout]
        if a.duck:
            user += ["--duck", a.duck]
        code, text = run_godot(godot, a.project, ["--quit-after", "200000", "-s", script, "--"] + user, a.timeout)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    if code is None:
        print(f"bus_meter: UNVERIFIED Godot did not finish ({text})")
        return 3
    fails, buses, layout = [], [], None
    for line in text.splitlines():
        s = line.strip()
        if s.startswith(("LAYOUT", "DRIVER", "BUS ", "ROUTE", "MIX", "DUCK", "FAIL ")):
            print(s)
        if s.startswith("FAIL "):
            fails.append(s)
        elif MARKER.search(line):
            fails.append(s)
            print(f"FAIL ENGINE {s}")
        m = re.match(r"BUS \d+ (\S+) ", s)
        if m:
            buses.append(m.group(1))
        m = re.match(r"LAYOUT (res://\S+)", s)
        if m:
            layout = m.group(1)
    done = re.search(r"BUS_METER_DONE buses=(\d+) fails=(\d+)", text)
    if not done:
        print(text[-2000:])
        print("bus_meter: UNVERIFIED no BUS_METER_DONE sentinel (the probe did not finish)")
        return 3
    layout_rel = layout[len("res://"):] if layout else None
    used = scan_bus_names(a.project, layout_rel)
    for rel, line, name in used:
        if name not in buses:
            fails.append(name)
            print(f"FAIL UNKNOWN_BUS {rel}:{line} bus \"{name}\" is not in the layout (it plays on Master)")
    summary = f"{len(buses)} buses, {len(used)} bus references scanned"
    if fails:
        print(f"bus_meter: FAIL {len(fails)} problems; {summary}")
        return 2
    print(f"bus_meter: PASS {summary}")
    return 0


# ---------------------------------------------------------------- selftest

BROKEN_LAYOUT = '''[gd_resource type="AudioBusLayout" format=3]

[resource]
bus/1/name = &"SFX"
bus/1/solo = false
bus/1/mute = false
bus/1/bypass_fx = false
bus/1/volume_db = 12.0
bus/1/send = &"Master"
bus/2/name = &"Muted"
bus/2/solo = false
bus/2/mute = true
bus/2/bypass_fx = false
bus/2/volume_db = 0.0
bus/2/send = &"Master"
bus/3/name = &"Orphan"
bus/3/solo = false
bus/3/mute = false
bus/3/bypass_fx = false
bus/3/volume_db = 0.0
bus/3/send = &"NoSuchBus"
'''
SENTRY_SCENE = '''[gd_scene format=3]

[node name="Sentry" type="Node2D"]

[node name="Alert" type="AudioStreamPlayer2D" parent="."]
bus = &"%s"
'''
JINGLE_GD = '''extends Node
@export var bus: StringName = &"Musik"

func _ready() -> void:
	var p := AudioStreamPlayer.new()
	p.bus = "Ui"
	add_child(p)
'''
SOLO_LAYOUT = '''[gd_resource type="AudioBusLayout" format=3]

[resource]
bus/1/name = &"Quiet"
bus/1/solo = false
bus/1/mute = false
bus/1/bypass_fx = false
bus/1/volume_db = -80.0
bus/1/send = &"Master"
bus/2/name = &"Solo"
bus/2/solo = %s
bus/2/mute = false
bus/2/bypass_fx = false
bus/2/volume_db = 0.0
bus/2/send = &"Master"
bus/3/name = &"Other"
bus/3/solo = false
bus/3/mute = false
bus/3/bypass_fx = false
bus/3/volume_db = 0.0
bus/3/send = &"Master"
'''
PROJECT = 'config_version=5\n\n[application]\n\nconfig/name="%s"\n'

TEST_GD = r'''extends SceneTree
const SoundBank = preload("res://audio/sound_bank.gd")
const MusicPlayer = preload("res://audio/music_player.gd")
var fails: PackedStringArray = []
var passes := 0
var bank: Node
var music: Node
var track_a: AudioStreamWAV
var track_b: AudioStreamWAV
var faded_streams: Array = []
var n := 0

func check(ok: bool, what: String) -> void:
	if ok:
		passes += 1
	else:
		fails.append(what)
		print("CHECK FAIL ", what)

func _tone(seconds: float) -> AudioStreamWAV:
	var w := AudioStreamWAV.new()
	w.format = AudioStreamWAV.FORMAT_16_BITS
	w.mix_rate = 44100
	var d := PackedByteArray()
	d.resize(int(44100 * seconds) * 2)
	w.data = d
	w.loop_mode = AudioStreamWAV.LOOP_FORWARD
	w.loop_end = int(44100 * seconds)
	return w

func _on_faded(stream: AudioStream) -> void:
	faded_streams.append(stream)

func _initialize() -> void:
	track_a = _tone(1.0)
	track_b = _tone(1.0)
	bank = SoundBank.new()
	bank.voices = 3
	bank.max_per_frame = 2
	root.add_child.call_deferred(bank)
	music = MusicPlayer.new()
	root.add_child.call_deferred(music)
	process_frame.connect(_tick)

func _tick() -> void:
	n += 1
	if n == 2:
		check(AudioServer.get_bus_index(&"SFX") > 0 and AudioServer.get_bus_index(&"Music") > 0, "the layout is loaded")
		check(is_equal_approx(AudioServer.get_bus_volume_db(AudioServer.get_bus_index(&"Music")), -6.0), "Music at -6 dB")
		check(absf(linear_to_db(0.5) + 6.0206) < 0.001 and absf(db_to_linear(-6.0) - 0.5012) < 0.001, "dB maths")
		bank.register(&"parcel", _tone(0.5), -3.0)
		var first: AudioStreamPlayer = bank.play(&"parcel")
		var second: AudioStreamPlayer = bank.play(&"parcel")
		var third: AudioStreamPlayer = bank.play(&"parcel")
		check(first != null and second != null and first != second, "two parcels in one frame")
		check(third == null, "the third parcel in the same frame is dropped")
		check(first.bus == &"SFX" and is_equal_approx(first.volume_db, -3.0), "bus and volume")
		check(absf(first.pitch_scale - 1.0) <= 0.05 + 1e-6, "pitch jitter within 5 %")
		check(bank.play(&"no_such_sound") == null, "an unknown sound returns null")
		set_meta(&"first", first)
		set_meta(&"second", second)
	elif n == 3:
		var p3: AudioStreamPlayer = bank.play(&"parcel")
		var p4: AudioStreamPlayer = bank.play(&"parcel")
		check(p3 != null and p3 != get_meta(&"first") and p3 != get_meta(&"second"), "the third voice is used next frame")
		check(p4 == get_meta(&"first"), "a fourth sound steals the oldest voice")
		music.play(track_a)
		check(music.current() == track_a and is_equal_approx(music.gains().y, 1.0), "music starts at full gain")
		music.faded.connect(_on_faded)
	elif n == 4:
		music.play(track_b, 1.0)
	elif n == 34:
		var g: Vector2 = music.gains()
		check(absf(g.x - 0.7071) < 0.03 and absf(g.y - 0.7071) < 0.03, "half way through the fade: %s" % g)
		check(absf(g.x * g.x + g.y * g.y - 1.0) < 0.02, "equal power: %f" % (g.x * g.x + g.y * g.y))
	elif n == 70:
		var g: Vector2 = music.gains()
		check(music.current() == track_b and is_equal_approx(g.y, 1.0) and g.x == 0.0, "the fade ends on B: %s" % g)
		var pos: float = music.get_child(0).get_playback_position() + music.get_child(1).get_playback_position()
		music.play(track_b, 1.0)
		check(music.gains().y == 1.0, "playing the same track again does not restart it")
		check(faded_streams.size() == 1 and faded_streams[0] == track_b, "faded fires once, with the new track: %s" % [faded_streams])
		check(not music.switch_clip(&"chase"), "switch_clip on a plain stream is false")
		check(bank.has_sound(&"parcel") and not bank.has_sound(&"nope"), "has_sound")
		var sfx_player: AudioStreamPlayer = bank.play(&"parcel")
		paused = true
		# frames under --fixed-fps run far faster than real time; the mixer runs on its own
		# thread in real time, so block this one and let it mix
		OS.delay_msec(300)
		var after: float = music.get_child(0).get_playback_position() + music.get_child(1).get_playback_position()
		check(after > pos + 0.1, "music runs under a paused tree (%f -> %f)" % [pos, after])
		check(sfx_player.stream_paused, "a sound-bank voice pauses with the tree")
		paused = false
		bank.stop_all()
		var still := 0
		for c in bank.get_children():
			if c is AudioStreamPlayer and c.playing:
				still += 1
		check(still == 0, "stop_all stops every voice (%d still playing)" % still)
		music.stop(0.5)
		check(music.current() == null and music.gains().x > 0.99, "stop(0.5) fades out from full gain: %s" % music.gains())
	elif n == 102:
		check(music.gains() == Vector2.ZERO, "the fade-out ends with both tracks stopped: %s" % music.gains())
		check(faded_streams.size() == 2 and faded_streams[1] == null, "faded fires at the end of the fade-out: %s" % [faded_streams])
		var score := AudioStreamInteractive.new()
		score.clip_count = 2
		score.set_clip_name(0, &"calm")
		score.set_clip_stream(0, _tone(1.0))
		score.set_clip_name(1, &"chase")
		score.set_clip_stream(1, _tone(1.0))
		score.add_transition(0, 1, AudioStreamInteractive.TRANSITION_FROM_TIME_IMMEDIATE,
			AudioStreamInteractive.TRANSITION_TO_TIME_START, AudioStreamInteractive.FADE_CROSS, 1.0)
		music.play(score)
		check(music.current() == score, "an interactive score plays")
	elif n == 104:
		OS.delay_msec(200)
		var pb: AudioStreamPlaybackInteractive = null
		for c in music.get_children():
			if c is AudioStreamPlayer and c.playing and c.stream is AudioStreamInteractive:
				pb = c.get_stream_playback()
		check(pb != null and pb.get_current_clip_index() == 0, "the score starts on its first clip")
		check(music.switch_clip(&"chase"), "switch_clip(chase) is true")
		check(not music.switch_clip(&"no_such_clip"), "an unknown clip is false")
		OS.delay_msec(300)
		check(pb != null and pb.get_current_clip_index() == 1, "the score moves to chase: %d" % (pb.get_current_clip_index() if pb else -1))
		music.stop()
		bank.stop_all()
		OS.delay_msec(100)
		bank.queue_free()
		music.queue_free()
		track_a = null
		track_b = null
	elif n == 106:
		print("AUDIO_TEST_DONE pass=%d fail=%d" % [passes, fails.size()])
		quit(0 if fails.is_empty() else 1)
'''
EXPECTED_ERRORS = ("no sound registered as no_such_sound", "no clip named no_such_clip")


def call(argv):
    try:
        return main(argv)
    except SystemExit as e:
        return e.code


def selftest(godot_arg):
    import contextlib
    import io
    ok = True

    def expect(label, got, want, out=""):
        nonlocal ok
        good = got == want
        ok &= good
        print(f"{'ok  ' if good else 'FAIL'} {label}: exit {got} (want {want})")
        if not good and out:
            print(out)

    def has(label, cond):
        nonlocal ok
        ok &= bool(cond)
        print(f"{'ok  ' if cond else 'FAIL'} {label}")

    def captured(argv):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = call(argv)
        return code, buf.getvalue()

    expect("bad flag", call(["--project", ".", "--no-such-flag"]), 1)
    godot = resolve_godot(godot_arg)
    if not godot:
        print("bus_meter selftest: UNVERIFIED no Godot binary (set GODOT_BIN or pass --godot)")
        return 3
    skill = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
    tmp = tempfile.mkdtemp(prefix="g_audio_")
    try:
        good_p = os.path.join(tmp, "good")
        os.makedirs(os.path.join(good_p, "audio"))
        open(os.path.join(good_p, "project.godot"), "w").write(PROJECT % "bus_meter_selftest")
        shutil.copy(os.path.join(skill, "templates", "default_bus_layout.tres"), os.path.join(good_p, "default_bus_layout.tres"))
        for f in ("sound_bank.gd", "music_player.gd"):
            shutil.copy(os.path.join(skill, "resources", f), os.path.join(good_p, "audio", f))
        open(os.path.join(good_p, "sentry_post.tscn"), "w").write(SENTRY_SCENE % "SFX")
        code, out = captured(["--godot", godot, "--project", good_p, "--duck", "Music:Voice", "--tone-db", "-6"])
        expect("the template layout passes", code, 0, out)
        routes = dict(re.findall(r"^ROUTE (\w+) > Master gain (-?\d+\.\d+) dB", out, re.M))
        has(f"every bus reaches Master: {sorted(routes)}", sorted(routes) == ["Music", "SFX", "UI", "Voice"])
        has(f"Music's route gain is -6 dB: {routes.get('Music')}", abs(float(routes.get("Music", 99)) + 6.0) < 0.1)
        m = re.search(r"^MIX master=(-?\d+\.\d+)", out, re.M)
        has(f"the limiter holds the full mix at or under -1 dBFS: {m and m.group(1)}", m and float(m.group(1)) <= -0.99)
        d = re.search(r"^DUCK Music under Voice (-?\d+\.\d+) dB", out, re.M)
        has(f"Voice ducks Music by at least 3 dB: {d and d.group(1)}", d and float(d.group(1)) >= 3.0)
        has("the scene's and both scripts' bus names are found and known", "3 bus references scanned" in out)
        code, out = captured(["--godot", godot, "--project", good_p, "--duck", "SFX:Voice", "--tone-db", "-6"])
        expect("SFX has no compressor, so --duck SFX:Voice fails", code, 2, out)
        has("... with FAIL NO_DUCK SFX under Voice", "FAIL NO_DUCK SFX under Voice" in out)
        bad_p = os.path.join(tmp, "bad")
        os.makedirs(bad_p)
        open(os.path.join(bad_p, "project.godot"), "w").write(PROJECT % "bus_meter_selftest_bad")
        open(os.path.join(bad_p, "default_bus_layout.tres"), "w").write(BROKEN_LAYOUT)
        open(os.path.join(bad_p, "sentry_post.tscn"), "w").write(SENTRY_SCENE % "Sfx")
        open(os.path.join(bad_p, "jingle.gd"), "w").write(JINGLE_GD)
        code, out = captured(["--godot", godot, "--project", bad_p])
        expect("a broken layout fails", code, 2, out)
        for want in ("FAIL SILENT Muted > Master", "FAIL SEND_MISSING Orphan sends to NoSuchBus", "FAIL CLIPS",
                     'FAIL UNKNOWN_BUS sentry_post.tscn:6 bus "Sfx"', 'FAIL UNKNOWN_BUS jingle.gd:2 bus "Musik"',
                     'FAIL UNKNOWN_BUS jingle.gd:6 bus "Ui"'):
            has(f"... with {want}", want in out)
        has("... and the orphan's tone still reaches Master", re.search(r"^ROUTE Orphan > Master gain -?0\.\d+ dB", out, re.M))
        code, out = captured(["--godot", godot, "--project", bad_p, "--allow-silent", "Muted"])
        has("--allow-silent takes the muted bus out of the failures", "FAIL SILENT" not in out and code == 2)
        solo_p = os.path.join(tmp, "solo")
        os.makedirs(solo_p)
        open(os.path.join(solo_p, "project.godot"), "w").write(PROJECT % "bus_meter_selftest_solo")
        open(os.path.join(solo_p, "default_bus_layout.tres"), "w").write(SOLO_LAYOUT % "true")
        code, out = captured(["--godot", godot, "--project", solo_p])
        expect("a soloed bus silences the others", code, 2, out)
        has("... FAIL SILENT Other, with Solo soloed as the reason",
            re.search(r"^FAIL SILENT Other > Master: .*never reached Master \(Solo is soloed\)", out, re.M))
        has("... and the soloed bus still reaches Master", re.search(r"^ROUTE Solo > Master gain -?0\.\d+ dB", out, re.M))
        open(os.path.join(solo_p, "default_bus_layout.tres"), "w").write(SOLO_LAYOUT % "false")
        code, out = captured(["--godot", godot, "--project", solo_p])
        expect("a bus at -80 dB fails", code, 2, out)
        has("... FAIL SILENT Quiet at -80 dB, and nothing else silent",
            re.search(r"^FAIL SILENT Quiet > Master: .*reached Master at -80\.\d+ dB \(Quiet is at -80 dB\)", out, re.M)
            and out.count("FAIL SILENT") == 1)
        with open(os.path.join(good_p, "run_test.gd"), "w") as f:
            f.write(TEST_GD)
        code, text = run_godot(godot, good_p, ["--fixed-fps", "60", "--quit-after", "100000", "-s", "res://run_test.gd"], 120)
        if code is None:
            print("bus_meter selftest: UNVERIFIED the resource test timed out")
            return 3
        bad_lines = [l.strip() for l in text.splitlines() if MARKER.search(l) and not any(e in l for e in EXPECTED_ERRORS)]
        for line in text.splitlines():
            if line.startswith("CHECK FAIL"):
                print(line)
        for line in bad_lines:
            print(f"FAIL marker: {line}")
        done = re.search(r"AUDIO_TEST_DONE pass=(\d+) fail=(\d+)", text)
        if not done:
            print(text[-3000:])
            print("bus_meter selftest: UNVERIFIED no AUDIO_TEST_DONE sentinel")
            return 3
        has(f"sound_bank.gd and music_player.gd: {done.group(0)}, {len(bad_lines)} unexpected marker lines",
            done.group(2) == "0" and int(done.group(1)) > 0 and not bad_lines)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print(f"bus_meter selftest: {'PASS' if ok else 'FAIL'}")
    return 0 if ok else 1


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] in ("selftest", "--selftest"):
        p = Parser(prog="bus_meter.py selftest")
        p.add_argument("--godot", help="the Godot binary (else GODOT_BIN)")
        return selftest(p.parse_args(argv[1:]).godot)
    p = Parser(prog="bus_meter.py", description=__doc__.split("\n")[0])
    p.add_argument("--project", required=True, help="the Godot project folder")
    p.add_argument("--layout", help="a bus layout res:// path (default: audio/buses/default_bus_layout)")
    p.add_argument("--tone-db", type=float, default=-12.0, help="the test tone's level in dBFS (default -12)")
    p.add_argument("--duck", help="BUS:SIDECHAIN, e.g. Music:Voice: measure how far the second ducks the first")
    p.add_argument("--duck-min", type=float, default=3.0, help="the least ducking that passes, dB (default 3)")
    p.add_argument("--allow-silent", action="append", default=[], help="a bus that may be silent (repeatable)")
    p.add_argument("--timeout", type=float, default=120.0, help="seconds for the Godot run (default 120)")
    p.add_argument("--godot", help="the Godot binary (else GODOT_BIN)")
    return meter(p.parse_args(argv))


if __name__ == "__main__":
    sys.exit(main())
