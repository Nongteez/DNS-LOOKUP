"""Run Direct Access inspections on background threads and report to the UI."""

from __future__ import annotations

import logging
import threading
import uuid
from collections import deque
from collections.abc import Callable
from copy import deepcopy
from dataclasses import dataclass

from PySide6.QtCore import QObject, QThreadPool, Signal

from dns_inspector.core.clock import utc_now
from dns_inspector.core.dns_resolver import NslookupResolver
from dns_inspector.core.errors import AppError, ConfirmationRequired, ValidationError
from dns_inspector.core.http_probe import HttpProbe
from dns_inspector.core.rate_limiter import ExecutionControl
from dns_inspector.models.direct_access import (
    DirectInspection,
    DnsEvidence,
    Exchange,
    InspectionKind,
    Stage,
    Target,
)
from dns_inspector.models.inspection import SessionStatus
from dns_inspector.services.direct_inspector import (
    DirectInspector,
    Plan,
    check_settings,
    system_name,
)
from dns_inspector.storage.direct_repository import DirectRepository
from dns_inspector.workers.worker_manager import _Worker

log = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class Step:
    """What one worker is doing now."""

    app: int
    stage: Stage
    origin: int


class _Job:
    def __init__(self, inspection: DirectInspection, plan: Plan) -> None:
        self.inspection = inspection
        self.overrides = plan.environment.overrides
        self.queue: deque[Target] = deque(inspection.targets)
        self.control = ExecutionControl()
        self.lock = threading.Lock()
        self.active: dict[int, Step] = {}
        self.finished_steps: dict[int, int] = {}  # by application
        self.workers_left = 0
        self.inspector: DirectInspector | None = None
        self.failed = False


class DirectController(QObject):
    """Runs one inspection at a time. Signals always arrive on the UI thread."""

    started = Signal(object)  # DirectInspection
    progressed = Signal(str)  # inspection id
    state_changed = Signal()
    finished = Signal(object)  # DirectInspection
    failed = Signal(str)
    _worked = Signal(object)  # _Job, sent by its last worker

    def __init__(
        self,
        repository: DirectRepository,
        resolver_factory: Callable[[], NslookupResolver],
        probe_factory: Callable[[], HttpProbe],
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._repository = repository
        self._resolver_factory = resolver_factory
        self._probe_factory = probe_factory
        self._pool = QThreadPool(self)
        self._job: _Job | None = None
        self._worked.connect(self._close)

    # -- state -------------------------------------------------------------------------------

    @property
    def is_running(self) -> bool:
        return self._job is not None

    @property
    def is_cancelling(self) -> bool:
        return self._job is not None and self._job.control.cancelled

    @property
    def inspection(self) -> DirectInspection | None:
        return self._job.inspection if self._job else None

    @property
    def active(self) -> list[Step]:
        job = self._job
        if job is None:
            return []
        with job.lock:
            return list(job.active.values())

    @property
    def finished_steps(self) -> dict[int, int]:
        job = self._job
        if job is None:
            return {}
        with job.lock:
            return dict(job.finished_steps)

    # -- commands ------------------------------------------------------------------------------

    def start(
        self, plan: Plan, *, authorized: bool, public_confirmed: bool = False
    ) -> DirectInspection:
        """Store the snapshot of a plan that the user has seen, and start it.

        `authorized` is the user's statement that these endpoints may be tested. Domain names go
        to a public DNS server only with `public_confirmed`.
        """
        if self._job:
            raise ValidationError("Another Direct Access inspection is still running.")
        if not authorized:
            raise ValidationError("Confirm first that you are authorized to test these endpoints.")
        if plan.blockers:
            raise ValidationError(plan.blockers[0])
        if check_settings(plan.settings).is_public and not public_confirmed:
            raise ConfirmationRequired
        profile = plan.profile
        inspection = DirectInspection(
            id=uuid.uuid4().hex,
            profile_id=profile.id,
            profile_name=profile.name,
            kind=InspectionKind.RETEST if plan.source else InspectionKind.FULL,
            started_at=utc_now(),
            targets=list(plan.targets),
            settings=deepcopy(plan.settings),
            report=deepcopy(profile.report),
            parent_id=plan.source.id if plan.source else "",
            engine=plan.environment.engine.label,
            system=system_name(),
            proxy=plan.environment.proxy,
            excluded=[_excluded(plan, row) for row, _ in plan.invalid],
            mapping=list(plan.mapping),
            planned=plan.steps,
        )
        self._repository.create(inspection)
        job = _Job(inspection, plan)
        self._job = job
        workers = min(inspection.settings.workers, len(job.queue))
        job.workers_left = workers
        self._pool.setMaxThreadCount(workers)
        log.info(
            "Direct Access started: %d applications, %d origins",
            len(inspection.targets),
            inspection.origin_count,
        )
        self.started.emit(inspection)
        self.state_changed.emit()
        for _ in range(workers):
            self._pool.start(_Worker(lambda: self._work(job)))
        return inspection

    def cancel(self) -> None:
        if self._job and not self._job.control.cancelled:
            self._job.control.cancel()
            self.state_changed.emit()

    def shutdown(self) -> None:
        """Cancel and wait; used when the application closes."""
        if job := self._job:
            job.control.cancel()
            self._pool.waitForDone(15_000)
            self._close(job)

    # -- execution -------------------------------------------------------------------------------

    def _work(self, job: _Job) -> None:
        """Body of every worker thread."""
        try:
            with job.lock:
                if job.inspector is None:
                    job.inspector = DirectInspector(
                        job.inspection,
                        job.overrides,
                        self._resolver_factory(),
                        self._probe_factory(),
                        job.control,
                        lambda *step: self._save(job, *step),
                    )
            while not job.control.cancelled:
                with job.lock:
                    if not job.queue:
                        break
                    target = job.queue.popleft()

                def on_step(stage: Stage, origin: int, app: int = target.index) -> None:
                    with job.lock:
                        job.active[app] = Step(app, stage, origin)
                    self.progressed.emit(job.inspection.id)

                try:
                    job.inspector.inspect(target, on_step)
                finally:
                    with job.lock:
                        job.active.pop(target.index, None)
        except Exception as exc:
            job.failed = True
            job.control.cancel()
            log.exception("Direct Access worker stopped")
            self.failed.emit(
                str(exc)
                if isinstance(exc, AppError)
                else "The inspection stopped unexpectedly. Details are in the log folder."
            )
        finally:
            with job.lock:
                job.workers_left -= 1
                last = job.workers_left == 0
            if last:
                self._finish(job)

    def _save(
        self,
        job: _Job,
        app: int,
        stage: Stage,
        origin: int,
        evidence: DnsEvidence | Exchange,
        text: str,
    ) -> None:
        with job.lock:
            done = job.inspection.done + 1
            self._repository.save_step(job.inspection.id, app, stage, origin, evidence, text, done)
            job.inspection.done = done
            job.finished_steps[app] = job.finished_steps.get(app, 0) + 1
        self.progressed.emit(job.inspection.id)

    def _finish(self, job: _Job) -> None:
        """Runs on the last worker thread, so nothing else changes the job."""
        inspection = job.inspection
        if job.failed:
            inspection.status = SessionStatus.INTERRUPTED
        elif job.control.cancelled and inspection.done < inspection.planned:
            inspection.status = SessionStatus.CANCELLED
        else:
            inspection.status = SessionStatus.COMPLETED
        inspection.ended_at = utc_now()
        try:
            self._repository.finish(inspection)
            log.info("Direct Access ended: %s", inspection.status.name)
        except AppError as exc:
            log.exception("The inspection could not be closed in the database")
            self.failed.emit(str(exc))
        self._worked.emit(job)

    def _close(self, job: _Job) -> None:
        """Runs on the UI thread, the only one that changes `_job`."""
        if self._job is not job:
            return
        self._job = None
        self.finished.emit(job.inspection)
        self.state_changed.emit()


def _excluded(plan: Plan, row: int) -> str:
    app = plan.profile.applications[row]
    reason = next(c for r, c in plan.invalid if r == row).errors[0].text
    return f"Row {row + 1}, {app.name.strip() or app.domain.strip() or 'no name'}: {reason}"
