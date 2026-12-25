# 2026-12-25: initial application (BUILD-001)

Written during the next task, from the first session's record and the repository.

- **Objective:** build WAF DNS Inspector from the owner's specification.
- **Initial state:** empty folder, no Git repository.
- **Skills used:** `engineering:testing-strategy`, `design:design-system`. The Superpowers skills were
  not available.
- **Files inspected:** none existed. Real Windows `nslookup` output was captured first.
- **Files created:** everything in `src/`, `tests/`, `scripts/` and `packaging/`, the project files and
  the technical documents. **Modified:** none.

## Summary

Core, storage, services, user interface, tests, Windows build and guides, in the phases of the
[implementation plan](../../IMPLEMENTATION_PLAN.md). Decisions: ADR-001 to ADR-010.

## Commands

`pytest`, `ruff`, `scripts/screenshots.py`, `scripts/smoke_real_nslookup.py`, PyInstaller with
`packaging/waf_dns_inspector.spec`.

## Results

145 unit and integration tests and 24 UI tests passed. Ruff was clean. Real lookups of public names on
Windows were correct. The application ran from source and saved its results.

## Issues found and fixed

- Closing during a test run left a dialog open and stopped the UI tests.
- The page layout needed more than the minimum window width.
- Imported text could be shown as HTML in tooltips.
- Cancelling at the moment of finishing could leave the controller in a wrong state.
- The history list loaded every domain snapshot; dialogs were never freed.

## Remaining work

The Windows package was built but blocked by Smart App Control. macOS, VPN and the installer were not
tested.

**Next step at that time:** test with VPN and internal DNS, and sign the package.
