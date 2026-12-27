"""The text of a Hosts file: line numbers, colours for its parts, and search."""

from __future__ import annotations

import re

from PySide6.QtCore import QEvent, Signal
from PySide6.QtGui import (
    QContextMenuEvent,
    QKeyEvent,
    QKeySequence,
    QSyntaxHighlighter,
    QTextCharFormat,
    QTextCursor,
)

from dns_inspector.core.hosts_parser import address_problem
from dns_inspector.ui.components.editor import SearchEditor
from dns_inspector.ui.themes.theme import theme

LARGE = 200_000  # characters; a longer text is parsed in the background and has no colours
_WORD = re.compile(r"\S+")


class _Colours(QSyntaxHighlighter):
    """Address, hostnames and comment. Invalid lines are marked by the editor."""

    enabled = True

    def highlightBlock(self, text: str) -> None:
        if not self.enabled:
            return
        mapping, mark, _ = text.partition("#")
        for number, word in enumerate(_WORD.finditer(mapping)):
            token = "success" if number else "danger" if address_problem(word[0]) else "info"
            self._colour(word.start(), len(word[0]), token)
        if mark:
            self._colour(len(mapping), len(text) * 2, "text_muted")

    def _colour(self, start: int, count: int, token: str) -> None:
        style = QTextCharFormat()
        style.setForeground(theme().color(token))
        self.setFormat(start, count, style)


class HostsEditor(SearchEditor):
    """The working document keeps the history, because the table changes the same text."""

    undo_requested = Signal()
    redo_requested = Signal()

    def __init__(self, name: str, *, read_only: bool = False) -> None:
        super().__init__(name, "The file is empty.")
        self.setUndoRedoEnabled(False)
        self.setReadOnly(read_only)
        self.can_undo = self.can_redo = False
        self._colours = _Colours(self.document())
        theme().changed.connect(self._colours.rehighlight)

    def show_text(self, text: str) -> None:
        """Replace only what differs, so that the cursor and the view stay where they are."""
        old = self.content
        if old == text:
            return
        self._colours.enabled = len(text) < LARGE
        start, old_end, new_end = _difference(old, text)
        if old_end - start > LARGE or new_end - start > LARGE:
            self.setPlainText(text)
            return
        place = self.textCursor().position()
        bar = self.verticalScrollBar()
        scrolled = bar.value()
        cursor = QTextCursor(self.document())
        cursor.setPosition(_units(old[:start]))
        cursor.setPosition(_units(old[:old_end]), QTextCursor.MoveMode.KeepAnchor)
        cursor.insertText(text[start:new_end])
        if place <= _units(old[:start]):  # inserting right at the cursor would move it along
            own = self.textCursor()
            own.setPosition(place)
            self.setTextCursor(own)
        bar.setValue(scrolled)

    def go_to_change(self, before: str) -> None:
        """Show where the text differs from an earlier one, after undo and redo."""
        text = self.content
        _, _, end = _difference(before, text)
        cursor = self.textCursor()
        cursor.setPosition(_units(text[:end]))
        self.setTextCursor(cursor)

    # -- history -----------------------------------------------------------------------

    def event(self, event: QEvent) -> bool:
        if event.type() is QEvent.Type.ShortcutOverride and isinstance(event, QKeyEvent):
            standard = QKeySequence.StandardKey
            if event.matches(standard.Undo) or event.matches(standard.Redo):
                event.accept()
                return True
        return super().event(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.matches(QKeySequence.StandardKey.Undo):
            self.undo_requested.emit()
        elif event.matches(QKeySequence.StandardKey.Redo):
            self.redo_requested.emit()
        else:
            super().keyPressEvent(event)

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:
        menu = self.createStandardContextMenu()
        for name, usable, signal in (
            ("edit-undo", self.can_undo, self.undo_requested),
            ("edit-redo", self.can_redo, self.redo_requested),
        ):
            for action in menu.actions():
                if action.objectName() == name:
                    action.setEnabled(usable and not self.isReadOnly())
                    action.triggered.connect(signal.emit)
        menu.exec(event.globalPos())
        menu.deleteLater()


def _difference(old: str, new: str) -> tuple[int, int, int]:
    """Start of the difference, and its end in both texts."""
    limit = min(len(old), len(new))
    start = _same_length(limit, lambda n: old[:n] == new[:n])
    rest = limit - start
    end = _same_length(rest, lambda n: not n or old[-n:] == new[-n:])
    return start, len(old) - end, len(new) - end


def _same_length(limit: int, same) -> int:
    """The largest n that is still the same. Slices compare much faster than a Python loop."""
    low, high = 0, limit
    while low < high:
        middle = (low + high + 1) // 2
        if same(middle):
            low = middle
        else:
            high = middle - 1
    return low


def _units(text: str) -> int:
    """Qt counts characters outside the basic plane, such as emojis, twice."""
    return len(text) + sum(ch > "\uffff" for ch in text) if not text.isascii() else len(text)
