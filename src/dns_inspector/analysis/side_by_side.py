"""One verdict per domain about the stored answers of several resolvers.

`dns_comparison.py` holds the Resolver Comparison module, which lists kinds of differences.
This module puts every domain in exactly one class and never calls missing data equal.
"""

from __future__ import annotations

import ipaddress
from collections import Counter
from collections.abc import Hashable, Iterable, Sequence
from dataclasses import dataclass
from enum import StrEnum

from dns_inspector.analysis.base_analyzer import AnalysisModule
from dns_inspector.analysis.dns_comparison import group_by_occurrence
from dns_inspector.models.lookup_result import DnsStatus, LookupResult, occurrence_label
from dns_inspector.models.resolver import DnsConfig, DnsTarget, Resolver


class DnsComparison(AnalysisModule):
    """Needs no rules and is calculated when it is shown, so it is not stored."""

    id = "side_by_side"
    name = "DNS Comparison"
    icon = "arrow-left-right"
    description = "See the records of every DNS resolver side by side."
    note = (
        "A difference is not proof of a problem. Split DNS, content delivery networks, "
        "location-based answers and load balancing give different addresses on purpose."
    )
    min_resolvers = 2


class ComparisonStatus(StrEnum):
    IDENTICAL = "Identical"
    DIFFERENT = "Different"
    UNRESOLVED = "Unresolved"
    ERROR = "Error"
    INSUFFICIENT_DATA = "Insufficient Data"


class Record(StrEnum):
    STATUS = "Resolution Status"
    IPV4 = "IPv4 (A)"
    IPV6 = "IPv6 (AAAA)"
    CNAME = "CNAME"


@dataclass(frozen=True, slots=True)
class SideBySide:
    """One occurrence of a domain with the answer of every resolver."""

    domain: str
    occurrence: int
    results: tuple[LookupResult | None, ...]  # one per target, in the order of the session
    status: ComparisonStatus
    differences: tuple[Record, ...]
    reason: str

    @property
    def label(self) -> str:
        return occurrence_label(self.domain, self.occurrence)

    @property
    def original(self) -> str:
        return next(r.original for r in self.results if r)

    def outliers(self, records: Iterable[Record]) -> frozenset[int]:
        """Resolvers that differ from most of the others; all of them when there is no majority."""
        found: set[int] = set()
        for record in records:
            if record in self.differences:
                found |= _outliers([comparable(r, record) for r in self.results])
        return frozenset(found)


@dataclass(frozen=True, slots=True)
class ResolverInfo:
    """Who was asked, and which server nslookup said it used."""

    target: DnsTarget
    kind: str
    reported: tuple[str, ...]

    @property
    def configured(self) -> str:
        return self.target.server or "Set by the operating system"

    @property
    def reported_text(self) -> str:
        return ", ".join(self.reported) or "Not reported"


def compare_side_by_side(
    results: Sequence[LookupResult], targets: Sequence[DnsTarget]
) -> list[SideBySide]:
    grouped = group_by_occurrence(results, targets)
    return [_classify(*key, row, targets) for key, row in grouped.items()]


def comparable(result: LookupResult | None, record: Record) -> Hashable | None:
    """A normalised value, or None when the lookup says nothing certain about the record."""
    if result is None or not result.dns_status.is_answer:
        return None
    if record is Record.STATUS:
        certain = result.ipv6_known or result.dns_status is not DnsStatus.NO_RECORDS
        return result.dns_status if certain else None
    if record is Record.CNAME:
        # nslookup does not always print aliases, so none printed is not "has no CNAME".
        return tuple(_name(n) for n in result.cname_chain[1:]) or None
    if not result.is_complete or (record is Record.IPV6 and not result.ipv6_known):
        return None
    return frozenset(map(_address, result.ipv4 if record is Record.IPV4 else result.ipv6))


def record_values(result: LookupResult | None, record: Record) -> list[str]:
    """What was stored, unchanged and in the original order."""
    if result is None:
        return []
    if record is Record.STATUS:
        return [result.dns_status.label]
    if record is Record.CNAME:
        return result.cname_chain[1:]
    return result.ipv4 if record is Record.IPV4 else result.ipv6


def absent_text(result: LookupResult | None, record: Record) -> str:
    """Why there is no value. An answer without records differs from a missing answer."""
    if result is None:
        return "Not collected"
    if not result.dns_status.is_answer or result.dns_status is DnsStatus.NXDOMAIN:
        return result.dns_status.label
    if record is Record.CNAME:
        return "Not reported"
    if record is Record.IPV6 and not result.ipv6_known:
        return "Not checked"
    return "No record" if result.is_complete else "Not known"


def describe_resolvers(dns: DnsConfig, results: Sequence[LookupResult]) -> list[ResolverInfo]:
    """The resolvers as they were stored with an inspection."""
    kinds = {t: _kind(c.resolver, t) for c in dns.choices for t in c.targets}
    return [
        ResolverInfo(t, kinds.get(t, "DNS server"), tuple(reported_servers(t, results)))
        for t in dns.targets
    ]


def reported_servers(target: DnsTarget, results: Iterable[LookupResult]) -> list[str]:
    seen = dict.fromkeys(
        "  ".join(x for x in (r.server_ip, r.server_name) if x)
        for r in results
        if r.server_ip and r.target == target
    )
    return list(seen)


def _kind(resolver: Resolver, target: DnsTarget) -> str:
    if resolver.is_system:
        return "System resolver"
    if resolver.is_custom:
        return "Custom DNS, public address" if target.is_public else "Custom DNS"
    return "Public DNS"


def _classify(
    domain: str,
    occurrence: int,
    row: tuple[LookupResult | None, ...],
    targets: Sequence[DnsTarget],
) -> SideBySide:
    """What is certain decides first: two different answers stay different, whatever failed."""
    differences = tuple(
        record for record in Record if len(_known(comparable(r, record) for r in row)) > 1
    )
    failures = [
        f"{r.dns_status.label} from {t.label}"
        for r, t in zip(row, targets, strict=True)
        if r and r.is_final and not r.dns_status.is_answer and not _is_missing(r)
    ]
    gaps = _gaps(row, targets)
    if differences:
        status = ComparisonStatus.DIFFERENT
        reason = "; ".join([f"Different: {', '.join(differences)}", *failures, *gaps])
    elif failures:
        status, reason = ComparisonStatus.ERROR, "; ".join([*failures, *gaps])
    elif gaps:
        status, reason = ComparisonStatus.INSUFFICIENT_DATA, "; ".join(gaps)
    else:
        answer = next(r.dns_status for r in row if r)
        if answer is DnsStatus.RESOLVED:
            status = ComparisonStatus.IDENTICAL
            reason = "All resolvers gave the same records"
        else:
            status = ComparisonStatus.UNRESOLVED
            reason = f"All resolvers answered {answer.label}"
    return SideBySide(domain, occurrence, row, status, differences, reason)


def _gaps(row: Sequence[LookupResult | None], targets: Sequence[DnsTarget]) -> list[str]:
    """What is missing for a complete comparison."""
    gaps = []
    for result, target in zip(row, targets, strict=True):
        if result is None:
            gaps.append(f"No result from {target.label}")
        elif _is_missing(result):
            gaps.append(f"{result.dns_status.label}: {target.label}")
        elif result.dns_status.is_answer and not result.is_complete:
            gaps.append(f"Addresses from {target.label} may be incomplete")
        elif result.dns_status.is_answer and not result.ipv6_known:
            gaps.append(f"IPv6 is not known from {target.label}")
    answers = [r for r in row if r and r.dns_status.is_answer]
    reporting = sum(bool(comparable(r, Record.CNAME)) for r in answers)
    if 0 < reporting < len(answers):
        gaps.append("Only some resolvers reported a CNAME")
    return gaps


def _is_missing(result: LookupResult) -> bool:
    return not result.is_final or result.dns_status is DnsStatus.CANCELLED


def _known(values: Iterable[Hashable | None]) -> set[Hashable]:
    return {v for v in values if v is not None}


def _outliers(values: Sequence[Hashable | None]) -> set[int]:
    counts = Counter(v for v in values if v is not None).most_common()
    majority = counts[0][0] if counts[0][1] > counts[1][1] else None
    return {i for i, v in enumerate(values) if v is not None and v != majority}


def _name(name: str) -> str:
    return name.rstrip(".").casefold()


def _address(text: str) -> str:
    try:
        return str(ipaddress.ip_address(text.split("%")[0]))
    except ValueError:
        return text.casefold()
