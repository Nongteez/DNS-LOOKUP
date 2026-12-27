"""Keeps the parsed Hosts file up to date while the application is open."""

from __future__ import annotations

import logging

from PySide6.QtCore import QObject, QTimer, Signal

from dns_inspector.models.hosts import HostsSnapshot
from dns_inspector.services.hosts_service import HostsService
from dns_inspector.workers.task import run_in_background

log = logging.getLogger(__name__)


class HostsMonitor(QObject):
    """Compares time, size and identity of the file at short intervals.

    Notifications of the operating system get lost when an editor replaces the file, or when it
    is deleted and created again. Asking for the state of one local file costs next to nothing
    and covers all of these cases in one way.
    """

    changed = Signal()
    INTERVAL_MS = 1000
    # Editors remove or lock the file for a moment while they save it.
    PATIENCE = 3

    def __init__(self, service: HostsService) -> None:
        super().__init__()
        self._service = service
        self.snapshot: HostsSnapshot = service.unread()
        self._state: object = None  # the mark that the service gives a version of the file
        self._failures = 0
        self._reading = False
        self._again = False
        self._outdated = False
        self._active = False
        self._timer = QTimer(self, interval=self.INTERVAL_MS)
        self._timer.timeout.connect(self.check)

    def start(self) -> None:
        if not self._active:
            self._active = True
            self._timer.start()
            self.refresh()

    def stop(self) -> None:
        self._active = False
        self._timer.stop()

    def refresh(self) -> None:
        """Read now and show the outcome, also when the file seems unchanged."""
        self._failures = self.PATIENCE
        if self._active:
            self._timer.start()
        self._read()

    def adopt(self, snapshot: HostsSnapshot) -> None:
        """Show a version that was just read, for example after saving."""
        self.snapshot = snapshot
        self._state = None  # the next check reads once more
        self._outdated = self._reading  # that read may have started before the file was saved
        self.changed.emit()

    def check(self) -> None:
        state = self._service.state()
        # A file that could not be read is tried again until it can.
        if state != self._state or state is None or not self.snapshot.is_available:
            self._read()

    def _read(self) -> None:
        if self._reading:
            self._again = True
            return
        self._reading = True
        # Taken before the content: a change in between is noticed at the next check.
        state = self._service.state()
        run_in_background(
            self, self._service.read, lambda snapshot: self._done(state, snapshot), self._failed
        )

    def _done(self, state: object, snapshot: HostsSnapshot) -> None:
        self._reading = False
        if not self._active:
            return
        if self._outdated:
            self._outdated = self._again = False
            self._read()
            return
        if snapshot.is_available:
            self._state, self._failures = state, 0
        else:
            self._state = None
            self._failures += 1
        waiting = not snapshot.is_available and self._failures < self.PATIENCE
        if not waiting and snapshot != self.snapshot:
            self.snapshot = snapshot
            self.changed.emit()
        if self._again:
            self._again = False
            self._read()

    def _failed(self, message: str) -> None:
        self._reading = self._outdated = False
        self._timer.stop()  # an error in the program would repeat every second; Refresh tries again
        log.warning("The Hosts file could not be processed: %s", message)
