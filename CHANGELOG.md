# Changelog

User-facing changes by version. Work items are in
[TASKS.md](docs/project-memory/TASKS.md).

## Unreleased

The first version, numbered 1.0.0 in the source. It has not been released.

### Added

- Profiles with domains, Internal WAF subnets, DNS server and lookup settings
- Domain import from Excel, CSV and text files with a preview
- Bulk lookups with native `nslookup`, a global query delay, timeout, workers and retries
- Pause, resume, cancel, run again and retry of failed or selected domains
- Live results with search, filters, columns, details and raw output
- Automatic history and comparison of two inspections
- Export to Excel, CSV and text
- Local storage with backup, restore, a changeable folder and a warning for synchronised folders
- Light, dark and system themes
- Own application icon, also in the Windows taskbar
- Script that creates a Windows Desktop shortcut
- Setup, start and build scripts for macOS (not yet tested on a Mac)

### Security

- Spreadsheet formulas in exported values are neutralised
- Imported files are limited in size, rows and columns
- User text is never rendered as HTML
