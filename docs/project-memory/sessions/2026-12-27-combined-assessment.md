# 2026-12-27: Combined result of Cloud WAF route and direct access (DAC-003)

- **Objective:** find applications that already lead to the expected Cloud WAF but are still directly accessible (DAC-19).
- **Initial state:** commit `830fa5f` with the uncommitted and approved Hosts File work, DAC-001 and DAC-002.
- **Skills used:** none.

## Audit first

| Asked for | Before |
|---|---|
| Route, normal and direct access of each application and origin | Supported |
| HTTP 200 alone is no exposure; 403, TLS, refusal and timeout are no proof of an allowlist | Supported |
| Actual connected endpoint | Partly: another edge address of a Cloud WAF in the inventory could be confirmed as an origin |
| One confirmed origin decides the application | Supported |
| One combined result, its filter, counts and report fields | Missing; only two separate filters |
| Export of exposed applications of one provider | Possible with three filters, not easy |

## Summary

- Added `Combined`, calculated in `core/direct_assessment.py`; filter, column, overview, details, Excel, PowerPoint, CSV, TXT, JSON.
- Closed the gap of the endpoint check with `edge_finder` in `services/direct_route.py`. Decision: ADR-041.
- No request, stored evidence, database or inspection engine changed. No new files in `src`.
- **Modified:** the modules above, `models/direct_access.py`, `core/direct_filter.py`, the report modules, `ui/direct/`, `status_style.py`,
  `provider_breakdown.py` (a title of its own), tests and documents.
- Commands: pytest in parallel parts, Ruff, both Direct Access scripts. Results: [TEST_REPORT.md](../TEST_REPORT.md).

## Remaining work and next step

- The owner approved the feature on 2026-12-27. Not tested: real applications, proxy or VPN, macOS, packages. Not committed, nothing built.
