# 2026-12-27: Edit the Hosts file in the application (HOST-003)

- **Objective:** edit and save on the Hosts File page instead of in Notepad or Terminal (HST-08 to HST-12).
- **Initial state:** commit `830fa5f` with the uncommitted HOST-001. The page was read-only by design.
- **Skills used:** none.
- **Files inspected:** Hosts modules, `editor.py`, `main.py`, launcher, dialogs, attributes and permissions of the real file (read only).
- **Created:** `core/hosts_document.py`, `platform/hosts_writer.py`, `ui/dialogs/hosts_dialog.py`, `test_hosts_document.py`,
  `test_hosts_writer.py`, `test_hosts_editing.py`.
- **Modified:** `models/hosts.py`, `hosts_parser.py`, `hosts_file.py`, `hosts_service.py`, `hosts_monitor.py`, `hosts_page.py`,
  `main_window.py`, `__main__.py`, `packaging/launcher.py`, `scripts/screenshots.py`, tests, documents.

## Summary

- Decisions are in ADR-037. No database change and no new dependency.
- Edit as Admin: no defect was found. Notepad started with the given file (a temporary one, without elevation), and the owner had
  confirmed the UAC path. It could not meet the need, because it only starts another program. It is now External Editor.
- Found and fixed on the way: a read that started before a save could show the old content for a moment; invalid lines were not
  marked when the raw text was opened; a test replaced the file while the monitor read it.
- Commands: pytest in parallel groups, Ruff, `scripts/screenshots.py`. Results: see [TEST_REPORT.md](../TEST_REPORT.md).

## Remaining work and next step

- The owner saved the real file twice during this session. Still open: review, a refused UAC question, a package (HOST-003). macOS: HOST-002.
- No package was built. Not committed.
