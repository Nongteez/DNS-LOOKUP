"""Stored inspections, for one profile or for all of them."""

from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QMenu, QStackedLayout, QVBoxLayout, QWidget

from waf_dns_inspector.app import AppContext
from waf_dns_inspector.core.clock import duration_text, local_text
from waf_dns_inspector.core.errors import AppError
from waf_dns_inspector.models.inspection import InspectionSession, SessionStatus
from waf_dns_inspector.services.export_service import ExportFormat
from waf_dns_inspector.ui.actions import Notify, add_format_actions, export_results
from waf_dns_inspector.ui.commands import CLICK_TO_ADD
from waf_dns_inspector.ui.components.basic import Button, EmptyState, label
from waf_dns_inspector.ui.components.table import DataTable
from waf_dns_inspector.ui.dialogs.base import confirm, show_error
from waf_dns_inspector.ui.dialogs.compare_dialog import CompareDialog
from waf_dns_inspector.ui.status_style import SESSION_STYLE
from waf_dns_inspector.ui.table_models.list_model import ListColumn, ListModel
from waf_dns_inspector.ui.themes.tokens import Space


def _duration(session: InspectionSession) -> str:
    if not session.ended_at:
        return "—"
    start, end = map(datetime.fromisoformat, (session.started_at, session.ended_at))
    return duration_text((end - start).total_seconds())


def _resolvers(session: InspectionSession) -> str:
    targets = session.dns.targets
    return f"Compare ({len(targets)})" if session.dns.is_compare else targets[0].label


def _domains(session: InspectionSession) -> str:
    """With several resolvers the result counts are lookups, so show the factor."""
    count = f"{session.domain_count:,}"
    if not session.dns.is_compare:
        return count
    return f"{count} × {len(session.dns.targets)}"  # noqa: RUF001


def _applies(session: InspectionSession, name: str) -> bool:
    """A count of matches means nothing without subnets, and the other way round."""
    if name == "not_evaluated":
        return not session.has_subnets
    return session.has_subnets or name not in ("matched", "not_matched", "mixed")


def _count(name: str, token: str) -> ListColumn[InspectionSession]:
    title = {"not_matched": "Not Matched", "error": "Errors", "not_evaluated": "Resolved"}.get(
        name, name.capitalize()
    )
    return ListColumn(
        title,
        {"not_matched": 92, "unresolved": 84, "mixed": 58, "error": 60}.get(name, 68),
        lambda s: f"{getattr(s.summary, name):,}" if _applies(s, name) else "—",
        token=lambda s: token if getattr(s.summary, name) else "text_muted",
    )


_COLUMNS: list[ListColumn[InspectionSession]] = [
    ListColumn("Started", 142, lambda s: local_text(s.started_at)),
    ListColumn("Profile", 130, lambda s: s.profile_name),
    ListColumn(
        "Status",
        132,
        lambda s: s.status.label + (" (retry)" if s.parent_id else ""),
        lambda s: SESSION_STYLE[s.status],
        lambda s: SESSION_STYLE[s.status][1],
    ),
    ListColumn("DNS", 112, _resolvers, token=lambda _: "text_secondary"),
    ListColumn("Domains", 70, _domains, token=lambda _: "text_secondary"),
    _count("matched", "success"),
    _count("not_matched", "danger"),
    _count("mixed", "warning"),
    _count("not_evaluated", "info"),
    _count("unresolved", "neutral"),
    _count("error", "error"),
    ListColumn("Duration", 68, _duration, token=lambda _: "text_secondary"),
]


_RESOLVED = next(i for i, c in enumerate(_COLUMNS) if c.title == "Resolved")


class HistoryPage(QWidget):
    """With `standalone` it is a main page for all profiles, else a workspace tab."""

    view_requested = Signal(object)  # InspectionSession

    def __init__(self, context: AppContext, notify: Notify, *, standalone: bool) -> None:
        super().__init__()
        self._context = context
        self._notify = notify
        self._standalone = standalone
        self._profile_id: str | None = None
        layout = QVBoxLayout(self)
        layout.setSpacing(Space.MD)
        if standalone:
            self.setObjectName("page")
            layout.setContentsMargins(Space.XL, Space.XL, Space.XL, Space.LG)
            layout.addWidget(label("Inspection History", "title"))
        else:
            layout.setContentsMargins(0, 0, 0, 0)
        bar = QHBoxLayout()
        bar.setSpacing(Space.SM)
        self.view_button = Button("View", "eye", on_click=self._view)
        self.compare_button = Button(
            "Compare",
            "git-compare-arrows",
            tooltip=f"Select two inspections of the same profile ({CLICK_TO_ADD})",
            on_click=self._compare,
        )
        self.export_button = Button("Export", "download")
        menu = QMenu(self)
        add_format_actions(menu, self._export)
        self.export_button.setMenu(menu)
        self.delete_button = Button("Delete", "trash-2", on_click=self._delete)
        for button in (self.view_button, self.compare_button, self.export_button):
            bar.addWidget(button)
        bar.addWidget(self.delete_button)
        bar.addStretch()
        self.hint = label("", "muted")
        bar.addWidget(self.hint)
        layout.addLayout(bar)

        body = QWidget()
        self._stack = QStackedLayout(body)
        self.model: ListModel[InspectionSession] = ListModel(_COLUMNS)
        self.table = DataTable(self.model, "Inspection history")
        for index, column in enumerate(_COLUMNS):
            self.table.setColumnWidth(index, column.width)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setColumnHidden(1, not standalone)
        self.table.selectionModel().selectionChanged.connect(self._update_buttons)
        self.table.activated_row.connect(lambda _: self._view())
        self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._menu)
        self._stack.addWidget(self.table)
        self._stack.addWidget(
            EmptyState(
                "history",
                "No inspections yet",
                "Every inspection is saved here automatically, together with the settings it used.",
            )
        )
        layout.addWidget(body, 1)
        self._update_buttons()

    def show_profile(self, profile_id: str) -> None:
        self._profile_id = profile_id
        self.refresh()

    def refresh(self) -> None:
        chosen = {s.id for s in self.selected()}
        rows = self._context.history.list(None if self._standalone else self._profile_id)
        self.model.set_rows(rows)
        self.table.setColumnHidden(_RESOLVED, all(s.has_subnets for s in rows))
        for index, session in enumerate(rows):
            if session.id in chosen and len(chosen) == 1:
                self.table.selectRow(index)
        self._stack.setCurrentIndex(0 if rows else 1)
        self._update_buttons()

    def selected(self) -> list[InspectionSession]:
        return [self.model.rows[row] for row in self.table.selected_rows()]

    def _update_buttons(self) -> None:
        chosen = self.selected()
        stored = all(s.status is not SessionStatus.RUNNING for s in chosen)
        same_profile = len({s.profile_id for s in chosen}) == 1
        self.view_button.setEnabled(len(chosen) == 1)
        self.export_button.setEnabled(len(chosen) == 1 and stored)
        self.compare_button.setEnabled(len(chosen) == 2 and stored and same_profile)
        self.delete_button.setEnabled(bool(chosen) and stored)
        hint = ""
        if len(chosen) == 1 and len(self.model.rows) > 1:
            hint = f"{CLICK_TO_ADD} a second inspection to compare"
        elif len(chosen) == 2 and not same_profile:
            hint = "Only inspections of the same profile can be compared"
        elif len(chosen) > 1:
            hint = f"{len(chosen)} selected"
        self.hint.setText(hint)

    def _menu(self, position: QPoint) -> None:
        if not self.selected():
            return
        menu = QMenu(self)
        for button in (self.view_button, self.compare_button, self.delete_button):
            action = menu.addAction(button.icon(), button.text())
            action.setEnabled(button.isEnabled())
            action.triggered.connect(lambda _=False, b=button: b.click())
        menu.exec(self.table.viewport().mapToGlobal(position))
        menu.deleteLater()

    def _view(self) -> None:
        if len(chosen := self.selected()) == 1:
            self.view_requested.emit(chosen[0])

    def _compare(self) -> None:
        first, second = self.selected()
        try:
            comparison = self._context.history.compare(first.id, second.id)
        except AppError as exc:
            show_error(self, str(exc))
            return
        CompareDialog(self, comparison).exec()

    def _export(self, fmt: ExportFormat) -> None:
        session = self.selected()[0]
        results = self._context.history.results(session.id)
        export_results(self, self._context, fmt, session, results, "All results", self._notify)

    def _delete(self) -> None:
        chosen = self.selected()
        what = (
            f"The inspection from {local_text(chosen[0].started_at)}"
            if len(chosen) == 1
            else f"{len(chosen)} inspections"
        )
        if not confirm(
            self,
            "Delete from history?",
            f"{what} will be deleted permanently, including the raw output. "
            "Exported reports are kept.",
            "Delete",
            danger=True,
        ):
            return
        try:
            for session in chosen:
                self._context.history.delete(session.id)
        except AppError as exc:
            show_error(self, str(exc))
        self.refresh()
