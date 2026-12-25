"""One row per domain and one column per resolver."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QSortFilterProxyModel, Qt

from waf_dns_inspector.models.lookup_result import LookupResult
from waf_dns_inspector.models.resolver import DnsTarget
from waf_dns_inspector.services.resolver_comparison import Difference, DomainComparison
from waf_dns_inspector.ui.status_style import WAF_STYLE
from waf_dns_inspector.ui.text import tooltip
from waf_dns_inspector.ui.themes.theme import theme

DOMAIN, DIFFERENCES, FIRST_TARGET = range(3)
_EMPTY = QModelIndex()


def _answer(result: LookupResult | None) -> str:
    if result is None:
        return ""
    if result.ips:
        return ", ".join(m.ip for m in result.ips)
    return result.dns_status.label if result.waf_status.is_final else result.waf_status.label


def _answer_tooltip(result: LookupResult | None) -> str:
    if result is None:
        return ""
    lines = [f"{result.waf_status.label}  ·  {result.dns_status.label}"]
    lines += [f"{m.ip}  →  {m.subnet or 'no match'}" for m in result.ips]
    if result.cname_text:
        lines.append(f"CNAME: {result.cname_text}")
    return tooltip("\n".join(lines))


class ComparisonModel(QAbstractTableModel):
    def __init__(self) -> None:
        super().__init__()
        self.targets: list[DnsTarget] = []
        self.rows: list[DomainComparison] = []
        theme().changed.connect(self._repaint)

    def set_rows(self, rows: Sequence[DomainComparison], targets: Sequence[DnsTarget]) -> None:
        """Replace the rows. The selection survives when only the results changed."""
        same = len(rows) == len(self.rows) and list(targets) == self.targets
        if same and all(a.domain == b.domain for a, b in zip(rows, self.rows, strict=True)):
            self.rows = list(rows)
            self._repaint()
            return
        self.beginResetModel()
        self.targets, self.rows = list(targets), list(rows)
        self.endResetModel()

    def _repaint(self) -> None:
        if self.rows:
            last = self.index(len(self.rows) - 1, self.columnCount() - 1)
            self.dataChanged.emit(self.index(0, 0), last)

    def rowCount(self, parent: QModelIndex = _EMPTY) -> int:
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent: QModelIndex = _EMPTY) -> int:
        return 0 if parent.isValid() else FIRST_TARGET + len(self.targets)

    def headerData(self, section: int, orientation: Qt.Orientation, role: int = 0) -> Any:
        if orientation is not Qt.Orientation.Horizontal:
            return None
        if role == Qt.ItemDataRole.DisplayRole:
            if section < FIRST_TARGET:
                return ("Domain", "Differences")[section]
            return self.targets[section - FIRST_TARGET].label
        if role == Qt.ItemDataRole.ToolTipRole and section >= FIRST_TARGET:
            return tooltip(f"Asked: {self.targets[section - FIRST_TARGET].label}")
        return None

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole) -> Any:
        if not index.isValid():
            return None
        row, column = self.rows[index.row()], index.column()
        result = row.results[column - FIRST_TARGET] if column >= FIRST_TARGET else None
        if role == Qt.ItemDataRole.DisplayRole:
            return (row.domain, row.text)[column] if column < FIRST_TARGET else _answer(result)
        if role == Qt.ItemDataRole.ToolTipRole:
            if column < FIRST_TARGET:
                return tooltip((row.domain, row.text)[column])
            return _answer_tooltip(result)
        if role == Qt.ItemDataRole.DecorationRole:
            if column == DIFFERENCES and row.differences:
                return theme().icon("git-compare-arrows", "warning")
            if result:
                return theme().icon(*WAF_STYLE[result.waf_status])
        if role == Qt.ItemDataRole.ForegroundRole and column == DIFFERENCES:
            return theme().color("warning" if row.differences else "text_muted")
        if role == Qt.ItemDataRole.AccessibleTextRole and result:
            return f"{result.waf_status.label}, {_answer(result)}"
        return None


class ComparisonFilter(QSortFilterProxyModel):
    def __init__(self, model: ComparisonModel) -> None:
        super().__init__()
        self._model = model
        self._needle = ""
        self._only_different = False
        self._difference: Difference | None = None
        self.setSortCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self.setSourceModel(model)

    @property
    def is_active(self) -> bool:
        return bool(self._needle or self._only_different)

    def set_search(self, text: str) -> None:
        self.beginFilterChange()
        self._needle = text.strip().casefold()
        self.endFilterChange()

    def set_difference(self, only_different: bool, kind: Difference | None = None) -> None:
        self.beginFilterChange()
        self._only_different, self._difference = only_different, kind
        self.endFilterChange()

    def filterAcceptsRow(self, row: int, parent: QModelIndex) -> bool:
        item = self._model.rows[row]
        if self._only_different and not item.differences:
            return False
        if self._difference and self._difference not in item.differences:
            return False
        if not self._needle or self._needle in item.domain:
            return True
        return any(
            self._needle in text.casefold() for r in item.results if r for text in r.search_text
        )

    def row_at(self, row: int) -> DomainComparison:
        return self._model.rows[self.mapToSource(self.index(row, 0)).row()]

    def visible_results(self) -> list[LookupResult]:
        return [r for row in range(self.rowCount()) for r in self.row_at(row).results if r]
