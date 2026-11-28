extends Node
## CourierSignals: the courier's events in one place, as typed signals, with the connection
## patterns that hold up: callables, bound arguments, one-shot connections, a guarded connect,
## and an await that gives up after a timeout instead of hanging when the signal never comes.
## Add it as a child of the courier (node name Signals) and connect the HUD, audio and route to it.

signal parcel_picked(parcel_id: StringName)
signal parcel_delivered(parcel_id: StringName, reward: int)
signal gate_passed(gate: StringName)
signal route_finished(delivered: int)

const ParcelData = preload("parcel_data.gd")

var carrying: Array[ParcelData] = []
var delivered_count: int = 0


func pick(parcel: ParcelData) -> void:
	carrying.append(parcel)
	parcel_picked.emit(parcel.id)


## Delivers everything carried; returns the total reward.
func deliver_all(late_seconds: float = 0.0) -> int:
	var total: int = 0
	for parcel: ParcelData in carrying:
		var reward: int = parcel.delivery_reward(late_seconds)
		total += reward
		delivered_count += 1
		parcel_delivered.emit(parcel.id, reward)
	carrying.clear()
	return total


func pass_gate(gate: StringName) -> void:
	gate_passed.emit(gate)


func finish_route() -> void:
	route_finished.emit(delivered_count)


## Connects target once: a second connect of the same callable is an error, not a no-op.
func connect_once(sig: Signal, target: Callable, flags: int = 0) -> void:
	if not sig.is_connected(target):
		sig.connect(target, flags)


## Waits for gate_passed(gate) for at most timeout_s seconds; true if it came in time.
## A bare `await gate_passed` never returns if the gate is never passed, or if this node is freed.
func wait_for_gate(gate: StringName, timeout_s: float) -> bool:
	var seen: Array[bool] = [false]   # an Array is shared with the lambda; a bool local would be copied
	var on_pass: Callable = func(passed: StringName) -> void:
		if passed == gate:
			seen[0] = true
	gate_passed.connect(on_pass)
	var timer: SceneTreeTimer = get_tree().create_timer(timeout_s, false)
	while not seen[0] and timer.time_left > 0.0:
		await get_tree().process_frame
	gate_passed.disconnect(on_pass)
	return seen[0]
