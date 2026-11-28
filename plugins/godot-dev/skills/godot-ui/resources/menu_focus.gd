extends Container
## Gamepad and keyboard focus through a menu's buttons. Attach to the VBoxContainer,
## HBoxContainer or GridContainer that holds them.
##
## It sets every item's focus_neighbor_* and focus_next/previous explicitly (so ui_up, ui_down,
## ui_left, ui_right and Tab walk the list in order, wrapping at the ends when `wrap_around` is
## on), grabs focus for the first item, or the one focused last, whenever the menu becomes
## visible, and rewires when children are added, removed or reordered. Items are the visible
## children with a focus mode other than none; disabled buttons are left out of the walk unless
## `include_disabled` is on. Call rewire() after enabling or disabling a button by code.

## -1: from the container (VBoxContainer a list, HBoxContainer a row, GridContainer its
## columns). 1: a vertical list. 0: a horizontal row. N > 1: a grid of N columns.
@export var grid_columns: int = -1
@export var wrap_around: bool = true
@export var focus_on_show: bool = true
@export var include_disabled: bool = false

var _last: Control


func _ready() -> void:
	if grid_columns < 0:
		if is_class("GridContainer"):
			grid_columns = int(get("columns"))
		elif is_class("HBoxContainer"):
			grid_columns = 0
		else:
			grid_columns = 1
	child_order_changed.connect(rewire)
	visibility_changed.connect(_on_visibility_changed)
	rewire()
	if focus_on_show and is_visible_in_tree():
		focus_first.call_deferred()


## The controls the walk visits, in child order.
func items() -> Array[Control]:
	var out: Array[Control] = []
	for child in get_children():
		var c := child as Control
		if c == null or not c.visible or c.focus_mode == Control.FOCUS_NONE:
			continue
		if c is BaseButton and (c as BaseButton).disabled and not include_disabled:
			continue
		out.append(c)
	return out


func rewire() -> void:
	var list := items()
	var n := list.size()
	if n == 0:
		return
	var cols := n if grid_columns <= 0 else grid_columns
	for i in n:
		var c := list[i]
		var row := i / cols
		var col := i % cols
		var rows := (n + cols - 1) / cols
		c.focus_neighbor_top = _path(c, list, _step(i, -cols, n, cols, rows))
		c.focus_neighbor_bottom = _path(c, list, _step(i, cols, n, cols, rows))
		c.focus_neighbor_left = _path(c, list, _side(row, col - 1, n, cols))
		c.focus_neighbor_right = _path(c, list, _side(row, col + 1, n, cols))
		c.focus_previous = _path(c, list, (i - 1 + n) % n if (wrap_around or i > 0) else i)
		c.focus_next = _path(c, list, (i + 1) % n if (wrap_around or i < n - 1) else i)
		if not c.focus_entered.is_connected(_remember):
			c.focus_entered.connect(_remember.bind(c))


## Focus the item focused last, else the first one.
func focus_first() -> void:
	var list := items()
	if list.is_empty():
		return
	if is_instance_valid(_last) and _last in list:
		_last.grab_focus()
	else:
		list[0].grab_focus()


func _step(i: int, delta: int, n: int, cols: int, rows: int) -> int:
	var j := i + delta
	if j >= 0 and j < n:
		return j
	if not wrap_around:
		return i
	# wrap to the same column on the far side, or the last item of a short last row
	var col := i % cols
	j = col if delta > 0 else (rows - 1) * cols + col
	return mini(j, n - 1)


func _side(row: int, col: int, n: int, cols: int) -> int:
	var row_start := row * cols
	var row_len := mini(cols, n - row_start)
	if col < 0:
		col = row_len - 1 if wrap_around else 0
	elif col >= row_len:
		col = 0 if wrap_around else row_len - 1
	return row_start + col


func _path(from: Control, list: Array[Control], j: int) -> NodePath:
	return from.get_path_to(list[j])


func _remember(c: Control) -> void:
	_last = c


func _on_visibility_changed() -> void:
	if focus_on_show and is_visible_in_tree():
		focus_first.call_deferred()
