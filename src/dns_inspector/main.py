"""Start the application."""

from __future__ import annotations

import argparse
import contextlib
import ctypes
import logging
import sys
from importlib import resources
from pathlib import Path
from types import TracebackType

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

from dns_inspector import APP_NAME, FORMER_NAME, TAGLINE, __version__
from dns_inspector.app import AppContext
from dns_inspector.core.errors import AppError, StorageError
from dns_inspector.platform.desktop_path import (
    default_storage_dir,
    former_storage_dirs,
    load_storage_choice,
    save_storage_choice,
)
from dns_inspector.services.storage_service import StorageService
from dns_inspector.storage.database import needs_upgrade
from dns_inspector.storage.layout import StorageLayout
from dns_inspector.ui.dialogs.base import confirm, show_error
from dns_inspector.ui.dialogs.former_storage_dialog import FormerStorageDialog
from dns_inspector.ui.dialogs.storage_dialog import StorageDialog
from dns_inspector.ui.main_window import MainWindow
from dns_inspector.ui.themes.theme import theme

log = logging.getLogger("dns_inspector")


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
    return QIcon(str(resources.files("dns_inspector") / "assets" / "app.ico"))


def _separate_from_python() -> None:
    """Give the Windows taskbar our own identity; otherwise it shows Python's icon and group."""
    if sys.platform == "win32":
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("DNSInspector.Desktop")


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


def _continue_from_former_name() -> tuple[bool, Path | None]:
    """Look for data stored before the rename. Returns whether to continue, and the folder."""
    folders = former_storage_dirs()
    former = next((f for f in folders if StorageLayout(f).database.exists()), None)
    if former is None:
        chosen = folders[0]
        missing = len(folders) > 1 and not confirm(
            None,
            "Your earlier data was not found",
            f"{chosen}\n\n{FORMER_NAME} stored its data here. If the folder is on a drive that is "
            "not connected, choose Cancel, connect the drive and start again.",
            "Start Without It",
            cancel_first=True,
        )
        return not missing, None
    if former.name == FORMER_NAME:
        dialog = FormerStorageDialog(former, former.with_name(APP_NAME))
        if not dialog.exec():
            return False, None
        former = dialog.path
    # A folder with a name of the user's own choice is simply used.
    with contextlib.suppress(OSError):  # opening the storage saves it again and reports this
        save_storage_choice(former)
    return True, former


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
    if path is None:
        proceed, path = _continue_from_former_name()
        if not proceed:
            return None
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
    parser = argparse.ArgumentParser(prog="dns-inspector", description=f"{APP_NAME}: {TAGLINE}")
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
