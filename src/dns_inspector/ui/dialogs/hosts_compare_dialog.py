"""Compare two versions of the Hosts file, and confirm a restore with that comparison."""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence

from PySide6.QtWidgets import QCheckBox, QHBoxLayout, QStackedLayout, QVBoxLayout, QWidget

from dns_inspector.core.clock import local_text
from dns_inspector.core.hosts_compare import Change, DiffLine
from dns_inspector.models.hosts_backup import HostsBackup, Integrity
from dns_inspector.ui.components.basic import Banner, EmptyState, label
from dns_inspector.ui.components.facts import Fact, add_facts, fact_grid
from dns_inspector.ui.components.table import DataTable
from dns_inspector.ui.dialogs.base import Dialog
from dns_inspector.ui.status_style import CHANGE_STYLE
from dns_inspector.ui.table_models.list_model import ListColumn, ListFilter, ListModel
from dns_inspector.ui.themes.tokens import Space

_TINT = {
    Change.ADDED: "success_soft",
    Change.REMOVED: "danger_soft",
    Change.MODIFIED: "warning_soft",
    Change.ENABLED: "success_soft",
    Change.DISABLED: "neutral_soft",
}


def _tint(line: DiffLine) -> str | None:
    return _TINT.get(line.change)


def _columns(old: str, new: str) -> list[ListColumn[DiffLine]]:
    return [
        ListColumn(
            "Change",
            112,
            lambda d: d.change.label,
            icon=lambda d: CHANGE_STYLE[d.change],
            token=lambda d: CHANGE_STYLE[d.change][1],
            tint=_tint,
        ),
        ListColumn("Line", 52, lambda d: str(d.old_number or ""), tint=_tint),
        ListColumn(old, 260, lambda d: d.old_text.replace("\t", "  "), tint=_tint),
        ListColumn("Line", 52, lambda d: str(d.new_number or ""), tint=_tint),
        ListColumn(new, 260, lambda d: d.new_text.replace("\t", "  "), tint=_tint),
        ListColumn("What changed", 240, lambda d: d.details, tint=_tint),
    ]


class DiffView(QWidget):
    """Both versions side by side in one read-only table. The headings name the versions."""

    def __init__(self, lines: Sequence[DiffLine], old: str, new: str) -> None:
        super().__init__()
        self.lines = list(lines)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(Space.SM)
        counts = Counter(line.change for line in self.lines)
        parts = [f"{counts[c]:,} {c.value}" for c in Change if c is not Change.SAME and counts[c]]
        row = QHBoxLayout()
        self.summary = label(" · ".join(parts) or "No differences", "strong")
        row.addWidget(self.summary)
        row.addStretch()
        self.show_all = QCheckBox("Show unchanged lines")
        self.show_all.toggled.connect(self._filter)
        row.addWidget(self.show_all)
        layout.addLayout(row)
        columns = _columns(old, new)
        self.model: ListModel[DiffLine] = ListModel(columns)
        self.model.set_rows(self.lines)
        self.filter = ListFilter(self.model)
        self.table = DataTable(self.filter, f"Differences between {old} and {new}")
        for index, column in enumerate(columns):
            self.table.setColumnWidth(index, column.width)
        self.table.horizontalHeader().setStretchLastSection(True)
        holder = QWidget()
        self._stack = QStackedLayout(holder)
        self._stack.addWidget(self.table)
        self._stack.addWidget(
            EmptyState("circle-check", "No differences", "Both versions have the same lines.")
        )
        layout.addWidget(holder, 1)
        self._filter()

    def _filter(self) -> None:
        everything = self.show_all.isChecked()
        self.filter.set_filter(None if everything else lambda d: d.change is not Change.SAME)
        self._stack.setCurrentIndex(0 if self.filter.rowCount() else 1)


class HostsCompareDialog(Dialog):
    def __init__(
        self,
        parent: QWidget | None,
        title: str,
        text: str,
        lines: Sequence[DiffLine],
        old: str,
        new: str,
    ) -> None:
        super().__init__(parent, title, text, width=900)
        self.resize(1040, 560)
        self.diff = DiffView(lines, old, new)
        self.body.addWidget(self.diff, 1)
        self.add_button("Close", "primary", default=True)


class RestoreDialog(Dialog):
    """Everything the user needs to know before the Hosts file is replaced."""

    def __init__(
        self,
        parent: QWidget | None,
        backup: HostsBackup,
        lines: Sequence[DiffLine],
        *,
        has_changes: bool,
        needs_rights: bool,
    ) -> None:
        super().__init__(
            parent,
            "Restore this backup?",
            "The Hosts file of this computer is replaced with the exact content of the backup. "
            "The current file is backed up first."
            + (" The system asks for administrator rights." if needs_rights else ""),
            width=900,
        )
        self.resize(1040, 600)
        row = QHBoxLayout()
        row.setSpacing(Space.XL)
        for facts in (
            [Fact("Backup", backup.name), Fact("Created", local_text(backup.created, "Unknown"))],
            [Fact("Type", backup.kind.label), Fact("Integrity", integrity_text(backup))],
        ):
            grid = fact_grid()
            add_facts(grid, 0, facts, name_width=72)
            row.addLayout(grid, 1)
        self.body.addLayout(row)
        self.unsaved = Banner(
            "warning",
            "You have unsaved changes on the Hosts File page. They are discarded when the backup "
            "is restored. If restoring fails or is cancelled, they stay.",
        )
        self.unsaved.setVisible(has_changes)
        self.body.addWidget(self.unsaved)
        self.diff = DiffView(lines, "Current Hosts file", "After restoring")
        self.body.addWidget(self.diff, 1)
        self.add_button("Cancel", default=True)
        self.restore_button = self.add_button("Restore Backup", "danger", self.accept)


def integrity_text(backup: HostsBackup) -> str:
    return {
        Integrity.VERIFIED: "Verified: the checksum matches",
        Integrity.CHANGED: "Changed after it was made",
        Integrity.UNRECORDED: "No checksum was recorded for this older backup",
        Integrity.UNREADABLE: "The file cannot be read",
    }[backup.integrity]
