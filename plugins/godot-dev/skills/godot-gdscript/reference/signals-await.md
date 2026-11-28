# Signals, await and lambdas

`templates/courier_signals.gd` puts the patterns that hold up into one node, and
`scripts/gdscript_strict.py --selftest` drives it.

## Declaring and emitting

```gdscript
signal parcel_delivered(parcel_id: StringName, reward: int)

func deliver(parcel: ParcelData) -> void:
	parcel_delivered.emit(parcel.id, parcel.reward)
```

- The types on a signal's parameters document it; **emit does not check them**. Emitting
  `parcel_delivered.emit("x", "nope")` prints, for each connected callable,
  `ERROR: Error calling from signal 'parcel_delivered' to callable: ... Cannot convert argument 2 from String to int.`,
  and the emit itself goes on.
- Emit with the signal object (`parcel_delivered.emit(...)`) and connect with a `Callable`
  (`courier.parcel_delivered.connect(_on_parcel_delivered)`): a misspelt `parcel_delivred.emit()`
  fails to load ("Identifier "parcel_delivred" not declared in the current scope"), while
  `emit_signal("parcel_delivred")` loads and fails only when it runs
  (`ERROR: Can't emit non-existing signal "parcel_delivred".`).

## Connecting

| Need | Write | Behaviour |
|---|---|---|
| a method | `courier.parcel_delivered.connect(_on_parcel_delivered)` | |
| fire once | `connect(cb, CONNECT_ONE_SHOT)` | over two emits, the one-shot callable runs once |
| extra arguments | `connect(_on_delivered.bind("rooftop"))` | bound arguments come **after** the emitted ones: `(id, reward, "rooftop")` |
| drop arguments | `connect(token.queue_free.unbind(1))` | the handler takes fewer arguments than the signal sends |
| connect at most once | `if not sig.is_connected(cb): sig.connect(cb)` | a second `connect` of the same callable is an error, not a no-op: it returns 31 (`ERR_INVALID_PARAMETER`) and prints `ERROR: Signal 'gate_opened' is already connected to given callable` |
| run after the current frame's work | `connect(cb, CONNECT_DEFERRED)`, or `cb.call_deferred()` | |
| saved with a scene | `CONNECT_PERSIST`, to a method of a node in the scene | see `godot-scene-files` → `reference/build-from-script.md` |

When the **target object is freed**, its connections go with it: a node's method connected to an
emitter that outlives it is removed from `get_connections()` when the node is freed, and the
next emit calls nothing. A **lambda that captured** the freed node is not removed: the next emit
prints `ERROR: Lambda capture at index 0 was freed. Passed "null" instead.` and the lambda then
fails on the null. Connect methods of the listening node, or disconnect the lambda in
`_exit_tree`.

## Lambdas and what they capture

```gdscript
var count: int = 0
var bump := func() -> void: count += 1     # the profile refuses this line
bump.call()
print(count)                               # 0: the lambda changed its own copy
```

- **Locals are captured by value**, when the lambda is created. Reassigning one inside changes
  the lambda's copy only; the `confusable_capture_reassignment` warning names it.
- **Arrays and Dictionaries are shared**: they are references. `var hits: Array[int] = [0]` and
  `hits[0] += 1` inside the lambda changes what the caller sees. `courier_signals.gd`'s
  `wait_for_gate` uses this for its `seen` flag.
- **Members are read live** through `self`: a lambda in a method that reads `delivered_count`
  sees the current value.
- A one-line lambda's body runs to the end of the line: `connect(func(...) -> void: f().bind(x))`
  binds inside the body. Put the lambda in a typed local (`var tag: Callable = func(...) -> void: ...`)
  and `connect(tag.bind("rooftop"))`.
- Lambdas need types like any function under the profile: `func(id: StringName) -> void: ...`.

## await

| Code | What happens |
|---|---|
| `await courier.gate_passed` | the function returns to its caller at once; it resumes when the signal is emitted |
| `var args: Array = await parcel_delivered` | a signal with two or more parameters resumes with an `Array` of them (`[&"d", 4]`); with one, the value itself |
| `var eta: float = await slow_eta()` | awaiting a coroutine gives its return value |
| `slow_eta()` as a statement | runs up to its first `await` and returns; the rest runs later |
| `var eta: float = slow_eta()` | a parse error: "Function "slow_eta()" is a coroutine, so it must be called with "await"." |

The two silent ends of an `await`; neither prints anything:

- **The awaiting object is freed.** A node waiting on `gate_opened` is freed, the signal is
  emitted: nothing runs and nothing is printed. A scene's coroutine dies with the scene.
- **The emitter is freed.** A node waits on a signal of a node that is then freed: it never
  resumes, and nothing is printed. A bare `await` on something that may never come is a hang.

So a wait that matters has a timeout and cleans up after itself:

```gdscript
func wait_for_gate(gate: StringName, timeout_s: float) -> bool:
	var seen: Array[bool] = [false]
	var on_pass: Callable = func(passed: StringName) -> void:
		if passed == gate:
			seen[0] = true
	gate_passed.connect(on_pass)
	var timer: SceneTreeTimer = get_tree().create_timer(timeout_s, false)
	while not seen[0] and timer.time_left > 0.0:
		await get_tree().process_frame
	gate_passed.disconnect(on_pass)
	return seen[0]
```

`create_timer(t, false)` pauses with the game; the default (`process_always` true) keeps
counting behind a pause menu.

## In a SceneTree script

In `_initialize()` of an `-s` script the root is not inside the tree yet: a node added there
reports `is_inside_tree()` false and its `get_tree()` is null until the first frame. Start
with `await process_frame` before anything that needs the tree (timers, `get_tree()`, groups).
`_initialize` may itself `await`; call `quit()` at the end of the coroutine, and give the run a
`--quit-after` backstop, since an error before `quit()` leaves the loop running.
