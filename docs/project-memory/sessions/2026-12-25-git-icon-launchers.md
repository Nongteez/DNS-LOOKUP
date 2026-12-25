# 2026-12-25: Git, icon and launchers (SETUP-001)

Includes TEST-002 and REPO-001.

- **Objective:** remove customer names, create a local repository, an original icon, a working Windows
  Desktop shortcut, and prepare macOS.
- **Initial state:** application complete, 169 tests passing, no repository, icon taken from Lucide.
- **Skills used:** none.
- **Files inspected:** project memory, `main.py`, `platform/desktop_path.py`, `packaging/`, tests,
  `.gitignore`.

## Files

**Created:** `.gitattributes`, `packaging/icon/` (`app.svg`, `app-small.svg`, `app.png`, `app.icns`),
`src/waf_dns_inspector/assets/app.ico`, `scripts/install_shortcut.ps1`, `scripts/macos/` (`common.sh`,
`setup.command`, `launch.command`, `build_app.command`), `tests/integration/test_launchers.py`.

**Modified:** `main.py`, `packaging/make_icon.py`, `packaging/waf_dns_inspector.spec`,
`packaging/installer.iss`, three test files (names and addresses only), project documents.

**Removed:** the old generated icon files in `packaging/` and `assets/`.

**Outside the repository:** the shortcut `WAF DNS Inspector.lnk` on the owner's Desktop.

## Summary

- A company name and two public addresses in tests were replaced with synthetic values.
- The application sets its own Windows taskbar identity; otherwise Python's icon is shown there.
- The macOS build uses the ICNS file and explains why it needs the Desktop folder.
- Decisions: ADR-012, ADR-013.

## Commands and results

- Three test groups in parallel: 176 passed, 0 failed. Ruff: clean.
- Shortcut started as by double-click: window after 5.5 s, only `pythonw.exe`, no console, correct icon,
  normal exit. No lookup was run. Checksums of the owner's data files did not change.
- Windows build with the new icon: succeeded, not started.
- macOS: syntax of the scripts, their logic with stand-in commands, and the macOS branch of the build
  file with stand-in functions. Nothing ran on a Mac.
- Before the commit, the staged files were checked for data, secrets, reports, build output and names.

## Issues

- The first ICO file had damaged corner pixels, because an image was freed while its bits were read.
  Fixed, with a test.
- New: ISS-012, the repository is inside OneDrive. Fixed: ISS-003, ISS-005.

## Remaining work and next step

DNS-002, DNS resolver selection. Agree its scope with the owner first.
