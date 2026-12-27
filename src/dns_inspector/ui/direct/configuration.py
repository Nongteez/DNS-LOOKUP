"""What is tested, how, and for whom. Everything is saved with the profile while typing."""

from __future__ import annotations

from PySide6.QtCore import QSize, QTimer, Signal
from PySide6.QtWidgets import (
    QFormLayout,
    QGridLayout,
    QHBoxLayout,
    QLineEdit,
    QSpinBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from dns_inspector.app import AppContext
from dns_inspector.core.errors import AppError
from dns_inspector.models.direct_access import DirectProfile
from dns_inspector.models.resolver import AddressUse, DnsConfig, ResolverChoice
from dns_inspector.services.direct_inspector import LIMITS
from dns_inspector.services.direct_route import RouteJudge
from dns_inspector.ui.actions import Notify
from dns_inspector.ui.components.basic import (
    Banner,
    Button,
    TabBar,
    ignore_wheel,
    label,
    panel,
    scroll,
)
from dns_inspector.ui.dialogs.base import show_error
from dns_inspector.ui.dialogs.resolver_dialog import CustomDnsDialog
from dns_inspector.ui.direct.inventory import InventoryPanel
from dns_inspector.ui.direct.parts import choice
from dns_inspector.ui.themes.tokens import Size, Space

INVENTORY, SETTINGS, DETAILS = range(3)
_SPINS = (
    ("timeout_s", "Timeout", " s", 1, "For each request, until the answer is complete"),
    ("retries", "Retries", "", 1, "Only after a timeout or a network error"),
    ("workers", "Applications at the same time", "", 1, "The origins of one follow each other"),
    ("interval_ms", "Interval between requests", " ms", 100, "At least; for all of them together"),
)


class DirectConfiguration(QWidget):
    changed = Signal()

    def __init__(self, context: AppContext, notify: Notify) -> None:
        super().__init__()
        self._context = context
        self._profile: DirectProfile | None = None
        self._loading = False
        self._dirty = False
        self._judge = RouteJudge([])
        self._save = QTimer(self, singleShot=True, interval=600)
        self._save.timeout.connect(self.flush)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(Space.MD)
        self.tabs = TabBar(
            [("Applications", "list-checks"), ("Inspection Settings", "sliders-horizontal"),
             ("Profile Details", "folder")],
            secondary=True,
        )  # fmt: skip
        self.tabs.changed.connect(self.show_part)
        layout.addWidget(self.tabs)
        self.inventory = InventoryPanel(context, notify)
        self.inventory.changed.connect(self.edited)
        self._parts = QStackedWidget()
        for part in (self.inventory, scroll(self._settings()), scroll(self._details())):
            self._parts.addWidget(part)
        layout.addWidget(self._parts, 1)
        self.show_part(INVENTORY)

    def show_part(self, index: int) -> None:
        self.inventory.commit()
        self.tabs.select(index)
        self._parts.setCurrentIndex(index)
        if index == SETTINGS:
            self.load_providers()  # Cloud WAF Analysis can have new ones
        if index == DETAILS and self._profile:
            self._show_details(self._profile)  # the Reports tab can change the customer

    # -- construction ---------------------------------------------------------------------

    def _settings(self) -> QWidget:
        body = QWidget()
        page = QVBoxLayout(body)
        page.setContentsMargins(0, 0, Space.SM, 0)
        outer = QHBoxLayout()
        outer.setSpacing(Space.LG)
        page.addLayout(outer)
        page.addStretch()
        frame, box = panel()
        box.addWidget(label("Requests", "section"))
        grid = QGridLayout()
        grid.setHorizontalSpacing(Space.MD)
        grid.setVerticalSpacing(Space.SM)
        grid.setColumnStretch(0, 1)
        self.spins: dict[str, QSpinBox] = {}
        for row, (key, title, suffix, step, hint) in enumerate(_SPINS):
            text = QVBoxLayout()
            text.setSpacing(0)
            text.addWidget(label(title))
            text.addWidget(label(hint, "caption", wrap=True))
            spin = QSpinBox()
            spin.setRange(*LIMITS[key])
            spin.setSingleStep(step)
            spin.setSuffix(suffix)
            spin.setFixedWidth(110)
            ignore_wheel(spin)
            spin.setAccessibleName(title)
            spin.setAccessibleDescription(hint)
            spin.valueChanged.connect(self.edited)
            grid.addLayout(text, row, 0)
            grid.addWidget(spin, row, 1)
            self.spins[key] = spin
        box.addLayout(grid)
        box.addWidget(
            label(
                "Each application gets one DNS lookup and one HTTP GET request, and one more GET "
                "request for each origin. Redirects are recorded and not followed. Certificates "
                "are always checked. No cookies or credentials are sent.",
                "caption",
                wrap=True,
            )
        )
        box.addStretch()
        outer.addWidget(frame, 1)
        frame, box = panel()
        heading = QHBoxLayout()
        heading.addWidget(label("DNS verification", "section"))
        heading.addStretch()
        heading.addWidget(Button("Custom DNS…", "plus", on_click=self._custom_dns))
        box.addLayout(heading)
        box.addWidget(label("Expected provider", "strong"))
        self.provider = choice("Expected provider", [("Radware", "Radware")])
        self.provider.setIconSize(QSize(Size.LOGO_CELL, Size.LOGO_CELL))
        ignore_wheel(self.provider)
        self.provider.currentIndexChanged.connect(self._provider_changed)
        box.addWidget(self.provider)
        self.provider_hint = label("", "caption", wrap=True)
        box.addWidget(self.provider_hint)
        box.addSpacing(Space.SM)
        box.addWidget(label("DNS server", "strong"))
        self.resolver = choice("DNS server", [("System default", None)])
        ignore_wheel(self.resolver)
        self.resolver.currentIndexChanged.connect(self._resolver_changed)
        box.addWidget(self.resolver)
        self.public_note = Banner(
            "warning",
            "This public server receives the domain names. You are asked before every inspection.",
        )
        box.addWidget(self.public_note)
        box.addSpacing(Space.SM)
        box.addWidget(label("Testing network", "strong"))
        self.network = QLineEdit()
        self.network.setAccessibleName("Testing network")
        self.network.setPlaceholderText("For example: Office network, outside the data centre")
        self.network.setMaxLength(200)
        self.network.textChanged.connect(self.edited)
        box.addWidget(self.network)
        box.addWidget(
            label(
                "Where you test from decides what can be reached. It is shown in the reports.",
                "caption",
                wrap=True,
            )
        )
        box.addStretch()
        outer.addWidget(frame, 1)
        return body

    def _details(self) -> QWidget:
        body = QWidget()
        outer = QVBoxLayout(body)
        outer.setContentsMargins(0, 0, Space.SM, 0)
        frame, box = panel()
        frame.setMaximumWidth(640)
        box.addWidget(label("Profile details", "section"))
        form = QFormLayout()
        form.setHorizontalSpacing(Space.LG)
        form.setVerticalSpacing(Space.SM)
        self.texts: dict[str, QLineEdit] = {}
        for key, title, hint in (
            ("name", "Profile name", ""),
            ("customer", "Customer name", "Shown in the reports"),
            ("environment", "Environment", "For example: Production"),
            ("description", "Description", ""),
        ):
            field = QLineEdit()
            field.setAccessibleName(title)
            field.setPlaceholderText(hint)
            field.setMaxLength(200 if key == "name" else 1000)
            field.textChanged.connect(self.edited)
            form.addRow(label(title, "secondary"), field)
            self.texts[key] = field
        box.addLayout(form)
        self.name_error = label("", "error", wrap=True)
        box.addWidget(self.name_error)
        box.addWidget(
            label("Logos, language and the other report preferences are on the Reports tab.",
                  "caption", wrap=True)
        )  # fmt: skip
        outer.addWidget(frame)
        outer.addStretch()
        return body

    # -- data ------------------------------------------------------------------------------

    def load(self, profile: DirectProfile) -> None:
        self._loading = True
        self._dirty = False
        self._profile = profile
        self.inventory.load(profile.applications)
        for key, spin in self.spins.items():
            spin.setValue(getattr(profile.settings, key))
        self.network.setText(profile.settings.network)
        self._load_resolvers()
        self.load_providers()
        self._show_details(profile)
        self.name_error.setText("")
        self._loading = False
        self.show_part(INVENTORY)

    def _show_details(self, profile: DirectProfile) -> None:
        before, self._loading = self._loading, True
        self.texts["name"].setText(profile.name)
        self.texts["customer"].setText(profile.report.customer)
        self.texts["environment"].setText(profile.environment)
        self.texts["description"].setText(profile.description)
        self._loading = before

    def load_providers(self) -> None:
        """The providers of Cloud WAF Analysis: the built-in ones and those of the user."""
        if self._profile is None:
            return
        before, self._loading = self._loading, True
        self._judge = RouteJudge(self._context.analyses.provider_references()[0])
        wanted = self._profile.settings.expected_provider
        listed = list(self._judge.providers)
        if wanted.casefold() not in {p.name.casefold() for p in listed}:
            listed.append(self._judge.expected(wanted))  # a name without rules is kept
        self.provider.clear()
        for provider in listed:
            icon = self.inventory.images.icon(provider.provider_id, provider.logo, Size.LOGO_CELL)
            self.provider.addItem(icon, provider.name, provider.name)
            if provider.name.casefold() == wanted.casefold():
                self.provider.setCurrentIndex(self.provider.count() - 1)
        self._loading = before
        self._show_provider()

    def _show_provider(self) -> None:
        name = self.provider.currentData() or ""
        provider = self._judge.expected(name)
        self.inventory.set_providers(self._judge, name)
        rules = ", ".join(provider.references)
        self.provider_hint.setText(
            f"For every application that names no other one. Mapping rules: {rules}. Add your "
            "own provider, rules and logo in Cloud WAF Analysis."
            if rules
            else "No mapping rule is known for this provider, so routes cannot be verified. Add a "
            "reference profile in Cloud WAF Analysis."
        )

    def _provider_changed(self) -> None:
        if self.provider.count() and not self._loading:
            self._show_provider()
            self.edited()

    def _load_resolvers(self) -> None:
        assert self._profile
        before, self._loading = self._loading, True
        resolvers = self._context.resolvers.available()
        config = self._profile.settings.dns.with_resolvers(resolvers)
        chosen = config.choices[0]
        known = {r.key for r in resolvers}
        listed = resolvers if chosen.resolver.key in known else [*resolvers, chosen.resolver]
        self.resolver.clear()
        for resolver in listed:
            uses = [AddressUse.PRIMARY] + ([AddressUse.SECONDARY] if resolver.secondary else [])
            for use in uses:
                option = ResolverChoice(resolver, use)
                self.resolver.addItem(option.targets[0].label, option)
                if resolver.key == chosen.resolver.key and use is chosen.use:
                    self.resolver.setCurrentIndex(self.resolver.count() - 1)
        self._loading = before
        self._show_public()

    def _show_public(self) -> None:
        option = self.resolver.currentData()
        self.public_note.setVisible(bool(option and option.targets[0].is_public))

    def _resolver_changed(self) -> None:
        self._show_public()
        self.edited()

    def _custom_dns(self) -> None:
        CustomDnsDialog(self, self._context.resolvers, self._context.logos).exec()
        self._load_resolvers()
        self.edited()

    def edited(self) -> None:
        if not self._loading:
            self._dirty = True
            self._save.start()
            self._read()
            self.changed.emit()

    def _read(self) -> None:
        """Take the fields over into the profile, which the other tabs use as well."""
        profile = self._profile
        if profile is None:
            return
        profile.applications = list(self.inventory.applications)
        for key, spin in self.spins.items():
            setattr(profile.settings, key, spin.value())
        profile.settings.network = self.network.text().strip()
        profile.settings.expected_provider = (
            self.provider.currentData() or profile.settings.expected_provider
        )
        if option := self.resolver.currentData():
            profile.settings.dns = DnsConfig(choices=(option,))
        profile.report.customer = self.texts["customer"].text().strip()
        profile.environment = self.texts["environment"].text().strip()
        profile.description = self.texts["description"].text().strip()

    def report_edited(self) -> None:
        """The Reports tab changed the report settings of the same profile."""
        if self._profile:
            self._show_details(self._profile)
            self._dirty = True
            self._save.start()

    def flush(self) -> bool:
        """Store pending edits. False when that failed."""
        self.inventory.commit()
        self._save.stop()
        if not self._dirty or self._profile is None:
            return True
        self._read()
        before, self._profile.name = self._profile.name, self.texts["name"].text()
        try:
            self._context.direct.save(self._profile)
        except AppError as exc:
            # Mostly the name. Everything else must not be lost because of it.
            self._profile.name = before
            self.name_error.setText(str(exc))
            try:
                self._context.direct.save(self._profile)
            except AppError as problem:
                show_error(self, str(problem), "The profile could not be saved")
                return False
        else:
            self.name_error.setText("")
        self._dirty = False
        self.changed.emit()
        return True

    def discard(self) -> None:
        self._save.stop()
        self._dirty = False
        self._profile = None
