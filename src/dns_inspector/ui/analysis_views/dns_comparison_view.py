"""One row per domain, one column per resolver. Calculated from the stored lookups."""

from __future__ import annotations

from PySide6.QtCore import QModelIndex, Signal
from PySide6.QtGui import QAction, QActionGroup
from PySide6.QtWidgets import QStackedLayout, QVBoxLayout, QWidget

from dns_inspector.analysis.dns_comparison import (
    Difference,
    DomainComparison,
    ResolverComparison,
    compare_resolvers,
)
from dns_inspector.app import AppContext
from dns_inspector.models.inspection import InspectionSession
from dns_inspector.models.lookup_result import LookupResult
from dns_inspector.services.reports import comparison_report
from dns_inspector.ui.actions import Notify
from dns_inspector.ui.analysis_views.base_view import ResultsView
from dns_inspector.ui.components.basic import Button, EmptyState, label
from dns_inspector.ui.components.facts import Fact, FactGroup
from dns_inspector.ui.components.summary import Metric, SummaryCards
from dns_inspector.ui.components.table import DataTable
from dns_inspector.ui.table_models.comparison_model import (
    DIFFERENCES,
    DOMAIN,
    FIRST_TARGET,
    ComparisonFilter,
    ComparisonModel,
)
from dns_inspector.ui.themes.tokens import Space

ALL, ANY = "All domains", "Any difference"


class DnsComparisonView(ResultsView):
    configure_requested = Signal()

    def __init__(self, context: AppContext, notify: Notify, module: ResolverComparison) -> None:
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
                Metric("DNS Resolvers", "server"),
                Metric("Same Answer", "circle-check", "success"),
                Metric("With Differences", "git-compare-arrows", "warning"),
                Metric("Not Comparable", "circle-minus", "neutral"),
            ]
        )
        layout.addWidget(self.metrics)
        layout.addLayout(self._toolbar("Search domain, IP or CNAME"))
        self.difference_group = QActionGroup(self)
        for name in (ALL, ANY, *Difference):
            action = QAction(name, self.difference_group)
            action.setCheckable(True)
        self.filter_menu.addActions(self.difference_group.actions())
        self.difference_group.triggered.connect(self._difference_changed)
        self.model = ComparisonModel()
        self.filter = ComparisonFilter(self.model)
        self._use_table(DataTable(self.filter, module.name))
        self.search.textChanged.connect(self._search_changed)
        layout.addWidget(self._split(self._table_and_empty_state(), self.details), 1)
        self.details.hide()
        layout.addWidget(label(module.note, "caption", wrap=True))
        self._pages.addWidget(content)
        self.empty = EmptyState(
            module.icon,
            "Several DNS resolvers are needed",
            "",
            Button("Open Configuration", on_click=self.configure_requested.emit),
        )
        self._pages.addWidget(self.empty)

    def load(
        self, session: InspectionSession | None, results: list[LookupResult], *, live: bool
    ) -> None:
        super().load(session, results, live=live)
        self.clear_filters()
        compares = bool(session and len(session.dns.targets) >= self.module.min_resolvers)
        self._pages.setCurrentIndex(0 if compares else 1)
        asked = f"This inspection asked only {session.dns.targets[0].label}. " if session else ""
        self.empty.text.setText(
            f"{asked}Choose Compare under DNS resolver in the configuration, select at least "
            f"{self.module.min_resolvers} resolvers and run NSLookup."
        )
        self.refresh()

    def refresh(self) -> None:
        if not self.session or len(self.session.dns.targets) < self.module.min_resolvers:
            self.model.set_rows([], [])
            return
        targets = self.session.dns.targets
        fresh = targets != self.model.targets
        rows = compare_resolvers(self.results, targets)
        self.model.set_rows(rows, targets)
        if fresh:
            for index in range(self.model.columnCount()):
                width = {DOMAIN: 210, DIFFERENCES: 250}.get(index, 190)
                self.table.setColumnWidth(index, width)
        different = sum(bool(r.differences) for r in rows)
        same = sum(not r.differences and r.answered == len(targets) for r in rows)
        rest = len(rows) - different - same
        self.metrics.set_values(
            {
                "Total Domains": len(rows),
                "DNS Resolvers": len(targets),
                "Same Answer": same,
                "With Differences": different,
                "Not Comparable": rest,
            },
            [
                ("Same Answer", same, "success"),
                ("With Differences", different, "warning"),
                ("Not Comparable", rest, "neutral"),
            ],
            len(rows),
        )
        self.update_shown()

    def lookup_at(self, index: QModelIndex) -> LookupResult | None:
        if not index.isValid():
            return None
        row = self.filter.row_at(index.row())
        if index.column() >= FIRST_TARGET:
            return row.results[index.column() - FIRST_TARGET]
        return row.first

    def row_lookups(self, row: int) -> list[LookupResult]:
        return [r for r in self.filter.row_at(row).results if r]

    def visible_count(self) -> tuple[int, int, bool]:
        return self.filter.rowCount(), self.model.rowCount(), self.filter.is_active

    def report(self, *, filtered: bool):
        if not self.session or not self.model.rows:
            return None
        rows: list[DomainComparison] = (
            self.filter.visible_rows() if filtered else list(self.model.rows)
        )
        session, scope = self.session, self._scope(filtered=filtered)
        return lambda: comparison_report(session, rows, scope)

    def _search_changed(self, text: str) -> None:
        self.filter.set_search(text)
        self.update_shown()

    def _difference_changed(self, action: QAction) -> None:
        name = action.text()
        kind = None if name in (ALL, ANY) else Difference(name)
        self.filter.set_difference(name != ALL, kind)
        self.status_button.setText("Filter" if name == ALL else name)
        self.update_shown()

    def details_facts(self) -> list[FactGroup]:
        if self._pages.currentIndex():
            return []
        facts = [
            Fact("Analysis module", self.module.name),
            Fact("Compared", f"{len(self.model.targets)} DNS servers"),
            Fact("Basis", "Calculated from the stored results of this inspection"),
        ]
        return [FactGroup("Analysis", facts)]

    def clear_filters(self) -> None:
        self.search.clear()
        self.difference_group.actions()[0].trigger()
