"""Application shell: sidebar, pages and window-level behaviour."""

from __future__ import annotations

from PySide6.QtCore import QByteArray, Qt
from PySide6.QtGui import QCloseEvent, QKeySequence, QResizeEvent, QShortcut
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QMainWindow,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from waf_dns_inspector import APP_NAME
from waf_dns_inspector.app import AppContext
from waf_dns_inspector.core.errors import AppError
from waf_dns_inspector.models.inspection import InspectionSession
from waf_dns_inspector.ui.components.basic import Button, IconLabel, Toast, label
from waf_dns_inspector.ui.dialogs.base import confirm, show_error
from waf_dns_inspector.ui.pages.history_page import HistoryPage
from waf_dns_inspector.ui.pages.profiles_page import ProfilesPage
from waf_dns_inspector.ui.pages.settings_page import SettingsPage
from waf_dns_inspector.ui.pages.workspace_page import RESULTS, WorkspacePage
from waf_dns_inspector.ui.text import button_text
from waf_dns_inspector.ui.themes.tokens import Size, Space

PROFILES, HISTORY, SETTINGS, WORKSPACE = range(4)


class MainWindow(QMainWindow):
    def __init__(self, context: AppContext) -> None:
        super().__init__()
        self._context = context
        self.setWindowTitle(APP_NAME)
        self.setMinimumSize(1000, 640)
        self.resize(1280, 820)
        geometry = context.settings.values.window_geometry
        if geometry:
            self.restoreGeometry(QByteArray.fromBase64(geometry.encode("ascii", "ignore")))

        root = QWidget()
        layout = QHBoxLayout(root)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self._sidebar())
        self.profiles = ProfilesPage(context)
        self.history = HistoryPage(context, self.notify, standalone=True)
        self.settings = SettingsPage(context, self.notify)
        self.workspace = WorkspacePage(context, self.notify)
        self.pages = QStackedWidget()
        for page in (self.profiles, self.history, self.settings, self.workspace):
            self.pages.addWidget(page)
        layout.addWidget(self.pages, 1)
        self.setCentralWidget(root)
        self._toast = Toast(root)

        self.profiles.opened.connect(self.open_profile)
        self.workspace.back_requested.connect(lambda: self.navigate(PROFILES))
        self.history.view_requested.connect(self.open_session)
        self.settings.before_data_change.connect(self.workspace.configuration.flush)
        self.settings.data_replaced.connect(self._data_replaced)
        context.inspections.state_changed.connect(self._update_running)
        context.inspections.finished.connect(self._inspection_finished)
        context.inspections.failed.connect(
            lambda message: show_error(self, message, "The inspection stopped")
        )
        for keys, action in (
            ("Ctrl+1", lambda: self.navigate(PROFILES)),
            ("Ctrl+2", lambda: self.navigate(HISTORY)),
            ("Ctrl+3", lambda: self.navigate(SETTINGS)),
            ("Ctrl+N", self._new_profile),
            ("Ctrl+F", self._focus_search),
            ("F5", self._run),
            ("Esc", self._escape),
        ):
            QShortcut(QKeySequence(keys), self, activated=action)
        self.navigate(PROFILES)
        self._update_running()
        if context.recovered:
            self.notify("The last inspection was interrupted. Its finished results were kept.")

    def _sidebar(self) -> QWidget:
        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(Size.SIDEBAR)
        layout = QVBoxLayout(sidebar)
        layout.setContentsMargins(Space.MD, Space.LG, Space.MD, Space.MD)
        layout.setSpacing(2)
        brand = QHBoxLayout()
        brand.setContentsMargins(Space.SM, 0, 0, Space.LG)
        brand.setSpacing(Space.SM)
        brand.addWidget(IconLabel("shield", "text"))
        brand.addWidget(label(APP_NAME, "strong"))
        brand.addStretch()
        layout.addLayout(brand)
        self.nav: list[Button] = []
        for index, (text, icon) in enumerate(
            (("Profiles", "folder"), ("Inspection History", "history"), ("Settings", "settings"))
        ):
            button = Button(text, icon, "nav", on_click=lambda i=index: self.navigate(i))
            button.setCheckable(True)
            button.setFixedWidth(Size.SIDEBAR - 2 * Space.MD - 1)
            layout.addWidget(button)
            self.nav.append(button)
        layout.addStretch()
        self.running = Button("", "loader-circle", "nav", tooltip="Show the running inspection")
        self.running.setMaximumWidth(Size.SIDEBAR - 2 * Space.MD - 1)
        self.running.setMinimumWidth(Size.SIDEBAR - 2 * Space.MD - 1)
        self.running.setStyleSheet("")
        self.running.clicked.connect(self._show_running)
        layout.addWidget(self.running)
        return sidebar

    # -- navigation -----------------------------------------------------------------

    def navigate(self, index: int) -> None:
        if not self.workspace.configuration.flush():
            return
        if index == PROFILES:
            self.profiles.refresh()
        elif index == HISTORY:
            self.history.refresh()
        elif index == SETTINGS:
            self.settings.refresh()
        self.pages.setCurrentIndex(index)
        active = PROFILES if index == WORKSPACE else index
        for position, button in enumerate(self.nav):
            button.setChecked(position == active)

    def open_profile(self, profile_id: str, session: InspectionSession | None = None) -> None:
        try:
            profile = self._context.profiles.get(profile_id)
        except AppError as exc:
            show_error(self, str(exc))
            self.navigate(PROFILES)
            return
        self.workspace.open(profile, session)
        self.navigate(WORKSPACE)

    def open_session(self, session: InspectionSession) -> None:
        self.open_profile(session.profile_id, session)

    def _show_running(self) -> None:
        if session := self._context.inspections.session:
            self.open_session(session)

    def _data_replaced(self) -> None:
        self.workspace.close_profile()

    # -- shortcuts --------------------------------------------------------------------

    def _new_profile(self) -> None:
        self.navigate(PROFILES)
        self.profiles.create()

    def _focus_search(self) -> None:
        if self.pages.currentIndex() == PROFILES:
            self.profiles.search.setFocus()
        elif self.pages.currentIndex() == WORKSPACE and self.workspace.current_tab == RESULTS:
            self.workspace.results.search.setFocus()

    def _run(self) -> None:
        if self.pages.currentIndex() == WORKSPACE:
            self.workspace.run()

    def _escape(self) -> None:
        if self.pages.currentIndex() == WORKSPACE:
            self.workspace.results.close_details()

    # -- feedback ---------------------------------------------------------------------

    def notify(self, text: str, action: str = "", callback=None) -> None:
        self._toast.show_message(text, action, callback)

    def _update_running(self) -> None:
        session = self._context.inspections.session
        self.running.setVisible(session is not None)
        if session:
            name = self.fontMetrics().elidedText(
                session.profile_name, Qt.TextElideMode.ElideRight, 96
            )
            self.running.setText(button_text(f"{self._context.inspections.state.value}: {name}"))

    def _inspection_finished(self, session: InspectionSession) -> None:
        if self.pages.currentIndex() == HISTORY:
            self.history.refresh()
        elif self.pages.currentIndex() == PROFILES:
            self.profiles.refresh()
        watching = (
            self.pages.currentIndex() == WORKSPACE
            and self.workspace.results.session is not None
            and self.workspace.results.session.id == session.id
        )
        if not watching:
            self.notify(
                f"Inspection of “{session.profile_name}”: {session.status.label.lower()}",
                "View",
                lambda: self.open_session(session),
            )

    # -- window -------------------------------------------------------------------------

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        if hasattr(self, "_toast") and self._toast.isVisible():
            self._toast.reposition()

    def closeEvent(self, event: QCloseEvent) -> None:
        if self._context.inspections.is_running and not confirm(
            self,
            "An inspection is still running",
            "It will be cancelled. Results that are already complete are kept.",
            "Cancel Inspection and Close",
            danger=True,
        ):
            event.ignore()
            return
        self.workspace.configuration.flush()
        self._context.settings.values.window_geometry = (
            self.saveGeometry().toBase64().data().decode("ascii")
        )
        event.accept()
