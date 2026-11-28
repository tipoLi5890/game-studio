extends RefCounted
## Player rebinding: capture one event, put it on an action, save the bindings as JSON and load
## them back on the next start.
##
##   const RebindStore = preload("rebind_store.gd")
##   var store := RebindStore.new(["jump", "dash"])        # the actions a player may rebind
##   store.load_bindings()                                  # at boot, after the InputMap exists
##   # in a "press a key" prompt's _input(event):
##   if RebindStore.capturable(event):
##       var displaced := store.rebind("jump", event)       # "" or the action that lost the event
##       store.save_bindings()
##
## Events are stored as plain fields (type, key or button, axis, device), never as serialised
## objects, so a hand-edited or corrupt file can only fail to parse; `load_bindings()` returns a
## list of problems instead of printing them, and leaves an action untouched when its entry is bad.
## Keys are matched by `physical_keycode` (the position on the keyboard), so a layout change does
## not move the controls. Joypad events are stored with device -1 (every pad).

const FORMAT: int = 1

var path: String
var actions: PackedStringArray


func _init(rebindable: PackedStringArray, file_path: String = "user://input_bindings.json") -> void:
	actions = rebindable
	path = file_path


## True for an event worth binding: a key, mouse button or pad button going down (not an echo),
## or a stick or trigger pushed past half way.
static func capturable(event: InputEvent) -> bool:
	if event is InputEventKey:
		return event.pressed and not event.echo
	if event is InputEventMouseButton or event is InputEventJoypadButton:
		return event.pressed
	if event is InputEventJoypadMotion:
		return absf((event as InputEventJoypadMotion).axis_value) >= 0.5
	return false


## "keyboard" for keys and mouse buttons, "joypad" for pads, "" for anything else.
static func family(event: InputEvent) -> String:
	if event is InputEventKey or event is InputEventMouseButton:
		return "keyboard"
	if event is InputEventJoypadButton or event is InputEventJoypadMotion:
		return "joypad"
	return ""


static func to_dict(event: InputEvent) -> Dictionary:
	if event is InputEventKey:
		var key := event as InputEventKey
		var code: int = key.physical_keycode if key.physical_keycode != 0 else key.keycode
		return {"type": "key", "physical_keycode": code}
	if event is InputEventMouseButton:
		return {"type": "mouse_button", "button_index": (event as InputEventMouseButton).button_index}
	if event is InputEventJoypadButton:
		return {"type": "joy_button", "button_index": (event as InputEventJoypadButton).button_index}
	if event is InputEventJoypadMotion:
		var motion := event as InputEventJoypadMotion
		return {"type": "joy_motion", "axis": motion.axis, "axis_value": signf(motion.axis_value)}
	return {}


## The event a dictionary describes, or null when it describes none.
static func from_dict(data: Dictionary) -> InputEvent:
	match data.get("type", ""):
		"key":
			if not data.get("physical_keycode") is float and not data.get("physical_keycode") is int:
				return null
			var key := InputEventKey.new()
			key.physical_keycode = int(data["physical_keycode"]) as Key
			return key
		"mouse_button":
			var button := InputEventMouseButton.new()
			button.button_index = int(data.get("button_index", 0)) as MouseButton
			return button if button.button_index != MOUSE_BUTTON_NONE else null
		"joy_button":
			var pad := InputEventJoypadButton.new()
			pad.device = -1
			pad.button_index = int(data.get("button_index", -1)) as JoyButton
			return pad if pad.button_index >= 0 else null
		"joy_motion":
			var motion := InputEventJoypadMotion.new()
			motion.device = -1
			motion.axis = int(data.get("axis", -1)) as JoyAxis
			motion.axis_value = signf(float(data.get("axis_value", 0.0)))
			return motion if motion.axis >= 0 and motion.axis_value != 0.0 else null
	return null


## Put `event` on `action`, replacing that action's events of the same family. If another
## rebindable action already answers to the event, it loses it and takes the replaced event
## instead (a swap); its name is returned. Returns "" when nothing was displaced.
func rebind(action: String, event: InputEvent) -> String:
	var fresh := from_dict(to_dict(event))
	if fresh == null or not InputMap.has_action(action):
		return ""
	var kind := family(fresh)
	var previous: InputEvent = null
	for old: InputEvent in InputMap.action_get_events(action):
		if family(old) == kind:
			previous = old
			InputMap.action_erase_event(action, old)
	var displaced := ""
	for other: String in actions:
		if other == action or not InputMap.has_action(other):
			continue
		for old: InputEvent in InputMap.action_get_events(other):
			if family(old) == kind and to_dict(old) == to_dict(fresh):
				InputMap.action_erase_event(other, old)
				if previous != null:
					InputMap.action_add_event(other, previous)
				displaced = other
	InputMap.action_add_event(action, fresh)
	return displaced


func save_bindings() -> Error:
	var bindings: Dictionary = {}
	for action: String in actions:
		if not InputMap.has_action(action):
			continue
		var events: Array = []
		for event: InputEvent in InputMap.action_get_events(action):
			var data := to_dict(event)
			if not data.is_empty():
				events.append(data)
		bindings[action] = events
	var file := FileAccess.open(path, FileAccess.WRITE)
	if file == null:
		return FileAccess.get_open_error()
	file.store_string(JSON.stringify({"format": FORMAT, "bindings": bindings}, "\t"))
	file.close()
	return OK


## Apply a saved file. A missing file is not a problem (nothing was rebound yet).
func load_bindings() -> PackedStringArray:
	var problems: PackedStringArray = []
	if not FileAccess.file_exists(path):
		return problems
	var parsed: Variant = JSON.parse_string(FileAccess.get_file_as_string(path))
	if not parsed is Dictionary or int((parsed as Dictionary).get("format", 0)) != FORMAT:
		problems.append("%s: not a bindings file of format %d" % [path, FORMAT])
		return problems
	var bindings: Variant = (parsed as Dictionary).get("bindings")
	if not bindings is Dictionary:
		problems.append("%s: no bindings" % path)
		return problems
	for action: String in (bindings as Dictionary).keys():
		if action not in actions or not InputMap.has_action(action):
			problems.append("%s: %s is not a rebindable action" % [path, action])
			continue
		var entries: Variant = bindings[action]
		var events: Array[InputEvent] = []
		var bad := not entries is Array
		if not bad:
			for entry: Variant in entries:
				var event: InputEvent = from_dict(entry) if entry is Dictionary else null
				if event == null:
					bad = true
					break
				events.append(event)
		if bad:
			problems.append("%s: %s has an unreadable event; kept the current binding" % [path, action])
			continue
		InputMap.action_erase_events(action)
		for event: InputEvent in events:
			InputMap.action_add_event(action, event)
	return problems


## Back to the bindings in project.godot. This reloads every action from the project settings,
## so actions added at runtime with InputMap.add_action() are gone afterwards.
func reset() -> void:
	InputMap.load_from_project_settings()
