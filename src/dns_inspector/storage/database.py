"""SQLite access: one guarded connection, migrations, backup and restore."""

from __future__ import annotations

import logging
import sqlite3
import threading
from collections.abc import Iterator
from contextlib import closing, contextmanager
from datetime import datetime
from importlib import resources
from pathlib import Path

from dns_inspector.core.errors import StorageError

log = logging.getLogger(__name__)

APPLICATION_ID = 0x57414644  # "WAFD": marks our files; never change it, older data has it
KEEP_BACKUPS = 10


def load_migrations() -> list[tuple[int, str]]:
    folder = resources.files("dns_inspector.storage") / "migrations"
    files = sorted((f for f in folder.iterdir() if f.name.endswith(".sql")), key=lambda f: f.name)
    return [(int(f.name.split("_")[0]), f.read_text("utf-8")) for f in files]


def needs_upgrade(path: Path) -> bool:
    """True when opening this database would convert it to a newer format."""
    try:
        if not path.is_file():
            return False
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            version = db.execute("PRAGMA user_version").fetchone()[0]
    except (OSError, sqlite3.Error):
        return False  # opening it reports the problem
    return 0 < version < load_migrations()[-1][0]


class Database:
    """All access goes through one connection guarded by a lock.

    The rollback journal is used instead of WAL: the folder may be synchronised
    by OneDrive or iCloud, and separate -wal files can be synchronised out of
    step with the database.
    """

    def __init__(
        self, path: Path, backup_dir: Path, migrations: list[tuple[int, str]] | None = None
    ) -> None:
        self.path = path
        self.backup_dir = backup_dir
        self._migrations = load_migrations() if migrations is None else migrations
        self._lock = threading.RLock()
        self._connection: sqlite3.Connection | None = None
        self._open()

    @property
    def latest_version(self) -> int:
        return self._migrations[-1][0]

    def _open(self) -> None:
        connection: sqlite3.Connection | None = None
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            connection = sqlite3.connect(
                self.path, check_same_thread=False, isolation_level=None, timeout=10
            )
            connection.row_factory = sqlite3.Row
            connection.execute("PRAGMA foreign_keys = ON")
            connection.execute("PRAGMA journal_mode = DELETE")
            self._connection = connection
            self._migrate()
        except (OSError, sqlite3.Error, StorageError) as exc:
            if connection:
                connection.close()
            self._connection = None
            if isinstance(exc, StorageError):
                raise
            raise StorageError(f"The database cannot be opened: {self.path}\n{exc}") from exc

    def _migrate(self) -> None:
        version = self.version
        if version > self.latest_version:
            raise StorageError("This database was created by a newer version of the application.")
        pending = [(number, sql) for number, sql in self._migrations if number > version]
        if pending and version > 0:
            self.backup("before-migration")
            log.info("Updating the database from version %d", version)
        for number, sql in pending:
            try:
                self.connection.executescript(
                    f"BEGIN IMMEDIATE;\n{sql}\nPRAGMA application_id = {APPLICATION_ID};\n"
                    f"PRAGMA user_version = {number};\nCOMMIT;"
                )
            except sqlite3.Error:
                if self.connection.in_transaction:
                    self.connection.execute("ROLLBACK")
                raise
        action = "opened" if not pending else "updated" if version else "created"
        log.info("Database %s, version %d", action, self.version)

    @property
    def connection(self) -> sqlite3.Connection:
        if self._connection is None:
            raise StorageError("The database is closed.")
        return self._connection

    @property
    def version(self) -> int:
        return self.connection.execute("PRAGMA user_version").fetchone()[0]

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """Commit everything in the block, or nothing."""
        with self._lock:
            connection = self.connection
            try:
                connection.execute("BEGIN IMMEDIATE")
                yield connection
                connection.execute("COMMIT")
            except BaseException as exc:
                if connection.in_transaction:
                    connection.execute("ROLLBACK")
                if isinstance(exc, sqlite3.IntegrityError) or not isinstance(exc, sqlite3.Error):
                    raise
                raise StorageError(f"Data could not be saved: {exc}") from exc

    def query(self, sql: str, params: tuple = ()) -> list[sqlite3.Row]:
        with self._lock:
            try:
                return self.connection.execute(sql, params).fetchall()
            except sqlite3.Error as exc:
                raise StorageError(f"Data could not be read: {exc}") from exc

    def close(self) -> None:
        with self._lock:
            if self._connection:
                self._connection.close()
                self._connection = None

    def backup(self, reason: str = "manual") -> Path:
        stamp = datetime.now().strftime("%Y-%m-%d_%H%M%S_%f")[:-3]
        target = self.backup_dir / f"inspector_{stamp}_{reason}.db"
        try:
            self.backup_dir.mkdir(parents=True, exist_ok=True)
            self.copy_to(target)
        except (OSError, sqlite3.Error) as exc:
            raise StorageError(f"The backup could not be created: {exc}") from exc
        self._prune_automatic_backups()
        return target

    def copy_to(self, target: Path) -> None:
        with self._lock, closing(sqlite3.connect(target)) as copy:
            self.connection.backup(copy)

    def _prune_automatic_backups(self) -> None:
        """Keep recent backups of each automatic kind. Manual ones are never removed."""
        kinds = ("auto", "before-restore", "before-migration")
        groups = (sorted(self.backup_dir.glob(f"inspector_*_{kind}.db")) for kind in kinds)
        for old in [path for group in groups for path in group[:-KEEP_BACKUPS]]:
            try:
                old.unlink()
            except OSError:
                log.warning("An old automatic backup could not be removed")

    def check_file(self, path: Path) -> None:
        """Raise StorageError unless `path` is an intact database of this application."""
        try:
            uri = path.resolve().as_uri() + "?mode=ro"
            with closing(sqlite3.connect(uri, uri=True)) as source:
                app_id = source.execute("PRAGMA application_id").fetchone()[0]
                version = source.execute("PRAGMA user_version").fetchone()[0]
                intact = source.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        except (OSError, sqlite3.Error) as exc:
            raise StorageError("This file is not a readable database.") from exc
        if app_id != APPLICATION_ID:
            raise StorageError("This file is not a DNS Inspector backup.")
        if not intact:
            raise StorageError("This backup is damaged and cannot be restored.")
        if version > self.latest_version:
            raise StorageError("This backup was created by a newer version of the application.")

    def restore(self, source: Path) -> Path:
        """Replace all data with a backup. Returns a backup of the replaced data."""
        self.check_file(source)
        with self._lock:
            safety = self.backup("before-restore")
            staged = self.path.with_suffix(".restore")
            try:
                staged.unlink(missing_ok=True)
                with (
                    closing(sqlite3.connect(source)) as origin,
                    closing(sqlite3.connect(staged)) as copy,
                ):
                    origin.backup(copy)
                self.close()
                staged.replace(self.path)
            except (OSError, sqlite3.Error) as exc:
                raise StorageError(f"The backup could not be restored: {exc}") from exc
            finally:
                staged.unlink(missing_ok=True)
                if self._connection is None:
                    self._open()
        return safety

    def switch_to(self, path: Path, backup_dir: Path) -> None:
        """Open another database file; stays on the current one if that fails."""
        with self._lock:
            previous = (self.path, self.backup_dir)
            self.close()
            self.path, self.backup_dir = path, backup_dir
            try:
                self._open()
            except StorageError:
                self.path, self.backup_dir = previous
                self._open()
                raise
