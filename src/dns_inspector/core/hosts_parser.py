"""Read the text of a Hosts file. Nothing is dropped: a line it cannot read is marked invalid."""

from __future__ import annotations

import ipaddress
import re
from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import replace
from functools import lru_cache

from dns_inspector.models.hosts import (
    EntryStatus,
    HostsCells,
    HostsContent,
    HostsEntry,
    HostsIssue,
    HostsMapping,
)

_NAME = re.compile(r"(?=.{1,253}$)[a-z0-9_-]{1,63}(\.[a-z0-9_-]{1,63})*")


def parse_hosts(text: str, drafts: Mapping[int, HostsCells] | None = None) -> HostsContent:
    """`drafts` are table rows that their line cannot express yet, by line number."""
    drafts = drafts or {}
    entries = [
        entry
        for number, line in enumerate(re.split(r"\r\n|\n", text), start=1)
        if (
            entry := draft_entry(number, drafts[number])
            if number in drafts
            else parse_line(number, line)
        )
    ]
    mappings: dict[str, list[HostsMapping]] = defaultdict(list)
    for entry in entries:
        if entry.status is EntryStatus.ACTIVE:
            for name in entry.hostnames:
                mappings[_key(name)].append(HostsMapping(entry.address, entry.line))
    duplicates = frozenset(n for n, found in mappings.items() if _is_duplicate(found))
    conflicts = frozenset(n for n, found in mappings.items() if _is_conflict(found))
    return HostsContent(
        tuple(_with_issues(entry, duplicates, conflicts) for entry in entries),
        {name: tuple(found) for name, found in mappings.items()},
        duplicates,
        conflicts,
    )


def parse_line(number: int, line: str) -> HostsEntry | None:
    text = line.strip()
    if text.startswith("#"):
        # A commented line counts only when it would be a valid mapping without the "#".
        found = _parse_mapping(number, text.lstrip("#"), EntryStatus.COMMENTED)
        return found if found and found.status is EntryStatus.COMMENTED else None
    return _parse_mapping(number, text, EntryStatus.ACTIVE)


def draft_entry(number: int, cells: HostsCells) -> HostsEntry:
    names = tuple(cells.hostnames.split())
    if cells.address and names:
        status = EntryStatus.INVALID
        problem = address_problem(cells.address) or hostnames_problem(names) or "Is not a mapping"
    else:
        status = EntryStatus.INCOMPLETE
        problem = address_problem(cells.address) or hostnames_problem(names)
    return HostsEntry(
        number,
        status,
        cells.address,
        names,
        cells.comment,
        problem,
        enabled=cells.enabled,
        is_draft=True,
    )


def address_problem(address: str) -> str:
    if not address:
        return "Needs an IP address"
    try:
        _address(address)
    except ValueError:
        return "Does not start with an IPv4 or IPv6 address"
    return ""


def hostnames_problem(names: Iterable[str]) -> str:
    names = list(names)
    if not names:
        return "Has no hostname after the address"
    wrong = next((name for name in names if not _NAME.fullmatch(_key(name))), None)
    return f"Has an invalid hostname: {wrong}" if wrong else ""


def _parse_mapping(number: int, text: str, status: EntryStatus) -> HostsEntry | None:
    mapping, _, comment = text.partition("#")
    address, *names = mapping.split() or [""]
    comment = comment.strip()
    if not address:
        return None

    def invalid(problem: str) -> HostsEntry:
        return HostsEntry(number, EntryStatus.INVALID, address, tuple(names), comment, problem)

    if problem := address_problem(address) or hostnames_problem(names):
        return invalid(problem)
    enabled = status is EntryStatus.ACTIVE
    return HostsEntry(number, status, _address(address), tuple(names), comment, enabled=enabled)


@lru_cache(maxsize=1024)  # block lists repeat one address on every line
def _address(text: str) -> str:
    return str(ipaddress.ip_address(text))


def _key(name: str) -> str:
    """The form in which names are compared, equal to the normalised form of a domain."""
    name = name.lower().removesuffix(".")
    if not name.isascii():
        try:
            return name.encode("idna").decode("ascii").lower()
        except UnicodeError:
            return name
    return name


def _is_duplicate(found: Iterable[HostsMapping]) -> bool:
    addresses = [m.address for m in found]
    return len(set(addresses)) < len(addresses)


def _is_conflict(found: Iterable[HostsMapping]) -> bool:
    """An IPv4 and an IPv6 address for one name are normal, as for localhost."""
    different = {m.address for m in found}
    ipv6 = sum(":" in address for address in different)
    return ipv6 > 1 or len(different) - ipv6 > 1


def _with_issues(
    entry: HostsEntry, duplicates: frozenset[str], conflicts: frozenset[str]
) -> HostsEntry:
    if entry.status is not EntryStatus.ACTIVE:
        return entry
    names = dict.fromkeys(_key(name) for name in entry.hostnames)
    issues = [(n, HostsIssue.CONFLICT) for n in names if n in conflicts]
    issues += [(n, HostsIssue.DUPLICATE) for n in names if n in duplicates]
    return replace(entry, issues=tuple(issues)) if issues else entry
