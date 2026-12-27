"""Backups of the Hosts file: exact copies, each with a small file that describes it.

`hosts_<time>.txt` holds the original bytes and nothing else. `hosts_<time>.json` holds the
type, origin and checksum. Backups from before that file existed are listed without it.
"""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from dns_inspector.core.errors import AppError
from dns_inspector.core.hosts_document import MAX_BYTES, decode
from dns_inspector.core.hosts_parser import parse_hosts
from dns_inspector.models.hosts import EntryStatus, HostsContent, HostsText
from dns_inspector.models.hosts_backup import BackupKind, HostsBackup, Integrity
from dns_inspector.platform.hosts_writer import digest

log = logging.getLogger(__name__)

_NAME = re.compile(r"hosts_(\d{4}-\d\d-\d\d_\d{6}_\d{6})(?:_\d+)?\.txt")
_STAMP = "%Y-%m-%d_%H%M%S_%f"


class HostsBackups:
    def __init__(self, folder: Callable[[], Path], hosts_file: Path) -> None:
        self._folder = folder
        self._hosts_file = hosts_file
        self._known: dict[str, tuple[object, HostsBackup]] = {}  # by name, with a version mark

    @property
    def folder(self) -> Path:
        return self._folder() / "hosts"

    # -- creating ----------------------------------------------------------------------

    def create(self, data: bytes, kind: BackupKind, source: str, system: str) -> HostsBackup:
        """Raises OSError. An earlier backup is never replaced."""
        self.folder.mkdir(parents=True, exist_ok=True)
        moment = datetime.now(UTC)  # one time for the name and the details, or the order differs
        path = self._write_new(data, moment)
        content = parse_hosts(decode(data).text)
        details = {
            "type": kind.value,
            "created": moment.isoformat(timespec="milliseconds"),
            "source": source,
            "system": system,
            "size": len(data),
            "sha256": digest(data),
            **_counts(content),
        }
        try:
            if path.read_bytes() != data:
                raise OSError("The copy differs from the original")
            text = json.dumps(details, indent=2, ensure_ascii=False)
            path.with_suffix(".json").write_text(text, "utf-8")
        except OSError:
            self._unlink(path)
            raise
        log.info("Hosts file backed up: %s", kind.value)
        return self._describe(path)

    def _write_new(self, data: bytes, moment: datetime) -> Path:
        stamp = moment.astimezone().strftime(_STAMP)
        for number in range(1, 100):
            path = self.folder / f"hosts_{stamp}{f'_{number}' if number > 1 else ''}.txt"
            try:
                with path.open("xb") as file:
                    file.write(data)
            except FileExistsError:
                continue
            return path
        raise FileExistsError("No free file name was found")

    # -- reading -----------------------------------------------------------------------

    def list(self) -> list[HostsBackup]:
        """Newest first. Backups without a known time come last."""
        try:
            paths = [p for p in self.folder.glob("*.txt") if p.is_file() and not p.is_symlink()]
            found = [self._describe(path) for path in paths]
        except FileNotFoundError:
            return []
        except OSError as exc:
            raise AppError(
                f"The backups could not be listed.\n{self.folder}\n{exc.strerror or exc}"
            ) from exc
        return sorted(found, key=lambda b: (b.created, b.name), reverse=True)

    def _describe(self, path: Path) -> HostsBackup:
        details = path.with_suffix(".json")
        mark = (_version(path), _version(details))
        known = self._known.get(path.name)
        if known and known[0] == mark:
            return known[1]
        backup = self._examine(path, _read_details(details))
        self._known[path.name] = (mark, backup)
        return backup

    def _examine(self, path: Path, details: dict[str, Any]) -> HostsBackup:
        def text(name: str) -> str:
            value = details.get(name)
            return value if isinstance(value, str) else ""

        try:
            kind = BackupKind(text("type"))
        except ValueError:
            kind = BackupKind.UNKNOWN
        size, checksum, counts = 0, "", {}
        try:
            size = path.stat().st_size
            data = _read(path)
        except OSError:
            integrity = Integrity.UNREADABLE
        else:
            checksum = digest(data)
            counts = _counts(parse_hosts(decode(data).text))
            recorded = text("sha256")
            integrity = Integrity.UNRECORDED if not recorded else (
                Integrity.VERIFIED if recorded == checksum else Integrity.CHANGED
            )  # fmt: skip
        return HostsBackup(
            path.name,
            str(path.parent),
            size,
            integrity,
            kind,
            _valid_time(text("created")) or _time_in_name(path.name),
            text("source"),
            text("system"),
            checksum,
            **counts,
        )

    def content(self, backup: HostsBackup) -> tuple[HostsText, HostsContent]:
        """For the preview. A changed backup can be looked at as well."""
        source = decode(self._data(backup))
        return source, parse_hosts(source.text)

    def verified(self, backup: HostsBackup) -> bytes:
        """The exact bytes, or an explanation why they cannot be trusted."""
        data = self._data(backup)
        recorded = _read_details(self.path(backup).with_suffix(".json")).get("sha256")
        if digest(data) != (recorded or backup.checksum):
            raise AppError(
                f"{backup.name} was changed after it was made, so it is not restored. You can "
                "still open its preview and copy what you need."
            )
        return data

    def _data(self, backup: HostsBackup) -> bytes:
        try:
            return _read(self.path(backup))
        except FileNotFoundError as exc:
            raise AppError(f"{backup.name} no longer exists in the backup folder.") from exc
        except OSError as exc:
            raise AppError(f"{backup.name} cannot be read.\n{exc.strerror or exc}") from exc

    # -- managing ----------------------------------------------------------------------

    def path(self, backup: HostsBackup) -> Path:
        """Only a file directly in the backup folder; never the Hosts file or a link to it."""
        folder = self.folder
        path = folder / backup.name
        # macOS takes a backslash as a part of the name. No backup has one.
        safe = Path(backup.name).name == backup.name and "\\" not in backup.name
        safe = safe and path.suffix == ".txt"
        try:
            safe = safe and path.resolve().parent == folder.resolve() and not path.is_symlink()
            safe = safe and not (path.exists() and path.samefile(self._hosts_file))
        except FileNotFoundError:
            pass  # there is no Hosts file at the moment
        except OSError:
            safe = False
        if not safe:
            raise AppError("This file is not a backup in the backup folder.")
        return path

    def delete(self, backup: HostsBackup) -> None:
        path = self.path(backup)
        try:
            path.unlink()
            path.with_suffix(".json").unlink(missing_ok=True)
        except FileNotFoundError:
            path.with_suffix(".json").unlink(missing_ok=True)
        except OSError as exc:
            raise AppError(f"{backup.name} could not be deleted.\n{exc.strerror or exc}") from exc
        self._known.pop(backup.name, None)
        log.info("Hosts file backup deleted")

    def export(self, backup: HostsBackup, target: Path) -> Path:
        """An exact copy outside the backup folder."""
        data = self._data(backup)
        try:
            if target.resolve().is_relative_to(self.folder.resolve()):
                raise AppError("Choose a folder outside the backup folder.")
            if target.exists() and self._hosts_file.exists() and target.samefile(self._hosts_file):
                raise AppError("Use Restore Backup to change the Hosts file of this computer.")
            target.write_bytes(data)
            if target.read_bytes() != data:
                raise OSError("The copy differs from the backup")
        except OSError as exc:
            raise AppError(f"The backup could not be exported.\n{exc.strerror or exc}") from exc
        return target

    @staticmethod
    def _unlink(path: Path) -> None:
        for file in (path, path.with_suffix(".json")):
            try:
                file.unlink(missing_ok=True)
            except OSError:
                log.warning("An unfinished backup could not be removed")


def _counts(content: HostsContent) -> dict[str, int]:
    active = content.count(EntryStatus.ACTIVE)
    commented = content.count(EntryStatus.COMMENTED)
    return {"total": active + commented, "active": active, "commented": commented}


def _read(path: Path) -> bytes:
    with path.open("rb") as file:
        data = file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise OSError(f"The file is larger than {MAX_BYTES // 1024 // 1024} MB")
    return data


def _version(path: Path) -> object:
    try:
        found = path.stat()
    except OSError:
        return None
    return found.st_mtime_ns, found.st_size, found.st_ino


def _read_details(path: Path) -> dict[str, Any]:
    """Missing or damaged details do not hide the backup itself."""
    try:
        found = json.loads(path.read_text("utf-8"))
    except (OSError, ValueError):
        return {}
    return found if isinstance(found, dict) else {}


def _valid_time(text: str) -> str:
    try:
        moment = datetime.fromisoformat(text)
    except ValueError:
        return ""
    return text if moment.tzinfo else ""


def _time_in_name(name: str) -> str:
    """The application has always written the time into the name."""
    found = _NAME.fullmatch(name)
    if not found:
        return ""
    try:
        moment = datetime.strptime(found[1], _STAMP).astimezone(UTC)
    except (ValueError, OSError):
        return ""
    return moment.isoformat(timespec="milliseconds")
