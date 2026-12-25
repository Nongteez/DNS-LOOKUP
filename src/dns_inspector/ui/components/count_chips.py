"""Small counts in one row, for the state of an input. Results use `SummaryCards`."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from PySide6.QtCore import Qt
from PySide6.QtGui import QResizeEvent
from PySide6.QtWidgets import QFrame, QGridLayout, QHBoxLayout, QSizePolicy, QWidget

from dns_inspector.ui.components.basic import IconLabel, label, restyle
from dns_inspector.ui.text import tooltip
from dns_inspector.ui.themes.tokens import Size, Space


@dataclass(frozen=True, slots=True)
class Chip:
    key: str
    one: str
    many: str
    icon: str
    token: str = ""  # colour when the count is not zero; empty for a plain total
    hint: str = ""


class _CountChip(QFrame):
    def __init__(self, chip: Chip) -> None:
        super().__init__()
        self._chip = chip
        self.setProperty("surface", "chip")
        self.setFixedHeight(Size.CHIP)
        self.setToolTip(tooltip(chip.hint))
        row = QHBoxLayout(self)
        row.setContentsMargins(Space.SM, 0, Space.SM, 0)
        row.setSpacing(6)
        self._icon = IconLabel(chip.icon, "text_muted", 14)
        row.addWidget(self._icon)
        self._number = label("0", "strong")
        row.addWidget(self._number)
        self._name = label(chip.many, "caption")
        row.addWidget(self._name)

    def set_count(self, count: int) -> None:
        name = self._chip.one if count == 1 else self._chip.many
        self._number.setText(f"{count:,}")
        self._name.setText(name)
        self.setAccessibleName(f"{count:,} {name}")
        token = self._chip.token
        ink = (token or "text") if count else "zero"
        icon = (token or "text_secondary") if count else "text_muted"
        self._icon.set_icon(self._chip.icon, icon)
        if self._number.property("ink") != ink:
            self._number.setProperty("ink", ink)
            restyle(self._number)


class CountChips(QWidget):
    """Chips in one row, or in two when long numbers do not fit."""

    def __init__(self, chips: Sequence[Chip]) -> None:
        super().__init__()
        self._grid = QGridLayout(self)
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setSpacing(Space.SM)
        self._grid.setColumnStretch(len(chips), 1)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.chips = {chip.key: _CountChip(chip) for chip in chips}
        self._columns = 0
        self._arrange()

    def _arrange(self) -> None:
        widths = [chip.sizeHint().width() for chip in self.chips.values()]
        count = len(widths)
        fits = sum(widths) + Space.SM * (count - 1) <= self.width()
        columns = count if fits else (count + 1) // 2
        if columns != self._columns:
            self._columns = columns
            for index, chip in enumerate(self.chips.values()):
                self._grid.addWidget(
                    chip, index // columns, index % columns, Qt.AlignmentFlag.AlignLeft
                )
            self.updateGeometry()

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._arrange()

    def set_counts(self, counts: Mapping[str, int]) -> None:
        for key, count in counts.items():
            self.chips[key].set_count(count)
        self._arrange()

    def text(self) -> str:
        return ", ".join(chip.accessibleName() for chip in self.chips.values())
