"""Choose one or more DNS resolvers. More than one server means a comparison."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QEvent, QObject, Qt, Signal
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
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
from dns_inspector.ui.components.provider_logo import LogoImages, ProviderLogo
from dns_inspector.ui.text import tooltip
from dns_inspector.ui.themes.tokens import Size, Space

CUSTOM_ICON = "server"  # also when the file of a built-in logo is missing


def resolver_logo(images: LogoImages, key: str, name: str, logo_id: str) -> ProviderLogo:
    """The logo of a resolver by its key; `logo_id` is the user's image, or empty."""
    logo = ProviderLogo(images, fallback="monitor" if key == SYSTEM.key else CUSTOM_ICON)
    logo.show_logo(key, logo_id, name)
    return logo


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


class OptionFrame(QFrame):
    """A frame with a check box. All of it can be clicked; the keyboard uses the check box."""

    def __init__(self) -> None:
        super().__init__()
        self.setProperty("surface", "option")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.check = QCheckBox()
        self.check.setProperty("compact", True)
        self.check.setFixedWidth(Size.ICON)  # the box only; the name follows the logo
        self.check.installEventFilter(self)

    def _highlight(self) -> None:
        on = self.check.isChecked()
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
            self.clicked()

    def clicked(self) -> None:
        self.check.toggle()


class ResolverRow(OptionFrame):
    changed = Signal()

    def __init__(
        self, resolver: Resolver, use: AddressUse | None, images: LogoImages, logo_id: str
    ) -> None:
        super().__init__()
        self.resolver = resolver
        self.setFixedHeight(Size.OPTION)
        row = QHBoxLayout(self)
        row.setContentsMargins(Space.SM, 0, Space.SM, 0)
        row.setSpacing(Space.SM)
        self.check.setToolTip(tooltip(resolver.name))
        row.addWidget(self.check)
        self.logo = resolver_logo(images, resolver.key, resolver.name, logo_id)
        row.addWidget(self.logo)
        text = QVBoxLayout()
        text.setSpacing(0)
        text.addStretch()
        self.name = ElidedLabel(resolver.name)
        text.addWidget(self.name)
        self.caption = ElidedLabel("", "caption")
        text.addWidget(self.caption)
        text.addStretch()
        row.addLayout(text, 1)
        self.address = AddressBox(resolver)
        self.address.set_use(use or AddressUse.PRIMARY)
        row.addWidget(self.address, 0, Qt.AlignmentFlag.AlignVCenter)
        self.check.setChecked(use is not None)
        self.check.toggled.connect(self._changed)
        self.address.currentIndexChanged.connect(self._changed)
        self._show_state()

    def full_width(self) -> int:
        """What the row needs to show its whole name beside the address box."""
        parts = (self.check, self.logo, self.address)
        for part in (*parts, self.name):
            part.ensurePolished()
        name = self.name.fontMetrics().horizontalAdvance(self.resolver.name) + 1
        return name + sum(max(p.sizeHint().width(), p.minimumWidth()) for p in parts) + 5 * Space.SM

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
        self._highlight()


class ResolverSelector(QWidget):
    changed = Signal()

    def __init__(self, images: LogoImages, logo_of: Callable[[str], str]) -> None:
        """`logo_of` gives the user's image for the key of a resolver, or nothing."""
        super().__init__()
        self._images, self._logo_of = images, logo_of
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
            row = ResolverRow(
                resolver, chosen.get(resolver.key), self._images, self._logo_of(resolver.key)
            )
            row.changed.connect(self.changed)
            self._list.addWidget(row)
            self.rows[resolver.key] = row

    def full_width(self) -> int:
        """Room for the names of the public servers. Names that users typed may be shortened."""
        known = [row for row in self.rows.values() if not row.resolver.is_custom]
        return max((row.full_width() for row in known), default=0)

    def config(self) -> DnsConfig:
        return DnsConfig.of(r.choice for r in self.rows.values() if r.check.isChecked())
