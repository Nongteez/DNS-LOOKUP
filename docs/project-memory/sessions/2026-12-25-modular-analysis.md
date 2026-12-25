# 2026-12-25: Modular analysis workspace (ANA-001)

- **Objective:** version 1.2.0: separate DNS lookups from analysis, and add the Internal WAF, Radware
  Cloud WAF, Custom Analysis and Resolver Comparison modules.
- **Initial state:** commit `a4704e1`, clean, 299 tests passing. The Run defect (ISS-016) was already fixed;
  a real window run confirmed it before the change.
- **Skills used:** engineering:architecture (decisions), security-review (checklist, applied to this
  branch by hand). No Qt or Python desktop skill was available.
- **Files inspected:** project memory and the code of all layers.

## Files

**Created:** `analysis/` (base, CNAME rules, three rule modules, registry), `models/analysis_profile.py`,
`models/analysis_result.py`, `services/analysis_service.py`, `services/reports.py`,
`storage/migrations/0003_analysis_sessions.sql`, `ui/analysis_views/`, three icons,
`tests/unit/test_analysis_modules.py`, `tests/integration/test_analysis_sessions.py`,
`tests/ui/test_analysis_workspace.py`, this file.

**Moved:** `services/resolver_comparison.py` to `analysis/dns_comparison.py`;
`tests/ui/test_run_without_subnets.py` to `tests/ui/test_run_after_editing.py`.

**Modified:** models, repositories, lookup, history, profile, import and export services, inspection
controller, configuration, results, history and workspace pages, dialogs, components, themes, scripts,
tests and documents. One unused icon was removed.

## Summary

- Decisions: ADR-020 to ADR-024. ADR-019 is superseded.
- Found and fixed while testing: ISS-019; the theme change had become slow because all analysis tabs were
  built at the start and the style sheet was applied twice.
- The work was done in a temporary Git worktree, so the owner's application stayed usable.

## Commands and results

350 tests passed, 0 failed; Ruff clean. Real window run: 6 processes for 6 lookups, none for analysis,
history and export. Update of a database written by 1.1.0. Details: [TEST_REPORT.md](../TEST_REPORT.md)
at this date.

## Issues

- Old tests that expected a WAF status in DNS results were changed to the new model.
- The owner's data was not opened. Nothing was pushed or packaged.

## Remaining work and next step

User acceptance testing (TEST-003). The rest is blocked: Mac, VPN, certificate, license, new location,
localised samples.
