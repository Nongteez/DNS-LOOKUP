"""What the results of an analysis can be filtered by.

Every category is read from the stored rows, so a filter never offers something that the
inspection does not contain. Nothing here looks anything up or judges a result again.
"""

from __future__ import annotations

import ipaddress
from collections.abc import Callable, Collection, Hashable, Mapping, Sequence
from dataclasses import dataclass

from dns_inspector.analysis.base_analyzer import RuleAnalyzer
from dns_inspector.analysis.providers import NOT_USED, PRESETS, ProviderMatch, selected_providers
from dns_inspector.models.analysis_result import (
    AnalysisRow,
    AnalysisSession,
    EvidenceKind,
    RuleMatch,
)
from dns_inspector.models.direct_access import RouteProvider
from dns_inspector.models.lookup_result import DnsStatus

STATUS, PROVIDER, DNS_STATUS = "status", "provider", "dns"
MATCH_TYPE, RECORDS, RESOLVER, REFERENCE = "match", "records", "resolver", "reference"
NO_PROVIDER, NO_MATCH = "none", "not_used"  # keys beside those of the providers

type Choice = Mapping[str, Collection[Hashable]]  # selected option keys by category


@dataclass(frozen=True, slots=True)
class FilterOption:
    key: Hashable
    label: str
    provider: ProviderMatch | RouteProvider | None = None  # its logo is shown beside the label
    icon: tuple[str, str] | None = None  # name and colour
    count: int | None = None  # shown after the label; an option without a result is disabled


@dataclass(frozen=True, slots=True)
class FilterCategory:
    key: str
    title: str
    options: tuple[FilterOption, ...]
    everything: str = ""  # an option that is selected while no other one is


class ResultFilter:
    """Selected values of one category are alternatives; the categories apply together."""

    def __init__(
        self,
        module: RuleAnalyzer,
        analysis: AnalysisSession | None = None,
        rows: Sequence[AnalysisRow] = (),
        providers_of: Callable[[AnalysisRow], Sequence[ProviderMatch]] = lambda _: (),
        not_used: Callable[[AnalysisRow], bool] = lambda _: False,
    ) -> None:
        self._keys: dict[int, dict[str, frozenset[Hashable]]] = {}
        providers: dict[Hashable, ProviderMatch] = {}
        resolvers: dict[Hashable, str] = {}
        for row in rows:
            named = {p.key: p for p in providers_of(row)}
            for key, provider in named.items():
                providers.setdefault(key, provider)
            resolvers.setdefault(row.lookup.target, row.lookup.target.label)
            hits = [m for m in row.analysis.matches if m.rule is not None]
            nobody = NO_MATCH if not_used(row) else NO_PROVIDER
            self._keys[row.lookup.position] = {
                STATUS: frozenset({row.analysis.status}),
                PROVIDER: frozenset(named or {nobody}),
                DNS_STATUS: frozenset({row.lookup.dns_status}),
                MATCH_TYPE: frozenset(kind for m in hits for kind in _match_types(m)),
                RECORDS: frozenset(_records(row)),
                RESOLVER: frozenset({row.lookup.target}),
                REFERENCE: frozenset(m.reference for m in hits),
            }
        references = analysis.all_references if analysis else ()
        several = {r.id if index else "": r.name for index, r in enumerate(references)}
        named_once = analysis and len(selected_providers(module, analysis)) == len(references)
        if module.by_provider and named_once:
            several = {}  # the providers say the same
        found = {p: v.name for p, v in sorted(providers.items(), key=lambda i: _rank(i[1]))}
        self.categories = [
            FilterCategory(
                STATUS, "Analysis Status", tuple(FilterOption(s, s.label) for s in module.statuses)
            )
        ]
        if module.provider_ids:
            options = [FilterOption(key, name, providers[key]) for key, name in found.items()]
            if module.by_provider:
                options.append(FilterOption(NO_MATCH, NOT_USED))
            options.append(FilterOption(NO_PROVIDER, "No Provider"))
            self.categories.append(FilterCategory(PROVIDER, "Provider", tuple(options)))
        for key, title, labels in (
            (DNS_STATUS, "DNS Status", {s: s.label for s in DnsStatus}),
            (MATCH_TYPE, "Match Type", {t: t for t in MATCH_TYPES}),
            (RECORDS, "DNS Records", {t: t for t in RECORD_TYPES}),
            (RESOLVER, "DNS Resolver", resolvers),
            (REFERENCE, "Reference Profile", several if len(several) > 1 else {}),
        ):
            if options := self._useful(key, labels):
                self.categories.append(FilterCategory(key, title, options))

    def _useful(self, category: str, labels: Mapping[Hashable, str]) -> tuple[FilterOption, ...]:
        """Only what occurs, and nothing if choosing it could never hide a row."""
        rows = [keys[category] for keys in self._keys.values()]
        present = set().union(*rows)
        if not any(present - keys for keys in rows):
            return ()
        return tuple(FilterOption(k, name) for k, name in labels.items() if k in present)

    def accepts(self, row: AnalysisRow, chosen: Choice) -> bool:
        if not chosen:
            return True
        keys = self._keys[row.lookup.position]
        return all(not keys[category].isdisjoint(wanted) for category, wanted in chosen.items())


MATCH_TYPES = ("CNAME", "CNAME Chain", "IPv4", "IPv6", "CIDR")
RECORD_TYPES = (
    "Has CNAME",
    "Has IPv4",
    "Has IPv6",
    "Multiple IP Addresses",
    "No resolved IP addresses",
)


def _match_types(match: RuleMatch) -> list[str]:
    """An address that lies in a range is a match of its family and of a range."""
    rule = match.rule or ""
    if match.kind is EvidenceKind.CNAME:
        return ["CNAME Chain" if ">" in rule else "CNAME"]
    family = f"IPv{ipaddress.ip_address(match.value).version}"
    return [family, "CIDR"] if "/" in rule else [family]


def _records(row: AnalysisRow) -> list[str]:
    lookup = row.lookup
    checks = (
        len(lookup.cname_chain) > 1,
        bool(lookup.ipv4),
        bool(lookup.ipv6),
        len(lookup.ips) > 1,
        not lookup.ips,
    )
    return [name for name, applies in zip(RECORD_TYPES, checks, strict=True) if applies]


def _rank(provider: ProviderMatch) -> tuple[int, str]:
    order = [preset.id for preset in PRESETS]
    known = provider.provider_id in order
    return order.index(provider.provider_id) if known else len(order), provider.name.casefold()
