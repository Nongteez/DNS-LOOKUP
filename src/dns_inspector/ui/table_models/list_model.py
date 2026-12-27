"""Small read-only table model described by columns, and a filter for it."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QSortFilterProxyModel, Qt

from dns_inspector.ui.text import tooltip
from dns_inspector.ui.themes.theme import theme

SORT_ROLE = Qt.ItemDataRole.UserRole + 1
LOGO_ROLE = Qt.ItemDataRole.UserRole + 2
TINT_ROLE = Qt.ItemDataRole.UserRole + 3  # colour token for the background of a cell
_EMPTY = QModelIndex()


@dataclass(frozen=True, slots=True)
class ListColumn[T]:
    title: str
    width: int
    text: Callable[[T], str]
    icon: Callable[[T], tuple[str, str] | None] | None = None
    token: Callable[[T], str] | None = None
    sort: Callable[[T], Any] | None = None
    # For a column that shows logos: what they stand for, and the text that explains them.
    logos: Callable[[T], Sequence[Any]] | None = None
    tip: Callable[[T], str] | None = None
    tint: Callable[[T], str | None] | None = None


class ListModel[T](QAbstractTableModel):
    def __init__(self, columns: Sequence[ListColumn[T]]) -> None:
        super().__init__()
        self.columns = columns
        self.rows: list[T] = []
        theme().changed.connect(self._repaint)

    def _repaint(self) -> None:
        if self.rows and self.columns:
            last = self.index(len(self.rows) - 1, len(self.columns) - 1)
            self.dataChanged.emit(self.index(0, 0), last)

    def set_rows(self, rows: Sequence[T]) -> None:
        self.beginResetModel()
        self.rows = list(rows)
        self.endResetModel()

    def rowCount(self, parent: QModelIndex = _EMPTY) -> int:
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent: QModelIndex = _EMPTY) -> int:
        return 0 if parent.isValid() else len(self.columns)

    def headerData(self, section: int, orientation: Qt.Orientation, role: int = 0) -> Any:
        if orientation is Qt.Orientation.Horizontal and role == Qt.ItemDataRole.DisplayRole:
            return self.columns[section].title
        return None

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole) -> Any:
        if not index.isValid():
            return None
        row, column = self.rows[index.row()], self.columns[index.column()]
        if role == Qt.ItemDataRole.DisplayRole:
            return column.text(row)
        if role == SORT_ROLE:
            return column.sort(row) if column.sort else column.text(row).casefold()
        if role == Qt.ItemDataRole.ToolTipRole:
            return tooltip(column.tip(row) if column.tip else column.text(row))
        if role == TINT_ROLE and column.tint:
            return column.tint(row)
        if role == LOGO_ROLE and column.logos:
            return column.logos(row)
        if role == Qt.ItemDataRole.AccessibleTextRole and column.logos:
            return column.text(row) or "No matching provider"
        if role == Qt.ItemDataRole.DecorationRole and column.icon:
            style = column.icon(row)
            return theme().icon(*style) if style else None
        if role == Qt.ItemDataRole.ForegroundRole and column.token:
            return theme().color(column.token(row))
        return None


class ListFilter[T](QSortFilterProxyModel):
    """Sorts a `ListModel` and shows only the rows a function accepts."""

    def __init__(self, model: ListModel[T]) -> None:
        super().__init__()
        self._model = model
        self._accepts: Callable[[T], bool] | None = None
        self.setSortRole(SORT_ROLE)
        self.setSourceModel(model)

    @property
    def is_active(self) -> bool:
        return self._accepts is not None

    def set_filter(self, accepts: Callable[[T], bool] | None) -> None:
        self.beginFilterChange()
        self._accepts = accepts
        self.endFilterChange()

    def filterAcceptsRow(self, row: int, parent: QModelIndex) -> bool:
        return self._accepts is None or self._accepts(self._model.rows[row])

    def row_at(self, row: int) -> T:
        return self._model.rows[self.mapToSource(self.index(row, 0)).row()]

    def visible_rows(self) -> list[T]:
        return [self.row_at(row) for row in range(self.rowCount())]
