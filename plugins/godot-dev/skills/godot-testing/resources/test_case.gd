extends RefCounted
## The checker each test receives as its one argument. Checks record a failure and return, so
## one test reports every broken expectation, not only the first.
##
##   func test_eta_divides_distance_by_speed(t: RefCounted) -> void:
##       t.check_eq(RouteMath.eta_seconds(100.0, 4.0), 25.0, "100 m at 4 m/s")
##
## run_tests.gd makes a fresh one per test and frees the nodes a test added with add().

var failures: Array[String] = []
var tree: SceneTree
var _nodes: Array[Node] = []


func check(condition: bool, message: String = "check failed") -> void:
	if not condition:
		failures.append(message)


## Equal values of the same type. An int and a float, or a String and a StringName, compare by
## value as GDScript does; any other pair of types fails, so "3" never passes for 3.
func check_eq(got: Variant, want: Variant, message: String = "") -> void:
	var numbers: Array[int] = [TYPE_INT, TYPE_FLOAT]
	var texts: Array[int] = [TYPE_STRING, TYPE_STRING_NAME]
	var same: bool = false
	if typeof(got) == typeof(want):
		same = got == want
	elif (typeof(got) in numbers and typeof(want) in numbers) or (typeof(got) in texts and typeof(want) in texts):
		same = got == want
	if not same:
		failures.append("%sgot %s, want %s" % [message + ": " if not message.is_empty() else "",
				var_to_str(got), var_to_str(want)])


func check_near(got: float, want: float, tolerance: float = 0.0001, message: String = "") -> void:
	var ok: bool = absf(got - want) <= tolerance
	if not ok:
		failures.append("%sgot %s, want %s within %s" % [message + ": " if not message.is_empty() else "",
				got, want, tolerance])


func fail(message: String) -> void:
	failures.append(message)


## Waits n process frames: `await t.frames(3)`. The runner gives each test a frame budget.
func frames(count: int) -> void:
	for i: int in count:
		await tree.process_frame


## Adds a node under the root for this test; the runner frees it when the test ends.
func add(node: Node) -> Node:
	tree.root.add_child(node)
	_nodes.append(node)
	return node


func cleanup() -> void:
	for node: Node in _nodes:
		if is_instance_valid(node):
			node.free()
	_nodes.clear()
