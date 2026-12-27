# Tasks

Open work only. Finished work is in the [session logs](sessions/). Statuses are defined in
[AGENTS.md](../../AGENTS.md#statuses). IDs are permanent; next free numbers: TEST-005, UI-012,
PKG-007, DNS-003, REPO-004, ANA-004, HOST-006, DAC-004.

| ID | Task | Priority | Status | Depends on |
|---|---|---|---|---|
| [DAC-001](#dac-001) | Standalone Direct Access module: approved; check with real applications and on macOS | High | Approved by the owner on 2026-12-27 | |
| [DAC-002](#dac-002) | Providers, filters and tool details of Direct Access | High | Approved by the owner on 2026-12-27 | DAC-001 |
| [DAC-003](#dac-003) | Combined result of Cloud WAF route and direct access | High | Approved by the owner on 2026-12-27 | DAC-002 |
| [NET-001](#net-001) | Test with VPN and internal DNS | High | Blocked: VPN access | |
| [PKG-001](#pkg-001) | Sign the Windows package and verify it on a clean computer | High | Blocked: certificate | |
| [PKG-006](#pkg-006) | Release 2.0.0 | High | In Progress | |
| [HOST-004](#host-004) | Check saving the Hosts file from the installed package, with the real UAC question | High | Implemented; approved by the owner on 2026-12-27 | |
| [HOST-002](#host-002) | Check the Hosts File page on macOS | High | Blocked: no Mac | |
| [MAC-001](#mac-001) | Verify the application on macOS | High | Blocked: no Mac | |
| [REPO-002](#repo-002) | Move the project out of OneDrive | Medium | Blocked: owner | |
| [PKG-002](#pkg-002) | Build and verify the macOS package | Medium | Blocked: no Mac | MAC-001 |
| [LIC-001](#lic-001) | Choose a license | Medium | Blocked: owner | |
| [UI-002](#ui-002) | Check screen reader and high-DPI display | Low | Not Started | |
| [DNS-001](#dns-001) | Recognise localised Windows errors | Low | Blocked: samples | |
| [PKG-004](#pkg-004) | Replace the deprecated license field | Low | Blocked: LIC-001 | LIC-001 |

## High priority

### PKG-006

**Release 2.0.0** (ADR-042). Approved by the owner on 2026-12-27, except publishing.

- Final audit, update test from database version 3, full tests, version, documents, packages for Windows and both kinds of Mac
- Open: the owner reviews the draft release and decides about publishing it
- Accept when: the owner has approved the packages

### DAC-001

**Standalone Direct Access module.** Asked for by the owner on 2026-12-27; approved on the same day. Decision:
ADR-039. Commit, packages and version change each still wait for the owner's word.

| Phase | Content |
|---|---|
| 1 | Models, migration 0004, profiles, inventory checks, import, page in the sidebar |
| 2 | `curl` runner and probe, DNS stage, preflight, controller with cancellation |
| 3 | Results, assessments, raw logs, retest, history |
| 4 | Excel, PowerPoint, TXT, LOG, JSON, CSV, evidence ZIP |
| 5 | Both themes, smallest window, security review, full regression, documents |

- Still to check by a person: a run with authorised applications from an outside network; macOS
- Accept when: the owner has reviewed the page, the sample reports and the evidence ZIP
- Verify: `tests/unit/test_direct_*.py`, `tests/ui/test_direct_*.py`; the steps in `TEST_REPORT.md`

### DAC-002

**Provider mapping, route status, filters and details per tool.** Asked for by the owner on 2026-12-27; ADR-040, DAC-14 to DAC-18.
Approved on the same day. Commit, packages and version change each still wait for the owner's word.

- Accept when: the owner has reviewed the pages and the sample reports
- Verify: `tests/integration/test_direct_routes.py`, `tests/ui/test_direct_access.py`

### DAC-003

**Combined Cloud WAF routing and direct access.** Asked for by the owner on 2026-12-27; ADR-041, DAC-19.
Approved on the same day. Commit, packages and version change each wait for the owner's word.

- Accept when: the owner has reviewed Overview, Results and the sample reports
- Verify: `tests/unit/test_direct_probe.py`, `test_direct_runs.py`, `test_direct_reports.py`, `tests/ui/test_direct_access.py`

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

### HOST-004

**Spreadsheet editing, Backup History and restore (ADR-038).** Includes the open points of HOST-003. The owner reviews it before a
commit or package.

- Files: `ui/pages/hosts_page.py`, `ui/components/hosts_*.py`, `core/hosts_document.py`, `services/hosts_backups.py`
- Accept when: on the real file, a range from Excel is pasted, saved with the UAC question and restored from Backup History; a
  refused question keeps the changes; saving works without a question when the application was started as administrator
- Verify: `TEST_REPORT.md`, without entries of the real file

### HOST-002

**Check the Hosts File page by hand.** The Windows part was confirmed by the owner on 2026-12-27; the rest
needs a Mac.

- Files: `platform/hosts_file.py`, `ui/pages/hosts_page.py`
- Accept when: on macOS
  (Apple Silicon and Intel), saving works through the system dialog, Finder selects the file and Terminal opens `nano` after the password
- Verify: `TEST_REPORT.md`, without entries of the real file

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

**Build and verify the macOS packages** with `scripts/macos/package.command` or the build workflow, then sign and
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
