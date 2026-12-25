# Tasks

Open work only. Finished work is in the [session logs](sessions/). Statuses are defined in
[AGENTS.md](../../AGENTS.md#statuses). IDs are permanent; next free numbers: TEST-005, UI-003,
PKG-005, DNS-003, REPO-004, ANA-002.

| ID | Task | Priority | Status | Depends on |
|---|---|---|---|---|
| [TEST-003](#test-003) | User acceptance testing | High | Not Started | |
| [NET-001](#net-001) | Test with VPN and internal DNS | High | Blocked: VPN access | |
| [PKG-001](#pkg-001) | Sign and verify the Windows package | High | Blocked: certificate | |
| [MAC-001](#mac-001) | Verify the application on macOS | High | Blocked: no Mac | |
| [REPO-002](#repo-002) | Move the project out of OneDrive | Medium | Blocked: owner | |
| [PKG-002](#pkg-002) | Build and verify the macOS package | Medium | Blocked: no Mac | MAC-001 |
| [LIC-001](#lic-001) | Choose a license | Medium | Blocked: owner | |
| [PKG-003](#pkg-003) | Compile and test the Windows installer | Low | Blocked: PKG-001 | PKG-001 |
| [UI-002](#ui-002) | Check screen reader and high-DPI display | Low | Not Started | |
| [DNS-001](#dns-001) | Recognise localised Windows errors | Low | Blocked: samples | |
| [PKG-004](#pkg-004) | Replace the deprecated license field | Low | Blocked: LIC-001 | LIC-001 |

## High priority

### TEST-003

**User acceptance testing** by the owner, on Windows, from source.

- First start: answer the question about the earlier data and check that everything is there
- Use a copy of real work: create a profile, run it with System default, apply Internal WAF and Radware rules, change them and apply again,
  compare with a second server, check history and exports
- Accept when: the owner confirms that the results equal `nslookup` in a terminal and that the workflow
  fits
- Verify: record the outcome, without domains or addresses, in `TEST_REPORT.md`

### NET-001

**Test with VPN and internal DNS.** Needs an authorised person. Never record real domains or addresses
in this repository.

- Files: `core/dns_resolver.py`, `core/dns_parser.py`, `platform/scoped_dns.py`
- Accept when: internal names resolve through the system server and a custom server, and the result
  equals `nslookup` in a terminal
- Verify: record only counts and outcomes in `TEST_REPORT.md`

### PKG-001

**Sign and verify the Windows package.** Building it needs the owner's approval after TEST-003.

- Files: `packaging/dns_inspector.spec`, `docs/BUILD_GUIDE.md`
- Accept when: the signed `.exe` starts on a computer without Python, runs a lookup, exports, and
  keeps its data after a restart
- Verify: signature check and the steps under "After building" in the build guide

### MAC-001

**Verify the application on macOS.**

- Files: `platform/`, `core/dns_resolver.py`, `core/dns_parser.py`, `scripts/macos/`, `tests/unit/`
- Accept when: all tests pass on a Mac, the menu bar and Command shortcuts work, real output of `nslookup` and `scutil --dns` is parsed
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

**Check a screen reader and a high-DPI display.** One page rendered at 150% looked correct; a real
display was not used.

- Files: `ui/`
- Accept when: Narrator or VoiceOver announces the main controls, and pages are sharp and complete at
  150% and 200%
- Verify: manual check in `TEST_REPORT.md`

### DNS-001

**Recognise localised Windows errors.** Translated sentences that keep the English reason are recognised;
those tests were written from documentation. The rest needs real output from Windows in other languages.

- Files: `core/dns_parser.py`, `tests/fixtures/`
- Accept when: NXDOMAIN and timeouts are recognised for each language with a sample
- Verify: parser tests with the anonymised samples

### PKG-004

**Replace the deprecated license field.** Building a wheel warns that `license = { file = ... }` in
`pyproject.toml` is deprecated.

- Files: `pyproject.toml`
- Accept when: building a wheel gives no such warning
- Verify: build a wheel
