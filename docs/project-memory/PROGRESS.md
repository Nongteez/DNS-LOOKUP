# Progress

| | |
|---|---|
| Last updated | 2026-12-25 |
| Version in source | 1.2.0, not released |
| Phase | 6, quality assurance; packaging waits for approval |
| Current task | None in progress |
| Next action | The owner reviews the automatic domain normalization, the provider references, and the reference selection with filters, then decides about packaging ([PKG-001](TASKS.md#pkg-001)) |

Statuses are defined in [AGENTS.md](../../AGENTS.md#statuses). Evidence is in
[TEST_REPORT.md](TEST_REPORT.md).

## Phases

| Phase | Status | Note |
|---|---|---|
| 1 Research and architecture | Verified | Based on captured Windows `nslookup` output |
| 2 UI foundation | Verified | UI tests and screenshots on Windows |
| 3 Profiles and storage | Verified | Integration tests |
| 4 DNS engine | In Progress | Verified on Windows with public names; VPN and macOS open |
| 5 Results and history | Verified | Integration and UI tests |
| 5b Analysis modules | Verified | Unit, integration and UI tests; real run on Windows |
| 6 Quality and packaging | In Progress | The Windows package has never been started; no macOS package |

## Features

"Verified" applies to Windows 11 from source unless the note says otherwise.

| Feature | Requirements | Status | Evidence or gap |
|---|---|---|---|
| Profile management | PROF-01 to 04 | Verified | `test_app.py`, `test_run_after_editing.py`, `test_storage.py` |
| Domain input and import | IMP-01 to 05, UI-07 | Verified | `test_import_export.py`, `test_validators.py`, `test_startup.py`, `test_configuration_design.py`; drops were simulated events |
| Duplicate handling | IMP-06, 07 | Verified | `test_duplicates.py`, `test_configuration_design.py`, real run in a Windows window |
| Automatic domain normalization | IMP-08 to 11 | Verified | `test_url_input.py` (unit, integration and UI), real run in a Windows window; not yet accepted by the owner |
| Command preview and overview | UI-09, 10 | Verified | `test_configuration_design.py`; the macOS form with simulated settings only |
| Lookup without analysis | ANA-01 | Verified | `test_run_after_editing.py`, real run in a Windows window |
| Internal WAF | SUB-01 to 05 | Verified | `test_subnet_matcher.py`, `test_analysis_workspace.py` |
| Radware Cloud WAF | ANA-06, 07 | Verified | `test_analysis_modules.py`; the preset matched the public name of the Radware portal in a real run, never a customer site |
| Custom Analysis | ANA-08 | Verified | `test_analysis_modules.py`, `test_analysis_workspace.py` |
| Provider presets, reference profiles, several references | ANA-12 to 16 | Verified | `test_providers.py` (unit and UI), `test_reference_profiles.py`, real run in a Windows window; AWS and Radware matched real answers, Azure only synthetic ones; not yet accepted by the owner |
| Reference selection, manual rules, explicit saving | ANA-17 to 19 | Verified | `test_manual_rules.py`, `test_providers.py`, real run in a Windows window; not yet accepted by the owner |
| Analysis filters | ANA-20 | Verified | `test_result_filter.py`, `test_manual_rules.py`, real run; not yet accepted by the owner |
| Provider images | STO-05 | Verified | `test_reference_profiles.py`, `test_providers.py`; the file dialog itself was not automated |
| Analysis without lookups | ANA-02 | Verified | Processes counted in tests and in a real run: none |
| Analysis sessions and configurations | ANA-03 to 05, 09 to 11 | Verified | `test_analysis_sessions.py`, `test_analysis_workspace.py` |
| Copy of data from the former name | STO-04 | Verified | `test_rename.py`, and data written by the 1.1.0 code in a real window; not yet with the owner's data |
| Update from version 1.1.0 | STO-02 | Verified | `test_storage.py`, and a database written by the 1.1.0 code |
| DNS engine on Windows | DNS-01 to 05 | Verified | `test_dns_parser.py`, `test_execution.py`, real smoke test |
| Localised Windows errors | DNS-04 | Implemented | Known English reasons are recognised in translated sentences, the rest is "Unrecognised output"; no real localised sample |
| DNS engine on macOS | DNS-05, RES-04 | Implemented | Synthetic output only |
| Resolver selection and custom resolvers | RES-01, 02, 05 to 08, 10, 11, UI-08 | Verified | `test_resolvers.py` (unit and UI), real smoke test with all public servers; no custom server that answers was available |
| Confirmation for public DNS | RES-09 | Verified | `test_resolver_runs.py`, `test_resolvers.py`, real smoke test |
| Multi-resolver comparison | CMP-01 to 06 | Verified | `test_resolver_runs.py`, `test_resolvers.py`, real smoke test |
| DNS Comparison tab | CMP-07 to 10 | Verified | `test_side_by_side.py` (unit and UI), real run in a Windows window; accepted by the owner on 2026-12-25 |
| VPN and internal DNS | RES-03 | Implemented | Never tried with a VPN |
| Execution settings and controls | EXE-01 to 07 | Verified | `test_execution.py`, `test_inspection.py`, `test_app.py` |
| Results page | UI-01 to 06 | Verified | `test_app.py`, `test_startup.py`, `test_results_design.py`, screenshots in both themes |
| History and comparison | HIS-01 to 03 | Verified | `test_inspection.py`, `test_app.py` |
| Export | EXP-01 to 04 | Verified | `test_import_export.py`, `test_analysis_sessions.py`, `test_resolver_runs.py` |
| Local storage and backup | STO-01 to 03 | Verified | `test_storage.py`, `test_app.py`, `test_startup.py` |
| Security controls | SEC-01 to 03 | Verified | Tests and source review |
| Synthetic test data | SEC-04 | Verified | Search of the repository on 2026-12-25 |
| Application icon | PKG-01, 02 | Verified | `test_launchers.py`; seen on the shortcut and the window |
| Windows Desktop shortcut | PLT-01 | Verified | Opened directly for 1.2.0 (DNS Inspector): it reached the question about earlier data. A copy of it with a temporary data folder opened the main window |
| macOS source launcher and menu bar | PLT-02 | Implemented | Script logic and menu content tested on Windows only |
| Themes and icons | UX-01, 02 | Verified | UI test and screenshots |
| Accessibility | UX-03 | In Progress | Keyboard tested, contrast calculated by `test_design.py`; no screen reader test (UI-002) |
| High DPI and resizing | UX-04 | Implemented | Resizing tested, one page rendered at 150%; no real scaled display |
| Runs on Windows | PLT-01 | Verified | From source on Windows 11 |
| Runs on macOS | PLT-02 | Implemented | Never started on a Mac |
| Windows package | PKG-01 | Blocked | 1.0.0 built, later versions not; an unsigned `.exe` is blocked here (PKG-001) |
| Windows installer | PKG-01 | Implemented | Script written, never compiled |
| macOS package | PKG-02 | Implemented | Build script and configuration written, never run |
| Automated tests | QA-01 | Verified | 725 passed; one speed test is unreliable (ISS-021) |

## Missing features

No approved requirement is without an implementation. What is missing is evidence, listed above.

## Blockers

| Blocker | Blocks | Needed from the owner |
|---|---|---|
| No code-signing certificate | PKG-001 | Certificate, or a test computer that allows unsigned applications |
| No Mac | MAC-001, PKG-002 | Access to a Mac |
| No authorised VPN environment | NET-001 | A test by someone with VPN access |
| No license chosen | LIC-001 | Decision |
| Project is inside OneDrive | REPO-002 | A new location |
