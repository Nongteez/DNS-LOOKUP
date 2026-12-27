"""How many domains line up with each selected provider, in one compact row."""

from __future__ import annotations

from collections.abc import Callable, Sequence

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QKeyEvent, QMouseEvent, QResizeEvent
from PySide6.QtWidgets import QFrame, QGridLayout, QHBoxLayout, QScrollArea, QVBoxLayout, QWidget

from dns_inspector.analysis.provider_statistics import ProviderCount
from dns_inspector.core.clock import plural
from dns_inspector.ui.components.basic import ElidedLabel, IconLabel, label, scroll
from dns_inspector.ui.components.provider_logo import LogoImages, ProviderLogo
from dns_inspector.ui.components.summary import PRESS_KEYS
from dns_inspector.ui.text import tooltip
from dns_inspector.ui.themes.tokens import Size, Space

NOT_USED_ICON = ("minus", "text_secondary")
_WIDTH = 176  # of one provider at least
_ROWS = 2  # more of them scroll


def _domains(count: ProviderCount) -> str:
    what = f"{plural(count.domains, 'domain')} of {count.total:,} "
    if count.provider:
        return f"{what}match {count.name}.\nA domain can match several providers."
    return f"{what}have sufficient DNS data, but match no selected provider."


class ProviderChip(QFrame):
    clicked = Signal()

    def __init__(self, count: ProviderCount, images: LogoImages, what: str) -> None:
        super().__init__()
        self.count = count
        self.setProperty("surface", "chip")
        self.setFixedHeight(Size.CONTROL)
        row = QHBoxLayout(self)
        row.setContentsMargins(Space.SM, 0, Space.SM, 0)
        row.setSpacing(Space.SM)
        if count.provider:
            logo = ProviderLogo(images, Size.LOGO_LIST)
            logo.show_logo(count.provider.provider_id, count.provider.logo, count.name)
            row.addWidget(logo)
        else:
            row.addWidget(IconLabel(*NOT_USED_ICON))
        self.name = ElidedLabel(count.name)
        row.addWidget(self.name, 1)
        self.domains = label(f"{count.domains:,}", "strong")
        row.addWidget(self.domains)
        self.share = label(count.share, "caption")
        row.addWidget(self.share)
        self.setToolTip(tooltip(what))
        self.name.setToolTip(tooltip(what))
        self.setAccessibleName(f"{count.name}: {count.domains:,}, {count.share}")

    def make_clickable(self) -> None:
        self.setProperty("clickable", True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if self.property("clickable") and event.button() is Qt.MouseButton.LeftButton:
            self.clicked.emit()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if self.property("clickable") and event.key() in PRESS_KEYS:
            self.clicked.emit()
            return
        super().keyPressEvent(event)


class ProviderBreakdown(QWidget):
    chosen = Signal(object)  # the ProviderCount that was clicked, when `clickable`

    def __init__(
        self,
        images: LogoImages,
        describe: Callable[[ProviderCount], str] = _domains,
        *,
        clickable: bool = False,
        title: str = "Provider Breakdown",
    ) -> None:
        super().__init__()
        self._images, self._describe, self._clickable = images, describe, clickable
        self.chips: list[ProviderChip] = []
        self._columns = 0
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(Space.XS)
        layout.addWidget(label(title, "caption"))
        self._area: QScrollArea = scroll(QWidget())
        layout.addWidget(self._area)
        self._counts: tuple[ProviderCount, ...] = ()

    def show_counts(self, counts: Sequence[ProviderCount]) -> None:
        self._counts = tuple(counts)
        body = QWidget()
        body.setObjectName("scrollBody")
        self._grid = QGridLayout(body)
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setSpacing(Space.SM)
        self._grid.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.chips = [
            ProviderChip(count, self._images, self._describe(count)) for count in self._counts
        ]
        if self._clickable:
            for chip in self.chips:
                chip.make_clickable()
                chip.clicked.connect(lambda c=chip.count: self.chosen.emit(c))
        self._area.setWidget(body)
        self._columns = 0
        self._arrange()

    def _arrange(self) -> None:
        count = len(self.chips)
        if not count:
            return
        fitting = max(1, (self.width() + Space.SM) // (_WIDTH + Space.SM))
        columns = min(count, fitting)
        if columns == self._columns:
            return
        for index in range(max(columns, self._columns)):
            self._grid.setColumnStretch(index, 1 if index < columns else 0)
        self._columns = columns
        for index, chip in enumerate(self.chips):
            self._grid.addWidget(chip, index // columns, index % columns)
        rows = min(_ROWS, -(-count // columns))
        self._area.setFixedHeight(rows * Size.CONTROL + (rows - 1) * Space.SM)

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._arrange()
