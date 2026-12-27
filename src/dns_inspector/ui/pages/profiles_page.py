"""Home page: all saved profiles."""

from __future__ import annotations

from PySide6.QtCore import QPoint, Qt, QTimer, Signal
from PySide6.QtGui import QContextMenuEvent, QKeyEvent, QMouseEvent
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLineEdit,
    QMenu,
    QStackedLayout,
    QVBoxLayout,
    QWidget,
)

from dns_inspector.app import AppContext
from dns_inspector.core.clock import local_text
from dns_inspector.core.errors import AppError
from dns_inspector.models.profile import Profile
from dns_inspector.services.profile_service import SORTS, ProfileOverview
from dns_inspector.ui.commands import keys_text
from dns_inspector.ui.components.basic import (
    Button,
    DistributionBar,
    ElidedLabel,
    EmptyState,
    IconLabel,
    label,
    scroll,
)
from dns_inspector.ui.dialogs.base import NameDialog, confirm, show_error
from dns_inspector.ui.status_style import summary_parts, summary_text
from dns_inspector.ui.themes.theme import theme
from dns_inspector.ui.themes.tokens import Size, Space

_WIDTHS = {"Domains": 76, "Last inspection": 150, "Last result": 230}


class ClickRow(QFrame):
    """A row that opens something, with the mouse or the keyboard."""

    opened = Signal()
    menu_requested = Signal(QPoint)

    def __init__(self) -> None:
        super().__init__()
        self.setProperty("surface", "row")
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(56)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() is Qt.MouseButton.LeftButton and self.rect().contains(event.pos()):
            self.opened.emit()

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:
        self.menu_requested.emit(event.globalPos())

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.opened.emit()
        elif event.key() in (Qt.Key.Key_Down, Qt.Key.Key_Up):
            step = 1 if event.key() == Qt.Key.Key_Down else -1
            rows = self.parentWidget().findChildren(ClickRow)
            target = rows.index(self) + step
            if 0 <= target < len(rows):
                rows[target].setFocus(Qt.FocusReason.TabFocusReason)
        else:
            super().keyPressEvent(event)


class ProfileRow(ClickRow):
    def __init__(self, item: ProfileOverview) -> None:
        super().__init__()
        profile = item.profile
        layout = QHBoxLayout(self)
        layout.setContentsMargins(Space.MD, 0, Space.SM, 0)
        layout.setSpacing(Space.MD)
        layout.addWidget(IconLabel("folder", "text_muted"))
        name = ElidedLabel(profile.name, "strong")
        layout.addWidget(name, 1)
        run = local_text(item.last_run, "Never")[:16]
        for title, text in (
            ("Domains", f"{profile.domain_count:,}"),
            ("Last inspection", run),
        ):
            cell = label(text, "secondary")
            cell.setFixedWidth(_WIDTHS[title])
            layout.addWidget(cell)
        result = QWidget()
        result.setFixedWidth(_WIDTHS["Last result"])
        column = QVBoxLayout(result)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(6)
        column.addStretch()
        text = "Not inspected yet"
        if item.last_summary:
            bar = DistributionBar(6)
            bar.set_parts(summary_parts(item.last_summary), item.last_summary.total)
            column.addWidget(bar)
            text = summary_text(item.last_summary)
        caption = ElidedLabel(text, "caption")
        column.addWidget(caption)
        column.addStretch()
        layout.addWidget(result)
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
            f"{profile.name}, {profile.domain_count} domains, last inspection {run}, {text}"
        )


class ProfilesPage(QWidget):
    opened = Signal(str)

    def __init__(self, context: AppContext) -> None:
        super().__init__()
        self.setObjectName("page")
        self._context = context
        self.rows: list[ProfileRow] = []
        layout = QVBoxLayout(self)
        layout.setContentsMargins(Space.XL, Space.XL, Space.XL, Space.LG)
        layout.setSpacing(Space.LG)
        header = QHBoxLayout()
        header.addWidget(label("Profiles", "title"))
        header.addStretch()
        self.new_button = Button(
            "New Profile",
            "plus",
            "primary",
            tooltip=f"New Profile ({keys_text('Ctrl+N')})",
            on_click=self.create,
        )
        header.addWidget(self.new_button)
        layout.addLayout(header)

        self._toolbar = QWidget()
        tools = QHBoxLayout(self._toolbar)
        tools.setContentsMargins(0, 0, 0, 0)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search profiles")
        self.search.setAccessibleName("Search profiles")
        self.search.setClearButtonEnabled(True)
        self.search.setMaximumWidth(300)
        self.search.textChanged.connect(self.refresh)
        tools.addWidget(self.search, 1)
        tools.addStretch(1)
        tools.addWidget(label("Sort by", "muted"))
        self.sort = QComboBox()
        self.sort.setAccessibleName("Sort profiles")
        self.sort.addItems(list(SORTS))
        self.sort.currentTextChanged.connect(self.refresh)
        tools.addWidget(self.sort)
        layout.addWidget(self._toolbar)

        body = QWidget()
        self._stack = QStackedLayout(body)
        self._list = QWidget()
        self._list_layout = QVBoxLayout(self._list)
        self._list_layout.setContentsMargins(0, 0, 0, 0)
        self._list_layout.setSpacing(0)
        table = QWidget()
        table_layout = QVBoxLayout(table)
        table_layout.setContentsMargins(0, 0, 0, 0)
        table_layout.setSpacing(0)
        table_layout.addWidget(self._header_row())
        table_layout.addWidget(scroll(self._list), 1)
        self._stack.addWidget(table)
        self._stack.addWidget(
            EmptyState(
                "network",
                "Create your first profile",
                "A profile keeps a domain list together with its DNS settings, analysis rules "
                "and inspection history.",
                Button("New Profile", "plus", on_click=self.create),
            )
        )
        self._stack.addWidget(
            EmptyState("search", "No profile matches", "Try a different part of the name.")
        )
        layout.addWidget(body, 1)

    @staticmethod
    def _header_row() -> QWidget:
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
        items = self._context.profiles.overview(self.search.text(), self.sort.currentText())
        while entry := self._list_layout.takeAt(0):
            if widget := entry.widget():
                widget.setParent(None)
                widget.deleteLater()
        self.rows = []
        for item in items:
            row = ProfileRow(item)
            # Opening replaces this page's rows, so wait until the event is handled.
            row.opened.connect(
                lambda pid=item.profile.id: QTimer.singleShot(0, lambda: self.opened.emit(pid))
            )
            row.menu_requested.connect(lambda pos, p=item.profile: self._menu(p, pos))
            self._list_layout.addWidget(row)
            self.rows.append(row)
        self._list_layout.addStretch()
        searching = bool(self.search.text().strip())
        self._toolbar.setVisible(bool(items) or searching)
        self._stack.setCurrentIndex(0 if items else 2 if searching else 1)

    # -- actions ---------------------------------------------------------------

    def create(self) -> None:
        dialog = NameDialog(self, "New profile", "Create Profile", self._context.profiles.create)
        if dialog.exec() and isinstance(dialog.result_value, Profile):
            self.opened.emit(dialog.result_value.id)

    def _menu(self, profile: Profile, position: QPoint) -> None:
        menu = QMenu(self)
        for icon, text, handler in (
            ("folder-open", "Open", lambda: self.opened.emit(profile.id)),
            ("pencil", "Rename…", lambda: self.rename(profile)),
            ("copy", "Duplicate", lambda: self.duplicate(profile)),
            (None, None, None),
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

    def rename(self, profile: Profile) -> None:
        dialog = NameDialog(
            self,
            "Rename profile",
            "Rename",
            lambda name: self._context.profiles.rename(profile.id, name),
            profile.name,
        )
        if dialog.exec():
            self.refresh()

    def duplicate(self, profile: Profile) -> None:
        self._guard(lambda: self._context.profiles.duplicate(profile.id))

    def delete(self, profile: Profile) -> None:
        running = self._context.inspections.session
        if running and running.profile_id == profile.id:
            show_error(self, "Cancel the running inspection first.", "This profile is in use")
            return
        count = len(self._context.history.list(profile.id))
        text = f"“{profile.name}” will be deleted permanently."
        if count:
            text += f" Its {count} saved inspection{'s' if count != 1 else ''} will be deleted too."
        text += " Exported reports are kept."
        if confirm(self, "Delete profile?", text, "Delete Profile", danger=True):
            self._guard(lambda: self._context.profiles.delete(profile.id))

    def _guard(self, action) -> None:
        try:
            action()
        except AppError as exc:
            show_error(self, str(exc))
        self.refresh()
