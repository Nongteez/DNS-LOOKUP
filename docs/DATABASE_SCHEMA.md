# Database schema

SQLite, `data/inspector.db`. `application_id` is `0x57414644`; `user_version` is the schema version.
The source is `src/waf_dns_inspector/storage/migrations/`.

| Table | Content |
|---|---|
| `profiles` | Name (unique without regard to case), domain and subnet text as typed, DNS and execution settings, cached counts |
| `sessions` | One inspection: times, status, `parent_id` for a retry, and JSON snapshots of domains, subnets, DNS, settings and summary |
| `results` | One row per domain and DNS server: resolver, requested server, status, addresses with matched subnet, CNAME chain, command, output, output of earlier attempts, exit code, duration |
| `dns_presets` | Custom resolvers: name, primary and optional secondary server |

Deleting a profile deletes its sessions, and deleting a session deletes its results. Times are
ISO 8601 in UTC and shown in local time.

`dns_json` is `{"mode": "single" or "compare", "choices": [{key, name, primary, secondary, use}]}`. The
form written by version 1.0, `{"mode": "system" or "custom", "server"}`, is still read.

## Migrations

| Version | File | Change |
|---|---|---|
| 1 | `0001_initial.sql` | First schema |
| 2 | `0002_dns_resolvers.sql` | Adds three columns to `results` and the table `dns_presets`; changes no stored value |

The application asks before it updates existing data (`main.open_storage`).

Add `NNNN_name.sql` with the next number. Each file runs in one transaction. An existing database is
backed up first, and a database from a newer version is refused. Never edit a released file.

## Settings

`settings.json` holds the theme, hidden columns and window position. A damaged file is replaced by
defaults.
