# 2026-12-25: DNS Comparison tab (UI-005)

- **Objective:** a tab with the records of all DNS servers side by side; Resolver Comparison stays as it is.
- **Initial state:** commit `f469182`, clean, 428 tests passing.
- **Skills used:** design-critique, for the review of the screenshots.
- **Files inspected:** comparison and results code, reports, shared components, themes and their tests.

## Files

**Created:** `analysis/side_by_side.py`, `ui/analysis_views/side_by_side_view.py`,
`ui/table_models/side_by_side_model.py`, `ui/components/comparison_details.py`, `raw_output.py` and
`resolver_strip.py`, the icon `arrow-left-right`, `test_side_by_side.py` (unit and UI), this file.

**Modified:** `dns_comparison.py`, `registry.py`, `lookup_result.py`, `dns_resolver.py` (texts became constants),
`reports.py`, `export_service.py`, `base_view.py`, `basic.py`, `table.py`, `result_details.py`, `results_page.py`,
`inspection_facts.py`, `status_style.py`, `stylesheet.py`, `dns_comparison_view.py` (its empty state named a Compare
mode that no longer exists), `scripts/screenshots.py`, two test files, documents.

## Summary

- Decision: ADR-028. Requirements: CMP-07 to CMP-10. No database change.
- 500 tests, Ruff clean, three real runs with as many processes as planned. Details and the unreliable speed test:
  [TEST_REPORT.md](../TEST_REPORT.md) at this date, ISS-021.
- Nothing was pushed or packaged.

## Issues, remaining work and next step

- Not checked: macOS, VPN and internal DNS, a real scaled display, a screen reader (UI-002).
- DNS Comparison and Resolver Comparison judge a CNAME from one server only differently (ADR-028).
- The owner accepted the tab on 2026-12-25, after commit `72d61f5`.
