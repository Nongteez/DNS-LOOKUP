# Test report

The latest verification only. Earlier results are in the [session logs](sessions/).

| | |
|---|---|
| Date | 2026-12-25 |
| System | Windows 11 Home, build 10.0.26300 |
| Python and Qt | Python 3.13.13, Qt 6.12.1 |
| Command | `python -m pytest`, with the three groups run in parallel |

## Automated tests

| Group | Passed | Failed | Skipped |
|---|---|---|---|
| `tests/unit` | 98 | 0 | 0 |
| `tests/integration` | 54 | 0 | 0 |
| `tests/ui` | 24 | 0 | 0 |
| **Total** | **176** | **0** | **0** |

## Static analysis

`ruff check` found no problems. `ruff format --check` found no differences. A wheel builds and
contains the icons and the migration, with a deprecation warning (PKG-004).

## User interface

- Pages rendered in both themes with synthetic data, at 1280 x 820 and 1000 x 640. All were reviewed
  during development. After the last layout change only the light Profiles page and the dark
  Configuration page at minimum size were reviewed again; that review found ISS-011.
- Contrast calculated for the theme colours: five pairs below 4.5:1 (ISS-004, UI-001).
- 10,000 results: each measured action took less than one second.

## Platforms

| Area | Status | Evidence |
|---|---|---|
| Windows 11, from source | Verified | Application started, real lookups run and saved |
| Real `nslookup` on Windows | Verified | Public names: resolved, CNAME chain, NXDOMAIN, no records, timeout |
| Desktop shortcut | Verified | Started as by double-click: window after 5.5 s, `pythonw.exe`, no console window, own icon, closed normally. Checksums of all user data files were the same before and after |
| Windows package | Blocked | Built again with the new icon, not started. The earlier build was blocked, error 4551 (PKG-001) |
| Windows installer | Not tested | Script never compiled (PKG-003) |
| macOS, from source and packaged | Not tested | No Mac available (MAC-001, PKG-002). On Windows only: script syntax, script logic with stand-in commands, the macOS branch of the build file, structure of the ICNS file |

## Not tested

- VPN, internal DNS and a custom DNS server that answers (NET-001)
- Dropping files, copy actions, first launch, daily backup (TEST-001)
- Screen reader and high-DPI display (UI-002)
- Real localised Windows output (DNS-001)
- Windows 10 and other Windows 11 versions
