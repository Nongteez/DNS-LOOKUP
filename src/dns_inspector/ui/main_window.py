"""Application shell: sidebar, pages and window-level behaviour."""

from __future__ import annotations

from PySide6.QtCore import QByteArray, Qt
from PySide6.QtGui import QCloseEvent, QResizeEvent
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QMainWindow,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from dns_inspector import APP_NAME, TAGLINE, __version__
from dns_inspector.app import AppContext
from dns_inspector.core.errors import AppError
from dns_inspector.models.analysis_result import AnalysisSession
from dns_inspector.models.inspection import InspectionSession
from dns_inspector.ui.commands import (
    ABOUT_TITLE,
    IS_MAC,
    Command,
    add_shortcuts,
    build_menu_bar,
)
from dns_inspector.ui.components.basic import Button, IconLabel, Toast, label
from dns_inspector.ui.dialogs.base import Dialog, confirm, show_error
from dns_inspector.ui.pages.history_page import HistoryPage
from dns_inspector.ui.pages.profiles_page import ProfilesPage
from dns_inspector.ui.pages.settings_page import ABOUT_TEXT, SettingsPage
from dns_inspector.ui.pages.workspace_page import CONFIGURATION, RESULTS, WorkspacePage
from dns_inspector.ui.text import button_text
from dns_inspector.ui.themes.tokens import Size, Space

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
        self.settings.before_data_change.connect(self.workspace.flush)
        self.settings.data_replaced.connect(self._data_replaced)
        context.inspections.state_changed.connect(self._update_running)
        context.inspections.finished.connect(self._inspection_finished)
        context.inspections.failed.connect(
            lambda message: show_error(self, message, "The inspection stopped")
        )
        if IS_MAC:
            self._menu_bar = build_menu_bar(self.commands())  # without a parent it is global
            add_shortcuts(self, [Command("", "Close details", self._escape, ("Esc",))])
        else:
            add_shortcuts(self, self.commands())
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
        brand.setContentsMargins(Space.SM, 0, 0, 0)
        brand.setSpacing(Space.SM)
        brand.addWidget(IconLabel("network", "text"))
        brand.addWidget(label(APP_NAME, "strong"))
        brand.addStretch()
        layout.addLayout(brand)
        tagline = label(TAGLINE, "caption", wrap=True)
        tagline.setContentsMargins(Space.SM, 2, 0, Space.LG)
        layout.addWidget(tagline)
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
        if not self.workspace.flush():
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

    def open_profile(
        self,
        profile_id: str,
        session: InspectionSession | None = None,
        analysis: AnalysisSession | None = None,
    ) -> None:
        # Before reading: the profile may be the one that is being edited.
        if not self.workspace.flush():
            return
        try:
            profile = self._context.profiles.get(profile_id)
        except AppError as exc:
            show_error(self, str(exc))
            self.navigate(PROFILES)
            return
        self.workspace.open(profile, session, analysis)
        self.navigate(WORKSPACE)

    def open_session(
        self, session: InspectionSession, analysis: AnalysisSession | None = None
    ) -> None:
        self.open_profile(session.profile_id, session, analysis)

    def _show_running(self) -> None:
        if session := self._context.inspections.session:
            self.open_session(session)

    def _data_replaced(self) -> None:
        self.workspace.close_profile()

    # -- commands ---------------------------------------------------------------------

    def commands(self) -> list[Command]:
        inspections = self._context.inspections
        return [
            Command("File", ABOUT_TITLE, self._about),
            Command("File", "Settings…", lambda: self.navigate(SETTINGS), ("Ctrl+,", "Ctrl+3")),
            Command("File", f"Quit {APP_NAME}", self.close, ("Ctrl+Q",)),
            Command("File", "New Profile", self._new_profile, ("Ctrl+N",)),
            Command("File", "Import Domains…", self._import, ("Ctrl+O",)),
            Command("View", "Profiles", lambda: self.navigate(PROFILES), ("Ctrl+1",)),
            Command("View", "Inspection History", lambda: self.navigate(HISTORY), ("Ctrl+2",)),
            Command("View", "Find", self._focus_search, ("Ctrl+F",)),
            Command("View", "Close Details", self._escape, () if IS_MAC else ("Esc",)),
            Command("Inspection", "Run NSLookup", self._run, ("Ctrl+R", "F5")),
            Command("Inspection", "Pause or Resume", self.workspace.pause_or_resume),
            Command("Inspection", "Cancel", inspections.cancel, ("Ctrl+.",)),
        ]

    def _about(self) -> None:
        dialog = Dialog(self, APP_NAME, f"{TAGLINE}\nVersion {__version__}\n\n{ABOUT_TEXT}")
        dialog.add_button("Close", "primary", default=True)
        dialog.exec()

    def _import(self) -> None:
        if self.pages.currentIndex() == WORKSPACE:
            self.workspace.show_tab(CONFIGURATION)
            self.workspace.configuration.choose_file()

    def _new_profile(self) -> None:
        self.navigate(PROFILES)
        self.profiles.create()

    def _focus_search(self) -> None:
        if self.pages.currentIndex() == PROFILES:
            self.profiles.search.setFocus()
        elif self.pages.currentIndex() == WORKSPACE and self.workspace.current_tab == RESULTS:
            self.workspace.results.focus_search()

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
        if not self.workspace.flush() and not confirm(
            self,
            "Close without saving?",
            "The latest changes to this profile could not be saved and will be lost.",
            "Close Anyway",
            danger=True,
        ):
            event.ignore()
            return
        if (names := self.workspace.results.unsaved_references()) and not confirm(
            self,
            "Close without saving?",
            f"Changes to {', '.join(names)} are not saved and will be lost.",
            "Close Anyway",
            danger=True,
        ):
            event.ignore()
            return
        self._context.settings.values.window_geometry = (
            self.saveGeometry().toBase64().data().decode("ascii")
        )
        event.accept()
