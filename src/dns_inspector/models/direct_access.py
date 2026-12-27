"""Direct Access: profiles, the application inventory, evidence and assessments.

Evidence (`DnsEvidence`, `Exchange`) says what was observed. An `Assessment` says what that is
taken to mean. The two are never stored in the same field.
"""

from __future__ import annotations

import ipaddress
import uuid
from collections.abc import Mapping
from dataclasses import asdict, dataclass, field, fields
from enum import StrEnum
from typing import Any

from dns_inspector.models.analysis_result import EvidenceKind, Reference, RuleMatch
from dns_inspector.models.inspection import SessionStatus
from dns_inspector.models.resolver import DnsConfig, DnsTarget

APP_LEVEL = -1  # `origin` of an assessment that is about the whole application


class TechnicalResult(StrEnum):
    HTTP_RESPONSE = "http_response"
    TIMEOUT = "timeout"
    REFUSED = "refused"
    TLS_FAILED = "tls_failed"
    DNS_FAILED = "dns_failed"
    NETWORK_ERROR = "network_error"
    UNEXPECTED_ENDPOINT = "unexpected_endpoint"
    CANCELLED = "cancelled"
    NOT_TESTED = "not_tested"
    MISSING_ORIGIN = "missing_origin"

    @property
    def label(self) -> str:
        return _RESULTS[self]

    @property
    def is_observation(self) -> bool:
        """False when no request was completed or attempted."""
        return self not in (
            TechnicalResult.CANCELLED,
            TechnicalResult.NOT_TESTED,
            TechnicalResult.MISSING_ORIGIN,
        )


_RESULTS = {
    TechnicalResult.HTTP_RESPONSE: "HTTP Response Received",
    TechnicalResult.TIMEOUT: "Connection Timeout",
    TechnicalResult.REFUSED: "Connection Refused",
    TechnicalResult.TLS_FAILED: "TLS Verification Failed",
    TechnicalResult.DNS_FAILED: "DNS Failed",
    TechnicalResult.NETWORK_ERROR: "Network Error",
    TechnicalResult.UNEXPECTED_ENDPOINT: "Unexpected Endpoint",
    TechnicalResult.CANCELLED: "Cancelled",
    TechnicalResult.NOT_TESTED: "Not Tested",
    TechnicalResult.MISSING_ORIGIN: "Missing Origin Information",
}


class Assessment(StrEnum):
    CONFIRMED = "confirmed"
    UNREACHABLE = "unreachable"
    OBSERVED = "observed"
    REVIEW = "review"
    INCONCLUSIVE = "inconclusive"
    NOT_TESTED = "not_tested"

    @property
    def label(self) -> str:
        return _ASSESSMENTS[self]


_ASSESSMENTS = {
    Assessment.CONFIRMED: "Direct Access Confirmed",
    Assessment.UNREACHABLE: "Direct Access Unreachable",
    Assessment.OBSERVED: "HTTP Response Observed",
    Assessment.REVIEW: "Review Required",
    Assessment.INCONCLUSIVE: "Inconclusive",
    Assessment.NOT_TESTED: "Not Tested",
}


class Combined(StrEnum):
    """The route and the direct access of one application in a single value. It is calculated
    from both and never stored."""

    EXPOSED = "routed_exposed"
    POTENTIAL = "routed_potential_exposure"
    UNREACHABLE = "routed_origin_unreachable"
    REVIEW = "routed_review_required"
    UNTESTED = "routed_not_tested"
    NOT_ROUTED = "not_routed"
    OTHER = "other_provider"
    UNVERIFIED = "route_unverified"
    INCONCLUSIVE = "inconclusive"

    @property
    def label(self) -> str:
        return _COMBINED[self]


_COMBINED = {
    Combined.EXPOSED: "Routed — Direct Access Exposed",
    Combined.POTENTIAL: "Routed — Potential Exposure",
    Combined.UNREACHABLE: "Routed — Origin Unreachable",
    Combined.REVIEW: "Routed — Review Required",
    Combined.UNTESTED: "Routed — Direct Access Not Tested",
    Combined.NOT_ROUTED: "Not Routed",
    Combined.OTHER: "Other Provider",
    Combined.UNVERIFIED: "Route Unverified",
    Combined.INCONCLUSIVE: "Inconclusive",
}


class Remediation(StrEnum):
    NONE = ""
    OPEN = "open"
    PENDING = "pending_customer"
    UNDER_REVIEW = "under_review"
    REMEDIATED = "remediated"
    ACCEPTED = "accepted_exception"

    @property
    def label(self) -> str:
        return self.value.replace("_", " ").title() if self else "—"


class RouteStatus(StrEnum):
    """What DNS says about the route. It never proves which way a request took."""

    ROUTED = "routed"  # DNS matches the expected provider
    OTHER = "other_provider"  # DNS matches another known provider
    NOT_ROUTED = "not_routed"  # evidence against it, such as the address of an origin
    UNVERIFIED = "unverified"  # the answer does not decide it
    DNS_FAILED = "dns_failed"  # no address
    NOT_TESTED = "not_tested"

    @property
    def label(self) -> str:
        return _ROUTES[self]


_ROUTES = {
    RouteStatus.ROUTED: "Routed",
    RouteStatus.OTHER: "Other Provider",
    RouteStatus.NOT_ROUTED: "Not Routed",
    RouteStatus.UNVERIFIED: "Unverified",
    RouteStatus.DNS_FAILED: "DNS Failed",
    RouteStatus.NOT_TESTED: "Not Tested",
}
# Results of the first version, with the wording they had. A name that did not match was called
# "not matched" there, which is no proof of another route.
_EARLIER_ROUTES = {
    "matched": (RouteStatus.ROUTED, "Route Matched"),
    "not_matched": (RouteStatus.UNVERIFIED, "Route Not Matched"),
    "not_evaluated": (RouteStatus.UNVERIFIED, "Not Evaluated"),
    "failed": (RouteStatus.DNS_FAILED, "DNS Failed"),
}


class TlsState(StrEnum):
    VERIFIED = "Verified"
    FAILED = "Verification failed"
    UNUSED = "Not used (HTTP)"
    UNKNOWN = "Not completed"


class InspectionKind(StrEnum):
    FULL = "full"
    RETEST = "retest"

    @property
    def label(self) -> str:
        return "Retest" if self is InspectionKind.RETEST else "Full Inspection"


class Stage(StrEnum):
    DNS = "dns"
    NORMAL = "normal"
    DIRECT = "direct"

    @property
    def label(self) -> str:
        return {"dns": "DNS Verification", "normal": "Normal Access"}.get(self, "Direct Access")


def _known[T](kind: type[T], data: Mapping[str, Any]) -> dict[str, Any]:
    """Only fields this version has, so a later version may add some."""
    names = {f.name for f in fields(kind)}
    return {name: value for name, value in data.items() if name in names}


# -- profile -------------------------------------------------------------------------------


@dataclass(slots=True)
class Application:
    """One row of the inventory, exactly as it was entered. `core.direct_inventory` checks it."""

    name: str = ""
    domain: str = ""
    origins: str = ""
    origin_host: str = ""
    protocol: str = ""
    port: str = ""
    path: str = ""
    environment: str = ""
    owner: str = ""
    provider: str = ""
    cname: str = ""
    health: str = ""  # what somebody else reported; never a result of an inspection
    notes: str = ""

    @property
    def is_empty(self) -> bool:
        return not any(value.strip() for value in asdict(self).values())


@dataclass(slots=True)
class DirectSettings:
    timeout_s: int = 15
    retries: int = 1
    workers: int = 2
    interval_ms: int = 500  # between the starts of two requests, for all workers together
    dns: DnsConfig = field(default_factory=DnsConfig)
    network: str = ""  # in the user's words: where the test runs from
    expected_provider: str = "Radware"  # of the applications that name none themselves

    @property
    def target(self) -> DnsTarget:
        return self.dns.targets[0]

    def to_dict(self) -> dict[str, Any]:
        values = {f.name: getattr(self, f.name) for f in fields(self) if f.name != "dns"}
        return {**values, "dns": self.dns.to_dict()}

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> DirectSettings:
        known = _known(cls, data)
        if "dns" in known:
            known["dns"] = DnsConfig.from_dict(known["dns"])
        return cls(**known)


@dataclass(slots=True)
class ReportSettings:
    customer: str = ""
    customer_logo: str = ""  # ID of a stored image
    provider: str = ""
    provider_logo: str = ""
    title: str = ""
    prepared_by: str = ""
    language: str = "en"  # or "th"
    period: str = ""
    utc_offset: int | None = None  # minutes; None is the time zone of the computer
    scope: str = ""
    folder: str = ""  # empty: the exports folder of the application


@dataclass(slots=True)
class DirectProfile:
    name: str
    id: str = field(default_factory=lambda: uuid.uuid4().hex)
    description: str = ""
    environment: str = ""
    report: ReportSettings = field(default_factory=ReportSettings)
    settings: DirectSettings = field(default_factory=DirectSettings)
    applications: list[Application] = field(default_factory=list)
    created_at: str = ""
    updated_at: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "description": self.description,
            "environment": self.environment,
            "report": asdict(self.report),
            "settings": self.settings.to_dict(),
            "applications": [asdict(a) for a in self.applications],
        }

    @classmethod
    def from_dict(cls, name: str, profile_id: str, data: Mapping[str, Any]) -> DirectProfile:
        return cls(
            name,
            profile_id,
            data.get("description", ""),
            data.get("environment", ""),
            ReportSettings(**_known(ReportSettings, data.get("report", {}))),
            DirectSettings.from_dict(data.get("settings", {})),
            [Application(**_known(Application, a)) for a in data.get("applications", [])],
        )


# -- what is inspected ---------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Origin:
    """One endpoint that the user configured. `address` is an IP address or a host name."""

    address: str
    protocol: str = "https"
    port: int = 443

    @property
    def is_name(self) -> bool:
        try:
            ipaddress.ip_address(self.address)
        except ValueError:
            return True
        return False

    @property
    def label(self) -> str:
        host = f"[{self.address}]" if ":" in self.address else self.address
        return f"{self.protocol}://{host}:{self.port}"


@dataclass(frozen=True, slots=True)
class Target:
    """An application as it was when an inspection started."""

    index: int
    name: str
    domain: str
    protocol: str = "https"
    port: int = 443
    path: str = "/"
    origins: tuple[Origin, ...] = ()
    origin_host: str = ""
    environment: str = ""
    owner: str = ""
    provider: str = ""
    cname: str = ""
    health: str = ""
    notes: str = ""

    def url(self, origin: Origin | None = None) -> str:
        """The address of the application. An origin changes only protocol and port."""
        protocol = origin.protocol if origin else self.protocol
        port = origin.port if origin else self.port
        shown = "" if port == {"https": 443, "http": 80}[protocol] else f":{port}"
        return f"{protocol}://{self.domain}{shown}{self.path}"

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Target:
        known = _known(cls, data)
        known["origins"] = tuple(Origin(**_known(Origin, o)) for o in known.get("origins", ()))
        return cls(**known)


# -- evidence --------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class RouteProvider:
    """A provider as the mapping rules knew it at the time of the inspection."""

    name: str
    provider_id: str = ""  # of a built-in reference; empty for one that the user defined
    logo: str = ""  # image that the user added
    references: tuple[str, ...] = ()  # names of the reference profiles; none: no rules exist
    services: tuple[str, ...] = ()
    evidence: tuple[RuleMatch, ...] = ()
    hosting: bool = False  # only names of general hosting matched, which are no Cloud WAF

    @property
    def key(self) -> str:
        return self.provider_id or f"name:{self.name.casefold()}"

    @property
    def keywords(self) -> tuple[str, ...]:
        """The patterns and ranges that matched."""
        return tuple(dict.fromkeys(m.rule for m in self.evidence if m.rule))

    @property
    def values(self) -> tuple[str, ...]:
        """Names and addresses of the DNS answer that matched."""
        return tuple(dict.fromkeys(m.value for m in self.evidence))

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> RouteProvider:
        known = _known(cls, data)
        for name in ("references", "services"):
            known[name] = tuple(known.get(name, ()))
        known["evidence"] = tuple(
            RuleMatch(**{**m, "kind": EvidenceKind(m["kind"])}) for m in known.get("evidence", ())
        )
        return cls(**known)


@dataclass(slots=True)
class DnsEvidence:
    status: str = ""  # wording of the DNS status
    resolver: str = ""
    server: str = ""  # as nslookup reported it
    addresses: list[str] = field(default_factory=list)
    cname_chain: list[str] = field(default_factory=list)
    route: RouteStatus = RouteStatus.NOT_TESTED
    route_reason: str = ""
    provider: str = ""  # name of the first detected one
    expected: RouteProvider | None = None
    detected: list[RouteProvider] = field(default_factory=list)  # the expected one first
    earlier_route: str = ""  # wording of the first version, which knew fewer states
    hosts_override: list[str] = field(default_factory=list)  # active entries of this computer
    error: str = ""
    duration_ms: int = 0
    timestamp: str = ""

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> DnsEvidence:
        known = _known(cls, data)
        route = known.get("route", RouteStatus.NOT_TESTED)
        if route in _EARLIER_ROUTES:
            known["route"], known["earlier_route"] = _EARLIER_ROUTES[route]
            if provider := known.get("provider"):
                known["detected"] = [{"name": provider}]
        else:
            known["route"] = RouteStatus(route)
        if known.get("expected"):
            known["expected"] = RouteProvider.from_dict(known["expected"])
        known["detected"] = [RouteProvider.from_dict(p) for p in known.get("detected", ())]
        return cls(**known)


@dataclass(slots=True)
class Exchange:
    """One HTTP request and what came back. Headers and addresses are redacted already."""

    result: TechnicalResult = TechnicalResult.NOT_TESTED
    url: str = ""
    endpoint: str = ""  # the configured origin; empty for normal access
    connected_ip: str = ""
    connected_port: int = 0
    local_ip: str = ""
    status: int | None = None
    reason: str = ""  # as the server sent it, possibly empty
    http_version: str = ""
    tls: TlsState = TlsState.UNKNOWN
    connected: bool = False  # a TCP connection was made
    duration_ms: int = 0
    connect_ms: int = 0
    headers: list[list[str]] = field(default_factory=list)
    location: str = ""
    title: str = ""
    content_type: str = ""
    content_length: int | None = None
    body_bytes: int = 0
    body_digest: str = ""  # SHA-256 of a complete body; the body itself is not kept
    error: str = ""
    exit_code: int | None = None
    attempts: int = 0
    timestamp: str = ""
    notes: list[str] = field(default_factory=list)  # conditions that weaken this evidence

    @property
    def has_response(self) -> bool:
        return self.status is not None

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Exchange:
        known = _known(cls, data)
        known["result"] = TechnicalResult(known.get("result", "not_tested"))
        known["tls"] = TlsState(known.get("tls", TlsState.UNKNOWN))
        return cls(**known)


@dataclass(slots=True)
class AppEvidence:
    """Everything observed for one application. What is missing was not tested."""

    dns: DnsEvidence | None = None
    normal: Exchange | None = None
    direct: dict[int, Exchange] = field(default_factory=dict)  # by position of the origin


@dataclass(frozen=True, slots=True)
class LogEntry:
    app: int
    stage: Stage
    origin: int  # APP_LEVEL unless the stage is DIRECT
    text: str


# -- inspections and assessments -----------------------------------------------------------


@dataclass(slots=True)
class DirectInspection:
    id: str
    profile_id: str
    profile_name: str
    kind: InspectionKind
    started_at: str
    targets: list[Target]
    settings: DirectSettings
    report: ReportSettings  # names and branding as they were
    parent_id: str = ""  # the inspection that a retest repeats
    status: SessionStatus = SessionStatus.RUNNING
    ended_at: str = ""
    engine: str = ""
    system: str = ""
    proxy: str = ""  # configured on this computer, and never used
    excluded: list[str] = field(default_factory=list)
    mapping: list[Reference] = field(default_factory=list)  # rules that judged the route
    planned: int = 0  # steps
    done: int = 0

    @property
    def origin_count(self) -> int:
        return sum(len(t.origins) for t in self.targets)


@dataclass(frozen=True, slots=True)
class AssessmentRecord:
    """One decision of an engineer. A new decision is a new record."""

    app: int
    origin: int
    assessment: Assessment | None  # None: the automatic result stays
    remediation: Remediation = Remediation.NONE
    remarks: str = ""
    evidence: str = ""
    recommendation: str = ""
    reviewer: str = ""
    created_at: str = ""


@dataclass(frozen=True, slots=True)
class ExportRecord:
    created_at: str
    kind: str
    file: str
    scope: str = ""
