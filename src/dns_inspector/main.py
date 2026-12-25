"""Start the application."""

from __future__ import annotations

import argparse
import contextlib
import ctypes
import logging
import os
import sys
import threading
import traceback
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
    fallback_storage_dir,
    former_storage_dirs,
    load_storage_choice,
    save_storage_choice,
    startup_log,
)
from dns_inspector.platform.system_info import describe, is_packaged
from dns_inspector.self_check import run_self_check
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


def _handle_thread_crash(args: threading.ExceptHookArgs) -> None:
    if args.exc_value:
        log.critical(
            "Unhandled error in a thread",
            exc_info=(args.exc_type, args.exc_value, args.exc_traceback),
        )


def _startup_failed(error: Exception, *, quiet: bool) -> None:
    """Keep the reason: a packaged application has no console, and maybe no storage log yet."""
    log.critical("The application could not start", exc_info=error)
    path = startup_log()
    details = "".join(traceback.format_exception(error))
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"{describe()}\n\n{details}", "utf-8")  # replaced, so it cannot grow
        where = f"Details are in this file:\n{path}"
    except OSError:
        where = str(error)
    if not quiet:
        show_error(None, f"Your saved data was not changed. {where}", f"{APP_NAME} could not start")


def app_icon() -> QIcon:
    """The ICO file holds a drawing for every size and is readable on every platform."""
    return QIcon(str(resources.files("dns_inspector") / "assets" / "app.ico"))


def _separate_from_python() -> None:
    """Give the Windows taskbar our own identity; otherwise it shows Python's icon and group."""
    if sys.platform == "win32":
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("DNSInspector.Desktop")
        if is_packaged():
            # The installer looks for this name, so files in use are never replaced or removed.
            ctypes.windll.kernel32.CreateMutexW(None, False, "DNSInspector.Desktop")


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
    former = next((f for f in folders if StorageLayout(f).has_data()), None)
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


def _storage_problem(error: StorageError) -> str:
    """The error, with the usual reason when the system refused access."""
    if not isinstance(error.__cause__, PermissionError):
        return str(error)
    if sys.platform == "darwin":
        hint = (
            f"macOS did not allow access. To allow it, open System Settings > Privacy & Security > "
            f"Files and Folders, switch on the folder for {APP_NAME}, and start it again."
        )
    else:
        hint = (
            "Access was refused. The permissions of the folder or, on Windows, Controlled folder "
            "access in Windows Security can be the reason."
        )
    return f"{error}\n\n{hint}"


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
    proposal, note = default_storage_dir(), ""
    while True:
        if path is None:
            dialog = StorageDialog(proposal, note)
            if not dialog.exec():
                return None
            path = dialog.path
        if not _may_open(path):
            return None
        try:
            storage = StorageService(path)
        except StorageError as exc:
            show_error(None, _storage_problem(exc), "Storage is not available")
            if "already open" in str(exc):
                return None
            if path == default_storage_dir():
                proposal = fallback_storage_dir()
                note = (
                    "The Desktop folder cannot be used, so another folder is suggested. Data that "
                    "is already in the Desktop folder stays there and is not copied. To use it, "
                    "cancel, allow access and start again."
                )
            path = None
            continue
        try:
            save_storage_choice(path)
        except OSError:
            log.warning("The storage location could not be remembered")
        return storage


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="dns-inspector", description=f"{APP_NAME}: {TAGLINE}")
    parser.add_argument("--version", action="version", version=__version__)
    parser.add_argument("--storage-dir", type=Path, help="use this storage folder for this session")
    parser.add_argument(
        "--self-check",
        nargs="?",
        const="",
        metavar="DOMAIN",
        help="open the window, check the bundled parts and close; needs --storage-dir. "
        "With a domain it also sends one lookup to the system DNS server",
    )
    options, qt_arguments = parser.parse_known_args(sys.argv[1:] if argv is None else argv)
    if options.self_check is not None and not options.storage_dir:
        parser.error("--self-check needs --storage-dir, so that it never opens your own data")

    _separate_from_python()
    app = QApplication([sys.argv[0], *qt_arguments])
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(__version__)
    app.setStyle("Fusion")
    theme().apply("system")
    app.setWindowIcon(app_icon())
    sys.excepthook = _handle_crash if options.self_check is None else _exit_on_crash
    threading.excepthook = _handle_thread_crash
    try:
        return _run(app, options)
    except Exception as exc:
        _startup_failed(exc, quiet=options.self_check is not None)
        return 1


def _exit_on_crash(
    kind: type[BaseException], error: BaseException, trace: TracebackType | None
) -> None:
    """For the self-check, which nobody watches: a message would wait forever."""
    log.critical("Unhandled error", exc_info=(kind, error, trace))
    os._exit(3)


def _run(app: QApplication, options: argparse.Namespace) -> int:
    storage = open_storage(options.storage_dir)
    if storage is None:
        return 1
    theme().apply(storage.settings.values.theme)
    context = AppContext(storage)
    try:
        window = MainWindow(context)
        window.show()
        if options.self_check is not None:
            problems = run_self_check(window, context, options.self_check)
            for problem in problems:
                log.error("Self-check: %s", problem)
            log.info("Self-check %s", "failed" if problems else "passed")
            return 2 if problems else 0
        return app.exec()
    finally:
        context.close()


if __name__ == "__main__":
    sys.exit(main())
