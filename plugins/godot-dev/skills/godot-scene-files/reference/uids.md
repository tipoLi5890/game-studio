# UIDs: what they are, where they live, when they matter

A uid (`uid://c7sentrypost1`) is a stable name for a file, so a reference can survive the file
moving. The path stays in every reference as the fallback.

## Where a uid is stored

| File | Its uid lives in | Written by |
|---|---|---|
| `.gd`, `.gdshader` | a `<file>.uid` beside it, one line `uid://...` | `--import`, for every script and shader in the project |
| `.tscn`, `.tres` | the header, `[gd_scene format=3 uid="uid://..."]` | **not** `ResourceSaver.save` from a script (its header has no uid, before and after an import), not `--import` (it leaves hand-written scenes alone); the editor, when it saves |
| an imported asset (`.glb`, `.png`) | its `<file>.import`: `uid="uid://..."` in the `[remap]` section | the import |
| a reference, optionally | `[ext_resource ... uid="uid://..." path="res://..."]` | the editor, when it saves; a hand edit |

The project's cache of uid to path (`.godot/uid_cache.bin`) is built by `--import`. Before any
import, no uid resolves.

## How a reference resolves

With an `[ext_resource type="PackedScene" uid="uid://c7sentrypost1" path="res://old/sentry_post.tscn"]`
whose file has moved to `res://route/sentry_post.tscn` (and carries that uid in its header):

| Project state | Result |
|---|---|
| never imported (no `.godot/`) | `WARNING: ... ext_resource, invalid UID: uid://c7sentrypost1 - using text path instead: res://old/sentry_post.tscn`, then the path fails: `ERROR: ... referenced non-existent resource`, the instance is missing |
| after `--import` | the uid resolves to the new path, **with no message**; the instance is there |
| a uid nobody has, a correct path | the same `WARNING: ... invalid UID ... using text path instead`, then it loads by path |

`ResourceLoader.get_resource_uid(path)` returns `uid://<invalid>` (through `ResourceUID.id_to_text`)
for every file before the import, and the real uid after it; `ResourceUID.has_id` and
`ResourceUID.get_id_path` answer from the same cache.

## What follows for hand-written files

- **Write no `uid=` by hand.** A uid you invent is either unknown (a `WARNING:` line on every
  load, which a gate that counts warnings fails) or, worse, the uid of another file. The path
  alone resolves whenever the file is where it says.
- **Keep the uids the editor wrote.** Do not strip `uid=` from an editor-saved scene: a moved
  file is then found by path only, and a path the move broke fails.
- **Two files with one header uid** make `--import` print
  `WARNING: UID duplicate detected between res://dup/b.tscn and res://dup/a.tscn.`, and the
  import goes on.
  It happens when a scene is copied as a file outside the editor.
  Give the copy a new uid (or none: delete its `uid=`) before importing; `scripts/scene_lint.py`
  flags a uid shared by two files linted together.
- **`.uid` files go into version control** beside their script or shader, as the import writes
  them. Deleting one (and `.godot/` with it) and importing again can give back the same uid;
  that is not a promise to build on, and a uid that changes sends every reference that used it to
  its path. This plugin ships no `.uid` files: its resources are copied into a project, which
  writes its own on import.
- **Moving files outside the editor:** move a scene with its header uid (a script with its
  `.uid`), re-import, and references that carry the uid resolve to the new place, as in the table
  above. A reference without a uid must be edited to the new path.

## Files the editor saved

The editor writes its own `uid=` on the header and on each `ext_resource` when it saves, and may
rewrite ids and `unique_id`. Everything above describes `ResourceSaver` output and hand-written
files; run `scripts/scene_lint.py` and `scripts/scene_tree.py` on an editor-saved file before
assuming its shape. The editor's "fix dependencies" dialog is GUI only.
