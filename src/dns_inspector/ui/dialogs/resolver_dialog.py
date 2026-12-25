"""Saved custom DNS resolvers, and the consent for public ones."""

from __future__ import annotations

from collections.abc import Sequence

from PySide6.QtWidgets import QHBoxLayout, QLineEdit, QStackedLayout, QVBoxLayout, QWidget

from dns_inspector.core.clock import plural
from dns_inspector.core.errors import AppError
from dns_inspector.models.resolver import DnsTarget, Resolver
from dns_inspector.services.logo_service import LogoService
from dns_inspector.services.resolver_service import ResolverService
from dns_inspector.ui.components.basic import Button, EmptyState, label
from dns_inspector.ui.components.logo_picker import LogoPicker
from dns_inspector.ui.components.provider_logo import LogoImages
from dns_inspector.ui.components.resolver_selector import CUSTOM_ICON
from dns_inspector.ui.components.table import DataTable
from dns_inspector.ui.dialogs.base import Dialog, confirm, show_error
from dns_inspector.ui.table_models.list_model import ListColumn, ListModel
from dns_inspector.ui.themes.tokens import Space


def confirm_public_dns(parent: QWidget | None, domains: int, targets: Sequence[DnsTarget]) -> bool:
    servers = "\n".join(f"•  {t.label}" for t in targets)
    return confirm(
        parent,
        "Send these domains to public DNS?",
        f"{plural(domains, 'domain name')} will be sent over the internet to:\n\n{servers}\n\n"
        "The operators of these servers and the networks on the way can see the names. Public "
        "servers usually do not know internal names. Continue only if your policy allows it.",
        "Send to Public DNS",
        cancel_first=True,
    )


class ResolverForm(Dialog):
    """Create or edit one custom resolver."""

    def __init__(
        self,
        parent: QWidget | None,
        service: ResolverService,
        logos: LogoService,
        resolver: Resolver | None = None,
    ) -> None:
        super().__init__(parent, "Edit custom DNS" if resolver else "Add custom DNS", width=560)
        self._service = service
        self._resolver = resolver
        self.error = label("", "error", wrap=True)
        self.picker = LogoPicker(
            self,
            LogoImages(logos),
            logos,
            logo_id=service.logo(resolver.key) if resolver else "",
            name=resolver.name if resolver else "",
            fallback=CUSTOM_ICON,
        )
        top = QHBoxLayout()
        top.setSpacing(Space.LG)
        top.addWidget(self.picker.logo)
        side = QVBoxLayout()
        side.setSpacing(Space.XS)
        side.addWidget(label("Logo", "strong"))
        side.addLayout(self.picker.row)
        side.addWidget(self.picker.error)
        side.addStretch()
        top.addLayout(side, 1)
        self.body.addLayout(top)
        self.name = self._field("Name", "For example: Head office DNS")
        self.primary = self._field("Primary server", "IPv4 or IPv6 address")
        self.secondary = self._field("Secondary server (optional)", "IPv4 or IPv6 address")
        if resolver:
            self.name.setText(resolver.name)
            self.primary.setText(resolver.primary)
            self.secondary.setText(resolver.secondary)
        self.body.addWidget(
            label(
                "The secondary server is only used when you select it. The application never "
                "switches servers by itself.",
                "caption",
                wrap=True,
            )
        )
        self.body.addWidget(self.error)
        self.add_button("Cancel")
        self.submit_button = self.add_button("Save", "primary", self._save, default=True)
        self.name.setFocus()

    def _field(self, title: str, hint: str) -> QLineEdit:
        self.body.addWidget(label(title, "strong"))
        field = QLineEdit()
        field.setMaxLength(200)
        field.setPlaceholderText(hint)
        field.setAccessibleName(title)
        field.textChanged.connect(lambda: self.error.setText(""))
        self.body.addWidget(field)
        return field

    def _save(self) -> None:
        key = self._resolver.key if self._resolver else ""
        try:
            logo = self.picker.store()
            saved = self._service.save(
                self.name.text(), self.primary.text(), self.secondary.text(), key
            )
            self._service.set_logo(saved.key, logo)
        except AppError as exc:
            self.error.setText(str(exc))
        else:
            self.accept()


_COLUMNS: list[ListColumn[Resolver]] = [
    ListColumn("Name", 200, lambda r: r.name),
    ListColumn("Primary server", 150, lambda r: r.primary, token=lambda _: "text_secondary"),
    ListColumn("Secondary server", 150, lambda r: r.secondary, token=lambda _: "text_secondary"),
]


class CustomDnsDialog(Dialog):
    """List of the saved custom resolvers. They are available in every profile."""

    def __init__(
        self, parent: QWidget | None, service: ResolverService, logos: LogoService
    ) -> None:
        super().__init__(
            parent, "Custom DNS", "Saved servers are available in every profile.", width=560
        )
        self._service, self._logos = service, logos
        bar = QHBoxLayout()
        self.add = Button("Add…", "plus", on_click=lambda: self._edit(None))
        self.edit = Button("Edit…", "pencil", on_click=lambda: self._edit(self._selected()))
        self.remove = Button("Delete", "trash-2", on_click=self._delete)
        for button in (self.add, self.edit, self.remove):
            button.setAutoDefault(False)
            bar.addWidget(button)
        bar.addStretch()
        self.body.addLayout(bar)
        self.model: ListModel[Resolver] = ListModel(_COLUMNS)
        self.table = DataTable(self.model, "Custom DNS servers", multi=False)
        for index, column in enumerate(_COLUMNS):
            self.table.setColumnWidth(index, column.width)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.activated_row.connect(lambda _: self._edit(self._selected()))
        self.table.selectionModel().selectionChanged.connect(self._update_buttons)
        host = QWidget()
        host.setMinimumHeight(220)
        self._stack = QStackedLayout(host)
        self._stack.addWidget(self.table)
        self._stack.addWidget(
            EmptyState("server", "No custom DNS yet", "Add a server that you want to use by name.")
        )
        self.body.addWidget(host, 1)
        self.add_button("Close", "primary", default=True)
        self._reload()

    def _selected(self) -> Resolver | None:
        rows = self.table.selected_rows()
        return self.model.rows[rows[0]] if rows else None

    def _update_buttons(self) -> None:
        chosen = self._selected() is not None
        self.edit.setEnabled(chosen)
        self.remove.setEnabled(chosen)

    def _reload(self) -> None:
        self.model.set_rows(self._service.custom())
        self._stack.setCurrentIndex(0 if self.model.rows else 1)
        self._update_buttons()

    def _edit(self, resolver: Resolver | None) -> None:
        if ResolverForm(self, self._service, self._logos, resolver).exec():
            self._reload()

    def _delete(self) -> None:
        resolver = self._selected()
        if resolver is None or not confirm(
            self,
            "Delete custom DNS?",
            f"“{resolver.name}” is removed from the list. Profiles that use it keep its addresses, "
            "and stored inspections do not change.",
            "Delete",
            danger=True,
        ):
            return
        try:
            self._service.delete(resolver.key)
        except AppError as exc:
            show_error(self, str(exc))
        self._reload()
