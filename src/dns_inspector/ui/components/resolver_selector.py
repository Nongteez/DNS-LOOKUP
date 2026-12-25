"""Choose one or more DNS resolvers. More than one server means a comparison."""

from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, Qt, Signal
from PySide6.QtGui import QMouseEvent, QResizeEvent
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from dns_inspector.models.resolver import (
    SYSTEM,
    AddressUse,
    DnsConfig,
    Resolver,
    ResolverChoice,
)
from dns_inspector.ui.components.basic import ElidedLabel, ignore_wheel, restyle
from dns_inspector.ui.text import tooltip
from dns_inspector.ui.themes.tokens import Size, Space


class AddressBox(QComboBox):
    """Primary, secondary or both addresses of one resolver."""

    def __init__(self, resolver: Resolver) -> None:
        super().__init__()
        ignore_wheel(self)
        self.setAccessibleName(f"Server address of {resolver.name}")
        self.addItem("Primary", AddressUse.PRIMARY)
        if resolver.secondary:
            self.addItem("Secondary", AddressUse.SECONDARY)
            self.addItem("Both", AddressUse.BOTH)
            both = f"{resolver.primary}, {resolver.secondary}"
            for index, hint in enumerate((resolver.primary, resolver.secondary, both)):
                self.setItemData(index, tooltip(hint), Qt.ItemDataRole.ToolTipRole)

    @property
    def use(self) -> AddressUse:
        return AddressUse(self.currentData() or AddressUse.PRIMARY)

    def set_use(self, use: AddressUse) -> None:
        self.setCurrentIndex(max(0, self.findData(use)))


class ResolverRow(QFrame):
    """The whole row can be clicked; the keyboard uses the check box."""

    changed = Signal()

    def __init__(self, resolver: Resolver, use: AddressUse | None) -> None:
        super().__init__()
        self.resolver = resolver
        self.setProperty("surface", "option")
        self.setFixedHeight(Size.OPTION)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        row = QHBoxLayout(self)
        row.setContentsMargins(Space.MD, 0, Space.SM, 0)
        row.setSpacing(Space.SM)
        text = QVBoxLayout()
        text.setSpacing(0)
        text.addStretch()
        self.check = QCheckBox()
        self.check.setProperty("compact", True)
        self.check.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.check.setToolTip(tooltip(resolver.name))
        self.check.installEventFilter(self)
        text.addWidget(self.check)
        self.caption = ElidedLabel("", "caption")
        self.caption.setContentsMargins(0, 0, 0, 0)
        below = QHBoxLayout()
        below.setContentsMargins(16 + Space.SM, 0, 0, 0)  # below the name, not below the box
        below.addWidget(self.caption)
        text.addLayout(below)
        text.addStretch()
        row.addLayout(text, 1)
        self.address = AddressBox(resolver)
        self.address.set_use(use or AddressUse.PRIMARY)
        row.addWidget(self.address, 0, Qt.AlignmentFlag.AlignVCenter)
        self.check.setChecked(use is not None)
        self.check.toggled.connect(self._changed)
        self.address.currentIndexChanged.connect(self._changed)
        self._show_state()

    @property
    def choice(self) -> ResolverChoice:
        return ResolverChoice(self.resolver, self.address.use)

    def _changed(self) -> None:
        self._show_state()
        self.changed.emit()

    def _show_state(self) -> None:
        on = self.check.isChecked()
        self.address.setVisible(on and self.address.count() > 1)
        servers = ", ".join(t.server for t in self.choice.targets)
        if self.resolver.is_system:
            self.caption.setText("Set by this computer or its VPN")
        else:
            kind = "Custom  ·  " if self.resolver.is_custom else ""
            self.caption.setText(f"{kind}{servers or 'No address'}")
        self.check.setAccessibleName(f"{self.resolver.name}, {self.caption.text()}")
        if self.property("on") != on:
            self.setProperty("on", on)
            restyle(self)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if event.type() in (QEvent.Type.FocusIn, QEvent.Type.FocusOut):
            by_keyboard = event.type() is QEvent.Type.FocusIn and event.reason() in (
                Qt.FocusReason.TabFocusReason,
                Qt.FocusReason.BacktabFocusReason,
            )
            self.setProperty("ring", by_keyboard)
            restyle(self)
        return super().eventFilter(watched, event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        inside = self.rect().contains(event.position().toPoint())
        if event.button() is Qt.MouseButton.LeftButton and inside:
            self.check.toggle()

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._elide()

    def _elide(self) -> None:
        self.layout().activate()
        room = self.check.width() - 16 - Space.SM
        name = self.check.fontMetrics().elidedText(
            self.resolver.name, Qt.TextElideMode.ElideRight, max(40, room)
        )
        self.check.setText(name.replace("&", "&&"))


class ResolverSelector(QWidget):
    changed = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.rows: dict[str, ResolverRow] = {}
        self._list = QVBoxLayout(self)
        self._list.setContentsMargins(0, 0, 0, 0)
        self._list.setSpacing(Space.XS)
        self.load(DnsConfig(), [SYSTEM])

    def load(self, config: DnsConfig, resolvers: list[Resolver]) -> None:
        """Show a configuration. A resolver that was deleted stays available for it."""
        known = {r.key for r in resolvers}
        chosen = {c.resolver.key: c.use for c in config.normalized().choices}
        kept = [c.resolver for c in config.choices if c.resolver.key not in known]
        for row in self.rows.values():
            row.hide()
            self._list.removeWidget(row)
            row.deleteLater()
        self.rows = {}
        for resolver in (*resolvers, *kept):
            row = ResolverRow(resolver, chosen.get(resolver.key))
            row.changed.connect(self.changed)
            self._list.addWidget(row)
            self.rows[resolver.key] = row

    def config(self) -> DnsConfig:
        return DnsConfig.of(r.choice for r in self.rows.values() if r.check.isChecked())
