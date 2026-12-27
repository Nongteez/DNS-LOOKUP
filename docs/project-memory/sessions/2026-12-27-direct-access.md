# 2026-12-27: Standalone Direct Access module (DAC-001)

- **Objective:** verify, for authorised applications, whether origins answer without the Cloud WAF; own profiles, evidence, assessments,
  retests, history and reports (DAC-01 to DAC-13).
- **Initial state:** commit `830fa5f` with the approved, uncommitted Hosts File work. The paused release task is not part of this one.
- **Skills used:** none.
- **Created:** `models/direct_access.py`, `core/direct_*.py`, `core/http_probe.py`, `core/redaction.py`, `platform/curl.py`,
  `platform/proxy_settings.py`, migration 0004, `storage/direct_repository.py`, `services/direct_*.py`, `services/pptx_file.py`,
  `workers/direct_controller.py`, `ui/direct/`, `ui/components/sheet.py`, tests, `scripts/direct_samples.py`, `scripts/direct_screenshots.py`.
- **Modified:** `app.py`, `main_window.py`, `settings_page.py`, `status_style.py`, stylesheet and theme, `editor.py`, `hosts_editor.py`,
  `hosts_sheet.py`, `profiles_page.py`, `logo_picker.py` (shared parts moved out, same behaviour), three version checks in tests, documents.

## Summary

- Decision: ADR-039. The requests use the system's `curl`; reports need no new dependency.
- The two reference files (Excel and PowerPoint) named by the owner were not found on this computer. The reports follow the
  written description of the owner, not those files.
- Found by the tests and fixed: export from the Reports tab, a column chosen twice in the import, 100 columns for every Excel file,
  the heading "Origin IPs", a retest compared with applications that it did not contain, and a slower start of the
  application (the pages of a profile are now built when a profile is first opened).
- Commands: pytest in parallel parts, Ruff, both new scripts. Results: [TEST_REPORT.md](../TEST_REPORT.md).

## Remaining work and next step

- The owner reviews the module. Not tested: real applications, a network with a proxy or VPN, macOS, packages.
- After approval the paused release task continues. Not committed.
