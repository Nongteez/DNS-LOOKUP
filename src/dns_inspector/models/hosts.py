"""The Hosts file of this computer: its lines, its state on disk and the names it maps."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum


class EntryStatus(StrEnum):
    ACTIVE = "active"
    COMMENTED = "commented"
    INVALID = "invalid"
    INCOMPLETE = "incomplete"  # a table row in which a value is still missing

    @property
    def label(self) -> str:
        return self.value.capitalize()


class HostsIssue(StrEnum):
    DUPLICATE = "duplicate"  # the same name and address more than once
    CONFLICT = "conflict"  # one name with different addresses of the same family

    @property
    def label(self) -> str:
        return self.value.capitalize()


@dataclass(frozen=True, slots=True)
class HostsCells:
    """The values of one table row as the user sees and types them."""

    address: str = ""
    hostnames: str = ""
    comment: str = ""
    enabled: bool = True

    @property
    def is_blank(self) -> bool:
        return not (self.address or self.hostnames or self.comment)


@dataclass(frozen=True, slots=True)
class HostsEntry:
    """One line that maps, or was meant to map, an address to names."""

    line: int
    status: EntryStatus
    address: str
    hostnames: tuple[str, ...] = ()
    comment: str = ""
    problem: str = ""  # why the line is invalid
    # Names of this line that also occur in other places, and how.
    issues: tuple[tuple[str, HostsIssue], ...] = ()
    enabled: bool = True
    is_draft: bool = False  # exists only in the table until its values are valid

    @property
    def family(self) -> str:
        if self.status in (EntryStatus.INVALID, EntryStatus.INCOMPLETE):
            return ""
        return "IPv6" if ":" in self.address else "IPv4"

    @property
    def cells(self) -> HostsCells:
        return HostsCells(self.address, " ".join(self.hostnames), self.comment, self.enabled)

    @property
    def search_text(self) -> tuple[str, ...]:
        return (self.address, *self.hostnames, self.comment, self.status.label, self.problem,
                *(issue.label for _, issue in self.issues))  # fmt: skip


@dataclass(frozen=True, slots=True)
class HostsMapping:
    """What an active line says about one name."""

    address: str
    line: int


@dataclass(frozen=True, slots=True)
class HostsContent:
    entries: tuple[HostsEntry, ...] = ()
    # Active mappings by lowercase name, in the order of the file.
    mappings: Mapping[str, tuple[HostsMapping, ...]] = field(default_factory=dict)
    duplicates: frozenset[str] = frozenset()
    conflicts: frozenset[str] = frozenset()

    def count(self, status: EntryStatus) -> int:
        return sum(e.status is status for e in self.entries)


class HostsAvailability(StrEnum):
    NOT_READ = "not_read"
    AVAILABLE = "available"
    MISSING = "missing"
    DENIED = "denied"
    UNREADABLE = "unreadable"

    @property
    def label(self) -> str:
        return _AVAILABILITY[self]


_AVAILABILITY = {
    HostsAvailability.NOT_READ: "Not read yet",
    HostsAvailability.AVAILABLE: "Available",
    HostsAvailability.MISSING: "File not found",
    HostsAvailability.DENIED: "Access denied",
    HostsAvailability.UNREADABLE: "Cannot be read",
}


@dataclass(frozen=True, slots=True)
class HostsText:
    """The file as text, and what is needed to turn an edited text into bytes again."""

    data: bytes
    text: str  # with "\n" between lines, whatever the file uses
    encoding: str
    newline: str
    obstacle: str = ""  # why this file cannot be edited here


@dataclass(frozen=True, slots=True)
class HostsSnapshot:
    """The Hosts file at one moment."""

    system: str
    path: str
    resolved_path: str
    availability: HostsAvailability = HostsAvailability.NOT_READ
    writable: bool = False
    locked: bool = False  # marked read-only, which administrator rights do not change
    modified: str = ""
    source: HostsText | None = None
    content: HostsContent = field(default_factory=HostsContent)
    message: str = ""

    @property
    def raw(self) -> str:
        return self.source.text if self.source else ""

    @property
    def is_available(self) -> bool:
        return self.availability is HostsAvailability.AVAILABLE

    def mappings_of(self, domain: str) -> tuple[HostsMapping, ...]:
        """Active entries for exactly this name. A Hosts file has no wildcards."""
        return self.content.mappings.get(domain.lower().removesuffix("."), ())


@dataclass(frozen=True, slots=True)
class SystemAnswer:
    """What the operating system tells programs that ask for a name."""

    addresses: tuple[str, ...] = ()
    problem: str = ""
