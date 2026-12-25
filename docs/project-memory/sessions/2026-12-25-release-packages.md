# 2026-12-25: Release packages (PKG-003, ADR-035)

- **Objective:** prepare version 1.2.0 for installation on Windows and macOS.
- **Initial state:** commit `824da1c` with uncommitted, accepted features. A PyInstaller specification, an installer script
  that was never compiled, macOS scripts and icons existed. There was no CI, no package of this version, and a log with
  errors only.
- **Skills used:** none.
- **Files inspected:** entry point, `platform/`, storage, workers, export, packaging, scripts, tests, documents.
- **Created:** `.github/workflows/build.yml`, `packaging/release_info.py`, `constraints.txt`, `packaging/macos/`, installer
  pictures, `scripts/windows/`, `scripts/macos/package.command`, `platform/system_info.py`, `self_check.py`,
  `test_release.py`, `test_packaging.py`, this file.
- **Modified:** `dns_inspector.spec`, `installer.iss`, `launcher.py`, `make_icon.py`, macOS scripts, `pyproject.toml`; in the
  application `main.py`, `layout.py`, `database.py`, `storage_service.py`, `desktop_path.py`, `export_service.py`,
  `analysis_service.py`, `worker_manager.py`, the two storage dialogs; `test_launchers.py`, `test_rename.py`; documents.

## Application changes, all for release readiness

- Refused access to the Desktop no longer ends the start. The reason is explained and another folder is suggested.
- If the chosen folder cannot be remembered, the application still opens. Before, the folder stayed locked.
- The log records system, versions, storage, inspections, analyses, failed exports and thread errors, without customer data.
- Errors before the log is open go to `startup-error.log`.
- `--self-check` for packages, and a named mutex that Setup looks for.

## Problems found while testing

- PyInstaller bundled OpenSSL files from the Python installation for Qt parts that are not used. They are left out.
- Windows PowerShell ignores `-Include` with `-LiteralPath`; the signing step would have taken every file.
- The first wizard installed without a page that says so. The folder and summary pages are now always shown.

## Commands and results

- `scripts\windows\build.ps1 -Force`, `scripts\windows\test_installer.ps1 -TestNames ...`, pytest in parallel parts: 805
  passed; Ruff clean. Details in [TEST_REPORT.md](../TEST_REPORT.md).
- Inno Setup 6.7.3 was installed for the user with the owner's approval.
- During the wizard test the finish page started the test installation, which opened the owner's data folder. The database
  already had version 3, so nothing was converted. The test installation was removed.

## Remaining work and next step

- Committed and pushed with the owner's approval. The owner tests the installer; the build workflow is run (PKG-005).
- Blocked: signing (PKG-001), macOS (PKG-002, MAC-001), license (LIC-001).
