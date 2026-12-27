"""Read, check, save, back up and open the Hosts file."""

from __future__ import annotations

import contextlib
import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from dns_inspector.core.errors import AppError
from dns_inspector.core.hosts_document import MAX_BYTES, decode
from dns_inspector.core.hosts_parser import parse_hosts
from dns_inspector.core.validators import normalize_domain
from dns_inspector.models.hosts import HostsAvailability, HostsSnapshot, SystemAnswer
from dns_inspector.models.hosts_backup import BackupKind, HostsBackup
from dns_inspector.platform import hosts_file, hosts_writer, system_resolver
from dns_inspector.platform.hosts_file import EditStart, FileState, HostsLocation
from dns_inspector.platform.hosts_writer import WriteResult, digest
from dns_inspector.services.hosts_backups import HostsBackups

log = logging.getLogger(__name__)

_KEPT = {
    BackupKind.AUTO: "Your changes are still here and are not saved.",
    BackupKind.PRE_RESTORE: "The backup was not restored.",
}


@dataclass(frozen=True, slots=True)
class SavedHosts:
    backup: HostsBackup  # of the content before
    snapshot: HostsSnapshot  # read from the disk after writing


def version_of(snapshot: HostsSnapshot) -> str:
    """Identifies the content that was read, for the check before saving."""
    return digest(snapshot.source.data) if snapshot.source else ""


class HostsService:
    def __init__(
        self, backup_folder: Callable[[], Path], location: HostsLocation | None = None
    ) -> None:
        self.location = location or hosts_file.locate()
        self.backups = HostsBackups(backup_folder, self.location.path)

    # -- reading -------------------------------------------------------------------

    def state(self) -> FileState | None:
        """A cheap mark of the version on disk; None when it cannot be determined."""
        try:
            return hosts_file.file_state(self.location.path)
        except OSError:
            return None

    def unread(self) -> HostsSnapshot:
        place = self.location
        return HostsSnapshot(place.system, str(place.path), str(place.resolved))

    def read(self) -> HostsSnapshot:
        """Failures are part of the answer, because the page has to explain them."""
        path = self.location.path
        try:
            state = hosts_file.file_state(path)
            data = hosts_file.read_bytes(path, MAX_BYTES + 1)
        except FileNotFoundError:
            return self._failed(HostsAvailability.MISSING, "There is no Hosts file at this path.")
        except PermissionError:
            text = "The system refused access to the Hosts file, or another program has locked it."
            return self._failed(HostsAvailability.DENIED, text)
        except OSError as exc:
            return self._failed(HostsAvailability.UNREADABLE, exc.strerror or str(exc))
        if len(data) > MAX_BYTES:
            size = MAX_BYTES // 1024 // 1024
            text = f"The Hosts file is larger than {size} MB and is not shown."
            return self._failed(HostsAvailability.UNREADABLE, text)
        source = decode(data)
        place = self.location
        return HostsSnapshot(
            place.system,
            str(place.path),
            str(place.resolved),
            HostsAvailability.AVAILABLE,
            hosts_file.is_writable(path),
            hosts_file.is_locked(path),
            datetime.fromtimestamp(state.modified_ns / 1e9, UTC).isoformat(timespec="milliseconds"),
            source,
            parse_hosts(source.text),
        )

    def _failed(self, availability: HostsAvailability, message: str) -> HostsSnapshot:
        place = self.location
        return HostsSnapshot(
            place.system, str(place.path), str(place.resolved), availability, message=message
        )

    # -- actions -------------------------------------------------------------------

    def backup(self, kind: BackupKind = BackupKind.MANUAL) -> HostsBackup:
        """An exact copy in the storage folder."""
        try:
            return self._store_backup(self.location.path.read_bytes(), kind)
        except OSError as exc:
            raise AppError(
                f"The Hosts file could not be backed up.\n{exc.strerror or exc}"
            ) from exc

    def _store_backup(self, data: bytes, kind: BackupKind) -> HostsBackup:
        return self.backups.create(data, kind, str(self.location.path), self.location.system)

    def restore(self, backup: HostsBackup, version: str, window: int = 0) -> SavedHosts | None:
        """Write the exact bytes of a backup, in the same way as `save`."""
        return self.save(self.backups.verified(backup), version, window, BackupKind.PRE_RESTORE)

    def save(
        self, data: bytes, version: str, window: int = 0, kind: BackupKind = BackupKind.AUTO
    ) -> SavedHosts | None:
        """Write new content if the file is still `version`. None when the user cancelled.

        Asks for administrator rights only when this process may not write the file.
        """
        path, kept = self.location.path, _KEPT[kind]
        try:
            current = hosts_file.read_bytes(path)
        except OSError as exc:
            raise AppError(
                f"The Hosts file cannot be read, so nothing was written. {kept}\n"
                f"{exc.strerror or exc}"
            ) from exc
        if digest(current) != version:
            raise self._changed(kept)
        if hosts_file.is_locked(path):
            raise AppError(
                "The Hosts file is marked read-only, and administrator rights do not change that. "
                f"Remove the mark in the properties of the file, then try again. {kept}"
            )
        try:
            backup = self._store_backup(current, kind)
        except OSError as exc:
            raise AppError(
                f"No backup could be made, so nothing was written. {kept}\n{exc.strerror or exc}"
            ) from exc
        result = self._write(path, data, version, window)
        if result in (WriteResult.CANCELLED, WriteResult.CHANGED):
            with contextlib.suppress(AppError):  # nothing was written, so it is not needed
                self.backups.delete(backup)
            if result is WriteResult.CANCELLED:
                return None
            raise self._changed(kept)
        # Only the file itself can tell. Security software may refuse or undo the change.
        snapshot = self.read()
        if snapshot.source is None or snapshot.source.data != data:
            log.warning("Hosts file not saved: %s", result.name)
            raise AppError(self._failure(result, backup, current, snapshot, kept))
        log.info("Hosts file saved and verified")
        return SavedHosts(backup, snapshot)

    @staticmethod
    def _write(path: Path, data: bytes, version: str, window: int) -> WriteResult:
        if hosts_file.is_writable(path):
            result = hosts_writer.write_checked(path, data, version)
            if result is not WriteResult.DENIED:
                return result
        try:
            return hosts_writer.write_elevated(data, version, window)
        except OSError as exc:
            log.warning("Administrator rights were not given: %s", exc)
            return WriteResult.DENIED

    @staticmethod
    def _changed(kept: str) -> AppError:
        return AppError(
            "Another program changed the Hosts file in the meantime, so nothing was written. "
            f"{kept} Try again to decide which version to keep."
        )

    @staticmethod
    def _failure(
        result: WriteResult, backup: HostsBackup, before: bytes, now: HostsSnapshot, kept: str
    ) -> str:
        if now.source and now.source.data == before:
            reason = {
                WriteResult.DENIED: "The system refused to write the Hosts file. Security software "
                "or your organisation may protect it.",
                WriteResult.WRITTEN: "The Hosts file was written, but the old content is back. "
                "Security software may have restored it.",
            }.get(result, "The Hosts file could not be written.")
            return f"{reason} The file is unchanged. {kept}"
        return (
            "The Hosts file does not contain what was saved. Check it before you go on. "
            f"The content from before is in this backup:\n{backup.name}"
        )

    def reveal(self, backup: HostsBackup | None = None) -> None:
        """Show the Hosts file or a backup, selected, in the file manager."""
        path = self.backups.path(backup) if backup else self.location.resolved
        if backup and not path.exists():
            raise AppError(f"{backup.name} no longer exists in the backup folder.")
        try:
            hosts_file.reveal(path)
        except OSError as exc:
            raise AppError(f"The folder could not be opened.\n{exc.strerror or exc}") from exc

    def edit_as_admin(self, window: int = 0) -> EditStart:
        """Start an editor with administrator rights. Waits for the answer to the UAC question."""
        if not self.location.path.exists():
            # Notepad would offer to create "hosts.txt", which the system ignores.
            raise AppError("There is no Hosts file to edit. Restore it first, then try again.")
        try:
            outcome = hosts_file.edit_as_admin(self.location.path, window)
        except OSError as exc:
            log.warning("The editor for the Hosts file did not start: %s", exc)
            raise AppError(
                "The editor could not be started with administrator rights. Your organisation may "
                f"not allow it.\n{exc.strerror or exc}"
            ) from exc
        log.info("Editor for the Hosts file: %s", outcome.name.lower())
        return outcome

    def ask_system(self, domain: str) -> SystemAnswer:
        """Resolve one name as other programs do. This can send a DNS query."""
        try:
            found = system_resolver.resolve(normalize_domain(domain))
        except OSError as exc:
            log.info("System resolution failed: %s", exc.errno)
            return SystemAnswer(problem="The operating system could not answer. Try again.")
        return SystemAnswer(tuple(found), "" if found else "No address found")
