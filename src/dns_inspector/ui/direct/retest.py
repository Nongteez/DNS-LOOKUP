"""Repeat single applications of a stored inspection, and compare before and after."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QSplitter, QStackedLayout, QVBoxLayout, QWidget

from dns_inspector.core.clock import local_text, plural
from dns_inspector.core.direct_assessment import AppRow, OriginRow
from dns_inspector.core.direct_filter import response_text
from dns_inspector.models.direct_access import InspectionKind, TechnicalResult
from dns_inspector.services.direct_service import Loaded, RetestRow
from dns_inspector.ui.components.basic import Button, EmptyState, label
from dns_inspector.ui.components.table import DataTable
from dns_inspector.ui.direct.parts import choice, list_table, search_field
from dns_inspector.ui.status_style import ASSESSMENT_STYLE, response_style
from dns_inspector.ui.table_models.list_model import ListColumn, ListFilter, ListModel
from dns_inspector.ui.themes.tokens import Size, Space


@dataclass(frozen=True, slots=True)
class _Pair:
    """One origin before and after."""

    row: RetestRow
    original: OriginRow
    latest: OriginRow | None


def _newest(row: RetestRow) -> AppRow:
    return row.latest or row.original


def _change(row: RetestRow) -> str:
    if row.latest is None:
        return ""
    return "Changed" if row.changed else "Unchanged"


_APPS: list[ListColumn[RetestRow]] = [
    ListColumn("Application Name", 180, lambda r: r.original.target.name),
    ListColumn("Domain", 180, lambda r: r.original.target.domain),
    ListColumn(
        "Previous Assessment",
        212,
        lambda r: r.original.final.label,
        icon=lambda r: ASSESSMENT_STYLE[r.original.final],
    ),
    ListColumn(
        "Latest Retest", 150, lambda r: local_text(r.inspection.started_at)[:16]
        if r.inspection else "Not retested",
        token=lambda r: "text" if r.inspection else "text_muted",
    ),
    ListColumn(
        "Latest Assessment",
        212,
        lambda r: r.latest.final.label if r.latest else "—",
        icon=lambda r: ASSESSMENT_STYLE[r.latest.final] if r.latest else None,
    ),
    ListColumn("Change", 90, _change),
    ListColumn(
        "Reviewed", 100, lambda r: ("Yes" if r.latest.is_reviewed else "No") if r.latest else "—"
    ),
]  # fmt: skip
_ORIGINS: list[ListColumn[_Pair]] = [
    ListColumn("Origin", 190, lambda p: p.original.label),
    ListColumn(
        "Original Response",
        190,
        lambda p: response_text(p.original.exchange),
        icon=lambda p: response_style(p.original.exchange),
    ),
    ListColumn(
        "Original Assessment",
        212,
        lambda p: p.original.final.label,
        icon=lambda p: ASSESSMENT_STYLE[p.original.final],
    ),
    ListColumn(
        "Retest Response",
        190,
        lambda p: response_text(p.latest.exchange) if p.latest else "Not retested",
        icon=lambda p: response_style(p.latest.exchange) if p.latest else None,
    ),
    ListColumn(
        "Retest Assessment",
        212,
        lambda p: p.latest.final.label if p.latest else "—",
        icon=lambda p: ASSESSMENT_STYLE[p.latest.final] if p.latest else None,
    ),
    ListColumn("Reason", 300, lambda p: p.latest.reason if p.latest else ""),
]


class RetestTab(QWidget):
    test_requested = Signal(object)  # application numbers of the original inspection
    assess_requested = Signal(object, object)  # retest, places in it
    open_requested = Signal(object)  # retest

    def __init__(self) -> None:
        super().__init__()
        self._loaded: Loaded | None = None
        self._busy = False
        self._shown: RetestRow | None = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(Space.SM)
        self.text = label("", "secondary", wrap=True)
        layout.addWidget(self.text)
        layout.addLayout(self._toolbar())
        self.model: ListModel[RetestRow] = ListModel(_APPS)
        self.filter = ListFilter(self.model)
        self.table = list_table(self.filter, _APPS, "Applications to test again")
        self.table.selectionModel().selectionChanged.connect(lambda *_: self._selected())
        lower = QWidget()
        box = QVBoxLayout(lower)
        box.setContentsMargins(0, Space.SM, 0, 0)
        box.setSpacing(Space.SM)
        heading = QHBoxLayout()
        self.origins_title = label("Origins", "strong")
        heading.addWidget(self.origins_title, 1)
        self.open_button = Button("Open Retest", "eye", on_click=self._open)
        self.assess_button = Button(
            "Assess Retest…", "pencil", tooltip="Assess the selected origins, or the application",
            on_click=self._assess,
        )  # fmt: skip
        heading.addWidget(self.open_button)
        heading.addWidget(self.assess_button)
        box.addLayout(heading)
        self.origin_model: ListModel[_Pair] = ListModel(_ORIGINS)
        self.origins = DataTable(self.origin_model, "Origins before and after")
        for index, column in enumerate(_ORIGINS):
            self.origins.setColumnWidth(index, column.width)
        self.origins.horizontalHeader().setStretchLastSection(True)
        self.origins.setMinimumHeight(34 + 2 * Size.ROW)
        box.addWidget(self.origins, 1)
        split = QSplitter(Qt.Orientation.Vertical)
        split.setHandleWidth(Space.SM)
        split.setChildrenCollapsible(False)
        self.table.setMinimumHeight(34 + 3 * Size.ROW)
        split.addWidget(self.table)
        split.addWidget(lower)
        split.setStretchFactor(0, 3)
        split.setStretchFactor(1, 2)
        body = QWidget()
        self._stack = QStackedLayout(body)
        self._stack.addWidget(split)
        self.empty = EmptyState("rotate-ccw", "", "")
        self._stack.addWidget(self.empty)
        layout.addWidget(body, 1)
        self.show_loaded(None, [])

    def _toolbar(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(Space.SM)
        self.search = search_field("Search applications", self.apply_filter, 240)
        row.addWidget(self.search, 1)
        self.result_box = choice(
            "Latest result",
            [("All latest results", None),
             *((r.label, r.value) for r in TechnicalResult),
             ("Never retested", "never"), ("Assessment changed", "changed")],
            self.apply_filter,
        )  # fmt: skip
        row.addWidget(self.result_box)
        self.all_button = Button("Select Shown", "list-checks", on_click=self._select_shown)
        self.none_button = Button("Clear Selection", on_click=self._clear)
        row.addWidget(self.all_button)
        row.addWidget(self.none_button)
        row.addStretch()
        self.test_button = Button("Test Selected…", "play", "primary", on_click=self._test)
        row.addWidget(self.test_button)
        return row

    # -- data --------------------------------------------------------------------------------

    def show_loaded(self, loaded: Loaded | None, rows: Sequence[RetestRow]) -> None:
        kept = self.selected_apps()
        self._loaded = loaded
        usable = bool(
            loaded and loaded.inspection.kind is InspectionKind.FULL and loaded.inspection.ended_at
        )
        self.model.set_rows(rows if usable else [])
        for number, row in enumerate(self.filter.visible_rows()):
            if row.original.target.index in kept:
                self._select(number)
        if usable and loaded:
            when = local_text(loaded.inspection.started_at)[:16]
            count = plural(len(loaded.retests), "retest")
            self.text.setText(
                f"For the inspection of {when}, with its own copy of the inventory. {count} so "
                "far. A retest is stored apart; the original results and totals never change."
            )
        self.text.setVisible(usable)
        if loaded and loaded.inspection.kind is InspectionKind.RETEST:
            title, text = "This is a retest", "Open its original inspection to test again."
        elif loaded and not usable:
            title, text = "The inspection is still running", "Wait until it has ended."
        else:
            title, text = (
                "No inspection yet",
                "Run an inspection first, then test parts of it again.",
            )
        self.empty.title.setText(title)
        self.empty.text.setText(text)
        self._refresh()

    def set_busy(self, busy: bool) -> None:
        self._busy = busy
        self._selected()

    def apply_filter(self) -> None:
        needle, wanted = self.search.text().strip().casefold(), self.result_box.currentData()

        def accepts(row: RetestRow) -> bool:
            target = row.original.target
            if needle and not any(needle in t.casefold() for t in (target.name, target.domain)):
                return False
            if wanted == "never":
                return row.latest is None
            if wanted == "changed":
                return row.changed
            return not wanted or any(o.exchange.result == wanted for o in _newest(row).origins)

        self.filter.set_filter(accepts if needle or wanted else None)
        self._refresh()

    def _refresh(self) -> None:
        if self.model.rows and not self.filter.rowCount():
            self.empty.title.setText("No application matches")
            self.empty.text.setText("Change the search or the filter.")
        self._stack.setCurrentIndex(0 if self.filter.rowCount() else 1)
        self._selected()

    # -- selection ----------------------------------------------------------------------------

    def _rows(self) -> list[RetestRow]:
        return [self.filter.row_at(r) for r in self.table.selected_rows()]

    def selected_apps(self) -> list[int]:
        return [r.original.target.index for r in self._rows()]

    def _select(self, number: int) -> None:
        flag = self.table.selectionModel().SelectionFlag
        self.table.selectionModel().select(self.filter.index(number, 0), flag.Select | flag.Rows)

    def _select_shown(self) -> None:
        self.table.selectAll()
        self.table.setFocus()

    def _clear(self) -> None:
        self.table.clearSelection()

    def _selected(self) -> None:
        rows = self._rows()
        self.all_button.setEnabled(self.filter.rowCount() > 0)
        self.none_button.setEnabled(bool(rows))
        self.test_button.setEnabled(bool(rows) and not self._busy)
        self.test_button.setText(f"Test {len(rows):,} Selected…" if rows else "Test Selected…")
        current = self.table.currentIndex()
        shown = None
        if rows:
            at = self.filter.row_at(current.row()) if current.isValid() else rows[0]
            shown = at if at in rows else rows[0]
        self._shown = shown
        retested = shown is not None and shown.latest is not None
        self.open_button.setEnabled(retested)
        self.assess_button.setEnabled(retested)
        if shown is None:
            self.origins_title.setText("Select an application to compare its origins")
            self.origin_model.set_rows([])
            return
        self.origins_title.setText(f"Origins of {shown.original.target.name}")
        latest = shown.latest.origins if shown.latest else (None,) * len(shown.original.origins)
        self.origin_model.set_rows(
            [_Pair(shown, a, b) for a, b in zip(shown.original.origins, latest, strict=True)]
        )

    # -- actions --------------------------------------------------------------------------------

    def _test(self) -> None:
        if apps := self.selected_apps():
            self.test_requested.emit(sorted(apps))

    def _open(self) -> None:
        if self._shown and self._shown.inspection:
            self.open_requested.emit(self._shown.inspection)

    def _assess(self) -> None:
        shown = self._shown
        if shown is None or shown.latest is None or shown.inspection is None:
            return
        chosen = [shown.latest.origins[r] for r in self.origins.selected_rows()]
        places = [(shown.latest, o) for o in chosen if o.origin] or [(shown.latest, None)]
        self.assess_requested.emit(shown.inspection, places)
