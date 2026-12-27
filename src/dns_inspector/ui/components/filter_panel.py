"""The Filter menu of an analysis: check boxes in sections, like the menu of DNS Results.

It stays open while options are selected, and scrolls when there are many.
"""

from __future__ import annotations

from collections.abc import Collection, Hashable, Mapping, Sequence

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import QCheckBox, QMenu, QVBoxLayout, QWidget, QWidgetAction

from dns_inspector.analysis.result_filter import (
    DNS_STATUS,
    NO_MATCH,
    PROVIDER,
    STATUS,
    FilterCategory,
    FilterOption,
)
from dns_inspector.models.lookup_result import LookupResult
from dns_inspector.ui.components.basic import Button, label, line, scroll
from dns_inspector.ui.components.provider_breakdown import NOT_USED_ICON
from dns_inspector.ui.components.provider_logo import LogoImages
from dns_inspector.ui.status_style import ANALYSIS_STYLE, LOOKUP_STYLE
from dns_inspector.ui.text import button_text, tooltip
from dns_inspector.ui.themes.theme import theme
from dns_inspector.ui.themes.tokens import Size, Space

WIDTH, MAX_HEIGHT, MIN_HEIGHT = 288, 480, 200
ABOVE = 360  # from the top of the window to the menu, and its border


class FilterPanel(QWidget):
    changed = Signal()

    def __init__(self, menu: QMenu, images: LogoImages, width: int = WIDTH) -> None:
        super().__init__()
        self._width = width
        self._images = images
        self._categories: Sequence[FilterCategory] = ()
        self._boxes: dict[tuple[str, Hashable], QCheckBox] = {}
        self._all: dict[str, QCheckBox] = {}
        self._quiet = False
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(Space.XS, 0, 0, 0)
        self._layout.setSpacing(Space.XS)
        self._area = scroll(QWidget())
        self._layout.addWidget(self._area, 1)
        self._layout.addWidget(line())
        reset = Button("Show all", variant="ghost", on_click=self.clear)
        self._layout.addWidget(reset, 0, Qt.AlignmentFlag.AlignLeft)
        self._action = QWidgetAction(menu)
        self._action.setDefaultWidget(self)
        menu.addAction(self._action)
        menu.aboutToShow.connect(self._fit)
        theme().changed.connect(self._set_icons)

    # -- content -----------------------------------------------------------------------

    def show_categories(self, categories: Sequence[FilterCategory]) -> None:
        """Selected options stay selected when the new categories still have them."""
        kept = self.chosen()
        self._categories = categories
        self._boxes, self._all = {}, {}
        body = QWidget()
        column = QVBoxLayout(body)
        column.setContentsMargins(Space.XS, Space.XS, Space.SM, Space.XS)
        column.setSpacing(2)
        for index, category in enumerate(categories):
            if index:
                column.addSpacing(Space.SM)
            column.addWidget(label(category.title, "caption"))
            if category.everything:
                box = QCheckBox(button_text(category.everything))
                box.setAccessibleName(f"{category.title}: {category.everything}")
                box.setChecked(not kept.get(category.key))
                box.clicked.connect(lambda _=False, key=category.key: self._clear_category(key))
                column.addWidget(box)
                self._all[category.key] = box
            for option in category.options:
                number = "" if option.count is None else f"  ({option.count:,})"
                name = self._short(option.label, number)
                box = QCheckBox(button_text(name + number))
                box.setAccessibleName(f"{category.title}: {option.label}{number}")
                if name != option.label:
                    box.setToolTip(tooltip(option.label))
                box.setChecked(option.key in kept.get(category.key, ()))
                box.setEnabled(option.count != 0 or box.isChecked())
                box.toggled.connect(self._toggled)
                column.addWidget(box)
                self._boxes[category.key, option.key] = box
        column.addStretch()
        body.setObjectName("scrollBody")
        self._area.setWidget(body)
        self._set_icons()
        self._fit()

    def _short(self, text: str, number: str = "") -> str:
        room = self._width - 90 - self.fontMetrics().horizontalAdvance(number)
        return self.fontMetrics().elidedText(text, Qt.TextElideMode.ElideRight, room)

    def _set_icons(self) -> None:
        for category in self._categories:
            for option in category.options:
                box = self._boxes[category.key, option.key]
                if option.provider:
                    provider = option.provider
                    icon = self._images.icon(provider.provider_id, provider.logo, Size.LOGO_CELL)
                    box.setIcon(icon)
                    box.setIconSize(QSize(Size.LOGO_CELL, Size.LOGO_CELL))
                elif style := option.icon or self._style(category, option):
                    box.setIcon(theme().icon(*style))
                    box.setIconSize(QSize(Size.ICON, Size.ICON))

    @staticmethod
    def _style(category: FilterCategory, option: FilterOption) -> tuple[str, str] | None:
        if category.key == STATUS:
            return ANALYSIS_STYLE[option.key]
        if category.key == DNS_STATUS:
            return LOOKUP_STYLE[LookupResult(0, "", "", option.key).state]
        if category.key == PROVIDER and option.key == NO_MATCH:
            return NOT_USED_ICON
        return None

    def _fit(self) -> None:
        """As high as the options need, but never higher than the window has room for."""
        window = self._action.parent().parentWidget().window()
        most = max(MIN_HEIGHT, min(MAX_HEIGHT, window.height() - ABOVE))
        needed = self._area.widget().sizeHint().height() + Size.CONTROL + 2 * Space.SM
        size = QSize(self._width, min(most, needed))
        if size != self.size():
            self.setFixedSize(size)
            self._action.setData(size)  # the menu measures its content again

    # -- selection ---------------------------------------------------------------------

    def box(self, category: str, key: Hashable) -> QCheckBox:
        return self._boxes[category, key]

    def chosen(self) -> dict[str, set[Hashable]]:
        found: dict[str, set[Hashable]] = {}
        for (category, key), box in self._boxes.items():
            if box.isChecked():
                found.setdefault(category, set()).add(key)
        return found

    def summary(self) -> str:
        """Text for the button: the one option, or how many there are."""
        names = [
            (c.key, o.label)
            for c in self._categories
            for o in c.options
            if self._boxes[c.key, o.key].isChecked()
        ]
        if not names:
            return "Filter"
        if len(names) == 1 and len(names[0][1]) <= 24:
            return names[0][1]
        if len(names) > 1 and all(category == STATUS for category, _ in names):
            return f"{len(names)} statuses"
        return "1 filter" if len(names) == 1 else f"{len(names)} filters"

    def clear(self) -> None:
        self.choose({})

    def choose(self, wanted: Mapping[str, Collection[Hashable]]) -> None:
        """Select exactly these options, as far as they exist."""
        self._quiet = True
        for (category, key), box in self._boxes.items():
            box.setChecked(key in wanted.get(category, ()))
        self._quiet = False
        self._toggled()

    def _clear_category(self, category: str) -> None:
        self.choose({c: keys for c, keys in self.chosen().items() if c != category})

    def _toggled(self) -> None:
        if self._quiet:
            return
        chosen = self.chosen()
        for category, box in self._all.items():
            box.setChecked(category not in chosen)
        self.changed.emit()
