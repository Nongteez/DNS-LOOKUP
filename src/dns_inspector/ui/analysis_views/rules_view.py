"""The view of every rule-based analysis module, built from the module's declaration."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QModelIndex, Qt, Signal
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QStackedWidget, QVBoxLayout, QWidget

from dns_inspector.analysis.base_analyzer import RuleAnalyzer
from dns_inspector.analysis.provider_statistics import domain_statistics, is_not_used
from dns_inspector.analysis.providers import NOT_USED, ProviderMatch, find_providers
from dns_inspector.analysis.result_filter import ResultFilter
from dns_inspector.app import AppContext
from dns_inspector.core.clock import local_text, plural
from dns_inspector.models.analysis_result import (
    AnalysisResult,
    AnalysisRow,
    AnalysisSession,
    Reference,
)
from dns_inspector.models.inspection import InspectionSession
from dns_inspector.models.lookup_result import LookupResult
from dns_inspector.services.reports import AnalysisData, analysis_report
from dns_inspector.ui.actions import Notify
from dns_inspector.ui.analysis_views.base_view import ResultsView
from dns_inspector.ui.analysis_views.providers_panel import ProvidersPanel
from dns_inspector.ui.analysis_views.rules_panel import RulesPanel
from dns_inspector.ui.components.basic import (
    Button,
    EmptyState,
    ignore_wheel,
    label,
)
from dns_inspector.ui.components.editor import LineEditor
from dns_inspector.ui.components.facts import Fact, FactGroup
from dns_inspector.ui.components.filter_panel import FilterPanel
from dns_inspector.ui.components.provider_breakdown import ProviderBreakdown
from dns_inspector.ui.components.provider_logo import LogoCells, provider_tooltip
from dns_inspector.ui.components.summary import Metric, SummaryCards
from dns_inspector.ui.components.table import DataTable
from dns_inspector.ui.dialogs.base import Dialog, show_error
from dns_inspector.ui.status_style import ANALYSIS_STYLE, analysis_parts
from dns_inspector.ui.table_models.list_model import ListColumn, ListFilter, ListModel
from dns_inspector.ui.text import button_text, tooltip
from dns_inspector.ui.themes.tokens import Space
from dns_inspector.workers.task import run_in_background

PROVIDER, RESOLVER = "Provider", "Requested DNS Resolver"  # column titles

type Providers = Callable[[AnalysisRow], list[ProviderMatch]]
type Test = Callable[[AnalysisRow], bool]


def _columns(
    module: RuleAnalyzer, providers: Providers, not_used: Test
) -> list[ListColumn[AnalysisRow]]:
    def style(row: AnalysisRow) -> tuple[str, str]:
        return ANALYSIS_STYLE[row.analysis.status]

    def provider_text(row: AnalysisRow) -> str:
        return NOT_USED if not_used(row) else ", ".join(p.name for p in providers(row))

    def provider_tip(row: AnalysisRow) -> str:
        if not_used(row):
            return "Not used: the DNS answer matches none of the selected providers"
        return provider_tooltip(providers(row))

    def muted(_: AnalysisRow) -> str:
        return "text_secondary"

    def count(title: str, *, matched: bool) -> ListColumn[AnalysisRow]:
        return ListColumn(
            title,
            124 if matched else 142,
            lambda r: str(r.analysis.count_ips(matched=matched)),
            token=muted,
            sort=lambda r: r.analysis.count_ips(matched=matched),
        )

    columns = [
        ListColumn("Domain", 160 if module.provider_ids else 176, lambda r: r.lookup.domain_label),
        ListColumn(RESOLVER, 176, lambda r: r.lookup.target.label, token=muted),
        ListColumn(
            "Analysis Status", 146, lambda r: r.analysis.status.label, style, lambda r: style(r)[1]
        ),
        ListColumn("Resolved IP Addresses", 156, lambda r: ", ".join(r.lookup.ips)),
        ListColumn(
            module.match_title, 130, lambda r: ", ".join(r.analysis.matched_rules), token=muted
        ),
        count("Matched IP Count", matched=True),
        count("Unmatched IP Count", matched=False),
        ListColumn("DNS Status", 120, lambda r: r.lookup.dns_status.label, token=muted),
        ListColumn("", 44, lambda _: "", lambda _: ("ellipsis", "text_muted")),
    ]
    if module.provider_ids:
        columns.insert(
            1,
            ListColumn(
                PROVIDER,
                # Three logos, or two and a number. Names need room after four logos.
                200 if module.by_provider else 96,
                provider_text,
                logos=providers,
                tip=provider_tip,
            ),
        )
    if module.uses_cname:
        columns.insert(4, ListColumn("CNAME", 170, lambda r: r.lookup.cname_text, token=muted))
    return columns


class RulesView(ResultsView):
    run_requested = Signal()
    analysed = Signal()

    def __init__(self, context: AppContext, notify: Notify, module: RuleAnalyzer) -> None:
        super().__init__(context, notify)
        self.module = module
        self.analysis: AnalysisSession | None = None
        self.analyses: list[AnalysisSession] = []
        self._by_position: dict[int, AnalysisResult] = {}
        self._providers: dict[int, list[ProviderMatch]] = {}
        self._options = ResultFilter(module)
        self._applying = False
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(Space.MD)
        self.context_bar = self._analysis_bar()  # the page shows it in the status row
        self.metrics = SummaryCards(
            [
                Metric("Total Domains", "globe"),
                *(Metric(s.label, *ANALYSIS_STYLE[s]) for s in module.statuses),
            ]
        )
        layout.addWidget(self.metrics)
        self.breakdown = ProviderBreakdown(self.images)
        self.breakdown.setVisible(False)
        layout.addWidget(self.breakdown)
        kind = ProvidersPanel if module.by_provider else RulesPanel
        self.panel: ProvidersPanel | RulesPanel = kind(context, module, self.images)
        self.panel.apply_requested.connect(self.apply)
        self.panel.changed.connect(self._update_state)
        self._side = QStackedWidget()
        self._side.addWidget(self.panel)
        self._side.addWidget(self.details)

        self.model: ListModel[AnalysisRow] = ListModel(
            _columns(module, self._providers_in, self._not_used)
        )
        self.filter: ListFilter[AnalysisRow] = ListFilter(self.model)
        self._use_table(DataTable(self.filter, f"{module.name} results"))
        self.table.setSortingEnabled(True)
        self.table.horizontalHeader().setSortIndicator(-1, Qt.SortOrder.AscendingOrder)
        for index, column in enumerate(self.model.columns):
            self.table.setColumnWidth(index, column.width)
            if column.logos:
                cells = LogoCells(self.table, self.images, names=module.by_provider)
                self.table.setItemDelegateForColumn(index, cells)

        self.run_button = Button("Run NSLookup", "play", on_click=self.run_requested.emit)
        self.empty = EmptyState(module.icon, "", "", self.run_button)
        content = QWidget()
        column = QVBoxLayout(content)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(Space.MD)
        column.addLayout(self._filter_row())
        column.addWidget(self._table_and_empty_state(), 1)
        column.addWidget(label(module.note, "caption", wrap=True))
        self._body = QStackedWidget()
        self._body.addWidget(content)
        self._body.addWidget(self.empty)
        layout.addWidget(self._split(self._body, self._side), 1)

    def _analysis_bar(self) -> QWidget:
        bar = QWidget()
        row = QHBoxLayout(bar)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(Space.SM)
        row.addWidget(label("Analysis", "muted"))
        self.analysis_box = QComboBox()
        self.analysis_box.setAccessibleName("Saved analysis of this inspection")
        self.analysis_box.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.analysis_box.setMinimumContentsLength(16)
        ignore_wheel(self.analysis_box)
        self.analysis_box.activated.connect(lambda i: self._show_analysis(self.analyses[i]))
        self.analysis_box.setMaximumWidth(330)
        row.addWidget(self.analysis_box, 100)  # up to its maximum before the empty space grows
        self.rules_button = Button(
            "Rules Used", "eye", "ghost", tooltip="Show the rules of this analysis",
            on_click=self.show_rules,
        )  # fmt: skip
        row.addWidget(self.rules_button)
        row.addStretch(1)
        return bar

    def _filter_row(self) -> QHBoxLayout:
        what = "provider, CNAME, IP or rule" if self.module.uses_cname else "IP or rule"
        row = self._toolbar(f"Search domain, {what}")
        self.filters = FilterPanel(self.filter_menu, self.images)
        self.filters.show_categories(self._options.categories)
        self.filters.changed.connect(self._apply_filter)
        self.search.textChanged.connect(self._apply_filter)
        return row

    # -- content ---------------------------------------------------------------------

    def load(
        self, session: InspectionSession | None, results: list[LookupResult], *, live: bool
    ) -> None:
        super().load(session, results, live=live)
        self.clear_filters()
        compares = bool(session and session.dns.is_compare)
        resolver = next(i for i, c in enumerate(self.model.columns) if c.title == RESOLVER)
        self.table.setColumnHidden(resolver, not compares)
        self.metrics.titles["Total Domains"].setText(
            "Total Lookups" if compares and not self.module.by_provider else "Total Domains"
        )
        self._reload()

    def open_profile(self, profile_id: str) -> None:
        self.panel.load(profile_id)

    def _reload(self, chosen: str = "") -> None:
        self.analyses = []
        if self.session and not self.live:
            service = self._context.analyses
            self.analyses = service.list(self.session.id, module_id=self.module.id)
        self.analysis_box.clear()
        self.analysis_box.addItems(
            [f"{local_text(a.created_at)}  ·  {a.title}" for a in self.analyses]
        )
        found = next((a for a in self.analyses if a.id == chosen), None)
        self._show_analysis(found or (self.analyses[0] if self.analyses else None))

    def show_analysis(self, analysis_id: str) -> None:
        """Open a stored analysis and the configuration it came from."""
        self._reload(analysis_id)
        if self.analysis and self.session and self.panel.flush():
            self._load_references()

    def _load_references(self) -> None:
        """Select the references of the shown analysis, as far as they still exist."""
        if self.analysis and self.session:
            self.panel.load_analysis(self.session.profile_id, self.analysis)

    def _show_analysis(self, analysis: AnalysisSession | None) -> None:
        self.close_details()
        self.analysis = analysis
        rows = self._context.analyses.rows(analysis, self.results) if analysis else []
        self._by_position = {r.lookup.position: r.analysis for r in rows}
        self._providers = {
            position: find_providers(self.module, analysis, found)
            for position, found in self._by_position.items()
            if analysis
        }
        # The old filter does not know the new rows.
        self.filter.set_filter(None)
        self._options = ResultFilter(
            self.module, analysis, rows, self._providers_in, self._not_used
        )
        self.model.set_rows(rows)
        self.filters.show_categories(self._options.categories)
        self._apply_filter()
        if analysis:
            self.analysis_box.setCurrentIndex(self.analyses.index(analysis))
            self.analysis_box.setToolTip(tooltip(self.analysis_box.currentText()))
            total, counts = analysis.total, analysis.counts
            if self.module.by_provider:
                statistics = domain_statistics(self.module, analysis, rows)
                total, counts = statistics.total, statistics.counts
                self.breakdown.show_counts(statistics.providers)
            parts = analysis_parts(self.module, counts)
            self.metrics.set_values(
                {"Total Domains": total} | {name: count for name, count, _ in parts},
                parts,
                total,
            )
        self._update_state()

    def refresh(self) -> None:
        """Called when a run ends and when the tab is opened."""
        if not self.live:
            self.panel.sync()
        if self.analysis is None:
            self._reload()
        else:
            self._update_state()

    def _update_state(self) -> None:
        """Buttons, notes and the empty state, from what is available now."""
        has_rules = any(
            check.rules
            for reference in self.panel.references()
            for check in self.module.check(reference.values).values()
        )
        ready = bool(self.session) and not self.live and not self._applying
        self.panel.apply_button.setEnabled(ready and has_rules)
        self._body.setCurrentIndex(0 if self.analysis else 1)
        self.run_button.setVisible(self.session is None)
        title, text = self._empty_text(has_rules)
        self.empty.title.setText(title)
        self.empty.text.setText(text)
        stale = self.analysis is not None and not self.analysis.has_rules_of(
            self.panel.references()
        )
        self.panel.set_stale(stale)
        self.metrics.setVisible(self.analysis is not None)
        self.breakdown.setVisible(self.analysis is not None and bool(self.breakdown.chips))
        self.context_bar.setVisible(self.analysis is not None)
        if self.analysis:
            self.update_shown()

    def _empty_text(self, has_rules: bool) -> tuple[str, str]:
        if self.session is None:
            return "No DNS results yet", (
                "Run NSLookup first. The analysis then works with the stored results."
            )
        if self.live:
            return "Lookups are still running", (
                "The analysis is available when the inspection is finished."
            )
        if not has_rules and self.module.by_provider:
            return "No provider selected", (
                f"{self.module.description} Select one or more on the right, then choose "
                f"{self.module.action}."
            )
        if not has_rules:
            how = "Enter the rules on the right"
            if self.module.provider_ids:
                how = "Choose a reference or enter rules on the right"
            return "No reference rules yet", (
                f"{self.module.description} {how}, then choose {self.module.action}."
            )
        return "Not analysed yet", (
            f"Choose {self.module.action} to compare {plural(len(self.results), 'stored result')} "
            "with your rules. No DNS query is sent."
        )

    # -- actions -----------------------------------------------------------------------

    def apply(self) -> None:
        if not self.session or self.live or self._applying or not self.panel.prepare():
            return
        inspection_id = self.session.id
        if not (selection := self.panel.selection()):
            return
        config, *more = selection
        self._applying = True
        self._update_state()

        def done(session: AnalysisSession) -> None:
            self._applying = False
            if self.session and self.session.id == inspection_id:
                self._reload(session.id)
            else:
                self._update_state()
            self.analysed.emit()

        def failed(message: str) -> None:
            self._applying = False
            self._update_state()
            show_error(self, message, "The analysis cannot start")

        run_in_background(
            self, lambda: self._context.analyses.apply(inspection_id, config, more), done, failed
        )

    def show_rules(self) -> None:
        """The snapshot of the rules, which can differ from today's configuration."""
        if not self.analysis:
            return
        analysis = self.analysis
        dialog = Dialog(
            self,
            "Rules used by this analysis",
            f"{analysis.title}, applied {local_text(analysis.created_at)}",
            width=560,
        )
        several = self.module.by_provider and bool(analysis.more)
        for field in () if several else self.module.fields:
            dialog.body.addWidget(label(field.label, "strong"))
            text = analysis.values.get(field.key, "")
            if field.kind.is_rules:
                view = LineEditor(field.label, "None")
                view.setPlainText(text)
                view.setReadOnly(True)
                dialog.body.addWidget(view)
            else:
                dialog.body.addWidget(label(text or "Not recorded", "secondary", wrap=True))
        if several:
            view = LineEditor("Rules by provider", "None")
            view.setPlainText("\n\n".join(map(self._reference_text, analysis.all_references)))
            view.setReadOnly(True)
            view.setMinimumHeight(320)
            dialog.body.addWidget(view)
        elif analysis.more:
            dialog.body.addWidget(label("Also compared with", "strong"))
            view = LineEditor("Also compared with", "None")
            view.setPlainText("\n\n".join(map(self._reference_text, analysis.more)))
            view.setReadOnly(True)
            dialog.body.addWidget(view)
        if not several:
            dialog.add_button("Save as Configuration…", on_click=lambda: dialog.done(2))
        dialog.add_button("Close", "primary", default=True)
        if dialog.exec() == 2 and self.session:
            name = self._context.analyses.free_name(
                self.module.id, self.session.profile_id, analysis.config_name
            )
            self.panel.create(dict(analysis.values), name)

    def _reference_text(self, reference: Reference) -> str:
        lines = [f"# {reference.name}"]
        for field in self.module.fields:
            if text := reference.values.get(field.key, "").strip():
                lines.append(text if field.kind.is_rules else f"# {field.label}: {text}")
        return "\n".join(lines)

    def _show_details(self, on: bool) -> None:
        self._side.setCurrentWidget(self.details if on else self.panel)

    # -- rows --------------------------------------------------------------------------

    def analysis_of(self, result: LookupResult) -> AnalysisResult | None:
        return self._by_position.get(result.position)

    def providers_of(self, result: LookupResult) -> list[ProviderMatch]:
        return self._providers.get(result.position, [])

    def _providers_in(self, row: AnalysisRow) -> list[ProviderMatch]:
        return self.providers_of(row.lookup)

    def _not_used(self, row: AnalysisRow) -> bool:
        return bool(self.analysis) and is_not_used(self.module, self.analysis, row)

    def details_facts(self) -> list[FactGroup]:
        if not self.analysis or not self.session:
            return []
        used = self.analysis
        rules = sum(
            len(check.rules)
            for reference in used.all_references
            for check in self.module.check(reference.values).values()
        )
        facts = [
            Fact("Analysis module", self.module.name),
            Fact("Analysed", local_text(used.created_at)),
            Fact("Configuration", used.title),
            Fact("Reference rules", f"{rules:,}"),
        ]
        if self.module.by_provider:
            facts[2] = Fact("Providers", "\n".join(r.name for r in used.all_references))
        for field in () if used.more else self.module.fields:
            if not field.kind.is_rules and (text := used.values.get(field.key, "").strip()):
                facts.append(Fact(field.label, text))
        facts.append(Fact("Based on inspection", local_text(self.session.started_at)))
        return [FactGroup("Analysis", facts)]

    def lookup_at(self, index: QModelIndex) -> LookupResult | None:
        return self.filter.row_at(index.row()).lookup if index.isValid() else None

    def row_lookups(self, row: int) -> list[LookupResult]:
        return [self.filter.row_at(row).lookup]

    def visible_count(self) -> tuple[int, int, bool]:
        return self.filter.rowCount(), self.model.rowCount(), self.filter.is_active

    def _apply_filter(self) -> None:
        chosen, options = self.filters.chosen(), self._options
        needle = self.search.text().strip().casefold()

        def accepts(row: AnalysisRow) -> bool:
            if not options.accepts(row, chosen):
                return False
            texts = [*row.lookup.search_text]
            texts += [t for m in row.analysis.matches for t in (m.rule or "", m.label)]
            texts += [p.name for p in self._providers_in(row)]
            texts += [NOT_USED] if self._not_used(row) else []
            return not needle or any(needle in t.casefold() for t in texts)

        self.filter.set_filter(accepts if chosen or needle else None)
        self.status_button.setText(button_text(self.filters.summary()))
        self.update_shown()

    def clear_filters(self) -> None:
        self.search.clear()
        self.filters.clear()

    def report(self, *, filtered: bool):
        if not self.session or not self.analysis:
            return None
        rows = self.filter.visible_rows() if filtered else list(self.model.rows)
        session, scope = self.session, self._scope(filtered=filtered)
        data = AnalysisData(self.analysis, rows)
        return lambda: analysis_report(session, data, scope)
