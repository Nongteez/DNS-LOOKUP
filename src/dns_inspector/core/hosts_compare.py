"""Differences between two versions of a Hosts file, in terms of lines and of mappings."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from difflib import SequenceMatcher
from enum import StrEnum

from dns_inspector.core.hosts_parser import parse_line
from dns_inspector.models.hosts import EntryStatus, HostsEntry


class Change(StrEnum):
    SAME = "unchanged"
    ADDED = "added"
    REMOVED = "removed"
    MODIFIED = "modified"
    ENABLED = "enabled"
    DISABLED = "disabled"

    @property
    def label(self) -> str:
        return self.value.capitalize()


@dataclass(frozen=True, slots=True)
class DiffLine:
    change: Change
    old_number: int = 0  # 0: the line does not exist in this version
    old_text: str = ""
    new_number: int = 0
    new_text: str = ""
    details: str = ""  # what changed in the mapping


def common_ends(old: Sequence[str], new: Sequence[str]) -> tuple[int, int]:
    """How many lines at the start and at the end are the same."""
    limit = min(len(old), len(new))
    start = 0
    while start < limit and old[start] == new[start]:
        start += 1
    end = 0
    while end < limit - start and old[-1 - end] == new[-1 - end]:
        end += 1
    return start, end


def compare_texts(old_text: str, new_text: str) -> list[DiffLine]:
    old, new = _lines(old_text), _lines(new_text)
    start, end = common_ends(old, new)
    result = [_same(old, n, n) for n in range(start)]
    old_middle, new_middle = old[start : len(old) - end], new[start : len(new) - end]
    matcher = SequenceMatcher(None, old_middle, new_middle, autojunk=False)
    for tag, a, a_end, b, b_end in matcher.get_opcodes():
        if tag == "equal":
            result += [_same(old, start + a + n, start + b + n) for n in range(a_end - a)]
        else:
            result += _changed(
                [(start + n, old[start + n]) for n in range(a, a_end)],
                [(start + n, new[start + n]) for n in range(b, b_end)],
            )
    result += [_same(old, len(old) - n, len(new) - n) for n in range(end, 0, -1)]
    return result


def _lines(text: str) -> list[str]:
    lines = text.split("\n")
    return lines[:-1] if not lines[-1] else lines


def _same(old: Sequence[str], old_index: int, new_index: int) -> DiffLine:
    text = old[old_index]
    return DiffLine(Change.SAME, old_index + 1, text, new_index + 1, text)


def _changed(old: list[tuple[int, str]], new: list[tuple[int, str]]) -> list[DiffLine]:
    """Pair lines that describe the same mapping, in order; the rest was added or removed."""
    result: list[DiffLine] = []
    entries = [_entry(text) for _, text in new]
    position = 0
    for index, text in old:
        entry = _entry(text)
        pair = _find(entry, entries, position)
        if pair is None or entry is None:
            result.append(DiffLine(Change.REMOVED, index + 1, text))
            continue
        result += [DiffLine(Change.ADDED, 0, "", n + 1, t) for n, t in new[position:pair]]
        change, details = _describe(entry, entries[pair])
        number, new_line = new[pair]
        result.append(DiffLine(change, index + 1, text, number + 1, new_line, details))
        position = pair + 1
    result += [DiffLine(Change.ADDED, 0, "", n + 1, t) for n, t in new[position:]]
    return result


def _entry(line: str) -> HostsEntry | None:
    entry = parse_line(0, line)
    return entry if entry and entry.status is not EntryStatus.INVALID else None


_NEAR = 200  # lines to look ahead, so that two long unrelated versions stay fast


def _find(entry: HostsEntry | None, entries: list[HostsEntry | None], start: int) -> int | None:
    if entry is None:
        return None
    by_address = None
    names = set(entry.hostnames)
    for index in range(start, min(len(entries), start + _NEAR)):
        other = entries[index]
        if other is None:
            continue
        if names & set(other.hostnames):
            return index
        if by_address is None and entry.address == other.address:
            by_address = index
    return by_address


def _describe(old: HostsEntry, new: HostsEntry | None) -> tuple[Change, str]:
    assert new is not None  # `_find` returns only lines with an entry
    pairs = (
        ("Address", old.address, new.address),
        ("Hostnames", " ".join(old.hostnames), " ".join(new.hostnames)),
        ("Comment", old.comment, new.comment),
    )
    details = [f"{name}: {a or 'none'} → {b or 'none'}" for name, a, b in pairs if a != b]
    if old.enabled == new.enabled:
        return Change.MODIFIED, "; ".join(details) or "Only spacing"
    change = Change.ENABLED if new.enabled else Change.DISABLED
    return change, "; ".join(details)
