# Web builds

> Part of `godot-export`. Everything here except the preset options, the export features and the
> template file names is guidance: the skill's checks make no web build, serve none and run no
> browser.

## The preset

The template's Web preset is the single-threaded build:

```ini
[preset.3.options]

variant/extensions_support=false
variant/thread_support=false
vram_texture_compression/for_desktop=true
vram_texture_compression/for_mobile=false
html/export_icon=true
progressive_web_app/enabled=false
```

Its export features are `web`, `nothreads`, `web_noextensions` and `wasm32`, and the templates it
asks for are `web_nothreads_debug.zip` and `web_nothreads_release.zip`. `variant/thread_support`
and `variant/extensions_support` pick other template variants; the engine names the ones it wants
(`export_check.py templates . --preset Web`).

## Threads and headers (guidance)

- A threaded web build needs the browser's SharedArrayBuffer, which browsers give only to a
  cross-origin isolated page: the server sends `Cross-Origin-Opener-Policy: same-origin` and
  `Cross-Origin-Embedder-Policy: require-corp`. Many static hosts cannot set headers; the
  single-threaded build avoids the requirement, which is why the template uses it.
- `progressive_web_app/ensure_cross_origin_isolation_headers` asks the PWA service worker to add
  those headers where the host does not.
- Audio and some timing behave differently on the single-threaded build; test the game in the
  browsers it targets.

## Serving and testing (guidance)

- Opening `index.html` from the file system does not work in browsers; serve the folder over
  HTTP(S). A local server that sets the two headers above is needed for a threaded build.
- The export is several files (`index.html`, `.js`, `.wasm`, `.pck` and icons); upload the folder
  as one unit, and make the host serve `.wasm` as `application/wasm`.
- The game's own logic can be checked headless before any web export: `--export-pack` of the Web
  preset gives a pack whose content is the web build's (`export_check.py pack . --preset Web`),
  and its features show the `web` tag, though the pack still runs on the desktop editor binary.

## Renderer

A web build runs the compatibility renderer: `rendering/renderer/rendering_method.web` defaults to
`gl_compatibility` (`godot-new-project` → `reference/settings.md`). A shader or effect that needs
Forward+ will not look the same; look at the build in a browser.
