# Build guide

For the people who build and release the packages. Users read the
[installation part of the user guide](USER_GUIDE.md#install). Never give a build to others without the
owner's approval.

A package is built on the system it is made for; PyInstaller cannot cross-compile. Users of a package need
no Python. All builds use one folder instead of one file (ADR-035).

| Package | Built on | Command | State on 2026-12-27 |
|---|---|---|---|
| Windows x64 installer and portable ZIP | Windows x64 | `scripts\windows\build.ps1` | Built and tested, unsigned |
| macOS arm64 DMG and ZIP | Apple Silicon Mac | `scripts/macos/package.command` | Built and checked by GitHub Actions, unsigned |
| macOS x64 DMG and ZIP | Intel Mac | `scripts/macos/package.command` | Built and checked by GitHub Actions, unsigned |
| All of them | GitHub Actions | `.github/workflows/build.yml` | In use |

## Results

```text
dist/
  windows/    DNS-Inspector-VERSION-Windows-x64-Setup.exe, ...-Portable.zip, BUILD-INFO.txt
  macos/      DNS-Inspector-VERSION-macOS-ARCH.dmg, ...-ARCH.zip, BUILD-INFO-ARCH.txt
  checksums/  SHA256SUMS.txt
```

Git ignores `dist/`. The scripts replace an existing package only with `-Force` or `--force`. `BUILD-INFO`
names the source revision and says whether the build is signed; `-modified` after the revision means that
the source had uncommitted changes. The installed application writes the same revision to its log.
`dist/WAF DNS Inspector/` is an old build of version 1.0.0 and is not touched.

The version comes only from `src/dns_inspector/__init__.py`; a test checks that `pyproject.toml` is equal.
`packaging/constraints.txt` pins every dependency. Update it on purpose, then test again.

## Windows

Needed: Windows x64, x64 Python 3.12 or newer, and Inno Setup 6 for the installer.

```powershell
py -3.13 -m venv "$HOME\.venvs\dns-inspector"
```

```powershell
& "$HOME\.venvs\dns-inspector\Scripts\python.exe" -m pip install -c packaging\constraints.txt -e ".[dev]"
```

```powershell
winget install --id JRSoftware.InnoSetup --exact --scope user
```

```powershell
.\scripts\windows\build.ps1
```

`-Target App`, `Portable` or `Installer` builds one part. The script starts the packaged application with
`--self-check` before it packs anything. It leaves out the network and software OpenGL parts of Qt, which
the application never uses.

`scripts\windows\test_installer.ps1` installs, starts, updates and uninstalls the package and checks each
step. It stops if DNS Inspector is already installed or has a shortcut. On a computer in use, test with other
names; this touches nothing of the real application:

```powershell
.\scripts\windows\test_installer.ps1 -TestNames -SourceDir "$env:TEMP\dns-inspector-build\dist\DNS Inspector"
```

Never change the `AppId` in `packaging/installer.iss`: updates find the installed version by it.

### Sign the Windows packages

Unsigned files are reported by SmartScreen and blocked by Smart App Control and similar policies. That
happened on the build computer with version 1.0.0 (Code Integrity events 3033 and 3077). Smart App Control
was off there when 1.2.0 and 2.0.0 were tested, so this problem is **not solved**. Never switch off a protection, and
never ask users to.

1. Get a code-signing certificate that Windows trusts, and install it in the certificate store of the user.
2. Install the signing tools of the Windows SDK (`signtool.exe`).
3. Give the thumbprint. The certificate and its password stay out of the project.

```powershell
.\scripts\windows\build.ps1 -Force -Thumbprint YOUR_CERTIFICATE_THUMBPRINT
```

This signs, with a time stamp, the application, bundled files that have no valid signature, the installer
and the uninstaller. The signing part was written but never run, because there is no certificate.

## macOS

macOS uses PySide6 6.11 and Windows 6.12, see `packaging/constraints.txt`: the Python parts of PySide6 6.12 are built for macOS 26,
those of 6.11 for macOS 15. `test_package.command` names every file that needs a newer system than the bundle says.

Needed: macOS 15 or newer, Python 3.12 or newer from python.org or
Homebrew. The build is for the processor of the Python that runs it. These steps ran only on the build
computers of GitHub.

```sh
./scripts/macos/setup.command --dev
./scripts/macos/package.command
```

`test_package.command` then checks the DMG and the ZIP: layout, processor type, bundled libraries, minimum macOS version,
signature seal, icon, start, storage, log and reports. It uses a temporary data folder and installs nothing. With
`--lookup example.com` it also sends one DNS query. It does not replace a test by a person on a Mac.

`build_app.command` builds only `build/macos/DNS Inspector.app`. Both check that the application starts. The
bundle identifier is `local.dns-inspector`; do not change it after the first release, because macOS ties
permissions to it.

### Sign and notarise the macOS packages

Gatekeeper blocks applications that are not signed and notarised. This needs a paid Apple Developer
membership, which is the owner's decision. The credentials stay in the keychain:

```sh
xcrun notarytool store-credentials dns-inspector
export DNS_INSPECTOR_SIGN_IDENTITY="Developer ID Application: NAME (TEAM)"
export DNS_INSPECTOR_NOTARY_PROFILE=dns-inspector
./scripts/macos/package.command --force
```

The script signs with the hardened runtime and the one entitlement in `packaging/macos/entitlements.plist`,
notarises and staples the application and the disk image, and asks Gatekeeper. Without the variables the
result has only a local signature and is a test build.

## GitHub Actions

`.github/workflows/build.yml` tests and builds all packages. Start it by hand (**Actions > Build packages >
Run workflow**, where you can choose one system) or push a tag such as `v2.0.0`, which must equal the version.
A push to the branch `build/macos` builds only the macOS packages, a push to `build/release` builds all. It publishes nothing. The macOS packages are built on macOS 15 and also get `test_package.command`; its log,
a screenshot and the signature are kept as `evidence-macos-ARCH`.

Optional repository secrets for signing. Without them the run makes test builds.

| Secret | Content |
|---|---|
| `WINDOWS_CERTIFICATE_BASE64`, `WINDOWS_CERTIFICATE_PASSWORD` | PFX file and its password |
| `MACOS_CERTIFICATE_BASE64`, `MACOS_CERTIFICATE_PASSWORD`, `MACOS_SIGN_IDENTITY` | P12 file, password, identity name |
| `MACOS_NOTARY_KEY_BASE64`, `MACOS_NOTARY_KEY_ID`, `MACOS_NOTARY_ISSUER_ID` | App Store Connect API key |

To get the packages: open the finished run, download **DNS-Inspector-all-packages** under Artifacts, unpack
it into `dist/` and compare the checksums. In a public repository everyone who is signed in to GitHub can
download these files.

### Draft release

`.github/workflows/draft-release.yml` makes a **draft** of a GitHub release; it cannot publish one (ADR-042):

1. Push the release commit to `build/release` and wait until the run has succeeded.
2. Push the same commit to `release/draft`. The workflow takes the packages of that run, checks that all of them come from this
   commit and fit their checksums, and makes the draft with the text of `docs/releases/VERSION.md`. An earlier draft of the same
   version is replaced. A published release is never changed.
3. The owner reviews the draft on GitHub. Publishing it by hand also makes the tag.

## Checksums

```powershell
Get-FileHash .\DNS-Inspector-2.0.0-Windows-x64-Setup.exe
```

```sh
shasum -a 256 -c SHA256SUMS.txt --ignore-missing
```

Write the file again after adding packages by hand: `python packaging/release_info.py checksums dist`.

## Pictures

The drawings are `packaging/icon/app.svg` and `app-small.svg` (32 pixels and less). After a change, run
`python packaging/make_icon.py`. It writes the icons, the installer pictures and
`src/dns_inspector/assets/app.ico`, which the window, the shortcut and the Windows package use.
`python packaging/macos/make_background.py` draws the background of the disk image.

## Before a release

1. Commit, so that the revision has no `-modified`. Run all tests and Ruff.
2. Choose the license (LIC-001). `LICENSE` grants no rights yet.
3. Build signed packages and check the signatures.
4. On a computer without Python and without earlier data: install, start, accept the data folder, run a
   lookup, apply an analysis, export, restart, install again, uninstall. The data folder must remain.
5. Do the same on an Apple Silicon and on an Intel Mac.
6. Record the results in [TEST_REPORT.md](project-memory/TEST_REPORT.md) and get the owner's approval.
