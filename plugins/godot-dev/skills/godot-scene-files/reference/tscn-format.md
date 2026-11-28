# The text format of .tscn and .tres

A scene (`.tscn`) or resource (`.tres`) is a header, then sections, each a bracketed line followed
by `key = value` property lines. Values use the engine's own literal syntax (`Vector2(96, 0)`,
`&"express"`, `Color(1, 0.8, 0, 1)`, `PackedStringArray("a", "b")`, `{ "gates": [1, 2] }`).
What follows describes the files `ResourceSaver.save` writes and what the engine does with
hand-written ones.

## A scene, section by section

```ini
[gd_scene format=3]

[ext_resource type="Script" path="depot.gd" id="1"]
[ext_resource type="PackedScene" path="parcel_token.tscn" id="2"]

[sub_resource type="RectangleShape2D" id="gate_shape"]
size = Vector2(16, 96)

[node name="Depot" type="Node2D"]
script = ExtResource("1")

[node name="Spawn" type="Marker2D" parent="."]
unique_name_in_owner = true

[node name="ParcelA" parent="." instance=ExtResource("2")]
position = Vector2(96, 0)

[node name="Gate" type="StaticBody2D" parent="."]

[node name="GateShape" type="CollisionShape2D" parent="Gate"]
shape = SubResource("gate_shape")

[connection signal="body_entered" from="ParcelA" to="ParcelA" method="queue_free" unbinds=1]
```

| Section | Holds | What the engine does |
|---|---|---|
| `[gd_scene format=3]` | the header; `[gd_resource type="Resource" format=3]` for a `.tres`. The saver may add `uid="uid://..."`; older files carry `load_steps=N`, which is ignored (a wrong count loads fine) | must be first. `;` comment lines are accepted above it, between sections and inside a section |
| `[ext_resource type path id]` | a file this one uses: a script, a texture, a scene to instance. `id` is any string unique in the file | a `path` that names no file: `ERROR: ... Parse Error: [ext_resource] referenced non-existent resource`, the scene still loads without it |
| `[sub_resource type id]` + properties | a resource stored inside this file (a shape, a material, a custom `Resource` with `script = ExtResource(...)`) | must come **before** the first `SubResource("id")` that uses it, or the whole file fails to load |
| `[node name type parent]` + properties | one node. The first node is the root: no `parent`. Others: `parent="."` (the root) or a path from the root (`"Gate"`, `"Gate/Lamp"`) | a second node without `parent`: "Invalid scene: node Other does not specify its parent node"; a `parent` that names no node: a warning and the node is put somewhere else under a mangled name |
| `[node name parent instance=ExtResource(id)]` | an instanced scene; property lines below it override the instance's values | the ext_resource must be a `PackedScene`: a Script there gives "Scene instance is missing" and nothing instantiates |
| `[node name="Shape" parent="ParcelB" index="0"]` | an override of a node *inside* an instance, written by the saver when a property of that child is changed | the saver also copies the child's shape into this file as a `[sub_resource]` |
| `[connection signal from to method]` | a signal connection saved with the scene; `unbinds=1` is written for a `Callable.unbind(1)` | a `from` or `to` that names no node, or a `method` that does not exist, gives **no error** at load or instantiate |
| `[editable path]` | an instanced node whose children are editable here: the saver writes it after `Node.set_editable_instance` | |
| `[resource]` + properties (`.tres`) | the resource itself | a `.tres` without it fails: "Parse Error: Unexpected end of file" |

## Ids and references

- `ExtResource("1")` and `SubResource("gate_shape")` refer by id. The saver makes ids like
  `id="1_k8xps"` and `id="RectangleShape2D_0uh1a"` and **regenerates them on every save**; a hand-written
  file can use `"1"`, `"2"`, `"gate_shape"`.
- An `ExtResource("id")` or `SubResource("id")` that names no declared id makes the whole file fail to load
  ("Parse Error: Parse error" / "Invalid parameter", with the line).
- **Two `[ext_resource]` or two `[sub_resource]` with the same id load without any message**,
  and one of them silently wins. That, and a connection to a misspelt node, are the edits only
  a linter catches: `scripts/scene_lint.py`.
- `unique_id=` on `[node]` lines is written by the saver, one number per node, stable for the
  node across saves. Hand-written nodes without it load fine, and so do two nodes sharing one;
  leave it out by hand, keep what the saver wrote.

## Paths

| Written as | Resolves against | Use |
|---|---|---|
| `path="res://levels/depot.gd"` | the project root | what `ResourceSaver.save` writes, always, also with `ResourceSaver.FLAG_RELATIVE_PATHS` |
| `path="depot.gd"`, `path="../shared/gate.gd"` | the folder of the file that names it | hand-written files that move as a folder (every resource this plugin ships) |
| `uid="uid://..." path="..."` | the uid when the project's uid cache knows it, else the path | see `reference/uids.md` |

The same holds in scripts: `preload("route_math.gd")` resolves against the script's folder.

## What is silently dropped

| Edit | What the engine does |
|---|---|
| a misspelt property on a node (`positon = Vector2(1, 1)`) | nothing: the line is ignored and the node keeps its default |
| a misspelt property on a sub-resource (`radious = 4.0`) | nothing |
| a node type that does not exist (`type="Area2d"`) | `ERROR: Cannot get class 'Area2d'` and a plain `Node` placeholder in its place |
| a malformed value (`radius = 12.0.0`) | the parse goes wrong from there: the error names a later section ("root node Parcel cannot specify a parent node"), not the bad line |
| two sibling nodes with the same name | both load; paths and connections then reach the wrong one |

`scripts/scene_tree.py` loads the scene in the engine and reports what no text check can see: a
stored property the node does not have, an unknown node type, a node whose parent vanished, a
connection whose node or method is missing, and every load error. A misspelt property on a
sub-resource it does not see either.

## Safe to hand-edit, and what to leave to the engine

| Safe by hand | Better from code or the editor |
|---|---|
| property values: positions, numbers, strings, colours | a new instanced scene with overridden children (`index=`, `[editable]`) |
| adding a node with `name`, `type`, `parent` | anything with a uid you would have to invent |
| adding an `[ext_resource]` with a relative path and a short id | renaming a node that connections and `NodePath` properties point at (every path must change with it) |
| a `[connection]` between nodes you can see in the file | packed arrays of mesh or tile data |
| a small data `.tres`: one `[resource]`, its script by relative path | sub-resources other files reference by id |

After a hand edit: `scene_lint.py` for the text, then `scene_tree.py` for what the engine builds,
then the project's headless check (`godot-verify`).
