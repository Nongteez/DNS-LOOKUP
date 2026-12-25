"""One open profile: configuration, results and history."""

from __future__ import annotations

from collections.abc import Callable, Sequence

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QHBoxLayout, QStackedWidget, QVBoxLayout, QWidget

from dns_inspector.app import AppContext
from dns_inspector.core.clock import plural
from dns_inspector.core.errors import AppError, ConfirmationRequired
from dns_inspector.models.analysis_result import AnalysisSession
from dns_inspector.models.inspection import InspectionSession
from dns_inspector.models.profile import Profile
from dns_inspector.models.resolver import DnsTarget
from dns_inspector.ui.actions import Notify
from dns_inspector.ui.commands import RUN_KEYS, keys_text
from dns_inspector.ui.components.basic import Button, ElidedLabel, TabBar, label, line
from dns_inspector.ui.dialogs.base import confirm, show_error
from dns_inspector.ui.dialogs.resolver_dialog import confirm_public_dns
from dns_inspector.ui.pages.configuration_page import ConfigurationPage
from dns_inspector.ui.pages.history_page import HistoryPage
from dns_inspector.ui.pages.results_page import ResultsPage
from dns_inspector.ui.text import tooltip
from dns_inspector.ui.themes.tokens import Space
from dns_inspector.workers.worker_manager import RunState

CONFIGURATION, RESULTS, HISTORY = range(3)


class WorkspacePage(QWidget):
    back_requested = Signal()

    def __init__(self, context: AppContext, notify: Notify) -> None:
        super().__init__()
        self.setObjectName("page")
        self._context = context
        self.profile: Profile | None = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(Space.XL, Space.LG, Space.XL, Space.LG)
        layout.setSpacing(0)
        crumbs = QHBoxLayout()
        crumbs.setSpacing(0)
        back = Button("Profiles", variant="link", on_click=self.back_requested.emit)
        back.setAccessibleName("Back to profiles")
        crumbs.addWidget(back)
        slash = label("/", "muted")
        slash.setContentsMargins(Space.SM, 0, 0, 0)
        crumbs.addWidget(slash)
        self.crumb = ElidedLabel("", "secondary")
        crumbs.addSpacing(Space.SM)
        crumbs.addWidget(self.crumb, 1)
        layout.addLayout(crumbs)

        header = QHBoxLayout()
        header.setSpacing(Space.SM)
        self.title = ElidedLabel("", "title")
        header.addWidget(self.title, 1)
        self.busy_note = label("", "muted")
        header.addWidget(self.busy_note)
        self.pause_button = Button("Pause", "pause", on_click=self.pause_or_resume)
        self.cancel_button = Button("Cancel", "square", on_click=context.inspections.cancel)
        self.run_button = Button(
            "Run NSLookup",
            "play",
            "primary",
            on_click=self.run,
        )
        for button in (self.pause_button, self.cancel_button, self.run_button):
            header.addWidget(button)
        layout.addLayout(header)
        layout.addSpacing(Space.SM)
        self.tabs = TabBar([("Configuration", ""), ("Results", ""), ("History", "")])
        self.tabs.changed.connect(self.show_tab)
        layout.addWidget(self.tabs)
        layout.addWidget(line())
        layout.addSpacing(Space.LG)

        self.configuration = ConfigurationPage(context)
        self.results = ResultsPage(context, notify)
        self.history = HistoryPage(context, notify, standalone=False)
        self._pages = QStackedWidget()
        for page in (self.configuration, self.results, self.history):
            self._pages.addWidget(page)
        layout.addWidget(self._pages, 1)

        self.results.retry_requested.connect(self.retry)
        self.results.run_requested.connect(self.run)
        self.results.configure_requested.connect(lambda: self.show_tab(CONFIGURATION))
        self.results.analysed.connect(self.history.refresh)
        self.history.view_requested.connect(self.show_session)
        self.configuration.readiness_changed.connect(self._update_controls)
        context.inspections.state_changed.connect(self._update_controls)
        context.inspections.finished.connect(self._on_finished)

    # -- navigation ----------------------------------------------------------------

    def open(
        self,
        profile: Profile,
        session: InspectionSession | None = None,
        analysis: AnalysisSession | None = None,
    ) -> None:
        self.configuration.load(profile)
        self.results.open_profile(profile.id)
        self.profile = profile
        self.crumb.setText(profile.name)
        self.title.setText(profile.name)
        running = self._context.inspections.session
        if session is None and running and running.profile_id == profile.id:
            session = running
        stored = self._context.history.list(profile.id)
        self.history.show_profile(profile.id)
        if session:
            self.show_session(session, analysis)
        elif stored:
            self.results.show_session(stored[0])
            self.show_tab(CONFIGURATION)
        else:
            self.results.show_empty()
            self.show_tab(CONFIGURATION)
        self._update_controls()

    def close_profile(self) -> None:
        """Drop the open profile without saving; its data was replaced."""
        self.configuration.discard()
        self.results.discard()
        self.results.show_empty()
        self.profile = None

    def flush(self) -> bool:
        """Save every pending edit. Returns False if something could not be stored."""
        return self.configuration.flush() and self.results.flush()

    def show_tab(self, index: int) -> None:
        self.flush()
        if index == HISTORY:
            self.history.refresh()
        self.tabs.select(index)
        self._pages.setCurrentIndex(index)

    @property
    def current_tab(self) -> int:
        return self._pages.currentIndex()

    def show_session(
        self, session: InspectionSession, analysis: AnalysisSession | None = None
    ) -> None:
        self.results.show_session(session, analysis)
        self.show_tab(RESULTS)

    # -- execution -------------------------------------------------------------------

    def run(self) -> None:
        if not self.profile or self._context.inspections.is_running:
            return
        if not self.configuration.commit():
            return
        invalid = [e for e in self.configuration.entries if e.domain is None]
        planned = len(self.configuration.lookups)
        if (
            invalid
            and planned
            and not confirm(
                self,
                "Some lines are not valid domains",
                f"{plural(len(invalid), 'line')} will be skipped, starting with line "
                f"{invalid[0].line}. {plural(planned, 'valid domain')} will be looked up.",
                "Run Anyway",
            )
        ):
            self.show_tab(CONFIGURATION)
            return
        profile = self.profile
        self._start(
            lambda confirmed: self._context.inspections.start(profile, public_confirmed=confirmed),
            sum(e.is_usable for e in self.configuration.entries),  # different names
            profile.dns.public_targets,
        )

    def retry(self, positions: list[int]) -> None:
        source = self.results.session
        if source:
            results = list(self.results.results)
            chosen = [r for r in results if r.position in set(positions)]
            targets = dict.fromkeys(r.target for r in chosen)
            public = [t for t in targets if t.is_public]
            self._start(
                lambda confirmed: self._context.inspections.retry(
                    source, results, positions, public_confirmed=confirmed
                ),
                len({r.domain for r in chosen if r.target.is_public}),
                public,
            )

    def _start(
        self,
        action: Callable[[bool], InspectionSession],
        domains: int,
        public: Sequence[DnsTarget],
    ) -> None:
        """Start an inspection; asks first when names would go to public servers."""
        try:
            try:
                session = action(False)
            except ConfirmationRequired:
                if not confirm_public_dns(self, domains, public):
                    return
                session = action(True)
        except AppError as exc:
            show_error(self, str(exc), "The inspection cannot start")
            return
        self.show_session(session)
        self._update_controls()

    def pause_or_resume(self) -> None:
        controller = self._context.inspections
        if controller.state is RunState.PAUSED:
            controller.resume()
        else:
            controller.pause()

    def _on_finished(self, session: InspectionSession) -> None:
        if self.profile and session.profile_id == self.profile.id:
            self.history.refresh()

    def _update_controls(self) -> None:
        controller = self._context.inspections
        state, session = controller.state, controller.session
        here = bool(session and self.profile and session.profile_id == self.profile.id)
        busy = controller.is_running
        self.pause_button.setVisible(busy and here)
        self.cancel_button.setVisible(busy and here)
        self.run_button.setVisible(not (busy and here))
        ready = self.configuration.has_resolver
        self.run_button.setEnabled(ready and not busy)
        hint = f"Run NSLookup ({keys_text(RUN_KEYS)})" if ready else "Select a DNS resolver first"
        self.run_button.setToolTip(tooltip(hint))
        self.run_button.setText("Run Again" if self.results.session else "Run NSLookup")
        paused = state is RunState.PAUSED
        self.pause_button.setText("Resume" if paused else "Pause")
        self.pause_button.set_icon("play" if paused else "pause")
        self.pause_button.setEnabled(state is not RunState.CANCELLING)
        self.cancel_button.setEnabled(state is not RunState.CANCELLING)
        other = f"“{session.profile_name}” is being inspected" if busy and not here else ""
        self.busy_note.setText(other)
