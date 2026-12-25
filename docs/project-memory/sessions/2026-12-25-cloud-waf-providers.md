# 2026-12-25: Cloud WAF with several providers (ANA-002)

- **Objective:** one Cloud WAF analysis with several providers, statistics by provider and a "Not used" result.
- **Initial state:** commit `824da1c` with uncommitted changes to configuration, references and messages.
- **Skills used:** none.
- **Files inspected:** `analysis/`, analysis and report services, repositories, analysis views, history, tests.
- **Created:** `analysis/cloud_waf.py` (replaces `radware_cwaf.py`), `analysis/provider_statistics.py`,
  `ui/analysis_views/providers_panel.py`, `ui/components/provider_breakdown.py`, `test_provider_statistics.py`,
  `test_cloud_waf.py`, this file.
- **Modified:** module registry, provider and filter code, analysis, report and settings services, repositories, rules view
  and panel, history page, logo cells, filter panel, reference dialog, existing tests, documents.

## Summary

- The tab is called Cloud WAF; the stored module ID is unchanged, so earlier analyses open as before.
- "Not used" did not exist as a result before, only as the choice to enter rules by hand. The word and icon are reused.
- Decisions are in ADR-032. The database schema did not change.
- Tests that typed rules into the Radware tab now use Custom Analysis or a provider.
- 764 tests passed, Ruff clean. See [TEST_REPORT.md](../TEST_REPORT.md) at this date.

## Remaining work and next step

- Not checked: real lookups with this version of the tab, macOS.
- Not committed. The owner reviews the change; it is not accepted yet.
