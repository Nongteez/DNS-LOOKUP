"""Model and filter for the DNS results table."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QSortFilterProxyModel, Qt

from waf_dns_inspector.core.clock import local_text
from waf_dns_inspector.models.lookup_result import LookupResult, WafStatus
from waf_dns_inspector.models.resolver import DnsTarget
from waf_dns_inspector.ui.status_style import WAF_STYLE
from waf_dns_inspector.ui.text import tooltip
from waf_dns_inspector.ui.themes.theme import theme

SORT_ROLE = Qt.ItemDataRole.UserRole + 1
_EMPTY = QModelIndex()


@dataclass(frozen=True, slots=True)
class Column:
    key: str
    title: str
    width: int
    text: Callable[[LookupResult], str]
    sort: Callable[[LookupResult], Any] | None = None


COLUMNS = (
    Column("no", "No.", 56, lambda r: str(r.position + 1), lambda r: r.position),
    Column("domain", "Domain", 250, lambda r: r.domain),
    Column("resolver", "DNS Provider", 130, lambda r: r.resolver),
    Column("requested", "Requested Server", 130, lambda r: r.requested_text),
    Column("waf", "Internal WAF Status", 150, lambda r: r.waf_status.label),
    Column("ip", "Resolved IP", 210, lambda r: ", ".join(m.ip for m in r.ips)),
    Column("subnet", "Matched Subnet", 140, lambda r: ", ".join(r.matched_subnets)),
    Column("cname", "CNAME", 180, lambda r: r.cname_text),
    Column("dns", "DNS Status", 134, lambda r: r.dns_status.label),
    Column(
        "duration",
        "Duration",
        84,
        lambda r: f"{r.duration_ms} ms" if r.timestamp else "",
        lambda r: r.duration_ms,
    ),
    Column("time", "Timestamp", 150, lambda r: local_text(r.timestamp, ""), lambda r: r.timestamp),
    Column("actions", "", 44, lambda _: ""),
)
COLUMN_INDEX = {c.key: i for i, c in enumerate(COLUMNS)}
# These say the same in every row unless several resolvers are compared.
COMPARE_COLUMNS = ("resolver", "requested")
# Empty when the inspection has no WAF subnets.
SUBNET_COLUMNS = ("subnet",)
# Domain and actions cannot be hidden.
OPTIONAL_COLUMNS = [c for c in COLUMNS if c.key not in ("domain", "actions")]


def _dns_failed(result: LookupResult) -> bool:
    """Without a WAF status, the DNS column has to show that there is no address."""
    return result.waf_status is not result.outcome


class ResultsModel(QAbstractTableModel):
    def __init__(self) -> None:
        super().__init__()
        self._rows: list[LookupResult] = []
        theme().changed.connect(self._repaint)

    @property
    def results(self) -> list[LookupResult]:
        return self._rows

    def set_results(self, results: Sequence[LookupResult]) -> None:
        self.beginResetModel()
        self._rows = list(results)
        self.endResetModel()

    def update_result(self, result: LookupResult) -> None:
        """Rows are stored by position, so an update is a direct replacement."""
        if 0 <= result.position < len(self._rows):
            self._rows[result.position] = result
            self.dataChanged.emit(
                self.index(result.position, 0), self.index(result.position, len(COLUMNS) - 1)
            )

    def _repaint(self) -> None:
        if self._rows:
            self.dataChanged.emit(
                self.index(0, 0), self.index(len(self._rows) - 1, len(COLUMNS) - 1)
            )

    def rowCount(self, parent: QModelIndex = _EMPTY) -> int:
        return 0 if parent.isValid() else len(self._rows)

    def columnCount(self, parent: QModelIndex = _EMPTY) -> int:
        return 0 if parent.isValid() else len(COLUMNS)

    def headerData(self, section: int, orientation: Qt.Orientation, role: int = 0) -> Any:
        if orientation is Qt.Orientation.Horizontal and role == Qt.ItemDataRole.DisplayRole:
            return COLUMNS[section].title
        return None

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole) -> Any:
        if not index.isValid():
            return None
        result, column = self._rows[index.row()], COLUMNS[index.column()]
        if role == Qt.ItemDataRole.DisplayRole:
            return column.text(result)
        if role == SORT_ROLE:
            return column.sort(result) if column.sort else column.text(result).casefold()
        if role == Qt.ItemDataRole.DecorationRole:
            if column.key == "waf":
                return theme().icon(*WAF_STYLE[result.waf_status])
            if column.key == "dns" and _dns_failed(result):
                return theme().icon(*WAF_STYLE[result.outcome])
            if column.key == "actions":
                return theme().icon("ellipsis", "text_muted")
        if role == Qt.ItemDataRole.ForegroundRole:
            if column.key == "waf":
                return theme().color(WAF_STYLE[result.waf_status][1])
            if column.key == "dns" and _dns_failed(result):
                return theme().color(WAF_STYLE[result.outcome][1])
            if column.key not in ("domain", "ip"):
                return theme().color("text_secondary")
        if role == Qt.ItemDataRole.ToolTipRole:
            if column.key == "actions":
                return "Actions"
            if column.key == "ip":
                return "\n".join(f"{m.ip}  →  {result.subnet_text(m)}" for m in result.ips)
            if column.key in ("waf", "dns"):
                return tooltip(result.message or column.text(result))
            return tooltip(column.text(result))
        if role == Qt.ItemDataRole.AccessibleTextRole and column.key == "actions":
            return f"Actions for {result.domain}"
        return None


class ResultsFilter(QSortFilterProxyModel):
    def __init__(self, model: ResultsModel) -> None:
        super().__init__()
        self._statuses: frozenset[WafStatus] = frozenset()
        self._needle = ""
        self.target: DnsTarget | None = None
        self._model = model
        self.setSortRole(SORT_ROLE)
        self.setSourceModel(model)

    @property
    def is_active(self) -> bool:
        return bool(self._statuses or self._needle or self.target)

    def set_search(self, text: str) -> None:
        self.beginFilterChange()
        self._needle = text.strip().casefold()
        self.endFilterChange()

    def set_target(self, target: DnsTarget | None) -> None:
        """Show one resolver only; None shows all."""
        self.beginFilterChange()
        self.target = target
        self.endFilterChange()

    def set_statuses(self, statuses: Sequence[WafStatus]) -> None:
        """An empty selection shows every status."""
        self.beginFilterChange()
        self._statuses = frozenset(statuses)
        self.endFilterChange()

    def filterAcceptsRow(self, row: int, parent: QModelIndex) -> bool:
        result = self._model.results[row]
        if self._statuses and result.outcome not in self._statuses:
            return False
        if self.target and (result.resolver, result.requested_server) != (
            self.target.name,
            self.target.server,
        ):
            return False
        if not self._needle:
            return True
        return any(self._needle in text.casefold() for text in result.search_text)

    def result_at(self, row: int) -> LookupResult:
        return self._model.results[self.mapToSource(self.index(row, 0)).row()]

    def visible_results(self) -> list[LookupResult]:
        return [self.result_at(row) for row in range(self.rowCount())]
