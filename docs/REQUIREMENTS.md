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
| SUB-04 | Classify as Matched, Not Matched, Mixed, Unresolved, Error, Pending, Running or Cancelled |
| SUB-05 | State that a match does not prove WAF traffic; never claim protection or bypass |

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
| RES-06 | Never force a public DNS service. A user may enter a public server as the custom server |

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
| HIS-03 | Compare two inspections of one profile, including status transitions |
| EXP-01 | Export to Excel (four sheets), CSV and text; all or filtered results |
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
| UX-03 | Keyboard use, visible focus, tooltips, sufficient contrast, status not by colour alone |
| UX-04 | High-DPI displays and resizable layouts |
| PLT-01 | Run on Windows |
| PLT-02 | Run on macOS |
| PKG-01 | Windows package with application icon that needs no Python; optional installer |
| PKG-02 | macOS `.app` with application icon that needs no Python; optional DMG |
| QA-01 | Automated unit, integration and UI tests with mocked DNS |

## Proposed (not approved)

| ID | Proposal | Open question for the owner |
|---|---|---|
| PROP-01 | Named public DNS choices, such as Google or Cloudflare, in the DNS server panel | The task brief of 2026-12-25 mentions "public DNS options", but no behaviour is specified. Queries for internal names would reach a third party. Is it wanted, and with which warning? To be settled in DNS-002. |
