"""A table that works like a spreadsheet: cells to select, type into, copy and paste."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from PySide6.QtCore import (
    QEvent,
    QItemSelection,
    QItemSelectionModel,
    QModelIndex,
    QObject,
    QRect,
    Qt,
    Signal,
)
from PySide6.QtGui import (
    QGuiApplication,
    QKeyEvent,
    QKeySequence,
    QMouseEvent,
    QPainter,
    QPen,
    QResizeEvent,
)
from PySide6.QtWidgets import (
    QAbstractItemDelegate,
    QAbstractItemView,
    QLineEdit,
    QStyleOptionViewItem,
    QWidget,
)

from dns_inspector.core.cell_text import write_cells
from dns_inspector.ui.components.table import DataTable, RowHover
from dns_inspector.ui.table_models.list_model import ListFilter, ListModel
from dns_inspector.ui.themes.theme import theme
from dns_inspector.ui.themes.tokens import Size

_Key = Qt.Key
_Modifier = Qt.KeyboardModifier
_Select = QItemSelectionModel.SelectionFlag
_DISPLAY = Qt.ItemDataRole.DisplayRole


class SheetModel[T](ListModel[T]):
    """Rows that change while they are edited."""

    def update_rows(self, rows: Sequence[T]) -> None:
        """Show new rows without a reset, which would close an editor and lose the selection."""
        old, new = self.rows, list(rows)
        if old == new:
            return
        limit = min(len(old), len(new))
        first = next((n for n in range(limit) if old[n] != new[n]), limit)
        extra = len(new) - len(old)
        if extra > 0:
            self.beginInsertRows(QModelIndex(), first, first + extra - 1)
        elif extra < 0:
            self.beginRemoveRows(QModelIndex(), first, first - extra - 1)
        self.rows = new
        if extra > 0:
            self.endInsertRows()
        elif extra < 0:
            self.endRemoveRows()
        if first < len(new):
            last = len(new) - 1
            while not extra and last > first and old[last] == new[last]:
                last -= 1
            self.dataChanged.emit(self.index(first, 0), self.index(last, len(self.columns) - 1))


class _SheetDelegate(RowHover):
    """Outlines the current cell, and moves on from a cell editor like a spreadsheet."""

    def __init__(self, table: CellSheet) -> None:
        super().__init__(table)
        self._table = table

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex) -> None:
        super().paint(painter, option, index)
        if index == self._table.currentIndex() and self._table.hasFocus():
            painter.save()
            painter.setPen(QPen(theme().color("focus"), 2))
            painter.drawRect(QRect(option.rect).adjusted(1, 1, -2, -2))
            painter.restore()

    def createEditor(
        self, parent: QWidget, option: QStyleOptionViewItem, index: QModelIndex
    ) -> QWidget:
        editor = QLineEdit(parent)
        title = index.model().headerData(index.column(), Qt.Orientation.Horizontal, _DISPLAY)
        editor.setAccessibleName(f"{title}, row {index.row() + 1}")
        return editor

    def eventFilter(self, editor: QObject, event: QEvent) -> bool:
        if event.type() is QEvent.Type.KeyPress and isinstance(event, QKeyEvent):
            step = _step_of(event)
            if step:
                self._finish(editor)
                if not self._table.move_by(*step):
                    self._table.setFocus()
                return True
            if event.matches(QKeySequence.StandardKey.Paste):
                text = QGuiApplication.clipboard().text()
                if "\t" in text or "\n" in text.strip("\r\n"):
                    self._finish(editor)
                    self._table.paste_requested.emit()
                    return True
        return super().eventFilter(editor, event)

    def _finish(self, editor: QObject) -> None:
        self.commitData.emit(editor)
        self.closeEditor.emit(editor, QAbstractItemDelegate.EndEditHint.NoHint)


def _step_of(event: QKeyEvent) -> tuple[int, int] | None:
    """Rows and cells to move. Enter goes down and Tab to the right; Shift turns around."""
    if event.modifiers() & (_Modifier.ControlModifier | _Modifier.AltModifier):
        return None
    back = bool(event.modifiers() & _Modifier.ShiftModifier)
    if event.key() in (_Key.Key_Return, _Key.Key_Enter):
        return (-1 if back else 1), 0
    if event.key() == _Key.Key_Backtab or (event.key() == _Key.Key_Tab and back):
        return 0, -1
    return (0, 1) if event.key() == _Key.Key_Tab else None


class CellSheet(DataTable):
    """Cells instead of rows. A click on a row number selects the whole row.

    The table changes nothing itself. It reports what the user did, and the page applies it.
    """

    EDITABLE: tuple[int, ...] = ()  # columns that hold a value of the user
    ROW_COLUMN = 0  # its cells stand for the whole row

    paste_requested = Signal()
    clear_requested = Signal()
    toggle_requested = Signal()
    undo_requested = Signal()
    redo_requested = Signal()
    height_changed = Signal()
    _row_press = False  # the mouse was pressed on a row number

    def __init__(self, model: ListFilter[Any], name: str) -> None:
        super().__init__(model, name)
        self._rows = model
        self.setProperty("inset", True)
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectItems)
        trigger = QAbstractItemView.EditTrigger
        self.setEditTriggers(
            trigger.DoubleClicked
            | trigger.SelectedClicked
            | trigger.EditKeyPressed
            | trigger.AnyKeyPressed
        )
        self._hover = _SheetDelegate(self)
        self.setItemDelegate(self._hover)
        for signal in (model.rowsInserted, model.rowsRemoved, model.modelReset):
            signal.connect(lambda *_: self.height_changed.emit())
        model.layoutChanged.connect(lambda *_: self.height_changed.emit())
        self.horizontalScrollBar().rangeChanged.connect(lambda *_: self.height_changed.emit())

    @property
    def content_height(self) -> int:
        bar = self.horizontalScrollBar()
        extra = bar.sizeHint().height() if bar.maximum() > 0 else 0
        rows = self.model().rowCount() * Size.ROW
        return self.horizontalHeader().height() + rows + extra + 2 * self.frameWidth()

    # -- selection ---------------------------------------------------------------------

    def selected_rows(self) -> list[int]:
        """Rows with at least one selected cell."""
        rows: set[int] = set()
        for part in self.selectionModel().selection():
            rows.update(range(part.top(), part.bottom() + 1))
        return sorted(rows)

    def selected_cells(self) -> list[tuple[int, int]]:
        """Selected cells that hold a value of the user, as (row, column)."""
        cells = {
            (row, column)
            for part in self.selectionModel().selection()
            for row in range(part.top(), part.bottom() + 1)
            for column in self.EDITABLE
            if part.left() <= column <= part.right()
        }
        return sorted(cells)

    def selectionCommand(
        self, index: QModelIndex, event: QEvent | None = None
    ) -> QItemSelectionModel.SelectionFlag:
        command = super().selectionCommand(index, event)
        if command == _Select.NoUpdate:
            return command
        on_key = isinstance(event, QKeyEvent)
        if (index.column() == self.ROW_COLUMN and on_key) or (self._row_press and not on_key):
            command |= _Select.Rows
        return command

    def mousePressEvent(self, event: QMouseEvent) -> None:
        self._row_press = self.columnAt(int(event.position().x())) == self.ROW_COLUMN
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        super().mouseReleaseEvent(event)
        self._row_press = False

    def select_block(self, rows: Sequence[int], columns: Sequence[int]) -> None:
        """Select the cells where given rows and columns cross. The first one gets the focus."""
        if not rows or not columns:
            return
        selection = self.selectionModel()
        first = self.model().index(rows[0], columns[0])
        selection.setCurrentIndex(first, _Select.ClearAndSelect)
        cells = QItemSelection()  # at once, because every change updates the page
        for top, bottom in _ranges(rows):
            for left, right in _ranges(columns):
                cells.select(self.model().index(top, left), self.model().index(bottom, right))
        selection.select(cells, _Select.Select)
        self.scrollTo(first)

    # -- moving ------------------------------------------------------------------------

    def move_by(self, rows: int, cells: int) -> bool:
        """Go to another row, or to the next cell that can be edited. False at the end."""
        current = self.currentIndex()
        if not current.isValid():
            return False
        row, column = current.row(), current.column()
        if rows:
            row += rows
        elif cells > 0:
            column = next((c for c in self.EDITABLE if c > column), -1)
            if column < 0:
                row, column = row + 1, self.EDITABLE[0]
        else:
            column = next((c for c in reversed(self.EDITABLE) if c < column), -1)
            if column < 0:
                row, column = row - 1, self.EDITABLE[-1]
        if not 0 <= row < self.model().rowCount():
            return False
        self.go_to(row, column)
        return True

    def go_to(self, row: int, column: int) -> None:
        """Select one cell. `setCurrentIndex` would extend the selection while Shift is held."""
        index = self.model().index(row, column)
        self.selectionModel().setCurrentIndex(index, _Select.ClearAndSelect)
        self.scrollTo(index)

    def focusNextPrevChild(self, forward: bool) -> bool:
        """Tab walks through the cells, and leaves the table after the last one."""
        if self.move_by(0, 1 if forward else -1):
            return True
        return super().focusNextPrevChild(forward)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        standard = QKeySequence.StandardKey
        actions = (
            (standard.Copy, self.copy),
            (standard.Cut, self.cut),
            (standard.Paste, self.paste_requested.emit),
            (standard.Undo, self.undo_requested.emit),
            (standard.Redo, self.redo_requested.emit),
        )
        for key, run in actions:
            if event.matches(key):
                run()
                return
        plain = not event.modifiers() & ~_Modifier.KeypadModifier
        if event.key() == _Key.Key_Tab and event.modifiers() & (
            _Modifier.ControlModifier | _Modifier.MetaModifier
        ):
            super().focusNextPrevChild(True)  # the way out of a long table
        elif step := _step_of(event):
            self.move_by(*step)
        elif plain and event.key() in (_Key.Key_Delete, _Key.Key_Backspace):
            self.clear_requested.emit()
        elif (
            plain
            and event.key() == _Key.Key_Space
            and self.currentIndex().column() not in self.EDITABLE
        ):
            self.toggle_requested.emit()
        else:
            super().keyPressEvent(event)

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self.height_changed.emit()

    @property
    def cell_editor(self) -> QWidget | None:
        """The field in which a value is being typed; a closed one can still exist for a moment."""
        editing = self.state() == QAbstractItemView.State.EditingState
        return self.indexWidget(self.currentIndex()) if editing else None

    def finish_editing(self) -> None:
        """Take over a value that is still being typed."""
        if editor := self.cell_editor:
            self.commitData(editor)
            self.closeEditor(editor, QAbstractItemDelegate.EndEditHint.NoHint)

    # -- clipboard ---------------------------------------------------------------------

    def _value(self, row: int, column: int) -> str:
        """What the user entered; a cell can show more than that."""
        index = self.model().index(row, column)
        entered = index.data(Qt.ItemDataRole.EditRole)
        return index.data() if entered is None else entered

    def copied_text(self) -> str:
        """The selected values. Calculated columns are left out, so that rows can be pasted."""
        cells = self.selected_cells()
        if not cells:
            indexes = sorted(self.selectedIndexes(), key=lambda i: (i.row(), i.column()))
            rows: dict[int, list[str]] = {}
            for index in indexes:
                rows.setdefault(index.row(), []).append(str(index.data() or ""))
            return write_cells(list(rows.values()))
        columns = sorted({column for _, column in cells})
        chosen = set(cells)
        return write_cells(
            [
                [self._value(row, column) if (row, column) in chosen else "" for column in columns]
                for row in sorted({row for row, _ in cells})
            ]
        )

    def copy(self) -> None:
        if self.selectionModel().hasSelection():
            QGuiApplication.clipboard().setText(self.copied_text())

    def cut(self) -> None:
        self.copy()
        self.clear_requested.emit()

    def paste_start(self) -> tuple[int, int]:
        """Row and editable column where pasting starts; a new row without a current cell."""
        cells = self.selected_cells()
        if cells:
            return cells[0]
        current = self.currentIndex()
        if not current.isValid():
            return self.model().rowCount(), self.EDITABLE[0]
        return current.row(), next(
            (c for c in self.EDITABLE if c >= current.column()), self.EDITABLE[-1]
        )


def _ranges(numbers: Sequence[int]) -> list[tuple[int, int]]:
    """`[1, 2, 3, 7]` gives `[(1, 3), (7, 7)]`."""
    found: list[tuple[int, int]] = []
    for number in sorted(numbers):
        if found and number == found[-1][1] + 1:
            found[-1] = (found[-1][0], number)
        else:
            found.append((number, number))
    return found
