"""Summary cards: the counts of an inspection or an analysis."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QKeyEvent, QMouseEvent, QResizeEvent
from PySide6.QtWidgets import QFrame, QGridLayout, QHBoxLayout, QSizePolicy, QVBoxLayout, QWidget

from dns_inspector.ui.components.basic import DistributionBar, IconLabel, label, restyle
from dns_inspector.ui.status_style import Part
from dns_inspector.ui.text import tooltip
from dns_inspector.ui.themes.tokens import Space

PRESS_KEYS = (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space)


@dataclass(frozen=True, slots=True)
class Metric:
    name: str
    icon: str
    token: str = ""  # colour of the icon and number; empty for a plain total


class SummaryCard(QFrame):
    """Icon and number with the name below. A zero is muted, so it does not raise an alarm."""

    clicked = Signal()

    def __init__(self, metric: Metric) -> None:
        super().__init__()
        self.setProperty("surface", "card")
        self._token = metric.token
        layout = QVBoxLayout(self)
        layout.setContentsMargins(Space.MD, Space.SM, Space.SM, Space.SM)
        layout.setSpacing(0)
        top = QHBoxLayout()
        top.setSpacing(Space.SM)
        top.addWidget(
            IconLabel(metric.icon, metric.token or "text_secondary"),
            0,
            Qt.AlignmentFlag.AlignVCenter,
        )
        self.value = label("0", "metric")
        top.addWidget(self.value)
        top.addStretch()
        layout.addLayout(top)
        self.title = label(metric.name, "caption")
        layout.addWidget(self.title)
        self.set_value(0)

    def make_clickable(self, hint: str) -> None:
        """For the mouse and the keyboard, like a button."""
        self.setProperty("clickable", True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(tooltip(hint))
        self.setAccessibleName(f"{self.title.text()}. {hint}")

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if (
            self.property("clickable")
            and event.button() is Qt.MouseButton.LeftButton
            and self.rect().contains(event.position().toPoint())
        ):
            self.clicked.emit()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if self.property("clickable") and event.key() in PRESS_KEYS:
            self.clicked.emit()
            return
        super().keyPressEvent(event)

    def set_value(self, value: int) -> None:
        self.value.setText(f"{value:,}")
        self.value.setAccessibleName(f"{self.title.text()}: {value:,}")
        ink = (self._token or "text") if value else "zero"
        if self.value.property("ink") != ink:
            self.value.setProperty("ink", ink)
            restyle(self.value)


class SummaryCards(QWidget):
    """Equal cards in as many rows as the width needs, and a bar that shows the shares.

    Only counts that exclude each other belong in the bar.
    """

    def __init__(self, metrics: Sequence[Metric]) -> None:
        super().__init__()
        self.setAccessibleName("Summary")
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(Space.SM)
        self._grid = QGridLayout()
        self._grid.setSpacing(Space.SM)
        box.addLayout(self._grid)
        self.bar = DistributionBar()
        box.addWidget(self.bar)
        self.cards = {metric.name: SummaryCard(metric) for metric in metrics}
        self.values = {name: card.value for name, card in self.cards.items()}
        self.titles = {name: card.title for name, card in self.cards.items()}
        self.columns = 0
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self._arrange(len(metrics))

    def _arrange(self, columns: int) -> None:
        if columns == self.columns:
            return
        self.columns = columns
        for index, card in enumerate(self.cards.values()):
            self._grid.addWidget(card, index // columns, index % columns)
            self._grid.setColumnStretch(index, 1 if index < columns else 0)

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        count = len(self.cards)
        widest = max(card.sizeHint().width() for card in self.cards.values()) + Space.SM
        fitting = max(1, (self.width() + Space.SM) // widest)
        # Two even rows look better than a full row and a single card.
        self._arrange(count if fitting >= count else min(fitting, (count + 1) // 2))

    def set_values(self, values: Mapping[str, int], parts: Sequence[Part], total: int) -> None:
        for name, value in values.items():
            self.cards[name].set_value(value)
        self.bar.set_parts(parts, total)
