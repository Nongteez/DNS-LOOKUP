# PyInstaller build for Windows and macOS. See docs/BUILD_GUIDE.md.
# One folder instead of one file: it starts without unpacking to a temporary folder, virus scanners
# object to it less often, and the Qt libraries stay replaceable, as their license asks.
import os
import sys
from importlib.metadata import distribution
from pathlib import Path

ROOT = Path(SPECPATH).parent
sys.path.insert(0, str(ROOT / "packaging"))
import release_info

PACKAGE = ROOT / "src" / "dns_inspector"
MAC = sys.platform == "darwin"
ICON = ROOT / "packaging" / "icon" / "app.icns" if MAC else PACKAGE / "assets" / "app.ico"
NAME = "DNS Inspector"
VERSION = release_info.version()
# macOS only. Without an identity PyInstaller signs for the building Mac alone (ad hoc).
IDENTITY = os.environ.get("DNS_INSPECTOR_SIGN_IDENTITY") or None

build_info = Path(workpath) / "build-info.json"
build_info.parent.mkdir(parents=True, exist_ok=True)
release_info.write_build_info(build_info)

licenses = [
    (str(distribution(name).locate_file(file)), f"licenses/{name}")
    for name in ("openpyxl", "et_xmlfile", "defusedxml", "PySide6_Essentials", "shiboken6")
    for file in distribution(name).files or ()
    if file.parts[0].endswith(".dist-info") and "licen" in str(file).lower()
]

version_resource = None
if sys.platform == "win32":
    from PyInstaller.utils.win32 import versioninfo as vi

    numbers = tuple([int(part) for part in VERSION.split(".")] + [0] * 4)[:4]
    strings = {
        "CompanyName": release_info.PUBLISHER,
        "FileDescription": NAME,
        "FileVersion": VERSION,
        "InternalName": NAME,
        "LegalCopyright": "Copyright (c) 2026 The DNS Inspector authors",
        "OriginalFilename": f"{NAME}.exe",
        "ProductName": NAME,
        "ProductVersion": VERSION,
        "Comments": f"DNS Lookup & Network Analysis, build {release_info.revision()}",
    }
    version_resource = vi.VSVersionInfo(
        ffi=vi.FixedFileInfo(filevers=numbers, prodvers=numbers),
        kids=[
            vi.StringFileInfo(
                [vi.StringTable("040904B0", [vi.StringStruct(k, v) for k, v in strings.items()])]
            ),
            vi.VarFileInfo([vi.VarStruct("Translation", [0x0409, 1200])]),
        ],
    )

analysis = Analysis(
    [str(ROOT / "packaging" / "launcher.py")],
    pathex=[str(ROOT / "src")],
    datas=[
        (str(PACKAGE / "assets"), "dns_inspector/assets"),
        (str(PACKAGE / "storage" / "migrations" / "*.sql"), "dns_inspector/storage/migrations"),
        (str(ROOT / "THIRD_PARTY_LICENSES.md"), "."),
        (str(ROOT / "LICENSE"), "."),
        (str(build_info), "."),
        *licenses,
    ],
    hiddenimports=["defusedxml.ElementTree"],
    excludes=["tkinter", "numpy", "pandas", "PIL", "lxml", "PySide6.QtQml", "PySide6.QtQuick"],
)
if sys.platform == "win32":
    # Qt's network and software OpenGL parts are never used. With them, PyInstaller also adds
    # OpenSSL files that it happens to find on the building computer.
    UNUSED = (
        "\\tls\\", "\\networkinformation\\", "qtuiotouchplugin", "qt6network", "qtnetwork.pyd",
        "opengl32sw", "libcrypto-3.dll", "libssl-3.dll",
    )  # fmt: skip
    analysis.binaries = [
        entry for entry in analysis.binaries
        if not any(part in entry[0].lower() for part in UNUSED)
    ]  # fmt: skip
pyz = PYZ(analysis.pure)
exe = EXE(
    pyz,
    analysis.scripts,
    exclude_binaries=True,
    name=NAME,
    console=False,
    upx=False,
    icon=str(ICON),
    version=version_resource,
    codesign_identity=IDENTITY,
    entitlements_file=str(ROOT / "packaging" / "macos" / "entitlements.plist") if MAC else None,
)
bundle = COLLECT(exe, analysis.binaries, analysis.datas, upx=False, name=NAME)
if MAC:
    app = BUNDLE(
        bundle,
        name=f"{NAME}.app",
        icon=str(ICON),
        bundle_identifier="local.dns-inspector",
        version=VERSION,
        info_plist={
            "CFBundleDisplayName": NAME,
            "CFBundleName": NAME,
            "CFBundleShortVersionString": VERSION,
            "CFBundleVersion": VERSION,
            "LSApplicationCategoryType": "public.app-category.developer-tools",
            "LSMinimumSystemVersion": "15.0",  # the pinned PySide6 version is built for it
            "NSHighResolutionCapable": True,
            "NSHumanReadableCopyright": "Copyright (c) 2026 The DNS Inspector authors",
            # macOS shows this when the application first uses its default storage folder.
            "NSDesktopFolderUsageDescription": "Profiles, results and reports are stored in a "
            "folder on your Desktop, unless you choose another one.",
        },
    )
