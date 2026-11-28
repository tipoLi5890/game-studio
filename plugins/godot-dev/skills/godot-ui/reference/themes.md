# Themes and fonts

> Part of `godot-ui`. The starting theme is `templates/courier_theme.tres`.

## 1. One theme, set high

A `Theme` holds styles per control type: colours, constants, fonts, font sizes, icons and
style boxes. Set it once on the UI's root `Control` (`Control.theme`) or project-wide with
`gui/theme/custom` in `project.godot`; every control below inherits it. A control asks for an item
(`Control.get_theme_font_size`, `Control.get_theme_color`, `Control.get_theme_stylebox`) and gets
the first match from: its own `theme_override_*` entry, the nearest theme up its parents, the
project theme, then the engine default.

On the courier HUD, a `Label` with the HudLabel variation reads font size 26 and outline 6 from
the variation; a `Button` with no font size of its own reads the theme's `default_font_size`,
22; after `add_theme_font_size_override("font_size", 40)` the label reads 40.

## 2. The text format

The theme as a `.tres` is a list of `Type/kind/name` keys (written by `ResourceSaver`, then
hand-trimmed for the template):

```
[resource]
default_font_size = 22
Button/styles/normal = SubResource("button_normal")
Button/styles/focus = SubResource("button_focus")
Button/colors/font_focus_color = Color(1, 0.86, 0.45, 1)
HudLabel/base_type = &"Label"
HudLabel/font_sizes/font_size = 26
HudLabel/constants/outline_size = 6
VBoxContainer/constants/separation = 12
```

Kinds are `colors`, `constants`, `fonts`, `font_sizes`, `icons`, `styles`; `base_type` makes a
type variation.

## 3. Type variations instead of overrides

A type variation (HudLabel, based on `Label`) is a named style a control opts into with
`Control.theme_type_variation`. Prefer it to per-node `theme_override_*` entries: twenty HUD
labels with an outline override are twenty places to change; one variation is one. Keep
overrides for one-offs (a margin on one `MarginContainer`).

## 4. Focus must be visible

A gamepad player needs to see where focus is. The courier theme draws a 3 px border in an accent colour (`Button/styles/focus`, no fill, so it lays
over the normal style) and a focus font colour. Check it in a windowed run on a TV-sized window:
style boxes are drawn, which a headless run cannot show.

## 5. Fonts and fallbacks

| Resource | What it is |
|---|---|
| `FontFile` | an imported font file (`.ttf`, `.otf`) in the project, shipped with the game |
| `SystemFont` | a font looked up by name on the player's machine at run time (`SystemFont.font_names`) |
| `FontVariation` | a font with a different weight, slant or spacing |
| `Font.fallbacks` | fonts tried in order for a character the main font does not have |

The engine's default font (`ThemeDB.fallback_font`) has no CJK characters (`Font.has_char`
false for 荷), and it has no fallbacks. A `SystemFont` naming a macOS CJK family finds one on
macOS; what it finds on Windows, Linux, consoles, phones and the web depends on what each machine
has installed, and a font missing on the player's machine shows boxes. So for Chinese, Japanese or
Korean text, **ship the font**: a `FontFile` of a CJK font in the project, set as the theme's
default font or as a fallback of the Latin font.

Check coverage headless before a translation ships, from a `-s` script:

```gdscript
func missing_glyphs(font: Font, text: String) -> PackedStringArray:
	var out: PackedStringArray = []
	for i in text.length():
		var c := text.unicode_at(i)
		if c > 32 and not font.has_char(c):
			out.append(text[i])
	return out
```

Run it over every message of every translation with the font the theme gives a `Label`
(`label.get_theme_font("font")`); a non-empty result is a box on screen.

## 6. Size and scale

- One `default_font_size` and two or three variations (body, HUD, title) beat a size per node.
- With stretch mode `canvas_items` the UI is laid out at the base size and drawn scaled, so font
  sizes are in base-size pixels. How sharp the scaled text looks is a rendering matter: check it
  in a windowed run.
- A UI scale option for players: `Window.content_scale_factor` on the root window, or
  `display/window/stretch/scale`; re-run `ui_probe.py` at the largest factor offered.
