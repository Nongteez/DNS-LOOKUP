"""Raw Logs: every diagnostic record, and beside the list the text of the selected one."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QHBoxLayout,
    QSplitter,
    QStackedLayout,
    QVBoxLayout,
    QWidget,
)

from dns_inspector.app import AppContext
from dns_inspector.core.clock import local_text
from dns_inspector.models.direct_access import (
    APP_LEVEL,
    ReportSettings,
    RouteStatus,
    Stage,
    TechnicalResult,
)
from dns_inspector.services.direct_service import Loaded
from dns_inspector.ui.actions import Notify
from dns_inspector.ui.components.basic import Button, ElidedLabel, EmptyState, label
from dns_inspector.ui.direct.log_viewer import LogViewer, save_log
from dns_inspector.ui.direct.parts import choice, list_table, search_field, to_clipboard
from dns_inspector.ui.table_models.list_model import ListColumn, ListFilter, ListModel
from dns_inspector.ui.themes.tokens import Space
from dns_inspector.workers.task import run_in_background

SUMMARY, RETEST, ERRORS = "summary", "retest", "errors"
_CATEGORIES = (
    ("All records", None),
    ("Inspection Summary", SUMMARY),
    ("DNS Verification", Stage.DNS.value),
    ("Normal Access", Stage.NORMAL.value),
    ("Direct Access", Stage.DIRECT.value),
    ("Retest", RETEST),
    ("Errors", ERRORS),
)


@dataclass(frozen=True, slots=True)
class LogRow:
    name: str
    domain: str
    what: str
    text: str
    category: str  # a stage or SUMMARY
    app: int = -1
    origin: int = APP_LEVEL
    retest: str = ""  # its start time
    failed: bool = False


_COLUMNS: list[ListColumn[LogRow]] = [
    ListColumn(
        "Application",
        150,
        lambda r: r.name,
        icon=lambda r: ("triangle-alert", "warning") if r.failed else None,
        tip=lambda r: f"{r.name}\n{r.domain}".strip(),
    ),
    ListColumn("Record", 230, lambda r: r.what),
]


def read_logs(context: AppContext, loaded: Loaded, settings: ReportSettings) -> list[LogRow]:
    """The records of an inspection and of its retests. Reads the database."""
    found = []
    if loaded.inspection.ended_at:
        text = context.direct_exports.summary(loaded.inspection.id, settings)
        found.append(LogRow("Inspection Summary", "", "Facts and findings", text, SUMMARY))
    sources = [("", loaded)]
    sources += [(local_text(i.started_at)[:16], context.direct.load(i.id)) for i in loaded.retests]
    for retest, source in sources:
        rows = {r.target.index: r for r in source.rows}
        for entry in context.direct.logs(source.inspection.id):
            row = rows[entry.app]
            what = entry.stage.label
            if entry.stage is Stage.DNS:
                failed = row.route is RouteStatus.DNS_FAILED
            elif entry.stage is Stage.NORMAL:
                normal = row.evidence.normal
                failed = not normal or normal.result is not TechnicalResult.HTTP_RESPONSE
            else:
                origin = row.origins[entry.origin]
                failed = origin.exchange.result is not TechnicalResult.HTTP_RESPONSE
                what = f"{what}, {origin.label}"
            if retest:
                what = f"Retest {retest}: {what}"
            found.append(
                LogRow(row.target.name, row.target.domain, what, entry.text, entry.stage.value,
                       entry.app, entry.origin, retest, failed)
            )  # fmt: skip
    return found


class LogsTab(QWidget):
    def __init__(self, context: AppContext, notify: Notify) -> None:
        super().__init__()
        self._context, self._notify = context, notify
        self._request = 0
        self._wanted: tuple[int, int] | None = None
        self._shown: LogRow | None = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(Space.SM)
        bar = QHBoxLayout()
        bar.setSpacing(Space.SM)
        self.search = search_field("Search applications and logs", lambda: self._typing.start())
        self._typing = QTimer(self, singleShot=True, interval=200)
        self._typing.timeout.connect(self.apply_filter)
        bar.addWidget(self.search, 1)
        self.category = choice("Category", _CATEGORIES, self.apply_filter)
        bar.addWidget(self.category)
        bar.addStretch()
        self.count = label("", "secondary")
        bar.addWidget(self.count)
        layout.addLayout(bar)
        self.model: ListModel[LogRow] = ListModel(_COLUMNS)
        self.filter = ListFilter(self.model)
        self.table = list_table(self.filter, _COLUMNS, "Diagnostic records", multi=False)
        self.table.setMinimumWidth(280)
        self.table.selectionModel().selectionChanged.connect(lambda *_: self._show_selected())
        self.table.activated_row.connect(lambda _: self.viewer.setFocus())
        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter.setHandleWidth(Space.MD)
        self.splitter.setChildrenCollapsible(False)
        self.splitter.addWidget(self.table)
        self.splitter.addWidget(self._preview())
        for index, share in enumerate((38, 62)):
            self.splitter.setStretchFactor(index, share)
        self.splitter.setSizes([380, 620])
        body = QWidget()
        self._stack = QStackedLayout(body)
        self._stack.addWidget(self.splitter)
        self.empty = EmptyState("terminal", "No logs yet", "")
        self._stack.addWidget(self.empty)
        layout.addWidget(body, 1)
        self.clear()

    def _preview(self) -> QWidget:
        side = QWidget()
        side.setMinimumWidth(340)
        box = QVBoxLayout(side)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(Space.SM)
        top = QHBoxLayout()
        top.setSpacing(Space.SM)
        self.title = ElidedLabel("", "strong")
        top.addWidget(self.title, 1)
        self.copy_button = Button("Copy", "copy", on_click=self._copy)
        self.export_button = Button("Export…", "download", on_click=self._export)
        top.addWidget(self.copy_button)
        top.addWidget(self.export_button)
        box.addLayout(top)
        log = LogViewer()
        self.viewer, self.find, self.found, self.note = log.viewer, log.find, log.found, log.note
        self._log = log
        box.addWidget(log, 1)
        return side

    # -- data ---------------------------------------------------------------------------------

    def clear(self) -> None:
        self._request += 1
        self._show_rows([])

    def load(self, read: Callable[[], list[LogRow]]) -> None:
        """Read records in the background. Only the last request is shown."""
        self._request += 1
        request = self._request

        def done(rows: list[LogRow]) -> None:
            if request == self._request:
                self._show_rows(rows)

        def failed(message: str) -> None:
            if request == self._request:
                self._show_rows([])
                self.empty.title.setText("The logs cannot be shown")
                self.empty.text.setText(message)

        run_in_background(self, read, done, failed)

    def _show_rows(self, rows: list[LogRow]) -> None:
        kept = self._shown
        if rows != self.model.rows:
            self.model.set_rows(rows)
        self.apply_filter()
        if self._wanted is not None:
            self.open_place(*self._wanted)
        elif kept:
            key = (kept.app, kept.origin, kept.what)
            self._select(lambda r: (r.app, r.origin, r.what) == key)

    def open_place(self, app: int, origin: int) -> None:
        """Show the log of an origin, or of the DNS verification of an application."""
        self._wanted = (app, origin) if not self.model.rows else None
        if self._wanted:
            return
        self.search.clear()
        self.category.setCurrentIndex(0)
        self.apply_filter()
        stage = Stage.DNS.value if origin == APP_LEVEL else Stage.DIRECT.value
        self._select(lambda r: (r.app, r.origin, r.category, r.retest) == (app, origin, stage, ""))

    def _select(self, wanted: Callable[[LogRow], bool]) -> None:
        for number, row in enumerate(self.filter.visible_rows()):
            if wanted(row):
                self.table.selectRow(number)
                self.table.scrollTo(self.filter.index(number, 0))
                return

    def apply_filter(self) -> None:
        self._typing.stop()
        needle, category = self.search.text().strip().casefold(), self.category.currentData()

        def accepts(row: LogRow) -> bool:
            if category == ERRORS and not row.failed:
                return False
            if category == RETEST and not row.retest:
                return False
            if category not in (None, ERRORS, RETEST) and (row.category != category or row.retest):
                return False
            return not needle or any(
                needle in t.casefold() for t in (row.name, row.domain, row.what, row.text)
            )

        self.filter.set_filter(accepts if needle or category else None)
        shown, total = self.filter.rowCount(), len(self.model.rows)
        self._stack.setCurrentIndex(0 if shown else 1)
        self.empty.title.setText("No record matches" if total else "No logs yet")
        self.empty.text.setText(
            "Change the search or the category."
            if total
            else "The records of an inspection appear here while it runs."
        )
        text = f"{total:,} records" if shown == total else f"{shown:,} of {total:,} records"
        self.count.setText(text if total else "")
        if shown and not self.table.selected_rows():
            self.table.selectRow(0)
        self._show_selected()

    def _show_selected(self) -> None:
        rows = self.table.selected_rows()
        row = self.filter.row_at(rows[0]) if rows else None
        if row == self._shown:
            return
        self._shown = row
        self.copy_button.setEnabled(row is not None)
        self.export_button.setEnabled(row is not None)
        self.title.setText(f"{row.name} · {row.what}" if row and row.app >= 0 else
                           row.name if row else "")  # fmt: skip
        text = row.text if row else ""
        self._log.show_text(text)

    # -- actions --------------------------------------------------------------------------------

    def _copy(self) -> None:
        if self._shown:
            to_clipboard(self._shown.text)
            self._notify("Log copied")

    def _export(self) -> None:
        row = self._shown
        if row is None:
            return
        folder = self._context.storage.layout.exports
        save_log(self, folder, f"{row.name}_{row.what}", row.text, self._notify)
