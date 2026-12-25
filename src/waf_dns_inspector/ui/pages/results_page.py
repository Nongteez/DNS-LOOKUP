"""Workspace tab: live and stored inspection results."""

from __future__ import annotations

import time

from PySide6.QtCore import QModelIndex, QPoint, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QGuiApplication
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLineEdit,
    QMenu,
    QProgressBar,
    QSplitter,
    QStackedLayout,
    QVBoxLayout,
    QWidget,
)

from waf_dns_inspector.app import AppContext
from waf_dns_inspector.core.clock import duration_text, local_text
from waf_dns_inspector.models.inspection import InspectionSession, SessionStatus, Summary
from waf_dns_inspector.models.lookup_result import LookupResult, WafStatus
from waf_dns_inspector.ui.actions import Notify, add_format_actions, export_results
from waf_dns_inspector.ui.components.basic import (
    Button,
    DistributionBar,
    ElidedLabel,
    EmptyState,
    IconLabel,
    label,
    panel,
)
from waf_dns_inspector.ui.components.result_details import ResultDetails
from waf_dns_inspector.ui.components.table import DataTable
from waf_dns_inspector.ui.status_style import WAF_STYLE, summary_parts
from waf_dns_inspector.ui.table_models.results_model import (
    COLUMN_INDEX,
    COLUMNS,
    OPTIONAL_COLUMNS,
    ResultsFilter,
    ResultsModel,
)
from waf_dns_inspector.ui.themes.theme import theme
from waf_dns_inspector.ui.themes.tokens import Size, Space
from waf_dns_inspector.workers.worker_manager import RunState

_RETRYABLE = (WafStatus.ERROR, WafStatus.CANCELLED)


class ResultsPage(QWidget):
    retry_requested = Signal(list)  # result positions
    run_requested = Signal()

    def __init__(self, context: AppContext, notify: Notify) -> None:
        super().__init__()
        self._context = context
        self._notify = notify
        self.session: InspectionSession | None = None
        self._live = False
        self._active_since: float | None = None
        self._active_total = 0.0
        self._done_at_start = 0

        self._stack = QStackedLayout(self)
        self._stack.setContentsMargins(0, 0, 0, 0)
        self._stack.addWidget(
            EmptyState(
                "network",
                "No results yet",
                "Run NSLookup to look up every domain and compare the answers with your "
                "Internal WAF subnets.",
                Button("Run NSLookup", "play", on_click=self.run_requested.emit),
            )
        )
        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(Space.MD)
        self.context_line = ElidedLabel("", "muted")
        layout.addWidget(self.context_line)
        layout.addWidget(self._summary_panel())
        layout.addWidget(self._progress_panel())
        layout.addLayout(self._toolbar())
        layout.addWidget(self._table_area(), 1)
        layout.addWidget(
            label(
                "A match shows that DNS points to a configured Internal WAF network. It does not "
                "prove that web traffic passes through the WAF.",
                "caption",
                wrap=True,
            )
        )
        self._stack.addWidget(content)

        # Results can arrive faster than a person can read, so totals are batched.
        self._tick = QTimer(self, interval=250)
        self._tick.timeout.connect(self._update_live)
        controller = context.inspections
        controller.result_changed.connect(self._on_result)
        controller.state_changed.connect(self._on_state)
        controller.finished.connect(self._on_finished)

    # -- construction ------------------------------------------------------------

    def _summary_panel(self) -> QWidget:
        frame, box = panel()
        box.setContentsMargins(Space.LG, Space.MD, Space.LG, Space.MD)
        row = QHBoxLayout()
        row.setSpacing(Space.LG)
        self.metrics = {}
        names = ["Total Domains", "Completed", *(n for n, _, _ in summary_parts(Summary()))]
        for name in names:
            cell = QVBoxLayout()
            cell.setSpacing(0)
            value = label("0", "metric")
            value.setAccessibleName(name)
            cell.addWidget(value)
            caption = QHBoxLayout()
            caption.setSpacing(Space.XS)
            status = {
                "Matched": WafStatus.MATCHED,
                "Not Matched": WafStatus.NOT_MATCHED,
                "Mixed": WafStatus.MIXED,
                "Unresolved": WafStatus.UNRESOLVED,
                "Errors": WafStatus.ERROR,
            }.get(name)
            if status:
                caption.addWidget(IconLabel(*WAF_STYLE[status], size=13))
            caption.addWidget(label(name, "caption"))
            caption.addStretch()
            cell.addLayout(caption)
            row.addLayout(cell, 1)
            self.metrics[name] = value
        box.addLayout(row)
        self.distribution = DistributionBar()
        box.addWidget(self.distribution)
        return frame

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

    def _toolbar(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(Space.SM)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search domain, IP, CNAME or subnet")
        self.search.setAccessibleName("Search results")
        self.search.setClearButtonEnabled(True)
        self.search.setMaximumWidth(320)
        row.addWidget(self.search, 1)
        self.status_button = Button("All statuses", "sliders-horizontal")
        menu = QMenu(self)
        self.status_actions: dict[WafStatus, QAction] = {}
        for status in WafStatus:
            action = menu.addAction(status.label)
            action.setCheckable(True)
            action.toggled.connect(self._apply_status_filter)
            self.status_actions[status] = action
        menu.addSeparator()
        menu.addAction("Show all").triggered.connect(self.clear_status_filter)
        self.status_button.setMenu(menu)
        row.addWidget(self.status_button)
        self.shown = label("", "muted")
        row.addWidget(self.shown)
        row.addStretch()
        self.retry_button = Button(
            "Retry Failed",
            "rotate-ccw",
            tooltip="Look up domains with an error or cancelled lookup again",
            on_click=lambda: self.retry_requested.emit(self.failed_positions()),
        )
        row.addWidget(self.retry_button)
        self.columns_button = Button("Columns", "columns-3")
        self.columns_menu = QMenu(self)
        self.columns_button.setMenu(self.columns_menu)
        row.addWidget(self.columns_button)
        self.export_button = Button("Export", "download")
        self.export_menu = QMenu(self)
        self.export_menu.aboutToShow.connect(self._build_export_menu)
        self.export_button.setMenu(self.export_menu)
        row.addWidget(self.export_button)
        return row

    def _table_area(self) -> QWidget:
        self.model = ResultsModel()
        self.filter = ResultsFilter(self.model)
        self.table = DataTable(self.filter, "Inspection results")
        self.table.setSortingEnabled(True)
        self.table.sortByColumn(0, Qt.SortOrder.AscendingOrder)
        self.table.horizontalHeader().setSectionsMovable(True)
        for index, column in enumerate(COLUMNS):
            self.table.setColumnWidth(index, column.width)
        self.table.clicked.connect(self._clicked)
        self.table.activated_row.connect(lambda _: self._open_details())
        self.table.selectionModel().currentRowChanged.connect(self._current_changed)
        self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.customContextMenuRequested.connect(
            lambda pos: self._row_menu(self.table.viewport().mapToGlobal(pos))
        )
        self.search.textChanged.connect(self._search_changed)

        hidden = set(self._context.settings.values.hidden_columns)
        for column in OPTIONAL_COLUMNS:
            action = self.columns_menu.addAction(column.title)
            action.setCheckable(True)
            action.setChecked(column.key not in hidden)
            action.toggled.connect(lambda on, key=column.key: self.set_column_visible(key, on))
            self.table.setColumnHidden(COLUMN_INDEX[column.key], column.key in hidden)

        self.details = ResultDetails()
        self.details.closed.connect(self.close_details)
        self.details.copied.connect(self._notify)
        self.details.hide()
        left = QWidget()
        self._table_stack = QStackedLayout(left)
        self._table_stack.addWidget(self.table)
        self._table_stack.addWidget(
            EmptyState(
                "search",
                "No result matches",
                "Change the search text or the status filter.",
                Button("Clear filters", on_click=self.clear_filters),
            )
        )
        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter.setHandleWidth(Space.SM)
        self.splitter.setChildrenCollapsible(False)
        self.splitter.addWidget(left)
        self.splitter.addWidget(self.details)
        self.splitter.setStretchFactor(0, 1)
        self.splitter.setStretchFactor(1, 0)
        self.splitter.setSizes([800, Size.DETAILS])
        return self.splitter

    # -- loading -------------------------------------------------------------------

    def show_empty(self) -> None:
        self.session = None
        self._live = False
        self._tick.stop()
        self.model.set_results([])
        self._stack.setCurrentIndex(0)

    def show_session(self, session: InspectionSession) -> None:
        """Show a stored session, or the running one when it has the same id."""
        controller = self._context.inspections
        running = controller.session
        self._live = bool(running and running.id == session.id)
        if self._live:
            results = controller.results
        else:
            session = self._context.history.get(session.id)  # lists hold no domain snapshot
            results = self._context.history.results(session.id)
        self.session = session
        self.close_details()
        self.model.set_results(results)
        self._stack.setCurrentIndex(1)
        if self._live:
            self._start_live()
        else:
            self._tick.stop()
            self.progress_panel.hide()
        self._refresh_totals()

    def _start_live(self) -> None:
        self._active_total = 0.0
        paused = self._context.inspections.state is RunState.PAUSED
        self._active_since = None if paused else time.monotonic()
        self._done_at_start = sum(r.waf_status.is_final for r in self.model.results)
        self.progress_panel.show()
        self._tick.start()
        self._update_live()

    # -- live updates ----------------------------------------------------------------

    def _on_result(self, session_id: str, result: LookupResult) -> None:
        if self.session and self.session.id == session_id:
            self.model.update_result(result)
            shown = self.details.result
            if shown and self.details.isVisible() and shown.position == result.position:
                self.details.show_result(result)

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
            self._refresh_totals()

    def _elapsed(self) -> float:
        running = time.monotonic() - self._active_since if self._active_since else 0.0
        return self._active_total + running

    def _update_live(self) -> None:
        controller = self._context.inspections
        if not self._live or not controller.is_running:
            return
        total = len(self.model.results)
        done = sum(r.waf_status.is_final for r in self.model.results)
        self.progress.setMaximum(max(1, total))
        self.progress.setValue(done)
        active = controller.active_domains
        workers = f"{len(active)} active worker{'s' if len(active) != 1 else ''}"
        self.progress_state.setText(f"{controller.state.value}  {done:,} / {total:,}")
        self.progress_domain.setText(f"{active[0]}   ({workers})" if active else workers)
        elapsed = self._elapsed()
        measured = done - self._done_at_start
        text = f"Elapsed {duration_text(elapsed)}"
        if measured > 0 and controller.state is RunState.RUNNING:
            text += f"   ·   About {duration_text(elapsed / measured * (total - done))} left"
        self.progress_time.setText(text)
        self._refresh_totals()

    def _refresh_totals(self) -> None:
        summary = Summary.of(self.model.results)
        self.metrics["Total Domains"].setText(f"{summary.total:,}")
        self.metrics["Completed"].setText(f"{summary.completed:,}")
        for name, count, _ in summary_parts(summary):
            self.metrics[name].setText(f"{count:,}")
        self.distribution.set_summary(summary)
        busy = self._context.inspections.is_running
        self.retry_button.setEnabled(not busy and bool(self.failed_positions()))
        self._update_shown()
        self._update_context()

    def _update_context(self) -> None:
        session = self.session
        if not session:
            return
        parts = [f"Started {local_text(session.started_at)}"]
        if session.status is not SessionStatus.RUNNING:
            parts.append(session.status.label)
        servers = list(dict.fromkeys(r.server_ip for r in self.model.results if r.server_ip))
        shown = ", ".join(servers[:3]) or "not reported yet"
        parts.append(f"DNS server {shown}")
        parts.append(f"{len(session.subnets)} WAF subnet{'s' if len(session.subnets) != 1 else ''}")
        skipped = sum(d.domain is None for d in session.domains)
        if skipped:
            parts.append(f"{skipped} invalid line{'s' if skipped != 1 else ''} skipped")
        if session.parent_id:
            parts.append("Retry of an earlier inspection")
        self.context_line.setText("   ·   ".join(parts))

    # -- filters and columns -----------------------------------------------------------

    def _search_changed(self, text: str) -> None:
        self.filter.set_search(text)
        self._update_shown()

    def _apply_status_filter(self) -> None:
        chosen = [s for s, action in self.status_actions.items() if action.isChecked()]
        self.filter.set_statuses(chosen)
        text = "All statuses"
        if chosen:
            text = chosen[0].label if len(chosen) == 1 else f"{len(chosen)} statuses"
        self.status_button.setText(text)
        self._update_shown()

    def clear_status_filter(self) -> None:
        for action in self.status_actions.values():
            action.setChecked(False)

    def clear_filters(self) -> None:
        self.search.clear()
        self.clear_status_filter()

    def _update_shown(self) -> None:
        total, visible = self.model.rowCount(), self.filter.rowCount()
        self.shown.setText(f"{visible:,} of {total:,}" if self.filter.is_active else "")
        self._table_stack.setCurrentIndex(1 if total and not visible else 0)

    def set_column_visible(self, key: str, visible: bool) -> None:
        self.table.setColumnHidden(COLUMN_INDEX[key], not visible)
        hidden = set(self._context.settings.values.hidden_columns) - {key}
        if not visible:
            hidden.add(key)
        self._context.settings.values.hidden_columns = sorted(hidden)
        self._context.settings.save()

    # -- details -------------------------------------------------------------------------

    def _clicked(self, index: QModelIndex) -> None:
        if COLUMNS[index.column()].key == "actions":
            corner = self.table.visualRect(index).bottomLeft()
            self._row_menu(self.table.viewport().mapToGlobal(corner))
        elif QGuiApplication.keyboardModifiers() == Qt.KeyboardModifier.NoModifier:
            self._open_details()

    def _current_changed(self, current: QModelIndex, _previous: QModelIndex) -> None:
        if self.details.isVisible() and current.isValid():
            self.details.show_result(self.filter.result_at(current.row()))

    def _open_details(self) -> None:
        index = self.table.currentIndex()
        if index.isValid():
            self.details.show_result(self.filter.result_at(index.row()))
            self.details.show()

    def close_details(self) -> None:
        had_focus = self.details.isAncestorOf(QGuiApplication.focusObject() or self)
        self.details.hide()
        if had_focus:
            self.table.setFocus()

    # -- row actions -----------------------------------------------------------------------

    def selected_results(self) -> list[LookupResult]:
        return [self.filter.result_at(row) for row in self.table.selected_rows()]

    def failed_positions(self) -> list[int]:
        return [r.position for r in self.model.results if r.waf_status in _RETRYABLE]

    def _copy(self, text: str, message: str) -> None:
        QGuiApplication.clipboard().setText(text)
        self._notify(message)

    def copy_rows(self) -> None:
        columns = [c for i, c in enumerate(COLUMNS) if c.title and not self.table.isColumnHidden(i)]
        rows = ["\t".join(c.text(r) for c in columns) for r in self.selected_results()]
        self._copy("\n".join(rows), f"{len(rows)} row{'s' if len(rows) != 1 else ''} copied")

    def copy_ips(self) -> None:
        ips = dict.fromkeys(m.ip for r in self.selected_results() for m in r.ips)
        self._copy("\n".join(ips), f"{len(ips)} IP address{'es' if len(ips) != 1 else ''} copied")

    def copy_domains(self) -> None:
        names = [r.domain for r in self.selected_results()]
        self._copy("\n".join(names), f"{len(names)} domain{'s' if len(names) != 1 else ''} copied")

    def copy_cell(self) -> None:
        self._copy(str(self.table.currentIndex().data() or ""), "Cell copied")

    def _row_menu(self, position: QPoint) -> None:
        selected = self.selected_results()
        if not selected:
            return
        several = len(selected) > 1
        idle = not self._context.inspections.is_running
        menu = QMenu(self)
        for item in (
            ("panel-right", "View details", self._open_details, not several),
            None,
            ("copy", "Copy cell", self.copy_cell, bool(self.table.currentIndex().data())),
            ("copy", "Copy rows" if several else "Copy row", self.copy_rows, True),
            ("network", "Copy IP addresses", self.copy_ips, any(r.ips for r in selected)),
            ("globe", "Copy domains" if several else "Copy domain", self.copy_domains, True),
            None,
            (
                "rotate-ccw",
                f"Retry {len(selected)} domains" if several else "Retry this domain",
                lambda: self.retry_requested.emit([r.position for r in selected]),
                idle,
            ),
        ):
            if item is None:
                menu.addSeparator()
                continue
            icon, text, handler, enabled = item
            action = menu.addAction(theme().icon(icon), text)
            action.setEnabled(enabled)
            action.triggered.connect(lambda _=False, h=handler: h())
        menu.exec(position)
        menu.deleteLater()

    # -- export ------------------------------------------------------------------------------

    def _build_export_menu(self) -> None:
        self.export_menu.clear()
        self.export_menu.addSection("All results")
        add_format_actions(self.export_menu, lambda f: self.export(f, filtered=False))
        if self.filter.is_active and self.filter.rowCount():
            self.export_menu.addSection(f"Filtered results ({self.filter.rowCount():,})")
            add_format_actions(self.export_menu, lambda f: self.export(f, filtered=True))

    def export(self, fmt, *, filtered: bool) -> None:
        if not self.session:
            return
        total = len(self.model.results)
        rows = self.filter.visible_results() if filtered else list(self.model.results)
        scope = f"Filtered results ({len(rows)} of {total})" if filtered else "All results"
        if self._live:
            scope += ", exported while the inspection was running"
        export_results(self, self._context, fmt, self.session, rows, scope, self._notify)
