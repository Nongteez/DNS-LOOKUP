"""What evidence supports, and how assessments of origins combine for an application.

The rules are cautious on purpose. A response is not yet the application, and no response is
not yet a firewall rule. Nothing here is stored: it is calculated from the evidence.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field

from dns_inspector.core.http_probe import same_address
from dns_inspector.models.direct_access import (
    APP_LEVEL,
    AppEvidence,
    Assessment,
    AssessmentRecord,
    Combined,
    Exchange,
    Origin,
    Remediation,
    RouteProvider,
    RouteStatus,
    Target,
    TechnicalResult,
)

A, R = Assessment, TechnicalResult
_NOT_DONE = Exchange()
_MISSING = Exchange(result=R.MISSING_ORIGIN)


def identity_evidence(normal: Exchange | None, direct: Exchange) -> str:
    """Why both answers come from the same application, or nothing."""
    if normal is None or not normal.has_response or not direct.has_response:
        return ""
    if not (200 <= normal.status < 300 and 200 <= direct.status < 300):
        return ""  # error and redirect pages look alike everywhere
    if normal.body_digest and normal.body_digest == direct.body_digest:
        return "The origin returned the same content as the public address"
    if normal.title and normal.title.casefold() == direct.title.casefold():
        return f"The origin returned the same page title as the public address: “{direct.title}”"
    return ""


def is_public_edge(app: AppEvidence, direct: Exchange) -> bool:
    """The domain is routed to the Cloud WAF, and this endpoint is where it leads."""
    if not (app.dns and app.dns.route is RouteStatus.ROUTED and direct.connected_ip):
        return False
    public = [*app.dns.addresses, app.normal.connected_ip if app.normal else ""]
    return any(a and same_address(direct.connected_ip, a) for a in public)


def assess_origin(app: AppEvidence, direct: Exchange, edge: str = "") -> tuple[Assessment, str]:
    """The automatic assessment of one origin, with its reason.

    `edge` names the Cloud WAF whose mapping rules hold the connected address."""
    if direct.has_response and is_public_edge(app, direct):
        return A.REVIEW, (
            "This address is also the public address of the domain, so it is probably the Cloud "
            "WAF and not the origin. Correct the inventory"
        )
    if direct.has_response and edge:
        return A.REVIEW, (
            f"The connected address {direct.connected_ip} belongs to {edge} according to its "
            "mapping rules, so it is probably the Cloud WAF and not the origin. Check the inventory"
        )
    match direct.result:
        case R.HTTP_RESPONSE:
            overridden = bool(app.dns and app.dns.hosts_override)
            reason = identity_evidence(app.normal, direct)
            if reason and overridden:
                return A.REVIEW, (
                    "The answers are alike, but the Hosts file of the testing computer redirects "
                    "the domain, so the public address was not tested"
                )
            if reason:
                return A.CONFIRMED, reason
            return A.OBSERVED, (
                f"The endpoint answered with HTTP {direct.status}. It is not established that "
                "this is the application"
            )
        case R.UNEXPECTED_ENDPOINT:
            return A.REVIEW, "Another endpoint than the configured origin answered"
        case R.TLS_FAILED:
            return A.REVIEW, (
                "The endpoint accepted a connection, but its certificate or TLS handshake was "
                "not accepted. This does not show that access is blocked"
            )
        case R.TIMEOUT if direct.connected:
            return A.INCONCLUSIVE, "The endpoint accepted a connection but did not answer in time"
        case R.TIMEOUT:
            return A.UNREACHABLE, (
                "No connection from the testing network. The cause, such as a firewall, routing "
                "or a stopped server, is not established"
            )
        case R.REFUSED:
            return A.UNREACHABLE, (
                "The connection was refused from the testing network. This does not show an "
                "allowlist"
            )
        case R.NETWORK_ERROR | R.DNS_FAILED:
            return A.INCONCLUSIVE, direct.error or direct.result.label
        case R.MISSING_ORIGIN:
            return A.NOT_TESTED, "No origin is configured"
        case R.CANCELLED:
            return A.NOT_TESTED, "The test was cancelled"
    return A.NOT_TESTED, "This origin was not tested"


# Somebody has to look at the DNS record or at the mapping rules.
OPEN_ROUTES = (
    RouteStatus.OTHER, RouteStatus.NOT_ROUTED, RouteStatus.UNVERIFIED, RouteStatus.DNS_FAILED,
)  # fmt: skip
_ORDER = (A.CONFIRMED, A.OBSERVED, A.REVIEW, A.INCONCLUSIVE, A.UNREACHABLE)


def combine(origins: Iterable[Assessment]) -> Assessment:
    """The strongest finding wins, so an open origin is never hidden by closed ones."""
    found = set(origins)
    for assessment in _ORDER[:-1]:
        if assessment in found:
            return assessment
    if A.UNREACHABLE in found:
        return A.INCONCLUSIVE if A.NOT_TESTED in found else A.UNREACHABLE
    return A.NOT_TESTED


_OF_ROUTE = {
    RouteStatus.NOT_ROUTED: Combined.NOT_ROUTED,
    RouteStatus.OTHER: Combined.OTHER,
    RouteStatus.UNVERIFIED: Combined.UNVERIFIED,
}
_OF_ROUTED = {
    A.CONFIRMED: Combined.EXPOSED,
    A.OBSERVED: Combined.POTENTIAL,
    A.REVIEW: Combined.REVIEW,
    A.UNREACHABLE: Combined.UNREACHABLE,
    A.NOT_TESTED: Combined.UNTESTED,
}


def combined(route: RouteStatus, assessment: Assessment) -> Combined:
    """Only a verified route can be "routed". Without a DNS result nothing can be concluded."""
    if route is RouteStatus.ROUTED:
        return _OF_ROUTED.get(assessment, Combined.INCONCLUSIVE)
    return _OF_ROUTE.get(route, Combined.INCONCLUSIVE)


@dataclass(frozen=True, slots=True)
class OriginRow:
    app: int
    index: int
    origin: Origin | None  # None: the application has no origin
    exchange: Exchange
    automatic: Assessment
    reason: str
    manual: AssessmentRecord | None = None
    route: RouteStatus = RouteStatus.NOT_TESTED  # of the application

    @property
    def final(self) -> Assessment:
        return (self.manual.assessment if self.manual else None) or self.automatic

    @property
    def label(self) -> str:
        return self.origin.label if self.origin else "—"

    @property
    def combined(self) -> Combined:
        return combined(self.route, self.final)


@dataclass(frozen=True, slots=True)
class AppRow:
    target: Target
    evidence: AppEvidence
    origins: tuple[OriginRow, ...]
    manual: AssessmentRecord | None = None
    # For a filtered report: the origins it lists. The assessment still looks at all of them,
    # so leaving one out never hides what was found.
    scope: frozenset[int] | None = None

    @property
    def listed(self) -> tuple[OriginRow, ...]:
        if self.scope is None:
            return self.origins
        return tuple(o for o in self.origins if o.index in self.scope)

    @property
    def automatic(self) -> Assessment:
        return combine(o.automatic for o in self.origins)

    @property
    def from_origins(self) -> Assessment:
        """With the manual assessments of the origins."""
        return combine(o.final for o in self.origins)

    @property
    def final(self) -> Assessment:
        chosen = self.manual.assessment if self.manual else None
        if chosen is None or self.from_origins is A.CONFIRMED:
            return self.from_origins
        return chosen

    @property
    def combined(self) -> Combined:
        return combined(self.route, self.final)

    @property
    def combined_reason(self) -> str:
        """In words: what DNS says, and what the origins say."""
        parts = [(self.evidence.dns.route_reason if self.evidence.dns else "") or self.route.label]
        if places := ", ".join(o.label for o in self.confirmed):
            count = f"{len(self.confirmed)} of {len(self.origins)}"
            noun = "origin" if len(self.origins) == 1 else "origins"
            parts.append(f"Direct access is confirmed for {count} {noun}: {places}")
        elif self.final is A.CONFIRMED:
            parts.append("An engineer confirmed direct access")
        elif len(self.origins) == 1:
            parts.append(self.origins[0].reason)
        else:
            parts.append(f"Direct access: {self.final.label}")
        return ". ".join(parts)

    @property
    def confirmed(self) -> tuple[OriginRow, ...]:
        """Origins with confirmed direct access, also those that a filtered report leaves out."""
        return tuple(o for o in self.origins if o.final is A.CONFIRMED)

    @property
    def is_reviewed(self) -> bool:
        return self.manual is not None or any(o.manual for o in self.origins)

    @property
    def records(self) -> list[AssessmentRecord]:
        """The application first, then its origins."""
        found = [self.manual, *(o.manual for o in self.origins)]
        return [r for r in found if r]

    def _text(self, name: str) -> str:
        return "\n".join(dict.fromkeys(t for r in self.records if (t := getattr(r, name))))

    @property
    def remarks(self) -> str:
        return self._text("remarks")

    @property
    def recommendation(self) -> str:
        return self._text("recommendation")

    @property
    def remediation(self) -> Remediation:
        """Only what a person recorded. A later timeout never changes it."""
        order = (Remediation.OPEN, Remediation.PENDING, Remediation.UNDER_REVIEW,
                 Remediation.ACCEPTED, Remediation.REMEDIATED)  # fmt: skip
        if self.manual and self.manual.remediation:
            return self.manual.remediation
        found = {r.remediation for r in self.records}
        return next((state for state in order if state in found), Remediation.NONE)

    @property
    def route(self) -> RouteStatus:
        return self.evidence.dns.route if self.evidence.dns else RouteStatus.NOT_TESTED

    @property
    def detected(self) -> list[RouteProvider]:
        return self.evidence.dns.detected if self.evidence.dns else []

    @property
    def expected(self) -> RouteProvider | None:
        """As it was resolved, or only its name while nothing was tested."""
        dns = self.evidence.dns
        if dns and dns.expected:
            return dns.expected
        return RouteProvider(self.target.provider) if self.target.provider else None

    @property
    def needs_action(self) -> bool:
        if self.remediation in (Remediation.REMEDIATED, Remediation.ACCEPTED):
            return False
        return (
            self.final in (A.CONFIRMED, A.OBSERVED, A.REVIEW, A.INCONCLUSIVE)
            or self.route in OPEN_ROUTES
            or self.remediation is not Remediation.NONE
        )

    @property
    def direct_summary(self) -> str:
        """Such as `1 of 3 origins answered`."""
        tested = [o for o in self.listed if o.origin]
        if not tested:
            return "No origin configured"
        answered = sum(o.exchange.has_response for o in tested)
        noun = "origin" if len(tested) == 1 else "origins"
        text = f"{answered} of {len(tested)} {noun} answered"
        missing = sum(not o.exchange.result.is_observation for o in tested)
        return f"{text}, {missing} not tested" if missing else text


def build_rows(
    targets: Sequence[Target],
    evidence: Mapping[int, AppEvidence],
    records: Iterable[AssessmentRecord] = (),
    edge_of: Callable[[Target, str], str] = lambda _target, _address: "",
) -> list[AppRow]:
    """`edge_of` names the Cloud WAF that an address belongs to, by the rules of the inspection."""
    latest = {(r.app, r.origin): r for r in records}  # the last one applies
    rows = []
    for target in targets:
        app = evidence.get(target.index) or AppEvidence()
        listed: list[tuple[int, Origin | None, Exchange]] = [
            (i, origin, app.direct.get(i, _NOT_DONE)) for i, origin in enumerate(target.origins)
        ] or [(0, None, _MISSING)]
        origins = tuple(
            OriginRow(
                target.index,
                index,
                origin,
                exchange,
                *assess_origin(
                    app,
                    exchange,
                    edge_of(target, exchange.connected_ip) if exchange.has_response else "",
                ),
                latest.get((target.index, index)) if origin else None,
                app.dns.route if app.dns else RouteStatus.NOT_TESTED,
            )
            for index, origin, exchange in listed
        )
        rows.append(AppRow(target, app, origins, latest.get((target.index, APP_LEVEL))))
    return rows


@dataclass(frozen=True, slots=True)
class Totals:
    """Applications and origins are counted apart, and never added up."""

    applications: int = 0
    routes: Mapping[RouteStatus, int] = field(default_factory=dict)
    app_finals: Mapping[Assessment, int] = field(default_factory=dict)
    combined: Mapping[Combined, int] = field(default_factory=dict)  # applications
    needs_action: int = 0
    origins: int = 0
    responding: int = 0
    origin_finals: Mapping[Assessment, int] = field(default_factory=dict)
    missing_origins: int = 0  # applications without one


def count(rows: Sequence[AppRow]) -> Totals:
    origins = [o for row in rows for o in row.listed if o.origin]
    return Totals(
        applications=len(rows),
        routes={s: sum(r.route is s for r in rows) for s in RouteStatus},
        app_finals={a: sum(r.final is a for r in rows) for a in A},
        combined={c: sum(r.combined is c for r in rows) for c in Combined},
        needs_action=sum(r.needs_action for r in rows),
        origins=len(origins),
        responding=sum(o.exchange.has_response for o in origins),
        origin_finals={a: sum(o.final is a for o in origins) for a in A},
        missing_origins=sum(not r.target.origins for r in rows),
    )


def normal_notes(target: Target, evidence: AppEvidence) -> list[str]:
    """Conditions under which normal access does not show the route through the Cloud WAF."""
    dns, normal = evidence.dns, evidence.normal
    if normal is None or not normal.connected_ip:
        return []
    notes = []
    address = normal.connected_ip
    if dns and dns.hosts_override:
        notes.append("The Hosts file of this computer decides where the domain leads")
    elif dns and dns.addresses and not any(same_address(address, a) for a in dns.addresses):
        notes.append("Connected to an address that the DNS verification did not return")
    if any(same_address(address, o.address) for o in target.origins if not o.is_name):
        notes.append("The public domain leads directly to a configured origin")
    if dns is None or dns.route is not RouteStatus.ROUTED:
        notes.append("The route through the expected Cloud WAF is not verified")
    return notes
