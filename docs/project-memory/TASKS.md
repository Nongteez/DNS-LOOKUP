# Tasks

Open work only. Finished work is in the [session logs](sessions/). Statuses are defined in
[AGENTS.md](../../AGENTS.md#statuses). IDs are permanent; next free numbers: TEST-003, UI-003,
PKG-005, DNS-003, REPO-003.

| ID | Task | Priority | Status | Depends on |
|---|---|---|---|---|
| [DNS-002](#dns-002) | DNS resolver selection | High | Not Started | |
| [NET-001](#net-001) | Test with VPN and internal DNS | High | Blocked: VPN access | |
| [PKG-001](#pkg-001) | Sign and verify the Windows package | High | Blocked: certificate | |
| [MAC-001](#mac-001) | Verify the application on macOS | High | Blocked: no Mac | |
| [REPO-002](#repo-002) | Move the project out of OneDrive | Medium | Blocked: owner | |
| [TEST-001](#test-001) | Test the uncovered paths | Medium | Not Started | |
| [UI-001](#ui-001) | Raise contrast on selected and hovered rows | Medium | Not Started | |
| [PKG-002](#pkg-002) | Build and verify the macOS package | Medium | Blocked: no Mac | MAC-001 |
| [LIC-001](#lic-001) | Choose a license | Medium | Blocked: owner | |
| [PKG-003](#pkg-003) | Compile and test the Windows installer | Low | Blocked: PKG-001 | PKG-001 |
| [UI-002](#ui-002) | Check screen reader and high-DPI display | Low | Not Started | |
| [DNS-001](#dns-001) | Recognise localised Windows errors | Low | Blocked: samples | |
| [PKG-004](#pkg-004) | Replace the deprecated license field | Low | Blocked: LIC-001 | LIC-001 |

## High priority

### DNS-002

**DNS resolver selection.** The next major feature, chosen by the owner on 2026-12-25. System default
and one custom server per profile exist already (RES-01, RES-02). The scope of the rest is not
specified yet; start by agreeing it with the owner and recording it in `REQUIREMENTS.md`.

- Questions: named public servers (PROP-01) and their warning; saved internal servers; several
  servers in one inspection and how to compare them; a connection test before the run
- Files: `models/profile.py`, `core/dns_resolver.py`, `ui/pages/configuration_page.py`,
  `storage/migrations/` if stored data changes
- Accept when: the agreed requirements are met, the system default stays the default, no public server
  is ever used without the user's choice, and old profiles and inspections still open
- Verify: tests with `FakeRunner`, screenshots of both themes, a real check with public example names

### NET-001

**Test with VPN and internal DNS.** Needs an authorised person. Never record real domains or addresses
in this repository.

- Files: `core/dns_resolver.py`, `core/dns_parser.py`, `platform/scoped_dns.py`
- Accept when: internal names resolve through the system server and a custom server, and the result
  equals `nslookup` in a terminal
- Verify: record only counts and outcomes in `TEST_REPORT.md`

### PKG-001

**Sign and verify the Windows package.**

- Files: `packaging/waf_dns_inspector.spec`, `docs/BUILD_GUIDE.md`
- Accept when: the signed `.exe` starts on a computer without Python, runs a lookup, exports, and
  keeps its data after a restart
- Verify: signature check and the steps under "After building" in the build guide

### MAC-001

**Verify the application on macOS.**

- Files: `platform/`, `core/dns_resolver.py`, `core/dns_parser.py`, `scripts/macos/`, `tests/unit/`
- Accept when: all tests pass on a Mac, real output of `nslookup` and `scutil --dns` is parsed
  correctly, the pages look right in both themes, and `setup.command` and `launch.command` work by
  double-clicking
- Verify: record macOS version and results; add anonymised output as test fixtures

## Medium priority

### REPO-002

**Move the project out of OneDrive.** See [ISS-012](KNOWN_ISSUES.md#iss-012).

- Owner decides: the new location. Do not move the project without approval.
- Accept when: the folder, including `.git`, is outside synchronised folders;
  `scripts/install_shortcut.ps1` and `pip install -e .` were run again
- Verify: `git fsck`, all tests, start through the shortcut

### TEST-001

**Test the uncovered paths.** No test calls these: dropping a file on the domain editor, the copy
actions on the results page, the first-launch flow in `main.open_storage`, the remembered storage
location, and the daily backup.

- Files: `ui/components/editor.py`, `ui/pages/results_page.py`, `main.py`,
  `platform/desktop_path.py`, `services/storage_service.py`, `tests/`
- Accept when: each path has a test that uses temporary folders only
- Verify: all tests pass; no file is created outside the test folder

### UI-001

**Raise contrast on selected and hovered rows.** Five colour pairs are below 4.5:1. See
[ISS-004](KNOWN_ISSUES.md#iss-004).

- Files: `ui/themes/tokens.py`, `tests/ui/`
- Accept when: every text and status colour reaches 4.5:1 on every surface it is used on
- Verify: a test that calculates the ratios, and screenshots of both themes

### PKG-002

**Build and verify the macOS package** with `scripts/macos/build_app.command`, then sign and notarise it
and create a DMG.

- Files: `packaging/`, `docs/BUILD_GUIDE.md`
- Accept when: the application starts on a Mac without Python
- Verify: as in PKG-001

### LIC-001

**Choose a license.** `LICENSE` is a placeholder that grants no rights.

- Files: `LICENSE`, `pyproject.toml`
- Accept when: the owner's choice is in both files and fits `THIRD_PARTY_LICENSES.md`
- Verify: review by the owner

## Low priority

### PKG-003

**Compile and test the Windows installer** with Inno Setup 6.

- Files: `packaging/installer.iss`
- Accept when: installing, starting and uninstalling work, and user data remains
- Verify: manual check on a clean computer

### UI-002

**Check a screen reader and a high-DPI display.**

- Files: `ui/`
- Accept when: Narrator or VoiceOver announces the main controls, and pages are sharp and complete at
  150% and 200%
- Verify: manual check in `TEST_REPORT.md`

### DNS-001

**Recognise localised Windows errors.** Needs real output from Windows in other languages.

- Files: `core/dns_parser.py`, `tests/fixtures/`
- Accept when: NXDOMAIN and timeouts are recognised for each language with a sample
- Verify: parser tests with the anonymised samples

### PKG-004

**Replace the deprecated license field.** Building a wheel warns that `license = { file = ... }` in
`pyproject.toml` is deprecated.

- Files: `pyproject.toml`
- Accept when: building a wheel gives no such warning
- Verify: build a wheel
