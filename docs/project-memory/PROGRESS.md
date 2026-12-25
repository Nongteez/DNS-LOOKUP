# Progress

| | |
|---|---|
| Last updated | 2026-12-25 |
| Version in source | 1.0.0, not released |
| Phase | 6, quality assurance and packaging |
| Current task | None in progress |
| Next action | [DNS-002](TASKS.md#dns-002), DNS resolver selection |

Statuses are defined in [AGENTS.md](../../AGENTS.md#statuses). Evidence is in
[TEST_REPORT.md](TEST_REPORT.md).

## Phases

| Phase | Status | Note |
|---|---|---|
| 1 Research and architecture | Verified | Based on captured Windows `nslookup` output |
| 2 UI foundation | Verified | UI tests and screenshots on Windows |
| 3 Profiles and storage | Verified | Integration tests |
| 4 DNS engine | In Progress | Verified on Windows with public names; VPN and macOS open |
| 5 Results and history | Verified | Integration and UI tests; small gaps in TEST-001 |
| 6 Quality and packaging | In Progress | The Windows package has never been started; no macOS package |

## Features

"Verified" applies to Windows 11 from source unless the note says otherwise.

| Feature | Requirements | Status | Evidence or gap |
|---|---|---|---|
| Profile management | PROF-01 to 04 | Verified | `test_app.py`, `test_storage.py` |
| Domain input and import | IMP-01 to 05 | Verified | `test_import_export.py`, `test_validators.py`; the drop action itself is untested |
| Subnet matching and status | SUB-01 to 05 | Verified | `test_subnet_matcher.py` |
| DNS engine on Windows | DNS-01 to 05 | Verified | `test_dns_parser.py`, `test_execution.py`, real smoke test |
| Localised Windows errors | DNS-04 | Implemented | Shown as "Unrecognised output"; no real localised sample |
| DNS engine on macOS | DNS-05, RES-04 | Implemented | Synthetic output only |
| System and custom resolver | RES-01, 02, 05, 06 | Verified | Tests and smoke test; custom server only against an address where nothing listens |
| VPN and internal DNS | RES-03 | Implemented | Never tried with a VPN |
| Execution settings and controls | EXE-01 to 07 | Verified | `test_execution.py`, `test_inspection.py`, `test_app.py` |
| Results page | UI-01 to 03 | Verified | `test_app.py`; copy actions are untested |
| History and comparison | HIS-01 to 03 | Verified | `test_inspection.py`, `test_app.py` |
| Export | EXP-01 to 03 | Verified | `test_import_export.py` |
| Local storage and backup | STO-01 to 03 | Verified | `test_storage.py`, `test_app.py`; first-launch flow and daily backup are untested |
| Security controls | SEC-01 to 03 | Verified | Tests and source review |
| Synthetic test data | SEC-04 | Verified | Search of the repository on 2026-12-25 |
| Application icon | PKG-01, 02 | Verified | `test_launchers.py`; seen on the shortcut and the window |
| Windows Desktop shortcut | PLT-01 | Verified | Application started through the shortcut |
| macOS source launcher | PLT-02 | Implemented | Script logic tested with stand-in commands only |
| Extended resolver selection | PROP-01 | Not Started | DNS-002 |
| Themes and icons | UX-01, 02 | Verified | UI test and screenshots |
| Accessibility | UX-03 | In Progress | Keyboard tested; contrast gaps (UI-001), no screen reader test |
| High DPI and resizing | UX-04 | Implemented | Resizing tested; no real scaled display |
| Runs on Windows | PLT-01 | Verified | From source on Windows 11 |
| Runs on macOS | PLT-02 | Implemented | Never started on a Mac |
| Windows package | PKG-01 | Blocked | Built; an unsigned `.exe` is blocked here (PKG-001) |
| Windows installer | PKG-01 | Implemented | Script written, never compiled |
| macOS package | PKG-02 | Implemented | Build script and configuration written, never run |
| Automated tests | QA-01 | Verified | 176 passed |

## Missing features

No approved requirement is without an implementation. What is missing is evidence, listed above.
The next feature, resolver selection (DNS-002), still needs its requirements.

## Blockers

| Blocker | Blocks | Needed from the owner |
|---|---|---|
| No code-signing certificate | PKG-001 | Certificate, or a test computer that allows unsigned applications |
| No Mac | MAC-001, PKG-002 | Access to a Mac |
| No authorised VPN environment | NET-001 | A test by someone with VPN access |
| No license chosen | LIC-001 | Decision |
| Project is inside OneDrive | REPO-002 | A new location |
| Scope of resolver selection is open | DNS-002 | Answers to the questions in the task |
