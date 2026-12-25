# Database schema

SQLite, `data/inspector.db`. `application_id` is `0x57414644`; `user_version` is the schema version.
The source is `src/dns_inspector/storage/migrations/`.

| Table | Content |
|---|---|
| `profiles` | Name (unique without regard to case), domain text as typed, DNS and execution settings, cached counts |
| `sessions` | One inspection: times, status, `parent_id` for a retry, and JSON snapshots of domains, DNS, settings and DNS summary |
| `results` | One row per domain and DNS server: resolver, requested server, DNS status, addresses, CNAME chain, command, output, output of earlier attempts, exit code, duration |
| `analysis_configs` | Saved rules of a module: name, fields as typed (`values_json`, with `provider` and the ID of the `logo`; `manual` marks the rules of "Not used"), and the profile they belong to; without a profile they are offered in every profile |
| `analysis_sessions` | One finished analysis of an inspection: module, copy of the configuration (more references under `more_references`, the name of a profile with unsaved edits under `edited`), counts, time. Written once |
| `analysis_results` | One row per lookup of an analysis: status, compared values with the rule each one matched and, if there are several, its `reference`, message |
| `dns_presets` | Custom resolvers: name, primary and optional secondary server |

Deleting a profile deletes its sessions and its own configurations. Deleting a session deletes its results
and analyses. Deleting a configuration keeps the analyses. Times are
ISO 8601 in UTC and shown in local time.

`dns_json` is `{"mode": "single" or "compare", "choices": [{key, name, primary, secondary, use}]}`. The
form written by version 1.0, `{"mode": "system" or "custom", "server"}`, is still read.

## Migrations

| Version | File | Change |
|---|---|---|
| 1 | `0001_initial.sql` | First schema |
| 2 | `0002_dns_resolvers.sql` | Adds three columns to `results` and the table `dns_presets`; changes no stored value |
| 3 | `0003_analysis_sessions.sql` | Separates DNS results from analyses, see below |

Migration 3 converts the data of version 1.1.0 and then removes the old columns:

- The subnets of a profile become the configuration "Internal WAF subnets" of the module `internal_waf`.
- Each inspection that had subnets gets an analysis session with its statuses, matched subnets and labels.
  Unresolved and failed lookups become Not Evaluated, because there was no address to compare.
- Inspections without subnets get no analysis session.
- Summaries count DNS outcomes. DNS answers, raw output and times are not changed.

The application asks before it updates existing data (`main.open_storage`).

Add `NNNN_name.sql` with the next number. Each file runs in one transaction. An existing database is
backed up first, and a database from a newer version is refused. Never edit a released file.

## Settings

`settings.json` holds the theme, hidden columns and window position. A damaged file is replaced by
defaults.
