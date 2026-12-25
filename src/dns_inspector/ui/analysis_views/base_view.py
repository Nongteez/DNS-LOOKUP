"""What all views of the results workspace share: search, row actions, details, export."""

from __future__ import annotations

from abc import abstractmethod
from collections.abc import Callable, Sequence

from PySide6.QtCore import QModelIndex, QPoint, Qt, Signal
from PySide6.QtGui import QAction, QGuiApplication
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLineEdit,
    QMenu,
    QSplitter,
    QStackedLayout,
    QWidget,
)

from dns_inspector.analysis.providers import ProviderMatch
from dns_inspector.app import AppContext
from dns_inspector.core.clock import plural
from dns_inspector.models.analysis_result import AnalysisResult
from dns_inspector.models.inspection import InspectionSession
from dns_inspector.models.lookup_result import LookupResult
from dns_inspector.services.export_service import ExportFormat
from dns_inspector.services.reports import Report
from dns_inspector.ui.actions import (
    Notify,
    add_format_actions,
    combined_report_of,
    export_report,
)
from dns_inspector.ui.components.basic import Button, EmptyState, label
from dns_inspector.ui.components.facts import FactGroup
from dns_inspector.ui.components.provider_logo import LogoImages
from dns_inspector.ui.components.result_details import ResultDetails
from dns_inspector.ui.components.table import DataTable
from dns_inspector.ui.themes.theme import theme
from dns_inspector.ui.themes.tokens import Size, Space

TABLE, NO_MATCH = range(2)


class ResultsView(QWidget):
    """One tab of the results workspace. It shows stored lookups and never starts any.

    `retry_requested` is the only way to look something up again, and it is always a
    choice of the user.
    """

    retry_requested = Signal(list)  # result positions
    table: DataTable

    def __init__(self, context: AppContext, notify: Notify) -> None:
        super().__init__()
        self._context = context
        self._notify = notify
        self.session: InspectionSession | None = None
        self.results: list[LookupResult] = []
        self.live = False
        self.images = LogoImages(context.logos)
        self.details = self._create_details()
        self.details.closed.connect(self.close_details)
        self.details.copied.connect(self._notify)

    # -- what a view provides ------------------------------------------------------

    @abstractmethod
    def refresh(self) -> None:
        """Bring the view up to date with `results`."""

    @abstractmethod
    def row_lookups(self, row: int) -> list[LookupResult]:
        """The lookups behind a visible row."""

    @abstractmethod
    def visible_count(self) -> tuple[int, int, bool]:
        """Visible rows, all rows, and whether a filter is active."""

    @abstractmethod
    def report(self, *, filtered: bool) -> Callable[[], Report] | None:
        """Builds the report of this view, or None when there is nothing to export."""

    @abstractmethod
    def clear_filters(self) -> None: ...

    def details_facts(self) -> list[FactGroup]:
        """What this view adds to the details of the inspection."""
        return []

    def lookup_at(self, index: QModelIndex) -> LookupResult | None:
        return self.row_lookups(index.row())[0] if index.isValid() else None

    def analysis_of(self, result: LookupResult) -> AnalysisResult | None:
        return None

    def providers_of(self, result: LookupResult) -> list[ProviderMatch]:
        """The providers that the evidence of an analysis names."""
        return []

    def _show_in_details(self, result: LookupResult) -> None:
        self.details.show_result(result, self.analysis_of(result), self.providers_of(result))

    def row_text(self, row: int) -> str:
        """The visible cells of a row, separated by tabs."""
        model = self.table.model()
        shown = [c for c in range(model.columnCount()) if not self.table.isColumnHidden(c)]
        titled = [c for c in shown if model.headerData(c, Qt.Orientation.Horizontal)]
        return "\t".join(str(model.index(row, c).data() or "") for c in titled)

    # -- loading -------------------------------------------------------------------

    def load(
        self, session: InspectionSession | None, results: list[LookupResult], *, live: bool
    ) -> None:
        """`results` is shared by all views and is updated in place during a run."""
        self.session, self.results, self.live = session, results, live
        self.close_details()
        targets = session.dns.targets if session and session.dns.is_compare else []
        self.details.set_targets(targets)

    def update_result(self, result: LookupResult) -> None:
        shown = self.details.result
        if shown and self.details.isVisible() and shown.position == result.position:
            self._show_in_details(result)

    # -- construction --------------------------------------------------------------

    def _toolbar(self, hint: str, *actions: QWidget) -> QHBoxLayout:
        """Search and filter on the left, the actions of the view and Export on the right."""
        row = QHBoxLayout()
        row.setSpacing(Space.SM)
        self.search = QLineEdit()
        self.search.setPlaceholderText(hint)
        self.search.setAccessibleName("Search results")
        self.search.setClearButtonEnabled(True)
        self.search.setMinimumWidth(120)
        self.search.setMaximumWidth(300)
        row.addWidget(self.search, 1)
        self.status_button = Button("Filter", "sliders-horizontal")
        self.filter_menu = QMenu(self)
        self.status_button.setMenu(self.filter_menu)
        row.addWidget(self.status_button)
        self.shown = label("", "muted")
        row.addWidget(self.shown)
        row.addStretch()
        self.export_button = Button("Export", "download")
        menu = QMenu(self)
        menu.aboutToShow.connect(lambda: self._build_export_menu(menu))
        self.export_button.setMenu(menu)
        self.export_menu = menu
        for widget in (*actions, self.export_button):
            row.addWidget(widget)
        return row

    def _use_table(self, table: DataTable) -> None:
        self.table = table
        table.clicked.connect(self._clicked)
        table.activated_row.connect(lambda _: self.open_details())
        table.selectionModel().currentChanged.connect(self._current_changed)
        table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        table.customContextMenuRequested.connect(
            lambda pos: self._row_menu(table.viewport().mapToGlobal(pos))
        )

    def _table_and_empty_state(self) -> QWidget:
        widget = QWidget()
        self.table_stack = QStackedLayout(widget)
        self.table_stack.addWidget(self.table)
        self.table_stack.addWidget(
            EmptyState(
                "search",
                "No result matches",
                "Change the search text or the filter.",
                Button("Clear filters", on_click=self.clear_filters),
            )
        )
        return widget

    @staticmethod
    def _split(left: QWidget, side: QWidget) -> QSplitter:
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setHandleWidth(Space.MD)
        splitter.setChildrenCollapsible(False)
        splitter.addWidget(left)
        splitter.addWidget(side)
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 0)
        splitter.setSizes([800, Size.DETAILS])
        return splitter

    def update_shown(self) -> None:
        visible, total, active = self.visible_count()
        self.shown.setText(f"{visible:,} of {total:,}" if active else "")
        self.table_stack.setCurrentIndex(NO_MATCH if total and not visible else TABLE)

    # -- details -------------------------------------------------------------------

    def _clicked(self, index: QModelIndex) -> None:
        if not self.table.model().headerData(index.column(), Qt.Orientation.Horizontal):
            corner = self.table.visualRect(index).bottomLeft()
            self._row_menu(self.table.viewport().mapToGlobal(corner))
        elif QGuiApplication.keyboardModifiers() == Qt.KeyboardModifier.NoModifier:
            self.open_details()

    def _current_changed(self, current: QModelIndex, _previous: QModelIndex) -> None:
        if self.details.isVisible():
            self._fill_details(current)

    def _create_details(self) -> QWidget:
        details = ResultDetails(self.images)
        details.target_chosen.connect(self._show_sibling)
        return details

    def _fill_details(self, index: QModelIndex) -> bool:
        """Show the row of `index` in the details. False when there is nothing to show."""
        result = self.lookup_at(index)
        if result:
            self._show_in_details(result)
        return bool(result)

    def open_details(self) -> None:
        if self._fill_details(self.table.currentIndex()):
            self._show_details(True)

    def close_details(self) -> None:
        had_focus = self.details.isAncestorOf(QGuiApplication.focusObject() or self)
        self._show_details(False)
        if had_focus:
            self.table.setFocus()

    def _show_details(self, on: bool) -> None:
        self.details.setVisible(on)

    def _show_sibling(self, target: int) -> None:
        """Show what another resolver said about the same domain."""
        shown = self.details.result
        if shown and self.session:
            wanted = self.session.dns.targets[target]
            for result in self.results:
                if result.domain_label == shown.domain_label and result.target == wanted:
                    self._show_in_details(result)

    # -- row actions ---------------------------------------------------------------

    def selected_results(self) -> list[LookupResult]:
        return [r for row in self.table.selected_rows() for r in self.row_lookups(row)]

    def _copy(self, text: str, message: str) -> None:
        QGuiApplication.clipboard().setText(text)
        self._notify(message)

    def copy_rows(self) -> None:
        rows = [self.row_text(row) for row in self.table.selected_rows()]
        self._copy("\n".join(rows), f"{plural(len(rows), 'row')} copied")

    def copy_ips(self) -> None:
        ips = dict.fromkeys(ip for r in self.selected_results() for ip in r.ips)
        self._copy("\n".join(ips), f"{len(ips)} IP address{'es' if len(ips) != 1 else ''} copied")

    def copy_domains(self) -> None:
        names = dict.fromkeys(r.domain for r in self.selected_results())
        self._copy("\n".join(names), f"{plural(len(names), 'domain')} copied")

    def copy_cell(self) -> None:
        self._copy(str(self.table.currentIndex().data() or ""), "Cell copied")

    def _row_menu(self, position: QPoint) -> None:
        selected = self.selected_results()
        if not selected:
            return
        lookups, domains = len(selected), len({r.domain for r in selected})
        several = len(self.table.selected_rows()) > 1
        idle = not self._context.inspections.is_running
        menu = QMenu(self)
        for item in (
            ("panel-right", "View details", self.open_details, not several),
            None,
            ("copy", "Copy cell", self.copy_cell, bool(self.table.currentIndex().data())),
            ("copy", "Copy rows" if several else "Copy row", self.copy_rows, True),
            ("network", "Copy IP addresses", self.copy_ips, any(r.ips for r in selected)),
            ("globe", "Copy domains" if domains > 1 else "Copy domain", self.copy_domains, True),
            None,
            (
                "rotate-ccw",
                f"Look up again ({lookups})" if lookups > 1 else "Look up again",
                lambda: self.retry_requested.emit([r.position for r in selected]),
                idle,
            ),
        ):
            if item is None:
                menu.addSeparator()
                continue
            icon, text, handler, enabled = item
            action: QAction = menu.addAction(theme().icon(icon), text)
            action.setEnabled(enabled)
            action.triggered.connect(lambda _=False, h=handler: h())
        menu.exec(position)
        menu.deleteLater()

    # -- export --------------------------------------------------------------------

    def _build_export_menu(self, menu: QMenu) -> None:
        menu.clear()
        visible, total, active = self.visible_count()
        if total and self.report(filtered=False):
            menu.addSection("This view")
            add_format_actions(menu, lambda f: self.export(f, filtered=False))
            if active and visible:
                menu.addSection(f"Filtered rows ({visible:,})")
                add_format_actions(menu, lambda f: self.export(f, filtered=True))
        if self.session and not self.live:
            menu.addSection("Combined report: DNS and latest analyses")
            add_format_actions(menu, self.export_combined)

    def export(self, fmt: ExportFormat, *, filtered: bool) -> None:
        if build := self.report(filtered=filtered):
            export_report(self, self._context, fmt, build, self._notify)

    def export_combined(self, fmt: ExportFormat) -> None:
        if self.session:
            build = combined_report_of(self._context, self.session, list(self.results))
            export_report(self, self._context, fmt, build, self._notify)

    def _scope(self, *, filtered: bool) -> str:
        visible, total, _ = self.visible_count()
        scope = f"Filtered rows ({visible} of {total})" if filtered else "All results"
        return scope + (", exported while the inspection was running" if self.live else "")


def checkable_menu(
    menu: QMenu, items: Sequence[tuple[object, str]], changed: Callable[[], object]
) -> dict[object, QAction]:
    """Add one checkable action per item."""
    actions = {}
    for key, text in items:
        action = menu.addAction(text)
        action.setCheckable(True)
        action.toggled.connect(lambda _=False: changed())
        actions[key] = action
    return actions
