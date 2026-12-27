"""The entries of a Hosts file as a spreadsheet: cells to select, type into, copy and paste.

The table changes nothing itself. It reports what the user did, and the page applies it to the
working document and shows the new rows.
"""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import (
    QModelIndex,
    Qt,
    Signal,
)
from PySide6.QtGui import (
    QGuiApplication,
)

from dns_inspector.core.cell_text import read_cells
from dns_inspector.core.hosts_parser import address_problem, hostnames_problem
from dns_inspector.models.hosts import EntryStatus, HostsEntry
from dns_inspector.ui.components.sheet import CellSheet, SheetModel
from dns_inspector.ui.status_style import HOSTS_STYLE
from dns_inspector.ui.table_models.list_model import (
    TINT_ROLE,
    ListColumn,
)
from dns_inspector.ui.text import tooltip

LINE, ON, STATUS, ADDRESS, TYPE, HOSTNAMES, ISSUES, COMMENT = range(8)
FIELDS = {ADDRESS: "address", HOSTNAMES: "hostnames", COMMENT: "comment"}
_EDITABLE = tuple(FIELDS)
_BROKEN = (EntryStatus.INVALID, EntryStatus.INCOMPLETE)


def _issue_text(entry: HostsEntry) -> str:
    if entry.problem:
        return entry.problem
    return "; ".join(f"{issue.label}: {name}" for name, issue in entry.issues)


HOSTS_COLUMNS: list[ListColumn[HostsEntry]] = [
    ListColumn("Line", 60, lambda e: str(e.line), sort=lambda e: e.line),
    ListColumn("On", 44, lambda _: "", sort=lambda e: e.enabled),
    ListColumn(
        "Status",
        122,
        lambda e: e.status.label,
        icon=lambda e: HOSTS_STYLE[e.status],
        token=lambda e: HOSTS_STYLE[e.status][1],
    ),
    ListColumn("IP Address", 160, lambda e: e.address),
    ListColumn("Type", 56, lambda e: e.family, token=lambda _: "text_secondary"),
    ListColumn("Hostnames", 250, lambda e: " ".join(e.hostnames)),
    ListColumn(
        "Duplicates and Conflicts",
        200,
        _issue_text,
        icon=lambda e: ("triangle-alert", "warning") if e.issues else None,
        token=lambda e: "warning" if e.issues else "text_secondary",
    ),
    ListColumn("Comment", 150, lambda e: e.comment, token=lambda _: "text_secondary"),
]
# Backups are only shown, so they need no check boxes.
READ_ONLY_COLUMNS = [column for column in HOSTS_COLUMNS if column.title != "On"]


def cell_problem(entry: HostsEntry, column: int) -> str:
    """Address and hostnames are judged apart, so both can be marked in one row."""
    if entry.status in _BROKEN:
        if column == ADDRESS:
            return address_problem(entry.address)
        if column == HOSTNAMES:
            return hostnames_problem(entry.hostnames)
    return ""


class HostsSheetModel(SheetModel[HostsEntry]):
    cell_edited = Signal(int, str, str)  # line, field, value
    toggled = Signal(int, bool)  # line, enabled

    def __init__(self) -> None:
        super().__init__(HOSTS_COLUMNS)
        self.can_edit = False

    @staticmethod
    def can_toggle(entry: HostsEntry) -> bool:
        """An unreadable line of the file would turn into an ordinary comment and disappear."""
        return entry.is_draft or entry.status not in _BROKEN

    def flags(self, index: QModelIndex) -> Qt.ItemFlag:
        flags = super().flags(index)
        if self.can_edit and index.isValid():
            if index.column() in FIELDS:
                flags |= Qt.ItemFlag.ItemIsEditable
            elif index.column() == ON and self.can_toggle(self.rows[index.row()]):
                flags |= Qt.ItemFlag.ItemIsUserCheckable
        return flags

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole) -> Any:
        if not index.isValid():
            return None
        entry, column = self.rows[index.row()], index.column()
        if role == Qt.ItemDataRole.EditRole and column in FIELDS:
            return self.columns[column].text(entry)
        if column == ON:
            if role == Qt.ItemDataRole.CheckStateRole and self.can_toggle(entry):
                return Qt.CheckState.Checked if entry.enabled else Qt.CheckState.Unchecked
            if role == Qt.ItemDataRole.AccessibleTextRole:
                return "Enabled" if entry.enabled else "Disabled"
            if role == Qt.ItemDataRole.ToolTipRole:
                return tooltip("A disabled entry stays in the file as a comment")
        if role in (TINT_ROLE, Qt.ItemDataRole.ToolTipRole):
            problem = cell_problem(entry, column)
            if role == TINT_ROLE:
                return "danger_soft" if problem else None
            if problem:
                return tooltip(problem)
        return super().data(index, role)

    def setData(self, index: QModelIndex, value: Any, role: int = Qt.ItemDataRole.EditRole) -> bool:
        if not index.isValid():
            return False
        entry = self.rows[index.row()]
        if role == Qt.ItemDataRole.CheckStateRole:
            self.toggled.emit(entry.line, Qt.CheckState(value) == Qt.CheckState.Checked)
            return True
        if role == Qt.ItemDataRole.EditRole and index.column() in FIELDS:
            if str(value) != self.columns[index.column()].text(entry):
                self.cell_edited.emit(entry.line, FIELDS[index.column()], str(value))
            return True
        return False


class HostsSheet(CellSheet):
    EDITABLE = _EDITABLE
    ROW_COLUMN = LINE


def clipboard_cells(start_column: int) -> list[list[str]]:
    return read_cells(QGuiApplication.clipboard().text(), mappings=start_column == ADDRESS)


def fields_from(column: int) -> list[tuple[int, str]]:
    """Editable columns from this one to the right; the calculated ones are skipped."""
    return [(c, FIELDS[c]) for c in _EDITABLE if c >= column]
