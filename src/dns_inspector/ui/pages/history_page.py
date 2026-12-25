"""Stored inspections and their analyses, for one profile or for all of them."""

from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QMenu, QSplitter, QStackedLayout, QVBoxLayout, QWidget

from dns_inspector.analysis.providers import NOT_USED
from dns_inspector.analysis.registry import module_name
from dns_inspector.app import AppContext
from dns_inspector.core.clock import duration_text, local_text, plural
from dns_inspector.core.errors import AppError
from dns_inspector.models.analysis_result import AnalysisSession, AnalysisStatus
from dns_inspector.models.inspection import InspectionSession, SessionStatus
from dns_inspector.services.export_service import ExportFormat
from dns_inspector.services.reports import AnalysisData, analysis_report, dns_report
from dns_inspector.ui.actions import (
    Notify,
    add_format_actions,
    combined_report_of,
    export_report,
)
from dns_inspector.ui.commands import CLICK_TO_ADD
from dns_inspector.ui.components.basic import Button, EmptyState, label
from dns_inspector.ui.components.table import DataTable
from dns_inspector.ui.dialogs.base import confirm, show_error
from dns_inspector.ui.dialogs.compare_dialog import AnalysisCompareDialog, CompareDialog
from dns_inspector.ui.status_style import ANALYSIS_STYLE, SESSION_STYLE
from dns_inspector.ui.table_models.list_model import ListColumn, ListModel
from dns_inspector.ui.themes.tokens import Space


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


def _count(name: str, title: str, token: str, width: int) -> ListColumn[InspectionSession]:
    return ListColumn(
        title,
        width,
        lambda s: f"{getattr(s.summary, name):,}",
        token=lambda s: token if getattr(s.summary, name) else "text_muted",
    )


_COLUMNS: list[ListColumn[InspectionSession]] = [
    ListColumn("Started", 142, lambda s: local_text(s.started_at)),
    ListColumn("Profile", 150, lambda s: s.profile_name),
    ListColumn(
        "Status",
        132,
        lambda s: s.status.label + (" (retry)" if s.parent_id else ""),
        lambda s: SESSION_STYLE[s.status],
        lambda s: SESSION_STYLE[s.status][1],
    ),
    ListColumn("DNS", 150, _resolvers, token=lambda _: "text_secondary"),
    ListColumn("Domains", 74, _domains, token=lambda _: "text_secondary"),
    _count("resolved", "Resolved", "success", 78),
    _count("unresolved", "Unresolved", "warning", 90),
    _count("error", "Errors", "error", 64),
    ListColumn("Duration", 78, _duration, token=lambda _: "text_secondary"),
]


def _analysis_count(status: AnalysisStatus, width: int) -> ListColumn[AnalysisSession]:
    return ListColumn(
        status.label,
        width,
        lambda a: f"{a.count(status):,}",
        token=lambda a: ANALYSIS_STYLE[status][1] if a.count(status) else "text_muted",
    )


_ANALYSIS_COLUMNS: list[ListColumn[AnalysisSession]] = [
    ListColumn("Applied", 142, lambda a: local_text(a.created_at)),
    ListColumn("Module", 140, lambda a: module_name(a.module_id)),
    ListColumn("Configuration", 190, lambda a: a.title, token=lambda _: "text_secondary"),
    _analysis_count(AnalysisStatus.MATCHED, 76),
    _analysis_count(AnalysisStatus.NOT_MATCHED, 98),
    _analysis_count(AnalysisStatus.MIXED, 64),
    _analysis_count(AnalysisStatus.NOT_EVALUATED, 108),
    _analysis_count(AnalysisStatus.INSUFFICIENT_DATA, 120),
]


class HistoryPage(QWidget):
    """With `standalone` it is a main page for all profiles, else a workspace tab."""

    view_requested = Signal(object, object)  # InspectionSession, AnalysisSession or None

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
        menu.addSection("DNS results")
        add_format_actions(menu, self._export)
        menu.addSection("Combined report: DNS and latest analyses")
        add_format_actions(menu, self._export_combined)
        self.export_button.setMenu(menu)
        self.delete_button = Button("Delete", "trash-2", on_click=self._delete)
        self._title = label("DNS Inspections", "strong")
        bar.addWidget(self._title)
        bar.addSpacing(Space.SM)
        for button in (
            self.view_button,
            self.compare_button,
            self.export_button,
            self.delete_button,
        ):
            bar.addWidget(button)
        bar.addStretch()
        self.hint = label("", "muted")
        bar.addWidget(self.hint)
        top = QWidget()
        upper = QVBoxLayout(top)
        upper.setContentsMargins(0, 0, 0, 0)
        upper.setSpacing(Space.SM)
        upper.addLayout(bar)
        self.model: ListModel[InspectionSession] = ListModel(_COLUMNS)
        self.table = DataTable(self.model, "Inspection history")
        for index, column in enumerate(_COLUMNS):
            self.table.setColumnWidth(index, column.width)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setColumnHidden(1, not standalone)
        self.table.selectionModel().selectionChanged.connect(self._selection_changed)
        self.table.activated_row.connect(lambda _: self._view())
        self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._menu)
        upper.addWidget(self.table, 1)
        splitter = QSplitter(Qt.Orientation.Vertical)
        splitter.setChildrenCollapsible(False)
        splitter.setHandleWidth(Space.LG)
        splitter.addWidget(top)
        splitter.addWidget(self._analysis_area())
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 2)
        body = QWidget()
        self._stack = QStackedLayout(body)
        self._stack.addWidget(splitter)
        self._stack.addWidget(
            EmptyState(
                "history",
                "No inspections yet",
                "Every inspection is saved here automatically, together with its settings and "
                "the analyses you apply to it.",
            )
        )
        layout.addWidget(body, 1)
        self._update_buttons()

    def _analysis_area(self) -> QWidget:
        """The analyses of the inspections that are selected above."""
        area = QWidget()
        layout = QVBoxLayout(area)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(Space.SM)
        bar = QHBoxLayout()
        bar.setSpacing(Space.SM)
        bar.addWidget(label("Analysis Sessions", "strong"))
        bar.addSpacing(Space.SM)
        self.open_analysis_button = Button("View", "eye", on_click=self._view_analysis)
        self.compare_analysis_button = Button(
            "Compare",
            "git-compare-arrows",
            tooltip=f"Select two analyses of the same module ({CLICK_TO_ADD})",
            on_click=self._compare_analyses,
        )
        self.export_analysis_button = Button("Export", "download")
        menu = QMenu(self)
        add_format_actions(menu, self._export_analysis)
        self.export_analysis_button.setMenu(menu)
        self.delete_analysis_button = Button("Delete", "trash-2", on_click=self._delete_analyses)
        for button in (
            self.open_analysis_button,
            self.compare_analysis_button,
            self.export_analysis_button,
            self.delete_analysis_button,
        ):
            bar.addWidget(button)
        bar.addStretch()
        layout.addLayout(bar)
        columns = [*_ANALYSIS_COLUMNS]
        columns.insert(5, ListColumn(NOT_USED, 76, self._not_used_text, token=self._not_used_token))
        self._not_used: dict[str, int] = {}
        self.analysis_model: ListModel[AnalysisSession] = ListModel(columns)
        self.analysis_table = DataTable(self.analysis_model, "Analysis sessions")
        for index, column in enumerate(columns):
            self.analysis_table.setColumnWidth(index, column.width)
        self.analysis_table.horizontalHeader().setStretchLastSection(True)
        self.analysis_table.selectionModel().selectionChanged.connect(self._update_analysis_buttons)
        self.analysis_table.activated_row.connect(lambda _: self._view_analysis())
        layout.addWidget(self.analysis_table, 1)
        self.analysis_hint = label("", "muted", wrap=True)
        layout.addWidget(self.analysis_hint)
        return area

    def show_profile(self, profile_id: str) -> None:
        self._profile_id = profile_id
        self.refresh()

    def refresh(self) -> None:
        chosen = {s.id for s in self.selected()}
        rows = self._context.history.list(None if self._standalone else self._profile_id)
        self.model.set_rows(rows)
        for index, session in enumerate(rows):
            if session.id in chosen and len(chosen) == 1:
                self.table.selectRow(index)
        self._stack.setCurrentIndex(0 if rows else 1)
        self._selection_changed()

    def selected(self) -> list[InspectionSession]:
        return [self.model.rows[row] for row in self.table.selected_rows()]

    def _selection_changed(self) -> None:
        self._update_buttons()
        chosen = self.selected()
        rows = self._context.analyses.list(*(s.id for s in chosen)) if chosen else []
        self._not_used = self._context.analyses.not_used_counts(rows)
        self.analysis_model.set_rows(rows)
        hint = ""
        if not chosen:
            hint = "Select an inspection to see its analyses."
        elif not rows:
            hint = "No analysis yet. View the inspection and apply rules; no new lookup is needed."
        self.analysis_hint.setText(hint)
        self.analysis_hint.setVisible(bool(hint))
        self.analysis_table.setVisible(bool(rows))
        self._update_analysis_buttons()

    def _not_used_text(self, analysis: AnalysisSession) -> str:
        """Domains that match no selected provider; other modules know no providers."""
        found = self._not_used.get(analysis.id)
        return "—" if found is None else f"{found:,}"

    def _not_used_token(self, analysis: AnalysisSession) -> str:
        return "text_secondary" if self._not_used.get(analysis.id) else "text_muted"

    def selected_analyses(self) -> list[AnalysisSession]:
        return [self.analysis_model.rows[row] for row in self.analysis_table.selected_rows()]

    def _update_analysis_buttons(self) -> None:
        chosen = self.selected_analyses()
        inspections = {s.id: s for s in self.selected()}
        profiles = {inspections[a.inspection_id].profile_id for a in chosen}
        same = len({a.module_id for a in chosen}) == 1 and len(profiles) == 1
        self.open_analysis_button.setEnabled(len(chosen) == 1)
        self.export_analysis_button.setEnabled(len(chosen) == 1)
        self.compare_analysis_button.setEnabled(len(chosen) == 2 and same)
        self.delete_analysis_button.setEnabled(bool(chosen))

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
            self.view_requested.emit(chosen[0], None)

    def _compare(self) -> None:
        first, second = self.selected()
        try:
            comparison = self._context.history.compare(first.id, second.id)
        except AppError as exc:
            show_error(self, str(exc))
            return
        CompareDialog(self, comparison).exec()

    def _export(self, fmt: ExportFormat) -> None:
        session, history = self.selected()[0], self._context.history
        export_report(
            self,
            self._context,
            fmt,
            lambda: dns_report(session, history.results(session.id)),
            self._notify,
        )

    def _export_combined(self, fmt: ExportFormat) -> None:
        build = combined_report_of(self._context, self.selected()[0])
        export_report(self, self._context, fmt, build, self._notify)

    # -- analyses --------------------------------------------------------------------

    def _inspection_of(self, analysis: AnalysisSession) -> InspectionSession:
        return next(s for s in self.selected() if s.id == analysis.inspection_id)

    def _view_analysis(self) -> None:
        if len(chosen := self.selected_analyses()) == 1:
            self.view_requested.emit(self._inspection_of(chosen[0]), chosen[0])

    def _compare_analyses(self) -> None:
        try:
            comparison = self._context.analyses.compare(*self.selected_analyses())
        except AppError as exc:
            show_error(self, str(exc))
            return
        AnalysisCompareDialog(self, comparison).exec()

    def _export_analysis(self, fmt: ExportFormat) -> None:
        analysis = self.selected_analyses()[0]
        inspection, service = self._inspection_of(analysis), self._context.analyses
        export_report(
            self,
            self._context,
            fmt,
            lambda: analysis_report(inspection, AnalysisData(analysis, service.rows(analysis))),
            self._notify,
        )

    def _delete_analyses(self) -> None:
        chosen = self.selected_analyses()
        if not confirm(
            self,
            "Delete analyses?",
            f"{plural(len(chosen), 'analysis session')} will be deleted permanently. The DNS "
            "results and the saved configurations are kept.",
            "Delete",
            danger=True,
        ):
            return
        try:
            for analysis in chosen:
                self._context.analyses.delete(analysis.id)
        except AppError as exc:
            show_error(self, str(exc))
        self._selection_changed()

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
            f"{what} will be deleted permanently, including the raw output "
            "and its analyses. "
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
