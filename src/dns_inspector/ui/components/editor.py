"""Plain-text editor with line numbers, marked lines and file drop."""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path

from PySide6.QtCore import QRect, QSize, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QDragEnterEvent,
    QDragMoveEvent,
    QDropEvent,
    QPainter,
    QPaintEvent,
    QResizeEvent,
    QTextCursor,
    QTextDocument,
    QTextFormat,
)
from PySide6.QtWidgets import QPlainTextEdit, QTextEdit, QWidget

from dns_inspector.ui.components.file_drop import dropped_file
from dns_inspector.ui.themes.theme import theme
from dns_inspector.ui.themes.tokens import Space

_MAX_MARKS = 300
_MAX_FOUND = 500


class _Gutter(QWidget):
    def __init__(self, editor: LineEditor) -> None:
        super().__init__(editor)
        self._editor = editor

    def sizeHint(self) -> QSize:
        return QSize(self._editor.gutter_width(), 0)

    def paintEvent(self, event: QPaintEvent) -> None:
        self._editor.paint_gutter(event)


class LineEditor(QPlainTextEdit):
    file_dropped = Signal(Path)
    HEIGHT = 130

    def __init__(self, name: str, placeholder: str, *, accept_files: bool = False) -> None:
        super().__init__()
        self.setAccessibleName(name)
        self.setPlaceholderText(placeholder)
        self.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.setTabChangesFocus(True)
        self._accept_files = accept_files
        self._marks: list[tuple[int, str]] = []
        self._gutter = _Gutter(self)
        self.blockCountChanged.connect(self._update_margins)
        self.updateRequest.connect(self._scroll_gutter)
        theme().changed.connect(self._apply_marks)
        self._update_margins()

    def sizeHint(self) -> QSize:
        """Small, so that an editor only grows into height that is left over."""
        return QSize(super().sizeHint().width(), self.HEIGHT)

    # -- line numbers ----------------------------------------------------------

    def gutter_width(self) -> int:
        digits = max(2, len(str(self.blockCount())))
        return self.fontMetrics().horizontalAdvance("9") * digits + Space.LG

    def _update_margins(self) -> None:
        self.setViewportMargins(self.gutter_width(), 0, 0, 0)

    def _scroll_gutter(self, rect: QRect, dy: int) -> None:
        if dy:
            self._gutter.scroll(0, dy)
        else:
            self._gutter.update(0, rect.y(), self._gutter.width(), rect.height())

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._update_margins()
        area = self.contentsRect()
        self._gutter.setGeometry(area.left(), area.top(), self.gutter_width(), area.height())

    def paint_gutter(self, event: QPaintEvent) -> None:
        painter = QPainter(self._gutter)
        painter.setFont(self.font())
        painter.setPen(theme().color("text_muted"))
        line_height = self.fontMetrics().height()
        block = self.firstVisibleBlock()
        offset = self.contentOffset()
        while block.isValid():
            box = self.blockBoundingGeometry(block).translated(offset)
            if box.top() > event.rect().bottom():
                break
            painter.drawText(
                QRect(0, round(box.top()), self._gutter.width() - Space.SM, line_height),
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignTop,
                str(block.blockNumber() + 1),
            )
            block = block.next()

    # -- marked lines ------------------------------------------------------------

    def set_marks(self, marks: Iterable[tuple[int, str]]) -> None:
        """Colour lines: pairs of 1-based line number and colour token."""
        self._marks = list(marks)[:_MAX_MARKS]
        self._apply_marks()

    def _apply_marks(self) -> None:
        selections = []
        for number, token in self._marks:
            block = self.document().findBlockByNumber(number - 1)
            if not block.isValid():
                continue
            selection = QTextEdit.ExtraSelection()
            selection.format.setBackground(QColor(theme().color(token)))
            selection.format.setProperty(QTextFormat.Property.FullWidthSelection, True)
            selection.cursor = QTextCursor(block)
            selections.append(selection)
        self.setExtraSelections(selections)

    def replace_text(self, text: str) -> None:
        """Replace everything as one undoable step."""
        cursor = self.textCursor()
        cursor.beginEditBlock()
        cursor.select(QTextCursor.SelectionType.Document)
        cursor.insertText(text)
        cursor.endEditBlock()

    # -- file drop ---------------------------------------------------------------

    def _dropped_file(self, event: QDropEvent) -> Path | None:
        return dropped_file(event.mimeData()) if self._accept_files else None

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if self._dropped_file(event):
            event.acceptProposedAction()
        else:
            super().dragEnterEvent(event)

    def dragMoveEvent(self, event: QDragMoveEvent) -> None:
        if self._dropped_file(event):
            event.acceptProposedAction()
        else:
            super().dragMoveEvent(event)

    def dropEvent(self, event: QDropEvent) -> None:
        if path := self._dropped_file(event):
            event.acceptProposedAction()
            self.file_dropped.emit(path)
        else:
            super().dropEvent(event)


class SearchEditor(LineEditor):
    """Marks every place of a searched text."""

    def __init__(self, name: str, placeholder: str) -> None:
        self._needle = ""
        super().__init__(name, placeholder)

    @property
    def content(self) -> str:
        # toPlainText() would replace non-breaking spaces, also in lines nobody touched.
        return self.document().toRawText().replace("\u2029", "\n")

    # -- search ------------------------------------------------------------------------

    def search(self, needle: str) -> int:
        """Mark all places and go to the first one; returns how many there are."""
        self._needle = needle
        self._apply_marks()
        found = self.content.casefold().count(needle.casefold()) if needle else 0
        if found:
            cursor = self.textCursor()
            cursor.setPosition(cursor.selectionStart())
            self.setTextCursor(cursor)
            self.find_next()
        return found

    def find_next(self) -> None:
        if self._needle and not self.find(self._needle):
            self.moveCursor(QTextCursor.MoveOperation.Start)  # start again at the top
            self.find(self._needle)

    def _apply_marks(self) -> None:
        super()._apply_marks()
        if not self._needle:
            return
        found = self.extraSelections()
        cursor = QTextCursor(self.document())
        for _ in range(_MAX_FOUND):
            cursor = self.document().find(self._needle, cursor, QTextDocument.FindFlag(0))
            if cursor.isNull():
                break
            selection = QTextEdit.ExtraSelection()
            selection.format.setBackground(QColor(theme().color("warning_soft")))
            selection.format.setForeground(QColor(theme().color("text")))
            selection.cursor = cursor
            found.append(selection)
        self.setExtraSelections(found)
