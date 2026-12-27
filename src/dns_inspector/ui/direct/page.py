"""Direct Access: the list of its profiles, and the workspace of the open one."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from PySide6.QtCore import QTimer, Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QProgressBar,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from dns_inspector.app import AppContext
from dns_inspector.core.clock import plural
from dns_inspector.core.direct_filter import COMBINED, EXPECTED
from dns_inspector.core.errors import AppError, ConfirmationRequired
from dns_inspector.models.direct_access import Combined, DirectInspection, DirectProfile, Stage
from dns_inspector.services.direct_export import Scope
from dns_inspector.services.direct_inspector import Plan
from dns_inspector.services.direct_service import Loaded, RetestRow
from dns_inspector.ui.actions import Notify
from dns_inspector.ui.commands import RUN_KEYS, keys_text
from dns_inspector.ui.components.basic import Button, ElidedLabel, TabBar, label, line
from dns_inspector.ui.dialogs.base import show_error
from dns_inspector.ui.dialogs.resolver_dialog import confirm_public_dns
from dns_inspector.ui.direct.assess_dialog import AssessDialog
from dns_inspector.ui.direct.configuration import INVENTORY, DirectConfiguration
from dns_inspector.ui.direct.history import DirectHistory
from dns_inspector.ui.direct.logs import LogsTab, read_logs
from dns_inspector.ui.direct.overview import DirectOverviewTab
from dns_inspector.ui.direct.parts import inspection_text
from dns_inspector.ui.direct.profile_list import DirectProfileList
from dns_inspector.ui.direct.reports import ReportsTab
from dns_inspector.ui.direct.results import ResultsTab
from dns_inspector.ui.direct.retest import RetestTab
from dns_inspector.ui.direct.run_dialog import RunDialog
from dns_inspector.ui.text import tooltip
from dns_inspector.ui.themes.tokens import Space
from dns_inspector.workers.task import run_in_background

CONFIGURATION, OVERVIEW, RESULTS, RETEST, LOGS, HISTORY, REPORTS = range(7)
_TABS = ("Configuration", "Overview", "Results", "Retest", "Raw Logs", "History", "Reports")
_LIVE_MS = 700  # between two updates while an inspection runs


@dataclass(frozen=True, slots=True)
class _Read:
    loaded: Loaded | None
    retests: list[RetestRow]
    newest: str  # ID of the latest full inspection


class DirectWorkspace(QWidget):
    back_requested = Signal()
    open_requested = Signal(object)  # an inspection of any profile

    def __init__(self, context: AppContext, notify: Notify) -> None:
        super().__init__()
        self._context, self._notify = context, notify
        self.profile: DirectProfile | None = None
        self.loaded: Loaded | None = None
        self._wanted = ""  # ID of the inspection to show; empty for the newest one
        self._newest = ""
        self._request = 0
        self._reading = self._again = False
        self._live = QTimer(self, singleShot=True, interval=_LIVE_MS)
        self._live.timeout.connect(self.reload)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(Space.XL, Space.LG, Space.XL, Space.LG)
        layout.setSpacing(0)
        layout.addLayout(self._crumbs())
        layout.addLayout(self._header())
        self.progress_row = self._progress()
        layout.addWidget(self.progress_row)
        layout.addSpacing(Space.SM)
        self.tabs = TabBar([(name, "") for name in _TABS])
        self.tabs.changed.connect(self.show_tab)
        layout.addWidget(self.tabs)
        layout.addWidget(line())
        layout.addSpacing(Space.MD)

        self.configuration = DirectConfiguration(context, notify)
        self.results = ResultsTab(context, notify)
        self.overview = DirectOverviewTab(self.results.images)
        self.retest = RetestTab()
        self.logs = LogsTab(context, notify)
        self.history = DirectHistory(context)
        self.reports = ReportsTab(context, notify)
        self.reports.selected = self.results.selected_apps
        self.reports.query = lambda: self.results.query
        self._pages = QStackedWidget()
        for page in (self.configuration, self.overview, self.results, self.retest, self.logs,
                     self.history, self.reports):  # fmt: skip
            self._pages.addWidget(page)
        layout.addWidget(self._pages, 1)

        self.configuration.changed.connect(self._update_controls)
        self.configuration.inventory.selection_changed.connect(self._update_controls)
        self.overview.run_requested.connect(self.run)
        self.overview.application_opened.connect(self._open_application)
        self.overview.filter_requested.connect(self._open_filter)
        self.overview.exposed_requested.connect(self._open_exposed)
        self.results.assess_requested.connect(self._assess_results)
        self.results.retest_requested.connect(self.start_retest)
        self.results.export_requested.connect(self._export_results)
        self.results.log_requested.connect(self._open_log)
        self.retest.test_requested.connect(self.start_retest)
        self.retest.assess_requested.connect(self.assess)
        self.retest.open_requested.connect(self.show_inspection)
        self.history.open_requested.connect(self.open_requested)
        self.history.deleted.connect(self._deleted)
        self.reports.changed.connect(self.configuration.report_edited)
        runs = context.direct_runs
        runs.progressed.connect(self._progressed)
        runs.state_changed.connect(self._update_controls)
        runs.finished.connect(self._finished)

    # -- construction --------------------------------------------------------------------------

    def _crumbs(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(0)
        back = Button("Direct Access", variant="link", on_click=self.back_requested.emit)
        back.setAccessibleName("Back to the Direct Access profiles")
        row.addWidget(back)
        slash = label("/", "muted")
        slash.setContentsMargins(Space.SM, 0, Space.SM, 0)
        row.addWidget(slash)
        self.crumb = ElidedLabel("", "secondary")
        row.addWidget(self.crumb, 1)
        self.latest_button = Button("Show Latest", "rotate-ccw", "link", on_click=self.show_latest)
        row.addWidget(self.latest_button)
        return row

    def _header(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(Space.SM)
        self.title = ElidedLabel("", "title")
        row.addWidget(self.title, 1)
        self.busy_note = label("", "muted")
        row.addWidget(self.busy_note)
        self.cancel_button = Button("Cancel", "square", on_click=self._context.direct_runs.cancel)
        self.run_selected_button = Button(
            "Run Selected…", "list-checks", on_click=self.run_selected
        )
        self.run_button = Button("Run Inspection…", "play", "primary", on_click=self.run)
        for button in (self.cancel_button, self.run_selected_button, self.run_button):
            row.addWidget(button)
        return row

    def _progress(self) -> QWidget:
        holder = QWidget()
        box = QVBoxLayout(holder)
        box.setContentsMargins(0, Space.SM, 0, 0)
        box.setSpacing(Space.XS)
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.setAccessibleName("Progress of the inspection")
        box.addWidget(self.bar)
        self.progress_text = ElidedLabel("", "secondary")
        box.addWidget(self.progress_text)
        return holder

    # -- profile ---------------------------------------------------------------------------------

    def open(self, profile: DirectProfile, inspection: DirectInspection | None = None) -> None:
        self.profile = profile
        self.crumb.setText(profile.name)
        self.title.setText(profile.name)
        self.configuration.load(profile)
        self.reports.load_profile(profile)
        self.history.show_profile(profile.id)
        self._show_read(None)
        running = self._context.direct_runs.inspection
        if inspection is None and running and running.profile_id == profile.id:
            inspection = running
        self._wanted = inspection.id if inspection else ""
        self.show_tab(OVERVIEW if inspection else CONFIGURATION)
        self.reload()
        self._update_controls()

    def close_profile(self) -> None:
        """Forget the open profile without saving it."""
        self._request += 1
        self._live.stop()
        self.configuration.discard()
        self.profile = None
        self._show_read(None)

    def flush(self) -> bool:
        if self.profile is None:
            return True
        saved = self.configuration.flush()
        self.crumb.setText(self.profile.name)
        self.title.setText(self.profile.name)
        return saved

    # -- what is shown ---------------------------------------------------------------------------

    @property
    def current_tab(self) -> int:
        return self._pages.currentIndex()

    def show_tab(self, index: int) -> None:
        self.flush()
        self.tabs.select(index)
        self._pages.setCurrentIndex(index)
        if index == CONFIGURATION:
            self.configuration.load_providers()
        elif index == HISTORY:
            self.history.refresh()
        elif index == LOGS:
            self._load_logs()
        elif index == REPORTS:
            self.reports.sync()
        self._update_controls()

    def show_inspection(self, inspection: DirectInspection) -> None:
        self._wanted = inspection.id
        self.reload()
        self.show_tab(OVERVIEW)

    def show_latest(self) -> None:
        self._wanted = ""
        self.reload()

    def reload(self) -> None:
        """Read the inspection in the background. A request during that is done afterwards."""
        if self.profile is None:
            return
        self._live.stop()
        if self._reading:
            self._again = True
            return
        self._reading = True
        self._request += 1
        request, profile_id, wanted = self._request, self.profile.id, self._wanted
        service = self._context.direct

        def read() -> _Read:
            newest = service.latest(profile_id)
            chosen = wanted or (newest.id if newest else "")
            loaded = service.load(chosen) if chosen else None
            pairs = service.retest_rows(loaded) if loaded and loaded.inspection.ended_at else []
            return _Read(loaded, pairs, newest.id if newest else "")

        def ended(show: Callable[[], None]) -> None:
            self._reading = False
            if self._again:
                self._again = False
                self.reload()
            elif request == self._request:
                show()

        def failed(message: str) -> None:
            self._wanted = ""
            show_error(self, message, "The inspection cannot be shown")

        run_in_background(
            self,
            read,
            lambda found: ended(lambda: self._show_read(found)),
            lambda message: ended(lambda: failed(message)),
        )

    def _show_read(self, found: _Read | None) -> None:
        self.loaded = loaded = found.loaded if found else None
        self._newest = found.newest if found else ""
        self.overview.show_loaded(loaded)
        self.results.show_loaded(loaded)
        self.retest.show_loaded(loaded, found.retests if found else [])
        self.reports.show_loaded(loaded)
        if loaded is None:
            self.logs.clear()
        elif self.current_tab == LOGS:
            self._load_logs()
        self._update_controls()

    def _load_logs(self) -> None:
        loaded, profile = self.loaded, self.profile
        if loaded and profile:
            self.logs.load(lambda: read_logs(self._context, loaded, profile.report))

    def _open_application(self, app: int) -> None:
        self.show_tab(RESULTS)
        self.results.open_application(app)

    def _open_filter(self, category: str, key: str) -> None:
        self.results.show_filter(category, key)
        self.show_tab(RESULTS)

    def _open_exposed(self, provider: str, export: bool) -> None:
        """Routed applications that are still directly accessible, of one provider or of all."""
        chosen = {COMBINED: {Combined.EXPOSED.value}}
        if provider:
            chosen[EXPECTED] = {provider}
        self.results.show_filters(chosen)
        if export:
            self.reports.choose_scope(Scope.FILTERED)
        self.show_tab(REPORTS if export else RESULTS)

    def _open_log(self, app: int, origin: int) -> None:
        self.show_tab(LOGS)
        self.logs.open_place(app, origin)

    def _export_results(self) -> None:
        """The selection, or else what the filter shows, or else everything."""
        if self.results.selected_apps():
            scope = Scope.SELECTED
        else:
            scope = Scope.FILTERED if self.results.query.is_active else Scope.ALL
        self.reports.choose_scope(scope)
        self.show_tab(REPORTS)

    def _deleted(self, inspection_id: str) -> None:
        if self.loaded and inspection_id in (
            self.loaded.inspection.id, self.loaded.inspection.parent_id
        ):  # fmt: skip
            self._wanted = ""
        self.reload()

    # -- running ---------------------------------------------------------------------------------

    def run(self) -> None:
        self._run(None)

    def run_selected(self) -> None:
        self.configuration.inventory.commit()
        rows = self.configuration.inventory.selected_numbers()
        if rows:
            self._run(rows)

    def _run(self, rows: list[int] | None) -> None:
        profile = self.profile
        if profile is None or self._context.direct_runs.is_running or not self.flush():
            return
        planner = self._context.direct_planner
        self._start(lambda: planner.plan(profile, rows), retest=False)

    def start_retest(self, apps: list[int]) -> None:
        """Repeat applications of the shown inspection. A retest repeats its original."""
        profile, loaded = self.profile, self.loaded
        if profile is None or loaded is None:
            return
        if self._context.direct_runs.is_running:
            show_error(self, "Wait for the running inspection or cancel it first.", "Not now")
            return
        service, planner = self._context.direct, self._context.direct_planner
        source = loaded.inspection

        def make() -> Plan:
            original = service.inspection(source.parent_id) if source.parent_id else source
            return planner.plan_retest(profile, original, apps)

        self._start(make, retest=True)

    def _start(self, make: Callable[[], Plan], *, retest: bool) -> None:
        dialog = RunDialog(self, make, retest=retest)
        if not dialog.exec() or dialog.plan is None:
            return
        plan, runs = dialog.plan, self._context.direct_runs
        try:
            try:
                runs.start(plan, authorized=dialog.authorized.isChecked())
            except ConfirmationRequired:
                domains = len({t.domain for t in plan.targets})
                if not confirm_public_dns(self, domains, [plan.settings.target]):
                    return
                runs.start(plan, authorized=True, public_confirmed=True)
        except AppError as exc:
            show_error(self, str(exc), "The inspection cannot start")
            return
        # The original stays on the screen during a retest.
        if not retest:
            self._wanted = ""
            self.reload()
            self.show_tab(OVERVIEW)

    def _here(self) -> DirectInspection | None:
        """The running inspection, if it belongs to the open profile."""
        running = self._context.direct_runs.inspection
        mine = running and self.profile and running.profile_id == self.profile.id
        return running if mine else None

    def _progressed(self, inspection_id: str) -> None:
        if not self._here():
            return
        self._show_progress()
        shown = self.loaded is not None and self.loaded.inspection.id == inspection_id
        if shown and not self._live.isActive():
            self._live.start()

    def _show_progress(self) -> None:
        running = self._here()
        self.progress_row.setVisible(running is not None)
        if running is None:
            return
        runs = self._context.direct_runs
        self.bar.setMaximum(max(1, running.planned))
        self.bar.setValue(running.done)
        steps = {t.index: 2 + len(t.origins) for t in running.targets}
        names = {t.index: t for t in running.targets}
        ended = sum(steps[app] <= done for app, done in runs.finished_steps.items())
        text = f"{ended:,} of {plural(len(running.targets), 'application')}, "
        text += f"{running.done:,} of {running.planned:,} steps"
        now = []
        for step in runs.active:
            target = names[step.app]
            what = step.stage.label
            if step.stage is Stage.DIRECT:
                what = f"origin {step.origin + 1} of {len(target.origins)}"
            now.append(f"{target.name}: {what}")
        if runs.is_cancelling:
            text = f"Cancelling… {text}"
        self.progress_text.setText(" · ".join([text, *now]))

    def _finished(self, inspection: DirectInspection) -> None:
        if self.profile and inspection.profile_id == self.profile.id:
            self.history.refresh()
            self.reload()

    # -- assessments ----------------------------------------------------------------------------

    def _assess_results(self, places: list) -> None:
        if self.loaded:
            self.assess(self.loaded.inspection, places)

    def assess(self, inspection: DirectInspection, places: list) -> None:
        reviewer = self.profile.report.prepared_by if self.profile else ""
        dialog = AssessDialog(
            self,
            places,
            lambda *values: self._context.direct.assess(inspection.id, *values),
            reviewer,
        )
        if dialog.exec():
            self.reload()
            self._notify("Assessment saved")

    # -- controls -----------------------------------------------------------------------------

    def _update_controls(self) -> None:
        runs, here = self._context.direct_runs, self._here()
        busy = runs.is_running
        self.cancel_button.setVisible(here is not None)
        self.cancel_button.setEnabled(not runs.is_cancelling)
        inventory = self.configuration.inventory
        ready = any(not a.is_empty for a in inventory.applications)
        chosen = len(inventory.selected_numbers()) if self.current_tab == CONFIGURATION else 0
        for button in (self.run_button, self.run_selected_button):
            button.setVisible(here is None)
        self.run_button.setEnabled(ready and not busy)
        self.run_selected_button.setVisible(here is None and self.current_tab == CONFIGURATION)
        self.run_selected_button.setEnabled(chosen > 0 and ready and not busy)
        hint = f"Check the plan, then start ({keys_text(RUN_KEYS)})"
        self.run_button.setToolTip(tooltip(hint if ready else "Enter applications first"))
        other = runs.inspection
        self.busy_note.setText(
            f"“{other.profile_name}” is being inspected" if other and not here else ""
        )
        self.retest.set_busy(busy)
        shown = self.loaded.inspection if self.loaded else None
        older = shown is not None and shown.id != self._newest
        self.latest_button.setVisible(older)
        if self.profile:
            name = self.profile.name
            self.crumb.setText(f"{name} · {inspection_text(shown)}" if older and shown else name)
        self._show_progress()


class DirectAccessPage(QWidget):
    def __init__(self, context: AppContext, notify: Notify) -> None:
        super().__init__()
        self.setObjectName("page")
        self._context = context
        self._notify = notify
        self._workspace: DirectWorkspace | None = None
        self.list = DirectProfileList(context)
        self._stack = QStackedWidget()
        self._stack.addWidget(self.list)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self._stack)
        self.list.opened.connect(self.open)
        context.direct_runs.finished.connect(lambda _: self.refresh())

    @property
    def workspace(self) -> DirectWorkspace:
        """Built when a profile is first opened: its seven tabs would slow down every start."""
        if self._workspace is None:
            self._workspace = DirectWorkspace(self._context, self._notify)
            self._workspace.back_requested.connect(self.show_list)
            self._workspace.open_requested.connect(self.open_inspection)
            self._stack.addWidget(self._workspace)
        return self._workspace

    @property
    def is_open(self) -> bool:
        return self._stack.currentWidget() is not self.list

    def refresh(self) -> None:
        if not self.is_open:
            self.list.refresh()

    def show_list(self) -> None:
        if self.flush():
            self.close_profile()
            self.list.refresh()

    def close_profile(self) -> None:
        """Forget the open profile. After the stored data was replaced, nothing may be saved."""
        if self._workspace:
            self._workspace.close_profile()
        self._stack.setCurrentWidget(self.list)

    def open(self, profile_id: str, inspection: DirectInspection | None = None) -> None:
        if not self.flush():
            return
        try:
            profile = self._context.direct.get(profile_id)
        except AppError as exc:
            show_error(self, str(exc))
            self.list.refresh()
            return
        self.workspace.open(profile, inspection)
        self._stack.setCurrentWidget(self.workspace)

    def open_inspection(self, inspection: DirectInspection) -> None:
        profile = self.workspace.profile if self.is_open else None
        if profile and profile.id == inspection.profile_id:
            self.workspace.show_inspection(inspection)
        else:
            self.open(inspection.profile_id, inspection)

    def flush(self) -> bool:
        return self._workspace is None or self._workspace.flush()

    def run(self) -> None:
        if self.is_open:
            self.workspace.run()

    def import_applications(self) -> None:
        if self.is_open:
            self.workspace.show_tab(CONFIGURATION)
            self.workspace.configuration.show_part(INVENTORY)
            self.workspace.configuration.inventory.choose_file()

    def focus_search(self) -> None:
        if not self.is_open:
            self.list.search.setFocus()
            return
        w = self.workspace
        fields = {
            CONFIGURATION: w.configuration.inventory.search, RESULTS: w.results.search,
            RETEST: w.retest.search, LOGS: w.logs.search,
        }  # fmt: skip
        if field := fields.get(w.current_tab):
            field.setFocus()

    def close_details(self) -> None:
        if self.is_open and self.workspace.current_tab == RESULTS:
            self.workspace.results.close_details()
