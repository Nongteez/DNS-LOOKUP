"""Shared table view setup."""

from __future__ import annotations

from PySide6.QtCore import QAbstractItemModel, QEvent, QModelIndex, QSize, Qt, Signal
from PySide6.QtGui import QKeyEvent, QMouseEvent, QPainter, QResizeEvent
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHeaderView,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QTableView,
)

from dns_inspector.ui.table_models.list_model import TINT_ROLE
from dns_inspector.ui.themes.theme import theme
from dns_inspector.ui.themes.tokens import Size


class RowHover(QStyledItemDelegate):
    """A style sheet can only highlight the cell under the pointer, not its row."""

    row = -1

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex) -> None:
        selected = option.state & QStyle.StateFlag.State_Selected
        tint = None if selected else index.data(TINT_ROLE)
        if tint:
            painter.fillRect(option.rect, theme().color(tint))
        elif index.row() == self.row and not selected:
            painter.fillRect(option.rect, theme().color("hover"))
        super().paint(painter, option, index)


class DataTable(QTableView):
    """Row-based table; Enter activates the current row."""

    activated_row = Signal(int)

    def __init__(self, model: QAbstractItemModel, name: str, *, multi: bool = True) -> None:
        super().__init__()
        self.setModel(model)
        self.setAccessibleName(name)
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        mode = QAbstractItemView.SelectionMode
        self.setSelectionMode(mode.ExtendedSelection if multi else mode.SingleSelection)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setShowGrid(False)
        self.setWordWrap(False)
        self.setTabKeyNavigation(False)
        self.setIconSize(QSize(Size.ICON, Size.ICON))
        self.setTextElideMode(Qt.TextElideMode.ElideRight)
        self._hover = RowHover(self)
        self.setItemDelegate(self._hover)
        self.setMouseTracking(True)
        self.verticalHeader().hide()
        self.verticalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
        self.verticalHeader().setDefaultSectionSize(Size.ROW)
        header = self.horizontalHeader()
        header.setHighlightSections(False)
        header.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        header.setMinimumSectionSize(40)
        self.doubleClicked.connect(lambda index: self.activated_row.emit(index.row()))

    @property
    def hovered_row(self) -> int:
        return self._hover.row

    def selected_rows(self) -> list[int]:
        """Selected view rows from top to bottom."""
        return sorted(index.row() for index in self.selectionModel().selectedRows())

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        super().mouseMoveEvent(event)
        self._set_hover(self.rowAt(event.position().toPoint().y()))

    def leaveEvent(self, event: QEvent) -> None:
        super().leaveEvent(event)
        self._set_hover(-1)

    def _set_hover(self, row: int) -> None:
        if row != self._hover.row:
            self._hover.row = row
            self.viewport().update()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and self.currentIndex().isValid():
            self.activated_row.emit(self.currentIndex().row())
            return
        super().keyPressEvent(event)


class PinnedTable(DataTable):
    """Keeps the first column in view while the others are scrolled sideways.

    Qt has no fixed columns, so a second view of the same model and selection covers the
    left edge. It exists only for the mouse and the eye: the keyboard stays in this table.
    """

    def __init__(self, model: QAbstractItemModel, name: str) -> None:
        super().__init__(model, name)
        self.pinned = DataTable(model, "")
        self.pinned.setParent(self)
        self.pinned.setProperty("pinned", True)
        self.pinned.setSelectionModel(self.selectionModel())
        self.pinned.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.pinned.setSortingEnabled(True)
        off = Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        self.pinned.setHorizontalScrollBarPolicy(off)
        self.pinned.setVerticalScrollBarPolicy(off)
        self.pinned.setVerticalScrollMode(self.verticalScrollMode())
        self.pinned.hide()
        self.pinned.clicked.connect(self.clicked)
        self.pinned.doubleClicked.connect(self.doubleClicked)
        self.pinned.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.pinned.customContextMenuRequested.connect(self.customContextMenuRequested)
        bar = self.verticalScrollBar()
        bar.valueChanged.connect(self.pinned.verticalScrollBar().setValue)
        self.pinned.verticalScrollBar().valueChanged.connect(bar.setValue)
        self.horizontalScrollBar().valueChanged.connect(self._place)
        self.horizontalHeader().sectionResized.connect(self._place)
        self.pinned.horizontalHeader().sectionResized.connect(self._resized_by_hand)
        header = self.horizontalHeader()
        header.sortIndicatorChanged.connect(self._show_sorting)
        model.modelReset.connect(self._place)

    def _place(self) -> None:
        scrolled = self.horizontalScrollBar().value() > 0
        self.pinned.setVisible(scrolled)
        if not scrolled:
            return
        for column in range(1, self.model().columnCount()):
            self.pinned.setColumnHidden(column, True)
        width = self.columnWidth(0)
        self.pinned.setColumnWidth(0, width)
        area = self.viewport().geometry()
        top = self.horizontalHeader().geometry().top()
        self.pinned.setGeometry(area.left(), top, width, area.bottom() - top + 1)
        self.pinned.horizontalHeader().setFixedHeight(self.horizontalHeader().height())
        self.pinned.verticalScrollBar().setValue(self.verticalScrollBar().value())
        self.pinned.raise_()

    def _resized_by_hand(self, column: int, _old: int, new: int) -> None:
        if column == 0 and self.pinned.isVisible() and new != self.columnWidth(0):
            self.setColumnWidth(0, new)

    def _show_sorting(self, column: int, order: Qt.SortOrder) -> None:
        header = self.pinned.horizontalHeader()
        header.blockSignals(True)  # the model is sorted already
        header.setSortIndicator(column, order)
        header.blockSignals(False)

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._place()

    def scrollTo(
        self,
        index: QModelIndex,
        hint: QAbstractItemView.ScrollHint = QAbstractItemView.ScrollHint.EnsureVisible,
    ) -> None:
        """A cell reached with the keyboard must not end up below the fixed column."""
        if index.column() == 0:
            return self._scroll_rows_to(index, hint)
        super().scrollTo(index, hint)
        covered = self.columnWidth(0) - self.visualRect(index).left()
        if self.pinned.isVisible() and covered > 0:
            bar = self.horizontalScrollBar()
            bar.setValue(bar.value() - covered)
        return None

    def _scroll_rows_to(self, index: QModelIndex, hint: QAbstractItemView.ScrollHint) -> None:
        """The first column is always visible, so only the rows have to move."""
        bar = self.horizontalScrollBar()
        kept = bar.value()
        super().scrollTo(index, hint)
        bar.setValue(kept)
