"""Drop-down list of reference profiles: none, built-in presets, the user's own, a new one."""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence

from PySide6.QtCore import QModelIndex, QRect, QSize, Qt, Signal
from PySide6.QtGui import QPainter, QStandardItem, QStandardItemModel
from PySide6.QtWidgets import QComboBox, QStyledItemDelegate, QStyleOptionViewItem

from dns_inspector.analysis.providers import NOT_USED
from dns_inspector.analysis.registry import rule_module
from dns_inspector.models.analysis_profile import AnalysisConfiguration
from dns_inspector.ui.components.basic import ignore_wheel
from dns_inspector.ui.components.provider_logo import LogoImages
from dns_inspector.ui.text import tooltip
from dns_inspector.ui.themes.theme import theme
from dns_inspector.ui.themes.tokens import Size, Space

_ID = Qt.ItemDataRole.UserRole + 1
_CREATE = "create"
_LINE = Qt.ItemDataRole.UserRole + 2  # a line above this item starts a new section
_ITEM = Size.LOGO_LIST + Space.SM


class _Items(QStyledItemDelegate):
    """Marks the selected reference; Qt shows only what the pointer is over."""

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex) -> None:
        full = option.rect.right()
        chosen = index.row() == self.parent().currentIndex()
        if chosen:
            option.rect = option.rect.adjusted(0, 0, -(Size.ICON + Space.SM), 0)
        super().paint(painter, option, index)
        if chosen:
            top = option.rect.top() + (option.rect.height() - Size.ICON) // 2
            area = QRect(option.rect.right() + Space.XS, top, Size.ICON, Size.ICON)
            theme().icon("check", "text").paint(painter, area)
        if index.data(_LINE):
            painter.setPen(theme().color("border"))
            painter.drawLine(option.rect.left(), option.rect.top(), full, option.rect.top())


def reference_names(configs: Sequence[AnalysisConfiguration]) -> dict[str, str]:
    """Texts by ID. Data of earlier versions may have the same name on two tabs."""
    count = Counter(c.name.casefold() for c in configs if not c.is_preset)
    names = {}
    for config in configs:
        notes = ["all profiles"] if config.is_shared and config.id and not config.is_preset else []
        if count[config.name.casefold()] > 1 and not config.is_preset:
            notes.append(rule_module(config.module_id).name)
        names[config.id] = f"{config.name} ({', '.join(notes)})" if notes else config.name
    return names


class ReferenceSelector(QComboBox):
    chosen = Signal(str)  # configuration ID
    create_requested = Signal()

    def __init__(self, images: LogoImages, name: str) -> None:
        super().__init__()
        self._images = images
        self._shown: tuple[list, list, str] = ([], [], "")
        self._items = QStandardItemModel(self)
        self.setModel(self._items)
        self.setItemDelegate(_Items(self))
        self.setAccessibleName(name)
        self.setIconSize(QSize(Size.LOGO_LIST, Size.LOGO_LIST))
        self.setMinimumHeight(Size.CONTROL)
        self.setMinimumContentsLength(12)
        self.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.setMaxVisibleItems(14)
        ignore_wheel(self)
        self.activated.connect(self._activated)
        theme().changed.connect(self._repaint)

    def _repaint(self) -> None:
        self.show_references(*self._shown)

    def show_references(
        self,
        presets: Sequence[AnalysisConfiguration],
        own: Sequence[AnalysisConfiguration],
        current: str,
    ) -> None:
        """`current` is empty when no reference is used."""
        self._shown = (list(presets), list(own), current)
        self._items.clear()
        none = QStandardItem(self._images.framed("minus", Size.LOGO_LIST), NOT_USED)
        none.setData("", _ID)
        none.setToolTip("Compare with rules that you enter yourself. Matches name no provider.")
        none.setSizeHint(QSize(0, _ITEM))
        self._items.appendRow(none)
        self._add_heading("Built-in Presets")
        for config in presets:
            self._add(config, config.name)
        self._add_heading("Custom Profiles")
        names = reference_names(own)
        for config in own:
            self._add(config, names[config.id])
        create = QStandardItem(
            self._images.framed("plus", Size.LOGO_LIST), "Create Reference Profile…"
        )
        create.setData(_CREATE, _ID)
        create.setData(True, _LINE)
        create.setSizeHint(QSize(0, _ITEM))
        self._items.appendRow(create)
        self.select(current)

    def select(self, config_id: str) -> None:
        for row in range(self._items.rowCount()):
            if self._items.item(row).data(_ID) == config_id:
                self.setCurrentIndex(row)
        self.setToolTip(tooltip(self.currentText()))

    def _add_heading(self, text: str) -> None:
        item = QStandardItem(text)
        item.setFlags(Qt.ItemFlag.NoItemFlags)
        font = self.font()
        font.setBold(True)
        item.setFont(font)
        item.setForeground(theme().color("text_muted"))
        item.setSizeHint(QSize(0, _ITEM))
        item.setData(True, _LINE)
        self._items.appendRow(item)

    def _add(self, config: AnalysisConfiguration, text: str) -> None:
        provider = config.values.get("provider", "")
        icon = self._images.icon(provider, config.values.get("logo", ""), Size.LOGO_LIST)
        item = QStandardItem(icon, text)
        item.setData(config.id, _ID)
        item.setToolTip(tooltip(text))
        item.setSizeHint(QSize(0, _ITEM))
        self._items.appendRow(item)

    def _activated(self, row: int) -> None:
        wanted = self._items.item(row).data(_ID)
        if wanted == _CREATE:
            self.select(self._shown[2])
            self.create_requested.emit()
        elif wanted is not None:
            self.chosen.emit(wanted)
