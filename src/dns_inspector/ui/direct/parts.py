"""Wording and small widgets that several Direct Access pages share."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from datetime import datetime

from PySide6.QtCore import QEvent, QRectF, QSize, Qt, Signal
from PySide6.QtGui import (
    QFocusEvent,
    QGuiApplication,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPaintEvent,
)
from PySide6.QtWidgets import QComboBox, QLineEdit, QSizePolicy, QWidget

from dns_inspector.core.clock import duration_text, local_text
from dns_inspector.models.direct_access import (
    DirectInspection,
    Exchange,
    InspectionKind,
)
from dns_inspector.ui.components.summary import PRESS_KEYS
from dns_inspector.ui.components.table import DataTable
from dns_inspector.ui.table_models.list_model import ListColumn, ListFilter
from dns_inspector.ui.themes.theme import theme
from dns_inspector.ui.themes.tokens import Space


def to_clipboard(text: str) -> None:
    QGuiApplication.clipboard().setText(text)


def endpoint_text(exchange: Exchange) -> str:
    if not exchange.connected_ip:
        return "No connection"
    host = exchange.connected_ip
    return f"{f'[{host}]' if ':' in host else host}:{exchange.connected_port}"


def inspection_text(inspection: DirectInspection) -> str:
    kind = "Retest" if inspection.kind is InspectionKind.RETEST else "Inspection"
    text = f"{kind} {local_text(inspection.started_at)[:16]}"
    return text if inspection.status == "completed" else f"{text} ({inspection.status.label})"


def lasted(inspection: DirectInspection) -> str:
    if not inspection.ended_at:
        return "—"
    start, end = map(datetime.fromisoformat, (inspection.started_at, inspection.ended_at))
    return duration_text((end - start).total_seconds())


def search_field(text: str, changed: Callable[[], object], width: int = 260) -> QLineEdit:
    field = QLineEdit()
    field.setPlaceholderText(text)
    field.setAccessibleName(text)
    field.setClearButtonEnabled(True)
    field.setMinimumWidth(110)
    field.setMaximumWidth(width)
    field.textChanged.connect(lambda: changed())
    return field


def choice(
    name: str, items: Iterable[tuple[str, object]], changed: Callable[[], object] | None = None
) -> QComboBox:
    box = QComboBox()
    box.setAccessibleName(name)
    for text, value in items:
        box.addItem(text, value)
    box.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
    longest = max((len(box.itemText(i)) for i in range(box.count())), default=0)
    box.setMinimumContentsLength(max(8, min(18, longest)))
    box.setMinimumWidth(104)  # in a small window it gives way before the buttons are cut
    if changed:
        box.currentIndexChanged.connect(lambda: changed())
    return box


def list_table[T](
    model: ListFilter[T], columns: Sequence[ListColumn[T]], name: str, *, multi: bool = True
) -> DataTable:
    """A sortable table in the order of its rows until a heading is clicked."""
    table = DataTable(model, name, multi=multi)
    table.horizontalHeader().setSortIndicator(-1, model.sortOrder())
    table.setSortingEnabled(True)
    for index, column in enumerate(columns):
        table.setColumnWidth(index, column.width)
    table.horizontalHeader().setStretchLastSection(True)
    return table


class BarChart(QWidget):
    """Horizontal bars with their names and numbers. The colour only repeats the name.

    With keys, a bar can be chosen by a click, or with the arrow keys and Enter.
    """

    chosen = Signal(str)
    _ROW = 26

    def __init__(self, name: str) -> None:
        super().__init__()
        self._name = name
        self._items: list[tuple[str, int, str]] = []
        self._keys: list[str] = []
        self._current = -1
        self.setMouseTracking(True)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set_items(self, items: Sequence[tuple[str, int, str]], keys: Sequence[str] = ()) -> None:
        self._items, self._keys = list(items), list(keys)
        self._current = -1
        policy = Qt.FocusPolicy.StrongFocus if keys else Qt.FocusPolicy.NoFocus
        self.setFocusPolicy(policy)
        text = ", ".join(f"{name}: {value:,}" for name, value, _ in items)
        self.setAccessibleName(f"{self._name}. {text}")
        self.updateGeometry()
        self.update()

    # -- choosing a bar --------------------------------------------------------------------------

    def _usable(self, row: int) -> bool:
        return row < len(self._keys) and row >= 0 and self._items[row][1] > 0

    def _point(self, row: int) -> None:
        row = row if self._usable(row) else -1
        if row != self._current:
            self._current = row
            hand = Qt.CursorShape.PointingHandCursor if row >= 0 else Qt.CursorShape.ArrowCursor
            self.setCursor(hand)
            self.update()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        self._point(int(event.position().y()) // self._ROW)

    def leaveEvent(self, event: QEvent) -> None:
        self._point(-1)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        row = int(event.position().y()) // self._ROW
        if event.button() is Qt.MouseButton.LeftButton and self._usable(row):
            self.chosen.emit(self._keys[row])

    def focusInEvent(self, event: QFocusEvent) -> None:
        super().focusInEvent(event)
        if self._current < 0:
            self._point(next((r for r in range(len(self._keys)) if self._usable(r)), -1))

    def focusOutEvent(self, event: QFocusEvent) -> None:
        super().focusOutEvent(event)
        self._point(-1)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        step = {Qt.Key.Key_Down: 1, Qt.Key.Key_Up: -1}.get(Qt.Key(event.key()))
        if step:
            rows = range(self._current + step, len(self._items) if step > 0 else -1, step)
            self._point(next((r for r in rows if self._usable(r)), self._current))
        elif event.key() in PRESS_KEYS and self._usable(self._current):
            self.chosen.emit(self._keys[self._current])
        else:
            super().keyPressEvent(event)

    def sizeHint(self) -> QSize:
        return QSize(300, self._ROW * max(1, len(self._items)))

    def minimumSizeHint(self) -> QSize:
        return QSize(240, self.sizeHint().height())

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        metrics = self.fontMetrics()
        names = max((metrics.horizontalAdvance(n) for n, _, _ in self._items), default=0)
        left = names + Space.MD
        number = metrics.horizontalAdvance("00,000") + Space.SM
        room = max(20, self.width() - left - number)
        most = max((v for _, v, _ in self._items), default=0) or 1
        middle = Qt.AlignmentFlag.AlignVCenter
        for row, (name, value, token) in enumerate(self._items):
            top = row * self._ROW
            if row == self._current:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(theme().color("hover"))
                painter.drawRoundedRect(QRectF(0, top, self.width(), self._ROW), 4, 4)
            painter.setPen(theme().color("text_secondary"))
            painter.drawText(QRectF(0, top, names + 2, self._ROW), middle, name)
            wide = max(2.0, room * value / most) if value else 0
            if value:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(theme().color(token))
                painter.drawRoundedRect(QRectF(left, top + 8, wide, self._ROW - 16), 3, 3)
            painter.setPen(theme().color("text" if value else "text_muted"))
            painter.drawText(
                QRectF(left + wide + (Space.SM if value else 0), top, number, self._ROW),
                middle,
                f"{value:,}",
            )


def bars[K](finals: Mapping[K, int], order: Sequence[K], styles: Mapping) -> list:
    return [(key.label, finals.get(key, 0), styles[key][1]) for key in order]
