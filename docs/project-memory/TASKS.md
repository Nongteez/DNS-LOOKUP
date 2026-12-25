# Tasks

Open work only. Finished work is in the [session logs](sessions/). Statuses are defined in
[AGENTS.md](../../AGENTS.md#statuses). IDs are permanent; next free numbers: TEST-005, UI-012,
PKG-006, DNS-003, REPO-004, ANA-004.

| ID | Task | Priority | Status | Depends on |
|---|---|---|---|---|
| [NET-001](#net-001) | Test with VPN and internal DNS | High | Blocked: VPN access | |
| [PKG-001](#pkg-001) | Sign the Windows package and verify it on a clean computer | High | Blocked: certificate | |
| [PKG-005](#pkg-005) | Run the build workflow on GitHub | High | Not Started | |
| [MAC-001](#mac-001) | Verify the application on macOS | High | Blocked: no Mac | |
| [REPO-002](#repo-002) | Move the project out of OneDrive | Medium | Blocked: owner | |
| [PKG-002](#pkg-002) | Build and verify the macOS package | Medium | Blocked: no Mac | MAC-001 |
| [LIC-001](#lic-001) | Choose a license | Medium | Blocked: owner | |
| [UI-002](#ui-002) | Check screen reader and high-DPI display | Low | Not Started | |
| [DNS-001](#dns-001) | Recognise localised Windows errors | Low | Blocked: samples | |
| [PKG-004](#pkg-004) | Replace the deprecated license field | Low | Blocked: LIC-001 | LIC-001 |

## High priority

### NET-001

**Test with VPN and internal DNS.** Needs an authorised person. Never record real domains or addresses
in this repository.

- Files: `core/dns_resolver.py`, `core/dns_parser.py`, `platform/scoped_dns.py`
- Accept when: internal names resolve through the system server and a custom server, and the result
  equals `nslookup` in a terminal
- Verify: record only counts and outcomes in `TEST_REPORT.md`

### PKG-001

**Sign the Windows package and verify it on a clean computer.** The unsigned package and the installer were built and
tested on the development computer; see [TEST_REPORT.md](TEST_REPORT.md).

- Files: `scripts/windows/build.ps1`, `docs/BUILD_GUIDE.md`
- Accept when: the signed `.exe` starts on a computer without Python, runs a lookup, exports, and
  keeps its data after a restart
- Verify: signature check and the steps under "After building" in the build guide

### PKG-005

**Run the build workflow on GitHub.** It is the only known way to macOS packages without a Mac.

- Files: `.github/workflows/build.yml`, `scripts/macos/`, `packaging/macos/`
- Start: Actions > Build packages > Run workflow, in the browser. `gh` is not installed on the development computer
- Accept when: all jobs pass and the artifacts have the expected names
- Verify: link of the run in `TEST_REPORT.md`; a passed run does not replace MAC-001 and PKG-002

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

**Build and verify the macOS packages** with `scripts/macos/package.command` or PKG-005, then sign and
notarise them.

- Files: `packaging/`, `docs/BUILD_GUIDE.md`
- Accept when: the application starts on a Mac without Python
- Verify: as in PKG-001

### LIC-001

**Choose a license.** `LICENSE` is a placeholder that grants no rights.

- Files: `LICENSE`, `pyproject.toml`
- Accept when: the owner's choice is in both files and fits `THIRD_PARTY_LICENSES.md`
- Verify: review by the owner

## Low priority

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
