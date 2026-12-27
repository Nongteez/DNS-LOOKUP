# 2026-12-27: Hosts file as a spreadsheet, and Backup History (HOST-004)

- **Objective:** edit the Hosts file in cells with an Excel clipboard, and look at, compare and restore its backups (HST-13 to HST-22).
- **Initial state:** commit `830fa5f` with the uncommitted HOST-001 and HOST-003.
- **Skills used:** none.
- **Files inspected:** all Hosts modules, table and editor components, dialogs, main window, tests.
- **Created:** `core/cell_text.py`, `core/hosts_compare.py`, `models/hosts_backup.py`, `services/hosts_backups.py`,
  `ui/components/hosts_sheet.py`, `hosts_editor.py`, `hosts_history.py`, `ui/dialogs/hosts_compare_dialog.py`, two icons,
  `test_cell_text.py`, `test_hosts_compare.py`, `test_hosts_backups.py`, `test_hosts_history.py`, `tests/ui/hosts_text.py`.
- **Modified:** `hosts_document.py`, `hosts_parser.py`, `models/hosts.py`, `hosts_file.py`, `hosts_service.py`, `hosts_page.py`,
  `main_window.py`, `table.py`, `list_model.py`, `status_style.py`, `stylesheet.py`, `screenshots.py`, tests, documents.
- **Removed:** `ui/dialogs/hosts_dialog.py` of HOST-003 (never committed), replaced by editing in cells.

## Summary

- Decisions are in ADR-038. No database change and no new dependency.
- Faults found by the new tests and screenshots, and fixed: moving with Shift+Tab or saving with Ctrl+S extended the selection;
  the cursor of the raw text started at the end; the type filter of the backups never matched; two backups made at the same time
  could be listed in the wrong order; new colours in the hidden raw text emptied the working copy (nothing was written);
  pasting 1,000 rows into a very large file blocked the window for 14 s.
- Commands: pytest in parallel groups, Ruff, `scripts/screenshots.py OUT light|dark hosts`. Results: see
  [TEST_REPORT.md](../TEST_REPORT.md).

## Remaining work and next step

- The owner reviews the page and tries saving and restoring on the real file (HOST-004). macOS: HOST-002.
- No package was built. Not committed.
