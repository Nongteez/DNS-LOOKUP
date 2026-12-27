"""Direct Access inspections of one or all profiles. Opening one never changes it."""

from __future__ import annotations

from datetime import datetime, timedelta

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QHBoxLayout, QStackedLayout, QVBoxLayout, QWidget

from dns_inspector.app import AppContext
from dns_inspector.core.clock import local_text, plural
from dns_inspector.core.direct_assessment import AppRow
from dns_inspector.core.direct_filter import response_text
from dns_inspector.core.errors import AppError
from dns_inspector.models.direct_access import DirectInspection, InspectionKind
from dns_inspector.models.inspection import SessionStatus
from dns_inspector.services.direct_service import ChangedApp, Loaded
from dns_inspector.ui.components.basic import Button, EmptyState, label
from dns_inspector.ui.components.facts import Fact, add_facts, fact_grid
from dns_inspector.ui.components.table import DataTable
from dns_inspector.ui.dialogs.base import Dialog, confirm, show_error
from dns_inspector.ui.direct.parts import (
    choice,
    inspection_text,
    lasted,
    list_table,
)
from dns_inspector.ui.status_style import ASSESSMENT_STYLE, SESSION_STYLE
from dns_inspector.ui.table_models.list_model import ListColumn, ListFilter, ListModel
from dns_inspector.ui.themes.tokens import Space
from dns_inspector.workers.task import run_in_background


def _started(inspection: DirectInspection) -> str:
    return local_text(inspection.started_at)[:16]


_COLUMNS: list[ListColumn[DirectInspection]] = [
    ListColumn(
        "Started", 150, lambda i: local_text(i.started_at)[:16], sort=lambda i: i.started_at
    ),
    ListColumn("Profile", 180, lambda i: i.profile_name),
    ListColumn("Type", 120, lambda i: i.kind.label),
    ListColumn(
        "Status",
        120,
        lambda i: i.status.label,
        icon=lambda i: SESSION_STYLE[i.status],
        token=lambda i: SESSION_STYLE[i.status][1],
    ),
    ListColumn("Applications", 100, lambda i: f"{len(i.targets):,}", sort=lambda i: len(i.targets)),
    ListColumn("Origins", 80, lambda i: f"{i.origin_count:,}", sort=lambda i: i.origin_count),
    ListColumn("Duration", 100, lasted),
    ListColumn("Testing Network", 220, lambda i: i.settings.network or "Not recorded"),
]
_DAYS = (("Any date", None), ("Today", 0), ("Last 7 days", 6), ("Last 30 days", 29))


def _app_text(row: AppRow | None) -> str:
    return row.final.label if row else "—"


def _direct_text(row: AppRow | None) -> str:
    return row.direct_summary if row else "—"


_CHANGES: list[ListColumn[ChangedApp]] = [
    ListColumn("Application Name", 180, lambda c: c.name),
    ListColumn("Domain", 170, lambda c: c.domain),
    ListColumn("Changes", 230, lambda c: ", ".join(c.changes) or "None",
               token=lambda c: "text" if c.changes else "text_muted"),
    ListColumn("Earlier Assessment", 212, lambda c: _app_text(c.before),
               icon=lambda c: ASSESSMENT_STYLE[c.before.final] if c.before else None),
    ListColumn("Later Assessment", 212, lambda c: _app_text(c.after),
               icon=lambda c: ASSESSMENT_STYLE[c.after.final] if c.after else None),
    ListColumn("Earlier Response", 170,
               lambda c: response_text(c.before.evidence.normal) if c.before else "—"),
    ListColumn("Later Response", 170,
               lambda c: response_text(c.after.evidence.normal) if c.after else "—"),
    ListColumn("Earlier Direct Access", 180, lambda c: _direct_text(c.before)),
    ListColumn("Later Direct Access", 180, lambda c: _direct_text(c.after)),
]  # fmt: skip


class CompareDialog(Dialog):
    def __init__(
        self, parent: QWidget | None, older: Loaded, newer: Loaded, rows: list[ChangedApp]
    ) -> None:
        text = f"{inspection_text(older.inspection)}  →  {inspection_text(newer.inspection)}"
        super().__init__(parent, "Compare inspections", text, width=880)
        changed = sum(bool(r.changes) for r in rows)
        self.summary = label(f"{changed:,} of {plural(len(rows), 'application')} differ", "strong")
        self.body.addWidget(self.summary)
        self.model: ListModel[ChangedApp] = ListModel(_CHANGES)
        self.model.set_rows(sorted(rows, key=lambda r: not r.changes))
        self.table = DataTable(self.model, "Differences", multi=False)
        for index, column in enumerate(_CHANGES):
            self.table.setColumnWidth(index, column.width)
        self.table.setMinimumHeight(340)
        self.body.addWidget(self.table, 1)
        self.add_button("Close", "primary", default=True)


class DirectHistory(QWidget):
    open_requested = Signal(object)  # DirectInspection
    deleted = Signal(str)

    def __init__(self, context: AppContext) -> None:
        super().__init__()
        self._context = context
        self._profile_id = ""
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(Space.SM)
        layout.addLayout(self._toolbar())
        self.model: ListModel[DirectInspection] = ListModel(_COLUMNS)
        self.filter = ListFilter(self.model)
        self.table = list_table(self.filter, _COLUMNS, "Direct Access inspections")
        self.table.selectionModel().selectionChanged.connect(lambda *_: self._selected())
        self.table.activated_row.connect(lambda _: self.open())
        body = QWidget()
        self._stack = QStackedLayout(body)
        self._stack.addWidget(self.table)
        self.empty = EmptyState("history", "No inspection yet", "")
        self._stack.addWidget(self.empty)
        layout.addWidget(body, 1)
        self.facts = QWidget()
        self._bottom = layout
        layout.addWidget(self.facts)

    def _toolbar(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(Space.SM)
        self.profile_box = choice(
            "Profile", [("This profile", True), ("All profiles", False)], self.refresh
        )
        self.age_box = choice("Date", _DAYS, self.apply_filter)
        self.kind_box = choice(
            "Type", [("All types", None), *((k.label, k.value) for k in InspectionKind)],
            self.apply_filter,
        )  # fmt: skip
        self.status_box = choice(
            "Status", [("Any status", None), *((s.label, s.value) for s in SessionStatus)],
            self.apply_filter,
        )  # fmt: skip
        for box in (self.profile_box, self.age_box, self.kind_box, self.status_box):
            box.setMinimumContentsLength(11)
            row.addWidget(box)
        row.addStretch()
        self.open_button = Button("Open", "eye", on_click=self.open)
        self.compare_button = Button(
            "Compare", "git-compare-arrows", tooltip="Select two inspections of one profile",
            on_click=self.compare,
        )  # fmt: skip
        self.delete_button = Button(icon="trash-2", tooltip="Delete…", on_click=self.delete)
        for button in (self.open_button, self.compare_button, self.delete_button):
            row.addWidget(button)
        return row

    # -- data ---------------------------------------------------------------------------------

    def show_profile(self, profile_id: str) -> None:
        self._profile_id = profile_id
        self.refresh()

    def refresh(self) -> None:
        kept = {i.id for i in self.selected()}
        only = self._profile_id if self.profile_box.currentData() else ""
        self.model.set_rows(self._context.direct.inspections(only))
        self.table.setColumnHidden(1, bool(only))
        self.apply_filter()
        flag = self.table.selectionModel().SelectionFlag
        for number, inspection in enumerate(self.filter.visible_rows()):
            if inspection.id in kept:
                index = self.filter.index(number, 0)
                self.table.selectionModel().select(index, flag.Select | flag.Rows)

    def apply_filter(self) -> None:
        days = self.age_box.currentData()
        kind, status = self.kind_box.currentData(), self.status_box.currentData()
        oldest = ""
        if days is not None:
            today = datetime.now().astimezone().replace(hour=0, minute=0, second=0, microsecond=0)
            oldest = local_text((today - timedelta(days=days)).isoformat())

        def accepts(i: DirectInspection) -> bool:
            return (
                (not kind or i.kind == kind)
                and (not status or i.status == status)
                and (not oldest or local_text(i.started_at) >= oldest)
            )

        self.filter.set_filter(accepts if kind or status or oldest else None)
        total = len(self.model.rows)
        self._stack.setCurrentIndex(0 if self.filter.rowCount() else 1)
        self.empty.title.setText("No inspection matches" if total else "No inspection yet")
        self.empty.text.setText(
            "Change the filters." if total else "Finished inspections appear here."
        )
        self._selected()

    def selected(self) -> list[DirectInspection]:
        return [self.filter.row_at(r) for r in self.table.selected_rows()]

    def _selected(self) -> None:
        chosen = self.selected()
        self.open_button.setEnabled(len(chosen) == 1)
        same = len({i.profile_id for i in chosen}) == 1
        ended = all(i.ended_at for i in chosen)
        self.compare_button.setEnabled(len(chosen) == 2 and same and ended)
        self.delete_button.setEnabled(bool(chosen) and ended)
        facts = QWidget()
        if len(chosen) == 1:
            grid = fact_grid()
            facts.setLayout(grid)
            add_facts(grid, 0, self._facts(chosen[0]), name_width=120)
        self._bottom.replaceWidget(self.facts, facts)
        self.facts.deleteLater()
        self.facts = facts

    def _facts(self, inspection: DirectInspection) -> list[Fact]:
        related = "None"
        if inspection.kind is InspectionKind.RETEST:
            parent = next((i for i in self.model.rows if i.id == inspection.parent_id), None)
            related = f"Retest of the {inspection_text(parent).lower()}" if parent else "Retest"
        else:
            count = sum(i.parent_id == inspection.id for i in self.model.rows)
            related = plural(count, "retest") if count else "No retests"
        exports = self._context.direct.exports(inspection.id)
        names = [f"{e.file} ({local_text(e.created_at)[:16]})" for e in exports[:3]]
        if len(exports) > 3:  # newest first
            names.append(f"and {plural(len(exports) - 3, 'earlier file')}")
        proxy = f", proxy {inspection.proxy} not used" if inspection.proxy else ""
        return [
            Fact("Steps", f"{inspection.done:,} of {inspection.planned:,} done"),
            Fact("Related", related),
            Fact("Tested with", f"{inspection.engine} on {inspection.system}{proxy}"),
            Fact("Exported files", "\n".join(names) or "None"),
        ]

    # -- actions --------------------------------------------------------------------------------

    def open(self) -> None:
        if len(chosen := self.selected()) == 1:
            self.open_requested.emit(chosen[0])

    def compare(self) -> None:
        chosen = self.selected()
        if len(chosen) != 2:
            return
        first, second = (i.id for i in chosen)
        run_in_background(
            self,
            lambda: self._context.direct.compare(first, second),
            lambda found: CompareDialog(self, *found).exec(),
            lambda message: show_error(self, message, "The inspections cannot be compared"),
        )

    def delete(self) -> None:
        chosen = self.selected()
        if not chosen:
            return
        ids = {i.id for i in chosen}
        text = f"{plural(len(chosen), 'inspection')} with evidence, logs and assessments will be "
        text += "deleted permanently."
        # A retest without its original would have no meaning.
        retests = sum(i.parent_id in ids and i.id not in ids for i in self.model.rows)
        if retests:
            text += f" {plural(retests, 'retest')} of the original will be deleted too."
        text += " Exported files are kept."
        if not confirm(self, "Delete inspections?", text, "Delete", danger=True):
            return
        try:
            for inspection in chosen:
                self._context.direct.delete_inspection(inspection.id)
                self.deleted.emit(inspection.id)
        except AppError as exc:
            show_error(self, str(exc))
        self.refresh()
