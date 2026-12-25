"""Drop-down list of reference profiles: built-in presets, the user's own, and a new one."""

from __future__ import annotations

from collections.abc import Sequence

from PySide6.QtCore import QModelIndex, QRect, QSize, Qt, Signal
from PySide6.QtGui import QPainter, QStandardItem, QStandardItemModel
from PySide6.QtWidgets import QComboBox, QStyledItemDelegate, QStyleOptionViewItem

from dns_inspector.models.analysis_profile import AnalysisConfiguration
from dns_inspector.ui.components.basic import ignore_wheel
from dns_inspector.ui.components.provider_logo import LogoImages
from dns_inspector.ui.text import tooltip
from dns_inspector.ui.themes.theme import theme
from dns_inspector.ui.themes.tokens import Size, Space

_ID = Qt.ItemDataRole.UserRole + 1
_CREATE = "create"


class _Items(QStyledItemDelegate):
    """Marks the selected reference; Qt shows only what the pointer is over."""

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex) -> None:
        chosen = index.row() == self.parent().currentIndex()
        if chosen:
            option.rect = option.rect.adjusted(0, 0, -(Size.ICON + Space.SM), 0)
        super().paint(painter, option, index)
        if chosen:
            top = option.rect.top() + (option.rect.height() - Size.ICON) // 2
            area = QRect(option.rect.right() + Space.XS, top, Size.ICON, Size.ICON)
            theme().icon("check", "text").paint(painter, area)


class ReferenceSelector(QComboBox):
    chosen = Signal(str)  # configuration ID
    create_requested = Signal()

    def __init__(self, images: LogoImages, name: str, default_provider: str) -> None:
        super().__init__()
        self._images, self._default = images, default_provider
        self._shown: tuple[list, list, str] = ([], [], "")
        self._items = QStandardItemModel(self)
        self.setModel(self._items)
        self.setItemDelegate(_Items(self))
        self.setAccessibleName(name)
        self.setIconSize(QSize(Size.LOGO, Size.LOGO))
        self.setMinimumHeight(Size.LOGO + Space.SM)
        self.setMinimumContentsLength(12)
        self.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.setMaxVisibleItems(12)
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
        self._shown = (list(presets), list(own), current)
        self._items.clear()
        self._add_heading("Built-in Presets")
        for config in presets:
            self._add(config)
        self._add_heading("Custom Profiles")
        for config in own:
            self._add(config)
        create = QStandardItem(self._images.framed("plus"), "Create Reference Profile…")
        create.setData(_CREATE, _ID)
        create.setSizeHint(QSize(0, Size.LOGO + Space.SM))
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
        item.setSizeHint(QSize(0, 28))
        self._items.appendRow(item)

    def _add(self, config: AnalysisConfiguration) -> None:
        provider = config.values.get("provider") or self._default
        icon = self._images.icon(provider, config.values.get("logo", ""))
        shared = config.is_shared and config.id and not config.is_preset
        text = f"{config.name} (all profiles)" if shared else config.name
        item = QStandardItem(icon, text)
        item.setData(config.id, _ID)
        item.setToolTip(tooltip(text))
        item.setSizeHint(QSize(0, Size.LOGO + Space.SM))
        self._items.appendRow(item)

    def _activated(self, row: int) -> None:
        wanted = self._items.item(row).data(_ID)
        if wanted == _CREATE:
            self.select(self._shown[2])
            self.create_requested.emit()
        elif wanted is not None:
            self.chosen.emit(wanted)
