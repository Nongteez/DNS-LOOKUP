"""Choose one DNS resolver, or several to compare."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QGridLayout,
    QHBoxLayout,
    QRadioButton,
    QVBoxLayout,
    QWidget,
)

from waf_dns_inspector.models.resolver import (
    SYSTEM,
    AddressUse,
    DnsConfig,
    DnsMode,
    Resolver,
    ResolverChoice,
)
from waf_dns_inspector.ui.components.basic import ignore_wheel, label
from waf_dns_inspector.ui.themes.tokens import Space


class AddressBox(QComboBox):
    """Primary, secondary or both addresses of one resolver."""

    def __init__(self, resolver: Resolver, *, allow_both: bool) -> None:
        super().__init__()
        ignore_wheel(self)
        self.setAccessibleName(f"Server address of {resolver.name}")
        if resolver.is_system:
            self.addItem("This computer", AddressUse.PRIMARY)
        else:
            self.addItem(resolver.primary or "No address", AddressUse.PRIMARY)
        if resolver.secondary:
            self.addItem(resolver.secondary, AddressUse.SECONDARY)
            if allow_both:
                self.addItem("Both addresses", AddressUse.BOTH)
        for index, name in enumerate(("Primary server", "Secondary server", "Primary, secondary")):
            if index < self.count() and not resolver.is_system:
                self.setItemData(index, name, Qt.ItemDataRole.ToolTipRole)

    @property
    def use(self) -> AddressUse:
        return AddressUse(self.currentData() or AddressUse.PRIMARY)

    def set_use(self, use: AddressUse) -> None:
        self.setCurrentIndex(max(0, self.findData(use)))


class ResolverSelector(QWidget):
    changed = Signal()

    def __init__(self) -> None:
        super().__init__()
        self._loading = False
        self._resolvers: list[Resolver] = [SYSTEM]
        self.rows: dict[str, tuple[QCheckBox, AddressBox]] = {}
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(Space.SM)
        modes = QHBoxLayout()
        modes.setSpacing(Space.LG)
        self.single = QRadioButton("Single resolver")
        self.compare = QRadioButton("Compare resolvers")
        self._group = QButtonGroup(self)
        for button in (self.single, self.compare):
            self._group.addButton(button)
            modes.addWidget(button)
        modes.addStretch()
        layout.addLayout(modes)

        self._single_page = QWidget()
        row = QHBoxLayout(self._single_page)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(Space.SM)
        self.resolver = QComboBox()
        self.resolver.setAccessibleName("DNS resolver")
        ignore_wheel(self.resolver)
        row.addWidget(self.resolver, 3)
        self._address_slot = QHBoxLayout()
        row.addLayout(self._address_slot, 2)
        self.address = AddressBox(SYSTEM, allow_both=False)
        self._address_slot.addWidget(self.address)
        layout.addWidget(self._single_page)

        self._compare_page = QWidget()
        self._list = QVBoxLayout(self._compare_page)
        self._list.setContentsMargins(0, 0, 0, 0)
        self._list.setSpacing(Space.SM)
        self._list.addWidget(
            label(
                "Every domain is looked up once with each server you select.", "caption", wrap=True
            )
        )
        self._grid_host = QWidget()
        self._list.addWidget(self._grid_host)
        layout.addWidget(self._compare_page)

        self.compare.toggled.connect(self._mode_changed)
        self.resolver.currentIndexChanged.connect(self._resolver_changed)

    # -- data ---------------------------------------------------------------------

    def load(self, config: DnsConfig, resolvers: list[Resolver]) -> None:
        """Show a configuration. A resolver that was deleted stays available for it."""
        self._loading = True
        known = {r.key for r in resolvers}
        self._resolvers = [
            *resolvers,
            *(c.resolver for c in config.choices if c.resolver.key not in known),
        ]
        chosen = {c.resolver.key: c.use for c in config.choices}
        self.resolver.clear()
        for resolver in self._resolvers:
            self.resolver.addItem(resolver.name, resolver.key)
        first = config.choices[0] if config.choices else ResolverChoice()
        self.resolver.setCurrentIndex(max(0, self.resolver.findData(first.resolver.key)))
        self._show_address(first.use)
        self._build_rows(chosen if config.is_compare else {})
        self.compare.setChecked(config.is_compare)
        self.single.setChecked(not config.is_compare)
        self._show_mode()
        self._loading = False

    def config(self) -> DnsConfig:
        if not self.compare.isChecked():
            return DnsConfig(choices=(ResolverChoice(self._current(), self.address.use),))
        choices = (
            ResolverChoice(resolver, self.rows[resolver.key][1].use)
            for resolver in self._resolvers
            if self.rows[resolver.key][0].isChecked()
        )
        return DnsConfig(DnsMode.COMPARE, tuple(choices))

    def _current(self) -> Resolver:
        return self._resolvers[max(0, self.resolver.currentIndex())]

    # -- construction of the variable parts ------------------------------------------

    def _build_rows(self, chosen: dict[str, AddressUse]) -> None:
        host = QWidget()
        grid = QGridLayout(host)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(Space.SM)
        grid.setVerticalSpacing(Space.XS)
        grid.setColumnStretch(0, 3)
        grid.setColumnStretch(1, 2)
        self.rows = {}
        for index, resolver in enumerate(self._resolvers):
            check = QCheckBox(resolver.name.replace("&", "&&"))
            check.setChecked(resolver.key in chosen)
            address = AddressBox(resolver, allow_both=True)
            address.set_use(chosen.get(resolver.key, AddressUse.PRIMARY))
            address.setEnabled(check.isChecked() and not resolver.is_system)
            check.toggled.connect(
                lambda on, box=address, r=resolver: box.setEnabled(on and not r.is_system)
            )
            check.toggled.connect(self._changed)
            address.currentIndexChanged.connect(self._changed)
            grid.addWidget(check, index, 0)
            grid.addWidget(address, index, 1)
            self.rows[resolver.key] = (check, address)
        self._list.replaceWidget(self._grid_host, host)
        self._grid_host.hide()
        self._grid_host.deleteLater()
        self._grid_host = host

    def _show_address(self, use: AddressUse) -> None:
        box = AddressBox(self._current(), allow_both=False)
        box.set_use(use)
        box.setEnabled(box.count() > 1)
        box.setVisible(not self._current().is_system)
        box.currentIndexChanged.connect(self._changed)
        self._address_slot.replaceWidget(self.address, box)
        self.address.hide()
        self.address.deleteLater()
        self.address = box

    # -- changes ------------------------------------------------------------------------

    def _show_mode(self) -> None:
        self._single_page.setVisible(not self.compare.isChecked())
        self._compare_page.setVisible(self.compare.isChecked())

    def _mode_changed(self, comparing: bool) -> None:
        if self._loading:
            return
        if comparing and not any(check.isChecked() for check, _ in self.rows.values()):
            for key in (SYSTEM.key, self._current().key):
                self.rows[key][0].setChecked(True)
        self._show_mode()
        self._changed()

    def _resolver_changed(self) -> None:
        if not self._loading:
            self._show_address(AddressUse.PRIMARY)
            self._changed()

    def _changed(self) -> None:
        if not self._loading:
            self.changed.emit()
