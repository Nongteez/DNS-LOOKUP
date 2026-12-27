"""What DNS answered. This view knows nothing about WAFs or other analyses."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QActionGroup
from PySide6.QtWidgets import QMenu, QVBoxLayout

from dns_inspector.app import AppContext
from dns_inspector.models.inspection import InspectionSession, Summary
from dns_inspector.models.lookup_result import LookupResult, LookupState
from dns_inspector.services.reports import dns_report
from dns_inspector.ui.actions import Notify
from dns_inspector.ui.analysis_views.base_view import ResultsView, checkable_menu
from dns_inspector.ui.components.basic import Button
from dns_inspector.ui.components.source_comparison import SourceComparison
from dns_inspector.ui.components.summary import Metric, SummaryCards
from dns_inspector.ui.components.table import DataTable
from dns_inspector.ui.status_style import LOOKUP_STYLE, summary_parts
from dns_inspector.ui.table_models.results_model import (
    COLUMN_INDEX,
    COLUMNS,
    OPTIONAL_COLUMNS,
    ResultsFilter,
    ResultsModel,
)
from dns_inspector.ui.themes.tokens import Space

_RETRYABLE = (LookupState.ERROR, LookupState.CANCELLED)


class DnsResultsView(ResultsView):
    def __init__(self, context: AppContext, notify: Notify) -> None:
        super().__init__(context, notify)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(Space.MD)
        self.metrics = SummaryCards(
            [
                Metric("Total Domains", "globe"),
                Metric("Completed", "list-checks", "info"),
                Metric("Resolved", *LOOKUP_STYLE[LookupState.RESOLVED]),
                Metric("Unresolved", *LOOKUP_STYLE[LookupState.UNRESOLVED]),
                Metric("Errors", *LOOKUP_STYLE[LookupState.ERROR]),
            ]
        )
        layout.addWidget(self.metrics)

        self.retry_button = Button(
            "Retry Failed",
            "rotate-ccw",
            tooltip="Look up domains with an error or cancelled lookup again",
            on_click=lambda: self.retry_requested.emit(self.failed_positions()),
        )
        self.columns_button = Button("Columns", "columns-3")
        self.columns_menu = QMenu(self)
        self.columns_button.setMenu(self.columns_menu)
        layout.addLayout(
            self._toolbar("Search domain, IP or CNAME", self.retry_button, self.columns_button)
        )
        menu = self.filter_menu
        self.status_actions = checkable_menu(
            menu, [(s, s.label) for s in LookupState], self._apply_filter
        )
        self._target_section = menu.addSection("DNS resolver")
        self.target_group = QActionGroup(self)
        self.target_group.triggered.connect(self._target_changed)
        self._menu_end = menu.addSeparator()
        menu.addAction("Show all").triggered.connect(self.clear_status_filter)

        self.model = ResultsModel()
        self.filter = ResultsFilter(self.model)
        self._use_table(DataTable(self.filter, "DNS results"))
        self.table.setSortingEnabled(True)
        self.table.sortByColumn(0, Qt.SortOrder.AscendingOrder)
        self.table.horizontalHeader().setSectionsMovable(True)
        hidden = context.settings.values.hidden_columns
        for index, column in enumerate(COLUMNS):
            self.table.setColumnWidth(index, column.width)
        for column in OPTIONAL_COLUMNS:
            action = self.columns_menu.addAction(column.title)
            action.setCheckable(True)
            action.setChecked(column.key not in hidden)
            action.toggled.connect(lambda on, key=column.key: self.set_column_visible(key, on))
            self.table.setColumnHidden(COLUMN_INDEX[column.key], column.key in hidden)
        self.search.textChanged.connect(self._search_changed)
        layout.addWidget(self._split(self._table_and_empty_state(), self.details), 1)
        self.sources = SourceComparison(context)
        self.details.add_section(self.sources, self.sources.mark)
        self.details.hide()
        context.hosts_monitor.changed.connect(self._hosts_changed)
        self._hosts_changed()

    # -- content ---------------------------------------------------------------------

    def load(
        self, session: InspectionSession | None, results: list[LookupResult], *, live: bool
    ) -> None:
        super().load(session, results, live=live)
        self.model.set_results(results)
        compares = bool(session and session.dns.is_compare)
        self.metrics.titles["Total Domains"].setText(
            "Total Lookups" if compares else "Total Domains"
        )
        for action in self.target_group.actions():
            self.target_group.removeAction(action)
            action.deleteLater()
        self._target_section.setVisible(compares)
        for target in [None, *session.dns.targets] if session and compares else []:
            action = QAction(target.label if target else "All resolvers", self.target_group)
            action.setCheckable(True)
            action.setChecked(target is None)
            action.setData(target)
            self.status_button.menu().insertAction(self._menu_end, action)
        self.clear_status_filter()
        self.refresh()

    def _hosts_changed(self) -> None:
        self.model.set_hosts(self._context.hosts_monitor.snapshot)
        self.sources.refresh()

    def _show_in_details(self, result: LookupResult) -> None:
        super()._show_in_details(result)
        same = [r for r in self.results if r.domain_label == result.domain_label]
        self.sources.show_lookups(result.domain, same)

    def update_result(self, result: LookupResult) -> None:
        self.model.update_result(result)
        super().update_result(result)

    def refresh(self) -> None:
        summary = Summary.of(self.results)
        parts = summary_parts(summary)
        self.metrics.set_values(
            {"Total Domains": summary.total, "Completed": summary.completed}
            | {name: count for name, count, _ in parts},
            parts,  # "Completed" would count the others twice
            summary.total,
        )
        busy = self._context.inspections.is_running
        self.retry_button.setEnabled(not busy and bool(self.failed_positions()))
        self.update_shown()

    def failed_positions(self) -> list[int]:
        return [r.position for r in self.results if r.state in _RETRYABLE]

    def row_lookups(self, row: int) -> list[LookupResult]:
        return [self.filter.result_at(row)]

    def visible_count(self) -> tuple[int, int, bool]:
        return self.filter.rowCount(), self.model.rowCount(), self.filter.is_active

    def report(self, *, filtered: bool):
        if not self.session:
            return None
        rows = self.filter.visible_rows() if filtered else list(self.results)
        session, scope = self.session, self._scope(filtered=filtered)
        return lambda: dns_report(session, rows, scope)

    # -- filters and columns ---------------------------------------------------------

    def _search_changed(self, text: str) -> None:
        self.filter.set_search(text)
        self.update_shown()

    def _apply_filter(self) -> None:
        chosen = [s for s, action in self.status_actions.items() if action.isChecked()]
        self.filter.set_statuses(chosen)
        text = "Filter"
        if chosen:
            text = chosen[0].label if len(chosen) == 1 else f"{len(chosen)} statuses"
        if self.filter.target:
            text = f"{text}, 1 resolver" if chosen else "1 resolver"
        self.status_button.setText(text)
        self.update_shown()

    def _target_changed(self, action: QAction) -> None:
        self.filter.set_target(action.data())
        self._apply_filter()

    def clear_status_filter(self) -> None:
        for action in self.status_actions.values():
            action.setChecked(False)
        for action in self.target_group.actions():
            action.setChecked(action.data() is None)
        self.filter.set_target(None)
        self._apply_filter()

    def clear_filters(self) -> None:
        self.search.clear()
        self.clear_status_filter()

    def set_column_visible(self, key: str, visible: bool) -> None:
        self.table.setColumnHidden(COLUMN_INDEX[key], not visible)
        settings = self._context.settings
        hidden = set(settings.values.hidden_columns) - {key}
        settings.values.hidden_columns = sorted(hidden if visible else hidden | {key})
        settings.save()
