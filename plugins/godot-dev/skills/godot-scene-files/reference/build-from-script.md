# Building and saving a scene from a script

When a scene is generated (a level from data, a prefab variant per parcel kind, a rig assembled
from parts), build the nodes in code, pack them, and let `ResourceSaver` write the text. The
engine then writes ids, sub-resources and instance lines correctly; the only rules left are
about owners.

## The sequence

```gdscript
extends SceneTree


func _initialize() -> void:
	var depot: Node2D = Node2D.new()
	depot.name = "Depot"
	var spawn: Marker2D = Marker2D.new()
	spawn.name = "Spawn"
	depot.add_child(spawn)        # 1. add_child first ...
	spawn.owner = depot           # 2. ... then owner: the scene root
	var packed: PackedScene = PackedScene.new()
	var err: Error = packed.pack(depot)                                  # 3. pack the root
	if err == OK:
		err = ResourceSaver.save(packed, "res://levels/depot.tscn")      # 4. save as text
	depot.free()
	print("DEPOT_SAVED ", error_string(err))
	quit(0 if err == OK else 1)
```

Run it headless, with a backstop and a wall-clock timeout, in the project it writes into:
`godot --headless -l en --path PROJECT --quit-after 600 -s res://tools/build_depot.gd`.
`resources/build_scene.gd` is the full version: two scenes, an instance with an override, a
persistent connection, and a check that the saved file holds every node it should.

## Owners decide what is saved

`PackedScene.pack(root)` saves `root` and the descendants whose `owner` is `root`. Everything
else is left out, without a message:

| Node | `owner` | In the saved file |
|---|---|---|
| a node you built and want saved | the scene root | yes, as a `[node]` |
| a node you built for run time only (a debug label) | none | no |
| an instanced scene (`parcel_scene.instantiate()`) | the scene root | yes, as one `[node ... instance=ExtResource(...)]` line plus the properties you changed on it |
| the instance's own children | the instance's root, as instantiated | no: they come from the instanced file |
| a child of the instance whose property you changed | the instance's root | an override `[node name parent index]` with that property; the saver also writes `[editable path=...]` after `Node.set_editable_instance(instance, true)` |

Two errors:

- **owner before `add_child`:** `ERROR: Invalid owner. Owner must be an ancestor in the tree.`,
  and the owner stays null, so the node is then not saved. Add first, then set the owner.
- **a forgotten owner:** no error at all, a scene with fewer nodes. `build_scene.gd` re-reads each
  file with `ResourceLoader.load(path, "PackedScene", ResourceLoader.CACHE_MODE_IGNORE)` and
  compares `get_state().get_node_count()` with the count it meant to save; a short count is a
  `BUILD_SCENE FAIL` line and exit 1.

Give every node in between an owner too: a node whose parent was left unowned does not keep its
place in the file.

## What the saver writes

- The header `[gd_scene format=3]`, no uid; `unique_id=` on every `[node]`.
- Every `ext_resource` path as `res://...`, also with `ResourceSaver.FLAG_RELATIVE_PATHS`. A
  scene that must move as a folder needs its paths made relative by hand afterwards.
- New ids (`id="1_fpjv8"`) on every save, so two saves of the same scene differ in their ids.
  Diff scenes by structure (`scripts/scene_tree.py` prints it), not by text.
- A resource assigned to a property (`shape.shape = CircleShape2D.new()`) as a `[sub_resource]`
  in the same file; a resource loaded from a file as an `[ext_resource]`.
- A signal connection **only with `CONNECT_PERSIST`**. Of two connections made the same way,
  one with the flag and one without, only the first is written. A `Callable.unbind(1)` is
  written as `unbinds=1`.
- An instance line keeps `type="Area2D"` beside `instance=`, from the instanced scene's root.

## Signals that survive the save

```gdscript
token.body_entered.connect(token.queue_free.unbind(1), CONNECT_PERSIST)
```

`[connection signal="body_entered" from="Parcels/ParcelA" to="Parcels/ParcelA" method="queue_free" unbinds=1]`
is what the saver writes. A connection to a lambda, even with `CONNECT_PERSIST`, is dropped without a
message: a saved connection is a node path and a method name, so the target must be a node of
the scene and the method must exist on it.

## Checking what was built

1. In the builder: compare the saved node count (above).
2. `python3 scripts/scene_lint.py res-folder/` on the output: what the engine wrote lints clean.
3. `GODOT_BIN=... python3 scripts/scene_tree.py PROJECT/levels/depot.tscn --expect depot.tree`
   in a second process: the tree as the engine instantiates it, compared with the expected
   `path type` lines. `scene_tree.py --selftest` does all three for `build_scene.gd`.

A same-process reload can come from the resource cache; the second process is the proof.

## Editor-only cases

An `@tool` script or an `EditorScript` can build scenes inside the editor, with the edited scene
as owner (`get_tree().edited_scene_root`); that path needs the editor UI,
so a pipeline or an agent uses a headless `-s` script, as above.
