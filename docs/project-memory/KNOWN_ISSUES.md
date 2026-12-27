# Known issues

Limitations that concern users are explained in the
[user guide](../USER_GUIDE.md#known-limitations). No automated test currently fails.

| ID | Issue | Component | Severity | Status | Task |
|---|---|---|---|---|---|
| ISS-001 | Unsigned Windows package can be blocked | Packaging | High | Open | PKG-001 |
| ISS-002 | macOS was checked only by scripts on build computers, never by a person | Platform | High | Open | MAC-001 |
| ISS-003 | Company name in tests | Tests | Medium | Fixed 2026-12-25 | TEST-002 |
| ISS-004 | Low contrast on selected and hovered rows | UI | Medium | Fixed 2026-12-25 | UI-001 |
| ISS-005 | No version control | Repository | High | Fixed 2026-12-25 | REPO-001 |
| ISS-006 | Windows `nslookup` ignores NRPT rules | DNS engine | Medium | Limitation | NET-001 |
| ISS-007 | Localised Windows errors are not recognised | DNS parser | Low | Limitation | DNS-001 |
| ISS-008 | An interceptor can answer in place of the DNS server | DNS engine | Low | Limitation | None |
| ISS-009 | Only the last attempt's raw output is kept | History | Low | Fixed 2026-12-25 | DNS-002 |
| ISS-010 | Some backups are never removed | Storage | Low | Fixed 2026-12-25 | DNS-002 |
| ISS-011 | A message can cover controls in a small window | UI | Low | Fixed 2026-12-25 | DNS-002 |
| ISS-012 | Git repository inside OneDrive | Repository | Medium | Open | REPO-002 |
| ISS-013 | Tunnelled IPv6 forms of public servers needed no confirmation | DNS engine | Medium | Fixed 2026-12-25 | DNS-002 |
| ISS-014 | Damaged rows in the database caused an unclear error | Storage | Low | Fixed 2026-12-25 | DNS-002 |
| ISS-015 | System default can be a public server | DNS engine | Low | Limitation | None |
| ISS-016 | Autosave stored nothing; Run then found no domains | UI | High | Fixed 2026-12-25 | TEST-004 |
| ISS-017 | Closing after a failed save lost changes without a question | UI | Medium | Fixed 2026-12-25 | TEST-004 |
| ISS-018 | Letters such as "ß" were changed to another domain name | Validation | Low | Fixed 2026-12-25 | TEST-004 |
| ISS-019 | Closing during an export or analysis could cut it off | Storage | Low | Fixed 2026-12-25 | ANA-001 |
| ISS-020 | `nslookup` does not always show the whole CNAME chain | DNS engine | Low | Limitation | None |
| ISS-021 | The speed test with 10,000 rows can exceed its limit of one second | Tests | Low | Fixed 2026-12-27 | PKG-006 |
| ISS-022 | A database backup does not contain the images of reference profiles | Storage | Low | Limitation | None |
| ISS-023 | Provider presets are incomplete and can become outdated | Analysis | Low | Limitation | None |
| ISS-024 | Unsaved edits of a reference profile exist only in memory | UI | Low | Limitation | None |
| ISS-026 | Without access to the Desktop, the first start failed; a choice that could not be saved locked the folder | Storage | Medium | Fixed 2026-12-25 | PKG-003 |
| ISS-027 | Hosts File: the macOS actions were tested only with simulated calls | Platform | Medium | Open | HOST-002 |
| ISS-028 | Hosts File: saving from a package with the real UAC question was not tested; its helper refuses a wrong checksum | Platform | Medium | Open | HOST-004 |
| ISS-029 | Unsaved changes of the Hosts file exist only in memory; leaving the page and closing ask first | UI | Low | Limitation | None |
| ISS-030 | A missing Hosts file cannot be created or restored by the application | Platform | Low | Limitation | None |
| ISS-031 | A change of only the permissions (Windows ACL) is noticed with Refresh or when saving | Platform | Low | Limitation | None |
| ISS-032 | Raw text above 200,000 characters has no colours; at 1000 × 640 the table shows few rows | UI | Low | Limitation | None |
| ISS-025 | A profile made in Custom Analysis was analysed as Custom Analysis from the Cloud WAF tab | UI | Medium | Fixed 2026-12-25 | ANA-003 |

### ISS-001

- Reproduce: start `dist\WAF DNS Inspector\WAF DNS Inspector.exe` on a computer with Smart App
  Control switched on. Windows reports error 4551; Code Integrity logs events 3033 and 3077.
- Workaround: start from source. Do not switch off Smart App Control.
- On 2026-12-25 Smart App Control was off on the development computer, and the unsigned 1.2.0 package ran. This does not
  solve the issue: other computers can still block it.
- Resolution: sign the package.

### ISS-002

- Everything specific to macOS was written from documentation and tested with synthetic output.
- Workaround: none.
- Resolution: test on a Mac.

### ISS-006

- Some VPNs send only certain names to an internal server through the Name Resolution Policy Table.
  `nslookup` does not read it, so internal names can fail while browsers work.
- Workaround: add the internal DNS server as Custom DNS.

### ISS-007

- Effect: status Error with "Unrecognised output" and the raw text, never a wrong match.
- Resolution: add tested samples for each language.

### ISS-008

- Observed on the development network: a query to a documentation address, where no server can exist,
  was answered.
- Effect: the server shown is the one that was asked, not proof of who answered.

### ISS-012

- The project folder, including `.git`, is synchronised by OneDrive. It can lock or duplicate files
  during Git operations, restore old versions, or turn files into online-only placeholders. Everything
  in the folder is also copied to the OneDrive account, including files that Git ignores.
- No damage has been seen.
- Workaround: let OneDrive finish before switching computers; keep only one computer working on the
  folder; run `git fsck` if something looks wrong.
- Resolution: REPO-002.

### ISS-015

- If the computer or its router uses a public DNS server, System default sends names there, exactly as
  every other program does. The application asks for confirmation only for servers it selects itself.
- Workaround: choose an internal server as Custom DNS.

### ISS-016

- Reproduce (old code): new profile, paste domains, wait one second, choose Run NSLookup. The page shows
  the domains, but the application says "Add at least one valid domain first". Leaving the page after
  that second lost the changes.
- Cause: `flush()` asked the autosave timer whether changes were pending. A single-shot timer is already
  inactive when it fires, so autosave always returned without saving. Existing tests acted before the
  timer fired.
- Fix: a separate flag records unsaved changes, and a run analyses the current text first.
- Evidence: `test_run_after_editing.py`. These tests fail on commit `7a8435e`.

### ISS-021

- `test_large_list_stays_responsive` took 1.1 to 1.3 s for one action on 2026-12-25 and failed, also alone.
- Commit `f469182` failed the same way in the same minutes, so UI-005 did not cause it. The same test passed
  earlier that day; the speed of the computer changes. It passed again
  later. The limit was not raised.
- For UI-008 it failed 2 of 12 times with commit `b6639fd` and 4 of 12 times with the new code, run in turn.
- Cause: every comparison of a sort read two cells through the general model function. Fixed on 2026-12-27 with prepared sort values
  and without sorting for the stored order. On battery with a slow processor: opening 1.7 s before, 0.05 s after.

### ISS-022

- Images are files in `assets/providers` of the storage folder. After a restore on another computer the general icon is
  shown until that folder is copied. Unused images are never removed, because old analyses may show them.

### ISS-023

- They hold only documented names (ADR-030). Not covered: other services, AWS China, Azure Government, the older
  `radwarecloud.com` names, and address ranges of AWS, Azure and Radware.
- Effect: no logo and Not Matched, never a wrong provider. Workaround: a reference profile with the missing entries.

### ISS-024

- After a crash the edits since the last Save are gone; closing the window normally asks first. Manual rules are not
  affected, they are saved automatically. Applied rules are always in the analysis and can be saved from Rules Used.

### ISS-025

- Only in uncommitted code. If such a profile was the first selected provider, the analysis was stored for the other module.
- Fix: `ProvidersPanel.selection` uses its own module. Evidence: `test_a_profile_of_the_other_tab_stays_a_cloud_analysis`.

### ISS-026

- If the system refused access to the Desktop, looking for earlier data ended the start with an error. If `location.json`
  could not be written, the storage stayed locked and the application asked for a folder again without success.
- Fix: refused access counts as "no data", and the reason and another folder are shown. Evidence: `test_release.py`.

### ISS-020

- Which aliases are printed depends on the operating system and the DNS server.
- Effect: a Radware CNAME rule can give Not Matched or Insufficient Data although the chain exists. Check
  the raw output before drawing conclusions.
