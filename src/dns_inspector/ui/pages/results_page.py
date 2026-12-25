"""Workspace tab: DNS results and the analyses of them, one secondary tab per module."""

from __future__ import annotations

import time

from PySide6.QtCore import QTimer, Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QProgressBar,
    QStackedLayout,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from dns_inspector.analysis.base_analyzer import AnalysisModule, RuleAnalyzer
from dns_inspector.analysis.dns_comparison import ResolverComparison
from dns_inspector.analysis.registry import MODULES
from dns_inspector.analysis.side_by_side import DnsComparison
from dns_inspector.app import AppContext
from dns_inspector.core.clock import duration_text, plural
from dns_inspector.models.analysis_result import AnalysisSession
from dns_inspector.models.inspection import InspectionSession
from dns_inspector.models.lookup_result import LookupResult
from dns_inspector.ui.actions import Notify
from dns_inspector.ui.analysis_views.base_view import ResultsView
from dns_inspector.ui.analysis_views.dns_comparison_view import DnsComparisonView
from dns_inspector.ui.analysis_views.dns_results_view import DnsResultsView
from dns_inspector.ui.analysis_views.rules_view import RulesView
from dns_inspector.ui.analysis_views.side_by_side_view import SideBySideView
from dns_inspector.ui.components.basic import (
    Button,
    ElidedLabel,
    EmptyState,
    TabBar,
    label,
    panel,
)
from dns_inspector.ui.components.inspection_status import DetailsPopover, InspectionStatusRow
from dns_inspector.ui.inspection_facts import inspection_facts
from dns_inspector.ui.status_style import inspection_status
from dns_inspector.ui.themes.tokens import Space
from dns_inspector.workers.worker_manager import RunState

DNS_RESULTS = 0  # the analysis modules follow in the order of the registry


class ResultsPage(QWidget):
    retry_requested = Signal(list)  # result positions
    run_requested = Signal()
    configure_requested = Signal()
    analysed = Signal()

    def __init__(self, context: AppContext, notify: Notify) -> None:
        super().__init__()
        self._context = context
        self._notify = notify
        self.session: InspectionSession | None = None
        self.results: list[LookupResult] = []
        self._live = False
        self._active_since: float | None = None
        self._active_total = 0.0
        self._done_at_start = 0

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(Space.MD)
        self.tabs = TabBar(
            [("DNS Results", "globe"), *((m.name, m.icon) for m in MODULES)], secondary=True
        )
        self.tabs.changed.connect(self.show_view)
        layout.addWidget(self.tabs)
        self.status_row = InspectionStatusRow()
        self.status_row.details_requested.connect(self.show_inspection_details)
        layout.addWidget(self.status_row)
        layout.addWidget(self._progress_panel())

        self._pages = QStackedWidget()
        self.dns = DnsResultsView(context, notify)
        dns_page = QWidget()
        self._dns_stack = QStackedLayout(dns_page)
        self._dns_stack.addWidget(self.dns)
        self._dns_stack.addWidget(
            EmptyState(
                "network",
                "No results yet",
                "Run NSLookup to look up every domain. The answers are stored, so you can analyse "
                "them as often as you like without another lookup.",
                Button("Run NSLookup", "play", on_click=self.run_requested.emit),
            )
        )
        self._pages.addWidget(dns_page)
        self.dns.retry_requested.connect(self.retry_requested)
        self.views: list[ResultsView] = [self.dns]
        # Built when first opened: the window starts faster and has less to restyle.
        self._by_module: dict[str, ResultsView] = {}
        self._extras: dict[str, QWidget] = {}  # controls of a view in the status row
        self._profile_id = ""
        layout.addWidget(self._pages, 1)

        # Results can arrive faster than a person can read, so totals are batched.
        self._tick = QTimer(self, interval=250)
        self._tick.timeout.connect(self._update_live)
        controller = context.inspections
        controller.result_changed.connect(self._on_result)
        controller.state_changed.connect(self._on_state)
        controller.finished.connect(self._on_finished)
        self.show_view(DNS_RESULTS)
        self.show_empty()

    def view_of(self, module_id: str) -> ResultsView:
        if module_id not in self._by_module:
            view = self._create_view(next(m for m in MODULES if m.id == module_id))
            view.retry_requested.connect(self.retry_requested)
            if isinstance(view, RulesView):
                view.open_profile(self._profile_id)
            view.load(self.session, self.results, live=self._live)
            self._by_module[module_id] = view
            self.views.append(view)
            self._pages.addWidget(view)
        return self._by_module[module_id]

    def _create_view(self, module: AnalysisModule) -> ResultsView:
        if isinstance(module, RuleAnalyzer):
            view = RulesView(self._context, self._notify, module)
            view.run_requested.connect(self.run_requested)
            view.analysed.connect(self.analysed)
            holder = QWidget()
            box = QHBoxLayout(holder)
            box.setContentsMargins(0, 0, 0, 0)
            box.addWidget(view.context_bar)
            holder.hide()
            self.status_row.add_extra(holder)
            self._extras[module.id] = holder
            return view
        if isinstance(module, ResolverComparison):
            view = DnsComparisonView(self._context, self._notify, module)
            view.configure_requested.connect(self.configure_requested)
            return view
        if isinstance(module, DnsComparison):
            view = SideBySideView(self._context, self._notify, module)
            view.configure_requested.connect(self.configure_requested)
            return view
        raise TypeError(f"No view for the analysis module {module.id}")

    def _progress_panel(self) -> QWidget:
        self.progress_panel, box = panel()
        box.setContentsMargins(Space.LG, Space.MD, Space.LG, Space.MD)
        top = QHBoxLayout()
        self.progress_state = label("", "strong")
        self.progress_domain = ElidedLabel("", "secondary")
        self.progress_time = label("", "secondary")
        top.addWidget(self.progress_state)
        top.addWidget(self.progress_domain, 1)
        top.addWidget(self.progress_time)
        box.addLayout(top)
        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        self.progress.setAccessibleName("Inspection progress")
        box.addWidget(self.progress)
        self.progress_panel.hide()
        return self.progress_panel

    # -- navigation ----------------------------------------------------------------

    @property
    def current_view(self) -> ResultsView:
        shown = self._pages.currentWidget()
        return shown if isinstance(shown, ResultsView) else self.dns

    def show_view(self, index: int) -> None:
        """Switch the tab. This reads stored results only; nothing is looked up."""
        self.flush()
        self.tabs.select(index)
        if index == DNS_RESULTS:
            self._pages.setCurrentIndex(DNS_RESULTS)
        else:
            self._pages.setCurrentWidget(self.view_of(MODULES[index - 1].id))
        shown = MODULES[index - 1].id if index != DNS_RESULTS else ""
        for module_id, extra in self._extras.items():
            extra.setVisible(module_id == shown)
        self.current_view.refresh()

    def show_inspection_details(self) -> None:
        if not self.session:
            return
        groups = [*self.current_view.details_facts(), *inspection_facts(self.session, self.results)]
        popover = DetailsPopover(self, "Inspection Details", groups)
        popover.copied.connect(self._notify)
        popover.open_below(self.status_row.details_button)

    def show_module(self, module_id: str) -> None:
        self.show_view([m.id for m in MODULES].index(module_id) + 1)

    def focus_search(self) -> None:
        self.current_view.search.setFocus()

    def close_details(self) -> None:
        self.current_view.close_details()

    # -- analysis configurations -----------------------------------------------------

    @property
    def rule_views(self) -> list[RulesView]:
        return [v for v in self.views if isinstance(v, RulesView)]

    def open_profile(self, profile_id: str) -> None:
        self._profile_id = profile_id
        for view in self.rule_views:
            view.open_profile(profile_id)

    def flush(self) -> bool:
        return all([view.panel.flush() for view in self.rule_views])

    def unsaved_references(self) -> list[str]:
        """Names of the reference profiles and presets with changes that were not saved."""
        found = [name for view in self.rule_views for name in view.panel.unsaved_names()]
        return list(dict.fromkeys(found))

    def discard(self) -> None:
        for view in self.rule_views:
            view.panel.discard()
            view.panel.forget_drafts()

    # -- loading -------------------------------------------------------------------

    def show_empty(self) -> None:
        self._tick.stop()
        self.progress_panel.hide()
        self._load(None, [], live=False)
        self.show_view(DNS_RESULTS)

    def show_session(
        self, session: InspectionSession, analysis: AnalysisSession | None = None
    ) -> None:
        """Show a stored session, or the running one when it has the same id."""
        controller = self._context.inspections
        running = controller.session
        live = bool(running and running.id == session.id)
        if live:
            results = list(controller.results)
        else:
            session = self._context.history.get(session.id)  # lists hold no domain snapshot
            results = self._context.history.results(session.id)
        self._load(session, results, live=live)
        if live:
            self._start_live()
        else:
            self._tick.stop()
            self.progress_panel.hide()
        # A stored analysis of a module that no longer exists has no view.
        known = analysis and any(m.id == analysis.module_id for m in MODULES)
        view = self.view_of(analysis.module_id) if analysis and known else None
        if analysis and isinstance(view, RulesView):
            view.show_analysis(analysis.id)
            self.show_module(analysis.module_id)
        else:
            self.show_view(DNS_RESULTS)

    def _load(
        self, session: InspectionSession | None, results: list[LookupResult], *, live: bool
    ) -> None:
        self.session, self.results, self._live = session, results, live
        self._dns_stack.setCurrentIndex(0 if session else 1)
        self.status_row.setVisible(session is not None)
        for view in self.views:
            view.load(session, results, live=live)
        self._update_context()

    def _start_live(self) -> None:
        self._active_total = 0.0
        paused = self._context.inspections.state is RunState.PAUSED
        self._active_since = None if paused else time.monotonic()
        self._done_at_start = sum(r.is_final for r in self.results)
        self.progress_panel.show()
        self._tick.start()
        self._update_live()

    # -- live updates ----------------------------------------------------------------

    def _on_result(self, session_id: str, result: LookupResult) -> None:
        if self.session and self.session.id == session_id:
            self.results[result.position] = result
            for view in self.views:
                view.update_result(result)

    def _on_state(self, state: RunState) -> None:
        if not self._live:
            return
        now = time.monotonic()
        if state is RunState.PAUSED and self._active_since is not None:
            self._active_total += now - self._active_since
            self._active_since = None
        elif state is RunState.RUNNING and self._active_since is None:
            self._active_since = now
        self._update_live()

    def _on_finished(self, session: InspectionSession) -> None:
        if self.session and self.session.id == session.id:
            self._live = False
            self._tick.stop()
            self.session = session
            self.progress_panel.hide()
            for view in self.views:
                view.session, view.live = session, False
                view.refresh()
            self._update_context()

    def _elapsed(self) -> float:
        running = time.monotonic() - self._active_since if self._active_since else 0.0
        return self._active_total + running

    def _update_live(self) -> None:
        controller = self._context.inspections
        if not self._live or not controller.is_running:
            return
        total = len(self.results)
        done = sum(r.is_final for r in self.results)
        self.progress.setMaximum(max(1, total))
        self.progress.setValue(done)
        active = controller.active_domains
        workers = plural(len(active), "active worker")
        self.progress_state.setText(f"{controller.state.value}  {done:,} / {total:,}")
        self.progress_domain.setText(f"{active[0]}   ({workers})" if active else workers)
        elapsed = self._elapsed()
        measured = done - self._done_at_start
        text = f"Elapsed {duration_text(elapsed)}"
        if measured > 0 and controller.state is RunState.RUNNING:
            text += f"   ·   About {duration_text(elapsed / measured * (total - done))} left"
        self.progress_time.setText(text)
        self.current_view.refresh()
        self._update_context()

    def _update_context(self) -> None:
        if self.session:
            paused = self._live and self._context.inspections.state is RunState.PAUSED
            self.status_row.set_status(*inspection_status(self.session, paused=paused))
