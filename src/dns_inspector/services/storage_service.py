"""Storage location, single-instance lock, backup and restore."""

from __future__ import annotations

import logging
import shutil
from datetime import datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path

from PySide6.QtCore import QLockFile

from dns_inspector.core.errors import StorageError
from dns_inspector.platform.desktop_path import save_storage_choice
from dns_inspector.platform.system_info import describe
from dns_inspector.services.settings_service import SettingsService
from dns_inspector.storage.database import Database
from dns_inspector.storage.layout import StorageLayout

log = logging.getLogger(__name__)


def take_lock(layout: StorageLayout) -> QLockFile:
    """Versions from before the rename use the same lock file, so they are noticed too."""
    lock = QLockFile(str(layout.lock))
    lock.setStaleLockTime(0)  # stale only when the owning process is gone
    if not lock.tryLock(200):
        raise StorageError(
            "The application is already open with this storage folder. Close that window first."
        )
    return lock


def _copy_logos(old: StorageLayout, new: StorageLayout) -> None:
    try:
        if old.logos.is_dir():
            shutil.copytree(old.logos, new.logos, dirs_exist_ok=True)
    except (OSError, shutil.Error) as exc:
        raise StorageError(
            "The logos of your reference profiles could not be copied, so the storage folder was "
            "not changed."
        ) from exc


class StorageService:
    def __init__(self, root: Path, *, remember_location: bool = True) -> None:
        """`remember_location` is off for a folder given on the command line."""
        self._remember = remember_location
        self.layout = StorageLayout(root)
        self.layout.ensure()
        self._lock = take_lock(self.layout)
        self._log_handler: RotatingFileHandler | None = None
        self._start_logging()
        try:
            self.db = Database(self.layout.database, self.layout.backups)
        except StorageError as exc:
            log.error("The database could not be opened: %s", exc.__cause__ or exc)
            self.close()
            raise
        self.settings = SettingsService(self.layout.settings)
        self._daily_backup()

    def _start_logging(self) -> None:
        self._stop_logging()
        handler = RotatingFileHandler(
            self.layout.logs / "app.log", maxBytes=1_000_000, backupCount=3, encoding="utf-8"
        )
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
        root = logging.getLogger("dns_inspector")
        root.setLevel(logging.INFO)
        root.addHandler(handler)
        self._log_handler = handler
        log.info("Log opened by %s", describe())

    def _stop_logging(self) -> None:
        if self._log_handler:
            logging.getLogger("dns_inspector").removeHandler(self._log_handler)
            self._log_handler.close()
            self._log_handler = None

    def _daily_backup(self) -> None:
        today = datetime.now().strftime("%Y-%m-%d")
        has_data = bool(self.db.query("SELECT 1 FROM profiles LIMIT 1"))
        if has_data and not any(self.layout.backups.glob(f"inspector_{today}_*_auto.db")):
            try:
                self.db.backup("auto")
            except StorageError:
                log.warning("The daily backup could not be created")

    def has_existing_data(self, root: Path) -> bool:
        return StorageLayout(root).has_data()

    def move_to(self, root: Path) -> None:
        """Switch to another folder.

        Data is copied when the new folder is empty; existing data there is
        opened as it is. The old folder is never changed or deleted.
        """
        new = StorageLayout(root)
        if new.root.resolve() == self.layout.root.resolve():
            raise StorageError("This folder is already in use.")
        new.ensure()
        lock = take_lock(new)
        try:
            if new.database.exists():
                self.db.check_file(new.database)
            else:
                _copy_logos(self.layout, new)  # first: a database there would be opened next time
                self.db.copy_to(new.database)
            self.db.switch_to(new.database, new.backups)
        except Exception:
            lock.unlock()
            raise
        self._lock.unlock()
        self._lock = lock
        self.layout = new
        self.settings.relocate(new.settings)
        self._start_logging()
        if self._remember:
            try:
                save_storage_choice(root)
            except OSError as exc:
                raise StorageError(
                    "The new folder is in use now, but the choice could not be saved for next time."
                ) from exc

    def close(self) -> None:
        if hasattr(self, "db"):
            self.db.close()
            log.info("Storage closed")
        self._stop_logging()
        self._lock.unlock()
