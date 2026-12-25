"""Differences between the answers of several resolvers for the same domain."""

from __future__ import annotations

import ipaddress
from collections.abc import Callable, Hashable, Sequence
from dataclasses import dataclass
from enum import StrEnum

from dns_inspector.analysis.base_analyzer import AnalysisModule
from dns_inspector.models.lookup_result import DnsStatus, LookupResult, occurrence_label
from dns_inspector.models.resolver import DnsTarget


class ResolverComparison(AnalysisModule):
    """Needs no rules and is calculated when it is shown, so it is not stored."""

    id = "dns_comparison"
    name = "Resolver Comparison"
    icon = "git-compare-arrows"
    description = "Compare the answers that several DNS resolvers gave for the same domain."
    note = (
        "A difference is not always a fault. Large services give different addresses to different "
        "DNS servers."
    )
    min_resolvers = 2


class Difference(StrEnum):
    DNS = "DNS status"
    IPS = "IPs"
    SCOPE = "Internal vs public"
    CNAME = "CNAME"


@dataclass(frozen=True, slots=True)
class DomainComparison:
    domain: str
    results: tuple[LookupResult | None, ...]  # one per target, in the order of the session
    differences: tuple[Difference, ...]
    answered: int
    occurrence: int = 1  # above 1 for a domain that was looked up again on purpose

    @property
    def label(self) -> str:
        return occurrence_label(self.domain, self.occurrence)

    @property
    def first(self) -> LookupResult:
        return next(r for r in self.results if r)

    @property
    def text(self) -> str:
        """What the comparison found, in words."""
        if self.differences:
            return ", ".join(self.differences)
        done = [r for r in self.results if r and r.is_final]
        if len(done) < len(self.results):
            return "Waiting" if len(done) < sum(r is not None for r in self.results) else "Partial"
        return "Same answer" if self.answered == len(self.results) else "Not comparable"


def compare_resolvers(
    results: Sequence[LookupResult], targets: Sequence[DnsTarget]
) -> list[DomainComparison]:
    return [_compare(*key, row) for key, row in group_by_occurrence(results, targets).items()]


def group_by_occurrence(
    results: Sequence[LookupResult], targets: Sequence[DnsTarget]
) -> dict[tuple[str, int], tuple[LookupResult | None, ...]]:
    """One result per target. A repeated domain has one row for each occurrence."""
    order = {(t.name, t.server): i for i, t in enumerate(targets)}
    grouped: dict[tuple[str, int], list[LookupResult | None]] = {}
    for result in results:
        index = order.get((result.resolver, result.requested_server))
        if index is not None:
            key = result.domain, result.occurrence
            grouped.setdefault(key, [None] * len(targets))[index] = result
    return {key: tuple(row) for key, row in grouped.items()}


def _compare(
    domain: str, occurrence: int, row: tuple[LookupResult | None, ...]
) -> DomainComparison:
    done = [r for r in row if r and r.is_final and r.dns_status is not DnsStatus.CANCELLED]
    # A timeout says nothing about records, so addresses are compared between answers only.
    answers = [r for r in done if r.dns_status.is_answer]
    resolved = [r for r in answers if r.ips]

    def differs(values: Sequence[LookupResult], key: Callable[[LookupResult], Hashable]) -> bool:
        return len({key(r) for r in values}) > 1

    checks = (
        (Difference.DNS, done, lambda r: r.dns_status),
        (Difference.IPS, answers, lambda r: frozenset(r.ips)),
        (Difference.SCOPE, resolved, _scope),
        (Difference.CNAME, answers, lambda r: tuple(r.cname_chain)),
    )
    found = tuple(name for name, values, key in checks if differs(values, key))
    return DomainComparison(domain, row, found, len(answers), occurrence)


def _scope(result: LookupResult) -> frozenset[bool]:
    """Which kinds of address were returned: public, not public, or both."""
    return frozenset(ipaddress.ip_address(ip).is_global for ip in result.ips)
