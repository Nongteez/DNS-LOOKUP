# 2026-12-25: Resolver selection and comparison (DNS-002, TEST-001, UI-001)

- **Objective:** finish all remaining features: resolver selection, multi-resolver comparison, interface
  refinement, known issues, missing tests, macOS preparation, security review.
- **Initial state:** version 1.0.0 from source, 176 tests passing, one commit.
- **Skills used:** none newly applied.
- **Files inspected:** project memory and all packages in `src/`.

## Files

**Created:** `models/resolver.py`, `services/resolver_service.py`, `services/resolver_comparison.py`,
`storage/migrations/0002_dns_resolvers.sql`, `ui/commands.py`, `ui/components/resolver_selector.py`,
`ui/dialogs/resolver_dialog.py`, `ui/table_models/comparison_model.py`, and the tests
`test_resolvers.py` (unit and UI), `test_resolver_runs.py`, `test_design.py`, `test_startup.py`.

**Modified:** most other modules in `src/`, the tests, `scripts/`, version numbers in `packaging/`, all
documents. **Removed:** seven unused icons.

## Summary

- Decisions: ADR-014 to ADR-018; ADR-004 extended.
- Fixed: ISS-004, ISS-009, ISS-010, ISS-011, ISS-013, ISS-014, and the package cycle between `core`
  and `platform`.
- Tests no longer use the real clipboard or the remembered storage location.

## Commands and results

275 tests passed, 0 failed; Ruff clean. Real comparison with public example names: 27 of 27 lookups.
Details: [TEST_REPORT.md](../TEST_REPORT.md) at this date.

## Issues

- The owner's application was running, so the shortcut was checked with a temporary data folder. The
  owner's data was not opened or updated.
- A GitHub remote exists that was not created in a development session. Nothing was pushed.

## Remaining work and next step

User acceptance testing (TEST-003). The rest is blocked: Mac, VPN, certificate, license, new location,
localised samples.
