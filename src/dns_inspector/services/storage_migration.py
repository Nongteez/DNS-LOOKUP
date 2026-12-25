"""Copy a storage folder from before the application was renamed. The old folder never changes."""

from __future__ import annotations

import filecmp
import shutil
import sqlite3
import time
import uuid
from contextlib import closing
from datetime import datetime
from pathlib import Path

from dns_inspector.core.errors import StorageError
from dns_inspector.services.storage_service import take_lock
from dns_inspector.storage.layout import StorageLayout


def copy_storage(source: Path, target: Path) -> None:
    """Copy everything in `source` to the new folder `target`, and check the copy.

    The copy gets its final name only when it is complete, so an interruption never leaves a folder
    that looks usable.
    """
    old = StorageLayout(source)
    if target.exists() and (not target.is_dir() or any(target.iterdir())):
        raise StorageError(
            f"This folder already contains files, so nothing was copied:\n{target}\n"
            "Rename it, or keep using the earlier folder."
        )
    lock = take_lock(old)
    staging = target.with_name(f"{target.name} (copying {uuid.uuid4().hex[:8]})")
    try:
        skipped = {f"{old.database.stem}{end}" for end in (".db", ".db-journal", ".lock")}
        shutil.copytree(
            source,
            staging,
            ignore=lambda folder, _: skipped if Path(folder) == old.database.parent else (),
        )
        new = StorageLayout(staging)
        new.ensure()
        _copy_database(old.database, new.database)
        _check_files(source, staging, old.database.parent)
        stamp = datetime.now().strftime("%Y-%m-%d_%H%M%S")
        shutil.copy2(new.database, new.backups / f"inspector_{stamp}_before-rename.db")
        if target.exists():
            target.rmdir()  # empty, checked above
        _rename(staging, target)
    except (OSError, sqlite3.Error) as exc:
        raise StorageError(
            f"The data could not be copied. The earlier folder is unchanged.\n{exc}"
        ) from exc
    finally:
        shutil.rmtree(staging, ignore_errors=True)
        lock.unlock()


def _copy_database(source: Path, target: Path) -> None:
    with closing(sqlite3.connect(source)) as old, closing(sqlite3.connect(target)) as new:
        old.execute("PRAGMA query_only = ON")
        old.backup(new)
        if new.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise StorageError("The earlier database is damaged, so it was not copied.")
        if _contents(old) != _contents(new):
            raise StorageError("The copied database differs from the earlier one. Try again.")


def _contents(db: sqlite3.Connection) -> tuple:
    version = db.execute("PRAGMA user_version").fetchone()[0]
    names = [n for (n,) in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")]
    quoted = ((n, n.replace('"', '""')) for n in sorted(names))
    return version, [
        (name, db.execute(f'SELECT count(*) FROM "{q}"').fetchone()[0])  # noqa: S608
        for name, q in quoted
    ]


def _check_files(source: Path, copy: Path, data: Path) -> None:
    for path in source.rglob("*"):
        if path.is_file() and path.parent != data:
            twin = copy / path.relative_to(source)
            if not twin.is_file() or not filecmp.cmp(path, twin, shallow=False):
                raise StorageError(f"A file was not copied correctly: {path.name}. Try again.")


def _rename(staging: Path, target: Path) -> None:
    """Cloud clients and virus scanners can hold a new folder for a moment."""
    for attempt in range(10):
        try:
            staging.rename(target)
            return
        except PermissionError:
            if attempt == 9:
                raise
            time.sleep(0.3)
