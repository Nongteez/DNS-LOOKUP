# Handoff

The current state only, last updated 2026-12-25. Replace outdated content instead of adding to it;
history belongs in the [session logs](sessions/).

## State

Version 1.2.0 works from source on Windows 11 and the owner has accepted everything up to UI-005. It is not
released, and there is no package of this version. No code is half finished.

- **Last completed task:** UI-008, "Not used" with manual rules, the same references on both tabs, analysis filters
  (ADR-031). No database change. **The owner has not accepted it yet.**
- **Before that:** UI-007, provider presets, logos and reference profiles (ADR-030), **not accepted yet**; UI-006, automatic domain normalization (ADR-029), **also not accepted yet**; UI-005, DNS Comparison tab (ADR-028);
  UI-004, clearer configuration workspace, duplicate option and resolver check boxes (ADR-027);
  UI-003, clearer results workspace (ADR-026); REPO-003, renamed to DNS Inspector (ADR-025); ANA-001, modular analysis workspace (ADR-020 to ADR-024); TEST-004, independent review, autosave fixed (ISS-016); DNS-002 with multi-resolver comparison, TEST-001 and UI-001.
- **Earlier:** SETUP-001 (Git, icon, shortcut), DOC-001 (documentation), BUILD-001 (application).

| Implemented and tested on Windows | Implemented, not verified | Still to be done |
|---|---|---|
| Profiles, import, lookups, resolver selection, DNS results, analysis modules, comparison, history, export, storage, copy of earlier data, themes, icon, Desktop shortcut | macOS support, menus and scripts, VPN and internal DNS, installer, packages | [TASKS.md](TASKS.md) |

## Next task

The owner reviews UI-006, UI-007 and UI-008. They have also announced a change of resolver logos and execution settings;
it was not started and needs their task description. Then the owner decides about packaging (PKG-001), which needs approval and
a certificate. UI-002 is open; everything else is blocked.

## Commands

Windows PowerShell, in the project folder. The environment already exists on the development computer;
otherwise see [README.md](../../README.md).

```powershell
$py = "$HOME\.venvs\waf-dns-inspector\Scripts\python.exe"  # this computer; new ones use dns-inspector
& $py -m pytest
& $py -m ruff check .
& $py -m ruff format --check .
& $py -m dns_inspector --storage-dir "$env:TEMP\dns-inspector-dev"
```

## Good to know

- The owner's data is in `WAF DNS Inspector` on the Desktop. The first start asks whether to copy it, and may
  ask to update the database to version 3. Do not answer for the owner.
- Always use `--storage-dir` during development. Otherwise the application opens the owner's real data.
- The owner uses the application through the Desktop shortcut. It runs this source folder, so a broken
  change breaks the owner's application. A running window keeps the old code until it is restarted.
- The repository is on branch `main`. A GitHub remote named `origin` was added outside the
  development sessions, and commits up to `7a8435e` were pushed there by someone else. Never push or
  publish unless the owner asks.
- The repository is inside OneDrive (ISS-012); do not move it without approval.
- Public DNS servers are asked only through `public_confirmed=True`; see ADR-015.
- `dist/` holds the unsigned Windows build of version 1.0.0. Do not commit it. Do not build a new one
  without approval.
- After changing a drawing in `packaging/icon`, run `python packaging/make_icon.py`.
- `LookupResult.state` groups DNS statuses for counts, filters and retries. Statuses such as Matched exist
  only in `AnalysisResult`.
- To add an analysis module, follow [ARCHITECTURE.md](../ARCHITECTURE.md#analysis-modules).
- Two modules compare DNS servers: `side_by_side` is DNS Comparison, `dns_comparison` is Resolver Comparison.
- Provider data is only in `analysis/providers.py`. Check the sources in ADR-030 before you change it, and set the new date.
- Edits of a reference profile are not stored until Save. In UI tests, clear `panel.drafts` or answer the question when
  the window closes; the fixture in `tests/ui/conftest.py` does this.
- The owner's original logo files were in `.pytest_cache/assets/providers`, a folder that Git ignores and pytest may
  clear. The copies in `src/dns_inspector/assets/providers` are identical.
- A widget must connect `theme().changed` to a method, not to a lambda: a lambda outlives the widget.
- A UI test with invalid lines must answer the "Run Anyway" question itself. Otherwise the dialog opens on the real
  screen and waits.
- A domain can occur more than once in an inspection. Group by `domain_label`, not by `domain`.
- Every results tab uses the shared parts in [DESIGN_SYSTEM.md](../DESIGN_SYSTEM.md#results-tabs). Values in
  details are `ValueText`, not `QLabel`; tests read them with `texts_in` from `tests/ui/test_app.py`.
- UI tests must also wait past the timers (250 ms analysis, 600 ms autosave), not only act at once.
- Windows `nslookup` returns exit code 0 for failures. Never use the exit code as a result.
- A UI test that ends during a run must stop it; see the fixtures in `tests/ui/conftest.py`.

## Unresolved

Blocked by something outside the repository: PKG-001, MAC-001, NET-001, LIC-001, REPO-002, DNS-001.
Problems: [KNOWN_ISSUES.md](KNOWN_ISSUES.md).

## Recently changed

Reference list, manual rules, analysis filters (UI-008); reference presets, logos, Provider column (UI-007), web addresses as input (UI-006); before that configuration page, duplicate handling, resolver selection, command preview; before that results tabs, summary cards, status row, Inspection Details; before that the product name and the analysis
modules. See the session logs of the [reference selection](sessions/2026-12-25-reference-selection-filters.md), the [provider references](sessions/2026-12-25-provider-references.md), the
[configuration workspace](sessions/2026-12-25-configuration-workspace-ui.md), the [results workspace](sessions/2026-12-25-results-workspace-ui.md), the
[rename](sessions/2026-12-25-rename-dns-inspector.md) and the
[analysis workspace](sessions/2026-12-25-modular-analysis.md).

## Related documents

[Architecture](../ARCHITECTURE.md), [decisions](DECISIONS.md) (start with ADR-002 to ADR-005, ADR-014
to ADR-018 and ADR-020 to ADR-031), [test report](TEST_REPORT.md), [progress](PROGRESS.md).
