# Looking up the API offline, in the reference the binary dumps

The class reference built into the binary in use is the one that matches the project's engine;
a web page or a remembered answer may describe another version. The editor build dumps it in two
forms, each in under a second.

| Dump | Command | Holds | Lacks |
|---|---|---|---|
| XML, one file per class | `--doctool DIR` | classes, inheritance, methods with signatures, properties with setter, getter and default, signals, constants, enums, GDScript annotations and global functions | every description (the elements are there, empty) and any deprecation flag |
| `extension_api.json` | `--dump-extension-api-with-docs` | the same classes and built-in types, **with** their descriptions | GDScript's own annotations and functions (`preload`, `@export`), and deprecation flags |

## Make the dumps

```bash
mkdir -p ~/.cache/godot-api/classref && cd ~/.cache/godot-api
"$GODOT_BIN" --headless --doctool "$PWD/classref"
"$GODOT_BIN" --headless --dump-extension-api-with-docs
```

- **The `--doctool` folder must exist.** Given a missing one it prints `ERROR: Argument supplied
  to --doctool must be a valid directory path.`, writes nothing and still exits 0.
- **Give `--doctool` a folder of its own.** It erases the `doc/classes` it finds there before
  writing, and merges with any other XML present.
- **`--dump-extension-api-with-docs` writes into the working directory** (about 12 MB), so `cd`
  first. Neither command needs a project, and neither should run inside one.
- Keep the dumps outside every repository and regenerate them when the engine pin moves; a folder
  named after `"$GODOT_BIN" --version` keeps two engines apart.

## Where things are

| Path | Holds |
|---|---|
| `classref/doc/classes/<Class>.xml` | the core classes and built-in types (`Node`, `Vector2`, `CharacterBody2D`) |
| `classref/doc/classes/@GlobalScope.xml` | global functions, constants and enums (`deg_to_rad`, `KEY_CTRL`) |
| `classref/modules/gdscript/doc_classes/@GDScript.xml` | GDScript annotations and functions (`@export`, `preload`) |
| `classref/modules/<module>/doc_classes/` | module classes (glTF, CSG, GridMap, OpenXR, ...) |
| `classref/platform/<platform>/doc_classes/` | export platform classes |

## Search the XML

```bash
cd ~/.cache/godot-api
grep -rl '<class name="TileMapLayer"' classref                                   # which file
grep -o 'inherits="[^"]*"' classref/doc/classes/CharacterBody2D.xml               # its parent
grep -n '<method name="move_and_slide"' classref/doc/classes/CharacterBody2D.xml  # a method
grep -n '<member name="velocity"' classref/doc/classes/CharacterBody2D.xml        # a property
grep -rl '<signal name="body_entered"' classref                                   # who emits it
grep -n 'name="KEY_CTRL"' classref/doc/classes/@GlobalScope.xml                   # a global constant
grep -o '<annotation name="@[a-z_]*"' classref/modules/gdscript/doc_classes/@GDScript.xml
```

A member is listed only in the class that declares it: `queue_redraw` is in the file of
`CanvasItem`, not in that of `Node2D`. Follow `inherits=` up the chain until it is found or the chain ends at
`Object`. A property's line names its `setter=` and `getter=` methods, which are callable too.

## Read a description

```bash
cd ~/.cache/godot-api
python3 - CharacterBody2D move_and_slide <<'EOF'
import json, re, sys
api = json.load(open('extension_api.json', encoding='utf-8'))
classes = {c['name']: c for c in api['classes'] + api['builtin_classes']}
name, member = sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else None
chain = []
while name in classes:
    chain.append(name)
    name = classes[name].get('inherits', '')
if not chain:
    sys.exit('no class ' + sys.argv[1])
print(' < '.join(chain))
for cls in chain:
    entries = [classes[cls]] if member is None else [
        e for kind in ('methods', 'properties', 'members', 'signals', 'constants', 'enums')
        for e in classes[cls].get(kind) or [] if e['name'] == member]
    for e in entries:
        text = re.sub(r'\s+', ' ', e.get('description') or '')
        print(cls + ('.' + member if member else '') + ': ' + text)
        sys.exit(0)
sys.exit(member + ' is in none of them')
EOF
```

```
CharacterBody2D < PhysicsBody2D < CollisionObject2D < Node2D < CanvasItem < Node < Object
CharacterBody2D.move_and_slide: Moves the body based on [member velocity]. If the body collides with another, ...
```

With only a class name it prints the class description. A class the dump lacks, or a member that
neither the class nor a parent declares, is named and the snippet exits 1 (`Node2D velocity`:
`velocity is in none of them`). Descriptions use the reference's
own markup: `[member velocity]`, `[method get_slide_collision]`, `[code]delta[/code]`.

## Deprecation is in the prose, if anywhere

Neither dump marks a class or member as deprecated. What there is sits in descriptions: the
`TileMapLayer` description calls `TileMap` deprecated, while the `TileMap` description does not
say so itself. Read the description of the class you are about to use, and of the one it seems to
replace, before choosing; for old Godot 3 names see `godot-version-guard` →
`reference/renames-3-to-4.md`.

## Checking many names at once

To check every class and member a piece of code or a doc names, without reading XML by hand, use
the `api` command of `godot-version-guard` (`godot-version-guard` → `reference/api-check.md`): it
dumps the reference of the given binary and reports each name FOUND or MISSING, parents
included.

## What neither dump knows

GDScript keywords and syntax (`await`, `super`, `match`), shader built-ins, classes and settings an
add-on registers, and the project's own `class_name` types. For those the parser is the
authority: load the code (`godot-verify`).
