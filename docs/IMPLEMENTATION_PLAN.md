# Implementation plan

> Historical. This is the plan for the first version, kept as it was written. The check of phase 6 was
> not met: the packaged application was built but could not be started. For the current state see
> [PROGRESS.md](project-memory/PROGRESS.md).

Written before production code. Each phase ends with its own check.

| Phase | Deliverable | Check |
|---|---|---|
| 1 Architecture | Layering, data model, platform risks | Real `nslookup` output captured |
| 2 Core | Validators, matcher, parser, rate limiter, runner, storage | Unit tests |
| 3 Services | Profiles, history, import, export, inspection controller | Integration tests with a fake runner |
| 4 UI | Tokens, themes, shell, pages, dialogs | pytest-qt and screenshots in both themes |
| 5 Quality | Ruff, security review, performance | Findings fixed or documented |
| 6 Release | PyInstaller spec, guides | Packaged app is started on Windows |

## Platform risks found up front

| Risk | Evidence | Response |
|---|---|---|
| Exit code is not a result | Windows returns 0 for NXDOMAIN and timeouts | Status comes from parsed output only |
| Server address looks like an answer | Printed first, same `Address:` label | The first block is always the server |
| Localised labels on Windows | Labels follow the OS language | Parse by structure, not by label text |
| DNS suffix search changes the question | Windows appends suffixes | Query fully-qualified names (trailing dot) |
| macOS `nslookup` ignores scoped resolvers | It reads `/etc/resolv.conf` | Read `scutil --dns` and pick the scoped server |
| Older macOS `nslookup` returns A only | BIND 9.10 behaviour | Ask for A and AAAA separately on macOS |
| SQLite WAL files and cloud sync | Desktop is often in OneDrive/iCloud | Rollback journal, no WAL |

## Skills

| Skill | Status | Use |
|---|---|---|
| engineering:testing-strategy | Read and applied | Test pyramid; focus on critical paths and boundaries |
| design:design-system | Read and applied | Token categories, component states, documentation format |
| superpowers (brainstorming, writing-plans, test-driven-development, systematic-debugging, requesting-code-review, verification-before-completion) | **Not available**: listed in the plugin directory but not enabled in the session | Not used |

## Version 1.2.0: modular analysis

Written before the refactoring; the result is in the
[session log](project-memory/sessions/2026-12-25-modular-analysis.md).

| Step | Deliverable | Check |
|---|---|---|
| 1 | Confirm the fix of the Run defect | Real window and real `nslookup` |
| 2 | DNS results without WAF status; `analysis` package and registry | Layer test, engine tests |
| 3 | Migration 0003, configurations and analysis sessions | Database written by the 1.1.0 code |
| 4 | Results tabs, configuration page, history, reports | UI tests, screenshots in both themes |
| 5 | Proof that analysis starts no process | Processes counted in tests and in a real run |
