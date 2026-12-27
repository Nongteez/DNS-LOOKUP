"""Application shell: sidebar, pages and window-level behaviour."""

from __future__ import annotations

from PySide6.QtCore import QByteArray, Qt
from PySide6.QtGui import QCloseEvent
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
from dns_inspector.models.direct_access import DirectInspection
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
from dns_inspector.ui.direct.page import DirectAccessPage
from dns_inspector.ui.pages.history_page import HistoryPage
from dns_inspector.ui.pages.hosts_page import HostsPage
from dns_inspector.ui.pages.profiles_page import ProfilesPage
from dns_inspector.ui.pages.settings_page import ABOUT_TEXT, SettingsPage
from dns_inspector.ui.pages.workspace_page import CONFIGURATION, RESULTS, WorkspacePage
from dns_inspector.ui.text import button_text
from dns_inspector.ui.themes.tokens import Size, Space

PROFILES, HISTORY, DIRECT, HOSTS, SETTINGS, WORKSPACE = range(6)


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
        self.direct = DirectAccessPage(context, self.notify)
        self.hosts = HostsPage(context, self.notify)
        self.settings = SettingsPage(context, self.notify)
        self.workspace = WorkspacePage(context, self.notify)
        self.pages = QStackedWidget()
        for page in (
            self.profiles,
            self.history,
            self.direct,
            self.hosts,
            self.settings,
            self.workspace,
        ):
            self.pages.addWidget(page)
        layout.addWidget(self.pages, 1)
        self.setCentralWidget(root)
        self._toast = Toast(root)

        self.profiles.opened.connect(self.open_profile)
        self.workspace.back_requested.connect(lambda: self.navigate(PROFILES))
        self.history.view_requested.connect(self.open_session)
        self.settings.before_data_change.connect(self.workspace.flush)
        self.settings.before_data_change.connect(self.direct.flush)
        self.settings.data_replaced.connect(self._data_replaced)
        context.inspections.state_changed.connect(self._update_running)
        context.inspections.finished.connect(self._inspection_finished)
        context.inspections.failed.connect(
            lambda message: show_error(self, message, "The inspection stopped")
        )
        context.direct_runs.state_changed.connect(self._update_running)
        context.direct_runs.finished.connect(self._direct_finished)
        context.direct_runs.failed.connect(
            lambda message: show_error(self, message, "The inspection stopped")
        )
        if IS_MAC:
            self._menu_bar = build_menu_bar(self.commands())  # without a parent it is global
            add_shortcuts(self, [Command("", "Close details", self._escape, ("Esc",))])
        else:
            add_shortcuts(self, self.commands())
        self.navigate(PROFILES)
        self._update_running()
        context.hosts_monitor.start()
        if context.recovered or context.direct_recovered:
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
            (
                ("Profiles", "folder"),
                ("Inspection History", "history"),
                ("Direct Access", "arrow-left-right"),
                ("Hosts File", "file-text"),
                ("Settings", "settings"),
            )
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
        self.running_direct = Button(
            "", "loader-circle", "nav", tooltip="Show the running Direct Access inspection"
        )
        self.running_direct.setFixedWidth(Size.SIDEBAR - 2 * Space.MD - 1)
        self.running_direct.clicked.connect(self._show_running_direct)
        layout.addWidget(self.running_direct)
        return sidebar

    # -- navigation -----------------------------------------------------------------

    def navigate(self, index: int) -> None:
        if self.workspace.flush() and self.direct.flush() and self._may_leave(index):
            self._show(index)
        self._mark_page()

    def _may_leave(self, index: int) -> bool:
        """Unsaved Hosts entries have no effect, which is easy to forget on another page."""
        leaving = self.pages.currentIndex() == HOSTS and index != HOSTS
        if leaving:
            self.hosts.table.finish_editing()
        return (
            not leaving
            or not self.hosts.has_changes
            or confirm(
                self,
                "Leave with unsaved changes?",
                "The Hosts file of this computer does not have your changes yet. They stay on the "
                "Hosts File page until you save or discard them.",
                "Leave Page",
                cancel_first=True,
            )
        )

    def _show(self, index: int) -> None:
        if index == PROFILES:
            self.profiles.refresh()
        elif index == HISTORY:
            self.history.refresh()
        elif index == DIRECT:
            self.direct.refresh()
        elif index == SETTINGS:
            self.settings.refresh()
        self.pages.setCurrentIndex(index)
        self._mark_page()

    def _mark_page(self) -> None:
        index = self.pages.currentIndex()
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
        if not self.workspace.flush() or not self._may_leave(WORKSPACE):
            return
        try:
            profile = self._context.profiles.get(profile_id)
        except AppError as exc:
            show_error(self, str(exc))
            self._show(PROFILES)
            return
        self.workspace.open(profile, session, analysis)
        self._show(WORKSPACE)

    def open_session(
        self, session: InspectionSession, analysis: AnalysisSession | None = None
    ) -> None:
        self.open_profile(session.profile_id, session, analysis)

    def _show_running(self) -> None:
        if session := self._context.inspections.session:
            self.open_session(session)

    def _show_running_direct(self) -> None:
        if inspection := self._context.direct_runs.inspection:
            self.open_direct(inspection)

    def open_direct(self, inspection: DirectInspection) -> None:
        self.navigate(DIRECT)
        if self.pages.currentIndex() == DIRECT:
            self.direct.open_inspection(inspection)

    def _data_replaced(self) -> None:
        self.workspace.close_profile()
        self.direct.close_profile()

    # -- commands ---------------------------------------------------------------------

    def commands(self) -> list[Command]:
        return [
            Command("File", ABOUT_TITLE, self._about),
            Command("File", "Settings…", lambda: self.navigate(SETTINGS), ("Ctrl+,", "Ctrl+3")),
            Command("File", f"Quit {APP_NAME}", self.close, ("Ctrl+Q",)),
            Command("File", "New Profile", self._new_profile, ("Ctrl+N",)),
            Command("File", "Import Domains…", self._import, ("Ctrl+O",)),
            Command("File", "Save Hosts File", self._save_hosts, ("Ctrl+S",)),
            Command("View", "Profiles", lambda: self.navigate(PROFILES), ("Ctrl+1",)),
            Command("View", "Inspection History", lambda: self.navigate(HISTORY), ("Ctrl+2",)),
            Command("View", "Hosts File", lambda: self.navigate(HOSTS), ("Ctrl+4",)),
            Command("View", "Direct Access", lambda: self.navigate(DIRECT), ("Ctrl+5",)),
            Command("View", "Find", self._focus_search, ("Ctrl+F",)),
            Command("View", "Close Details", self._escape, () if IS_MAC else ("Esc",)),
            Command("Inspection", "Run NSLookup", self._run, ("Ctrl+R", "F5")),
            Command("Inspection", "Pause or Resume", self.workspace.pause_or_resume),
            Command("Inspection", "Cancel", self._cancel, ("Ctrl+.",)),
        ]

    def _about(self) -> None:
        dialog = Dialog(self, APP_NAME, f"{TAGLINE}\nVersion {__version__}\n\n{ABOUT_TEXT}")
        dialog.add_button("Close", "primary", default=True)
        dialog.exec()

    def _import(self) -> None:
        if self.pages.currentIndex() == WORKSPACE:
            self.workspace.show_tab(CONFIGURATION)
            self.workspace.configuration.choose_file()
        elif self.pages.currentIndex() == DIRECT:
            self.direct.import_applications()

    def _save_hosts(self) -> None:
        if self.pages.currentIndex() == HOSTS:
            self.hosts.save()

    def _new_profile(self) -> None:
        if self.pages.currentIndex() == DIRECT:
            self.direct.show_list()
            if not self.direct.is_open:
                self.direct.list.create()
            return
        self.navigate(PROFILES)
        if self.pages.currentIndex() == PROFILES:
            self.profiles.create()

    def _focus_search(self) -> None:
        if self.pages.currentIndex() == PROFILES:
            self.profiles.search.setFocus()
        elif self.pages.currentIndex() == DIRECT:
            self.direct.focus_search()
        elif self.pages.currentIndex() == HOSTS:
            self.hosts.focus_search()
        elif self.pages.currentIndex() == WORKSPACE and self.workspace.current_tab == RESULTS:
            self.workspace.results.focus_search()

    def _run(self) -> None:
        if self.pages.currentIndex() == WORKSPACE:
            self.workspace.run()
        elif self.pages.currentIndex() == DIRECT:
            self.direct.run()

    def _cancel(self) -> None:
        """The inspection of the page that is open."""
        if self.pages.currentIndex() == DIRECT:
            self._context.direct_runs.cancel()
        else:
            self._context.inspections.cancel()

    def _escape(self) -> None:
        if self.pages.currentIndex() == WORKSPACE:
            self.workspace.results.close_details()
        elif self.pages.currentIndex() == DIRECT:
            self.direct.close_details()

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
        direct = self._context.direct_runs.inspection
        self.running_direct.setVisible(direct is not None)
        if direct:
            name = self.fontMetrics().elidedText(
                direct.profile_name, Qt.TextElideMode.ElideRight, 84
            )
            self.running_direct.setText(button_text(f"Direct Access: {name}"))

    def _direct_finished(self, inspection: DirectInspection) -> None:
        workspace = self.direct.workspace
        watching = (
            self.pages.currentIndex() == DIRECT
            and self.direct.is_open
            and workspace.profile is not None
            and workspace.profile.id == inspection.profile_id
        )
        self.notify(
            f"{inspection.kind.label} of “{inspection.profile_name}”: "
            f"{inspection.status.label.lower()}",
            "" if watching and not inspection.parent_id else "View",
            lambda: self.open_direct(inspection),
        )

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

    def closeEvent(self, event: QCloseEvent) -> None:
        running = self._context.inspections.is_running or self._context.direct_runs.is_running
        if running and not confirm(
            self,
            "An inspection is still running",
            "It will be cancelled. Results that are already complete are kept.",
            "Cancel Inspection and Close",
            danger=True,
        ):
            event.ignore()
            return
        saved = self.workspace.flush() and self.direct.flush()
        if not saved and not confirm(
            self,
            "Close without saving?",
            "The latest changes to this profile could not be saved and will be lost.",
            "Close Anyway",
            danger=True,
        ):
            event.ignore()
            return
        if self.hosts.saving:
            self.notify("The Hosts file is being saved. Answer the system's question first.")
            event.ignore()
            return
        self.hosts.table.finish_editing()
        if self.hosts.has_changes and not confirm(
            self,
            "Close without saving the Hosts file?",
            "Your changes on the Hosts File page are not saved and will be lost.",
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
