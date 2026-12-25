"""Start the application."""

from __future__ import annotations

import argparse
import ctypes
import logging
import sys
from importlib import resources
from pathlib import Path
from types import TracebackType

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

from waf_dns_inspector import APP_NAME, __version__
from waf_dns_inspector.app import AppContext
from waf_dns_inspector.core.errors import AppError, StorageError
from waf_dns_inspector.platform.desktop_path import (
    default_storage_dir,
    load_storage_choice,
    save_storage_choice,
)
from waf_dns_inspector.services.storage_service import StorageService
from waf_dns_inspector.storage.database import needs_upgrade
from waf_dns_inspector.storage.layout import StorageLayout
from waf_dns_inspector.ui.dialogs.base import confirm, show_error
from waf_dns_inspector.ui.dialogs.storage_dialog import StorageDialog
from waf_dns_inspector.ui.main_window import MainWindow
from waf_dns_inspector.ui.themes.theme import theme

log = logging.getLogger("waf_dns_inspector")


def _handle_crash(
    kind: type[BaseException], error: BaseException, trace: TracebackType | None
) -> None:
    log.critical("Unhandled error", exc_info=(kind, error, trace))
    if QApplication.instance():
        show_error(
            QApplication.activeWindow(),
            str(error)
            if isinstance(error, AppError)
            else "Something unexpected went wrong. Saved data is not affected. Details are in the "
            "log folder of your storage location.",
            "Unexpected error",
        )


def app_icon() -> QIcon:
    """The ICO file holds a drawing for every size and is readable on every platform."""
    return QIcon(str(resources.files("waf_dns_inspector") / "assets" / "app.ico"))


def _separate_from_python() -> None:
    """Give the Windows taskbar our own identity; otherwise it shows Python's icon and group."""
    if sys.platform == "win32":
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("WAF.DNSInspector")


def _may_open(path: Path) -> bool:
    """Ask before existing data is converted for this version."""
    layout = StorageLayout(path)
    return not needs_upgrade(layout.database) or confirm(
        None,
        "Update your saved data?",
        f"{path}\n\nThis version keeps DNS results and WAF analyses apart, so the database "
        "has to be updated once. Your WAF subnets and earlier matching results move to the "
        "Internal WAF analysis. A backup is saved in the backups folder first, and no profile or "
        "inspection is removed. An older version of the application cannot open the updated data.",
        "Update Data",
    )


def open_storage(given: Path | None) -> StorageService | None:
    """Use the given or remembered folder; ask on first launch or on failure."""
    if given:
        if not _may_open(given.absolute()):
            return None
        try:
            return StorageService(given.absolute(), remember_location=False)
        except StorageError as exc:
            show_error(None, str(exc), "Storage is not available")
            return None
    path = load_storage_choice()
    while True:
        if path is None:
            dialog = StorageDialog(default_storage_dir())
            if not dialog.exec():
                return None
            path = dialog.path
        if not _may_open(path):
            return None
        try:
            storage = StorageService(path)
            save_storage_choice(path)
            return storage
        except (StorageError, OSError) as exc:
            show_error(None, str(exc), "Storage is not available")
            if "already open" in str(exc):
                return None
            path = None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="waf-dns-inspector", description=APP_NAME)
    parser.add_argument("--version", action="version", version=__version__)
    parser.add_argument("--storage-dir", type=Path, help="use this storage folder for this session")
    options, qt_arguments = parser.parse_known_args(sys.argv[1:] if argv is None else argv)

    _separate_from_python()
    app = QApplication([sys.argv[0], *qt_arguments])
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(__version__)
    app.setStyle("Fusion")
    theme().apply("system")
    app.setWindowIcon(app_icon())
    sys.excepthook = _handle_crash

    storage = open_storage(options.storage_dir)
    if storage is None:
        return 1
    theme().apply(storage.settings.values.theme)
    context = AppContext(storage)
    window = MainWindow(context)
    window.show()
    try:
        return app.exec()
    finally:
        context.close()


if __name__ == "__main__":
    sys.exit(main())
