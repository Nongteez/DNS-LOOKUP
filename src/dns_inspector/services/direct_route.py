"""Whether DNS leads to the expected provider, judged with the rules of Cloud WAF Analysis.

The rules, names and logos are those of `analysis.providers` and of the user's reference
profiles. This module only decides what their matches mean for the route of an application.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from functools import cache

from dns_inspector.analysis.cloud_waf import CloudWafAnalyzer
from dns_inspector.analysis.providers import (
    ProviderMatch,
    analyze_references,
    find_providers,
    is_hosting,
    selected_providers,
)
from dns_inspector.core.errors import ValidationError
from dns_inspector.core.http_probe import same_address
from dns_inspector.models.analysis_profile import PRESET_PREFIX
from dns_inspector.models.analysis_result import (
    AnalysisSession,
    EvidenceKind,
    Reference,
    RuleMatch,
)
from dns_inspector.models.direct_access import RouteProvider, RouteStatus, Target
from dns_inspector.models.lookup_result import DnsStatus, LookupResult

OWN_RULE = "Expected CNAME of the application"  # stands where a reference profile would
_MODULE = CloudWafAnalyzer()
# How people write the names of the built-in references in an inventory.
_WORDS = {
    "radware": ("radware",),
    "cloudflare": ("cloudflare",),
    "aws": ("aws", "amazon", "cloudfront"),
    "azure": ("azure", "microsoft", "front door"),
}


@dataclass(frozen=True, slots=True)
class RouteFinding:
    status: RouteStatus
    reason: str
    expected: RouteProvider
    detected: tuple[RouteProvider, ...] = ()


class RouteJudge:
    """For one set of rules. It keeps no state, so several workers can share it."""

    def __init__(self, references: Sequence[Reference]) -> None:
        self._references = tuple(references)
        self._session = _session(self._references) if self._references else None
        found = selected_providers(_MODULE, self._session) if self._session else []
        self.providers = _merged(found)

    def expected(self, text: str) -> RouteProvider:
        """The provider that a name in the inventory means. Without rules when none is known."""
        wanted = text.strip().casefold()
        for provider in self.providers:
            if wanted == provider.name.casefold():
                return provider
        for provider in self.providers:
            words = _WORDS.get(provider.provider_id) or (provider.name.casefold(),)
            if any(word in wanted for word in words):
                return provider
        return RouteProvider(text.strip())

    def judge(self, target: Target, result: LookupResult) -> RouteFinding:
        expected = self.expected(target.provider)
        if result.dns_status is DnsStatus.CANCELLED:
            return RouteFinding(RouteStatus.NOT_TESTED, "The test was cancelled", expected)
        if result.dns_status is not DnsStatus.RESOLVED:
            reason = f"DNS answered: {result.dns_status.label}. The domain leads to no address"
            if not result.dns_status.is_answer:
                reason = result.message or result.dns_status.label
            return RouteFinding(RouteStatus.DNS_FAILED, reason, expected)
        found = self.detect(result)
        own = next((p for p in found if p.key == expected.key), None)
        others = [p for p in found if p is not own]
        wanted = _own_rule(target, result)
        if wanted:
            named = {m.value for p in others if not p.hosting for m in p.evidence}
            clash = own is None and any(m.value in named for m in wanted)
            before = own or replace(expected, references=(), evidence=())
            own = replace(
                before,
                references=(OWN_RULE, *before.references),
                evidence=(*wanted, *before.evidence),
                hosting=False,
            )
            detected = (own, *others)
            if clash:
                reason = f"{_match(wanted[0])}, the expected CNAME, but this name belongs to "
                reason += f"{_names(others)}. Check the inventory"
                return RouteFinding(RouteStatus.UNVERIFIED, reason, expected, tuple(others))
        else:
            detected = tuple([own] * bool(own) + others)
        status, reason = _decide(target, result, expected, own, others, bool(wanted))
        return RouteFinding(status, reason, expected, detected)

    def detect(self, result: LookupResult) -> list[RouteProvider]:
        """Every provider that the answer names, in the order of the CNAME chain."""
        if self._session is None:
            return []
        analysis = analyze_references(_MODULE, [result], self._references)[0]
        place = {name: number for number, name in enumerate([*result.cname_chain, *result.ips])}
        return sorted(
            _merged(find_providers(_MODULE, self._session, analysis)),
            key=lambda p: min(place.get(m.value, len(place)) for m in p.evidence),
        )


def edge_finder(mapping: Sequence[Reference]) -> Callable[[Target, str], str]:
    """Names the Cloud WAF that an address belongs to, with the stored rules of an inspection.

    Only documented ranges of the built-in providers and the rules of the expected provider
    count. Another rule of the user can hold addresses of real origins.
    """
    expected = RouteJudge(mapping).expected
    ranges = [r for r in mapping if r.values.get("addresses")]  # names say nothing here
    documented = RouteJudge([r for r in ranges if r.id.startswith(PRESET_PREFIX)])
    own = RouteJudge([r for r in ranges if not r.id.startswith(PRESET_PREFIX)])

    @cache
    def find(provider: str, address: str) -> str:
        answer = LookupResult(0, "", "", DnsStatus.RESOLVED, ips=[address])
        key = expected(provider).key
        found = [*documented.detect(answer), *(p for p in own.detect(answer) if p.key == key)]
        return next((p.name for p in found if not p.hosting), "")

    return lambda target, address: find(target.provider, address) if address else ""


def _session(references: tuple[Reference, ...]) -> AnalysisSession:
    """The functions of Cloud WAF Analysis take the references as an analysis has them."""
    first, *more = references
    return AnalysisSession("", "", _MODULE.id, first.id, first.name, first.values, "", {},
                           tuple(more))  # fmt: skip


def _merged(found: Sequence[ProviderMatch]) -> list[RouteProvider]:
    """The same provider in the reference profiles of several customers is one here."""
    merged: dict[str, RouteProvider] = {}
    for match in found:
        provider = RouteProvider(
            match.name, match.provider_id, match.logo, match.references, tuple(match.services),
            tuple(replace(m, reference="") for m in match.evidence), is_hosting(match),
        )  # fmt: skip
        if before := merged.get(provider.key):
            provider = replace(
                before,
                logo=before.logo or provider.logo,
                references=(*before.references, *provider.references),
                services=tuple(dict.fromkeys((*before.services, *provider.services))),
                evidence=tuple(dict.fromkeys((*before.evidence, *provider.evidence))),
                hosting=before.hosting and provider.hosting,
            )
        merged[provider.key] = provider
    return list(merged.values())


def _own_rule(target: Target, result: LookupResult) -> tuple[RuleMatch, ...]:
    if not target.cname:
        return ()
    try:
        analysis = _MODULE.analyze([result], {"cnames": target.cname})[0]
    except ValidationError:
        return ()
    return tuple(m for m in analysis.matches if m.rule is not None)


def _decide(
    target: Target,
    result: LookupResult,
    expected: RouteProvider,
    own: RouteProvider | None,
    others: Sequence[RouteProvider],
    is_wanted: bool,
) -> tuple[RouteStatus, str]:
    also = f". The answer also matches {_names(others)}" if others else ""
    if own and not own.hosting:
        reason = f"{_match(own.evidence[0])} of {expected.name}"
        if is_wanted:
            return RouteStatus.ROUTED, f"{_match(own.evidence[0])}, the expected CNAME{also}"
        if target.cname:
            return RouteStatus.UNVERIFIED, (
                f"{reason}, but the expected CNAME {target.cname} was not found"
            )
        addresses = {m.value for m in own.evidence if m.kind is EvidenceKind.IP}
        if len(addresses) == len(own.evidence) and len(addresses) < len(result.ips):
            return RouteStatus.UNVERIFIED, (
                f"Only {len(addresses)} of {len(result.ips)} addresses belong to {expected.name}"
            )
        return RouteStatus.ROUTED, reason + also
    services = [p for p in others if not p.hosting]
    if services:
        reason = f"{_match(services[0].evidence[0])} of {_names(services)}"
        if expected.references or target.cname:
            return RouteStatus.OTHER, f"{reason}, not of {expected.name}"
        return RouteStatus.UNVERIFIED, f"{reason}. {_no_rules(expected)}"
    if places := _configured(target, result):
        return RouteStatus.NOT_ROUTED, (
            f"DNS leads directly to the configured origin {', '.join(places)}"
        )
    if own:  # only general hosting of the expected provider
        return RouteStatus.UNVERIFIED, (
            f"{_match(own.evidence[0])}. This is {_service(own)} of {own.name}, which is general "
            "hosting and no evidence of a Cloud WAF or CDN"
        )
    if others:
        reason = f"{_match(others[0].evidence[0])}. This is {_service(others[0])} of "
        reason += f"{others[0].name}, general hosting and no evidence of its Cloud WAF"
        if expected.references or target.cname:
            return RouteStatus.OTHER, f"{reason}. Nothing matches {expected.name}"
        return RouteStatus.UNVERIFIED, f"{reason}. {_no_rules(expected)}"
    if not (expected.references or target.cname):
        return RouteStatus.UNVERIFIED, _no_rules(expected)
    if not result.cname_chain[1:]:
        return RouteStatus.UNVERIFIED, (
            f"The answer has no CNAME record and no known address of {expected.name}. A provider "
            "can be used without a visible CNAME, so this proves nothing"
        )
    return RouteStatus.UNVERIFIED, (
        f"No name or address in the answer matches a rule of {expected.name} or of another "
        "known provider"
    )


def _configured(target: Target, result: LookupResult) -> list[str]:
    """Addresses and names of the answer that are origins in the inventory."""
    origins = [o.address for o in target.origins if not o.is_name]
    names = {o.address.casefold() for o in target.origins if o.is_name}
    found = [ip for ip in result.ips if any(same_address(ip, o) for o in origins)]
    return found + [n for n in result.cname_chain[1:] if n.casefold() in names]


def _match(match: RuleMatch) -> str:
    kind = "The CNAME" if match.kind is EvidenceKind.CNAME else "The address"
    return f"{kind} {match.value} matches the rule {match.rule}"


def _names(providers: Sequence[RouteProvider]) -> str:
    return " and ".join(p.name for p in providers)


def _service(provider: RouteProvider) -> str:
    return " and ".join(provider.services) or "hosting"


def _no_rules(expected: RouteProvider) -> str:
    return (
        f"There is no mapping rule for {expected.name or 'the expected provider'}. Add a "
        "reference profile in Cloud WAF Analysis, or enter the expected CNAME"
    )
