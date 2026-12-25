# PyInstaller build for Windows and macOS. See docs/BUILD_GUIDE.md.
import sys
from pathlib import Path

ROOT = Path(SPECPATH).parent
PACKAGE = ROOT / "src" / "dns_inspector"
ICON = ROOT / "packaging" / "icon" / "app.icns" if sys.platform == "darwin" else PACKAGE / "assets" / "app.ico"
NAME = "DNS Inspector"
VERSION = "1.2.0"

analysis = Analysis(
    [str(ROOT / "packaging" / "launcher.py")],
    pathex=[str(ROOT / "src")],
    datas=[
        (str(PACKAGE / "assets"), "dns_inspector/assets"),
        (str(PACKAGE / "storage" / "migrations"), "dns_inspector/storage/migrations"),
        (str(ROOT / "THIRD_PARTY_LICENSES.md"), "."),
    ],
    hiddenimports=["defusedxml.ElementTree"],
    excludes=["tkinter", "numpy", "pandas", "PIL", "lxml", "PySide6.QtQml", "PySide6.QtQuick"],
)
pyz = PYZ(analysis.pure)
exe = EXE(
    pyz,
    analysis.scripts,
    exclude_binaries=True,
    name=NAME,
    console=False,
    upx=False,
    icon=str(ICON),
)
bundle = COLLECT(exe, analysis.binaries, analysis.datas, upx=False, name=NAME)
if sys.platform == "darwin":
    app = BUNDLE(
        bundle,
        name=f"{NAME}.app",
        icon=str(ICON),
        bundle_identifier="local.dns-inspector",
        version=VERSION,
        info_plist={
            "CFBundleDisplayName": NAME,
            "CFBundleName": NAME,
            "LSApplicationCategoryType": "public.app-category.developer-tools",
            "NSHighResolutionCapable": True,
            # macOS shows this when the application first uses its default storage folder.
            "NSDesktopFolderUsageDescription": "Profiles, results and reports are stored in a "
            "folder on your Desktop, unless you choose another one.",
        },
    )
