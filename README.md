# WAF DNS Inspector

A desktop application for security and network engineers. It looks up many domains with the
computer's own `nslookup` and shows which of them resolve to your Internal WAF subnets.

All data stays on the computer. There is no account, no telemetry and no cloud service.

> A match shows that DNS points to a configured WAF network. It does not prove that web traffic
> passes through the WAF or that protection is switched on.

## Start from source

Needs Python 3.12 or newer. Keep the virtual environment outside OneDrive or iCloud folders.

### Windows

In PowerShell, in the project folder:

```powershell
py -3.13 -m venv "$HOME\.venvs\waf-dns-inspector"
& "$HOME\.venvs\waf-dns-inspector\Scripts\python.exe" -m pip install -e ".[dev]"
.\scripts\install_shortcut.ps1
```

Then double-click **WAF DNS Inspector** on the Desktop. Run the last command again if you move the
project folder or the environment.

### macOS (not yet tested on a Mac)

Install Python 3.12 or newer, then in Terminal, in the project folder:

```sh
./scripts/macos/setup.command
```

Then double-click `scripts/macos/launch.command` in Finder. To get a real application instead, see the
[build guide](docs/BUILD_GUIDE.md#macos). macOS asks for access to the Desktop folder, because the
default storage folder is there; choose another folder if you do not want that.

`--storage-dir PATH` uses another data folder for one session.

## Status

Works from source on Windows 11. The Windows package is built but **not yet usable**, because it is
unsigned and Smart App Control blocks it. macOS is **not tested**. Details:
[progress](docs/project-memory/PROGRESS.md) and
[test report](docs/project-memory/TEST_REPORT.md).

## Documentation

| For | Read |
|---|---|
| Users | [User guide](docs/USER_GUIDE.md), [changelog](CHANGELOG.md) |
| Everyone new to the project | [Project overview](docs/PROJECT_OVERVIEW.md), [requirements](docs/REQUIREMENTS.md) |
| Developers and AI assistants | [AGENTS.md](AGENTS.md) first, then [handoff](docs/project-memory/HANDOFF.md) and [tasks](docs/project-memory/TASKS.md) |
| Technical reference | [Architecture](docs/ARCHITECTURE.md), [database schema](docs/DATABASE_SCHEMA.md), [design system](docs/DESIGN_SYSTEM.md), [development](docs/DEVELOPMENT.md), [testing](docs/TESTING.md), [build guide](docs/BUILD_GUIDE.md) |
| Background | [Decisions](docs/project-memory/DECISIONS.md), [known issues](docs/project-memory/KNOWN_ISSUES.md), [first implementation plan](docs/IMPLEMENTATION_PLAN.md), [third-party licenses](THIRD_PARTY_LICENSES.md) |
