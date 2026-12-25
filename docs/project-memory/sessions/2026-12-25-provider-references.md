# 2026-12-25: Provider presets, logos and reference profiles (UI-007)

- **Objective:** built-in references for four providers, own reference profiles with a logo, and a Provider column.
- **Initial state:** commit `66e6f21`, clean, 607 tests. UI-006 is not accepted yet.
- **Skills used:** none.
- **Files inspected:** analysis modules, repositories, reports, storage move, rules panel and view, details, theme.

## Files

**Created:** `analysis/providers.py`, `analysis/reference_data.py`, `services/logo_service.py`, `assets/providers/` (four
logos of the owner, README), `ui/components/provider_logo.py`, `ui/components/reference_selector.py`,
`ui/dialogs/reference_dialog.py`, `test_providers.py` (unit and UI), `test_reference_profiles.py`, this file.

**Modified:** the analysis modules, `analysis_result.py`, `analysis_profile.py`, `repositories.py`, `layout.py`,
`analysis_service.py`, `storage_service.py`, `reports.py`, `app.py`, the analysis views, details, tables, history, settings,
theme and tokens, two test files, `scripts/screenshots.py`, documents.

## Summary

- Decision and sources: ADR-030. Requirements: ANA-12 to ANA-16 and STO-05. No database change.
- The owner's candidate list missed the names of Application and Network Load Balancers (`*.elb.*.amazonaws.com`); they
  were added from the AWS documentation.
- 698 tests, Ruff clean, one real run with 14 planned and 14 real lookups and none afterwards. See
  [TEST_REPORT.md](../TEST_REPORT.md) at this date.
- Nothing was pushed or packaged.

## Issues, remaining work and next step

- The logo files were found in `.pytest_cache/assets/providers`. They were copied, not moved.
- Limitations: ISS-022, ISS-023.
- Not checked: macOS, a package, a real scaled display, a screen reader (UI-002), Azure names in real answers.
- Next: the owner reviews the change. It is not accepted yet.
