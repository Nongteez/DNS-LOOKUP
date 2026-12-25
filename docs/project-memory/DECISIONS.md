# Decisions

Records of important choices. Do not reverse one without adding a new record that explains the reason
and impact; then mark the old one "Superseded by ADR-nnn". All records below are Accepted and dated
2026-12-25.

| ID | Decision |
|---|---|
| [ADR-001](#adr-001-pyside6-for-the-user-interface) | PySide6 for the user interface |
| [ADR-002](#adr-002-native-nslookup) | Native `nslookup` |
| [ADR-003](#adr-003-status-from-parsed-output-by-layout) | Status from parsed output, by layout |
| [ADR-004](#adr-004-local-dns-is-the-default) | Local DNS is the default |
| [ADR-005](#adr-005-one-global-rate-limiter) | One global rate limiter |
| [ADR-006](#adr-006-a-match-is-not-proof-of-waf-traffic) | A match is not proof of WAF traffic |
| [ADR-007](#adr-007-sqlite-with-a-rollback-journal) | SQLite with a rollback journal |
| [ADR-008](#adr-008-user-data-outside-the-application) | User data outside the application |
| [ADR-009](#adr-009-history-never-changes) | History never changes |
| [ADR-010](#adr-010-lucide-svg-icons-and-system-fonts) | Lucide SVG icons and system fonts |
| [ADR-011](#adr-011-agentsmd-is-canonical) | `AGENTS.md` is canonical |
| [ADR-012](#adr-012-original-icon-generated-from-svg) | Original icon, generated from SVG |
| [ADR-013](#adr-013-shortcut-to-the-source-installation) | Shortcut to the source installation |

## ADR-001: PySide6 for the user interface

- **Context:** a professional desktop application for Windows and macOS with large tables. The
  specification prefers PySide6 and excludes Tkinter and browser-based interfaces.
- **Alternatives:** PyQt6 (GPL or commercial license), Tkinter, a web interface.
- **Decision:** PySide6, installed as `PySide6-Essentials`, version 6.10 or later.
- **Reasoning:** native windows, model/view tables, one code base and the LGPL license. Essentials
  leaves out unused modules. The results filter needs functions added in 6.10.
- **Consequences:** large packages (about 103 MB), and the LGPL terms must be followed.

## ADR-002: Native nslookup

- **Context:** engineers must see the same answer as in their terminal, through their VPN.
- **Alternatives:** a library such as dnspython; the operating system's resolver functions.
- **Decision:** run the system `nslookup` with an argument list, without a shell.
- **Reasoning:** required by the specification; familiar and reproducible evidence.
- **Consequences:** output must be parsed for each platform. `nslookup` ignores Windows NRPT rules and
  macOS scoped resolvers. For macOS the application reads `scutil --dns` and names the server itself.

## ADR-003: Status from parsed output, by layout

- **Context:** Windows `nslookup` exits with 0 for NXDOMAIN and timeouts, and translates its labels.
- **Alternatives:** exit codes; matching English labels.
- **Decision:** parse by structure. The first block is always the DNS server. Queries end with a dot
  so that search suffixes are not added. SERVFAIL and REFUSED are errors, not Unresolved.
- **Reasoning:** prevents false success and prevents the server's address from becoming a result.
- **Consequences:** translated error text is not recognised (ISS-007).

## ADR-004: Local DNS is the default

- **Context:** internal names exist only on internal servers, and queries reveal internal names.
- **Alternatives:** a public resolver as default or fallback.
- **Decision:** use the computer's DNS server. A custom address is an explicit choice per profile.
- **Reasoning:** correct answers through a VPN, and no disclosure to third parties.
- **Consequences:** results depend on the network, so the server is stored with every result.

## ADR-005: One global rate limiter

- **Context:** bulk lookups can overload or alarm corporate DNS servers.
- **Alternatives:** a delay per worker; no limit.
- **Decision:** all workers and retries share one limiter that spaces the start of every `nslookup`.
  It waits while holding its lock.
- **Reasoning:** the load stays the same for any number of workers, and a late wake-up cannot shorten
  the next interval.
- **Consequences:** more workers help only when a lookup takes longer than the delay.

## ADR-006: A match is not proof of WAF traffic

- **Context:** the result could be read as "protected".
- **Alternatives:** stronger wording; HTTP checks.
- **Decision:** report DNS alignment only and say so in the application and the reports.
- **Reasoning:** proxies, hosts files, direct access and WAF policy are invisible to DNS.
- **Consequences:** wording that claims protection or a bypass is not allowed.

## ADR-007: SQLite with a rollback journal

- **Context:** structured local data with history, and a Desktop that is often synchronised.
- **Alternatives:** JSON files; a server database; SQLite in WAL mode.
- **Decision:** one SQLite file with the rollback journal, migrations and a lock file per folder.
- **Reasoning:** transactions without a server. A synchronisation service can copy a `-wal` file out of
  step with its database.
- **Consequences:** one instance per storage folder. The database is not encrypted.

## ADR-008: User data outside the application

- **Context:** application bundles are replaced on update, and changing them breaks signatures.
- **Alternatives:** the bundle or installation folder; a hidden application data folder.
- **Decision:** a folder on the real Desktop by default, which the user can change. The choice is
  stored in `location.json` in the user's configuration folder.
- **Reasoning:** required by the specification; visible to the user and safe during updates.
- **Consequences:** the Desktop may be synchronised to a cloud service, so the application warns.

## ADR-009: History never changes

- **Context:** inspections serve as evidence.
- **Alternatives:** update results in place on retry; store references to the profile.
- **Decision:** each inspection stores complete snapshots. A retry creates a new inspection linked to
  the first one and copies the other results with their original times.
- **Reasoning:** later edits cannot change the past.
- **Consequences:** more storage. Deleting a profile still deletes its history, after confirmation.

## ADR-010: Lucide SVG icons and system fonts

- **Context:** a consistent, sharp interface in two themes.
- **Alternatives:** emojis, Qt's standard icons, icon fonts, several icon sets; bundled fonts.
- **Decision:** Lucide SVG files coloured at run time, and the fonts of the operating system.
- **Reasoning:** one style at any size and colour, and a permissive license.
- **Consequences:** Lucide renames icons over time; `circle-help` is now `circle-question-mark`.

## ADR-011: AGENTS.md is canonical

- **Context:** several assistants and people work on the project.
- **Alternatives:** complete instructions for each tool.
- **Decision:** one instruction file. `CLAUDE.md` exists because Claude Code has been used here, and it
  only points to it. Add another pointer only when a tool is really used.
- **Reasoning:** copies drift apart.
- **Consequences:** every pointer file stays a few lines long.

## ADR-012: Original icon, generated from SVG

- **Context:** the first icon was Lucide's shield with a check mark, so it was not original, and a check
  mark suggests "protected" (ADR-006).
- **Alternatives:** keep it; an image editor or a conversion library.
- **Decision:** a lens over a shield with a small DNS tree. Two SVG drawings, one simplified for 32
  pixels and less. `packaging/make_icon.py` creates PNG, ICO and ICNS with Qt only.
- **Reasoning:** clear at 16 pixels, repeatable on every platform, no new dependency.
- **Consequences:** never edit the generated files by hand. Lucide is still used inside the application.

## ADR-013: Shortcut to the source installation

- **Context:** the owner needs to start the application by double-click, but the unsigned package is
  blocked by Smart App Control.
- **Alternatives:** switch the protection off (not acceptable); a batch file (shows a console window).
- **Decision:** a Desktop shortcut to `pythonw.exe` of the virtual environment, created by
  `scripts/install_shortcut.ps1`.
- **Reasoning:** uses the signed Python, needs no administrator rights and changes no security setting.
- **Consequences:** it depends on the project folder and the environment; run the script again after
  either moves. Replace it with the signed package when PKG-001 is done.

## Accepted deviations from the specification

| Specification | Implementation | Reason |
|---|---|---|
| `circle-help` icon | `circle-question-mark` | Renamed by Lucide; same drawing |
| `assets/fonts` | Not present | ADR-010 |
| `lookup_worker.py` | Part of `worker_manager.py` | The worker is a few lines |
| `PySide6` | `PySide6-Essentials` | ADR-001 |
| Dependency list | `defusedxml` added | `openpyxl` uses it to block XML attacks |
| Storage folder remembered | `location.json` in the user's configuration folder | ADR-008 |
