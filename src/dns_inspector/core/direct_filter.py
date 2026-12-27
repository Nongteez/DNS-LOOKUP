"""Find applications and origins by route, provider, response and assessment.

The Results tab, the overview and a filtered report ask the same functions, so that a number
always opens exactly the applications it counts. Only stored evidence is read.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field

from dns_inspector.core.direct_assessment import AppRow, OriginRow
from dns_inspector.models.direct_access import (
    Assessment,
    Combined,
    Exchange,
    RouteProvider,
    RouteStatus,
    TechnicalResult,
)

R = TechnicalResult
EXPECTED, DETECTED, ROUTE = "expected", "detected", "route"
NORMAL, DIRECT, FINAL = "normal", "direct", "final"
COMBINED = "combined"  # the route and the direct access together
TITLES = {
    COMBINED: "Combined Result",
    ROUTE: "Route Status", EXPECTED: "Expected Provider", DETECTED: "Detected Provider",
    NORMAL: "Normal Response", DIRECT: "Direct Response", FINAL: "Final Assessment",
}  # fmt: skip
NOBODY = ""  # key of an application without a provider
NOT_DETECTED = "Not detected"
HTTP, ACTION, REVIEWED = "http", "action", "reviewed"
CLASSES = {
    "2xx": "2xx Success", "3xx": "3xx Redirect", "4xx": "4xx Client Error",
    "5xx": "5xx Server Error",
}  # fmt: skip
_FAILURES = {
    R.TIMEOUT: "timeout", R.REFUSED: "refused", R.TLS_FAILED: "tls", R.DNS_FAILED: "dns",
    R.NETWORK_ERROR: "network", R.UNEXPECTED_ENDPOINT: "network", R.CANCELLED: "cancelled",
    R.NOT_TESTED: "untested", R.MISSING_ORIGIN: "untested",
}  # fmt: skip
FAILURES = {
    "timeout": "Timeout", "refused": "Connection Refused", "tls": "TLS Failed",
    "dns": "DNS Failed", "network": "Other Network Errors", "cancelled": "Cancelled",
    "untested": "Not Tested",
}  # fmt: skip


def response_text(exchange: Exchange | None) -> str:
    """The status as the server sent it, or why there is none."""
    if exchange is None:
        return R.NOT_TESTED.label
    if not exchange.has_response:
        return exchange.result.label
    text = f"{exchange.status} {exchange.reason}".rstrip()
    if exchange.result is not R.HTTP_RESPONSE:
        text += f" ({exchange.result.label})"
    return text


def response_group(exchange: Exchange | None) -> str:
    """One of `CLASSES` or `FAILURES`; every request belongs to exactly one."""
    if exchange is None:
        return "untested"
    if exchange.status is not None:
        return f"{exchange.status // 100}xx"
    return _FAILURES.get(exchange.result, "network")


def response_keys(exchange: Exchange | None) -> frozenset[str]:
    """Everything the response filter can call it."""
    group = response_group(exchange)
    if exchange is None or exchange.status is None:
        return frozenset({group})
    return frozenset({HTTP, group, str(exchange.status)})


def distribution(exchanges: Iterable[Exchange | None]) -> dict[str, int]:
    """Counts by group, in display order. Groups of the HTTP standard are always listed."""
    found = Counter(response_group(e) for e in exchanges)
    names = {**CLASSES, **FAILURES}
    listed = {key: found.get(key, 0) for key in names if key in CLASSES or found.get(key)}
    return listed | {key: n for key, n in sorted(found.items()) if key not in names}


def group_label(key: str) -> str:
    return CLASSES.get(key) or FAILURES.get(key) or key


def provider_counts(rows: Sequence[AppRow]) -> list[tuple[RouteProvider | None, int]]:
    """Applications by detected provider, most first; `None` is "not detected" and comes last.

    An application with two providers in its DNS answer counts for both.
    """
    providers: dict[str, RouteProvider] = {}
    found: Counter[str] = Counter()
    for row in rows:
        for provider in row.detected:
            providers.setdefault(provider.key, provider)
            found[provider.key] += 1
        found[NOBODY] += not row.detected
    listed: list[tuple[RouteProvider | None, int]] = [
        (providers[key], n) for key, n in found.most_common() if key != NOBODY
    ]
    return [*listed, (None, found[NOBODY])] if found[NOBODY] else listed


def exposed_by_provider(rows: Sequence[AppRow]) -> list[tuple[RouteProvider, int, int]]:
    """Providers with routed applications that are still directly accessible: how many of them,
    and how many applications are routed to the provider."""
    routed = [r for r in rows if r.route is RouteStatus.ROUTED and r.expected]
    providers = {r.expected.key: r.expected for r in routed}
    every = Counter(r.expected.key for r in routed)
    found = Counter(r.expected.key for r in routed if r.combined is Combined.EXPOSED)
    return [(providers[key], n, every[key]) for key, n in found.most_common()]


@dataclass(frozen=True, slots=True)
class Option:
    key: str
    label: str
    count: int  # applications
    provider: RouteProvider | None = None


@dataclass(frozen=True, slots=True)
class ResultQuery:
    """Selected values of one category are alternatives; the categories apply together."""

    text: str = ""
    chosen: Mapping[str, frozenset[str]] = field(default_factory=dict)

    @property
    def is_active(self) -> bool:
        return bool(self.text.strip()) or any(self.chosen.values())

    def matches(self, row: AppRow) -> bool:
        for category, wanted in self.chosen.items():
            if wanted and category != DIRECT and not wanted & _keys(row, category):
                return False
        origins = self.origins(row)
        return origins is None or bool(origins)

    def origins(self, row: AppRow) -> frozenset[int] | None:
        """The origins that meet the filter. `None` when it asks nothing about origins."""
        tests: list[Callable[[OriginRow], bool]] = []
        if wanted := self.chosen.get(DIRECT):
            tests.append(lambda o: bool(wanted & response_keys(o.exchange)))
        needle = self.text.strip().casefold()
        if needle and not any(needle in t.casefold() for t in _texts(row)):
            tests.append(lambda o: any(needle in t.casefold() for t in _origin_texts(o)))
        if not tests:
            return None
        return frozenset(o.index for o in row.origins if all(test(o) for test in tests))

    def describe(self, options: Mapping[str, Sequence[Option]]) -> str:
        """In words, for the page and for a filtered report."""
        parts = [f"Search: “{self.text.strip()}”"] if self.text.strip() else []
        for category, title in TITLES.items():
            if wanted := self.chosen.get(category):
                names = {o.key: o.label for o in options.get(category, ())}
                parts.append(
                    f"{title}: {', '.join(names.get(k, k) for k in _sorted(wanted, category))}"
                )
        return "; ".join(parts)


def _sorted(keys: Iterable[str], category: str) -> list[str]:
    order = [HTTP, *CLASSES, *FAILURES, ACTION, REVIEWED, *RouteStatus, *Assessment]
    if category == COMBINED:
        order = list(Combined)
    place = {key: number for number, key in enumerate(order)}
    return sorted(keys, key=lambda k: (place.get(k, len(place)), k))


def _keys(row: AppRow, category: str) -> frozenset[str]:
    match category:
        case "combined":
            return frozenset({row.combined.value})
        case "route":
            return frozenset({row.route.value})
        case "expected":
            return frozenset({row.expected.key if row.expected else NOBODY})
        case "detected":
            return frozenset(p.key for p in row.detected) or frozenset({NOBODY})
        case "normal":
            return response_keys(row.evidence.normal)
        case "direct":
            return frozenset().union(*(response_keys(o.exchange) for o in row.origins))
    found = {row.final.value}
    found |= {ACTION} if row.needs_action else set()
    return frozenset(found | ({REVIEWED} if row.is_reviewed else set()))


def _texts(row: AppRow) -> list[str]:
    target, normal = row.target, row.evidence.normal
    return [
        target.name, target.domain, target.owner, target.environment, row.remarks,
        response_text(normal), normal.title if normal else "",
    ]  # fmt: skip


def _origin_texts(origin: OriginRow) -> list[str]:
    return [origin.label, response_text(origin.exchange), origin.exchange.title]


def filter_options(rows: Sequence[AppRow]) -> dict[str, list[Option]]:
    """What can be chosen, with the number of applications. Providers and single status codes
    are offered only when the inspection has them."""
    counts = {c: Counter(k for row in rows for k in _keys(row, c)) for c in TITLES}

    def fixed(category: str, labels: Mapping[str, str]) -> list[Option]:
        return [Option(k, name, counts[category][k]) for k, name in labels.items()]

    def providers(category: str, of: Callable[[AppRow], Iterable[RouteProvider]]) -> list[Option]:
        named = {p.key: p for row in rows for p in of(row)}
        listed = sorted(named.values(), key=lambda p: p.name.casefold())
        found = [Option(p.key, p.name, counts[category][p.key], p) for p in listed]
        if counts[category][NOBODY]:
            name = NOT_DETECTED if category == DETECTED else "Not specified"
            found.append(Option(NOBODY, name, counts[category][NOBODY]))
        return found

    def responses(category: str, of: Callable[[AppRow], Iterable[Exchange | None]]) -> list[Option]:
        reasons: dict[int, set[str]] = {}
        for exchange in (e for row in rows for e in of(row)):
            if exchange and exchange.status is not None:
                reasons.setdefault(exchange.status, set()).add(exchange.reason)
        codes = {
            # Servers may send another wording with the same code.
            str(code): f"{code} {next(iter(texts))}".rstrip() if len(texts) == 1 else str(code)
            for code, texts in sorted(reasons.items())
        }
        return fixed(category, {HTTP: "HTTP Responses Only", **CLASSES, **codes, **FAILURES})

    return {
        COMBINED: fixed(COMBINED, {c.value: c.label for c in Combined}),
        ROUTE: fixed(ROUTE, {s.value: s.label for s in RouteStatus}),
        EXPECTED: providers(EXPECTED, lambda r: [r.expected] if r.expected else []),
        DETECTED: providers(DETECTED, lambda r: r.detected),
        NORMAL: responses(NORMAL, lambda r: [r.evidence.normal]),
        DIRECT: responses(DIRECT, lambda r: [o.exchange for o in r.origins]),
        FINAL: fixed(
            FINAL,
            {ACTION: "Requiring action", REVIEWED: "Reviewed",
             **{a.value: a.label for a in Assessment}},
        ),
    }  # fmt: skip
