"""Run inspections on background threads and report progress to the UI."""

from __future__ import annotations

import logging
import threading
import uuid
from collections import deque
from collections.abc import Callable, Collection, Sequence
from dataclasses import replace
from enum import StrEnum

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal

from waf_dns_inspector.core.clock import utc_now
from waf_dns_inspector.core.dns_resolver import NslookupResolver
from waf_dns_inspector.core.errors import AppError, ConfirmationRequired, ValidationError
from waf_dns_inspector.core.rate_limiter import ExecutionControl
from waf_dns_inspector.core.subnet_matcher import parse_subnets
from waf_dns_inspector.core.validators import analyze_domains, validate_dns_config
from waf_dns_inspector.models.inspection import InspectionSession, SessionStatus, Summary
from waf_dns_inspector.models.lookup_result import DnsStatus, LookupResult, WafStatus
from waf_dns_inspector.models.profile import Profile
from waf_dns_inspector.models.resolver import DnsTarget
from waf_dns_inspector.services.lookup_service import LookupService
from waf_dns_inspector.storage.repositories import SessionRepository

log = logging.getLogger(__name__)


class RunState(StrEnum):
    IDLE = "Idle"
    RUNNING = "Running"
    PAUSED = "Paused"
    CANCELLING = "Cancelling"


class _Job:
    """State shared by the workers of one inspection."""

    def __init__(
        self, session: InspectionSession, results: list[LookupResult], todo: Collection[int]
    ) -> None:
        self.session = session
        self.results = results
        self.queue = deque(sorted(todo))
        self.control = ExecutionControl()
        self.lock = threading.Lock()
        self.active: dict[int, str] = {}
        self.workers_left = 0
        self.service: LookupService | None = None


class _Worker(QRunnable):
    def __init__(self, work: Callable[[], None]) -> None:
        super().__init__()
        self._work = work

    def run(self) -> None:
        self._work()


class InspectionController(QObject):
    """Runs one inspection at a time. Signals always arrive on the UI thread."""

    started = Signal(object)  # InspectionSession
    result_changed = Signal(str, object)  # session id, LookupResult
    state_changed = Signal(object)  # RunState
    finished = Signal(object)  # InspectionSession
    failed = Signal(str)
    _worked = Signal(object)  # _Job, sent by its last worker

    def __init__(
        self,
        sessions: SessionRepository,
        resolver_factory: Callable[[], NslookupResolver] = NslookupResolver,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._sessions = sessions
        self._resolver_factory = resolver_factory
        self._pool = QThreadPool(self)
        self._job: _Job | None = None
        self._state = RunState.IDLE
        self._worked.connect(self._close)

    # -- state ---------------------------------------------------------------

    @property
    def state(self) -> RunState:
        return self._state

    @property
    def is_running(self) -> bool:
        return self._job is not None

    @property
    def session(self) -> InspectionSession | None:
        return self._job.session if self._job else None

    @property
    def results(self) -> list[LookupResult]:
        return list(self._job.results) if self._job else []

    @property
    def active_domains(self) -> list[str]:
        job = self._job
        if job is None:
            return []
        with job.lock:
            return list(job.active.values())

    def _set_state(self, state: RunState) -> None:
        self._state = state
        self.state_changed.emit(state)

    # -- commands ------------------------------------------------------------

    def start(self, profile: Profile, *, public_confirmed: bool = False) -> InspectionSession:
        """Validate the profile, store its snapshot and start all lookups.

        Domain names go to a public DNS server only with `public_confirmed`.
        """
        self._require_idle()
        entries = analyze_domains(profile.domain_text)
        subnets = parse_subnets(profile.subnet_text)
        usable = [e for e in entries if e.is_usable]
        if not usable:
            raise ValidationError("Add at least one valid domain first.")
        if subnets.errors:
            first = subnets.errors[0]
            raise ValidationError(f"Fix the subnet on line {first.line}: {first.message}")
        if not subnets.rules:
            raise ValidationError("Add at least one Internal WAF subnet first.")
        targets = validate_dns_config(profile.dns)
        if not public_confirmed and any(t.is_public for t in targets):
            raise ConfirmationRequired
        session = InspectionSession(
            id=uuid.uuid4().hex,
            profile_id=profile.id,
            profile_name=profile.name,
            started_at=utc_now(),
            domains=entries,
            subnets=list(subnets.rules),
            dns=profile.dns,
            settings=profile.settings,
        )
        # All resolvers are asked for a domain before the next domain, so that the
        # answers that are compared are close together in time.
        pairs = ((e, t) for e in usable for t in targets)
        results = [
            LookupResult(
                position=i,
                original=e.original,
                domain=e.domain or "",
                resolver=t.name,
                requested_server=t.server,
            )
            for i, (e, t) in enumerate(pairs)
        ]
        return self._launch(session, results, range(len(results)))

    def retry(
        self,
        source: InspectionSession,
        results: Sequence[LookupResult],
        positions: Collection[int],
        *,
        public_confirmed: bool = False,
    ) -> InspectionSession:
        """Look up some domains again in a new session.

        The source session stays as it is. Results that are not retried are
        copied with their own timestamps, and the source's snapshot is reused so
        that all rows are judged by the same subnets.
        """
        self._require_idle()
        chosen = set(positions)
        if not chosen:
            raise ValidationError("There are no domains to retry.")
        if not public_confirmed and any(
            DnsTarget(r.resolver, r.requested_server).is_public
            for r in results
            if r.position in chosen
        ):
            raise ConfirmationRequired
        session = replace(
            source,
            id=uuid.uuid4().hex,
            parent_id=source.id,
            started_at=utc_now(),
            ended_at="",
            status=SessionStatus.RUNNING,
            summary=Summary(),
        )
        fresh = [
            LookupResult(
                r.position,
                r.original,
                r.domain,
                resolver=r.resolver,
                requested_server=r.requested_server,
            )
            if r.position in chosen
            else r
            for r in results
        ]
        return self._launch(session, fresh, chosen)

    def pause(self) -> None:
        if self._job and self._state is RunState.RUNNING:
            self._job.control.pause()
            self._set_state(RunState.PAUSED)

    def resume(self) -> None:
        if self._job and self._state is RunState.PAUSED:
            self._job.control.resume()
            self._set_state(RunState.RUNNING)

    def cancel(self) -> None:
        if self._job and self._state is not RunState.CANCELLING:
            self._job.control.cancel()
            self._set_state(RunState.CANCELLING)

    def shutdown(self) -> None:
        """Cancel and wait; used when the application closes."""
        if job := self._job:
            job.control.cancel()
            self._pool.waitForDone(10_000)
            self._close(job)

    # -- execution -----------------------------------------------------------

    def _require_idle(self) -> None:
        if self._job:
            raise ValidationError("Another inspection is still running.")

    def _launch(
        self, session: InspectionSession, results: list[LookupResult], todo: Collection[int]
    ) -> InspectionSession:
        session.summary = Summary.of(results)
        self._sessions.create(session, results)
        job = _Job(session, results, todo)
        self._job = job
        workers = min(session.settings.workers, len(job.queue))
        job.workers_left = workers
        self._pool.setMaxThreadCount(workers)
        self.started.emit(session)
        self._set_state(RunState.RUNNING)
        for _ in range(workers):
            self._pool.start(_Worker(lambda: self._work(job)))
        return session

    def _work(self, job: _Job) -> None:
        """Body of every worker thread."""
        try:
            with job.lock:
                if job.service is None:
                    job.service = LookupService(self._resolver_factory(), job.session, job.control)
            while not job.control.cancelled:
                job.control.wait_while_paused()
                with job.lock:
                    if job.control.cancelled or not job.queue:
                        break
                    position = job.queue.popleft()
                    pending = job.results[position]
                    job.active[position] = pending.domain
                self.result_changed.emit(
                    job.session.id, replace(pending, waf_status=WafStatus.RUNNING)
                )
                result = job.service.inspect(pending)
                with job.lock:
                    job.results[position] = result
                    job.active.pop(position, None)
                self._sessions.save_results(job.session.id, [result])
                self.result_changed.emit(job.session.id, result)
        except Exception as exc:
            job.control.cancel()
            log.exception("Inspection worker stopped")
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

    def _finish(self, job: _Job) -> None:
        """Runs on the last worker thread, so nothing else changes the job."""
        session = job.session
        stopped = [
            replace(
                r,
                waf_status=WafStatus.CANCELLED,
                dns_status=DnsStatus.CANCELLED,
                message="Cancelled before this lookup ran.",
            )
            for r in job.results
            if not r.waf_status.is_final
        ]
        for result in stopped:
            job.results[result.position] = result
        session.summary = Summary.of(job.results)
        session.status = (
            SessionStatus.CANCELLED if session.summary.cancelled else SessionStatus.COMPLETED
        )
        session.ended_at = utc_now()
        try:
            self._sessions.save_results(session.id, stopped)
            self._sessions.finish(session)
        except AppError as exc:
            log.exception("The inspection could not be closed in the database")
            self.failed.emit(str(exc))
        for result in stopped:
            self.result_changed.emit(session.id, result)
        self._worked.emit(job)

    def _close(self, job: _Job) -> None:
        """Runs on the UI thread, the only one that changes `_job` and `_state`."""
        if self._job is not job:
            return
        self._job = None
        self._state = RunState.IDLE
        self.finished.emit(job.session)
        self.state_changed.emit(RunState.IDLE)
