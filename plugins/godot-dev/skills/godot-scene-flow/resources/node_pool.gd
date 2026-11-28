extends RefCounted
## A pool of scene instances that are parked and reused instead of freed and instantiated again.
##
##   const NodePool = preload("node_pool.gd")
##   var parcels: NodePool = NodePool.new(preload("parcel_token.tscn"), $Parcels, 8, 32)
##   var p: Node2D = parcels.acquire() as Node2D   # null when 32 are already out
##   parcels.release(p)
##
## A parked node stays in the tree with process_mode DISABLED and visible false, so _ready runs
## once per instance, ever: reset state in an `_on_pool_acquire()` method on the pooled scene's
## script, which acquire() calls when it exists (`_on_pool_release()` likewise on release).
## The pool does not own the parent: when the parent's scene is freed, the pooled nodes go with
## it, and acquire() drops any instance that is no longer valid.

var scene: PackedScene
var parent: Node
var max_size: int
var _parked: Array[Node] = []
var _out: Array[Node] = []


func _init(packed: PackedScene, under: Node, prewarm: int = 0, limit: int = 64) -> void:
	scene = packed
	parent = under
	max_size = maxi(limit, 1)
	for i: int in mini(prewarm, max_size):
		var node: Node = _make()
		if node == null:
			break
		_park(node)
		_parked.append(node)


## A parked instance if one is left, else a new one; null when max_size are out or the parent is gone.
func acquire() -> Node:
	while not _parked.is_empty():
		var node: Node = _parked.pop_back()
		if is_instance_valid(node):
			_wake(node)
			_out.append(node)
			return node
	_out = _out.filter(func(n: Node) -> bool: return is_instance_valid(n))
	if _out.size() >= max_size:
		return null
	var fresh: Node = _make()
	if fresh == null:
		return null
	_wake(fresh)
	_out.append(fresh)
	return fresh


func release(node: Node) -> void:
	var at: int = _out.find(node)
	if at < 0 or not is_instance_valid(node):
		return
	_out.remove_at(at)
	if node.has_method(&"_on_pool_release"):
		node.call(&"_on_pool_release")
	_park(node)
	_parked.append(node)


func active_count() -> int:
	return _out.size()


func parked_count() -> int:
	return _parked.size()


## Frees every instance the pool made, parked or out.
func clear() -> void:
	for node: Node in _parked + _out:
		if is_instance_valid(node):
			node.queue_free()
	_parked.clear()
	_out.clear()


func _make() -> Node:
	if scene == null or not is_instance_valid(parent):
		return null
	var node: Node = scene.instantiate()
	parent.add_child(node)
	return node


func _park(node: Node) -> void:
	node.process_mode = Node.PROCESS_MODE_DISABLED
	_set_visible(node, false)


func _wake(node: Node) -> void:
	node.process_mode = Node.PROCESS_MODE_INHERIT
	_set_visible(node, true)
	if node.has_method(&"_on_pool_acquire"):
		node.call(&"_on_pool_acquire")


func _set_visible(node: Node, on: bool) -> void:
	if node is CanvasItem:
		(node as CanvasItem).visible = on
	elif node is Node3D:
		(node as Node3D).visible = on
