"""The DNS Comparison tab: records of every resolver side by side, from the stored lookups."""

from __future__ import annotations

from PySide6.QtCore import QEvent, QModelIndex, QObject, Qt, Signal
from PySide6.QtGui import QAction, QActionGroup, QResizeEvent
from PySide6.QtWidgets import QComboBox, QStackedLayout, QVBoxLayout, QWidget

from dns_inspector.analysis.side_by_side import (
    ComparisonStatus,
    DnsComparison,
    ResolverInfo,
    SideBySide,
    compare_side_by_side,
    describe_resolvers,
)
from dns_inspector.app import AppContext
from dns_inspector.models.inspection import InspectionSession
from dns_inspector.models.lookup_result import LookupResult
from dns_inspector.services.reports import side_by_side_report
from dns_inspector.ui.actions import Notify
from dns_inspector.ui.analysis_views.base_view import ResultsView
from dns_inspector.ui.components.basic import Button, EmptyState, ignore_wheel, label
from dns_inspector.ui.components.comparison_details import ComparisonDetails
from dns_inspector.ui.components.facts import Fact, FactGroup
from dns_inspector.ui.components.resolver_strip import ResolverStrip
from dns_inspector.ui.components.summary import Metric, SummaryCards
from dns_inspector.ui.components.table import PinnedTable
from dns_inspector.ui.status_style import COMPARISON_STYLE
from dns_inspector.ui.table_models.side_by_side_model import (
    DOMAIN,
    FIRST_TARGET,
    RecordView,
    SideBySideFilter,
    SideBySideModel,
)
from dns_inspector.ui.text import tooltip
from dns_inspector.ui.themes.tokens import Space

ALL = "All"
_DOMAIN_WIDTH, _ANSWER_WIDTH, _STATUS_WIDTH = 210, 190, 160
_ROOMY = 500  # height from which cards, resolvers and details fit together
# Plural where the card counts things.
NAMES = {s: "Errors" if s is ComparisonStatus.ERROR else s.value for s in ComparisonStatus}


class SideBySideView(ResultsView):
    configure_requested = Signal()
    details: ComparisonDetails

    def __init__(self, context: AppContext, notify: Notify, module: DnsComparison) -> None:
        super().__init__(context, notify)
        self.module = module
        self._pages = QStackedLayout(self)
        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(Space.MD)
        self.metrics = SummaryCards(
            [
                Metric("Total Domains", "globe"),
                *(Metric(NAMES[s], *COMPARISON_STYLE[s]) for s in ComparisonStatus),
            ]
        )
        layout.addWidget(self.metrics)
        self.record_view = QComboBox()
        ignore_wheel(self.record_view)
        self.record_view.setAccessibleName("Records to compare")
        self.record_view.setToolTip(tooltip("Choose the records to compare. Nothing is looked up."))
        for view in RecordView:
            self.record_view.addItem(view.value, view)
        self.record_view.currentIndexChanged.connect(self._view_changed)
        self.clear_button = Button(
            icon="eraser", variant="ghost", tooltip="Clear filters", on_click=self.clear_filters
        )
        layout.addLayout(
            self._toolbar("Search domain, IP or CNAME", self.clear_button, self.record_view)
        )
        self.status_group = QActionGroup(self)
        for name in (ALL, *NAMES.values()):
            action = QAction(name, self.status_group)
            action.setCheckable(True)
        self.filter_menu.addActions(self.status_group.actions())
        self.status_group.triggered.connect(self._status_changed)
        self.resolvers = ResolverStrip(self.images, context.resolvers.logo)
        self.resolvers.changed.connect(self._selection_changed)
        self.resolvers.refused.connect(
            lambda: self._notify(f"Select at least {module.min_resolvers} resolvers to compare")
        )
        layout.addWidget(self.resolvers)
        self.model = SideBySideModel()
        self.filter = SideBySideFilter(self.model)
        self._use_table(PinnedTable(self.filter, module.name))
        self.table.setSortingEnabled(True)
        self._fitting = self._sized_by_hand = False
        self.table.horizontalHeader().sectionResized.connect(self._column_resized)
        self.table.viewport().installEventFilter(self)
        self.search.textChanged.connect(self._search_changed)
        splitter = self._split(self._table_and_empty_state(), self.details)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([450, 550])
        layout.addWidget(splitter, 1)
        self.details.hide()
        self.note = label(module.note, "caption", wrap=True)
        layout.addWidget(self.note)
        self._pages.addWidget(content)
        self.empty = EmptyState(
            module.icon,
            "",
            "",
            Button("Open Configuration", on_click=self.configure_requested.emit),
        )
        self._pages.addWidget(self.empty)

    # -- loading -------------------------------------------------------------------

    @property
    def _compares(self) -> bool:
        return bool(self.session and len(self.session.dns.targets) >= self.module.min_resolvers)

    def load(
        self, session: InspectionSession | None, results: list[LookupResult], *, live: bool
    ) -> None:
        super().load(session, results, live=live)
        self.resolvers.select_all()
        self.record_view.setCurrentIndex(0)
        self.table.sortByColumn(-1, Qt.SortOrder.AscendingOrder)  # the order of the inspection
        self.clear_filters()
        self._pages.setCurrentIndex(0 if self._compares else 1)
        if session:
            self.empty.title.setText("Multiple DNS resolvers required")
            self.empty.text.setText(
                "This inspection contains results from only one DNS resolver. Select at least two "
                "resolvers in Configuration and run a new inspection to compare their results."
            )
        else:
            self.empty.title.setText("No inspection results")
            self.empty.text.setText(
                "Run a DNS inspection with at least two DNS resolvers to compare their results."
            )
        self.refresh()

    def refresh(self) -> None:
        if not self.session or not self._compares:
            self.model.set_rows([], [])
            return
        self.resolvers.set_resolvers(
            describe_resolvers(self.session.dns, self.results),
            [c.resolver.key for c in self.session.dns.choices for _ in c.targets],
        )
        targets = [info.target for info in self._compared()]
        fresh = targets != self.model.targets
        rows = compare_side_by_side(self.results, targets)
        self.model.set_rows(rows, targets)
        if fresh:
            self.details.set_targets(targets)
            self._sized_by_hand = False
            self._fit_columns()
        counts = {s: sum(r.status is s for r in rows) for s in ComparisonStatus}
        self.metrics.set_values(
            {"Total Domains": len(rows), **{NAMES[s]: n for s, n in counts.items()}},
            [(NAMES[s], n, COMPARISON_STYLE[s][1]) for s, n in counts.items()],
            len(rows),
        )
        self.update_shown()
        if self.details.isVisible():
            self._fill_details(self.table.currentIndex())

    def _compared(self) -> list[ResolverInfo]:
        """The selected resolvers, in the order of the inspection."""
        return [self.resolvers.resolvers[i] for i in self.resolvers.selected()]

    def _selection_changed(self) -> None:
        """Compare again with other resolvers; order, current row and details stay."""
        before, header = self.model.targets, self.table.horizontalHeader()
        column, order = header.sortIndicatorSection(), header.sortIndicatorOrder()
        by_status = column == self.model.status_column
        sorted_by = before[column - FIRST_TARGET] if 0 < column <= len(before) else None
        current = self.table.currentIndex()
        label = self.filter.row_at(current.row()).label if current.isValid() else ""
        raw = self.details.raw_target.currentIndex()
        shown = before[raw] if 0 <= raw < len(before) else None
        self.refresh()
        now = self.model.targets
        if by_status:
            column = self.model.status_column
        elif sorted_by:
            column = FIRST_TARGET + now.index(sorted_by) if sorted_by in now else -1
        self.table.sortByColumn(column, order)
        rows = self.filter.visible_rows() if label else []
        row = next((i for i, r in enumerate(rows) if r.label == label), None)
        if row is not None:
            self.table.setCurrentIndex(self.filter.index(row, DOMAIN))
            if shown in now:
                self.details.raw_target.setCurrentIndex(now.index(shown))
        elif self.details.isVisible():
            self.close_details()

    def update_result(self, result: LookupResult) -> None:
        """Results that arrive during a run are shown with the next `refresh`."""

    def update_shown(self) -> None:
        super().update_shown()
        self.clear_button.setVisible(self.filter.is_active)

    # -- layout --------------------------------------------------------------------

    def _fit_columns(self) -> None:
        """Resolvers share the free width, until the user changes a column."""
        count = len(self.model.targets)
        if not count or self._sized_by_hand:
            return
        free = self.table.viewport().width() - _DOMAIN_WIDTH - _STATUS_WIDTH
        self._fitting = True
        for index in range(self.model.columnCount()):
            width = max(_ANSWER_WIDTH, free // count)
            if index == DOMAIN:
                width = _DOMAIN_WIDTH
            elif index == self.model.status_column:
                width = _STATUS_WIDTH
            self.table.setColumnWidth(index, width)
        self._fitting = False

    def _column_resized(self) -> None:
        self._sized_by_hand = self._sized_by_hand or not self._fitting

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if event.type() is QEvent.Type.Resize:
            self._fit_columns()
        return super().eventFilter(watched, event)

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._make_room()

    def _show_details(self, on: bool) -> None:
        super()._show_details(on)
        self._make_room()

    def _make_room(self) -> None:
        """In a low window open details need the height more than what they repeat."""
        if hasattr(self, "note"):
            roomy = not self.details.isVisibleTo(self) or self.height() >= _ROOMY
            for widget in (self.metrics, self.resolvers, self.note):
                widget.setVisible(roomy)

    # -- rows and details ------------------------------------------------------------

    def _create_details(self) -> ComparisonDetails:
        return ComparisonDetails()

    def _fill_details(self, index: QModelIndex) -> bool:
        if not index.isValid():
            return False
        target = index.column() - FIRST_TARGET
        chosen = target if 0 <= target < len(self.model.targets) else None
        self.details.show_row(self.filter.row_at(index.row()), chosen)
        return True

    def row_lookups(self, row: int) -> list[LookupResult]:
        return [r for r in self.filter.row_at(row).results if r]

    def visible_count(self) -> tuple[int, int, bool]:
        return self.filter.rowCount(), self.model.rowCount(), self.filter.is_active

    # -- view and filter ---------------------------------------------------------------

    def _view_changed(self) -> None:
        self.model.set_view(RecordView(self.record_view.currentData()))

    def _search_changed(self, text: str) -> None:
        self.filter.set_search(text)
        self.update_shown()

    def _status_changed(self, action: QAction) -> None:
        name = action.text()
        self.filter.set_status(next((s for s, n in NAMES.items() if n == name), None))
        self.status_button.setText("Filter" if name == ALL else name)
        self.update_shown()

    def clear_filters(self) -> None:
        self.search.clear()
        self.status_group.actions()[0].trigger()

    # -- report ------------------------------------------------------------------------

    def report(self, *, filtered: bool):
        if not self.session or not self.model.rows:
            return None
        rows: list[SideBySide] = self.filter.visible_rows() if filtered else list(self.model.rows)
        session, scope = self.session, self._scope(filtered=filtered)
        resolvers = self._compared()
        return lambda: side_by_side_report(session, rows, resolvers, scope)

    def details_facts(self) -> list[FactGroup]:
        if self._pages.currentIndex():
            return []
        facts = [
            Fact("Analysis module", self.module.name),
            Fact("Compared", self._compared_text()),
            Fact("Basis", "Calculated from the stored results of this inspection"),
        ]
        return [FactGroup("Analysis", facts)]

    def _compared_text(self) -> str:
        chosen, total = len(self.model.targets), len(self.resolvers.resolvers)
        return f"{chosen} DNS servers" if chosen == total else f"{chosen} of {total} DNS servers"
