"""One row per domain occurrence, one column per resolver, for one kind of record at a time."""

from __future__ import annotations

from collections.abc import Sequence
from enum import StrEnum
from typing import Any

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QSortFilterProxyModel, Qt

from dns_inspector.analysis.side_by_side import (
    ComparisonStatus,
    Record,
    SideBySide,
    absent_text,
    record_values,
)
from dns_inspector.models.lookup_result import DnsStatus, LookupResult
from dns_inspector.models.resolver import DnsTarget
from dns_inspector.ui.status_style import COMPARISON_STYLE, LOOKUP_STYLE
from dns_inspector.ui.table_models.list_model import SORT_ROLE
from dns_inspector.ui.text import tooltip
from dns_inspector.ui.themes.theme import theme

DOMAIN, FIRST_TARGET = 0, 1  # the status is the last column
_EMPTY = QModelIndex()
_ORDER = {status: index for index, status in enumerate(ComparisonStatus)}


class RecordView(StrEnum):
    OVERVIEW = "Overview"
    IPV4 = Record.IPV4.value
    IPV6 = Record.IPV6.value
    CNAME = Record.CNAME.value
    STATUS = Record.STATUS.value
    TIME = "Response Time"

    @property
    def shown(self) -> tuple[Record, ...]:
        """The records whose values are visible. Times are shown but never compared."""
        if self is RecordView.OVERVIEW:
            return (Record.STATUS, Record.IPV4, Record.IPV6)
        return () if self is RecordView.TIME else (Record(self.value),)


def time_text(result: LookupResult | None) -> str:
    return f"{result.duration_ms:,} ms" if result and result.timestamp else "Not measured"


def record_text(result: LookupResult | None, record: Record, separator: str = ", ") -> str:
    values = record_values(result, record)
    if not values:
        return absent_text(result, record)
    text = (" → " if record is Record.CNAME else separator).join(values)
    partial = result and not result.is_complete and record in (Record.IPV4, Record.IPV6)
    return f"{text}{separator}(may be incomplete)" if partial else text


class SideBySideModel(QAbstractTableModel):
    def __init__(self) -> None:
        super().__init__()
        self.targets: list[DnsTarget] = []
        self.rows: list[SideBySide] = []
        self.view = RecordView.OVERVIEW
        theme().changed.connect(self._repaint)

    @property
    def status_column(self) -> int:
        return FIRST_TARGET + len(self.targets)

    def set_rows(self, rows: Sequence[SideBySide], targets: Sequence[DnsTarget]) -> None:
        """Replace the rows. The selection survives when only the results changed."""
        same = len(rows) == len(self.rows) and list(targets) == self.targets
        if same and all(a.label == b.label for a, b in zip(rows, self.rows, strict=True)):
            self.rows = list(rows)
            self._repaint()
            return
        self.beginResetModel()
        self.targets, self.rows = list(targets), list(rows)
        self.endResetModel()

    def set_view(self, view: RecordView) -> None:
        self.view = view
        self._repaint()

    def _repaint(self) -> None:
        if self.rows:
            last = self.index(len(self.rows) - 1, self.columnCount() - 1)
            self.dataChanged.emit(self.index(0, 0), last)

    def rowCount(self, parent: QModelIndex = _EMPTY) -> int:
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent: QModelIndex = _EMPTY) -> int:
        return 0 if parent.isValid() else self.status_column + 1

    def headerData(self, section: int, orientation: Qt.Orientation, role: int = 0) -> Any:
        if orientation is not Qt.Orientation.Horizontal or section > self.status_column:
            return None
        if role not in (Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.ToolTipRole):
            return None
        if section in (DOMAIN, self.status_column):
            return "Domain" if section == DOMAIN else "Status"
        text = self.targets[section - FIRST_TARGET].label
        return text if role == Qt.ItemDataRole.DisplayRole else tooltip(f"Asked: {text}")

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole) -> Any:
        if not index.isValid():
            return None
        row, column = self.rows[index.row()], index.column()
        if column == DOMAIN:
            return self._domain(row, role)
        if column == self.status_column:
            return self._status(row, role)
        return self._answer(row, column - FIRST_TARGET, role)

    @staticmethod
    def _domain(row: SideBySide, role: int) -> Any:
        if role in (Qt.ItemDataRole.DisplayRole, SORT_ROLE):
            return row.label
        return tooltip(row.label) if role == Qt.ItemDataRole.ToolTipRole else None

    @staticmethod
    def _status(row: SideBySide, role: int) -> Any:
        icon, token = COMPARISON_STYLE[row.status]
        match role:
            case Qt.ItemDataRole.DisplayRole:
                return row.status.value
            case Qt.ItemDataRole.ToolTipRole:
                return tooltip(row.reason.replace("; ", "\n"))
            case Qt.ItemDataRole.DecorationRole:
                return theme().icon(icon, token)
            case Qt.ItemDataRole.ForegroundRole:
                return theme().color(token)
            case Qt.ItemDataRole.AccessibleTextRole:
                return f"{row.status.value}. {row.reason}"
        return _ORDER[row.status] if role == SORT_ROLE else None

    def _answer(self, row: SideBySide, target: int, role: int) -> Any:
        result = row.results[target]
        if role == Qt.ItemDataRole.DisplayRole:
            return self._text(result) + self._hidden_difference(row, target)
        if role == SORT_ROLE:
            if self.view is RecordView.TIME:
                return result.duration_ms if result and result.timestamp else -1
            return self._text(result).casefold()
        if role == Qt.ItemDataRole.ToolTipRole:
            return tooltip(_all_records(result))
        hidden = self._hidden_difference(row, target)
        differs = bool(hidden) or target in row.outliers(self.view.shown)
        if role == Qt.ItemDataRole.DecorationRole:
            if self.view in (RecordView.OVERVIEW, RecordView.STATUS) and result:
                return theme().icon(*LOOKUP_STYLE[result.state])
            return theme().icon("git-compare-arrows", "warning") if differs else None
        if role == Qt.ItemDataRole.ForegroundRole:
            if differs:
                return theme().color("warning")
            return None if self._has_value(result) else theme().color("text_muted")
        if role == Qt.ItemDataRole.AccessibleTextRole:
            return f"{self._text(result)}{hidden or (', different' if differs else '')}"
        return None

    def _hidden_difference(self, row: SideBySide, target: int) -> str:
        """The overview shows addresses, so it names a difference that is only in the CNAME."""
        if self.view is not RecordView.OVERVIEW or target not in row.outliers([Record.CNAME]):
            return ""
        return "" if target in row.outliers(self.view.shown) else "  ·  CNAME differs"

    def _has_value(self, result: LookupResult | None) -> bool:
        if self.view is RecordView.TIME:
            return bool(result and result.timestamp)
        if self.view is RecordView.OVERVIEW:
            return bool(result and result.ips)
        return bool(record_values(result, self.view.shown[0]))

    def _text(self, result: LookupResult | None) -> str:
        if self.view is RecordView.TIME:
            return time_text(result)
        if self.view is not RecordView.OVERVIEW:
            return record_text(result, self.view.shown[0])
        if result and result.ips:
            partial = "" if result.is_complete else ", (may be incomplete)"
            return ", ".join(result.ips) + partial
        return record_text(result, Record.STATUS)


def _all_records(result: LookupResult | None) -> str:
    if result is None:
        return absent_text(result, Record.STATUS)
    lines = [result.dns_status.label]
    if result.dns_status in (DnsStatus.RESOLVED, DnsStatus.NO_RECORDS):
        named = (Record.IPV4, Record.IPV6, Record.CNAME)
        lines += [f"{r.value}: {record_text(result, r, chr(10))}" for r in named]
    return "\n".join([*lines, time_text(result)])


class SideBySideFilter(QSortFilterProxyModel):
    def __init__(self, model: SideBySideModel) -> None:
        super().__init__()
        self._model = model
        self._needle = ""
        self._status: ComparisonStatus | None = None
        self.setSortRole(SORT_ROLE)
        self.setSourceModel(model)

    @property
    def is_active(self) -> bool:
        return bool(self._needle or self._status)

    def set_search(self, text: str) -> None:
        self.beginFilterChange()
        self._needle = text.strip().casefold()
        self.endFilterChange()

    def set_status(self, status: ComparisonStatus | None) -> None:
        """None shows every status."""
        self.beginFilterChange()
        self._status = status
        self.endFilterChange()

    def filterAcceptsRow(self, row: int, parent: QModelIndex) -> bool:
        item = self._model.rows[row]
        if self._status and item.status is not self._status:
            return False
        if not self._needle or self._needle in item.domain:
            return True
        # Not the address of a resolver: it would match every row.
        return any(
            self._needle in text.casefold()
            for r in item.results
            if r
            for text in (r.original, *r.ips, *r.cname_chain, r.dns_status.label)
        )

    def row_at(self, row: int) -> SideBySide:
        return self._model.rows[self.mapToSource(self.index(row, 0)).row()]

    def visible_rows(self) -> list[SideBySide]:
        return [self.row_at(row) for row in range(self.rowCount())]
