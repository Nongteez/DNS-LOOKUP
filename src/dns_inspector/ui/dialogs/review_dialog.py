"""Lines of the domain list that are invalid, repeated or changed before the lookup."""

from __future__ import annotations

from collections.abc import Sequence

from PySide6.QtWidgets import QWidget

from dns_inspector.models.inspection import DomainEntry
from dns_inspector.ui.components.table import DataTable
from dns_inspector.ui.dialogs.base import Dialog
from dns_inspector.ui.table_models.list_model import ListColumn, ListModel


def _status(entry: DomainEntry) -> str:
    if entry.domain is None:
        return entry.error
    if entry.is_duplicate:
        return f"Duplicate{', normalized' if entry.is_normalized else ''}"
    return "Normalized"


def _style(entry: DomainEntry) -> tuple[str, str]:
    if entry.domain is None:
        return "circle-alert", "danger"
    return ("copy", "warning") if entry.is_duplicate else ("link", "info")


_COLUMNS: list[ListColumn[DomainEntry]] = [
    ListColumn("Line", 50, lambda e: f"{e.line:,}"),
    ListColumn("Original input", 246, lambda e: e.original.strip()),
    ListColumn("Normalized domain", 180, lambda e: e.domain or "—"),
    ListColumn("Status", 370, _status, icon=_style, token=lambda e: _style(e)[1]),
]


class ReviewDialog(Dialog):
    def __init__(
        self, parent: QWidget | None, entries: Sequence[DomainEntry], *, remove_duplicates: bool
    ) -> None:
        repeats = "are looked up once" if remove_duplicates else "are looked up every time"
        super().__init__(
            parent,
            "Review domain list",
            "The list keeps your text. The normalized domain is looked up. Invalid lines are "
            f"skipped; duplicates {repeats}.",
            width=920,
        )
        self.model = ListModel(_COLUMNS)
        self.model.set_rows([e for e in entries if not e.is_usable or e.is_normalized])
        self.table = DataTable(self.model, "Lines to review")
        for index, column in enumerate(_COLUMNS):
            self.table.setColumnWidth(index, column.width)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setMinimumHeight(300)
        self.body.addWidget(self.table, 1)
        self.add_button("Close", "primary", default=True)
