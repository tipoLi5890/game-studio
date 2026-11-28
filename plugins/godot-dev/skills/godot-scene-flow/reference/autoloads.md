# Autoloads: what outlives a scene

An autoload is a node the engine adds under the root before the main scene, and keeps there
through every scene change. It is the one place a value survives `change_scene_to_file`, which
frees the old scene and everything under it.

## Registering one

In `project.godot` (or Project Settings → Globals → Autoload):

```ini
[autoload]

GameState="*res://flow/game_state.gd"
SceneLoader="*res://flow/scene_loader.gd"
```

- The `*` makes the name a global identifier: any script can write `GameState.deliver_parcel(1)`.
  Without it the node is still added, at `/root/<Name>`, but GameState in a script is a parse
  error ("Identifier ... not declared in the current scope"); only `get_node("/root/GameState")`
  reaches it.
- They are added in the order listed, as siblings of the main scene: `/root/GameState`,
  `/root/SceneLoader`, `/root/Main`. Each autoload's `_ready` runs before the main scene's, so the
  scene can read them in its own `_ready`.
- The name must not also be a `class_name` anywhere in the project: the class's script then fails
  to compile with `Class "<Name>" hides an autoload singleton.`, and so does every script that
  depends on it.
- `resources/game_state.gd` is written to be registered as GameState. `scene_loader.gd` works
  as an autoload under any name you give it, or as a child the boot scene adds to the root.

## What belongs in one

| Belongs in an autoload | Does not |
|---|---|
| Run state: parcels delivered, the route, the last checkpoint (GameState) | Anything that draws: a HUD, a pause menu (a `CanvasLayer` scene the level instances) |
| The scene loader, which must outlive the scene it replaces | References to nodes of the current scene: they go stale at the next change |
| Settings and the save store's entry points | Gameplay logic that only one level uses |
| Signals other scenes listen to (`parcels_changed`, `checkpoint_reached`) | A second copy of state a scene already owns |

Rules that keep an autoload honest:

- **Data and signals, not behaviour.** `GameState.deliver_parcel(1)` changes a number and emits
  `parcels_changed`; the HUD listens and redraws. An autoload that reaches into the scene
  (`get_tree().current_scene.get_node("HUD")`) breaks on the first scene without that node.
- **Never hold a node of the current scene.** After a change it is freed and the reference reads
  as a freed object. Hold ids and paths (`checkpoint_marker = &"Ledge"`), and look the node up in
  the new scene (`GameState.respawn_point(current_scene)`).
- **Disconnect what a scene connected.** A scene that connects a method of its own to
  the `parcels_changed` signal of GameState is disconnected automatically when it is freed (the connection
  belongs to an object that no longer exists), but a lambda that captured one of its nodes is
  not: when the signal fires, the call fails with "Lambda capture at index 0 was freed". Connect
  methods, or disconnect lambdas in `_exit_tree`.
- **One reset.** `reset_run()` puts every field back and emits `run_reset`; a "new game" that
  sets three of the five fields by hand leaves the other two from the last run.

## Reaching an autoload from a SceneTree script or a test

A script run with `-s` (`extends SceneTree`) is compiled before the autoloads are registered:

- naming the autoload in that script, or in any script it `preload`s, fails to compile
  (`Compile Error: Identifier not found: GameState`);
- the autoload node is there: `root.get_node("GameState")` works, and a script `load()`ed at run
  time may name it;
- `_initialize()` runs before the autoloads' `_ready`; nodes added to the root there are not
  inside the tree yet (`is_inside_tree()` is false and `get_tree()` is null until the first
  frame), so `await process_frame` before anything that needs the tree.

The pattern `scripts/scene_flow_check.py` uses: preload the autoload's *script* (it names no
autoload itself) for the type, and fetch the node by path:

```gdscript
extends SceneTree

const GameStateScript = preload("res://flow/game_state.gd")


func _initialize() -> void:
	var gs: GameStateScript = root.get_node("GameState") as GameStateScript
	gs.deliver_parcel(3)
	print("parcels ", gs.parcels_delivered)
	quit(0)
```

Run it as every other headless run: `--headless -l en --quit-after N`, a wall-clock timeout, and a
sentinel line (`godot-verify` → `reference/timeouts.md`).
