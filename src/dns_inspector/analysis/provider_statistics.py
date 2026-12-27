"""Counts of an analysis by domain and by provider, read from its stored rows."""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass

from dns_inspector.analysis.base_analyzer import RuleAnalyzer
from dns_inspector.analysis.providers import (
    NOT_USED,
    ProviderMatch,
    find_providers,
    names_providers,
    selected_providers,
)
from dns_inspector.models.analysis_result import AnalysisRow, AnalysisSession, AnalysisStatus
from dns_inspector.models.direct_access import RouteProvider
from dns_inspector.models.lookup_result import DnsStatus


@dataclass(frozen=True, slots=True)
class ProviderCount:
    name: str
    domains: int
    total: int
    # None: "Not used", which is no provider
    provider: ProviderMatch | RouteProvider | None = None

    @property
    def share(self) -> str:
        """Percentage of all domains, with one decimal where it is needed."""
        value = 100 * self.domains / self.total if self.total else 0
        return f"{value:.1f}".removesuffix(".0") + "%"


@dataclass(frozen=True, slots=True)
class DomainStatistics:
    """Every domain counts once, however many DNS servers were asked or providers match."""

    total: int
    counts: dict[str, int]  # by AnalysisStatus value
    providers: tuple[ProviderCount, ...]  # may overlap; "Not used" is the last one


def is_not_used(module: RuleAnalyzer, session: AnalysisSession, row: AnalysisRow) -> bool:
    """The answer was complete enough to compare, and no selected provider matches.

    A failed lookup never counts, also when it named an alias before it failed.
    """
    return (
        module.by_provider
        and row.analysis.status is AnalysisStatus.NOT_MATCHED
        and row.lookup.dns_status is DnsStatus.RESOLVED
        and names_providers(session)
    )


def domain_statistics(
    module: RuleAnalyzer, session: AnalysisSession, rows: Sequence[AnalysisRow]
) -> DomainStatistics:
    domains: dict[str, list[AnalysisRow]] = {}
    for row in rows:
        domains.setdefault(row.lookup.domain, []).append(row)
    counts: Counter[str] = Counter()
    matched: Counter[tuple[str, str]] = Counter()
    not_used = 0
    for found in domains.values():
        status = min((r.analysis.status for r in found), key=module.combine_order.index)
        counts[status.value] += 1
        not_used += all(is_not_used(module, session, r) for r in found)
        matched.update({p.key for r in found for p in find_providers(module, session, r.analysis)})
    total = len(domains)
    providers = [
        ProviderCount(p.name, matched[p.key], total, p) for p in selected_providers(module, session)
    ]
    if names_providers(session):
        providers.append(ProviderCount(NOT_USED, not_used, total))
    return DomainStatistics(total, dict(counts), tuple(providers))
