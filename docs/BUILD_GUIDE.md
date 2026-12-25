# Build guide

> Building a package needs the owner's approval. The last Windows build in `dist/` is version 1.0.0 and
> does not contain the current features.

Build on the system you build for; PyInstaller cannot cross-compile. The user of a package does not
need Python.

## Windows

```powershell
& "$HOME\.venvs\dns-inspector\Scripts\python.exe" -m PyInstaller packaging/dns_inspector.spec --noconfirm --workpath "$env:TEMP\dns-inspector-build" --distpath dist
```

The result is `dist\DNS Inspector\`. Distribute the whole folder. For an installer, compile
`packaging\installer.iss` with Inno Setup 6.

### Signing is required in practice

Smart App Control and similar policies block unsigned applications. This happened on the build
computer (Code Integrity events 3033 and 3077). Sign the `.exe` and the installer with your
organisation's code-signing certificate:

```powershell
signtool sign /fd SHA256 /tr http://timestamp.digicert.com /td SHA256 /a "dist\DNS Inspector\DNS Inspector.exe"
```

Do not switch off Smart App Control for this. Until the package is signed, start from source.

## macOS

These steps have not been run on a Mac yet. They need macOS and Python 3.12 or newer.

### Apple Silicon

The build is made for the processor of the Python that runs it. Use an arm64 or universal Python from
python.org or Homebrew; the scripts stop if Python is an Intel build. Build on an Intel Mac for Intel.

```sh
./scripts/macos/setup.command --dev
./scripts/macos/build_app.command
```

The result is `dist/DNS Inspector.app`. Drag it to Applications. PyInstaller adds a local (ad hoc)
signature, which is enough to start it on the Mac that built it.

### Distribute it to other Macs

Gatekeeper blocks applications that are not signed and notarised. This needs an Apple Developer ID:

```sh
codesign --deep --force --options runtime --sign "Developer ID Application: NAME" "dist/DNS Inspector.app"
hdiutil create -volname "DNS Inspector" -srcfolder "dist/DNS Inspector.app" -format UDZO dist/DNS-Inspector.dmg
xcrun notarytool submit dist/DNS-Inspector.dmg --keychain-profile PROFILE --wait
xcrun stapler staple dist/DNS-Inspector.dmg
```

## Names

The package, installer and bundle are called DNS Inspector (bundle identifier `local.dns-inspector`). The
installer keeps its `AppId`. Neither the installer nor the bundle has been built under this name. A build
of version 1.0.0 in `dist/` has the former name.

## Icon

The drawings are `packaging/icon/app.svg` and `app-small.svg` (32 pixels and less). After a change, run
`python packaging/make_icon.py`. It writes `app.png` and `app.icns` next to them, and
`src/dns_inspector/assets/app.ico`, which the window, the shortcut and the Windows package use.

## After building

Start the package with `--storage-dir` and an empty folder, create a profile, run a lookup, export
to Excel, close and reopen.
