# Test report

The latest verification only. Earlier results are in the [session logs](sessions/).

| | |
|---|---|
| Date | 2026-12-25 |
| Version | 1.1.0, from source |
| System | Windows 11 Home, build 10.0.26300 |
| Python and Qt | Python 3.13.13, Qt 6.12.1 |
| Command | `python -m pytest`, split into parts that ran in parallel |

## Automated tests

| Group | Passed | Failed | Skipped |
|---|---|---|---|
| `tests/unit` and `tests/integration` | 226 | 0 | 0 |
| `tests/ui` | 73 | 0 | 0 |
| **Total** | **299** | **0** | **0** |

`ruff check` found no problems. `ruff format --check` found no differences.

## Real nslookup on Windows

`scripts/smoke_real_nslookup.py --public`, with `example.com`, `www.iana.org`, `www.microsoft.com` and
reserved names only.

- System server: resolved, CNAME chain, NXDOMAIN and no records were recognised. A server that does not
  exist gave a timeout.
- Comparison of the system server and both addresses of Cloudflare, Google, Quad9 and OpenDNS: 27 of 27
  lookups completed without a retry, and the reported server was the requested one each time. All
  servers agreed. This network answered queries for a server that cannot exist in an earlier test
  (ISS-008), so this does not prove which server answered.
- The run was refused until it was confirmed.
- In a real Windows window with temporary data: new profile, three public example names pasted, no
  subnets, Run chosen at once and after 0.9 s. Both runs completed, every WAF status was Not Evaluated,
  history and all exports worked, and both profiles were complete after a restart.

## Defect reproduction

The reported "Add at least one valid domain first" was reproduced in 1.0.0 and in commit `7a8435e`, 0.7 s
or more after pasting (ISS-016). The new regression tests for it fail on that commit and pass now.

## User interface

- Pages and dialogs were rendered in both themes with synthetic data at 1280 x 820 and 1000 x 640.
  After the last layout changes, a selection was reviewed again: configuration, comparison, history,
  settings and four dialogs.
- Inspections without subnets were reviewed in both themes and in the small window.
- One page was also reviewed at 150% scaling (rendered, not on a real display).
- All text and status colours reach 4.5:1 on every surface (calculated by a test).
- 10,000 results: each measured action took less than one second.

## Platforms

| Area | Status | Evidence |
|---|---|---|
| Windows 11, from source | Verified | Tests, real lookups |
| Desktop shortcut | Verified | Its target, arguments and folder are correct. The same command, with a temporary data folder added, opened the window after 0.9 s and closed normally. The shortcut itself was not opened, because the owner's window was in use |
| Update of version 1 data | Verified | Tests, and a database written by the real 1.0.0 code: backup made, all rows kept, integrity check passed. The owner updated their own data; only the version number and the backup file were seen |
| Windows package | Not built | Version 1.0.0 was blocked, error 4551 (PKG-001) |
| Windows installer | Not tested | Script never compiled (PKG-003) |
| macOS, from source and packaged | Not tested | No Mac (MAC-001, PKG-002). On Windows only: script syntax, script logic with stand-in commands, content of the menu bar, macOS output written from documentation |

## Security review

| Area | Result |
|---|---|
| Shell and command injection | No shell. 11 hostile domains and 9 hostile server values were refused before a command was built |
| Public DNS | Confirmation enforced in the controller for runs and retries. Fixed: tunnelled IPv6 addresses counted as private (ISS-013) |
| Network and telemetry | No networking module is imported (tested). Only `nslookup`, and `scutil` on macOS, are started |
| Spreadsheet formulas, HTML, paths, import limits | Existing protection covers the new columns and names |
| SQLite | Parameters only. Fixed: damaged rows caused an unclear error (ISS-014) |
| Rate limit | 18 queries to three servers with six workers, retries and a 100 ms delay: smallest gap 102 ms |
| Git | Staged files were searched for names, addresses, credentials, data and build files: none found |

## Not tested

- VPN, internal DNS and a custom DNS server that answers (NET-001)
- Screen reader and a real high-DPI display (UI-002)
- Real localised Windows output (DNS-001)
- Windows 10 and other Windows 11 versions
