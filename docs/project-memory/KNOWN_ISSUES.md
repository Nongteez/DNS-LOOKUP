# Known issues

Limitations that concern users are explained in the
[user guide](../USER_GUIDE.md#known-limitations). No automated test currently fails.

| ID | Issue | Component | Severity | Status | Task |
|---|---|---|---|---|---|
| ISS-001 | Unsigned Windows package is blocked | Packaging | High | Open | PKG-001 |
| ISS-002 | macOS is unverified | Platform | High | Open | MAC-001 |
| ISS-003 | Company name in tests | Tests | Medium | Fixed 2026-12-25 | TEST-002 |
| ISS-004 | Low contrast on selected and hovered rows | UI | Medium | Open | UI-001 |
| ISS-005 | No version control | Repository | High | Fixed 2026-12-25 | REPO-001 |
| ISS-006 | Windows `nslookup` ignores NRPT rules | DNS engine | Medium | Limitation | NET-001 |
| ISS-007 | Localised Windows errors are not recognised | DNS parser | Low | Limitation | DNS-001 |
| ISS-008 | An interceptor can answer in place of the DNS server | DNS engine | Low | Limitation | None |
| ISS-009 | Only the last attempt's raw output is kept | History | Low | By design | None |
| ISS-010 | Some backups are never removed | Storage | Low | Open | None |
| ISS-011 | A message can cover controls in a small window | UI | Low | Open | None |
| ISS-012 | Git repository inside OneDrive | Repository | Medium | Open | REPO-002 |

### ISS-001

- Reproduce: start `dist\WAF DNS Inspector\WAF DNS Inspector.exe` on a computer with Smart App
  Control switched on. Windows reports error 4551; Code Integrity logs events 3033 and 3077.
- Workaround: start from source. Do not switch off Smart App Control.
- Resolution: sign the package.

### ISS-002

- Everything specific to macOS was written from documentation and tested with synthetic output.
- Workaround: none.
- Resolution: test on a Mac.

### ISS-004

Calculated from `ui/themes/tokens.py`; the target for normal text is 4.5:1.

| Theme | Text | Background | Ratio |
|---|---|---|---|
| Light | `success` | `selected` | 4.24 |
| Light | `success` | `hover` | 4.41 |
| Light | `text_muted` | `selected` | 4.45 |
| Dark | `error` | `selected` | 4.12 |
| Dark | `text_muted` | `selected` | 4.14 |

- Effect: slightly harder to read. An icon and a word still show the status.
- Resolution: adjust the tokens.

### ISS-006

- Some VPNs send only certain names to an internal server through the Name Resolution Policy Table.
  `nslookup` does not read it, so internal names can fail while browsers work.
- Workaround: enter the internal DNS server as the custom server.

### ISS-007

- Effect: status Error with "Unrecognised output" and the raw text, never a wrong match.
- Resolution: add tested samples for each language.

### ISS-008

- Observed on the development network: a query to a documentation address, where no server can exist,
  was answered.
- Effect: the server shown is the one that was asked, not proof of who answered.

### ISS-009

- When a lookup is retried, the retry count is kept but the output of earlier attempts is not.

### ISS-010

- The ten newest automatic daily backups are kept. Backups made by the user, before a migration and
  before a restore stay until the user deletes them.
- Workaround: delete old files in the `backups` folder.

### ISS-011

- Reproduce: at 1000 x 640, open Configuration directly after an inspection ends. The completion
  message lies over the lower edge of the panels until it disappears.
- Workaround: wait or scroll.

### ISS-012

- The project folder, including `.git`, is synchronised by OneDrive. It can lock or duplicate files
  during Git operations, restore old versions, or turn files into online-only placeholders. Everything
  in the folder is also copied to the OneDrive account, including files that Git ignores.
- No damage has been seen.
- Workaround: let OneDrive finish before switching computers; keep only one computer working on the
  folder; run `git fsck` if something looks wrong.
- Resolution: REPO-002.
