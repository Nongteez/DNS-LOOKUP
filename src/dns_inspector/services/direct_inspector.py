"""Plan a Direct Access inspection and collect its evidence, application by application."""

from __future__ import annotations

import ipaddress
import platform
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from functools import cache

from dns_inspector.analysis.providers import PRESETS
from dns_inspector.core.direct_assessment import normal_notes, same_address
from dns_inspector.core.direct_inventory import Check, check_inventory
from dns_inspector.core.dns_resolver import NslookupResolver
from dns_inspector.core.errors import AppError, ValidationError
from dns_inspector.core.http_probe import Engine, HttpProbe
from dns_inspector.core.rate_limiter import ExecutionControl, RateLimiter
from dns_inspector.core.redaction import redact_text
from dns_inspector.core.validators import validate_dns_config
from dns_inspector.models.analysis_result import Reference
from dns_inspector.models.direct_access import (
    APP_LEVEL,
    AppEvidence,
    DirectInspection,
    DirectProfile,
    DirectSettings,
    DnsEvidence,
    Exchange,
    Origin,
    Stage,
    Target,
    TechnicalResult,
)
from dns_inspector.models.inspection import InspectionSession
from dns_inspector.models.lookup_result import LookupResult, attempt_text
from dns_inspector.models.profile import ExecutionSettings
from dns_inspector.models.resolver import DnsConfig, DnsTarget
from dns_inspector.services.direct_route import RouteJudge
from dns_inspector.services.hosts_service import HostsService
from dns_inspector.services.lookup_service import LookupService

LIMITS = {"timeout_s": (3, 60), "retries": (0, 2), "workers": (1, 4), "interval_ms": (100, 10_000)}
_RETRY_WAIT_S = 1.0
type References = Callable[[], tuple[list[Reference], list[str]]]


def check_settings(settings: DirectSettings) -> DnsTarget:
    """The server to ask. Refuses values that would put load on somebody's servers."""
    names = {
        "timeout_s": "The timeout", "retries": "The number of retries",
        "workers": "The number of parallel applications", "interval_ms": "The request interval",
    }  # fmt: skip
    for name, (low, high) in LIMITS.items():
        if not low <= getattr(settings, name) <= high:
            raise ValidationError(f"{names[name]} must be between {low:,} and {high:,}.")
    config = DnsConfig(choices=settings.dns.choices[:1])
    return validate_dns_config(config)[0]


# -- plan -----------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Environment:
    """What this computer brings along. Read in the background before a plan is shown."""

    engine: Engine = field(default_factory=Engine)
    proxy: str = ""
    overrides: Mapping[str, tuple[str, ...]] = field(default_factory=dict)  # by domain
    hosts_problem: str = ""


@dataclass(frozen=True, slots=True)
class Plan:
    profile: DirectProfile
    targets: tuple[Target, ...]
    invalid: tuple[tuple[int, Check], ...]  # row and check
    environment: Environment
    source: DirectInspection | None = None  # a retest of this inspection
    mapping: tuple[Reference, ...] = ()  # the rules of Cloud WAF Analysis that judge the route
    unusable: tuple[str, ...] = ()  # references with invalid rules

    @property
    def is_retest(self) -> bool:
        return self.source is not None

    @property
    def settings(self) -> DirectSettings:
        return self.profile.settings

    @property
    def origin_count(self) -> int:
        return sum(len(t.origins) for t in self.targets)

    @property
    def without_origin(self) -> list[Target]:
        return [t for t in self.targets if not t.origins]

    @property
    def steps(self) -> int:
        return 2 * len(self.targets) + self.origin_count

    @property
    def http_requests(self) -> int:
        """Without retries."""
        return len(self.targets) + self.origin_count

    @property
    def most_requests(self) -> int:
        """HTTP requests if every one of them had to be repeated."""
        return self.http_requests * (self.settings.retries + 1)

    @property
    def overridden(self) -> list[Target]:
        return [t for t in self.targets if self.environment.overrides.get(t.domain)]

    @property
    def unmapped(self) -> list[str]:
        """Expected providers without any rule. Their route cannot be verified."""
        judge = RouteJudge(self.mapping)
        names = dict.fromkeys(t.provider for t in self.targets if not t.cname)
        return [name for name in names if not judge.expected(name).references]

    @property
    def edges(self) -> list[tuple[Target, Origin, str]]:
        """Origins inside the documented addresses of a Cloud WAF, with its name. These are
        hardly ever origins, but the user decides."""
        return [
            (t, o, name)
            for t in self.targets
            for o in t.origins
            if not o.is_name and (name := _edge_of(o.address))
        ]

    @property
    def blockers(self) -> list[str]:
        found = []
        if self.environment.engine.problem:
            found.append(self.environment.engine.problem)
        if not self.targets:
            found.append("There is no valid application to inspect.")
        try:
            check_settings(self.settings)
        except AppError as exc:
            found.append(str(exc))
        return found


@cache
def _edge_networks() -> list[tuple[str, list]]:
    return [(p.name, [ipaddress.ip_network(a) for a in p.addresses]) for p in PRESETS]


def _edge_of(address: str) -> str:
    """Names of the providers whose documented ranges hold an address."""
    ip = ipaddress.ip_address(address)
    return ", ".join(name for name, found in _edge_networks() if any(ip in net for net in found))


class DirectPlanner:
    def __init__(
        self,
        hosts: HostsService,
        probe_factory: Callable[[], HttpProbe],
        proxy: Callable[[], str],
        references: References,
    ) -> None:
        self._hosts = hosts
        self._probe_factory = probe_factory
        self._proxy = proxy
        self._references = references

    def environment(self, targets: Iterable[Target]) -> Environment:
        """Reads the computer; nothing is sent."""
        snapshot = self._hosts.read()
        overrides = {
            t.domain: tuple(m.address for m in found)
            for t in targets
            if (found := snapshot.mappings_of(t.domain))
        }
        problem = "" if snapshot.source else "The Hosts file could not be read"
        return Environment(self._probe_factory().engine(), self._proxy(), overrides, problem)

    def plan(self, profile: DirectProfile, rows: Sequence[int] | None = None) -> Plan:
        """For all applications of the inventory, or only for some rows."""
        checks = check_inventory(profile.applications)
        chosen = [
            (row, check)
            for row, check in enumerate(checks)
            if (rows is None or row in rows) and not profile.applications[row].is_empty
        ]
        targets = _with_default(profile, (check.target for _, check in chosen if check.target))
        invalid = tuple((row, check) for row, check in chosen if not check.target)
        mapping, unusable = self._references()
        return Plan(
            profile, targets, invalid, self.environment(targets), None, tuple(mapping),
            tuple(unusable),
        )  # fmt: skip

    def plan_retest(
        self, profile: DirectProfile, source: DirectInspection, chosen: Collection[int]
    ) -> Plan:
        """The applications as they were in `source`, not as the inventory has them now. The
        mapping rules are the current ones; both inspections keep their own copy."""
        targets = _with_default(profile, (t for t in source.targets if t.index in chosen))
        mapping, unusable = self._references()
        return Plan(
            profile, targets, (), self.environment(targets), source, tuple(mapping),
            tuple(unusable),
        )  # fmt: skip


def _with_default(profile: DirectProfile, targets: Iterable[Target]) -> tuple[Target, ...]:
    """An application that names no provider gets that of the profile."""
    default = profile.settings.expected_provider
    return tuple(t if t.provider else replace(t, provider=default) for t in targets)


# -- evidence ----------------------------------------------------------------------


type Save = Callable[[int, Stage, int, DnsEvidence | Exchange, str], None]


class DirectInspector:
    """Shared by all workers of one inspection."""

    def __init__(
        self,
        inspection: DirectInspection,
        overrides: Mapping[str, tuple[str, ...]],
        resolver: NslookupResolver,
        probe: HttpProbe,
        control: ExecutionControl,
        save: Save,
    ) -> None:
        self._settings = inspection.settings
        self._overrides = overrides
        self._probe = probe
        self._control = control
        self._save = save
        self._limiter = RateLimiter(self._settings.interval_ms / 1000)
        self._target = check_settings(self._settings)
        self._judge = RouteJudge(inspection.mapping)
        session = InspectionSession(
            inspection.id,
            inspection.profile_id,
            inspection.profile_name,
            inspection.started_at,
            [],
            self._settings.dns,
            ExecutionSettings(
                query_delay_ms=self._settings.interval_ms,
                timeout_s=self._settings.timeout_s,
                retries=self._settings.retries,
            ),
        )
        self._lookups = LookupService(resolver, session, control, self._limiter)

    def inspect(self, target: Target, on_step: Callable[[Stage, int], None]) -> None:
        """DNS, normal access, then each origin. What is not reached stays untested."""
        evidence = AppEvidence()
        on_step(Stage.DNS, APP_LEVEL)
        evidence.dns, text = self._dns(target)
        self._save(target.index, Stage.DNS, APP_LEVEL, evidence.dns, text)
        steps: list[tuple[Stage, int, Origin | None]] = [(Stage.NORMAL, APP_LEVEL, None)]
        steps += [(Stage.DIRECT, i, origin) for i, origin in enumerate(target.origins)]
        for stage, index, origin in steps:
            if self._control.cancelled:
                return
            on_step(stage, index)
            exchange, text = self._http(target, origin)
            if stage is Stage.NORMAL:
                evidence.normal = exchange
                self._check_route(target, evidence)
            self._save(target.index, stage, index, exchange, text)

    def _dns(self, target: Target) -> tuple[DnsEvidence, str]:
        result = self._lookups.inspect(
            LookupResult(
                0,
                target.domain,
                target.domain,
                resolver=self._target.name,
                requested_server=self._target.server,
            )
        )
        found = self._judge.judge(target, result)
        overrides = list(self._overrides.get(target.domain, ()))
        evidence = DnsEvidence(
            status=result.dns_status.label,
            resolver=self._target.label,
            server=" ".join(x for x in (result.server_name, result.server_ip) if x),
            addresses=result.ips,
            cname_chain=result.cname_chain,
            route=found.status,
            route_reason=found.reason,
            provider=found.detected[0].name if found.detected else "",
            expected=found.expected,
            detected=list(found.detected),
            hosts_override=overrides,
            error="" if result.dns_status.is_answer else result.message or result.dns_status.label,
            duration_ms=result.duration_ms,
            timestamp=result.timestamp,
        )
        parts = [
            ("Resolver", self._target.label),
            ("Started", result.timestamp),
            ("Earlier attempts", result.earlier_output),
            (
                "Command and output",
                attempt_text(result.command, result.stdout, result.stderr).strip(),
            ),
            ("Exit code", "none" if result.exit_code is None else str(result.exit_code)),
            ("Duration", f"{result.duration_ms:,} ms"),
            ("Message", result.message),
            ("Hosts file of this computer", ", ".join(overrides) if overrides else "No entry"),
        ]
        return evidence, "\n\n".join(f"[{n}]\n{t}" for n, t in parts if t) + "\n"

    def _http(self, target: Target, origin: Origin | None) -> tuple[Exchange, str]:
        logs: list[str] = []
        best: Exchange | None = None
        for attempt in range(1, self._settings.retries + 2):
            if attempt > 1 and self._control.cancel_event.wait(_RETRY_WAIT_S):
                break
            exchange, text = self._probe.request(
                target,
                origin,
                self._settings.timeout_s,
                self._control.cancel_event,
                lambda: self._limiter.acquire(self._control),
            )
            logs.append(f"=== Attempt {attempt} ===\n{text}")
            if exchange.result is TechnicalResult.CANCELLED and best:
                break  # keep the real failure rather than the cancelled retry
            exchange.attempts = attempt
            best = exchange
            if exchange.result not in (TechnicalResult.TIMEOUT, TechnicalResult.NETWORK_ERROR):
                break
        assert best is not None
        return best, "\n".join(logs)

    @staticmethod
    def _check_route(target: Target, evidence: AppEvidence) -> None:
        """Say so when normal access did not go where DNS says."""
        normal, dns = evidence.normal, evidence.dns
        assert normal is not None and dns is not None
        normal.notes += normal_notes(target, evidence)
        overridden = any(same_address(normal.connected_ip, a) for a in dns.hosts_override)
        if overridden and normal.result is TechnicalResult.HTTP_RESPONSE:
            normal.result = TechnicalResult.UNEXPECTED_ENDPOINT


def system_name() -> str:
    """Operating system only. The name of the computer is not recorded."""
    return f"{platform.system().replace('Darwin', 'macOS')} {platform.release()}"


def without_secrets(target: Target) -> Target:
    """For everything people read: the path without the values of tokens."""
    return replace(target, path=redact_text(target.path))
