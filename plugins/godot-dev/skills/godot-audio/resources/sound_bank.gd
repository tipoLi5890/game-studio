extends Node
## Short sounds from a fixed pool of AudioStreamPlayers: one place that plays "parcel", "gate_open"
## or "gate_pass", on one bus, with a cap on how many of one sound start in a frame and voice
## stealing when the pool is busy. Non-positional (UI, pickups heard everywhere); a sound that
## should come from a place uses an AudioStreamPlayer2D or 3D on the emitter instead.
##
##   const SoundBank = preload("sound_bank.gd")
##   var sfx := SoundBank.new()
##   add_child(sfx)                                  # builds the pool on _ready
##   sfx.register(&"parcel", preload("res://sfx/parcel.wav"), -3.0)
##   sfx.play(&"parcel")
##
## A bus name that is not in the bus layout does not fail: the players fall back to Master and
## the SFX volume slider stops affecting them. _ready() reports that with push_warning.

@export var bus: StringName = &"SFX"
@export var voices: int = 8
## The same sound started more than this many times in one frame is dropped (ten parcels picked up
## at once sound like one loud one, not ten stacked).
@export var max_per_frame: int = 2
## Each play varies the pitch by up to this fraction either way.
@export var pitch_jitter: float = 0.05

var _sounds: Dictionary = {}
var _players: Array[AudioStreamPlayer] = []
var _started: Dictionary = {}
var _starts := 0
var _frame := -1
var _this_frame: Dictionary = {}


func _ready() -> void:
	if AudioServer.get_bus_index(bus) == -1:
		push_warning("sound_bank: bus %s is not in the bus layout; its sounds play on Master" % bus)
	for i in voices:
		var p := AudioStreamPlayer.new()
		p.name = "Voice%d" % i
		p.bus = bus
		add_child(p)
		_players.append(p)


func register(sound: StringName, stream: AudioStream, volume_db: float = 0.0) -> void:
	_sounds[sound] = {"stream": stream, "volume_db": volume_db}


func has_sound(sound: StringName) -> bool:
	return _sounds.has(sound)


## Starts a sound; returns the player it took, or null (unknown sound, or the per-frame cap).
func play(sound: StringName, volume_db: float = 0.0) -> AudioStreamPlayer:
	if not _sounds.has(sound):
		push_error("sound_bank: no sound registered as %s" % sound)
		return null
	var frame := Engine.get_process_frames()
	if frame != _frame:
		_frame = frame
		_this_frame.clear()
	var count: int = _this_frame.get(sound, 0)
	if count >= max_per_frame:
		return null
	_this_frame[sound] = count + 1
	var p := _free_player()
	var entry: Dictionary = _sounds[sound]
	p.stream = entry["stream"]
	p.volume_db = float(entry["volume_db"]) + volume_db
	p.pitch_scale = 1.0 + randf_range(-pitch_jitter, pitch_jitter)
	p.play()
	_starts += 1
	_started[p] = _starts
	return p


func stop_all() -> void:
	for p in _players:
		p.stop()


## An idle player, else the one started longest ago (it is cut off).
func _free_player() -> AudioStreamPlayer:
	var oldest: AudioStreamPlayer = _players[0]
	for p in _players:
		if not p.playing:
			return p
		if int(_started.get(p, 0)) < int(_started.get(oldest, 0)):
			oldest = p
	return oldest
