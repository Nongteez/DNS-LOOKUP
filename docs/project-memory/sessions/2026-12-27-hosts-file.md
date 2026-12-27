# 2026-12-27: Hosts File page (HOST-001)

- **Objective:** show, follow, back up and edit the Hosts file, and compare it with DNS results (HST-01 to HST-08).
- **Initial state:** commit `830fa5f`, clean; 806 tests passed.
- **Skills used:** none.
- **Files inspected:** documents, `app.py`, `main_window.py`, results views, details, table models, tests, PyInstaller spec.
- **Created:** `models/hosts.py`, `core/hosts_parser.py`, `platform/hosts_file.py`, `platform/system_resolver.py`,
  `services/hosts_service.py`, `workers/hosts_monitor.py`, `ui/components/source_comparison.py`, `ui/pages/hosts_page.py`,
  `test_hosts_file.py`, `test_hosts_page.py`.
- **Modified:** `app.py`, `models/resolver.py`, `main_window.py`, `status_style.py`, `results_model.py`, `dns_results_view.py`,
  `result_details.py`, `conftest.py`, `test_design.py`, `scripts/screenshots.py`, documents.

## Summary

- Decisions and alternatives are in ADR-036. No database change, dependency or change to the packaging files.
- Settings keeps Ctrl+3; the new page has Ctrl+4.
- Commands: pytest in parallel groups, Ruff, `scripts/screenshots.py`, a read-only script on the real Hosts file.
- Results: see [TEST_REPORT.md](../TEST_REPORT.md).

## Remaining work and next step

- The owner confirmed afterwards that Edit as Admin works on Windows.
- HOST-002: everything on macOS.
- No package was built. Not committed.
