"""Stored inspections: reading, deleting, recovering and comparing."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum

from waf_dns_inspector.core.clock import utc_now
from waf_dns_inspector.core.errors import StorageError, ValidationError
from waf_dns_inspector.models.inspection import InspectionSession, SessionStatus, Summary
from waf_dns_inspector.models.lookup_result import DnsStatus, LookupResult, WafStatus
from waf_dns_inspector.models.resolver import DnsTarget
from waf_dns_inspector.storage.repositories import SessionRepository


class Change(StrEnum):
    NEW = "New domain"
    REMOVED = "Removed domain"
    STATUS = "Status"
    IPS = "IP addresses"
    CNAME = "CNAME"
    SUBNETS = "Matched subnets"


@dataclass(frozen=True, slots=True)
class DomainChange:
    domain: str
    old: LookupResult | None
    new: LookupResult | None
    changes: tuple[Change, ...]
    target: DnsTarget | None = None  # set when several resolvers are compared


@dataclass(frozen=True, slots=True)
class Comparison:
    older: InspectionSession
    newer: InspectionSession
    rows: list[DomainChange] = field(default_factory=list)
    unchanged: int = 0
    not_comparable: int = 0

    @property
    def subnets_differ(self) -> bool:
        return {s.network for s in self.older.subnets} != {s.network for s in self.newer.subnets}

    @property
    def evaluation_differs(self) -> bool:
        """Only one of the inspections had WAF subnets."""
        return self.older.has_subnets != self.newer.has_subnets

    @property
    def resolvers_differ(self) -> bool:
        return set(self.older.dns.targets) != set(self.newer.dns.targets)


class HistoryService:
    def __init__(self, sessions: SessionRepository) -> None:
        self._sessions = sessions

    def list(self, profile_id: str | None = None) -> list[InspectionSession]:
        return self._sessions.list(profile_id)

    def get(self, session_id: str) -> InspectionSession:
        session = self._sessions.get(session_id)
        if session is None:
            raise StorageError("This inspection no longer exists.")
        return session

    def results(self, session_id: str) -> list[LookupResult]:
        return self._sessions.results(session_id)

    def delete(self, session_id: str) -> None:
        self._sessions.delete(session_id)

    def recover_interrupted(self) -> int:
        """Close sessions that were still running when the application stopped."""
        sessions = self._sessions.unfinished()
        for session in sessions:
            results = self._sessions.results(session.id)
            open_results = [r for r in results if not r.waf_status.is_final]
            for result in open_results:
                result.waf_status = WafStatus.CANCELLED
                result.dns_status = DnsStatus.CANCELLED
                result.message = "The application closed before this lookup ran."
            self._sessions.save_results(session.id, open_results)
            session.status = SessionStatus.INTERRUPTED
            session.ended_at = max((r.timestamp for r in results), default="") or utc_now()
            session.summary = Summary.of(results)
            self._sessions.finish(session)
        return len(sessions)

    def compare(self, first_id: str, second_id: str) -> Comparison:
        older, newer = sorted((self.get(first_id), self.get(second_id)), key=lambda s: s.started_at)
        if older.id == newer.id or older.profile_id != newer.profile_id:
            raise ValidationError("Choose two different inspections of the same profile")
        old_targets, new_targets = older.dns.targets, newer.dns.targets
        # Two single-resolver inspections are compared even when the resolver was
        # changed. Otherwise only the resolvers that both have can be compared.
        several = len(old_targets) > 1 or len(new_targets) > 1
        shared = [t for t in new_targets if t in old_targets]
        if several and not shared:
            raise ValidationError("These inspections have no DNS resolver in common.")

        def index(session: InspectionSession) -> dict[tuple, LookupResult]:
            found = {}
            for r in self.results(session.id):
                target = DnsTarget(r.resolver, r.requested_server) if several else None
                if target is None or target in shared:
                    found[r.domain, target] = r
            return found

        old, new = index(older), index(newer)
        rows: list[DomainChange] = []
        unchanged = not_comparable = 0
        for key in dict.fromkeys([*new, *old]):
            before, after = old.get(key), new.get(key)
            changes = compare_results(before, after)
            if changes:
                rows.append(DomainChange(key[0], before, after, changes, key[1]))
            elif before and not before.dns_status.is_answer:
                not_comparable += 1
            else:
                unchanged += 1
        return Comparison(older, newer, rows, unchanged, not_comparable)


def compare_results(old: LookupResult | None, new: LookupResult | None) -> tuple[Change, ...]:
    if old is None:
        return (Change.NEW,)
    if new is None:
        return (Change.REMOVED,)
    changes = []
    # Without subnets there is no WAF status, so only what DNS said can change.
    evaluated = WafStatus.NOT_EVALUATED not in (old.waf_status, new.waf_status)
    if old.waf_status is not new.waf_status if evaluated else old.dns_status is not new.dns_status:
        changes.append(Change.STATUS)
    # A timeout or a cancelled lookup must not be shown as "all addresses were removed".
    if old.dns_status.is_answer and new.dns_status.is_answer:
        if {m.ip for m in old.ips} != {m.ip for m in new.ips}:
            changes.append(Change.IPS)
        if old.cname_chain != new.cname_chain:
            changes.append(Change.CNAME)
        if evaluated and set(old.matched_subnets) != set(new.matched_subnets):
            changes.append(Change.SUBNETS)
    return tuple(changes)
