"""Inspection sessions and their immutable configuration snapshot."""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field
from enum import StrEnum

from waf_dns_inspector.models.lookup_result import LookupResult, WafStatus
from waf_dns_inspector.models.profile import ExecutionSettings
from waf_dns_inspector.models.resolver import DnsConfig
from waf_dns_inspector.models.subnet import SubnetRule


class SessionStatus(StrEnum):
    RUNNING = "running"
    COMPLETED = "completed"
    CANCELLED = "cancelled"
    INTERRUPTED = "interrupted"

    @property
    def label(self) -> str:
        return self.value.capitalize()


@dataclass(frozen=True, slots=True)
class DomainEntry:
    """One input line. The original text is always kept."""

    line: int
    original: str
    domain: str | None
    error: str = ""
    is_duplicate: bool = False

    @property
    def is_usable(self) -> bool:
        return self.domain is not None and not self.is_duplicate


@dataclass(frozen=True, slots=True)
class Summary:
    total: int = 0
    matched: int = 0
    not_matched: int = 0
    mixed: int = 0
    unresolved: int = 0
    error: int = 0
    cancelled: int = 0
    not_evaluated: int = 0  # resolved, but the inspection has no WAF subnets

    @property
    def completed(self) -> int:
        evaluated = self.matched + self.not_matched + self.mixed
        return evaluated + self.not_evaluated + self.unresolved + self.error

    @classmethod
    def of(cls, results: Iterable[LookupResult]) -> Summary:
        counts = Counter(r.outcome for r in results)
        return cls(
            total=sum(counts.values()),
            matched=counts[WafStatus.MATCHED],
            not_matched=counts[WafStatus.NOT_MATCHED],
            mixed=counts[WafStatus.MIXED],
            unresolved=counts[WafStatus.UNRESOLVED],
            error=counts[WafStatus.ERROR],
            cancelled=counts[WafStatus.CANCELLED],
            not_evaluated=counts[WafStatus.NOT_EVALUATED],
        )


@dataclass(slots=True)
class InspectionSession:
    id: str
    profile_id: str
    profile_name: str
    started_at: str
    domains: list[DomainEntry]
    subnets: list[SubnetRule]
    dns: DnsConfig
    settings: ExecutionSettings
    ended_at: str = ""
    status: SessionStatus = SessionStatus.RUNNING
    summary: Summary = field(default_factory=Summary)
    parent_id: str | None = None

    @property
    def has_subnets(self) -> bool:
        """False for a DNS-only inspection, which has no WAF evaluation."""
        return bool(self.subnets)

    @property
    def domain_count(self) -> int:
        """Domains looked up; the summary counts one lookup per domain and resolver."""
        return self.summary.total // len(self.dns.targets)
