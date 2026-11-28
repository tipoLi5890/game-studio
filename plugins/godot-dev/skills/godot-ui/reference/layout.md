# Layout: anchors, containers, the HUD, scaling and focus

> Part of `godot-ui`. The probe that checks all of it headless is `scripts/ui_probe.py`.

## 1. Anchors, offsets and grow direction

A `Control` outside a container is placed by four anchors (fractions of the parent's rect) and
four offsets (pixels from those anchors). `Control.set_anchors_and_offsets_preset` sets both from
the control's **current** size, which is the trap:

```gdscript
var menu := VBoxContainer.new()
menu.set_anchors_and_offsets_preset(Control.PRESET_CENTER)   # size is 0 here: offsets all 0
# ... buttons added afterwards: the box grows right and down from the centre point
menu.grow_horizontal = Control.GROW_DIRECTION_BOTH            # grow about the anchor instead
menu.grow_vertical = Control.GROW_DIRECTION_BOTH
```

A three-button box centred this way at 1152 x 648 has its top-left corner at the centre,
(576, 324); with both grow directions set to both it sits at (541, 273.5), centred. Code
that applies a preset sets the grow directions too. For a full-screen menu, a `CenterContainer`
with the full-rect preset avoids the question.

| Want | Anchors | Grow |
|---|---|---|
| Fill the parent | `PRESET_FULL_RECT` | both, both |
| Stick to the top-right corner | `PRESET_TOP_RIGHT` | `GROW_DIRECTION_BEGIN` horizontally (grow leftwards) |
| A bar along the bottom | `PRESET_BOTTOM_WIDE` | both horizontally, `GROW_DIRECTION_BEGIN` vertically |
| Centred | `PRESET_CENTER` | both, both |

## 2. Containers

A container lays out its children and ignores their anchors (`layout_mode = 2` in the scene
text). Each child says how it wants space with `Control.size_flags_horizontal` and
`Control.size_flags_vertical` (`SIZE_FILL`, `SIZE_EXPAND`, `SIZE_EXPAND_FILL`, `SIZE_SHRINK_BEGIN`,
`SIZE_SHRINK_CENTER`, `SIZE_SHRINK_END`) and its least size with `Control.custom_minimum_size`.

| Container | Use |
|---|---|
| `MarginContainer` | the safe margin round a HUD: `theme_override_constants/margin_*` |
| `HBoxContainer` · `VBoxContainer` | rows and columns; a `Control` with `SIZE_EXPAND_FILL` between two labels pushes them to the ends |
| `GridContainer` | inventory and level grids, `GridContainer.columns` |
| `CenterContainer` | a menu in the middle of the screen at any size |
| `PanelContainer` | a box with the theme's panel style behind its child |
| `ScrollContainer` | long lists; its children may leave the screen by design |

The courier HUD (`templates/courier_hud.tscn`) is: a full-rect `Control` (the script's root) >
`MarginContainer` (full rect, 24 px sides) > `HBoxContainer` > parcels label, an expanding spacer,
timer label. At 1152 x 648 and at 1600 x 600 (aspect `expand`, so 1728 x 648 visible), the
timer's right edge sits 24 px from the visible edge both times.

## 3. The HUD layer

Put the HUD under a `CanvasLayer`: a `Camera2D` moves the world's canvas, not the layer, so the
HUD stays put while the courier runs (with the camera at (500, 300), a label in the layer
stays at screen (0, 0) while a label in the world moves to (76, 24)). Full-screen roots that only lay things out get
`mouse_filter = MOUSE_FILTER_IGNORE` (2), so pointer input passes through to the game; buttons keep
the default `MOUSE_FILTER_STOP`. Pausing the game while the menu works is `godot-scene-flow`'s
(the menu's nodes need a process mode that runs while paused).

## 4. Content scaling

`project.godot`, `[display]`:

| Setting | Values | Effect |
|---|---|---|
| `window/size/viewport_width`, `window/size/viewport_height` | the base size (1152 x 648 by default) | what the layout is designed at |
| `window/stretch/mode` | `disabled` · `canvas_items` · `viewport` | disabled: the visible area is the window, in pixels; canvas_items: UI and 2D are laid out at the base size and drawn scaled; viewport: rendered at the base size and the image scaled (pixel art) |
| `window/stretch/aspect` | `keep` · `expand` · `keep_width` · `keep_height` · `ignore` | what happens when the window's aspect differs from the base |
| `window/stretch/scale` | a factor | a UI scale on top |
| `window/stretch/scale_mode` | `fractional` · `integer` | integer: whole-number scale steps only |

Headless, with the root window resized from a script through `Window.size`:

- `disabled`: the visible rect is the window itself, so a headless run sees **64 x 64**, the
  headless window's size, unless the script sets a size. Set one before judging any layout.
- `canvas_items` with `keep`: the visible rect stays 1152 x 648 at every window size.
- `canvas_items` with `expand`: a 1600 x 600 window gives 1728 x 648 (wider), a 64 x 64 one
  1152 x 1152 (taller); anchored controls follow the new edges.

So the choice for a game UI is usually `canvas_items` with `expand`: the layout keeps its
proportions, and the HUD reaches the edges of a wide or tall screen. Test at least the base size,
an ultra-wide and a portrait size with `ui_probe.py --sizes`.

## 5. Focus for gamepads and keyboards

The GUI navigates with the built-in actions `ui_up`, `ui_down`, `ui_left`, `ui_right`,
`ui_focus_next` (Tab) and `ui_focus_prev`, and only between controls whose `Control.focus_mode`
is not `FOCUS_NONE`. With events pushed through `Viewport.push_input` (handled at once):

- In a plain `VBoxContainer`, `ui_down` stops at the last button; Tab order
  (`Control.find_next_valid_focus`) wraps to the first.
- A control with `focus_mode` none is skipped.
- A neighbour path pointing at a hidden control does not move focus at all.
- A neighbour path pointing at the control itself keeps focus there: a trap with no exit.
- A disabled `Button` can still take focus with `grab_focus`.
- Nothing is focused until code calls `Control.grab_focus`, and `ui_down` with nothing focused
  focuses nothing: a menu opened without a `grab_focus` is dead to a gamepad.

`resources/menu_focus.gd`, on the menu's container, sets every item's `focus_neighbor_*`,
`focus_next` and `focus_previous` in list (or grid) order with wrap-around, leaves disabled
buttons out, grabs focus for the first item (or the last one focused) each time the menu becomes
visible, and rewires when children change. Its `grid_columns` is -1 by default: a
`VBoxContainer` is a list, an `HBoxContainer` a row, a `GridContainer` uses its own columns.

```gdscript
# after enabling "Continue" once a save exists
$PauseMenu/Panel/Menu/Continue.disabled = false
$PauseMenu/Panel/Menu.rewire()
```

## 6. Checking a UI headless

```bash
python3 scripts/ui_probe.py --project game --scene res://ui/courier_hud.tscn \
    --show HudRoot/PauseMenu --sizes 1152x648,2560x1080,720x1280 --locales en,fr,ja --pseudo 0.4
```

It fails (exit 2) on a visible control that leaves the visible rect at any size, a focusable
control that no `ui_*` action reaches from the start (it walks the whole focus graph), an action
that leaves nothing focused, a `KEY_LIKE_THIS` text that a locale does not translate, and any
`ERROR:` or `SCRIPT ERROR:` the scene prints. It cannot judge how the UI looks: contrast, font
rendering and overlap of drawn pixels need a windowed run and a person.

## 7. Failure modes

| Symptom | Cause | Check |
|---|---|---|
| A centred menu sits right of and below the centre | an anchor preset applied at size 0 without grow both | the rect, `--rects` |
| The HUD hugs the middle of a wide screen | stretch aspect `keep` | `--sizes` with an ultra-wide size |
| Everything is off screen in a headless test | stretch `disabled` and the 64 x 64 headless window | set the size first |
| The pad does nothing in the menu | no `grab_focus` when it opens | `FOCUS start` line, `menu_focus.gd` |
| Focus stops at the bottom, or never reaches a button | no wrap; a neighbour pointing at itself or at a hidden control | `FOCUS_UNREACHABLE`, `FOCUS_ORDER` |
| Clicks on the game are swallowed | a full-rect `Control` with `MOUSE_FILTER_STOP` over the world | the root's `mouse_filter` |
| The HUD scrolls with the camera | the HUD is not under a `CanvasLayer` | the scene tree |
