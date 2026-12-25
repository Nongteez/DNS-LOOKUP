"""Small read-only table model described by columns; used by history and comparison."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt

from waf_dns_inspector.ui.text import tooltip
from waf_dns_inspector.ui.themes.theme import theme

_EMPTY = QModelIndex()


@dataclass(frozen=True, slots=True)
class ListColumn[T]:
    title: str
    width: int
    text: Callable[[T], str]
    icon: Callable[[T], tuple[str, str] | None] | None = None
    token: Callable[[T], str] | None = None


class ListModel[T](QAbstractTableModel):
    def __init__(self, columns: Sequence[ListColumn[T]]) -> None:
        super().__init__()
        self.columns = columns
        self.rows: list[T] = []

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
        if role == Qt.ItemDataRole.ToolTipRole:
            return tooltip(column.text(row))
        if role == Qt.ItemDataRole.DecorationRole and column.icon:
            style = column.icon(row)
            return theme().icon(*style) if style else None
        if role == Qt.ItemDataRole.ForegroundRole and column.token:
            return theme().color(column.token(row))
        return None
