# 2026-12-25: Automatic domain normalization (UI-006)

- **Objective:** accept web addresses as input and look up only their host names.
- **Initial state:** commit `e9ea1a6`, clean, 500 tests.
- **Skills used:** none.
- **Files inspected:** validators, import, profile and run code, configuration page, chips, their tests.

## Files

**Created:** `ui/dialogs/review_dialog.py`, the icon `link`, `test_url_input.py` (unit, integration and UI), this file.

**Modified:** `validators.py`, `inspection.py`, `profile.py`, `profile_service.py`, `import_service.py`,
`worker_manager.py`, `import_dialog.py`, `configuration_page.py`, `scripts/screenshots.py`, three test files, documents.

## Summary

- Decision: ADR-029. Requirements: IMP-08 to IMP-11. No database change.
- 607 tests, Ruff clean, four real runs with as many processes as planned. See
  [TEST_REPORT.md](../TEST_REPORT.md) at this date.
- Nothing was pushed or packaged.

## Issues, remaining work and next step

- A new test did not answer the "Run Anyway" question. The dialog opened on the real screen and the test waited.
  The test now answers it.
- The number of domains in the profile list is updated when a profile is saved, so an existing profile with web
  addresses shows its old number until then.
- Not checked: macOS, a real scaled display, a screen reader (UI-002).
- Next: the owner reviews the change. It is not accepted yet.
