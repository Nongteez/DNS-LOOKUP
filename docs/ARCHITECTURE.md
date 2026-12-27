# Architecture

```text
ui  ->  app.AppContext  ->  workers  ->  services  ->  analysis, storage, core, platform  ->  models
```

DNS resolution and analysis are separate:

```text
Profile -> Run NSLookup -> stored DNS results -> analysis modules -> analysis sessions -> reports
```

Nothing below `ui` imports it, except the entry point `main.py`, which builds the window. Widgets never
run SQL or start processes. The UI also uses models and helpers from `core`, `platform`, `services` and
`workers` directly.

`core` uses `platform` to run commands; `platform` imports no other package of the application.
`tests/unit/test_design.py` checks these directions. Qt is needed
outside the UI only for threads and signals (`workers`), the lock file (`services.storage_service`) and
the Desktop folder (`platform.desktop_path`).

| Package | Responsibility |
|---|---|
| `models` | Plain dataclasses and enums; `resolver.py` holds the built-in DNS servers |
| `core` | Validation, subnet matching, parsing, rate limiting, one lookup attempt |
| `platform` | Processes, `nslookup` location, macOS scoped DNS, Desktop folder |
| `analysis` | Modules that judge stored results: declarations, rules, engines, registry. No Qt, storage or processes |
| `storage` | SQLite connection, migrations, repositories, folder layout |
| `services` | Profiles, history, analyses and their configurations, custom resolvers, lookups with retries, import, reports, export, settings, storage location |
| `workers` | Inspection controller and background tasks |
| `ui` | Tokens, components, table models, dialogs, pages, and `analysis_views` for the tabs of the results |

## One inspection

1. `InspectionController.start` validates the profile. If a public DNS server is involved and the user
   has not confirmed, it raises `ConfirmationRequired`. Otherwise it stores a snapshot and all rows as
   pending: one row per domain and DNS server, ordered by domain and then by server.
2. Up to ten `QRunnable` workers take rows from one queue and share one `RateLimiter`.
3. Each result is written to the database, then sent to the UI thread by a queued signal.
4. The last worker closes the session. Only the UI thread changes the controller's state.

If the application stops during a run, the next start marks the session as interrupted and keeps the
finished results.

## Analysis modules

| Module | ID | Rules |
|---|---|---|
| Internal WAF | `internal_waf` | Addresses and CIDR ranges with labels |
| Cloud WAF | `radware_cwaf` (stored, never rename) | CNAME targets, patterns and chains; addresses and CIDR ranges; source and date of the data; one or more providers at once |
| DNS Comparison | `side_by_side` | None; needs two DNS servers. Calculated when shown, not stored (ADR-028) |
| Custom Analysis | `custom_cidr` | The same fields and references as Cloud WAF, manual rules, and several references at once |
| Resolver Comparison | `dns_comparison` | None; needs two DNS servers. Calculated when shown, not stored |

`AnalysisModule` declares ID, name, icon, description, note, minimum number of servers and
`requires_network`. `RuleAnalyzer` adds the configuration fields, statuses, validation and `analyze`.
From this declaration the application builds the tab (`RulesView`), the editor and import
(`RulesPanel`), storage and the reports.

`AnalysisService.apply` reads the results of a finished inspection, runs the module and stores an
analysis session: a copy of the rules, the counts and one result per lookup. It has no access to
`nslookup`; `test_design.py` checks the imports and the UI tests count the processes.

To add a module that uses rules: create a subclass of `AddressAnalyzer` or `RuleAnalyzer`, add it to
`MODULES` in `registry.py`, and add tests. Storage, UI, history and reports need no change. A module with a
different kind of view also needs a branch in `ResultsPage._create_view`.

### Providers and references

- `analysis/providers.py` holds the presets (the only place with provider data), `analyze_references` for one or
  several references, and `find_providers`, which names the providers that stored matches prove.
- To add a preset: a `ProviderPreset` with documented entries, a logo in `assets/providers`, its ID in `provider_ids` of
  the module, and a test. Its ID is stored with analyses and must never change.
- `by_provider` marks a module where the user selects providers (Cloud WAF). It gets `ProvidersPanel` instead of
  `RulesPanel`, the provider breakdown, "Not used" and counts by domain. `combine_order` decides which status wins when
  references differ (ADR-032).
- `analysis/provider_statistics.py` counts domains and providers of an analysis and decides what is "Not used". The cards,
  the breakdown, the table, filters and reports use it. History counts "Not used" with SQL in
  `AnalysisRepository.count_not_used`; both must follow the same rule.
- The selected providers of a profile are in `settings.json` under `cloud_providers`.
- `ReferenceAnalyzer` holds the fields and rules shared by the two reference modules. A list with addresses only keeps the
  older meaning in Custom Analysis: no address gives Not Evaluated.
- `services/logo_service.py` checks, redraws and stores images; `StorageLayout.logos` is their folder. The database
  holds only their ID. Moving or copying the storage folder includes them.
- The reference modules share their profiles: `AnalysisService.configurations` returns those of both. Manual rules
  ("Not used") are one configuration per module and profile with the key `manual`, from `AnalysisService.manual`.
  `find_providers` skips a reference with this key, also in old analyses.
- `ProvidersPanel.drafts` holds edits of its two fields in memory. `prepare`, called before an analysis, checks the
  selected providers and saves the edits; an edited preset becomes a copy (ADR-033). `RulesPanel.prepare` saves no profile.
- `RulesPanel.drafts` holds unsaved edits of profiles and presets in memory. Only `save_changes` writes them. The last
  selection is in `settings.json` under `references`.
- `analysis/result_filter.py` decides what an analysis can be filtered by, from its stored rows; `FilterPanel` shows it.
  To add a category: a key per row and one line in the list of categories.
- `AnalysisSession.all_references` lists every reference of an analysis. Do not use `values` alone to show rules.

A reference is judged by what the answer holds. CNAME rules match when one name of the chain
matches. Address rules compare every address. Different outcomes give Mixed. An answer without the kind
of record that the rules need gives Insufficient Data.

## Hosts file

| Part | Responsibility |
|---|---|
| `platform/hosts_file.py` | Location, reading, permission check, file manager, external editor, start through UAC |
| `platform/hosts_writer.py` | Checked writing, the elevated helper of Windows and the script for macOS |
| `core/hosts_parser.py` | Text to entries, exact name matches, duplicates and conflicts |
| `core/hosts_document.py` | The working copy: encoding, line endings, changes of cells, unfinished rows, undo history, validation |
| `core/cell_text.py` | Cells on the clipboard, read and written as spreadsheets do |
| `core/hosts_compare.py` | Differences between two versions |
| `services/hosts_service.py` | Snapshot with explained failures, checked saving and restoring, actions, question to the system |
| `services/hosts_backups.py` | Backups: create, list, read, check, export, delete |
| `workers/hosts_monitor.py` | Compares time, size and file ID every second and reads in the background after a change |
| `ui/pages/hosts_page.py` | The page. It applies every change to the working copy |
| `ui/components/hosts_sheet.py`, `hosts_editor.py`, `hosts_history.py` | Table with cells, raw text, Backup History |
| `ui/dialogs/hosts_compare_dialog.py` | Comparison, and the question before a restore |
| `ui/components/source_comparison.py` | "Results by source" in the details of DNS Results |

- The table and the raw text change one `HostsDocument`. Unchanged lines keep their bytes. `HostsMonitor.snapshot` is always
  the saved file: Hosts Override uses it, and it never replaces unsaved changes.
- The text is the truth. Only a row whose values do not make a valid line yet is also kept as cells (`drafts`), because the
  text cannot tell an address without a name from a name without an address. The history holds both.
- The table shows changes with inserted, removed and changed rows, never with a reset, so an open field and the selection stay.
  From 200,000 characters on, changed rows are shown at once and the file is parsed in the background, without colours.
- A backup is `hosts_<time>.txt` with the exact bytes and `hosts_<time>.json` with type, origin, counts and SHA-256. Without
  the second file the backup is listed as "Not recorded". `HostsBackups.path` accepts only files directly in the folder.
- Restoring uses the same path as saving, with the bytes of the backup.
- Saving: compare the checksum with the version that was edited, back up, write in place, read again. Without write
  permission, Windows starts the application again with `--write-hosts` through UAC, and macOS runs a fixed script through
  its own dialog. `__main__.py` and `packaging/launcher.py` start the helper before Qt is loaded. It has no argument
  for a target and checks the content and the current file by checksum.
- The snapshot is compared with stored results while they are shown, so an old
  inspection shows the Hosts file of today. Nothing of it is stored or exported.
- A failed read is shown after three attempts, because editors lock or remove a file while they save. Refresh shows it at once.
- `tests/conftest.py` replaces the location and blocks started programs and the system resolver in every test.

## Direct Access

```text
inventory -> preflight plan -> DNS, normal access, each origin -> stored evidence -> assessment -> reports
```

| Part | Responsibility |
|---|---|
| `models/direct_access.py` | Applications, targets, origins, evidence, assessments, inspections |
| `core/direct_inventory.py` | Validation, duplicates, combining rows, columns of a file |
| `core/http_probe.py`, `platform/curl.py` | One request with the system's `curl`, and what its output says |
| `core/direct_assessment.py` | Conclusions from evidence. Pure functions, the only place with these rules |
| `services/direct_route.py` | `RouteJudge`: the route status, with the provider rules of Cloud WAF Analysis |
| `core/direct_filter.py` | Groups of responses, filters and counts for the results, the overview and filtered reports |
| `core/log_sections.py` | Reads a stored log back into command, output, headers, certificate and timing |
| `core/redaction.py` | Removes session values and credentials from headers, addresses and logs |
| `platform/proxy_settings.py` | Whether the system uses a proxy, for a warning |
| `services/direct_inspector.py` | `DirectPlanner` checks everything before a run, `DirectInspector` runs one application |
| `services/direct_service.py`, `storage/direct_repository.py` | Profiles, inspections, assessments, comparison |
| `services/direct_report.py`, `direct_text.py` | Content of all reports, and its words in English and Thai |
| `services/direct_xlsx.py`, `direct_pptx.py`, `pptx_file.py`, `direct_export.py` | Files |
| `workers/direct_controller.py` | Runs a plan: bounded workers, one rate limiter, progress, cancellation |
| `ui/direct/` | Page, seven tabs, dialogs |

- `DirectController.start` refuses a plan without `authorized=True`, and one that asks a public DNS server without
  `public_confirmed=True`. The UI alone is not the protection.
- `AppRow.combined` and `OriginRow.combined` join route and assessment (ADR-041). They are calculated, never stored.
- `edge_finder` in `direct_route.py` says whether a connected address belongs to a Cloud WAF, with the stored rules.
- An inspection holds a copy of its targets. Changes of the inventory never reach history, retests or reports.
- `Loaded` calculates every count that the UI and all reports show, so they cannot differ.
- An inspection also holds a copy of the provider rules it was judged with. Editing references later changes no stored route.
- `ui/direct/evidence.py` turns stored evidence into texts, `ui/direct/details.py` shows them. Neither can send a request.
- `AppRow.final` is the manual assessment, or else the automatic one. An origin that is confirmed by evidence stays visible.
- `curl` runs with `-q` as first argument, so the user's `.curlrc` cannot add a proxy or turn off the certificate check.
- `tests/unit/test_design.py` checks that nothing else can reach `curl`.
- `ui/components/sheet.py` is the table with cells for the Hosts file and the inventory.

## Details that are easy to break

- `validators.domain_from_input` is the only place that reads host names from web addresses. The editor, import,
  profiles and runs reach it through `analyze_domains`. `normalize_domain` stays strict and always has the last word.
- `validators.without_details` shortens the original input before an inspection is stored. Use it for any new place
  that keeps the input outside the profile.
- `services/storage_migration.py` copies data from before the rename: lock, copy to a temporary name, compare
  every file and row count, then rename. `main.open_storage` asks first.
- `src/waf_dns_inspector` only forwards `python -m waf_dns_inspector` to `dns_inspector` for older shortcuts.
- `APPLICATION_ID` and the lock file keep their values, so that older data and running older versions are
  recognised.
- Analysis views are built when their tab is first opened. Use `ResultsPage.view_of`.
- `AppContext.close` waits for background tasks before it closes the database.

- `nslookup` gets a third of the query timeout as its own `-timeout`, which leaves room for its retry
  before the process is stopped.
- The rate limiter waits while holding its lock. Releasing it earlier would shorten intervals.
- The first block of `nslookup` output is always the DNS server. The parser depends on this.
- `DnsConfig.of` derives single or compare from the number of servers; the user does not choose a mode.
- A domain can be looked up more than once in an inspection. `position` identifies a result; `occurrence` counts
  the lookups of a domain per server and is derived by `number_occurrences`, not stored. Group results of
  several servers or inspections by `domain_label`, never by the domain alone.
- `DnsConfig` stores whole resolvers, not only their keys, so history stays correct when a custom
  resolver changes. An empty server address means the system server; validation refuses it for others.
- A server is public because of its address, not its name. Tunnelled IPv6 forms count as public.
- Queries end with a dot, or DNS search suffixes would change the question.
- `location.json`, which remembers the storage folder, is outside that folder on purpose.

The reasons behind the design, and accepted deviations from the specification, are in
[DECISIONS.md](project-memory/DECISIONS.md).

## Security

- Processes start from an argument list without a shell. Domains and server addresses are validated
  again when the command is built, and a domain can never start with `-`.
- Only a separate program gets administrator rights: `notepad.exe` from the system directory through UAC, or `sudo nano` in
  Terminal from a fixed script. The application does not see the password.
- Domains reach a public DNS server only with `public_confirmed=True`, for every run and retry. This
  covers servers the application is told to ask. If the computer itself uses a public DNS server,
  System default uses it without a question.
- The system copy of `nslookup` is preferred over `PATH`; `curl` is used only from the system folder.
- Direct Access connects only to endpoints of the inventory, keeps no page content, and limits time, size and rate.
- SQL uses parameters. Imports have limits for file size, unpacked size, rows and columns.
- CSV cells that could be formulas get a leading apostrophe; Excel cells are stored as text.
- User text is shown as plain text, also in tooltips, where Qt would otherwise render HTML.
- Logs hold versions, counts, events and errors, not domains, addresses, profile names or lookup results. The size is
  limited to four files of 1 MB. An error before the storage folder is open replaces `startup-error.log` beside
  `location.json`.
- `--self-check` (`self_check.py`) opens the window of a package, draws the pages, reads an Excel file and closes. It
  needs `--storage-dir` and sends no DNS query. The build scripts use it.
- The database is not encrypted. Protect the folder with disk encryption if policy requires it.
