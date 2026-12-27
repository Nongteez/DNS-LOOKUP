"""All Direct Access profiles."""

from __future__ import annotations

from PySide6.QtCore import QPoint, QTimer, Signal
from PySide6.QtWidgets import QHBoxLayout, QMenu, QStackedLayout, QVBoxLayout, QWidget

from dns_inspector.app import AppContext
from dns_inspector.core.clock import local_text, plural
from dns_inspector.core.errors import AppError
from dns_inspector.models.direct_access import DirectProfile
from dns_inspector.services.direct_service import DirectOverview
from dns_inspector.ui.components.basic import (
    Button,
    ElidedLabel,
    EmptyState,
    IconLabel,
    label,
    scroll,
)
from dns_inspector.ui.dialogs.base import NameDialog, confirm, show_error
from dns_inspector.ui.direct.parts import search_field
from dns_inspector.ui.pages.profiles_page import ClickRow
from dns_inspector.ui.status_style import SESSION_STYLE
from dns_inspector.ui.themes.theme import theme
from dns_inspector.ui.themes.tokens import Size, Space

_WIDTHS = {"Applications": 90, "Last inspection": 130, "Status": 130}
_EXAMPLE = "Cloud WAF rollout"


class _Row(ClickRow):
    def __init__(self, item: DirectOverview) -> None:
        super().__init__()
        profile = item.profile
        layout = QHBoxLayout(self)
        layout.setContentsMargins(Space.MD, 0, Space.SM, 0)
        layout.setSpacing(Space.MD)
        layout.addWidget(IconLabel("arrow-left-right", "text_muted"))
        names = QVBoxLayout()
        names.setSpacing(2)
        names.addStretch()
        names.addWidget(ElidedLabel(profile.name, "strong"))
        about = " · ".join(t for t in (profile.report.customer, profile.environment) if t)
        if about:
            names.addWidget(ElidedLabel(about, "caption"))
        names.addStretch()
        layout.addLayout(names, 1)
        run = local_text(item.last.started_at if item.last else "", "Never")[:16]
        for title, text in (("Applications", f"{item.applications:,}"), ("Last inspection", run)):
            cell = label(text, "secondary")
            cell.setFixedWidth(_WIDTHS[title])
            layout.addWidget(cell)
        state = QWidget()
        state.setFixedWidth(_WIDTHS["Status"])
        row = QHBoxLayout(state)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(Space.XS + 2)
        status = item.last.status if item.last else None
        if status:
            row.addWidget(IconLabel(*SESSION_STYLE[status]))
        text = status.label if status else "Not inspected yet"
        row.addWidget(label(text, "secondary" if status else "caption"))
        row.addStretch()
        layout.addWidget(state)
        self.menu_button = Button(
            icon="ellipsis", variant="ghost", tooltip=f"Actions for {profile.name}"
        )
        self.menu_button.clicked.connect(
            lambda: self.menu_requested.emit(
                self.menu_button.mapToGlobal(self.menu_button.rect().bottomLeft())
            )
        )
        layout.addWidget(self.menu_button)
        self.setAccessibleName(
            f"{profile.name}, {plural(item.applications, 'application')}, last inspection {run}, "
            f"{text}"
        )


class DirectProfileList(QWidget):
    opened = Signal(str)

    def __init__(self, context: AppContext) -> None:
        super().__init__()
        self._context = context
        self.rows: list[_Row] = []
        layout = QVBoxLayout(self)
        layout.setContentsMargins(Space.XL, Space.XL, Space.XL, Space.LG)
        layout.setSpacing(Space.LG)
        header = QHBoxLayout()
        header.addWidget(label("Direct Access", "title"))
        header.addStretch()
        self.new_button = Button("New Profile", "plus", "primary", on_click=self.create)
        header.addWidget(self.new_button)
        layout.addLayout(header)
        layout.addWidget(
            label(
                "Check whether the origins of your applications answer when they are contacted "
                "directly, without the Cloud WAF. Only the endpoints that you enter are tested.",
                "secondary",
                wrap=True,
            )
        )
        self.search = search_field("Search profiles and customers", self.refresh, 300)
        layout.addWidget(self.search)
        body = QWidget()
        self._stack = QStackedLayout(body)
        self._list = QWidget()
        self._list_layout = QVBoxLayout(self._list)
        self._list_layout.setContentsMargins(0, 0, 0, 0)
        self._list_layout.setSpacing(0)
        table = QWidget()
        box = QVBoxLayout(table)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(0)
        box.addWidget(self._headings())
        box.addWidget(scroll(self._list), 1)
        self._stack.addWidget(table)
        self._stack.addWidget(
            EmptyState(
                "arrow-left-right",
                "Create your first Direct Access profile",
                "It keeps the application inventory with its origins, the settings, every "
                "inspection and the report preferences of one customer or rollout.",
                Button("New Profile", "plus", on_click=self.create),
            )
        )
        self._stack.addWidget(
            EmptyState("search", "No profile matches", "Try a different name or customer.")
        )
        layout.addWidget(body, 1)

    @staticmethod
    def _headings() -> QWidget:
        widget = QWidget()
        layout = QHBoxLayout(widget)
        layout.setContentsMargins(Space.MD, 0, Space.SM, Space.SM)
        layout.setSpacing(Space.MD)
        layout.addSpacing(Size.ICON + Space.MD)
        layout.addWidget(label("Name", "caption"), 1)
        for title, width in _WIDTHS.items():
            cell = label(title, "caption")
            cell.setFixedWidth(width)
            layout.addWidget(cell)
        layout.addSpacing(Size.CONTROL + Space.MD)
        return widget

    @property
    def view(self) -> int:
        """0 list, 1 no profiles, 2 nothing found."""
        return self._stack.currentIndex()

    def refresh(self) -> None:
        items = self._context.direct.overview(self.search.text())
        while entry := self._list_layout.takeAt(0):
            if widget := entry.widget():
                widget.setParent(None)
                widget.deleteLater()
        self.rows = []
        for item in items:
            row = _Row(item)
            # Opening replaces these rows, so wait until the event is handled.
            row.opened.connect(
                lambda pid=item.profile.id: QTimer.singleShot(0, lambda: self.opened.emit(pid))
            )
            row.menu_requested.connect(lambda pos, p=item.profile: self._menu(p, pos))
            self._list_layout.addWidget(row)
            self.rows.append(row)
        self._list_layout.addStretch()
        searching = bool(self.search.text().strip())
        self.search.setVisible(bool(items) or searching)
        self._stack.setCurrentIndex(0 if items else 2 if searching else 1)

    # -- actions -------------------------------------------------------------------------

    def create(self) -> None:
        dialog = NameDialog(
            self, "New Direct Access profile", "Create Profile", self._context.direct.create,
            example=_EXAMPLE,
        )  # fmt: skip
        if dialog.exec() and isinstance(dialog.result_value, DirectProfile):
            self.opened.emit(dialog.result_value.id)

    def _menu(self, profile: DirectProfile, position: QPoint) -> None:
        menu = QMenu(self)
        for icon, text, handler in (
            ("folder-open", "Open", lambda: self.opened.emit(profile.id)),
            ("pencil", "Rename…", lambda: self.rename(profile)),
            ("copy", "Duplicate", lambda: self.duplicate(profile)),
            ("", "", None),
            ("trash-2", "Delete…", lambda: self.delete(profile)),
        ):
            if handler is None:
                menu.addSeparator()
                continue
            menu.addAction(theme().icon(icon), text).triggered.connect(
                lambda _=False, h=handler: h()
            )
        menu.exec(position)
        menu.deleteLater()

    def rename(self, profile: DirectProfile) -> None:
        dialog = NameDialog(
            self,
            "Rename profile",
            "Rename",
            lambda name: self._context.direct.rename(profile.id, name),
            profile.name,
            example=_EXAMPLE,
        )
        if dialog.exec():
            self.refresh()

    def duplicate(self, profile: DirectProfile) -> None:
        self._guard(lambda: self._context.direct.duplicate(profile.id))

    def delete(self, profile: DirectProfile) -> None:
        running = self._context.direct_runs.inspection
        if running and running.profile_id == profile.id:
            show_error(self, "Cancel the running inspection first.", "This profile is in use")
            return
        count = len(self._context.direct.inspections(profile.id))
        text = f"“{profile.name}” and its application inventory will be deleted permanently."
        if count:
            text += (
                f" Its {plural(count, 'saved inspection')} with evidence, logs and assessments "
                "will be deleted too."
            )
        text += " Exported reports are kept."
        if confirm(self, "Delete profile?", text, "Delete Profile", danger=True):
            self._guard(lambda: self._context.direct.delete(profile.id))

    def _guard(self, action) -> None:
        try:
            action()
        except AppError as exc:
            show_error(self, str(exc))
        self.refresh()
