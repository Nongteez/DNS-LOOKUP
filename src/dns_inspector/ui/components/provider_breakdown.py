"""How many domains line up with each selected provider, in one compact row."""

from __future__ import annotations

from collections.abc import Sequence

from PySide6.QtCore import Qt
from PySide6.QtGui import QResizeEvent
from PySide6.QtWidgets import QFrame, QGridLayout, QHBoxLayout, QScrollArea, QVBoxLayout, QWidget

from dns_inspector.analysis.provider_statistics import ProviderCount
from dns_inspector.core.clock import plural
from dns_inspector.ui.components.basic import ElidedLabel, IconLabel, label, scroll
from dns_inspector.ui.components.provider_logo import LogoImages, ProviderLogo
from dns_inspector.ui.text import tooltip
from dns_inspector.ui.themes.tokens import Size, Space

NOT_USED_ICON = ("minus", "text_secondary")
_WIDTH = 176  # of one provider at least
_ROWS = 2  # more of them scroll


class ProviderChip(QFrame):
    def __init__(self, count: ProviderCount, images: LogoImages) -> None:
        super().__init__()
        self.setProperty("surface", "chip")
        self.setFixedHeight(Size.CONTROL)
        row = QHBoxLayout(self)
        row.setContentsMargins(Space.SM, 0, Space.SM, 0)
        row.setSpacing(Space.SM)
        if count.provider:
            logo = ProviderLogo(images, Size.LOGO_LIST)
            logo.show_logo(count.provider.provider_id, count.provider.logo, count.name)
            row.addWidget(logo)
            what = f"{plural(count.domains, 'domain')} of {count.total:,} match {count.name}."
            what += "\nA domain can match several providers."
        else:
            row.addWidget(IconLabel(*NOT_USED_ICON))
            what = (
                f"{plural(count.domains, 'domain')} of {count.total:,} have sufficient DNS data, "
                "but match no selected provider."
            )
        self.name = ElidedLabel(count.name)
        row.addWidget(self.name, 1)
        self.domains = label(f"{count.domains:,}", "strong")
        row.addWidget(self.domains)
        self.share = label(count.share, "caption")
        row.addWidget(self.share)
        self.setToolTip(tooltip(what))
        self.name.setToolTip(tooltip(what))
        self.setAccessibleName(f"{count.name}: {count.domains:,}, {count.share}")


class ProviderBreakdown(QWidget):
    def __init__(self, images: LogoImages) -> None:
        super().__init__()
        self._images = images
        self.chips: list[ProviderChip] = []
        self._columns = 0
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(Space.XS)
        layout.addWidget(label("Provider Breakdown", "caption"))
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
        self.chips = [ProviderChip(count, self._images) for count in self._counts]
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
