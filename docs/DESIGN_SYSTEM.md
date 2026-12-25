# Design system

All values live in `ui/themes/tokens.py`; `stylesheet.py` turns them into QSS. Pages contain no
colours or font sizes.

## Principles

Neutral surfaces, thin borders, no shadows or gradients. Colour is reserved for status. The primary
button is neutral so that it never competes with a status.

## Tokens

| Group | Values |
|---|---|
| Colour | `LIGHT` and `DARK` palettes with the same names |
| Type | Caption 12, body 13, section 14, title 19; monospace for domains and raw output |
| Space | 4, 8, 12, 16, 24 |
| Radius | 4, 6, 8 |
| Size | Icon 16, control 32, table row 34, sidebar 212 |

## Status

Every status has an icon, a word and a colour.

| Status | Icon | Token |
|---|---|---|
| Matched | circle-check | `success` |
| Not Matched | circle-x | `danger` |
| Mixed | triangle-alert | `warning` |
| Unresolved | circle-question-mark | `neutral` |
| Error | circle-alert | `error`, a deeper red so the bar can tell it from Not Matched |
| Pending / Running / Cancelled | clock / loader-circle / ban | `text_muted` / `info` / `text_muted` |

## Components

| Component | Notes |
|---|---|
| `Button` | Variants: default, primary, danger, ghost, link, tab, nav. Icon-only needs a tooltip |
| `Banner`, `Toast`, `EmptyState` | Inline message, short confirmation, empty page with next step |
| `LineEditor` | Line numbers, marked lines, file drop |
| `DataTable` | Row selection, Enter to open |
| `ElidedLabel` | Ellipsis and full text as tooltip |
| `Dialog` | Title, text, content, buttons. Cancel is the default for destructive actions |

## Accessibility

Every control is reachable with Tab and has a visible focus state and an accessible name. The theme
follows the system, including the title bar. Icons are drawn at three times their size for high-DPI
displays.

Render all pages for review with `python scripts/screenshots.py OUTPUT_FOLDER`.
