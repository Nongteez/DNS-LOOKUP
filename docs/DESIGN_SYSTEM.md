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
| Size | Icon 16, control 32, table row 34, sidebar 212, popover 440, logo 24 in cells, 32 in lists and details, 76 in the dialog |

## Status

Every status has an icon, a word and a colour. A DNS status and an analysis status are never mixed in one
column.

| Status | Icon | Token |
|---|---|---|
| Matched | circle-check | `success` |
| Not Matched | circle-x | `danger` |
| Mixed | triangle-alert | `warning` |
| Resolved | circle-check | `success` |
| Unresolved | circle-question-mark | `warning` |
| Error | circle-alert | `error`, a deeper red so the bar can tell it from Not Matched |
| Not Evaluated | circle-minus | `neutral` |
| Insufficient Data | circle-dashed | `info` |
| Identical (comparison) | circle-check | `success` |
| Different (comparison) | git-compare-arrows | `warning`. Values that differ have the same colour |
| Insufficient Data (comparison) | circle-dashed | `neutral` |
| Hosts entry: Active / Commented / Invalid / Incomplete | circle-check / circle-minus / circle-alert / circle-dashed | `success` / `neutral` / `error` / `info` |
| Hosts comparison: Added / Removed / Modified / Enabled / Disabled | plus / trash-2 / pencil / circle-check / circle-minus | `success` / `danger` / `warning` / `success` / `neutral`, with the soft colour behind the row |
| Backup: Verified / Changed / Not recorded / Unreadable | circle-check / triangle-alert / circle-question-mark / circle-alert | `success` / `warning` / `neutral` / `error` |
| Unsaved changes (Hosts File) | pencil | `warning` |
| Hosts Override | file-text | `info`: worth knowing, not a problem |
| Direct Access: Direct Access Confirmed | circle-alert | `error` |
| Direct Access: HTTP Response Observed, Review Required | globe, triangle-alert | `warning` |
| Direct Access: Unreachable | circle-minus | `info`. Never green: no connection is no proof of protection |
| Direct Access: Inconclusive, Not Tested | circle-question-mark, circle-dashed | `neutral` |
| Route: Routed / Other Provider / Not Routed | circle-check / arrow-left-right / circle-x | `success` / `warning` / `danger` |
| Route: Unverified / DNS Failed / Not Tested | circle-question-mark / circle-alert / circle-dashed | `neutral` / `error` / `neutral` |
| HTTP response: 2xx / 3xx / 4xx / 5xx | circle-check / arrow-left-right / triangle-alert / circle-x | `success` / `info` / `warning` / `danger`. Colours of the protocol, never a judgement |
| No response: Timeout, Refused, Cancelled, Not Tested / TLS Failed / DNS Failed | clock, circle-minus, … | `neutral` / `warning` / `error` |
| Pending / Running / Cancelled | clock / loader-circle / ban | `text_muted` / `info` / `text_muted` |

## Components

| Component | Notes |
|---|---|
| `Button` | Variants: default, primary, danger, ghost, link, tab, subtab, nav, segment. Icon-only needs a tooltip |
| `Banner`, `Toast`, `EmptyState` | Inline message, short confirmation, empty page with next step |
| `OptionFrame` | Base of a card or row with a check box: click, focus ring and highlight |
| `ResolverSelector` | One bordered row per resolver with a check box. The whole row can be clicked |
| `FileDropArea` | Dashed, as high as a button, beside the import button. Highlighted only for one supported file |
| `CountChips` (`Chip`) | Small bordered counts for the state of an input. Results use `SummaryCards` |
| `CommandPreview` | Commands in the look of a terminal, with Copy. Read-only |
| `LineEditor` | Line numbers, marked lines, file drop |
| `TabBar` | Page tabs with an underline. `secondary` tabs are smaller, filled and have an icon. When they do not fit, the icons go; names are never cut |
| `SummaryCards` (`Metric`) | One bordered card per count, and a bar. See "Results tabs" |
| `InspectionStatusRow` | State of the inspection, controls of the open tab, Inspection Details button |
| `DetailsPopover` | Groups of facts under a button. Closes with Esc or a click outside; can be copied |
| `ValueText`, `add_facts` | Values that wrap anywhere and can be selected. Use them, not a label, for domains, addresses, CNAMEs and rules: a label cuts off long names |
| `RulesView`, `RulesPanel` | Results of an analysis on the left; its rules and the primary action on the right. Details replace the rules while they are open |
| `LogoImages`, `ProviderLogo` | A provider logo in a white circle with a thin border, in both themes. The logo is scaled to fit with free space, never cut or recoloured. Without a logo: the `cloud` icon |
| `LogoCells` | Table cells with logos only, or logos and names in Cloud WAF. "Not used" has the `minus` icon. "—" without a provider, "+2" when not all fit. Names are in the tooltip, the accessible text and the copied row |
| `ReferenceSelector` | "Not used" with a `minus` icon, then thin lines between the sections with the headings Built-in Presets and Custom Profiles, logo, name and a check mark for the selected one |
| `ProvidersPanel` | Cloud WAF: a row with check box, logo, name, number of rules and settings button for each provider, two fields with the rules of the highlighted provider, the number selected, and Apply. The check box selects for the analysis, the rest of the row for editing. The fields are 100 px high and scroll inside; 16 px separate the sections, 6 px (`Space.LABEL`) a label and its field. When height is short the list scrolls and the fields shrink to two lines, then list and fields scroll together |
| `ResolverStrip` | DNS Comparison: a card with check box, logo, name, address and reported server for each resolver. All of it can be clicked. The last two selected are locked, with the reason in the tooltip. The logo comes from `resolver_logo`, like in `ResolverSelector` |
| `ProviderBreakdown` | Below the cards of Cloud WAF: logo, name, domains and share of each selected provider, then "Not used". Two rows at most, then it scrolls |
| `FilterPanel` | Filter menu of an analysis: check boxes in sections, with status icons or logos. Stays open while selecting, scrolls, and ends with "Show all" |
| `ReferenceDialog` | Create or edit a reference profile, with a logo preview |
| `DataTable` | Row selection, Enter to open, hovered row marked |
| `CellSheet` | The base of `HostsSheet` and the Direct Access inventory: cells, ranges, clipboard |
| `HostsSheet` | A `DataTable` with cells instead of rows: editing, ranges, clipboard. The current cell has a `focus` outline, a wrong cell `danger_soft`. It is as high as its rows, with Add Entry below |
| `HostsEditor` | A `LineEditor` for the Hosts file: address `info`, hostnames `success`, comments `text_muted`, found text `warning_soft` |
| `HostsHistory` | Backups with filters on the left (40 %), the content of the selected one on the right (60 %), with a movable divider. A narrow list leaves out Mappings; a low preview hides the details until the information button is pressed |
| `DiffView` | Two versions side by side in one table. The headings name the versions |
| `PinnedTable` | A `DataTable` whose first column stays visible while the others scroll sideways |
| `ResolverStrip` | DNS servers of an inspection: configured and reported address. Scrolls sideways |
| `ComparisonDetails` | Records of one domain, one column per DNS server. Differences have a soft amber background and an icon |
| `SourceComparison` | "Results by source" in the details of DNS Results: Hosts file, system resolution, then each DNS server. Its Hosts Override mark is beside the status |
| `RawOutput` | Unchanged `nslookup` output with a copy button |
| `ElidedLabel` | Ellipsis and full text as tooltip |
| `Dialog` | Title, text, content, buttons. Cancel is the default for destructive actions |

## Configuration page

- Left: heading, import row, editor, counts, line, options and actions, number ready to inspect. The editor takes
  all free height. Right: resolvers, command preview, execution settings with the overview; this column scrolls.
- **Counts:** a total is neutral, a problem uses `warning` or `danger`, a change that is no
  problem `info`, a zero is muted. They follow every change
  at once; lists over 2,000 lines wait for a pause in typing.
- **Selected rows:** `selected` background, stronger border and the check mark, so never only a colour.
- **Terminal:** dark in both themes, with the `terminal_*` tokens. Use them only there. Names of servers are
  comments (`REM`, `#`), prompts are muted, and neither is copied. No imitated window buttons.
- **Derived values** such as the mode and planned lookups are text, not controls.
- **Review issues** opens `ReviewDialog`, a table of line, original input, normalized domain and status.
- An option that changes what a run does, such as Remove duplicates or Automatically normalize URLs, never edits what the user typed.

## Results tabs

Every tab has the same order: status row, summary cards, toolbar, table, details or rules on the right.
Cards and toolbar keep their place when the tab changes. Use the shared parts for a new module:

```python
self.metrics = SummaryCards(
    [Metric("Total Domains", "globe"), Metric("Matched", "circle-check", "success")]
)
self.metrics.set_values(values, parts, total)
layout.addLayout(self._toolbar("Search domain or IP", *actions))  # from ResultsView


def details_facts(self) -> list[FactGroup]: ...  # its part of Inspection Details
```

- **Cards:** icon and number, name below, neutral background. Colour comes from the status styles in
  `ui/status_style.py`. A zero is muted. Totals have no colour. Cards wrap into even rows.
- **Bar:** only counts that exclude each other, so never "Completed".
- **Status row:** `inspection_status()` names the recorded state: running, paused, completed, cancelled,
  partially completed (the application closed during the run and finished lookups were kept) or interrupted.
- **Inspection Details:** built by `ui/inspection_facts.py`. The requested and the reported DNS server are
  separate lines. A value that was not recorded says so and is never estimated.
- **Toolbar:** search, Filter, number shown; on the right the actions of the tab, and Export last.
- **Filter button:** "Filter", the name of the only option, "2 statuses" or "3 filters". Options of one section are
  alternatives; sections apply together and with the search. A section that cannot hide a row is left out.

## Analysis tabs

- The first tab holds the DNS results; the others follow the module registry. No tab for a module that does not
  exist.
- The page header keeps the only button that starts lookups. Apply buttons say in their tooltip that no
  DNS query is sent.
- An analysis without a result shows an empty state that names the next step, never zeros.
- The Provider column follows the domain. It shows a logo only when a stored match proves it, never from the selected
  reference alone. Manual rules never have a logo. A logo is no status and does not say that a site is protected.
- Every analysis shows the module's note about what the result does not prove.

## Direct Access

- The list of profiles and the page of one profile look like Profiles and its results. Tabs: Configuration, Overview, Results,
  Retest, Raw Logs, History, Reports. The button that sends requests is always in the header.
- The overview starts with the combined result: bars on the left, and on the right the exposed applications by provider with
  Show Applications and Export. The combined result uses the icons and colours of the assessment or the route, and is never green.
- Below them it has one row of cards for the route, the provider breakdown of Cloud WAF Analysis, and bars for responses and
  assessments. Applications and origins are always named apart. Cards, providers and bars open the results with that filter.
- Provider logos are drawn by `paint_logos` in tables and `ProviderLogo` elsewhere, in the sizes of Cloud WAF Analysis.
- Details have a tab for each tool, with Parsed Result and Raw Output. The origin selector is shown where an origin matters.
- `TabBar(tight=True)` lets tabs without icons give up space in a narrow panel.
- Beside open details the results table shows only the columns that the details do not repeat.
- Raw Logs follow the pattern of Backup History: list on the left, content on the right.

## Brand

- Name: DNS Inspector. Tagline: DNS Lookup & Network Analysis. Both come from `dns_inspector/__init__.py`.
- Application icon: a magnifying glass over a name (green node) that resolves to addresses (white nodes).
  No shield. The small drawing has two address nodes.
- The `shield` icon belongs to the Internal WAF module only.

## Accessibility

Text and status colours reach 4.5:1 on every surface, including hovered and selected rows; the edges of
fields and the focus colour reach 3:1. `tests/unit/test_design.py` calculates this for both palettes, so
change a colour there first.

Messages (`Toast`) lie above the page, centred in the window and 24 px (`Space.XL`) from its bottom edge. They
close after 5 seconds or with their X button; a new message replaces the old one and starts the time again. Lists and
number fields ignore the mouse wheel, so scrolling cannot change a setting. On macOS the commands in
`ui/commands.py` form the native menu bar; on Windows they are shortcuts.

Every control is reachable with Tab and has a visible focus state and an accessible name. The theme
follows the system, including the title bar. Icons are drawn at three times their size for high-DPI
displays.

Render all pages for review with `python scripts/screenshots.py OUTPUT_FOLDER`. Set
`QT_SCALE_FACTOR=1.5` to see them scaled.
