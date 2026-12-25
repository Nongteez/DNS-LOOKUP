"""Storage location, single-instance lock, backup and restore."""

from __future__ import annotations

import logging
from datetime import datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path

from PySide6.QtCore import QLockFile

from waf_dns_inspector.core.errors import StorageError
from waf_dns_inspector.platform.desktop_path import save_storage_choice
from waf_dns_inspector.services.settings_service import SettingsService
from waf_dns_inspector.storage.database import Database
from waf_dns_inspector.storage.layout import StorageLayout

log = logging.getLogger(__name__)


class StorageService:
    def __init__(self, root: Path, *, remember_location: bool = True) -> None:
        """`remember_location` is off for a folder given on the command line."""
        self._remember = remember_location
        self.layout = StorageLayout(root)
        self.layout.ensure()
        self._lock = self._take_lock(self.layout)
        self._log_handler: RotatingFileHandler | None = None
        self._start_logging()
        try:
            self.db = Database(self.layout.database, self.layout.backups)
        except StorageError:
            self.close()
            raise
        self.settings = SettingsService(self.layout.settings)
        self._daily_backup()

    @staticmethod
    def _take_lock(layout: StorageLayout) -> QLockFile:
        lock = QLockFile(str(layout.lock))
        lock.setStaleLockTime(0)  # stale only when the owning process is gone
        if not lock.tryLock(200):
            raise StorageError("WAF DNS Inspector is already open with this storage folder.")
        return lock

    def _start_logging(self) -> None:
        self._stop_logging()
        handler = RotatingFileHandler(
            self.layout.logs / "app.log", maxBytes=1_000_000, backupCount=3, encoding="utf-8"
        )
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
        root = logging.getLogger("waf_dns_inspector")
        root.setLevel(logging.INFO)
        root.addHandler(handler)
        self._log_handler = handler

    def _stop_logging(self) -> None:
        if self._log_handler:
            logging.getLogger("waf_dns_inspector").removeHandler(self._log_handler)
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
        return StorageLayout(root).database.exists()

    def move_to(self, root: Path) -> None:
        """Switch to another folder.

        Data is copied when the new folder is empty; existing data there is
        opened as it is. The old folder is never changed or deleted.
        """
        new = StorageLayout(root)
        if new.root.resolve() == self.layout.root.resolve():
            raise StorageError("This folder is already in use.")
        new.ensure()
        lock = self._take_lock(new)
        try:
            if new.database.exists():
                self.db.check_file(new.database)
            else:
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
        self._stop_logging()
        self._lock.unlock()
