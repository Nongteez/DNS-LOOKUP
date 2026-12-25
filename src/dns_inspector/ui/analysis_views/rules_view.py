"""The view of every rule-based analysis module, built from the module's declaration."""

from __future__ import annotations

from dataclasses import replace

from PySide6.QtCore import QModelIndex, Qt, Signal
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QStackedWidget, QVBoxLayout, QWidget

from dns_inspector.analysis.base_analyzer import RuleAnalyzer
from dns_inspector.app import AppContext
from dns_inspector.core.clock import local_text, plural
from dns_inspector.models.analysis_result import AnalysisResult, AnalysisRow, AnalysisSession
from dns_inspector.models.inspection import InspectionSession
from dns_inspector.models.lookup_result import LookupResult
from dns_inspector.services.reports import AnalysisData, analysis_report
from dns_inspector.ui.actions import Notify
from dns_inspector.ui.analysis_views.base_view import ResultsView, checkable_menu
from dns_inspector.ui.analysis_views.rules_panel import RulesPanel
from dns_inspector.ui.components.basic import (
    Button,
    EmptyState,
    ignore_wheel,
    label,
)
from dns_inspector.ui.components.editor import LineEditor
from dns_inspector.ui.components.facts import Fact, FactGroup
from dns_inspector.ui.components.summary import Metric, SummaryCards
from dns_inspector.ui.components.table import DataTable
from dns_inspector.ui.dialogs.base import Dialog, show_error
from dns_inspector.ui.status_style import ANALYSIS_STYLE, analysis_parts
from dns_inspector.ui.table_models.list_model import ListColumn, ListFilter, ListModel
from dns_inspector.ui.text import tooltip
from dns_inspector.ui.themes.tokens import Space
from dns_inspector.workers.task import run_in_background

RESOLVER = 1  # column index


def _columns(module: RuleAnalyzer) -> list[ListColumn[AnalysisRow]]:
    def style(row: AnalysisRow) -> tuple[str, str]:
        return ANALYSIS_STYLE[row.analysis.status]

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
        ListColumn("Domain", 176, lambda r: r.lookup.domain_label),
        ListColumn("Requested DNS Resolver", 176, lambda r: r.lookup.target.label, token=muted),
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
    if module.uses_cname:
        columns.insert(3, ListColumn("CNAME", 170, lambda r: r.lookup.cname_text, token=muted))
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
        self.panel = RulesPanel(context, module)
        self.panel.apply_requested.connect(self.apply)
        self.panel.changed.connect(self._update_state)
        self._side = QStackedWidget()
        self._side.addWidget(self.panel)
        self._side.addWidget(self.details)

        self.model: ListModel[AnalysisRow] = ListModel(_columns(module))
        self.filter: ListFilter[AnalysisRow] = ListFilter(self.model)
        self._use_table(DataTable(self.filter, f"{module.name} results"))
        self.table.setSortingEnabled(True)
        self.table.horizontalHeader().setSortIndicator(-1, Qt.SortOrder.AscendingOrder)
        for index, column in enumerate(self.model.columns):
            self.table.setColumnWidth(index, column.width)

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
        what = "CNAME, IP or rule" if self.module.uses_cname else "IP or rule"
        row = self._toolbar(f"Search domain, {what}")
        self.status_actions = checkable_menu(
            self.filter_menu, [(s, s.label) for s in self.module.statuses], self._apply_filter
        )
        self.search.textChanged.connect(self._apply_filter)
        return row

    # -- content ---------------------------------------------------------------------

    def load(
        self, session: InspectionSession | None, results: list[LookupResult], *, live: bool
    ) -> None:
        super().load(session, results, live=live)
        self.clear_filters()
        compares = bool(session and session.dns.is_compare)
        self.table.setColumnHidden(RESOLVER, not compares)
        self.metrics.titles["Total Domains"].setText(
            "Total Lookups" if compares else "Total Domains"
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
            [f"{local_text(a.created_at)}  ·  {a.config_name}" for a in self.analyses]
        )
        found = next((a for a in self.analyses if a.id == chosen), None)
        self._show_analysis(found or (self.analyses[0] if self.analyses else None))

    def show_analysis(self, analysis_id: str) -> None:
        """Open a stored analysis and the configuration it came from."""
        self._reload(analysis_id)
        if self.analysis and self.session and self.panel.flush():
            self.panel.load(self.session.profile_id, self.analysis.config_id)

    def _show_analysis(self, analysis: AnalysisSession | None) -> None:
        self.close_details()
        self.analysis = analysis
        rows = self._context.analyses.rows(analysis, self.results) if analysis else []
        self._by_position = {r.lookup.position: r.analysis for r in rows}
        self.model.set_rows(rows)
        if analysis:
            self.analysis_box.setCurrentIndex(self.analyses.index(analysis))
            self.analysis_box.setToolTip(tooltip(self.analysis_box.currentText()))
            parts = analysis_parts(self.module, analysis)
            self.metrics.set_values(
                {"Total Domains": analysis.total} | {name: count for name, count, _ in parts},
                parts,
                analysis.total,
            )
        self._update_state()

    def refresh(self) -> None:
        """Called when a run ends and when the tab is opened."""
        if self.analysis is None:
            self._reload()
        else:
            self._update_state()

    def _update_state(self) -> None:
        """Buttons, notes and the empty state, from what is available now."""
        has_rules = any(check.rules for check in self.module.check(self.panel.values()).values())
        ready = bool(self.session) and not self.live and not self._applying
        self.panel.apply_button.setEnabled(ready and has_rules)
        self._body.setCurrentIndex(0 if self.analysis else 1)
        self.run_button.setVisible(self.session is None)
        title, text = self._empty_text(has_rules)
        self.empty.title.setText(title)
        self.empty.text.setText(text)
        stale = self.analysis is not None and self.analysis.values != self.panel.values()
        self.panel.set_stale(stale)
        self.metrics.setVisible(self.analysis is not None)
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
        if not has_rules:
            return "No reference rules yet", (
                f"{self.module.description} Enter the rules on the right, then choose "
                f"{self.module.action}."
            )
        return "Not analysed yet", (
            f"Choose {self.module.action} to compare {plural(len(self.results), 'stored result')} "
            "with your rules. No DNS query is sent."
        )

    # -- actions -----------------------------------------------------------------------

    def apply(self) -> None:
        if not self.session or self.live or self._applying or not self.panel.flush():
            return
        inspection_id = self.session.id
        config = replace(self.panel.current, values=self.panel.values())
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
            self, lambda: self._context.analyses.apply(inspection_id, config), done, failed
        )

    def show_rules(self) -> None:
        """The snapshot of the rules, which can differ from today's configuration."""
        if not self.analysis:
            return
        analysis = self.analysis
        dialog = Dialog(
            self,
            "Rules used by this analysis",
            f"{analysis.config_name}, applied {local_text(analysis.created_at)}",
            width=560,
        )
        for field in self.module.fields:
            dialog.body.addWidget(label(field.label, "strong"))
            text = analysis.values.get(field.key, "")
            if field.kind.is_rules:
                view = LineEditor(field.label, "None")
                view.setPlainText(text)
                view.setReadOnly(True)
                dialog.body.addWidget(view)
            else:
                dialog.body.addWidget(label(text or "Not recorded", "secondary", wrap=True))
        dialog.add_button("Save as Configuration…", on_click=lambda: dialog.done(2))
        dialog.add_button("Close", "primary", default=True)
        if dialog.exec() == 2 and self.session:
            name = self._context.analyses.free_name(
                self.module.id, self.session.profile_id, analysis.config_name
            )
            self.panel.create(dict(analysis.values), name)

    def _show_details(self, on: bool) -> None:
        self._side.setCurrentWidget(self.details if on else self.panel)

    # -- rows --------------------------------------------------------------------------

    def analysis_of(self, result: LookupResult) -> AnalysisResult | None:
        return self._by_position.get(result.position)

    def details_facts(self) -> list[FactGroup]:
        if not self.analysis or not self.session:
            return []
        used, checks = self.analysis, self.module.check(self.analysis.values)
        facts = [
            Fact("Analysis module", self.module.name),
            Fact("Analysed", local_text(used.created_at)),
            Fact("Configuration", used.config_name),
            Fact("Reference rules", f"{sum(len(check.rules) for check in checks.values()):,}"),
        ]
        for field in self.module.fields:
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
        chosen = {s for s, action in self.status_actions.items() if action.isChecked()}
        needle = self.search.text().strip().casefold()

        def accepts(row: AnalysisRow) -> bool:
            if chosen and row.analysis.status not in chosen:
                return False
            texts = [*row.lookup.search_text]
            texts += [t for m in row.analysis.matches for t in (m.rule or "", m.label)]
            return not needle or any(needle in t.casefold() for t in texts)

        self.filter.set_filter(accepts if chosen or needle else None)
        text = "Filter"
        if chosen:
            text = next(iter(chosen)).label if len(chosen) == 1 else f"{len(chosen)} statuses"
        self.status_button.setText(text)
        self.update_shown()

    def clear_filters(self) -> None:
        self.search.clear()
        for action in self.status_actions.values():
            action.setChecked(False)

    def report(self, *, filtered: bool):
        if not self.session or not self.analysis:
            return None
        rows = self.filter.visible_rows() if filtered else list(self.model.rows)
        session, scope = self.session, self._scope(filtered=filtered)
        data = AnalysisData(self.analysis, rows)
        return lambda: analysis_report(session, data, scope)
