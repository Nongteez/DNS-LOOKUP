# Progress

| | |
|---|---|
| Last updated | 2026-12-25 |
| Version in source | 1.2.0, not released |
| Phase | 6, release preparation |
| Current task | None in progress |
| Next action | The owner tests the Windows installer, the build workflow is run (PKG-005), then the owner decides about certificates (PKG-001) and the license (LIC-001) |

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
| 6 Quality and packaging | In Progress | Windows packages built and tested, unsigned; macOS never built |

## Features

"Verified" applies to Windows 11 from source unless the note says otherwise.

| Feature | Requirements | Status | Evidence or gap |
|---|---|---|---|
| Profile management | PROF-01 to 04 | Verified | `test_app.py`, `test_run_after_editing.py`, `test_storage.py` |
| Domain input and import | IMP-01 to 05, UI-07 | Verified | `test_import_export.py`, `test_validators.py`, `test_startup.py`, `test_configuration_design.py`; drops were simulated events |
| Duplicate handling | IMP-06, 07 | Verified | `test_duplicates.py`, `test_configuration_design.py`, real run in a Windows window |
| Automatic domain normalization | IMP-08 to 11 | Verified | `test_url_input.py` (unit, integration and UI), real run in a Windows window; accepted by the owner on 2026-12-25 |
| Command preview and overview | UI-09, 10 | Verified | `test_configuration_design.py`; the macOS form with simulated settings only |
| Lookup without analysis | ANA-01 | Verified | `test_run_after_editing.py`, real run in a Windows window |
| Internal WAF | SUB-01 to 05 | Verified | `test_subnet_matcher.py`, `test_analysis_workspace.py` |
| Cloud WAF rules | ANA-06, 07 | Verified | `test_analysis_modules.py`; the preset matched the public name of the Radware portal in a real run, never a customer site |
| Custom Analysis | ANA-08 | Verified | `test_analysis_modules.py`, `test_analysis_workspace.py` |
| Provider presets, reference profiles, several references | ANA-12 to 16 | Verified | `test_providers.py` (unit and UI), `test_reference_profiles.py`, real run in a Windows window; AWS and Radware matched real answers, Azure only synthetic ones; accepted by the owner on 2026-12-25 |
| Reference selection, manual rules, explicit saving | ANA-17 to 19 | Verified | `test_manual_rules.py`, `test_providers.py`, real run in a Windows window; accepted by the owner on 2026-12-25 |
| Cloud WAF with several providers | ANA-21 to 25 | Verified | `test_provider_statistics.py`, `test_cloud_waf.py` with synthetic answers, screenshots; not run with real lookups; accepted by the owner on 2026-12-25 |
| Rules of a provider in the Cloud WAF panel | ANA-26, 27 | Verified | `test_cloud_waf.py`, run in a real Windows window with synthetic answers in both themes; accepted by the owner on 2026-12-25 |
| Analysis filters | ANA-20 | Verified | `test_result_filter.py`, `test_manual_rules.py`, real run; accepted by the owner on 2026-12-25 |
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
| Resolver logos in DNS Comparison | CMP-11 | Verified | `test_side_by_side.py`, real Windows window in both themes; accepted by the owner on 2026-12-25 |
| Resolver selection in DNS Comparison | CMP-12 | Verified | `test_side_by_side.py`, real Windows window in both themes with synthetic answers; accepted by the owner on 2026-12-25 |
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
| Windows package | PKG-01, 04 | Verified | 1.2.0 built, started and used on the development computer; unsigned. Not on a clean computer (PKG-001) |
| Windows installer | PKG-03 | Verified | `scripts/windows/test_installer.ps1` and the wizard, on the development computer |
| Refused storage folder, diagnostic log | STO-06, 07 | Verified | `test_release.py`; the refusal is simulated, not seen on a Mac |
| macOS package | PKG-02 | Implemented | Build, DMG and signing scripts written, never run |
| Build workflow | PKG-04 | Implemented | Never run |
| Automated tests | QA-01 | Verified | 778 passed; one speed test is unreliable (ISS-021) |

## Missing features

No approved requirement is without an implementation. What is missing is evidence, listed above.

## Blockers

| Blocker | Blocks | Needed from the owner |
|---|---|---|
| No code-signing certificate | PKG-001 | Certificate; also a clean Windows computer |
| No Mac | MAC-001, PKG-002 | Access to a Mac |
| No Apple Developer membership | PKG-002 | Decision; it costs money |
| No authorised VPN environment | NET-001 | A test by someone with VPN access |
| No license chosen | LIC-001 | Decision |
| Project is inside OneDrive | REPO-002 | A new location |
