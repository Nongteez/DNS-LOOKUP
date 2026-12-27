# Requirements

The source of truth for what the application must do. It is based on the owner's specification of
2026-12-25. Status and evidence are in [PROGRESS.md](project-memory/PROGRESS.md).

IDs are permanent: never renumber or reuse one. Only the owner approves requirements; new ideas go
under [Proposed](#proposed-not-approved).

## Functional requirements

### Profiles

| ID | Requirement |
|---|---|
| PROF-01 | Create, open, rename, duplicate, delete, search and sort profiles |
| PROF-02 | Show domain count, last inspection date and summary for each profile |
| PROF-03 | Reject empty names and handle duplicates; confirm before deleting |
| PROF-04 | Open the configuration directly after a profile is created |

### Domain input

| ID | Requirement |
|---|---|
| IMP-01 | Paste domains, one per line, without separators |
| IMP-02 | Import `.xlsx`, `.csv` and `.txt` by file selection or drag and drop |
| IMP-03 | Choose worksheet and column, with or without a header, with a preview |
| IMP-04 | Trim, normalise, count and detect duplicates (ignoring case) and invalid entries |
| IMP-05 | Keep the original text; never drop invalid entries silently |
| IMP-06 | "Remove duplicates" per profile, on by default. On: one lookup per different domain and server. Off: one per valid line and server, in the original order. The text is never changed |
| IMP-07 | Repeated lookups of a domain stay separate in results, comparison, retry, history and exports |
| IMP-08 | "Automatically normalize URLs" per profile, on by default: the host name of an HTTP or HTTPS address, with or without port, path, query and fragment, is looked up. Off: such lines are invalid. The text is never changed and no address is opened |
| IMP-09 | Unclear addresses are refused: other schemes, user names, malformed hosts or ports, IP addresses |
| IMP-10 | Count and review lines whose looked-up name differs from the text |
| IMP-11 | Paths, queries, fragments and credentials never reach nslookup, results, exports or logs |

### WAF subnets

Changed by the owner on 2026-12-25: subnets belong to the Internal WAF analysis, not to the lookup.

| ID | Requirement |
|---|---|
| SUB-01 | Accept several IPv4 and IPv6 ranges and single addresses, with optional labels, in saved configurations |
| SUB-02 | Validate before an analysis is applied and detect duplicates |
| SUB-03 | Match with `ipaddress`, never by text prefix |
| SUB-04 | Classify as Matched, Not Matched, Mixed or Not Evaluated |
| SUB-05 | State that a match does not prove WAF traffic; never claim protection or bypass |
| SUB-06 | Superseded by ANA-01: a lookup never needs subnets |

### Analysis

| ID | Requirement |
|---|---|
| ANA-01 | A lookup is independent of every analysis. DNS results are stored and shown without a WAF status |
| ANA-02 | An analysis reads stored results and starts no lookup, also when tabs change or rules are applied again |
| ANA-03 | One inspection has any number of analysis sessions; applying again never replaces an earlier one |
| ANA-04 | Several named configurations per module, for one profile or for all profiles |
| ANA-05 | Import rules from Excel, CSV and text, with labels |
| ANA-06 | Radware Cloud WAF: rules for CNAME targets, patterns, chains and addresses; record source and date of the reference data; ship no unverified data (extended by ANA-12) |
| ANA-07 | Not Evaluated without rules; Insufficient Data when the answer lacks what the Radware rules need |
| ANA-08 | Custom Analysis: address and CIDR rules that are independent of the other modules |
| ANA-09 | Modules are declared in an internal registry; no code is loaded from outside |
| ANA-10 | A module that needs the network must declare it and get the user's agreement |
| ANA-11 | Open, repeat, compare, export and delete analyses from history without a lookup |
| ANA-12 | Built-in references for Radware Cloud WAF, Cloudflare, AWS and Microsoft Azure, only with entries from the provider's documentation, with source and date. They cannot be changed or deleted; changes can be saved as a copy. Nothing is downloaded |
| ANA-13 | Create, edit and delete reference profiles with CNAMEs, addresses, source, date and an optional logo |
| ANA-14 | Provider column in the reference tabs: logos only, only with stored evidence, several if several match; names in tooltip, search, details and exports |
| ANA-15 | Custom Analysis compares with several references if the user selects them, and keeps their evidence apart |
| ANA-16 | Finished analyses keep provider, references and logo when a profile is changed or deleted |
| ANA-17 | Both reference tabs offer "Not used", all presets and all custom profiles; new profiles start with "Not used", earlier selections stay |
| ANA-18 | "Not used" compares with rules entered by hand. They name no provider in results, details, exports and history, whatever they contain, and are kept while another reference is selected |
| ANA-19 | A saved reference profile changes only with an explicit save; unsaved edits are not lost without a question |
| ANA-20 | Analysis tabs filter by status, provider, DNS status, match type, DNS records, DNS server and reference profile, only with values that the inspection contains. OR within a category, AND between categories and with the search |
| ANA-21 | The tab is called Cloud WAF. It compares every domain with all selected providers in one analysis and keeps rules and evidence of each provider apart. Changes ANA-06 and, for this tab, ANA-14, ANA-17 and ANA-18 |
| ANA-22 | Select providers with check boxes, remembered per profile; edit each on its own; no analysis without a selection |
| ANA-23 | Cards count unique domains. A breakdown shows domains and share of each selected provider; providers may overlap |
| ANA-24 | "Not used" for resolved domains with sufficient data and no matching provider, in breakdown, table, filter, history and exports. Never for NXDOMAIN, timeouts, errors or missing data; never a selectable provider |
| ANA-25 | Analyses of one reference or of manual rules from earlier versions stay readable |
| ANA-26 | Cloud WAF shows the CNAME patterns and the addresses of one provider in two fields below the list. A click on a provider loads its rules and never changes its check box; edits are kept when switching |
| ANA-27 | Apply Analysis checks the rules of the selected providers and saves valid edits first. Built-in data stays unchanged: an edited built-in provider is saved as an own provider that takes its place. Changes ANA-19 for this tab |

### DNS engine

| ID | Requirement |
|---|---|
| DNS-01 | Run native `nslookup` locally with an argument list; detect when it is missing |
| DNS-02 | Collect server, addresses, CNAME chain, raw output, errors, exit code, duration, time, retries |
| DNS-03 | Never treat the DNS server's address as a result |
| DNS-04 | Tell apart NXDOMAIN, no records, SERVFAIL, REFUSED, timeout, network error, missing tool and unknown or localised output |
| DNS-05 | Handle Windows and macOS output |

### Resolver selection, local and VPN DNS

| ID | Requirement |
|---|---|
| RES-01 | System default DNS is the default |
| RES-02 | A custom IPv4 or IPv6 server can be set per profile |
| RES-03 | Work with a VPN that the user connected; never control the VPN |
| RES-04 | Respect macOS split DNS and scoped resolvers |
| RES-05 | Show the DNS server used when it is known |
| RES-06 | Never force a public DNS service or fall back to another provider |
| RES-07 | Choose System default, Cloudflare, Google, Quad9, OpenDNS or a custom resolver per profile, with its primary or secondary address |
| RES-08 | Save, edit and delete custom resolvers with a primary and an optional secondary address |
| RES-09 | Ask for confirmation before domains are sent to a public DNS server |
| RES-10 | Show the `nslookup` command before a run |
| RES-11 | Record the requested server separately from the server `nslookup` reports; never claim who answered |

### Multi-resolver comparison

| ID | Requirement |
|---|---|
| CMP-01 | Look up every domain with several DNS servers in one inspection (one resolver selected, or several) |
| CMP-02 | One query delay covers all servers, workers and retries |
| CMP-03 | Show provider, requested server, IPv4 and IPv6 addresses, CNAME, DNS status and duration for each server |
| CMP-04 | Highlight differences in addresses, CNAMEs, DNS status, and internal against public addresses |
| CMP-05 | Details and raw output per server, search, filters, history and historical comparison |
| CMP-06 | Include the comparison in the Excel, CSV and text exports |
| CMP-07 | A DNS Comparison tab beside Resolver Comparison: one row per domain occurrence, one column per DNS server, from stored results only |
| CMP-08 | Every row is Identical, Different, Unresolved, Error or Insufficient Data; the counts add up to the number of domain occurrences |
| CMP-09 | Views of IPv4, IPv6, CNAME, resolution status and response time; missing information is never shown as an empty answer |
| CMP-10 | Records and raw output of all servers side by side; search, filter, sort, copy, history and an own export |
| CMP-11 | The resolver cards of DNS Comparison show the logo of each resolver, like the configuration |
| CMP-12 | Check boxes on the resolver cards of DNS Comparison choose which stored answers are compared: columns, statuses, counts, search and export. All are selected at first, at least two stay selected, and nothing is looked up |

### Hosts file

| ID | Requirement |
|---|---|
| HST-01 | Find the Hosts file of Windows and macOS without a setting; show system, path, physical path when different, availability, permissions and time of the last change |
| HST-02 | Show parsed entries and the raw content: IPv4, IPv6, several names, inline comments, commented mappings; count active, commented, duplicate and conflicting entries; search |
| HST-03 | Open the folder with the file selected, copy the path, refresh, and back up the file |
| HST-04 | Optional: open the file with administrator rights in a separate program (Notepad with UAC, `sudo nano` in Terminal). The application is not elevated, never sees a password, and handles refusal and cancelling |
| HST-05 | Follow external changes, replacement, deletion, recreation and temporary errors by itself |
| HST-06 | Mark looked-up domains that have an active entry with "Hosts Override" |
| HST-07 | Show Hosts file mapping, system resolution and the answer of each DNS server apart. An `nslookup` answer is never presented as resolution through the Hosts file |
| HST-08 | The application changes the Hosts file only when the user chooses Save Changes or confirms Restore Backup (changed by the owner on 2026-12-27; before: never) |
| HST-09 | Edit in the application: add, edit, remove, enable and disable entries, and change the raw text. Both views show one working copy |
| HST-10 | Show unsaved changes; Save Changes and Discard Changes; ask before unsaved changes are lost |
| HST-11 | Before saving: validate, look for external changes, make an exact backup. After saving: read the file again and compare |
| HST-12 | Save directly when the process may write. Otherwise ask for administrator rights at that moment, only for the write (Windows and macOS) |
| HST-13 | Edit IP address, hostnames and comment in the cells of the table. Add rows above and below the table. Unfinished rows are allowed while editing and never saved; the wrong cell is marked |
| HST-14 | Copy, cut and paste cells and ranges with spreadsheets, from the selected cell on, with rows added as needed. Calculated columns are skipped. Invalid values stay visible, and values that do not fit are reported |
| HST-15 | Select cells, ranges and rows; use the table with the keyboard; one undo history for the table and the raw text |
| HST-16 | Colours for addresses, hostnames and comments in the raw text |
| HST-17 | After an external change with unsaved edits: review the differences, reload the file, or replace it after a question. Ask before the page is left with unsaved changes |
| HST-18 | Backup History: every backup with time, type, mappings and size, the newest first; search and filters. Origin, integrity, storage location and checksum of the selected one. Unknown details of older backups are shown as not recorded |
| HST-19 | Selecting a backup shows its exact raw content beside the list, read-only and without administrator rights; also as entries. The newest one is selected on opening. Copy, open, show in its folder, export, and delete after a question |
| HST-20 | Compare a backup with the current file: added, removed, modified, enabled and disabled lines |
| HST-21 | Restore a backup: check it, show the differences, ask, back up the current file, write the exact bytes, read again. A failure keeps the file and unsaved edits |
| HST-22 | Backups are never deleted automatically, and only files in the backup folder can be deleted |

### Direct Access

| ID | Requirement |
|---|---|
| DAC-01 | Standalone module in the sidebar with its own profiles, inventories, inspections, logs, history and reports |
| DAC-02 | Inventory with several origins per application, each with an optional protocol and port; table, paste, XLSX and CSV import with column mapping, template, undo, bulk editing. Invalid entries are kept and marked |
| DAC-03 | A preflight shows every request before it is sent. Invalid entries are corrected or left out, and the authorization is confirmed for every run |
| DAC-04 | Three stages stored apart: DNS verification, normal access, direct request to each origin with unchanged URL, Host and SNI |
| DAC-05 | Read-only requests with certificate check, no redirects followed, no credentials, limited rate, time, size and retries; cancellation keeps finished results |
| DAC-06 | Evidence and conclusion are separate. A response is not a confirmed origin without the same content; a failed connection is not a verified block |
| DAC-07 | Manual assessments and remediation status with history; they never change evidence or hide a confirmed origin |
| DAC-08 | Overview and results with separate counts for applications and origins |
| DAC-09 | Retests from the stored copy, stored apart, compared with the original, never changing its totals |
| DAC-10 | Raw logs by category with search, copy and export; secrets removed, size limited |
| DAC-11 | History with filters, reopening and comparison |
| DAC-12 | Reports: Excel, PowerPoint, TXT, raw log, JSON, CSV, evidence ZIP; English and Thai, logos, period, time zone, scope |
| DAC-13 | Warnings for a Hosts file entry, a proxy, an unexpected endpoint and an origin inside a documented Cloud WAF range |
| DAC-14 | Expected provider per profile with an override per application; detected providers with the rules, custom rules and logos of Cloud WAF Analysis |
| DAC-15 | Route status with reason and matched rule. No match is never "Not Routed", and general hosting is no evidence of a WAF. Rules are stored with the inspection |
| DAC-16 | Filters by text, providers, route, normal and direct response and assessment, with counts; combined; selection of what is shown; filtered export |
| DAC-17 | Overview with routes, providers and responses; every number opens the matching results |
| DAC-18 | Details per tool: command, parsed result, raw output and execution, each origin apart, with copy, search and export. Missing evidence is named; opening details sends nothing |
| DAC-19 | Combined result of route and direct access for each application and origin, in nine values. One confirmed origin decides the application. Filter, clickable counts, exposed applications by provider with export, and fields in every report |

### Execution

| ID | Requirement |
|---|---|
| EXE-01 | Query delay: 1000 ms by default, 0 to 10000; minimum time between query starts |
| EXE-02 | One global rate limiter for all workers and retries |
| EXE-03 | Query timeout: 5 s by default, 1 to 60; enforced on the process |
| EXE-04 | Concurrent workers: 1 by default, 1 to 10 |
| EXE-05 | Retries: 1 by default, 0 to 3; retry delay 1000 ms, 0 to 10000; transient errors only |
| EXE-06 | Run, pause, resume, cancel, run again and retry failed; cancelling keeps completed results |
| EXE-07 | Settings are saved per profile; the UI stays responsive |

### Results, history and export

| ID | Requirement |
|---|---|
| UI-01 | Live summary, distribution bar, progress, elapsed and remaining time |
| UI-02 | Table with search, sort, filters, columns, copying, multi-selection and retry of a selection |
| UI-03 | Details with raw output, and per-address matches in an analysis that can be copied |
| UI-04 | Same order, summary cards and toolbar in all result tabs. A bar never counts a result twice |
| UI-05 | Status row with the recorded state of the inspection |
| UI-06 | Inspection Details on request, with requested and reported DNS servers apart, and no invented values |
| UI-07 | Configuration: drop area and import button in one row, counts of domains, duplicates and invalid lines that follow the input |
| UI-08 | Select one or more resolvers with check boxes; the mode follows. A run needs at least one |
| UI-09 | Command preview in the look of a terminal, from the real command construction. It starts nothing; Copy gives commands only |
| UI-10 | Overview of domains, DNS servers and planned lookups before a run |
| HIS-01 | Save every inspection automatically with snapshots of its configuration |
| HIS-02 | View, export and delete earlier inspections; stored data never changes |
| HIS-03 | Compare the DNS results of two inspections of one profile; for each DNS server when several were used |
| EXP-01 | Export DNS results, each analysis, the resolver comparison or a combined report to Excel, CSV and text; all or filtered rows |
| EXP-02 | Keep complete raw output when an Excel cell is too small |
| EXP-03 | Clear, safe file names that never overwrite a file |
| EXP-04 | Name the module, the configuration, the inspection time and the analysis time in the report |

## Non-functional requirements

| ID | Requirement |
|---|---|
| STO-01 | Store everything locally, by default in `DNS Inspector` on the real Desktop folder |
| STO-02 | Migrations, transactions, backup, restore and a storage location that can be changed |
| STO-03 | Warn about folders synchronised by OneDrive or iCloud and offer another folder |
| STO-04 | Find data stored under the former name and offer a checked copy with a backup, after confirmation; never change, overwrite or delete the earlier folder |
| STO-05 | Keep provider images in the storage folder: PNG, JPG and SVG up to 2 MB, checked by content, stored as a copy. They move with the folder and are never uploaded; the original file is not touched |
| SEC-01 | No telemetry, accounts, cloud services or uploads |
| SEC-02 | Prevent command, SQL, path and spreadsheet formula injection |
| SEC-03 | Handle malicious and oversized imports safely |
| SEC-04 | Synthetic test data only; no customer data in the repository |
| UX-01 | Light, dark and system themes from central design tokens |
| UX-02 | Lucide SVG icons; no emojis |
| UX-03 | Keyboard use, visible focus, tooltips, WCAG AA contrast, status not by colour alone |
| UX-04 | High-DPI displays and resizable layouts |
| PLT-01 | Run on Windows |
| PLT-02 | Run on macOS, with its native menu bar and shortcuts |
| PKG-01 | Windows package with application icon that needs no Python; optional installer |
| PKG-02 | macOS `.app` with application icon that needs no Python; optional DMG |
| PKG-03 | The Windows installer works without an administrator, creates Start Menu and optional Desktop shortcuts, updates an existing installation, and keeps user data on update and removal |
| PKG-04 | Package names, version, source revision and SHA-256 checksums make every build traceable; unsigned builds say so |
| STO-06 | If the default folder is refused, explain it and offer another folder, never create a second one silently |
| STO-07 | A local log with limited size for start, storage, inspections, analyses, failed exports, errors and end, without customer data |
| QA-01 | Automated unit, integration and UI tests with mocked DNS |

## Proposed (not approved)

None.

## Approved proposals

| ID | Proposal | Result |
|---|---|---|
| PROP-01 | Named public DNS choices | Approved by the owner on 2026-12-25; now RES-07 to RES-11 and CMP-01 to CMP-06 |
| PROP-02 | Modular analysis workspace (version 1.2.0) | Approved by the owner on 2026-12-25; now ANA-01 to ANA-11 and EXP-04 |
| PROP-03 | Rename to DNS Inspector, with a new icon | Approved by the owner on 2026-12-25; now STO-04 |
| PROP-04 | Clearer results workspace | Approved by the owner on 2026-12-25; now UI-04 to UI-06 |
| PROP-05 | Clearer configuration workspace | Approved by the owner on 2026-12-25; now IMP-06, IMP-07 and UI-07 to UI-10 |
| PROP-06 | DNS Comparison tab | Requested by the owner on 2026-12-25; now CMP-07 to CMP-10 |
| PROP-07 | Automatic domain normalization | Requested by the owner on 2026-12-25; now IMP-08 to IMP-11 |
| PROP-08 | Provider presets, logos and reference profiles | Requested by the owner on 2026-12-25; now ANA-12 to ANA-16 and STO-05 |
| PROP-09 | Reference selection, manual rules and analysis filters | Requested by the owner on 2026-12-25; now ANA-17 to ANA-20 |
| PROP-10 | Cloud WAF with several providers | Requested by the owner on 2026-12-25; now ANA-21 to ANA-25 |
| PROP-11 | Rules of a Cloud WAF provider in the panel; resolver logos in DNS Comparison | Requested by the owner on 2026-12-25; now ANA-26, ANA-27 and CMP-11 |
| PROP-12 | Choose the resolvers in DNS Comparison | Requested by the owner on 2026-12-25; now CMP-12 |
| PROP-14 | Hosts File page and comparison | Requested by the owner on 2026-12-27; now HST-01 to HST-08; editing requested on the same day, HST-09 to HST-17; backup history HST-18 to HST-22 |
| PROP-15 | Direct Access module | Requested by the owner on 2026-12-27; now DAC-01 to DAC-18. Approved on the same day. DAC-19 was asked for afterwards and approved on the same day too |
| PROP-13 | Release packages for Windows and macOS | Requested by the owner on 2026-12-25; now PKG-03, PKG-04, STO-06 and STO-07 |
