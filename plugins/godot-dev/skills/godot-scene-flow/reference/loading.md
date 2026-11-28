# Changing scenes, loading screens and pause

## The two direct calls

| Call | Use it when | Returns |
|---|---|---|
| `SceneTree.change_scene_to_file` | the next scene is small and a hitch is acceptable | `OK`, or an error at once when the file cannot be opened (`ERR_CANT_OPEN`, 19, for a missing path, with two `ERROR:` lines) |
| `SceneTree.change_scene_to_packed` | the scene is already loaded (preloaded, or a threaded load finished) | an error code; `OK` when the change is queued |
| `SceneTree.change_scene_to_node` | a scene built in code | an error code |
| `SceneTree.reload_current_scene` | restart the level from its file | an error code |

Neither call swaps the scene on the spot:

1. The old scene leaves the tree (its `_exit_tree` runs) and `current_scene` is **null** right
   after the call, and stays null for at least the rest of that frame.
2. The new scene is added; its `_ready` runs.
3. `SceneTree.scene_changed` fires; from here `current_scene` is the new scene.

So code after a change must wait on the signal, not on a count of frames:

```gdscript
var err: Error = get_tree().change_scene_to_file("res://levels/rooftop_route.tscn")
if err != OK:
	push_error("cannot change scene: %s" % error_string(err))
	return
await get_tree().scene_changed
var route: Node = get_tree().current_scene
```

A script that called the change is usually part of the old scene, and is freed with it: nothing
after the `await` runs. Put follow-up work in the new scene's `_ready`, in an autoload, or in
`resources/scene_loader.gd`.

## Threaded loading behind a loading screen

`ResourceLoader.load_threaded_request(path, "PackedScene", use_sub_threads)` starts a load on
another thread and returns at once. Poll `ResourceLoader.load_threaded_get_status(path, progress)`
once a frame; `progress[0]` is the ratio, 0.0 to 1.0. Statuses:

| Status | Meaning | Next |
|---|---|---|
| `THREAD_LOAD_IN_PROGRESS` (1) | still loading | poll again next frame |
| `THREAD_LOAD_LOADED` (3) | done | `load_threaded_get(path)` returns the resource, once |
| `THREAD_LOAD_FAILED` (2) | the load failed | report it; the resource is null |
| `THREAD_LOAD_INVALID_RESOURCE` (0) | no request for this path, or it was already collected | do not poll again |

Two traps:

- **A request for a missing file returns `OK`.** The status goes `IN_PROGRESS`, then `FAILED`,
  and the engine prints `ERROR: Cannot open file ...` from the loading thread. Check
  `ResourceLoader.exists(path, "PackedScene")` first, which answers without an error line;
  `scene_loader.gd` does, and refuses with `ERR_FILE_NOT_FOUND`.
- **`load_threaded_get` consumes the request.** After it, the status of that path is
  `THREAD_LOAD_INVALID_RESOURCE`; keep the returned resource, do not fetch it twice.

`resources/scene_loader.gd` wraps the whole sequence:

```gdscript
const SceneLoader = preload("res://flow/scene_loader.gd")
var loader: SceneLoader = SceneLoader.new()

func _ready() -> void:
	get_tree().root.add_child.call_deferred(loader)   # or register it as an autoload
	loader.progress_changed.connect(_on_progress)
	loader.scene_ready.connect(_on_scene_ready)
	loader.load_failed.connect(_on_load_failed)

func go_to_route() -> void:
	var err: Error = loader.change_scene("res://levels/rooftop_route.tscn")
	if err != OK:
		push_warning("route change refused: %s" % error_string(err))
```

It emits `progress_changed(path, ratio)` while loading, ending at 1.0; `scene_ready(path, scene)`
once `scene_changed` has fired and the new scene is current; `load_failed(path, error)` on a
refusal or a failed load. A second `change_scene` while one is running returns `ERR_BUSY`. It
runs with `PROCESS_MODE_ALWAYS`, so "quit to depot" from a pause menu completes while the tree is
paused.

The loading screen is a scene of its own, or a `CanvasLayer` on an autoload, that listens to
`progress_changed`; its layout is `godot-ui`. A small scene is `LOADED` by the next poll: a
screen that must be seen needs a minimum display time of its own, not a slower load.

## Pause

`get_tree().paused = true` stops every node whose effective `Node.process_mode` is pausable.
Each node inherits from its parent by default, and the root is pausable, so everything stops
unless it says otherwise:

| `process_mode` | While paused | While running |
|---|---|---|
| `PROCESS_MODE_INHERIT` (default) | as its parent | as its parent |
| `PROCESS_MODE_PAUSABLE` | stops | runs |
| `PROCESS_MODE_WHEN_PAUSED` | runs | stops |
| `PROCESS_MODE_ALWAYS` | runs | runs |
| `PROCESS_MODE_DISABLED` | stops | stops |

Over ten paused frames a default node's `_process` does not run, an `ALWAYS` and a `WHEN_PAUSED`
node run every frame; unpaused, the `WHEN_PAUSED` node does not run and a `DISABLED` one never
does.

- **The pause menu** is `PROCESS_MODE_WHEN_PAUSED` (or `ALWAYS`), so it reads input while the
  game is stopped. Set it on the menu's root; its children inherit it.
- **`SceneTree.create_timer(t)` keeps running while paused**: its `process_always` argument
  defaults to true. A gameplay delay (`await get_tree().create_timer(2.0).timeout` before a gate
  opens) needs `create_timer(2.0, false)`, or the gate opens behind the pause menu.
- **Pause is a state, not a flag in three places.** One owner sets `paused` (the pause menu or
  GameState), and everything else reacts to `process_mode`. Saving while paused is fine:
  `FileAccess` does not care.
