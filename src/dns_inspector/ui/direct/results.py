"""Applications with their origins, and beside them the evidence of the selected one."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from PySide6.QtCore import (
    QAbstractItemModel,
    QItemSelectionModel,
    QModelIndex,
    QPersistentModelIndex,
    QPoint,
    QSize,
    QSortFilterProxyModel,
    Qt,
    Signal,
)
from PySide6.QtGui import QKeyEvent, QKeySequence, QPainter, QResizeEvent
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QHeaderView,
    QMenu,
    QSplitter,
    QStackedLayout,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QTreeView,
    QVBoxLayout,
    QWidget,
)

from dns_inspector.analysis.result_filter import FilterCategory, FilterOption
from dns_inspector.app import AppContext
from dns_inspector.core.cell_text import write_cells
from dns_inspector.core.clock import plural
from dns_inspector.core.direct_assessment import AppRow, OriginRow
from dns_inspector.core.direct_filter import (
    COMBINED,
    DIRECT,
    HTTP,
    NORMAL,
    NOT_DETECTED,
    ROUTE,
    TITLES,
    Option,
    ResultQuery,
    filter_options,
    response_text,
)
from dns_inspector.core.direct_filter import FINAL as FILTER_FINAL
from dns_inspector.models.direct_access import APP_LEVEL, Assessment, Combined, RouteStatus
from dns_inspector.services.direct_service import Loaded
from dns_inspector.ui.actions import Notify
from dns_inspector.ui.components.basic import Button, ElidedLabel, EmptyState
from dns_inspector.ui.components.filter_panel import FilterPanel
from dns_inspector.ui.components.provider_logo import LogoImages, paint_logos, provider_tooltip
from dns_inspector.ui.direct.details import EvidencePanel
from dns_inspector.ui.direct.parts import search_field, to_clipboard
from dns_inspector.ui.status_style import (
    ASSESSMENT_STYLE,
    COMBINED_STYLE,
    RESPONSE_STYLE,
    ROUTE_STYLE,
    response_style,
)
from dns_inspector.ui.table_models.list_model import LOGO_ROLE, SORT_ROLE
from dns_inspector.ui.text import tooltip
from dns_inspector.ui.themes.theme import theme
from dns_inspector.ui.themes.tokens import Size, Space

_EMPTY = QModelIndex()
_ROLE = Qt.ItemDataRole
_TOP = 0  # internal ID of an application; an origin has the row of its application plus one


@dataclass(frozen=True, slots=True)
class _Column:
    title: str
    width: int
    app: Callable[[AppRow], str]
    origin: Callable[[OriginRow], str]
    app_style: Callable[[AppRow], tuple[str, str] | None] = lambda _: None
    origin_style: Callable[[OriginRow], tuple[str, str] | None] = lambda _: None


def _one(row: AppRow) -> OriginRow | None:
    return row.origins[0] if len(row.origins) == 1 else None


def _direct_text(row: AppRow) -> str:
    only = _one(row)
    return response_text(only.exchange) if only else row.direct_summary


def _direct_style(row: AppRow) -> tuple[str, str] | None:
    only = _one(row)
    return response_style(only.exchange) if only else None


def _origins_text(row: AppRow) -> str:
    if not row.target.origins:
        return "None configured"
    only = _one(row)
    return only.label if only else plural(len(row.origins), "origin")


def _first_line(text: str) -> str:
    return " ".join(text.split())


def _nothing_detected(row: AppRow) -> str:
    return NOT_DETECTED if row.evidence.dns and row.evidence.dns.addresses else "—"


SELECTION, RESULT = "Selection", "Combined Result"
NAME, DETECTED, ORIGIN, FINAL = "Application Name", "Detected Provider", "Origin IP", "Assessment"
COLUMNS = (
    _Column(SELECTION, 34, lambda _: "", lambda _: ""),
    _Column(NAME, 176, lambda r: r.target.name, lambda o: f"Origin {o.index + 1}"),
    _Column("Domain", 164, lambda r: r.target.domain, lambda _: ""),
    _Column(
        RESULT,
        266,
        lambda r: r.combined.label,
        lambda o: o.combined.label,
        lambda r: COMBINED_STYLE[r.combined],
        lambda o: COMBINED_STYLE[o.combined],
    ),
    _Column(
        DETECTED,
        148,
        lambda r: ", ".join(p.name for p in r.detected) or _nothing_detected(r),
        lambda _: "",
    ),
    _Column(
        "Route Status",
        132,
        lambda r: r.route.label,
        lambda _: "",
        lambda r: ROUTE_STYLE[r.route],
    ),
    _Column(ORIGIN, 160, _origins_text, lambda o: o.label),
    _Column(
        "Normal Response",
        150,
        lambda r: response_text(r.evidence.normal),
        lambda _: "",
        lambda r: response_style(r.evidence.normal),
    ),
    _Column(
        "Direct Response",
        176,
        _direct_text,
        lambda o: response_text(o.exchange),
        _direct_style,
        lambda o: response_style(o.exchange),
    ),
    _Column(
        FINAL,
        204,
        lambda r: r.final.label,
        lambda o: o.final.label,
        lambda r: ASSESSMENT_STYLE[r.final],
        lambda o: ASSESSMENT_STYLE[o.final],
    ),
    _Column(
        "Remarks",
        240,
        lambda r: _first_line(r.remarks),
        lambda o: _first_line(o.manual.remarks if o.manual else o.reason),
    ),
)
_AT = {column.title: index for index, column in enumerate(COLUMNS)}
_ROOM_FOR_ORIGIN = 540  # width of the table beside the details


class ResultsModel(QAbstractItemModel):
    checked_changed = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.rows: list[AppRow] = []
        self.checked: set[int] = set()  # numbers of applications, also of hidden ones
        self.matching: dict[int, frozenset[int]] = {}  # origins that meet a filter about them
        theme().changed.connect(self._repaint)

    def _repaint(self) -> None:
        if self.rows:
            last = self.index(len(self.rows) - 1, len(COLUMNS) - 1)
            self.dataChanged.emit(self.index(0, 0), last)

    def set_rows(self, rows: Sequence[AppRow]) -> None:
        """New values of the same applications keep the selection and what is open."""

        def shape(items: Sequence[AppRow]) -> list:
            return [(r.target, len(r.origins)) for r in items]

        if self.rows and shape(rows) == shape(self.rows):
            old, self.rows = self.rows, list(rows)
            last = len(COLUMNS) - 1
            for number, row in enumerate(self.rows):
                if row == old[number]:
                    continue
                self.dataChanged.emit(self.index(number, 0), self.index(number, last))
                if len(row.origins) > 1:
                    parent = self.index(number, 0)
                    end = self.index(len(row.origins) - 1, last, parent)
                    self.dataChanged.emit(self.index(0, 0, parent), end)
            return
        self.beginResetModel()
        self.rows = list(rows)
        self.endResetModel()

    def check(self, apps: Iterable[int], on: bool = True) -> None:
        self.checked = self.checked | set(apps) if on else self.checked - set(apps)
        if self.rows:
            self.dataChanged.emit(self.index(0, 0), self.index(len(self.rows) - 1, 0))
        self.checked_changed.emit()

    def place(self, index: QModelIndex) -> tuple[AppRow, OriginRow | None]:
        if index.internalId() == _TOP:
            return self.rows[index.row()], None
        row = self.rows[index.internalId() - 1]
        return row, row.origins[index.row()]

    # -- Qt --------------------------------------------------------------------------------

    def index(self, row: int, column: int, parent: QModelIndex = _EMPTY) -> QModelIndex:
        if not self.hasIndex(row, column, parent):
            return QModelIndex()
        return self.createIndex(row, column, parent.row() + 1 if parent.isValid() else _TOP)

    def parent(self, index: QModelIndex = _EMPTY) -> QModelIndex:
        if not index.isValid() or index.internalId() == _TOP:
            return QModelIndex()
        return self.createIndex(index.internalId() - 1, 0, _TOP)

    def rowCount(self, parent: QModelIndex = _EMPTY) -> int:
        if not parent.isValid():
            return len(self.rows)
        if parent.internalId() != _TOP or parent.column() > 0:
            return 0
        count = len(self.rows[parent.row()].origins)
        return count if count > 1 else 0

    def columnCount(self, parent: QModelIndex = _EMPTY) -> int:
        return len(COLUMNS)

    def flags(self, index: QModelIndex) -> Qt.ItemFlag:
        flags = super().flags(index)
        if index.isValid() and index.column() == 0 and index.internalId() == _TOP:
            flags |= Qt.ItemFlag.ItemIsUserCheckable
        return flags

    def setData(self, index: QModelIndex, value: Any, role: int = _ROLE.EditRole) -> bool:
        if role != _ROLE.CheckStateRole or not index.isValid() or index.internalId() != _TOP:
            return False
        app = self.rows[index.row()].target.index
        self.check([app], Qt.CheckState(value) is Qt.CheckState.Checked)
        return True

    def headerData(self, section: int, orientation: Qt.Orientation, role: int = 0) -> Any:
        if orientation is not Qt.Orientation.Horizontal:
            return None
        if section == 0 and role in (_ROLE.DisplayRole, _ROLE.ToolTipRole):
            return "" if role == _ROLE.DisplayRole else "Selected for an action or an export"
        if role == _ROLE.DisplayRole:
            return COLUMNS[section].title
        return None

    def data(self, index: QModelIndex, role: int = _ROLE.DisplayRole) -> Any:
        if not index.isValid():
            return None
        row, origin = self.place(index)
        column = COLUMNS[index.column()]
        if column.title == SELECTION:
            return self._selection(row, origin, role)
        if column.title == DETECTED and not origin:
            if role == LOGO_ROLE:
                return row.detected
            if role == _ROLE.ToolTipRole and row.detected:
                return tooltip(provider_tooltip(row.detected))
        if column.title == "Route Status" and role == _ROLE.ToolTipRole and row.evidence.dns:
            return None if origin else tooltip(row.evidence.dns.route_reason or row.route.label)
        if column.title == RESULT:
            if role == _ROLE.ToolTipRole and not origin:
                return tooltip(f"{row.combined.label}\n{row.combined_reason}")
            if role == SORT_ROLE and not origin:
                return f"{list(Combined).index(row.combined):02d}"
        if origin and origin.app in self.matching:
            matches = origin.index in self.matching[origin.app]
            if role == _ROLE.DisplayRole and column.title == NAME and matches:
                return f"{column.origin(origin)}, matches"
            if role == _ROLE.ForegroundRole and not matches:
                return theme().color("text_muted")
        if role in (_ROLE.DisplayRole, _ROLE.ToolTipRole, SORT_ROLE):
            text = column.origin(origin) if origin else column.app(row)
            if role == _ROLE.ToolTipRole:
                return tooltip(text)
            if role == SORT_ROLE:
                return f"{origin.index:04d}" if origin else text.casefold()
            return text
        if role in (_ROLE.DecorationRole, _ROLE.ForegroundRole):
            style = column.origin_style(origin) if origin else column.app_style(row)
            if style is None:
                return None
            return theme().icon(*style) if role == _ROLE.DecorationRole else theme().color(style[1])
        return None

    def _selection(self, row: AppRow, origin: OriginRow | None, role: int) -> Any:
        if origin:
            return None
        is_checked = row.target.index in self.checked
        if role == _ROLE.CheckStateRole:
            return Qt.CheckState.Checked if is_checked else Qt.CheckState.Unchecked
        if role == _ROLE.AccessibleTextRole:
            return f"{row.target.name}, {'selected' if is_checked else 'not selected'}"
        return "0" if role == SORT_ROLE and is_checked else "1" if role == SORT_ROLE else None


class _Cells(QStyledItemDelegate):
    """Draws the logos of providers as Cloud WAF Analysis does."""

    def __init__(self, tree: QTreeView, images: LogoImages) -> None:
        super().__init__(tree)
        self._images = images

    def _is_provider(self, index: QModelIndex | QPersistentModelIndex) -> bool:
        return index.column() == _AT[DETECTED]

    def initStyleOption(
        self, option: QStyleOptionViewItem, index: QModelIndex | QPersistentModelIndex
    ) -> None:
        super().initStyleOption(option, index)
        if self._is_provider(index):
            option.text = ""

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex) -> None:
        super().paint(painter, option, index)
        if self._is_provider(index):
            found = index.data(LOGO_ROLE) or ()
            paint_logos(painter, option, found, self._images, names=True,
                        nothing=index.data() or "")  # fmt: skip


class ResultsFilter(QSortFilterProxyModel):
    """Looks at applications only. Their origins are always complete and in their own order."""

    def __init__(self, model: ResultsModel) -> None:
        super().__init__()
        self._model = model
        self._accepts: Callable[[AppRow], bool] | None = None
        self.setSortRole(SORT_ROLE)
        self.setSourceModel(model)

    def set_filter(self, accepts: Callable[[AppRow], bool] | None) -> None:
        self.beginFilterChange()
        self._accepts = accepts
        self.endFilterChange()

    def filterAcceptsRow(self, row: int, parent: QModelIndex) -> bool:
        return parent.isValid() or self._accepts is None or self._accepts(self._model.rows[row])

    def lessThan(self, left: QModelIndex, right: QModelIndex) -> bool:
        if left.parent().isValid():
            ascending = self.sortOrder() is Qt.SortOrder.AscendingOrder
            return (left.row() < right.row()) is ascending
        return super().lessThan(left, right)

    def place(self, index: QModelIndex) -> tuple[AppRow, OriginRow | None]:
        return self._model.place(self.mapToSource(index))


class ResultsTree(QTreeView):
    space_pressed = Signal()  # check or uncheck the highlighted applications

    def __init__(self, model: ResultsFilter, images: LogoImages) -> None:
        super().__init__()
        self._brief = False
        self.setModel(model)
        self.setAccessibleName("Direct Access results")
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setUniformRowHeights(True)
        self.setAllColumnsShowFocus(True)
        self.setIndentation(Space.XL)
        self.setIconSize(QSize(Size.ICON, Size.ICON))
        self.setTextElideMode(Qt.TextElideMode.ElideRight)
        header = self.header()
        header.setHighlightSections(False)
        header.setSectionsMovable(False)
        header.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        header.setStretchLastSection(True)
        header.setSortIndicator(-1, model.sortOrder())
        self.setSortingEnabled(True)
        self.setItemDelegate(_Cells(self, images))
        self.setTreePosition(_AT[NAME])
        header.setMinimumSectionSize(COLUMNS[0].width)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        for index, column in enumerate(COLUMNS):
            self.setColumnWidth(index, column.width)

    def set_brief(self, brief: bool) -> None:
        """Beside the details only what they do not repeat, instead of scrolling sideways."""
        self._brief = brief
        self._arrange()

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        if self._brief:
            self._arrange()

    def _arrange(self) -> None:
        shown = [SELECTION, NAME, FINAL]
        if self.width() >= _ROOM_FOR_ORIGIN:
            shown.append(ORIGIN)
        for index, column in enumerate(COLUMNS):
            self.setColumnHidden(index, self._brief and column.title not in shown)
        name, final = COLUMNS[_AT[NAME]].width, COLUMNS[_AT[FINAL]].width
        if self._brief and len(shown) == 3:
            room = self.viewport().width() - COLUMNS[0].width
            final = min(final, max(64, room - 130))  # its icon and the start of the text
            name = max(110, room - final)
        for title, width in ((NAME, name), (FINAL, final)):
            if self.columnWidth(_AT[title]) != width:
                self.setColumnWidth(_AT[title], width)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.matches(QKeySequence.StandardKey.Copy):
            self.copy()
            return
        if event.key() == Qt.Key.Key_Space and self.selectionModel().hasSelection():
            self.space_pressed.emit()
            return
        super().keyPressEvent(event)

    def copy(self) -> None:
        """The selected rows with the column names, ready for a spreadsheet."""
        indexes = self.selectionModel().selectedRows()
        if not indexes:
            return
        shown = range(1, len(COLUMNS))  # all but the check boxes
        titles = [COLUMNS[c].title for c in shown]
        cells = [[str(i.siblingAtColumn(c).data() or "") for c in shown] for i in indexes]
        to_clipboard(write_cells([titles, *cells]))


class ResultsTab(QWidget):
    assess_requested = Signal(object)  # list of (AppRow, OriginRow | None)
    retest_requested = Signal(object)  # list of application numbers
    export_requested = Signal()  # the selection, else what the filter shows
    log_requested = Signal(int, int)  # application, origin
    selection_changed = Signal()

    def __init__(self, context: AppContext, notify: Notify) -> None:
        super().__init__()
        self._notify = notify
        self._loaded: Loaded | None = None
        self._options: dict[str, list[Option]] = {}
        self._shown_categories: list[FilterCategory] = []
        self.query = ResultQuery()
        self.images = LogoImages(context.logos)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(Space.SM)
        self.model = ResultsModel()
        self.filter = ResultsFilter(self.model)
        self.tree = ResultsTree(self.filter, self.images)
        layout.addLayout(self._toolbar())
        layout.addLayout(self._actions())
        self.model.checked_changed.connect(self._selected)
        self.tree.selectionModel().selectionChanged.connect(self._selected)
        self.tree.selectionModel().currentChanged.connect(lambda *_: self._show_details())
        self.tree.activated.connect(self._activated)
        self.tree.space_pressed.connect(self._check_highlighted)
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._context_menu)
        self.details = EvidencePanel(context, notify, self.images)
        self.details.closed.connect(self.close_details)
        self.details.widened.connect(self._widen)
        self.details.assess_requested.connect(lambda place: self.assess_requested.emit([place]))
        self.details.log_requested.connect(self.log_requested)
        self.details.hide()
        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter.setHandleWidth(Space.MD)
        self.splitter.setChildrenCollapsible(False)
        self.splitter.addWidget(self.tree)
        self.splitter.addWidget(self.details)
        self.splitter.setStretchFactor(0, 1)
        self.splitter.setSizes([520, 480])
        self.tree.setMinimumWidth(190)  # the wider font of macOS needs the room beside it
        body = QWidget()
        self._stack = QStackedLayout(body)
        self._stack.addWidget(self.splitter)
        self._stack.addWidget(
            EmptyState("list-checks", "No results yet", "Run an inspection to see its results.")
        )
        self._stack.addWidget(
            EmptyState(
                "search",
                "No application matches",
                "Change the search or the filter.",
                Button("Clear Filters", on_click=self.clear_filters),
            )
        )
        layout.addWidget(body, 1)
        self.show_loaded(None)

    def _toolbar(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(Space.SM)
        self.search = search_field("Search name, domain or origin", self.apply_filter, 300)
        row.addWidget(self.search, 1)
        self.filter_button = Button("Filter", "sliders-horizontal")
        menu = QMenu(self)
        self.filter_button.setMenu(menu)
        self.filters = FilterPanel(menu, self.images, 340)  # the combined results are long
        self.filters.changed.connect(self.apply_filter)
        menu.aboutToHide.connect(self._show_options)
        self._menu = menu
        row.addWidget(self.filter_button)
        self.clear_button = Button("Clear Filters", "x", "ghost", on_click=self.clear_filters)
        row.addWidget(self.clear_button)
        self.filter_text = ElidedLabel("", "secondary")
        row.addWidget(self.filter_text, 3)
        self.expand_button = Button(
            "", "chevron-down", tooltip="Show or hide all origins", on_click=self.toggle_all
        )
        row.addWidget(self.expand_button)
        return row

    def _actions(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(Space.SM)
        self.count = ElidedLabel("", "secondary")
        row.addWidget(self.count, 1)
        self.select_button = Button("Select Shown", variant="ghost", on_click=self.select_shown)
        self.unselect_button = Button(
            "Clear Selection", variant="ghost", on_click=self.clear_selection
        )
        self.assess_button = Button("Assess…", "pencil", on_click=self.assess)
        self.retest_button = Button("Retest…", "rotate-ccw", on_click=self.retest)
        self.export_button = Button("Export…", "download", on_click=self.export_requested.emit)
        for button in (self.select_button, self.unselect_button, self.assess_button,
                       self.retest_button, self.export_button):  # fmt: skip
            row.addWidget(button)
        return row

    # -- data --------------------------------------------------------------------------------

    def show_loaded(self, loaded: Loaded | None) -> None:
        changed = (self._loaded and self._loaded.inspection.id) != (loaded and loaded.inspection.id)
        self._loaded = loaded
        if changed:
            self.close_details()
            self.model.checked = set()
        self.model.set_rows(loaded.rows if loaded else [])
        self._options = filter_options(self.model.rows)
        if changed:
            self._show_options()
            self.clear_filters()
        elif not self._menu.isVisible():
            self._show_options()
            self.apply_filter()
        self._show_details()

    def _show_options(self) -> None:
        """The Filter menu. It is not rebuilt while it is open during an inspection."""
        categories = [
            FilterCategory(
                key,
                TITLES[key],
                tuple(
                    FilterOption(o.key, o.label, o.provider, _option_icon(key, o.key), o.count)
                    for o in options
                ),
                "All Responses" if key in (NORMAL, DIRECT) else "",
            )
            for key, options in self._options.items()
        ]
        if categories != self._shown_categories:
            self._shown_categories = categories
            self.filters.show_categories(categories)

    # -- filter ------------------------------------------------------------------------------

    def apply_filter(self) -> None:
        chosen = {c: frozenset(map(str, keys)) for c, keys in self.filters.chosen().items()}
        self.query = query = ResultQuery(self.search.text(), chosen)
        self.model.matching = {
            r.target.index: found
            for r in self.model.rows
            if len(r.origins) > 1 and (found := query.origins(r)) is not None
        }
        self.filter.set_filter(query.matches if query.is_active else None)
        for number in range(self.filter.rowCount()) if self.model.matching else ():
            index = self.filter.index(number, 0)
            if self.filter.place(index)[0].target.index in self.model.matching:
                self.tree.expand(index)
        self.filter_button.setText(self.filters.summary())
        self.filter_text.setText(query.describe(self._options))
        self.clear_button.setVisible(query.is_active)
        self.tree.viewport().update()
        self._refresh()

    def clear_filters(self) -> None:
        self.search.blockSignals(True)
        self.search.clear()
        self.search.blockSignals(False)
        self.filters.clear()

    def show_filter(self, category: str, key: str) -> None:
        """Only what one number of the overview counts."""
        self.show_filters({category: {key}} if category else {})

    def show_filters(self, chosen: Mapping[str, set[str]]) -> None:
        self.close_details()
        self.search.blockSignals(True)
        self.search.clear()
        self.search.blockSignals(False)
        self.filters.choose(chosen)

    def _refresh(self) -> None:
        total, shown = len(self.model.rows), self.filter.rowCount()
        self._stack.setCurrentIndex(1 if not total else 0 if shown else 2)
        self._selected()

    # -- selection -----------------------------------------------------------------------------

    def _shown_apps(self) -> set[int]:
        rows = range(self.filter.rowCount())
        return {self.filter.place(self.filter.index(r, 0))[0].target.index for r in rows}

    def _selected(self) -> None:
        apps, places, checked = self.selected_apps(), self.selected_places(), self.model.checked
        ended = bool(self._loaded and self._loaded.inspection.ended_at)
        self.assess_button.setEnabled(bool(places) and ended)
        self.retest_button.setEnabled(bool(apps) and ended)
        total, shown = len(self.model.rows), self.filter.rowCount()
        self.export_button.setEnabled(ended and (bool(apps) or shown > 0))
        what = "the selected applications" if apps else (
            "the filtered results" if self.query.is_active else "all applications"
        )  # fmt: skip
        self.export_button.setToolTip(tooltip(f"Export {what}"))
        text = plural(total, "application")
        if shown != total:
            text = f"{shown:,} of {text}"
        if apps:
            text += f" · {len(apps):,} selected"
        if checked and (hidden := len(checked - self._shown_apps())):
            text += f", {hidden:,} of them hidden by the filter"
        self.count.setText(text if total else "")
        self.select_button.setEnabled(shown > 0)
        self.unselect_button.setEnabled(bool(checked or apps))
        self.selection_changed.emit()

    def select_shown(self) -> None:
        self.model.check(self._shown_apps())

    def clear_selection(self) -> None:
        self.tree.clearSelection()
        self.model.check(self.model.checked, False)

    def _check_highlighted(self) -> None:
        rows = self.tree.selectionModel().selectedRows()
        apps = {self.filter.place(i)[0].target.index for i in rows}
        self.model.check(apps, not apps <= self.model.checked)

    def selected_places(self) -> list[tuple[AppRow, OriginRow | None]]:
        """The checked applications, or without any the highlighted rows."""
        if self.model.checked:
            return [(r, None) for r in self.model.rows if r.target.index in self.model.checked]
        return [self.filter.place(i) for i in self.tree.selectionModel().selectedRows()]

    def selected_apps(self) -> frozenset[int]:
        return frozenset(row.target.index for row, _ in self.selected_places())

    # -- actions -------------------------------------------------------------------------------

    def assess(self) -> None:
        if places := self.selected_places():
            self.assess_requested.emit(places)

    def retest(self) -> None:
        if apps := self.selected_apps():
            self.retest_requested.emit(sorted(apps))

    def toggle_all(self) -> None:
        opened = any(
            self.tree.isExpanded(self.filter.index(r, 0)) for r in range(self.filter.rowCount())
        )
        if opened:
            self.tree.collapseAll()
        else:
            self.tree.expandAll()

    def open_application(self, app: int) -> None:
        """Select an application and show its evidence."""
        for attempt in range(2):
            for number in range(self.filter.rowCount()):
                index = self.filter.index(number, _AT[NAME])
                if self.filter.place(index)[0].target.index == app:
                    self.tree.selectionModel().setCurrentIndex(
                        index,
                        QItemSelectionModel.SelectionFlag.ClearAndSelect
                        | QItemSelectionModel.SelectionFlag.Rows,
                    )
                    self.tree.scrollTo(index)
                    self._show_details(force=True)
                    return
            if not attempt:
                self.clear_filters()  # one of them hides it

    def _activated(self, index: QModelIndex) -> None:
        self._show_details(force=True)

    def _show_details(self, *, force: bool = False) -> None:
        index = self.tree.currentIndex()
        usable = self._loaded is not None and index.isValid()
        if not usable or not self.tree.selectionModel().hasSelection():
            return
        assert self._loaded
        row, origin = self.filter.place(index)
        found = self.model.matching.get(row.target.index)
        first = row.origins[min(found)] if found and origin is None else None
        self.details.show_place(self._loaded, row, origin, first)
        if self.details.isHidden():
            self.tree.set_brief(True)
            self.details.show()
            room = self.splitter.width()
            side = max(self.details.minimumWidth(), min(620, room * 50 // 100))
            self.splitter.setSizes([room - side, side])

    def _widen(self, wide: bool) -> None:
        self.tree.setVisible(not wide)

    def close_details(self) -> None:
        if not self.details.isHidden():
            self.details.hide()
            self.details.set_wide(False)
            self.tree.set_brief(False)
            self.tree.setCurrentIndex(QModelIndex())
            self.tree.clearSelection()

    def _context_menu(self, position: QPoint) -> None:
        index = self.tree.indexAt(position)
        if not index.isValid():
            return
        row, origin = self.filter.place(index)
        menu = QMenu(self)
        for icon, text, usable, run in (
            ("panel-right", "Open Details", True, lambda: self._show_details(force=True)),
            ("copy", "Copy Rows", True, self.tree.copy),
            ("terminal", "Raw Log", True, lambda: self.log_requested.emit(
                row.target.index, origin.index if origin else APP_LEVEL)),
            ("pencil", "Assess…", self.assess_button.isEnabled(), self.assess),
            ("rotate-ccw", "Retest…", self.retest_button.isEnabled(), self.retest),
            ("download", "Export…", self.export_button.isEnabled(), self.export_requested.emit),
        ):  # fmt: skip
            action = menu.addAction(theme().icon(icon), text)
            action.setEnabled(usable)
            action.triggered.connect(lambda _=False, r=run: r())
        menu.exec(self.tree.viewport().mapToGlobal(position))
        menu.deleteLater()


def _option_icon(category: str, key: str) -> tuple[str, str] | None:
    """The same icon and colour as in the table."""
    if category == COMBINED:
        return COMBINED_STYLE[Combined(key)]
    if category == ROUTE:
        return ROUTE_STYLE[RouteStatus(key)]
    if category in (NORMAL, DIRECT):
        if key == HTTP:
            return ("globe", "text_secondary")
        return RESPONSE_STYLE.get(f"{key[0]}xx" if key.isdigit() else key)
    if category == FILTER_FINAL and key in set(Assessment):
        return ASSESSMENT_STYLE[Assessment(key)]
    return None
