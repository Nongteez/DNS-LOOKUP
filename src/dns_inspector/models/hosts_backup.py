"""A stored copy of the Hosts file and what is known about it."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class BackupKind(StrEnum):
    MANUAL = "manual"
    AUTO = "auto"  # before saving
    PRE_RESTORE = "pre_restore"
    UNKNOWN = "unknown"  # made before types were recorded

    @property
    def label(self) -> str:
        return _KINDS[self]


_KINDS = {
    BackupKind.MANUAL: "Manual Backup",
    BackupKind.AUTO: "Auto Backup",
    BackupKind.PRE_RESTORE: "Pre-Restore Backup",
    BackupKind.UNKNOWN: "Not recorded",
}


class Integrity(StrEnum):
    VERIFIED = "verified"  # the content has the checksum that was recorded with it
    CHANGED = "changed"
    UNRECORDED = "unrecorded"  # an older backup; there is nothing to compare with
    UNREADABLE = "unreadable"

    @property
    def label(self) -> str:
        return _INTEGRITY[self]


_INTEGRITY = {
    Integrity.VERIFIED: "Verified",
    Integrity.CHANGED: "Changed",
    Integrity.UNRECORDED: "Not recorded",
    Integrity.UNREADABLE: "Cannot be read",
}


@dataclass(frozen=True, slots=True)
class HostsBackup:
    """Empty text and None mean "not known"; they are never filled with a guess."""

    name: str
    folder: str
    size: int
    integrity: Integrity
    kind: BackupKind = BackupKind.UNKNOWN
    created: str = ""
    source: str = ""
    system: str = ""
    checksum: str = ""  # SHA-256 of the content as it is now
    total: int | None = None
    active: int | None = None
    commented: int | None = None

    @property
    def search_text(self) -> tuple[str, ...]:
        return (self.name, self.kind.label, self.source, self.system, self.checksum)
