extends Control
## The courier's HUD: parcels carried and the time left on the route. Attach to the HUD's root
## Control (under a CanvasLayer) and point the two exports at its labels.
##
## Text that code formats ("Parcels: 3") cannot be left to a Label's own translation: the label
## would look up the formatted string, not the key. So the labels' auto_translate_mode is set to
## disabled, the text is built with tr() here, and rebuilt on NOTIFICATION_TRANSLATION_CHANGED,
## which arrives on every TranslationServer.set_locale(). Keys: HUD_PARCELS ("Parcels: %d"),
## HUD_TIME ("%d:%02d"). A key with no translation loaded, or a translation that lost its %d,
## falls back to the English format below: formatting a string without the placeholder prints
## "ERROR: String formatting error" and shows the raw string.

const FALLBACK: Dictionary = {&"HUD_PARCELS": "Parcels: %d", &"HUD_TIME": "%d:%02d"}

@export var parcels_label: Label
@export var time_label: Label

var parcels: int = 0:
	set(value):
		parcels = maxi(value, 0)
		_refresh()

var time_left: float = 90.0:
	set(value):
		time_left = maxf(value, 0.0)
		_refresh()


func _ready() -> void:
	for label: Label in [parcels_label, time_label]:
		if label != null:
			label.auto_translate_mode = Node.AUTO_TRANSLATE_MODE_DISABLED
	_refresh()


func _notification(what: int) -> void:
	if what == NOTIFICATION_TRANSLATION_CHANGED:
		_refresh()


func _refresh() -> void:
	if not is_node_ready():
		return
	if parcels_label != null:
		parcels_label.text = _text(&"HUD_PARCELS") % parcels
	if time_label != null:
		var secs := int(ceil(time_left))
		time_label.text = _text(&"HUD_TIME") % [secs / 60, secs % 60]


func _text(key: StringName) -> String:
	var s := tr(key)
	return FALLBACK[key] if s == String(key) or not s.contains("%d") else s
