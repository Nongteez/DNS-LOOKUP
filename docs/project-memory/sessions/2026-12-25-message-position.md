# 2026-12-25: Message after an export (UI-009)

- **Objective:** move the message to the bottom centre, close it after 5 seconds or with an X button.
- **Initial state:** commit `824da1c` with uncommitted changes to the Configuration page and reference selector.
- **Skills used:** none.
- **Files inspected:** `basic.py`, `main_window.py`, `actions.py`, `stylesheet.py`, analysis views, tests.
- **Created:** this file.
- **Modified:** `ui/components/basic.py`, `ui/main_window.py`, `test_startup.py`, documents.

## Summary

- The application has one `Toast` for all messages, so exports, copies and finished inspections all moved.
- The toast follows the size of its parent itself; the window no longer does this.
- The text limit grew from 230 to 420 px, so that export file names are complete.
- The test that messages never cover controls was replaced: at the bottom they can cover a control for up to
  5 seconds, as the owner requested.
- 734 tests passed, Ruff clean. See [TEST_REPORT.md](../TEST_REPORT.md) at this date.

## Remaining work and next step

- Not checked: macOS, a real mouse pointer over the X button (its hover style was drawn by a script).
- Not committed. The owner reviews the change; it is not accepted yet.
