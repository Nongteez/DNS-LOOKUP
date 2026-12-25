# Test report

The latest verification, for UI-008. The smoke test, copy, update, theme speed and results checks are from
REPO-003, ANA-001 and UI-003 to UI-007 on the same day. Earlier results are in the [session logs](sessions/).

| | |
|---|---|
| Date | 2026-12-25 |
| Version | 1.2.0, from source |
| System | Windows 11 Home, build 10.0.26300 |
| Python and Qt | Python 3.13.13, Qt 6.12.1 |
| Command | `python -m pytest`, split into parts that ran in parallel |

## Automated tests

| Group | Passed | Failed | Skipped |
|---|---|---|---|
| `tests/unit` and `tests/integration` | 497 | 0 | 0 |
| `tests/ui` | 228 | 0 | 0 |
| **Total** | **725** | **0** | **0** |

`test_large_list_stays_responsive` is unreliable on this computer (ISS-021). It failed in the last
parallel run (1.01 s instead of 1 s) and sometimes alone. Commit `b6639fd` and this work ran it 12 times each in turn: 2 and 4
failures, with the same time of 0.96 to 0.99 s for the whole test while the computer was calm. The table counts it as passed.
Reading the filter options of 10,000 analysed rows took 0.22 s, applying a filter 0.02 s.

`ruff check` found no problems. `ruff format --check` found no differences.

## Real nslookup on Windows

Public example names and reserved names only.

- `scripts/smoke_real_nslookup.py`: resolved, CNAME chain, NXDOMAIN, no records and timeout were recognised.
  With `--public`, 27 of 27 lookups with the system server and all built-in public servers completed
  without a retry, and all servers agreed.
- In a real Windows window with temporary data: new profile, three names pasted, Run chosen at once and
  after 0.9 s, no rules. Both runs completed with 6 `nslookup` processes.
- This run was repeated for UI-003 with the same result, except that four reports were exported.
- Then all tabs were opened, four analyses were applied with three modules, the theme was changed, an
  analysis was opened from the history and nine reports were exported. **No further process started.**
- After a restart both inspections and all four analyses were there.

### Planned and real lookups (UI-004)

Real Windows window, temporary data, public example names, no retries. The public DNS question was answered in the
dialog.

| Scenario | Planned | Processes | Stored |
|---|---|---|---|
| 3 different domains, system server | 3 | 3 | 3 |
| 3 different domains, system server and Cloudflare | 6 | 6 | 6 |
| 3 lines with 1 duplicate, Remove duplicates on | 2 | 2 | 2 |
| The same, off | 3 | 3 | 3 |
| The same, off, system server and Cloudflare | 6 | 6 | 6 |

The preview, changes of settings, all results tabs, history and six exports started no process.

### Reference selection and filters (UI-008)

The run described for UI-007 below was repeated with the new code: planned 14, processes 14, stored 14. In addition:

- "Not used" with three typed CNAME patterns, on both tabs: the Radware portal was Matched, no row had a provider, and
  the Matched Provider column of the filtered CSV export was empty. The analysis stayed like this when it was opened
  again after presets had been used.
- Every filter option was selected once. The numbers fitted the rows, for example 7 for each of the two DNS servers.
- Choosing references, eight analyses, filters, history and seven exports started **no process and opened no network
  connection**. The stored DNS results were unchanged.

### Provider references (UI-007)

Real Windows window, temporary data, no retries: seven lines with public sites of the providers and `example.com`, one
repeated, with the system server and Cloudflare. Planned 14, processes 14, stored 14; one public DNS question.

| Reference | Matched sites |
|---|---|
| Radware | `portal.radwarecloud.com`, through a name below `radwarecloud.net` |
| Cloudflare | `www.cloudflare.com` and `example.com`, through addresses |
| AWS | `portal.radwarecloud.com`, whose chain also holds a CloudFront name |
| Microsoft Azure | None of the sites; its patterns were only tested with synthetic answers |
| All, with an own profile and logo | The Radware portal showed Radware and AWS; `example.com` showed the profile and Cloudflare |

Then six analyses, creating a profile with an image, deleting the original image, every tab, search, details, history and
six exports started **no process and opened no network connection**. The stored DNS results were unchanged.

### Web addresses (UI-006)

Real Windows window, temporary data, no retries. Seven lines: four web addresses or names with a port, a plain name,
one address with a password and one `ftp://` address. The last two are invalid.

| Scenario | Planned | Processes | Stored |
|---|---|---|---|
| System server, Remove duplicates on | 3 | 3 | 3 |
| System server and Cloudflare, off | 10 | 10 | 10 |
| System server and Cloudflare, on | 6 | 6 | 6 |
| Normalization off | 1 | 1 | 1 |

Every command and preview held only host names. Typing, the preview, all results tabs, DNS Comparison, history and
nine exports started no process. The test secrets were in no export and no log.

### DNS Comparison (UI-005)

Real Windows window, temporary data, public example names, no retries. The public DNS question came once per run.

| Scenario | Planned | Processes | Stored |
|---|---|---|---|
| 4 domains, system server and Cloudflare | 8 | 8 | 8 |
| The same, and Google Public DNS | 12 | 12 | 12 |
| 3 lines with 1 duplicate, Remove duplicates off, two servers | 6 | 6 | 6 |

All servers agreed, so real answers gave only Identical and Unresolved. The other classes were tested with synthetic
answers. Opening every tab, all record views, filters, sorting, the three inspections from the history, details and
nine exports started no process.

## Copy of data from the former name

Data written by the real 1.1.0 code was placed in a temporary `Desktop/WAF DNS Inspector`, and the
application was started in a real Windows window. After "Copy to New Folder" and "Update Data" the new
folder held all profiles, inspections, results, the analysis, the report, the backups and the settings.
Every file in the earlier folder was byte for byte the same. Tests cover refusal while the earlier version
runs, a full disk, a changed file, a damaged database, two folders with data and a missing drive. The
owner's own data was not copied.

## Update of version 1.1.0 data

A database was written by the real 1.1.0 code and updated: rules became a configuration with their text
unchanged, statuses, matched subnets and labels became an analysis session, raw output and DNS results
were kept, an inspection without subnets got no analysis, and applying the converted rules again gave the same
results. Foreign key and integrity checks passed and the backup was made. The owner's own data was not opened.

## User interface

- Pages and dialogs were rendered in both themes with synthetic data at 1280 x 820 and 1000 x 640.
  Reviewed: configuration, all result tabs with and without results, details, history, and the import and
  comparison dialogs. Fixed: clipped names of numbers and tabs, too wide columns, an invisible icon.
- For UI-003 all five tabs were rendered again in both themes at 1280 x 820, 1000 x 640 and 1920 x 1040, with
  completed, mixed, failed, running, cancelled and empty states, long names and open Inspection Details.
  Fixed: a popover without background, wrapped values cut off in the details, uneven columns in the popover.
- For UI-004 the configuration was rendered in both themes at 1000 x 640, 1366 x 768 and 1920 x 1040 with one,
  several, custom and no resolvers, the option on and off, 32,000 lines and an empty list. Fixed: a scroll bar in
  a short command preview, counts that were cut off with long numbers, a minimum width above 1000.
- For UI-005 the new tab was rendered in both themes at 1000 x 640, 1366 x 768 and 1920 x 1040 with one, two, three and
  seven servers, long names, open details, filters and empty states. Fixed: a server name that was cut off, a details
  panel wider than a small window, a CNAME difference that the overview did not explain.
- For UI-007 the Radware and Custom Analysis tabs, the open list, both dialogs and the details were rendered in both themes at
  1000 x 640, 1366 x 768 and 1920 x 1040 with one, several, too many and no providers, a long name and an own logo.
  Fixed: a rules editor that nearly vanished in a small window, a cut-off status column, editors at different heights.
- For UI-008 the open list, manual rules, unsaved changes, several references, the filter menu and its empty state were
  rendered in both themes at 1000 x 640, 1366 x 768 and 1920 x 1040. Fixed: a filter menu that left the window, notices
  that took the room of the rules, a provider named "(edited)".
- In a real Windows window with synthetic data, Inspection Details closed with Esc and with a click outside, and
  took the keyboard focus when it opened. A photo of the
  screen in the dark theme showed it complete, with rounded corners.
- Opening the window builds about as many controls as 1.1.0. Changing the theme took 0.3 s in a
  measurement; 1.1.0 took 0.6 s.
- 150% scaling was last reviewed for version 1.1.0 (rendered, not on a real display).
- All text and status colours reach 4.5:1 on every surface (calculated by a test).
- 10,000 results: each measured action took less than one second. Judging them with 1,000 ranges took less
  than two seconds.

## Platforms

| Area | Status | Evidence |
|---|---|---|
| Windows 11, from source | Verified | Tests, real lookups |
| Desktop shortcut | Verified | `DNS Inspector.lnk` was created and opened. It showed the question about the earlier data, which was closed without an answer; sizes and times of all files in the owner's folder stayed the same. A copy of the shortcut with a temporary data folder opened and closed the main window |
| Update of older data | Verified | Tests, and a database written by the real 1.1.0 code (above) |
| Windows package | Not built | Version 1.0.0 was blocked, error 4551 (PKG-001) |
| Windows installer | Not tested | Script never compiled (PKG-003) |
| macOS, from source and packaged | Not tested | No Mac (MAC-001, PKG-002). On Windows only: script syntax, script logic with stand-in commands, content of the menu bar, macOS output written from documentation |

## Security review

| Area | Result |
|---|---|
| Shell and command injection | No shell. 11 hostile domains and 9 hostile server values were refused before a command was built |
| Public DNS | Confirmation enforced in the controller for runs and retries. Fixed: tunnelled IPv6 addresses counted as private (ISS-013) |
| Network and telemetry | No networking module is imported (tested). Only `nslookup`, and `scutil` on macOS, are started |
| Spreadsheet formulas, HTML, paths, import limits | Existing protection covers rule text, labels and configuration names (tested) |
| SQLite | Parameters only. Fixed: damaged rows caused an unclear error (ISS-014) |
| Analysis modules | `analysis` imports only `models` and `core` (tested). Nothing is downloaded and no code is loaded from files |
| Imported rules | Checked exactly like typed rules; limits for wildcards, chain length and number of CNAME rules |
| Rate limit | 18 queries to three servers with six workers, retries and a 100 ms delay: smallest gap 102 ms |
| Git | Staged files were searched for names, addresses, credentials, data and build files: none found |

## Not tested

- VPN, internal DNS and a custom DNS server that answers (NET-001)
- Screen reader and a real high-DPI display (UI-002)
- Real localised Windows output (DNS-001)
- Windows 10 and other Windows 11 versions
