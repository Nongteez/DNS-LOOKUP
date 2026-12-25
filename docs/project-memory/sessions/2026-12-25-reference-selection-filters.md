# 2026-12-25: Reference selection, manual rules and analysis filters (UI-008)

- **Objective:** all references on both tabs, "Not used" for manual rules, detailed filters in the analysis tabs.
- **Initial state:** commit `b6639fd`, clean, 698 tests. UI-006 and UI-007 are not accepted yet.
- **Skills used:** none.
- **Files inspected:** rules panel and view, selector, providers, analysis service, repositories, settings, reports, DNS
  Results filter.

## Files

**Created:** `analysis/result_filter.py`, `ui/components/filter_panel.py`, `assets/icons/minus.svg` (Lucide),
`test_result_filter.py`, `test_manual_rules.py`, this file.

**Modified:** `base_analyzer.py`, `providers.py`, `radware_cwaf.py`, `analysis_profile.py`, `analysis_result.py`,
`analysis_service.py`, `settings_service.py`, `rules_panel.py`, `rules_view.py`, `reference_selector.py`, `reference_dialog.py`,
`main_window.py`, `results_page.py`, six test files, documents.

## Summary

- Decision: ADR-031. Requirements: ANA-17 to ANA-20. No database change.
- Changed behaviour: a new profile on the Radware tab no longer counts as Radware, and reference profiles are no longer
  saved automatically. Existing profiles and analyses keep their provider.
- 725 tests, Ruff clean, one real run with 14 planned and 14 real lookups and none afterwards. See
  [TEST_REPORT.md](../TEST_REPORT.md) at this date.
- Nothing was pushed or packaged. The owner's data and running window were not touched.

## Issues, remaining work and next step

- New limitation: ISS-024.
- Not checked: macOS, a package, a real scaled display, a screen reader (UI-002), Azure names in real answers.
- The resolver logos and execution settings announced by the owner were not started.
- Next: the owner reviews the change. It is not accepted yet.
