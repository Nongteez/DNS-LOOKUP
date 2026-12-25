# 2026-12-25: Resolver selection in DNS Comparison (UI-011)

- **Objective:** choose the compared resolvers with check boxes on the existing cards.
- **Initial state:** commit `824da1c` with uncommitted changes, including ANA-003 and UI-010 from another session.
- **Skills used:** none.
- **Files inspected:** comparison analysis, model, view and details, resolver components, reports, tests.
- **Created:** this file.
- **Modified:** `resolver_strip.py`, `resolver_selector.py` (shared `OptionFrame`), `side_by_side_view.py`, `reports.py`,
  `test_side_by_side.py`, documents.

## Summary

- Decisions are in ADR-034. The comparison rules and the database did not change.
- 787 tests passed in parallel parts, Ruff clean. See [TEST_REPORT.md](../TEST_REPORT.md) at this date.

## Remaining work and next step

- The message about the minimum of two uses the normal toast, which has a check mark.
- Not checked: macOS, a screen reader, real lookups with this version.
- Not committed. The owner reviews the change; it is not accepted yet.
