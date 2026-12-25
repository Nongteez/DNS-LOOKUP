# Architecture

```text
ui  ->  app.AppContext  ->  workers  ->  services  ->  storage, core, platform  ->  models
```

Nothing below `ui` imports it, except the entry point `main.py`, which builds the window. Widgets never
run SQL or start processes. The UI also uses models and helpers from `core`, `platform`, `services` and
`workers` directly.

`core` uses `platform` to run commands; `platform` imports no other package of the application.
`tests/unit/test_design.py` checks these directions. Qt is needed
outside the UI only for threads and signals (`workers`), the lock file (`services.storage_service`) and
the Desktop folder (`platform.desktop_path`).

| Package | Responsibility |
|---|---|
| `models` | Plain dataclasses and enums; `resolver.py` holds the built-in DNS servers |
| `core` | Validation, subnet matching, parsing, rate limiting, one lookup attempt |
| `platform` | Processes, `nslookup` location, macOS scoped DNS, Desktop folder |
| `storage` | SQLite connection, migrations, repositories, folder layout |
| `services` | Profiles, history, custom resolvers, resolver comparison, lookups with retries, import, export, settings, storage location |
| `workers` | Inspection controller and background tasks |
| `ui` | Tokens, components, table models, dialogs, pages |

## One inspection

1. `InspectionController.start` validates the profile. If a public DNS server is involved and the user
   has not confirmed, it raises `ConfirmationRequired`. Otherwise it stores a snapshot and all rows as
   pending: one row per domain and DNS server, ordered by domain and then by server.
2. Up to ten `QRunnable` workers take rows from one queue and share one `RateLimiter`.
3. Each result is written to the database, then sent to the UI thread by a queued signal.
4. The last worker closes the session. Only the UI thread changes the controller's state.

If the application stops during a run, the next start marks the session as interrupted and keeps the
finished results.

## Details that are easy to break

- `nslookup` gets a third of the query timeout as its own `-timeout`, which leaves room for its retry
  before the process is stopped.
- The rate limiter waits while holding its lock. Releasing it earlier would shorten intervals.
- The first block of `nslookup` output is always the DNS server. The parser depends on this.
- `DnsConfig` stores whole resolvers, not only their keys, so history stays correct when a custom
  resolver changes. An empty server address means the system server; validation refuses it for others.
- A server is public because of its address, not its name. Tunnelled IPv6 forms count as public.
- Queries end with a dot, or DNS search suffixes would change the question.
- `location.json`, which remembers the storage folder, is outside that folder on purpose.

The reasons behind the design, and accepted deviations from the specification, are in
[DECISIONS.md](project-memory/DECISIONS.md).

## Security

- Processes start from an argument list without a shell. Domains and server addresses are validated
  again when the command is built, and a domain can never start with `-`.
- Domains reach a public DNS server only with `public_confirmed=True`, for every run and retry. This
  covers servers the application is told to ask. If the computer itself uses a public DNS server,
  System default uses it without a question.
- The system copy of `nslookup` is preferred over `PATH`.
- SQL uses parameters. Imports have limits for file size, unpacked size, rows and columns.
- CSV cells that could be formulas get a leading apostrophe; Excel cells are stored as text.
- User text is shown as plain text, also in tooltips, where Qt would otherwise render HTML.
- Logs hold errors, not lookup results.
- The database is not encrypted. Protect the folder with disk encryption if policy requires it.
