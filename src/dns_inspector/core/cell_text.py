"""Cells on the clipboard, as Excel, Google Sheets and text files write them."""

from __future__ import annotations

import csv
import io
import re
from collections.abc import Sequence

from dns_inspector.core.hosts_parser import address_problem

_SEPARATORS = (",", ";")


def read_cells(text: str, *, mappings: bool = False) -> list[list[str]]:
    """Rows of values. With `mappings`, the first column holds addresses.

    Tabs always separate columns. Commas, semicolons and spaces do so only when every row then
    starts with an address, because a value may contain them.
    """
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\0", "")
    if text.endswith("\n"):
        text = text[:-1]  # Excel ends the last row as well
    if not text:
        return []
    if "\t" in text:
        return _split(text, "\t")
    if mappings:
        for separator in _SEPARATORS:
            rows = _split(text, separator)
            if any(len(row) > 1 for row in rows) and _start_with_addresses(rows):
                return rows
        rows = [_split_mapping(line) for line in text.split("\n")]
        if any(len(row) > 1 for row in rows) and _start_with_addresses(rows):
            return rows
    return _split(text, "\t")


def _split(text: str, separator: str) -> list[list[str]]:
    try:
        # Quotes hold a separator, a line break or a quote that belongs to the value.
        rows = list(csv.reader(io.StringIO(text, newline=""), delimiter=separator, strict=True))
    except csv.Error:
        rows = [line.split(separator) for line in text.split("\n")]
    return [row or [""] for row in rows]


def _start_with_addresses(rows: Sequence[Sequence[str]]) -> bool:
    return all(not any(row) or not address_problem(row[0].strip()) for row in rows)


def _split_mapping(line: str) -> list[str]:
    """`192.0.2.1  a.example.com b.example.com  # comment`"""
    mapping, mark, comment = line.partition("#")
    parts = re.split(r"\s+", mapping.strip(), maxsplit=1)
    return [*parts, comment.strip()] if mark and len(parts) == 2 else parts


def write_cells(rows: Sequence[Sequence[str]]) -> str:
    """Tab-separated text that spreadsheets read as cells."""
    return "\n".join("\t".join(_quoted(value) for value in row) for row in rows)


def _quoted(value: str) -> str:
    if any(ch in value for ch in '\t\n"'):
        return '"' + value.replace('"', '""') + '"'
    return value
