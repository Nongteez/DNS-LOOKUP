# Handoff

The current state only, last updated 2026-12-27. Replace outdated content instead of adding to it;
history belongs in the [session logs](sessions/).

## State

**Version 2.0.0** is the release code (PKG-006, ADR-042). The owner approved all features, the version, commits, pushes and package
builds on 2026-12-27, but **not** publishing: the draft release waits for the owner's final review.

- Released parts: DNS analysis, Hosts File with Backup History (ADR-036 to 038), Direct Access with providers, details and combined
  result (ADR-039 to 041). Database version 4.
- Packages: only Windows is built, in `dist/2.0.0`; see the [test report](TEST_REPORT.md). `main` is not pushed and there is no draft
  release. For all systems, push to `build/release`, then to `release/draft` (ADR-042).
- **Never done by a person:** use on a Mac, saving the Hosts file through the macOS dialog, saving from an installed package with the
  real UAC question (HOST-004), Direct Access with real applications, a VPN.
- **Never run:** signing on both systems.

## Next task

The owner tries the Windows package and decides about the push, the macOS packages and the draft release. After that: certificates (PKG-001, PKG-002) and the license (LIC-001).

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

- Never write the real Hosts file in development or tests. `tests/conftest.py` replaces its location.
- The owner's data is in `DNS Inspector` on the Desktop and has database version 3
  until the application updates it; version 2.0.0 has version 4. The application asks first and makes a backup.
  Never open it during development.
- Always use `--storage-dir` during development. Otherwise the application opens the owner's real data.
- The owner uses the application through the Desktop shortcut. It runs this source folder, so a broken
  change breaks the owner's application. A running window keeps the old code until it is restarted.
- The repository is on branch `main`; `origin` is a public GitHub repository. Never push or publish unless the owner asks.
- The repository is inside OneDrive (ISS-012); do not move it without approval.
- Public DNS servers are asked only through `public_confirmed=True`; see ADR-015.
- `dist/` holds the unsigned packages of 1.2.0, an old build of 1.0.0 and, in `dist/2.0.0`, those of 2.0.0. Git ignores it. Never
  overwrite or delete them. For another build give `build.ps1` a folder of its own with `-Dist`; see the [build guide](../BUILD_GUIDE.md).
- Main and build branches are only moved forward. A push to `build/macos` or `build/release` starts a build of 30 to 60 minutes.
- The finish page of the installer starts the application with the real data folder. Clear that box in tests.
- Windows PowerShell 5.1 ignores `-Include` together with `-LiteralPath`; filter with `Where-Object`.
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
- Direct Access: conclusions are only in `core/direct_assessment.py`, counts only in `Loaded`. `tests/direct_sample.py` makes a complete
  profile with inspection and retest. Routes are judged only in `services/direct_route.py`, filters and response groups only in
  `core/direct_filter.py`.
- In the Hosts table use `HostsSheet.go_to`, not `setCurrentIndex`: the latter extends the selection while Shift or Ctrl is held.
- `QSyntaxHighlighter` makes the editor send `textChanged` for new colours. `HostsPage._raw_shows` keeps this apart from typing.
- A `StrEnum` stored in a combo box comes back as plain text. Compare it with `==`.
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

Blocked by something outside the repository: PKG-001, PKG-002, MAC-001, NET-001, LIC-001, REPO-002, DNS-001.
Problems: [KNOWN_ISSUES.md](KNOWN_ISSUES.md).

## Recently changed

[Release 2.0.0](sessions/2026-12-27-release-2.0.0.md), [combined assessment](sessions/2026-12-27-combined-assessment.md),
[providers and details of Direct Access](sessions/2026-12-27-direct-access-providers.md), [Direct Access](sessions/2026-12-27-direct-access.md),
[Backup History](sessions/2026-12-27-hosts-sheet-backups.md), [Hosts file](sessions/2026-12-27-hosts-file.md).

## Related documents

[Architecture](../ARCHITECTURE.md), [decisions](DECISIONS.md) (start with ADR-002 to ADR-005, ADR-014
to ADR-018 and ADR-020 to ADR-042), [test report](TEST_REPORT.md), [progress](PROGRESS.md).
