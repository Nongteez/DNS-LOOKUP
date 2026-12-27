# Instructions for AI assistants and developers

This is the canonical instruction file. Read it before you change anything. Tool-specific files such
as `CLAUDE.md` only point here.

## Read in this order

1. `AGENTS.md`
2. [docs/PROJECT_OVERVIEW.md](docs/PROJECT_OVERVIEW.md)
3. [docs/REQUIREMENTS.md](docs/REQUIREMENTS.md)
4. [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)
5. [docs/project-memory/HANDOFF.md](docs/project-memory/HANDOFF.md)
6. [docs/project-memory/PROGRESS.md](docs/project-memory/PROGRESS.md)
7. [docs/project-memory/TASKS.md](docs/project-memory/TASKS.md)
8. The technical documents and source code for your task

**The repository is the evidence, not the documentation.** Check a statement against the code before
you rely on it. If they disagree, trust the code and correct the document.

## Project

DNS Inspector ("DNS Lookup & Network Analysis", called WAF DNS Inspector until 2026-12-25) is a desktop
application for security and network engineers. DNS resolution is its core; WAF checks are analysis
modules. It looks up many
domains with the computer's own `nslookup`, stores the answers, and analyses the stored answers with
separate modules: Internal WAF, Cloud WAF, custom rules and resolver comparison. Python 3.12+, PySide6 (Qt 6), SQLite, openpyxl, pytest, Ruff, PyInstaller. Targets are
Windows and macOS.

## Protected behaviour

Do not change these without the owner's approval and an entry in
[DECISIONS.md](docs/project-memory/DECISIONS.md).

- The DNS server's address is never reported as an application address.
- DNS results are never invented. Unknown output becomes "Unrecognised output" with the raw text.
- The system DNS server is the default. Public DNS servers are offered but never forced, and there is
  no automatic change to another server.
- Domains go to a public DNS server only after the user confirms it for that run or retry. The
  inspection controller enforces this, not only the UI.
- One rate limiter covers all workers and retries.
- Data under the former name "WAF DNS Inspector" is found and offered for copying. It is never moved,
  changed or deleted, and nothing is copied without the user's agreement.
- Stored inspections never change. A retry creates a new inspection.
- An analysis reads stored results and never starts a lookup. Applying rules again adds an analysis
  session; it never replaces one.
- A module that needs the network declares `requires_network` and runs only after the user agrees.
- Reference data comes from the user or from the built-in presets in `analysis/providers.py`. A preset holds only
  what the provider's own documentation states, with source and date (ADR-030). Never guess an entry, and never let
  the application download one. A provider is shown only for a stored match,
  and never for manual rules ("Not used").
- Direct Access sends read-only `GET` requests only to the domains and origins in its own inventory, and only after the user
  has seen the plan and confirmed the authorization for that run (ADR-039). No scanning, no origin discovery, no attack
  payloads, no credentials, no followed redirects, no disabled certificate check. Its evidence never changes; assessments
  are added. The provider rules of a run are stored with it, and an unmatched route is "Unverified", never "Not Routed" (ADR-040). A timeout or refusal is never called a verified block, and a confirmed origin is never hidden.
- Images that users add for providers stay on the computer. The original file is never changed or deleted.
- Text the user entered is kept as typed, including invalid lines.
- The UI never claims that traffic passes through the WAF or that a site is protected.
- The application never touches the VPN.
- The Hosts file is written only when the user chooses Save Changes or confirms Restore Backup, after a backup and a check for external changes, and
  is read again afterwards (ADR-037, ADR-038). The application itself is never elevated: only a helper that can write nothing
  else gets administrator rights, for one save. Tests use temporary files only. Hosts entries, system resolution
  and `nslookup` answers are shown apart and never mixed; the first two are never stored with an inspection.

## Architecture rules

- Widgets do not run SQL, start processes or perform lookups. They use the services in `AppContext`.
- `models`, `core`, `analysis`, `platform`, `storage`, `services` and `workers` never import `ui`.
- `analysis` imports only `models` and `core`. A new module is a class and a line in
  `analysis/registry.py`; see [ARCHITECTURE.md](docs/ARCHITECTURE.md#analysis-modules). Code is never
  loaded from files or settings.
- Slow work runs through `workers.task.run_in_background` or the inspection controller. Only the UI
  thread changes controller state or widgets.
- Never edit a released migration. Add the next numbered file.
- Do not add layers, modules or dependencies without a concrete need.

## Security and privacy

- No telemetry, analytics or uploads. Network access is `nslookup` and two exceptions: Direct Access, which starts the system's
  `curl` through `core/http_probe.py` (ADR-039), and System Resolution:
  `platform/system_resolver.py` asks the operating system for one name when the user clicks the button (ADR-036).
- Never use `shell=True`. Pass argument lists, and validate domains and server addresses.
- Use SQL parameters. Keep the import limits and the spreadsheet formula protection.
- Show user text as plain text: `label()` for labels and `ui.text.tooltip()` for tooltips.
- Do not log domains, addresses or DNS output.
- Never put customer names, domains, addresses, DNS output or credentials in code, tests or
  documents. Use `example.com` names and private or documentation address ranges.
- Never look up real customer domains during development or testing.

## UI rules

Read [DESIGN_SYSTEM.md](docs/DESIGN_SYSTEM.md). Colours and sizes come from the tokens. Icons are
Lucide SVG files, never emojis. A status always has an icon and a word, not only a colour. Every
control works with the keyboard, and an icon-only button has a tooltip. Check both themes.

## Coding standards

- Type hints, small functions, plain names. Comments explain why, not what.
- Expected failures raise an `AppError` with a message that tells the user what to do.
- `ruff format` and `ruff check` must be clean.

Setup and commands are in [DEVELOPMENT.md](docs/DEVELOPMENT.md).

## Testing

- Add a test for every behaviour change and every fixed bug.
- Automated tests never send DNS queries or web requests; use `FakeRunner` and `FakeCurl`. Only `test_curl.py` starts `curl`,
  against servers on this computer.
- Run the full suite before you finish. See [TESTING.md](docs/TESTING.md).
- Never claim that Windows, macOS, a package or a VPN works unless it was tested there.

## Workflow

**Start**

1. Read the documents above.
2. Inspect the relevant code and `git status`. Keep changes you did not make.
3. Confirm the scope, the requirement IDs and the decisions that apply.
4. Set the task to In Progress in `TASKS.md`.

**During:** change only what the task needs. Do not add or alter requirements silently; propose them
in `REQUIREMENTS.md`.

**Finish**, before you call a task complete:

1. Run the tests and Ruff, and review every file you changed.
2. Update the documents in this table.

| File in `docs/project-memory/` | Update when |
|---|---|
| `PROGRESS.md`, `TASKS.md`, `HANDOFF.md` | Always |
| `sessions/YYYY-MM-DD-task-name.md` | Always; one new file per task |
| `TEST_REPORT.md` | Tests or manual checks were run |
| `KNOWN_ISSUES.md` | An issue was found, changed or fixed |
| `DECISIONS.md` | A technical or design decision was made or changed |

Also update `CHANGELOG.md` for changes that users notice, and any technical document that is no
longer true.

Do not commit, push or publish unless the owner asks. Do not build a package without approval, and never add a
certificate, key or password to the repository.

### Statuses

| Status | Meaning |
|---|---|
| Not Started | No work done |
| In Progress | Work has begun |
| Implemented | The code exists, but there is no sufficient evidence that it works |
| Verified | A test or a recorded manual check proves it; name the evidence |
| Blocked | Cannot continue without something outside the repository; name it |

### Session log template

Session date, task ID, objective, initial state, skills actually used, files inspected, created and
modified, summary, decisions, commands, tests and results, issues, remaining work, next step. Keep
it short. Never store secrets, customer data, raw DNS results or private reasoning.
