extends Node
## Music on the Music bus: one track at a time, an equal-power crossfade between tracks, and
## clip switches inside an AudioStreamInteractive. Its process mode is Always, so the music keeps
## playing (and fading) under a paused tree; a pausable player stops with the tree.
##
##   const MusicPlayer = preload("music_player.gd")
##   var music := MusicPlayer.new()
##   add_child(music)
##   music.play(preload("res://music/rooftops.ogg"))         # loop it in the import settings
##   music.play(preload("res://music/chase.ogg"), 1.5)       # crossfade over 1.5 s
##   music.switch_clip(&"chase")                             # an AudioStreamInteractive's clip
##
## The fade runs in _process on the frame delta, so it follows Engine.time_scale; a fade of 0
## cuts. Playing the stream that is already playing does nothing (no restart).

signal faded(stream: AudioStream)

@export var bus: StringName = &"Music"
@export var volume_db: float = 0.0

var _a: AudioStreamPlayer
var _b: AudioStreamPlayer
var _from: AudioStreamPlayer
var _to: AudioStreamPlayer
var _fade := 0.0
var _t := 1.0


func _init() -> void:
	process_mode = Node.PROCESS_MODE_ALWAYS


func _ready() -> void:
	if AudioServer.get_bus_index(bus) == -1:
		push_warning("music_player: bus %s is not in the bus layout; music plays on Master" % bus)
	_a = _make("TrackA")
	_b = _make("TrackB")
	_to = _a
	_from = _b


func _make(node_name: String) -> AudioStreamPlayer:
	var p := AudioStreamPlayer.new()
	p.name = node_name
	p.bus = bus
	add_child(p)
	return p


func current() -> AudioStream:
	return _to.stream if _to != null and _to.playing else null


func play(stream: AudioStream, fade: float = 0.0) -> void:
	if stream == null or current() == stream:
		return
	var old := _to
	_to = _b if old == _a else _a
	_from = old
	_to.stream = stream
	_to.play()
	_fade = maxf(fade, 0.0)
	_t = 0.0 if _fade > 0.0 and _from.playing else 1.0
	_apply()


## Fades the current track out (0: cuts it).
func stop(fade: float = 0.0) -> void:
	_from = _to
	_to = _b if _from == _a else _a
	_to.stop()
	_to.stream = null
	_fade = maxf(fade, 0.0)
	_t = 0.0 if _fade > 0.0 else 1.0
	_apply()


## Switches an AudioStreamInteractive to one of its clips by name, through the stream's own
## transition table. False when the current stream is not interactive, not playing, or has no
## clip of that name.
func switch_clip(clip: StringName) -> bool:
	if not (_to.playing and _to.stream is AudioStreamInteractive):
		return false
	var score := _to.stream as AudioStreamInteractive
	var pb := _to.get_stream_playback() as AudioStreamPlaybackInteractive
	if pb == null:
		return false
	for i in score.clip_count:
		if score.get_clip_name(i) == clip:
			pb.switch_to_clip(i)
			return true
	push_warning("music_player: no clip named %s in the stream" % clip)
	return false


## Linear gains of the outgoing and incoming tracks, for tests and meters.
func gains() -> Vector2:
	return Vector2(_gain(_from), _gain(_to))


func _gain(p: AudioStreamPlayer) -> float:
	return db_to_linear(p.volume_db - volume_db) if p.playing else 0.0


func _process(delta: float) -> void:
	if _t >= 1.0:
		return
	_t = minf(_t + delta / _fade, 1.0)
	_apply()


func _apply() -> void:
	# equal power: the two gains' squares sum to 1, so the loudness holds through the fade
	var x := clampf(_t, 0.0, 1.0)
	_to.volume_db = volume_db + linear_to_db(maxf(sin(x * PI / 2.0), 0.0001))
	_from.volume_db = volume_db + linear_to_db(maxf(cos(x * PI / 2.0), 0.0001))
	if x >= 1.0:
		if _from.playing:
			_from.stop()
		_from.stream = null
		faded.emit(_to.stream)
