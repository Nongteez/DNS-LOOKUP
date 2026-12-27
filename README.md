<div align="center">

<img src="packaging/icon/app.png" alt="DNS Inspector logo" width="112">

# DNS Inspector

**DNS Lookup & Network Analysis**

Look up many domains at once, compare DNS servers, see which domains point to your WAF, and check whether<br>
the servers behind it can still be reached directly.<br>
A desktop application for security and network engineers. All data stays on your computer.

![Version 2.0.0](https://img.shields.io/badge/version-2.0.0-2563eb)
![Python 3.12 or newer](https://img.shields.io/badge/python-3.12%2B-2563eb)
![Windows 11](https://img.shields.io/badge/Windows-11-15803d)
![macOS 15 or newer](https://img.shields.io/badge/macOS-15%2B-15803d)

[Install](#install) · [Quick start](#quick-start) · [Run from source](#run-from-source) · [User guide](docs/USER_GUIDE.md)

</div>

## Screenshots

| Configuration | DNS Results |
|:---:|:---:|
| [![Configuration page with a list of domains and the choice of DNS resolvers](docs/images/configuration-light.png)](docs/images/configuration-light.png) | [![DNS Results page with counts and a table of resolved addresses](docs/images/dns-results-light.png)](docs/images/dns-results-light.png) |
| Add domains and choose DNS resolvers | See every answer with its status |
| **Cloud WAF** | **DNS Comparison** |
| [![Cloud WAF page with matches for Radware, AWS and Microsoft Azure](docs/images/cloud-waf-dark.png)](docs/images/cloud-waf-dark.png) | [![DNS Comparison page with the answers of three DNS resolvers side by side](docs/images/dns-comparison-dark.png)](docs/images/dns-comparison-dark.png) |
| Find the provider behind each domain | Compare resolvers side by side |
| **Direct Access** | **Hosts File** |
| [![Direct Access results with route, combined result and the HTTP responses of each origin](docs/images/direct-access-light.png)](docs/images/direct-access-light.png) | [![Hosts File page with the entries as a table](docs/images/hosts-file-dark.png)](docs/images/hosts-file-dark.png) |
| Find origins that answer without the Cloud WAF | Edit the Hosts file with a backup before every save |

<sub>The real application with made-up data, in the light and the dark theme. Select a picture to enlarge it.</sub>

## Features

| Feature | What it does |
|---|---|
| **Bulk DNS Lookup** | Looks up a whole list, pasted or imported from Excel, CSV or text |
| **Multiple DNS Resolvers** | Asks the system DNS server, Cloudflare, Google, Quad9 and OpenDNS in one run |
| **Custom DNS Resolvers** | Adds your own DNS servers, for example internal ones |
| **Internal WAF Analysis** | Shows which domains resolve to your own WAF networks |
| **Cloud WAF Analysis** | Matches domains with Radware, Cloudflare, AWS, Microsoft Azure or your own providers |
| **DNS Comparison** | Puts the records of every resolver side by side |
| **Resolver Comparison** | Explains what differs between resolvers for each domain |
| **Custom Analysis** | Checks results against your own CNAME, IP and CIDR rules |
| **Direct Access** | Checks whether the origins of authorised applications answer without the Cloud WAF, with evidence, manual assessments, retests, and Excel and PowerPoint reports |
| **Hosts File** | Shows, follows and edits the Hosts file like a spreadsheet, with checked saving and a backup history, and marks looked-up domains that it overrides |
| **Profiles and Inspection History** | Keeps your lists, and every inspection for later comparison |
| **Export** | Writes Excel, CSV and TXT reports |
| **Light and Dark Themes** | Follows your system, or the theme you choose |
| **Local Data Storage** | Keeps everything in one folder that you choose |

## Install

The packages contain everything they need. **You do not need Python.**

> [!NOTE]
> Packages appear on the [Releases](https://github.com/Nongteez/DNS-LOOKUP/releases) page when the project owner has
> published them. Until then, ask the owner for a package. The packages are **not signed**, see
> [release status](#release-status).

### Windows

For Windows 11, 64-bit (x64). No administrator rights are needed.

1. Get `DNS-Inspector-2.0.0-Windows-x64-Setup.exe`.
2. Run it and follow the steps. Keep **Create a Desktop shortcut** selected.
3. Open **DNS Inspector** from the Desktop or the Start menu.

**Without installing:** unpack all of `DNS-Inspector-2.0.0-Windows-x64-Portable.zip` and open
`DNS Inspector.exe` in the unpacked folder.

Windows may warn about an unknown publisher, and Smart App Control or your organisation may block the
application. Do not turn off the protection. Ask the project owner for a signed package instead.

### macOS

For macOS 15 or newer. Neither Python nor Homebrew is needed. The packages are built and checked by scripts on
macOS 15, but nobody has used them on a Mac yet.

1. Choose the file for your Mac. **Apple menu > About This Mac** shows the chip or processor.

   | Your Mac | File |
   |---|---|
   | Apple Silicon (M1 or newer) | `DNS-Inspector-2.0.0-macOS-arm64.dmg` |
   | Intel | `DNS-Inspector-2.0.0-macOS-x64.dmg` |

2. Open the DMG and drag **DNS Inspector** to **Applications**.
3. Open **DNS Inspector** from Applications. If macOS asks, allow access to the Desktop, where the data
   folder is, or choose another folder in the application.

Gatekeeper blocks the application at first, because Apple has not notarised it. If you trust the source and the
[checksum](docs/USER_GUIDE.md#check-a-download) matches, choose **System Settings > Privacy & Security > Open Anyway** for this
one application. Do not turn Gatekeeper off.

### Update from an earlier version

Install the new version over the old one. At the first start the application asks before it **updates your saved data**, and makes
a backup first. **Versions before 2.0.0 cannot open the updated data.** See [the user guide](docs/USER_GUIDE.md#updated-data-format).

Updating, uninstalling and checking a download are in the [user guide](docs/USER_GUIDE.md#install).

## Quick start

1. **Open DNS Inspector** and confirm the data folder at the first start.
2. **Create a profile** with **New Profile**.
3. **Add domains**, one per line, or import a file.
4. **Select DNS resolvers.** The system default is already selected.
5. **Run NSLookup.** If you selected a public resolver, confirm that it may see your domain names.
6. **Review the DNS results.** Select a row for its details and the raw output.
7. **Apply an analysis** when you need one. It uses the stored answers and sends no new DNS query.
8. **Export** the results. Reports are saved in the data folder.

| Tab | Question it answers |
|---|---|
| **Internal WAF** | Does this domain resolve to one of my WAF networks? |
| **Cloud WAF** | Which cloud provider does this domain point to? |
| **DNS Comparison** | Which records did each resolver return? |
| **Custom Analysis** | Does this domain fit my own rules? |
| **Resolver Comparison** | What differs between the resolvers, and how? |

**Direct Access** is a tool of its own in the sidebar: create a profile, enter your applications with their origins, choose
**Run Inspection…**, check the plan and confirm that you are authorised to test them.

> [!IMPORTANT]
> A match shows that DNS points to a configured network or provider. It does not prove that web traffic
> passes through a WAF or that protection is active. In Direct Access, a timeout, a refused connection, HTTP 403 or a TLS
> failure does not prove that a firewall allowlist is correct.

The [user guide](docs/USER_GUIDE.md) explains every page, status and setting.

## Run from source

For developers. You need [Git](https://git-scm.com/downloads) and
[Python](https://www.python.org/downloads/) 3.12 or newer. Version 2.0.0 was tested with Python 3.13.

### Windows

**First-time setup**, in PowerShell:

```powershell
git clone https://github.com/Nongteez/DNS-LOOKUP.git
cd DNS-LOOKUP
py -3.13 -m venv "$HOME\.venvs\dns-inspector"
& "$HOME\.venvs\dns-inspector\Scripts\python.exe" -m pip install -c packaging\constraints.txt -e .
```

If you have another Python version, change `-3.13`. `py -0` lists the installed versions.

**Start the application**, every time:

```powershell
& "$HOME\.venvs\dns-inspector\Scripts\python.exe" -m dns_inspector
```

**Optional: create a Desktop shortcut**, once, in the project folder. Then double-click **DNS Inspector**.

```powershell
powershell -ExecutionPolicy RemoteSigned -File .\scripts\install_shortcut.ps1
```

Run it again if you move the project folder.

### macOS

These scripts have not been tested on a Mac yet. **First-time setup**, in Terminal:

```sh
git clone https://github.com/Nongteez/DNS-LOOKUP.git
cd DNS-LOOKUP
./scripts/macos/setup.command
```

**Start the application**, every time, in the project folder. Or double-click the file in Finder.

```sh
./scripts/macos/launch.command
```

If Terminal says "permission denied", run `chmod +x scripts/macos/*.command` once.

<details>
<summary><b>Tests, a separate data folder and other options</b></summary>

- **Development tools:** use `-e ".[dev]"` instead of `-e .` on Windows, or `setup.command --dev` on macOS.
  Then run `python -m pytest` with the Python of the virtual environment.
- **Separate data folder:** add `--storage-dir PATH` to the start command. Use this while developing, so that
  your own data stays untouched.
- **Location of the virtual environment:** the commands keep it outside the project, because synchronised
  folders such as OneDrive and iCloud can damage it. The scripts look for it in `.venvs/dns-inspector` in
  your home folder.

More in the [development guide](docs/DEVELOPMENT.md).

</details>

## Data and privacy

- **One local folder.** The default is `DNS Inspector` on your Desktop. It is created at the first start and
  holds your profiles, history, logs and reports. You can choose another folder then, or later in **Settings**.
- **Updates keep your data.** Uninstalling keeps it too.
- **No account, no telemetry, no cloud service.** The application sends DNS queries, and requests
  to your own applications only when you start a Direct Access inspection.
- **Public DNS servers need your consent.** You are asked before every run that uses one.

If the folder is synchronised, for example by OneDrive, copies of your data also go to that service. The
application warns you about this.

## Build from source

Packages are built on the system they are made for.

| System | Command | Tools |
|---|---|---|
| Windows | `.\scripts\windows\build.ps1` | PyInstaller, Inno Setup 6 |
| macOS | `./scripts/macos/package.command` | PyInstaller, dmgbuild |

The [build guide](docs/BUILD_GUIDE.md) has the setup, signing and GitHub Actions.

## Documentation

| Document | Content |
|---|---|
| [Release notes](docs/releases/2.0.0.md) | What is new in 2.0.0, and known limitations |
| [User guide](docs/USER_GUIDE.md) | Installation, all features, troubleshooting |
| [Build guide](docs/BUILD_GUIDE.md) | Packages, signing, automated builds |
| [Development guide](docs/DEVELOPMENT.md) | Tests, code checks, practical notes |
| [Architecture](docs/ARCHITECTURE.md) | Structure of the application |
| [Changelog](CHANGELOG.md) | Changes that users notice |

## Release status

Version 2.0.0. The packages wait for the final review of the owner.

| System | Package | Tested | Signed |
|---|---|---|---|
| Windows 11, x64 | Installer and portable ZIP | On the development computer, and by scripts on Windows Server 2025 | No |
| Windows 10 | Same packages, version 1809 or newer | Not tested | No |
| macOS 15 or newer, Apple Silicon | DMG and ZIP | By scripts on a macOS 15 build computer, not by a person | No |
| macOS 15 or newer, Intel | DMG and ZIP | By scripts on a macOS 15 build computer, not by a person | No |

## License

**All rights reserved.** This is not open-source software. The source code is visible, but no licence to copy, change
or distribute it has been granted yet. See [LICENSE](LICENSE). Third-party components keep their own licences, listed in
[THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md).
