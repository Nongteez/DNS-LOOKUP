# Handoff

The current state only, last updated 2026-12-25. Replace outdated content instead of adding to it;
history belongs in the [session logs](sessions/).

## State

Version 1.0.0 works from source on Windows 11. It is not released. No task is in progress and no code
is half finished.

- **Last completed task:** SETUP-001: synthetic test data, local Git repository, application icon,
  Windows Desktop shortcut and macOS scripts.
- **Before that:** DOC-001 (documentation) and BUILD-001 (the application).

| Implemented and tested on Windows | Implemented, not verified | Still to be done |
|---|---|---|
| Profiles, import, matching, lookups, results, history, export, storage, themes, icon, Desktop shortcut | macOS support and scripts, VPN and internal DNS, Windows package, installer, macOS package | [TASKS.md](TASKS.md) |

## Next task

**[DNS-002](TASKS.md#dns-002): DNS resolver selection**, the next major feature. Its scope is not
specified yet. Agree the questions in the task with the owner before writing code.

Without the owner, continue with [TEST-001](TASKS.md#test-001) or [UI-001](TASKS.md#ui-001).

## Commands

Windows PowerShell, in the project folder. The environment already exists on the development computer;
otherwise see [README.md](../../README.md).

```powershell
$py = "$HOME\.venvs\waf-dns-inspector\Scripts\python.exe"
& $py -m pytest
& $py -m ruff check .
& $py -m ruff format --check .
& $py -m waf_dns_inspector --storage-dir "$env:TEMP\waf-dev"
```

## Good to know

- The Git repository is local, on branch `main`, without a remote. Commit only when the owner asks, and
  never push. It is inside OneDrive (ISS-012); do not move it without approval.
- The owner uses the application through the Desktop shortcut, with real data in the folder on the
  Desktop. The shortcut runs this source folder, so a broken change breaks the owner's application.
- After changing a drawing in `packaging/icon`, run `python packaging/make_icon.py`.
- Always use `--storage-dir` during development. Otherwise the application opens the
  owner's real data.
- The virtual environment is deliberately outside OneDrive.
- Windows `nslookup` returns exit code 0 for failures. Never use the exit code as a result.
- A UI test that ends during a run must stop it; see the fixtures in `tests/ui/conftest.py`.
- `dist/` holds the unsigned Windows build of the current source. Do not commit it.

## Unresolved

Blocked by the owner's input: PKG-001, MAC-001, NET-001, LIC-001, REPO-002. Open question: PROP-01 in
[REQUIREMENTS.md](../REQUIREMENTS.md#proposed-not-approved). Problems:
[KNOWN_ISSUES.md](KNOWN_ISSUES.md).

## Recently changed

`main.py` (icon and taskbar identity), `packaging/`, `scripts/`, tests. The file list is in the
[session log](sessions/2026-12-25-git-icon-launchers.md).

## Related documents

[Architecture](../ARCHITECTURE.md), [decisions](DECISIONS.md) (start with ADR-002 to ADR-005),
[test report](TEST_REPORT.md), [progress](PROGRESS.md).
