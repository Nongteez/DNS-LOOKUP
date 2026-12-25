# 2026-12-25: Provider rules in the panel and resolver logos (ANA-003, UI-010)

- **Objective:** edit CNAMEs and addresses below the Cloud WAF provider list; show resolver logos in DNS Comparison.
- **Initial state:** commit `824da1c` with the uncommitted changes of ANA-002, UI-009 and others.
- **Skills used:** none.
- **Files inspected:** analysis views, resolver and logo components, analysis service, tests, documents.
- **Created:** this file.
- **Modified:** `providers_panel.py`, `rules_panel.py`, `rules_view.py`, `side_by_side_view.py`, `resolver_strip.py`,
  `resolver_selector.py`, `stylesheet.py`, `tokens.py`, `test_cloud_waf.py`, `test_side_by_side.py`, documents.

## Summary

- Decisions are in ADR-033. The editor, its parsing and its messages are those of `RulesPanel`.
- Found and fixed: a profile from Custom Analysis could start the wrong module (ISS-025).
- The comparison logic, the database and the exports did not change.
- Then the owner asked for more space and lower fields: 16 and 6 px, 100 px high, smaller only in a low window.
- 778 tests passed, Ruff clean. See [TEST_REPORT.md](../TEST_REPORT.md) at this date.

## Remaining work and next step

- Not checked: macOS, a screen reader, real lookups with this version.
- Accepted by the owner on 2026-12-25. Not committed.
