"""The Hosts file while it is edited: one text that the table and the raw view both change.

Lines that the user does not touch keep every byte, including their line endings.
"""

from __future__ import annotations

import re
import sys
import time
from collections.abc import Collection, Mapping, Sequence
from dataclasses import replace

from dns_inspector.core.errors import ValidationError
from dns_inspector.core.hosts_compare import common_ends
from dns_inspector.core.hosts_parser import draft_entry, parse_line
from dns_inspector.models.hosts import EntryStatus, HostsCells, HostsEntry, HostsText

MAX_BYTES = 20 * 1024 * 1024  # large block lists have a few megabytes
_BOM = b"\xef\xbb\xbf"
# An editor turns these into line breaks or drops them, which would change untouched lines.
_UNSAFE = re.compile("[\r\0\u2028\u2029\ufdd0\ufdd1]")
_CONTROL = re.compile(r"[\x00-\x08\x0a-\x1f\x7f\u0085\u2028\u2029]")

_BREAKS = re.compile(r"[\x00-\x1f\x7f\u0085\u2028\u2029]+")
# Start with "#", address, space, hostnames, space, "#" and comment of a valid line.
_PARTS = re.compile(r"(\s*(?:#+\s*)?)([^\s#]+)(\s+)([^#]*?)(\s*)(?:(#\s*)(.*))?")
_HISTORY_STEPS = 200
_HISTORY_SIZE = 64_000_000  # characters, so that a large block list does not fill the memory

type Problem = tuple[int, str]  # line number and what is wrong with it
type Values = Mapping[str, str | bool]  # by the names in `HostsCells`
type _Step = tuple[str, dict[int, HostsCells]]


def decode(data: bytes) -> HostsText:
    """Choose an encoding that gives the same bytes back."""
    candidates = ["utf-8-sig" if data.startswith(_BOM) else "utf-8"]
    candidates += ["mbcs"] if sys.platform == "win32" else []
    text = encoding = ""
    for encoding in [*candidates, "latin-1"]:  # latin-1 accepts every byte
        try:
            text = data.decode(encoding)
            if text.encode(encoding) == data:
                break
        except UnicodeError:
            continue
    windows_ends = text.count("\r\n")
    other_ends = text.count("\n") - windows_ends
    if windows_ends or other_ends:
        newline = "\r\n" if windows_ends >= other_ends else "\n"
    else:
        newline = "\r\n" if sys.platform == "win32" else "\n"
    text = text.replace("\r\n", "\n")
    obstacle = (
        "This Hosts file contains unusual control characters, so it cannot be edited here without "
        "changing them. Use the external editor."
        if _UNSAFE.search(text)
        else ""
    )
    return HostsText(data, text, encoding, newline, obstacle)


def clean_cell(field: str, value: str) -> str:
    """A pasted value as one line. Nothing else is corrected, so that mistakes stay visible."""
    value = _BREAKS.sub(" ", value).strip()
    return " ".join(value.replace(",", " ").split()) if field == "hostnames" else value


def _compose(cells: HostsCells) -> str:
    """A new line. Rows with missing values also get one, so that the raw text shows them."""
    text = f"{cells.address}\t{cells.hostnames}" if cells.address or cells.hostnames else ""
    text = text.rstrip()
    if cells.comment:
        text = f"{text or chr(9)}\t# {cells.comment}"
    return text if cells.enabled or not text else f"# {text}"


def _rewrite(line: str, entry: HostsEntry, cells: HostsCells) -> str:
    """Change only the edited values of a valid line and keep its spacing."""
    parts = _PARTS.fullmatch(line)
    if parts is None:
        return _compose(cells)
    lead, address, gap, names, space, mark, note = (part or "" for part in parts.groups())
    if cells.address != entry.address:
        address = cells.address
    if cells.hostnames != " ".join(entry.hostnames):
        names = cells.hostnames
    if cells.comment != entry.comment:
        note = cells.comment
        space, mark = (space or "\t", mark or "# ") if note else ("", "")
    return _switch(f"{lead}{address}{gap}{names}{space}{mark}{note}", cells.enabled)


def _switch(line: str, enabled: bool) -> str:
    is_enabled = not line.lstrip().startswith("#")
    if enabled == is_enabled:
        return line
    return re.sub(r"^\s*#+\s*", "", line) if enabled else f"# {line}"


class HostsDocument:
    """`text` is the whole truth, except for `drafts`: rows whose values do not make a line yet."""

    def __init__(self) -> None:
        self.base: HostsText | None = None
        self.text = ""
        self.drafts: dict[int, HostsCells] = {}  # by line number; replaced, never changed
        self.revision = 0  # counts every change
        self._undo: list[_Step] = []
        self._redo: list[_Step] = []
        self._typing = 0.0  # when the last group of typed changes started
        self._typed = 0.0  # and when it was continued

    def load(self, base: HostsText | None) -> None:
        """Start from a version of the file. This drops all changes."""
        self.base = base
        self._undo, self._redo = [], []
        self._show((base.text if base else "", {}))

    def saved(self, base: HostsText) -> None:
        """The working copy is now the file. The history stays if the text is the same."""
        if self.text == base.text and not self.drafts:
            self.base = base
        else:
            self.load(base)

    @property
    def is_changed(self) -> bool:
        if self.base is None:
            return False
        text = self._without_blank_rows()
        added_only = text != self.text and text == self.base.text + "\n"
        return text != self.base.text and not added_only

    @property
    def can_edit(self) -> bool:
        return self.base is not None and not self.base.obstacle

    # -- history -----------------------------------------------------------------------

    @property
    def can_undo(self) -> bool:
        return bool(self._undo)

    @property
    def can_redo(self) -> bool:
        return bool(self._redo)

    def undo(self) -> None:
        if self._undo:
            self._redo.append((self.text, self.drafts))
            self._show(self._undo.pop())

    def redo(self) -> None:
        if self._redo:
            self._undo.append((self.text, self.drafts))
            self._show(self._redo.pop())

    def _show(self, step: _Step) -> None:
        self.text, self.drafts = step
        self.revision += 1
        self._typed = 0.0

    def _change(self, text: str, drafts: dict[int, HostsCells], *, remember: bool = True) -> None:
        if (text, drafts) == (self.text, self.drafts):
            return
        if remember:
            self._undo.append((self.text, self.drafts))
            size = 0
            for index in range(len(self._undo) - 1, -1, -1):
                size += len(self._undo[index][0])
                if size > _HISTORY_SIZE or len(self._undo) - index > _HISTORY_STEPS:
                    del self._undo[: index + 1]
                    break
        self._redo = []
        self._show((text, drafts))

    # -- changes -----------------------------------------------------------------------

    def type_text(self, text: str) -> None:
        """A change in the raw text. Fast typing becomes one step of the history."""
        now = time.monotonic()
        continues = now - self._typed < 1 and now - self._typing < 5 and bool(self._undo)
        drafts = self._moved_drafts(text) if self.drafts else {}
        started = self._typing if continues else now
        self._change(text, drafts, remember=not continues)
        self._typing, self._typed = started, now

    def _moved_drafts(self, text: str) -> dict[int, HostsCells]:
        """Rows stay unfinished rows as long as their own line was not edited."""
        old, new = self.text.split("\n"), text.split("\n")
        start, end = common_ends(old, new)
        moved = {}
        for number, cells in self.drafts.items():
            if number <= start:
                moved[number] = cells
            elif number > len(old) - end:
                moved[number + len(new) - len(old)] = cells
        return moved

    def set_cells(
        self, changes: Mapping[int, Values], new_rows: Sequence[Values] = ()
    ) -> list[int]:
        """Change cells of lines and append rows, as one step. Returns the new line numbers."""
        lines, drafts = self.text.split("\n"), dict(self.drafts)
        for number, values in changes.items():
            old = drafts.pop(number, None)
            entry = None if old else parse_line(number, lines[number - 1])
            cells = _with(old or (entry.cells if entry else HostsCells()), values)
            valid = entry is not None and entry.status is not EntryStatus.INVALID
            line = _rewrite(lines[number - 1], entry, cells) if entry and valid else _compose(cells)
            self._put(lines, drafts, number, line, cells)
        # A last line that is empty is only the end of the line before it.
        if new_rows and not lines[-1] and len(lines) not in drafts:
            lines.pop()
        added = []
        for values in new_rows:
            lines.append("")
            cells = _with(HostsCells(), values)
            self._put(lines, drafts, len(lines), _compose(cells), cells)
            added.append(len(lines))
        if added:
            lines.append("")
        self._change("\n".join(lines), drafts)
        return added

    @staticmethod
    def _put(
        lines: list[str], drafts: dict[int, HostsCells], number: int, line: str, cells: HostsCells
    ) -> None:
        """Keep the values apart when the line would not be read as what the user entered."""
        lines[number - 1] = line
        entry = parse_line(number, line)
        read = entry.cells if entry and entry.status is not EntryStatus.INVALID else None
        if read is None or replace(read, address=cells.address) != cells:
            drafts[number] = cells

    def remove(self, numbers: Collection[int]) -> None:
        gone = set(numbers)
        kept, drafts = [], {}
        for number, line in enumerate(self.text.split("\n"), start=1):
            if number not in gone:
                kept.append(line)
                if number in self.drafts:
                    drafts[len(kept)] = self.drafts[number]
        self._change("\n".join(kept), drafts)

    def entry(self, number: int) -> HostsEntry | None:
        return self.entries([number]).get(number)

    def entries(self, numbers: Collection[int]) -> dict[int, HostsEntry]:
        """Single rows, without the comparison with other rows."""
        lines = self.text.split("\n")
        found = {
            n: draft_entry(n, self.drafts[n]) if n in self.drafts else parse_line(n, lines[n - 1])
            for n in numbers
        }
        return {number: entry for number, entry in found.items() if entry}

    # -- saving ------------------------------------------------------------------------

    def _without_blank_rows(self) -> str:
        blank = {number for number, cells in self.drafts.items() if cells.is_blank}
        if not blank:
            return self.text
        lines = self.text.split("\n")
        return "\n".join(x for n, x in enumerate(lines, start=1) if n not in blank)

    def problems(self) -> list[Problem]:
        """What prevents saving. Lines that were in the file before are the user's own matter."""
        known = set(self.base.text.split("\n")) if self.base else set()
        found: list[Problem] = []
        encoding = self.base.encoding if self.base else "utf-8"
        for number, line in enumerate(self.text.split("\n"), start=1):
            if cells := self.drafts.get(number):
                if not cells.is_blank:
                    found.append((number, draft_entry(number, cells).problem))
                continue
            if line in known:
                continue
            if _CONTROL.search(line):
                found.append((number, "Contains a control character"))
                continue
            try:
                line.encode(encoding)
            except UnicodeError:
                found.append((number, "Has a character that the encoding of this file lacks"))
                continue
            entry = parse_line(number, line)
            if entry and entry.status is EntryStatus.INVALID:
                found.append((number, entry.problem))
        return found

    def encode(self) -> bytes:
        """The bytes to save, without rows that are still empty. Call `problems` first."""
        if self.base is None:
            raise ValidationError("There is no Hosts file to save.")
        text = _with_line_ends(self.base, self._without_blank_rows())
        data = text.encode(self.base.encoding)
        if len(data) > MAX_BYTES:
            raise ValidationError(f"The content is larger than {MAX_BYTES // 1024 // 1024} MB.")
        return data


def _with(cells: HostsCells, values: Values) -> HostsCells:
    cleaned = {k: clean_cell(k, v) if isinstance(v, str) else v for k, v in values.items()}
    return replace(cells, **cleaned)


def _with_line_ends(base: HostsText, text: str) -> str:
    """Line endings of the unchanged start and end of the file stay as they are."""
    old = base.data.decode(base.encoding).split("\n")
    new = text.split("\n")
    plain = [x.removesuffix("\r") for x in old[:-1]]
    # The last part of each has no line ending, so it is not compared.
    start, end = common_ends(plain, new[:-1])
    if new[-1] != old[-1]:
        end = 0
    parts = []
    count = len(new) - 1
    for index, line in enumerate(new[:-1]):
        if index < start:
            parts.append(old[index] + "\n")
        elif index >= count - end:
            parts.append(old[index - count + len(plain)] + "\n")
        else:
            parts.append(line + base.newline)
    return "".join(parts) + new[-1]
