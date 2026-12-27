"""Model and filter for the DNS results table."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QSortFilterProxyModel, Qt

from dns_inspector.core.clock import local_text
from dns_inspector.models.hosts import HostsSnapshot
from dns_inspector.models.lookup_result import LookupResult, LookupState
from dns_inspector.models.resolver import DnsTarget
from dns_inspector.ui.status_style import LOOKUP_STYLE, OVERRIDE_STYLE
from dns_inspector.ui.table_models.list_model import SORT_ROLE
from dns_inspector.ui.text import tooltip
from dns_inspector.ui.themes.theme import theme

_EMPTY = QModelIndex()
OVERRIDE = "Hosts Override"


@dataclass(frozen=True, slots=True)
class Column:
    key: str
    title: str
    width: int
    text: Callable[[LookupResult], str]
    sort: Callable[[LookupResult], Any] | None = None


COLUMNS = (
    Column("no", "No.", 56, lambda r: str(r.position + 1), lambda r: r.position),
    Column("domain", "Domain", 230, lambda r: r.domain),
    Column("resolver", "Requested DNS Resolver", 176, lambda r: r.target.label),
    Column("dns", "DNS Status", 144, lambda r: r.dns_status.label),
    # Filled by the model: it describes this computer now, not the stored lookup.
    Column("hosts", "Hosts File", 130, lambda _: ""),
    Column("ipv4", "Resolved IPv4", 170, lambda r: ", ".join(r.ipv4)),
    Column("ipv6", "Resolved IPv6", 170, lambda r: ", ".join(r.ipv6)),
    Column("cname", "CNAME", 180, lambda r: r.cname_text),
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
# Domain and actions cannot be hidden.
OPTIONAL_COLUMNS = [c for c in COLUMNS if c.key not in ("domain", "actions")]


class ResultsModel(QAbstractTableModel):
    def __init__(self) -> None:
        super().__init__()
        self._rows: list[LookupResult] = []
        self._hosts: HostsSnapshot | None = None
        self._keys: dict[int, list[Any]] = {}  # per column that was sorted, in the order of rows
        theme().changed.connect(self._repaint)

    @property
    def results(self) -> list[LookupResult]:
        return self._rows

    def set_results(self, results: Sequence[LookupResult]) -> None:
        self.beginResetModel()
        self._rows = list(results)
        self._keys.clear()
        self.endResetModel()

    def update_result(self, result: LookupResult) -> None:
        """Rows are stored by position, so an update is a direct replacement."""
        if 0 <= result.position < len(self._rows):
            self._rows[result.position] = result
            for column, keys in self._keys.items():
                keys[result.position] = self._sort_key(result, column)
            self.dataChanged.emit(
                self.index(result.position, 0), self.index(result.position, len(COLUMNS) - 1)
            )

    def set_hosts(self, hosts: HostsSnapshot) -> None:
        self._hosts = hosts
        self._keys.pop(COLUMN_INDEX["hosts"], None)
        self._repaint()

    def _sort_key(self, result: LookupResult, column: int) -> Any:
        shown = COLUMNS[column]
        if shown.key == "hosts":
            return self._hosts_data(result, SORT_ROLE)
        return shown.sort(result) if shown.sort else shown.text(result).casefold()

    def sort_keys(self, column: int) -> list[Any]:
        """Prepared once per column: a long list needs more than 50,000 comparisons."""
        if column not in self._keys:
            self._keys[column] = [self._sort_key(result, column) for result in self._rows]
        return self._keys[column]

    def _hosts_data(self, result: LookupResult, role: int) -> Any:
        found = self._hosts.mappings_of(result.domain) if self._hosts else ()
        if role == SORT_ROLE:
            return 0 if found else 1  # overrides first
        if not found:
            return "" if role == Qt.ItemDataRole.DisplayRole else None
        if role == Qt.ItemDataRole.DisplayRole:
            return OVERRIDE
        if role == Qt.ItemDataRole.DecorationRole:
            return theme().icon(*OVERRIDE_STYLE)
        if role == Qt.ItemDataRole.ForegroundRole:
            return theme().color(OVERRIDE_STYLE[1])
        if role == Qt.ItemDataRole.ToolTipRole:
            lines = "\n".join(f"{m.address} (line {m.line})" for m in found)
            return tooltip(
                f"The Hosts file of this computer maps this name now:\n{lines}\n"
                "The DNS results come from nslookup, which does not read that file."
            )
        return None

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
        if column.key == "hosts":
            return self._hosts_data(result, role)
        if role == Qt.ItemDataRole.DisplayRole:
            return column.text(result)
        if role == SORT_ROLE:
            return self._sort_key(result, index.column())
        if role == Qt.ItemDataRole.DecorationRole:
            if column.key == "dns":
                return theme().icon(*LOOKUP_STYLE[result.state])
            if column.key == "actions":
                return theme().icon("ellipsis", "text_muted")
        if role == Qt.ItemDataRole.ForegroundRole:
            if column.key == "dns":
                return theme().color(LOOKUP_STYLE[result.state][1])
            if column.key not in ("domain", "ipv4", "ipv6"):
                return theme().color("text_secondary")
        if role == Qt.ItemDataRole.ToolTipRole:
            if column.key == "actions":
                return "Actions"
            if column.key == "dns":
                return tooltip(result.message or column.text(result))
            return tooltip(column.text(result).replace(", ", "\n"))
        if role == Qt.ItemDataRole.AccessibleTextRole and column.key == "actions":
            return f"Actions for {result.domain}"
        return None


class ResultsFilter(QSortFilterProxyModel):
    def __init__(self, model: ResultsModel) -> None:
        super().__init__()
        self._statuses: frozenset[LookupState] = frozenset()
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

    def set_statuses(self, statuses: Sequence[LookupState]) -> None:
        """An empty selection shows every status."""
        self.beginFilterChange()
        self._statuses = frozenset(statuses)
        self.endFilterChange()

    def filterAcceptsRow(self, row: int, parent: QModelIndex) -> bool:
        result = self._model.results[row]
        if self._statuses and result.state not in self._statuses:
            return False
        if self.target and result.target != self.target:
            return False
        if not self._needle:
            return True
        return any(self._needle in text.casefold() for text in result.search_text)

    def sort(self, column: int, order: Qt.SortOrder = Qt.SortOrder.AscendingOrder) -> None:
        # The rows are stored in this order already, so nothing has to be compared.
        stored = column == COLUMN_INDEX["no"] and order == Qt.SortOrder.AscendingOrder
        super().sort(-1 if stored else column, order)

    def lessThan(self, left: QModelIndex, right: QModelIndex) -> bool:
        keys = self._model.sort_keys(left.column())
        return keys[left.row()] < keys[right.row()]

    def result_at(self, row: int) -> LookupResult:
        return self._model.results[self.mapToSource(self.index(row, 0)).row()]

    def visible_rows(self) -> list[LookupResult]:
        return [self.result_at(row) for row in range(self.rowCount())]
