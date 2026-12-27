# 2026-12-27: Providers, route status, filters and tool details in Direct Access (DAC-002)

- **Objective:** reuse the provider mapping of Cloud WAF Analysis in Direct Access, show route status, coloured responses and
  filters, and open the evidence of every tool from the results (DAC-14 to DAC-18).
- **Initial state:** commit `830fa5f` with the uncommitted Hosts File work and DAC-001.
- **Skills used:** none.
- **Created:** `core/direct_filter.py`, `core/log_sections.py`, `services/direct_route.py`, `ui/direct/evidence.py`,
  `ui/direct/log_viewer.py`, `tests/integration/test_direct_routes.py`.
- **Modified:** the other Direct Access modules, reports, tests and scripts; `analysis/providers.py`, `provider_statistics.py`,
  `result_filter.py`, `analysis_service.py`, `logo_service.py`, `repositories.py`; the shared `filter_panel.py`, `provider_logo.py`,
  `provider_breakdown.py`, `summary.py`, `sheet.py`, `basic.py`, `status_style.py`, stylesheet; documents.

## Summary

- Decision: ADR-040. The inspection engine sends the same requests as before.
- Found and fixed on the way: old details showed through while new ones were built, a too wide details panel in the smallest window,
  and "(default)" that would have been copied with a provider name.
- Cloud WAF Analysis pages were compared pixel by pixel with commit `830fa5f`: only the time of the analysis differs.
- Commands: pytest in parallel parts, Ruff, both Direct Access scripts. Results: [TEST_REPORT.md](../TEST_REPORT.md).

## Remaining work and next step

- The owner approved the module on 2026-12-27. Not tested: real applications, proxy or VPN, macOS, packages. Not committed, nothing built.
