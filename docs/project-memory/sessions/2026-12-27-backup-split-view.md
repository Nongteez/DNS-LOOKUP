# 2026-12-27: Backup History as a split view (HOST-005)

- **Objective:** list of backups and raw content side by side, without a Preview button (HST-18, HST-19).
- **Initial state:** commit `830fa5f` with the uncommitted HOST-001, HOST-003 and HOST-004.
- **Skills used:** none.
- **Files inspected:** `hosts_history.py`, `hosts_page.py`, `basic.py`, `facts.py`, `table.py`, `task.py`, other splitters.
- **Created:** this file.
- **Modified:** `ui/components/hosts_history.py`, one line in `hosts_page.py`, `test_hosts_history.py`, `screenshots.py`, documents.

## Summary

- Selecting a backup reads its file in the background. An answer for an earlier selection is ignored.
- Storage, metadata, comparison and restore did not change. Decision: addition to ADR-038.
- Commands: pytest in parallel groups, Ruff, `scripts/screenshots.py OUT light|dark hosts`. Results: see
  [TEST_REPORT.md](../TEST_REPORT.md).

## Remaining work and next step

- The owner reviews the layout. macOS: HOST-002. No package was built. Not committed.
