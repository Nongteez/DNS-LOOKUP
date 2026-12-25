# 2026-12-25: Rename to DNS Inspector (REPO-003)

- **Objective:** rename the product, package, icon, launchers and default folder, and keep existing data usable.
- **Initial state:** commit `773d10a`, clean, 350 tests passing.
- **Skills used:** none newly loaded; the design system rules of the project were applied to icon and brand.
- **Files inspected:** startup, storage, dialogs, launchers, packaging, tests and all documents.

## Files

**Created:** `src/waf_dns_inspector/` (forwarding only), `services/storage_migration.py`,
`ui/dialogs/former_storage_dialog.py`, `tests/ui/test_rename.py`, this file.

**Renamed:** `src/waf_dns_inspector` to `src/dns_inspector`; the PyInstaller spec to `packaging/dns_inspector.spec`.

**Modified:** startup, storage location, storage service, sidebar, About, icon drawings and files, shortcut and
macOS scripts, installer, `pyproject.toml`, `.gitignore`, imports everywhere, documents.

**Outside the repository:** the Desktop shortcut is now `DNS Inspector.lnk` and replaced the former one. The
virtual environment has the new package installed and keeps its folder name.

## Summary

- Decision: ADR-025.
- 364 tests passed, 0 failed; Ruff clean. Details: [TEST_REPORT.md](../TEST_REPORT.md) at this date.
- The former name was replaced by exact names, file by file; historic session logs were left alone.
- The owner's data was neither copied nor changed. Nothing was pushed or packaged. The repository address is
  the same.

## Issues, remaining work and next step

- Not tested: macOS scripts and bundle, installer, packages under the new name.
- Next: the owner answers the question at the first start (TEST-003).
