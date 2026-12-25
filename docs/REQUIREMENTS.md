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
| PROF-02 | Show domain count, subnet count, last inspection date and summary for each profile |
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

### WAF subnets

| ID | Requirement |
|---|---|
| SUB-01 | Accept several IPv4 and IPv6 ranges and single addresses, with optional labels, per profile |
| SUB-02 | Validate before execution and detect duplicates |
| SUB-03 | Match with `ipaddress`, never by text prefix |
| SUB-04 | Classify as Matched, Not Matched, Mixed, Unresolved, Error, Pending, Running, Cancelled or Not Evaluated |
| SUB-05 | State that a match does not prove WAF traffic; never claim protection or bypass |
| SUB-06 | Subnets are optional. Without them every completed lookup is Not Evaluated, and DNS results, history, retry and exports still work. Invalid subnet text is refused |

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
| CMP-01 | Look up every domain with several DNS servers in one inspection (Single and Compare modes) |
| CMP-02 | One query delay covers all servers, workers and retries |
| CMP-03 | Show provider, requested server, IPv4 and IPv6 addresses, CNAME, subnet, WAF status, DNS status and duration for each server |
| CMP-04 | Highlight differences in addresses, CNAMEs, DNS status, subnets, and internal against public addresses |
| CMP-05 | Details and raw output per server, search, filters, history and historical comparison |
| CMP-06 | Include the comparison in the Excel, CSV and text exports |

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
| UI-03 | Details with per-address match and raw output that can be copied |
| HIS-01 | Save every inspection automatically with snapshots of its configuration |
| HIS-02 | View, export and delete earlier inspections; stored data never changes |
| HIS-03 | Compare two inspections of one profile, including status transitions; for each DNS server when several were used |
| EXP-01 | Export to Excel (four sheets, plus one for a resolver comparison), CSV and text; all or filtered results |
| EXP-02 | Keep complete raw output when an Excel cell is too small |
| EXP-03 | Clear, safe file names that never overwrite a file |

## Non-functional requirements

| ID | Requirement |
|---|---|
| STO-01 | Store everything locally, by default in `WAF DNS Inspector` on the real Desktop folder |
| STO-02 | Migrations, transactions, backup, restore and a storage location that can be changed |
| STO-03 | Warn about folders synchronised by OneDrive or iCloud and offer another folder |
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
| QA-01 | Automated unit, integration and UI tests with mocked DNS |

## Proposed (not approved)

None.

## Approved proposals

| ID | Proposal | Result |
|---|---|---|
| PROP-01 | Named public DNS choices | Approved by the owner on 2026-12-25; now RES-07 to RES-11 and CMP-01 to CMP-06 |
