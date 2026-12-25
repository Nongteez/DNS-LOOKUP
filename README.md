# DNS Inspector

**DNS Lookup & Network Analysis**

A desktop application for security and network engineers. It looks up many domains with the computer's
own `nslookup` and stores the answers. It can ask the system DNS server, a public or custom server, or
several servers and compare their answers. Independent modules then analyse the stored answers without
another lookup: Internal WAF, Cloud WAF and custom rules, with built-in references for Radware, Cloudflare,
AWS and Microsoft Azure.

Until December 2026 the application was called WAF DNS Inspector. Earlier data is found at the first
start; see the [user guide](docs/USER_GUIDE.md#data-from-waf-dns-inspector).

All data stays on the computer. There is no account, no telemetry and no cloud service. Domain names go
to a public DNS server only if you select one and confirm it for each run.

> A match shows that DNS points to a configured WAF network. It does not prove that web traffic
> passes through the WAF or that protection is switched on.

## Install

You need no Python and no source code. Ask the project owner for the package; nothing is published yet.

- **Windows 11, x64:** run `DNS-Inspector-VERSION-Windows-x64-Setup.exe`. Or unpack the `Portable.zip` and start
  `DNS Inspector.exe` in the unpacked folder.
- **macOS 14 or newer:** open the DMG for your processor and drag DNS Inspector to Applications. This package has not
  been built yet.

Steps, updates, removal and help are in the [user guide](docs/USER_GUIDE.md#install).

## Start from source

For developers.
Needs Python 3.12 or newer. Keep the virtual environment outside OneDrive or iCloud folders.

### Windows

In PowerShell, in the project folder:

```powershell
py -3.13 -m venv "$HOME\.venvs\dns-inspector"
& "$HOME\.venvs\dns-inspector\Scripts\python.exe" -m pip install -e ".[dev]"
.\scripts\install_shortcut.ps1
```

Then double-click **DNS Inspector** on the Desktop. Run the last command again if you move the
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

Version 1.2.0 works on Windows 11, from source and as an installed package. The Windows packages are **unsigned test
builds**: Windows can warn about them, and Smart App Control can block them. macOS is **not built and not tested**.
Nothing has been released. Details:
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
