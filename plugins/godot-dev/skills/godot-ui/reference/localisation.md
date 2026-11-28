# Localisation: keys, CSV and PO, switching locale, long text

> Part of `godot-ui`. `resources/hud.gd` is the pattern for text built in code;
> `scripts/ui_probe.py --locales --pseudo` checks a scene in every locale.

## 1. Keys, not sentences

Write keys in the scene (`MENU_RESUME`, `HUD_PARCELS`) and the sentences in translation files.
Two ways a key becomes text:

| Text | How it is translated | On a locale switch |
|---|---|---|
| Set in the scene or by code as a bare key on a `Label` or `Button` | the node translates it itself (`Node.auto_translate_mode`, inherit by default); the `text` property **stays the key** | the node redraws in the new language by itself |
| Built in code (`"Parcels: %d" % n`) | `tr()` in code, then assigned | nothing happens unless the code rebuilds it |

So code that formats text must rebuild on `NOTIFICATION_TRANSLATION_CHANGED`, and switch its
labels' `auto_translate_mode` to disabled (otherwise the label also looks the finished sentence up
as a key). The notification arrives on entering the tree and again, synchronously, inside
`TranslationServer.set_locale`. `resources/hud.gd` does exactly this:

```gdscript
func _notification(what: int) -> void:
	if what == NOTIFICATION_TRANSLATION_CHANGED:
		_refresh()                                  # parcels_label.text = tr("HUD_PARCELS") % parcels
```

A key with no translation comes back from `tr()` as the key itself. Formatting it
(`"HUD_PARCELS" % 3`) prints `ERROR: String formatting error: not all arguments converted` and
leaves the raw key on screen, which is why `hud.gd` falls back to its English format when the
translation is missing or has lost its `%d`.

Plurals: `Object.tr_n` with a PO file that has `Plural-Forms` (French: `1 colis livré`,
`3 colis livrés`). CSV has no plural forms.

## 2. CSV

```
keys,en,fr
HUD_PARCELS,Parcels: %d,Colis : %d
MENU_RESUME,Resume,Reprendre
```

- The first column is the key; each other column header is a locale.
- `--import` turns `i18n/courier.csv` into `i18n/courier.en.translation` and
  `i18n/courier.fr.translation` **beside the CSV** (not under `.godot/`), and writes
  `courier.csv.import` with `importer="csv_translation"` and the params `compress`,
  `delimiter`, `unescape_keys`, `unescape_translations`.
- The project loads them from `internationalization/locale/translations` in `project.godot`:

```
[internationalization]

locale/translations=PackedStringArray("res://i18n/courier.en.translation", "res://i18n/courier.fr.translation", "res://i18n/ja.po")
```

**The first-import trap:** listing `.translation` files that the import has not written yet
prints `ERROR: Cannot open file 'res://i18n/courier.en.translation'` during that first
`--import`, and a gate that judges by `ERROR:` lines fails on it. Import once with the CSV in
place, then add the setting (or commit the generated `.translation` files).

## 3. PO

A `.po` file is loaded as it is, with no import and no `.import` file: its `Language:` header
gives the locale (`ja` above), and it goes in the same `locale/translations` list. PO is the
format for translators' tools, plurals and context (`msgctxt`). The keys can be the `msgid`s, as
with CSV.

## 4. Switching locale

```gdscript
TranslationServer.set_locale("fr")            # every auto-translating node redraws; hud.gd rebuilds
print(TranslationServer.get_loaded_locales())   # ["en", "fr", "ja"] for the files above
```

- `internationalization/locale/fallback` (default `en`) names the locale to fall back on when the
  current one has no translation of a key.
- `TranslationServer.get_locale` returns the current locale. Its first value follows the system
  language unless the command line sets one: a run with `-l en` starts in `en`.
- Save the player's choice and set it at boot, before the first scene is built.

## 5. Long text

German and French run long, CJK short and tall. Plan the layout for it:

| Tool | Use |
|---|---|
| `Label.autowrap_mode` (`TextServer.AUTOWRAP_WORD_SMART`) | wrap at the label's width; a 62-character sentence at 160 px gives 4 lines (`Label.get_line_count`) |
| `Label.text_overrun_behavior` | trim with an ellipsis instead of growing |
| `Label.max_lines_visible` | cap the lines, with `clip_text` |
| `Control.custom_minimum_size` | a width the container must give, so wrapping has a width |

Pseudolocalisation stretches every translated string without a translator:
`ui_probe.py --pseudo 0.4` turns on `TranslationServer.pseudolocalization_enabled` with
`internationalization/pseudolocalization/expansion_ratio` at 0.4 and checks the layout again at
every size. At ratio 0.5, `MENU_RESUME` becomes `[_Řéšüm̀é_]` and the label's minimum width
goes from 62 to 87 px. A label pushed off the screen by it fails as `OFFSCREEN`.

## 6. Failure modes

| Symptom | Cause | Check |
|---|---|---|
| The HUD stays in English after a switch | text built in code, not rebuilt on the notification | `ui_probe.py --texts` per locale |
| A key shows on screen (`MENU_DELIVER`) | missing from that locale's file | `FAIL UNTRANSLATED` |
| `ERROR: String formatting error` | a missing key formatted with `%` | the fallback in `hud.gd` |
| `ERROR: Cannot open file '...translation'` on a fresh checkout | translations listed before the first import | import first, or commit the `.translation` files |
| Boxes instead of characters | the font has no glyph for that script | `reference/themes.md` §5 |
| A button's text overflows its panel in French | a fixed-width layout | `--pseudo`, wrapping, `custom_minimum_size` |
