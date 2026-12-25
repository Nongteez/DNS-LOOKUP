# Test report

The latest verification, for the release packages (PKG-003) and all uncommitted changes. The smoke test, copy, update, theme speed and results checks are from
REPO-003, ANA-001 and UI-003 to UI-008 on the same day. Earlier results are in the [session logs](sessions/).

| | |
|---|---|
| Date | 2026-12-25 |
| Version | 1.2.0, from source and as a Windows package |
| System | Windows 11 Home, build 10.0.26300 |
| Python and Qt | Python 3.13.13, Qt 6.12.1 |
| Command | `python -m pytest`, split into parts that ran in parallel |

## Automated tests

| Group | Passed | Failed | Skipped |
|---|---|---|---|
| `tests/unit` and `tests/integration` | 519 | 0 | 0 |
| `tests/ui` | 286 | 0 | 0 |
| **Total** | **805** | **0** | **0** |

`test_large_list_stays_responsive` is unreliable on this computer (ISS-021). It passed in the
last parallel run. For UI-008, commit `b6639fd` and the new code ran it 12 times each in turn: 2 and 4
failures, with the same time of 0.96 to 0.99 s for the whole test while the computer was calm.
Reading the filter options of 10,000 analysed rows took 0.22 s, applying a filter 0.02 s.

`ruff check` found no problems. `ruff format --check` found no differences.

## Windows packages (PKG-003)

On the development computer, which has Python and the source, but the package did not use them: `PATH` held only Windows
folders, and all loaded modules came from the package, Windows or Defender. Smart App Control was off. The packages are
unsigned. The lookups, analyses, exports and themes were checked with the build before the last one; only installer pages and
pictures changed after it.

| Check | Result |
|---|---|
| Build | Successful |
| Start of the installed and of the portable application | Verified |
| Install per user, Start Menu and Desktop shortcut to the installed `.exe`, Installed Apps, second install, refusal while open, uninstall, data kept | Verified with `test_installer.ps1`, using other names so that the owner's shortcut stayed |
| `Setup.exe` itself: install without Desktop shortcut, start, uninstall | Verified |
| Wizard pages Welcome, folder, tasks, summary | Seen. The finish page was used, but not recorded |
| Real lookups of `example.com` names with the system server, Cloudflare and Google, after the question about public DNS | Verified: 12 of 12 completed |
| Internal WAF, Cloud WAF and Custom Analysis applied; DNS Comparison and Resolver Comparison opened | Verified |
| Export to Excel, CSV and text; opening the storage folder | Verified |
| Both themes, restart with the same data, folder name with Thai letters and spaces | Verified |
| Existing data | Verified: the owner's folder was found and opened without conversion |
| Log without domains, addresses or profile names | Verified |
| First start with the default folder in the package | Not tested; tested from source only, because this computer has a remembered folder |
| Computer without Python and source, Windows 10, standard user, custom DNS server that answers | Not tested |
| Signed package | Blocked: no certificate |
| macOS application, DMG, workflow | Never built or run; only the syntax of the shell scripts was checked |

## Resolver selection in DNS Comparison (UI-011)

- Tests cover the default, mouse and keyboard, the minimum of two, columns, statuses, counts, bar, search, filter, sorting,
  open details, returning to the tab, reopening from history, and exports. No lookup is started.
- Screenshots of a real Windows window with six synthetic servers, in both themes at 1000 x 640 and 1366 x 768, were
  checked. The normal entry point also started with an empty temporary folder.
- Not checked: real lookups, macOS, a screen reader.

## Rule fields and resolver logos (ANA-003, UI-010)

- Tests cover loading, highlighting, independent check boxes, mouse and keyboard, drafts, saving with Apply, copies of
  built-in providers, invalid and empty rules, unchanged earlier analyses, and the question when closing.
- In a real Windows window with temporary data and synthetic answers, in both themes: rules were edited by mouse and
  keyboard, kept after switching, saved and applied. No lookup was started. The normal entry point also started with an
  empty temporary folder.
- A test measures the spacing of 16 and 6 px and the field height of 100 px in both themes.
- In the last full run 777 of 778 passed. The failure (edited provider scrolled out of the list) was fixed, and all tests
  that use the panel passed again; the full suite was not repeated, because another session was changing the same folder.
- Screenshots at 1000 x 640, 1366 x 768 and 1920 x 1040 were checked. At 1366 x 768 with results both fields shrink to two lines and the
  list scrolls. At 1000 x 640 a click on a provider scrolls to the fields.
- Logos of all built-in resolvers, System default, and a custom server with and without an image were compared with the
  component of the configuration. Logos and names are not cut off at 1000 and 1366 pixels.

## Cloud WAF (ANA-002)

- Tests cover overlapping matches, unique domains, several DNS servers, "Not used" against NXDOMAIN, timeout, SERVFAIL and
  missing CNAMEs, the selection per profile, filters, search, history, all three export formats and records of one provider.
- Screenshots in both themes at 1000 x 640, 1366 x 768 and 1920 x 1040 were checked. With five providers at 1000 x 640
  the table shows about two and a half rows.
- 10,000 domains with four providers: 0.68 s to analyse, 0.12 s for the statistics.
- All data was synthetic. No real lookup and no macOS test.

## Messages (UI-009)

A script with synthetic data exported xlsx, csv and txt from all six result tabs in a hidden window. After each export
the message was centred (1 px rounding) and 24 px from the bottom. The analysis tabs and DNS Results ran in both
themes, the two comparison tabs in the light theme. Screenshots at 1366 x 860 and 1000 x 640 were checked.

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
| Windows package | Verified, unsigned | See [above](#windows-packages-pkg-003). Version 1.0.0 was blocked by Smart App Control, error 4551 (PKG-001) |
| Windows installer | Verified, unsigned | See above |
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
