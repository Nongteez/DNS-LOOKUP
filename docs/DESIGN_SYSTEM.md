# Design system

All values live in `ui/themes/tokens.py`; `stylesheet.py` turns them into QSS. Pages contain no
colours or font sizes.

## Principles

Neutral surfaces, thin borders, no shadows or gradients. Colour is reserved for status. The primary
button is neutral so that it never competes with a status.

## Tokens

| Group | Values |
|---|---|
| Colour | `LIGHT` and `DARK` palettes with the same names. `border_control` marks editable fields |
| Type | Caption 12, body 13, section 14, title 19; monospace for domains and raw output |
| Space | 4, 8, 12, 16, 24 |
| Radius | 4, 6, 8 |
| Size | Icon 16, control 32, table row 34, sidebar 212 |

## Status

Every status has an icon, a word and a colour. A DNS status and an analysis status are never mixed in one
column.

| Status | Icon | Token |
|---|---|---|
| Matched | circle-check | `success` |
| Not Matched | circle-x | `danger` |
| Mixed | triangle-alert | `warning` |
| Resolved | circle-check | `success` |
| Unresolved | circle-question-mark | `neutral` |
| Error | circle-alert | `error`, a deeper red so the bar can tell it from Not Matched |
| Not Evaluated | circle-minus | `neutral` |
| Insufficient Data | circle-dashed | `info` |
| Pending / Running / Cancelled | clock / loader-circle / ban | `text_muted` / `info` / `text_muted` |

## Components

| Component | Notes |
|---|---|
| `Button` | Variants: default, primary, danger, ghost, link, tab, subtab, nav, segment. Icon-only needs a tooltip |
| `Banner`, `Toast`, `EmptyState` | Inline message, short confirmation, empty page with next step |
| `ResolverSelector` | Single or compare mode, server address, warning for public servers |
| `LineEditor` | Line numbers, marked lines, file drop |
| `TabBar` | Page tabs with an underline. `secondary` tabs are smaller, filled and have an icon |
| `MetricStrip` | Numbers with names and a distribution bar, without cards. Uses two rows when space is short |
| `RulesView`, `RulesPanel` | Results of an analysis on the left; its rules and the primary action on the right. Details replace the rules while they are open |
| `DataTable` | Row selection, Enter to open |
| `ElidedLabel` | Ellipsis and full text as tooltip |
| `Dialog` | Title, text, content, buttons. Cancel is the default for destructive actions |

## Analysis tabs

- The first tab holds the DNS results; the others follow the module registry. No tab for a module that does not
  exist.
- The page header keeps the only button that starts lookups. Apply buttons say in their tooltip that no
  DNS query is sent.
- An analysis without a result shows an empty state that names the next step, never zeros.
- Every analysis shows the module's note about what the result does not prove.

## Brand

- Name: DNS Inspector. Tagline: DNS Lookup & Network Analysis. Both come from `dns_inspector/__init__.py`.
- Application icon: a magnifying glass over a name (green node) that resolves to addresses (white nodes).
  No shield. The small drawing has two address nodes.
- The `shield` icon belongs to the Internal WAF module only.

## Accessibility

Text and status colours reach 4.5:1 on every surface, including hovered and selected rows; the edges of
fields and the focus colour reach 3:1. `tests/unit/test_design.py` calculates this for both palettes, so
change a colour there first.

Messages (`Toast`) appear in the title row, the one place without controls on every page. Lists and
number fields ignore the mouse wheel, so scrolling cannot change a setting. On macOS the commands in
`ui/commands.py` form the native menu bar; on Windows they are shortcuts.

Every control is reachable with Tab and has a visible focus state and an accessible name. The theme
follows the system, including the title bar. Icons are drawn at three times their size for high-DPI
displays.

Render all pages for review with `python scripts/screenshots.py OUTPUT_FOLDER`. Set
`QT_SCALE_FACTOR=1.5` to see them scaled.
