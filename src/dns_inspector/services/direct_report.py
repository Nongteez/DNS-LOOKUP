"""What the customer reports say. The Excel and PowerPoint files are written from this."""

from __future__ import annotations

from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta, timezone

from dns_inspector.core.clock import utc_now
from dns_inspector.core.direct_assessment import OPEN_ROUTES, AppRow, OriginRow, Totals, count
from dns_inspector.core.direct_filter import distribution, exposed_by_provider, provider_counts
from dns_inspector.core.redaction import redact_text
from dns_inspector.models.direct_access import (
    Assessment,
    Combined,
    Exchange,
    InspectionKind,
    ReportSettings,
    RouteProvider,
    RouteStatus,
    TechnicalResult,
)
from dns_inspector.services.direct_service import Loaded, RetestRow
from dns_inspector.services.direct_text import Wording

A, C, S = Assessment, Combined, RouteStatus
# Columns with values that have a colour.
_KINDS = {
    "assessment": ("c_auto", "c_final", "c_assessment", "c_original", "c_retest_final"),
    "combined": ("c_combined", "c_origin_combined"),
    "route": ("c_route",),
    "response": ("c_normal", "c_direct", "c_response"),
}


@dataclass(frozen=True, slots=True)
class Sheet:
    """A table with the kind of each column, which decides about width and colours."""

    name: str
    columns: tuple[tuple[str, int], ...]  # title and width in characters
    rows: tuple[tuple[object, ...], ...]
    empty: str = ""
    keys: tuple[str, ...] = ()  # of the columns, the same in every language

    def column(self, key: str) -> int:
        return self.keys.index(key)

    def of_kind(self, kind: str) -> list[int]:
        return [i for i, key in enumerate(self.keys) if key in _KINDS[kind]]


@dataclass(frozen=True, slots=True)
class DirectReport:
    loaded: Loaded
    settings: ReportSettings
    retests: tuple[RetestRow, ...] = ()
    customer_logo: bytes = b""
    provider_logo: bytes = b""
    created_at: str = ""
    parent_started: str = ""  # of the original, when this is a retest
    filter_text: str = ""  # of a filtered report
    logos: Mapping[str, bytes] = field(default_factory=dict)  # of detected providers, by key

    @property
    def words(self) -> Wording:
        return Wording(self.settings.language)

    @property
    def rows(self) -> list[AppRow]:
        return self.loaded.rows

    @property
    def totals(self) -> Totals:
        return self.loaded.totals

    @property
    def title(self) -> str:
        return self.settings.title.strip() or self.words("title")

    # -- times ---------------------------------------------------------------------------------

    def moment(self, timestamp: str) -> datetime | None:
        """In the time zone of the report, without the zone, as Excel needs it."""
        if not timestamp:
            return None
        moment = datetime.fromisoformat(timestamp)
        offset = self.settings.utc_offset
        zone = timezone(timedelta(minutes=offset)) if offset is not None else None
        return moment.astimezone(zone).replace(tzinfo=None, microsecond=0)

    def time_text(self, timestamp: str) -> str:
        moment = self.moment(timestamp)
        return f"{moment:%Y-%m-%d %H:%M} ({self.zone_text(timestamp)})" if moment else "—"

    def zone_text(self, timestamp: str = "") -> str:
        minutes = self.settings.utc_offset
        if minutes is None:
            local = datetime.fromisoformat(timestamp or utc_now()).astimezone().utcoffset()
            minutes = round((local or timedelta()).total_seconds() / 60)
        sign, size = "-" if minutes < 0 else "+", abs(minutes)
        return f"UTC{sign}{size // 60:02d}:{size % 60:02d}"

    # -- summary -------------------------------------------------------------------------------

    def facts(self) -> list[tuple[str, str]]:
        w, s, inspection = self.words, self.settings, self.loaded.inspection
        status = w(inspection.status.value) if inspection.ended_at else inspection.status.label
        if inspection.kind is InspectionKind.RETEST:
            status += ". " + w("is_retest", date=self.time_text(self.parent_started))
        if self.loaded.included:
            dates = ", ".join(self.time_text(i.started_at) for i in self.loaded.included)
            status += ". " + w("retest_status", dates=dates)
        found = [
            (w("prepared_for"), s.customer),
            (w("provider"), s.provider),
            (w("prepared_by"), s.prepared_by),
            (w("inspected"), self.time_text(inspection.started_at)),
            (w("period"), s.period),
            (w("generated"), self.time_text(self.created_at)),
            (w("network"), inspection.settings.network or w("not_recorded")),
            (
                w("scope"),
                s.scope
                or w("scope_default", apps=self.totals.applications, origins=self.totals.origins),
            ),
            (w("filter"), self.filter_text),
            (w("status"), status),
        ]
        return [(name, value) for name, value in found if value]

    def findings(self) -> list[str]:
        w, t, inspection = self.words, self.totals, self.loaded.inspection
        confirmed = [r.target.name for r in self.rows if r.from_origins is A.CONFIRMED]
        final = t.origin_finals
        found = []
        if inspection.done < inspection.planned:
            found.append(w("f_partial", done=inspection.done, planned=inspection.planned))
        if exposed := [r.target.name for r in self.exposed()]:
            names = _some(exposed)
            found.append(w("f_exposed", n=len(exposed), all=t.routes[S.ROUTED], apps=names))
        if final[A.CONFIRMED]:
            names = _some(confirmed)
            found.append(w("f_confirmed", n=final[A.CONFIRMED], all=t.origins, apps=names))
        if t.responding:
            found.append(w("f_responding", n=t.responding, all=t.origins))
        if final[A.UNREACHABLE]:
            found.append(w("f_unreachable", n=final[A.UNREACHABLE], all=t.origins))
        if open_ones := final[A.REVIEW] + final[A.INCONCLUSIVE]:
            found.append(w("f_review", n=open_ones, all=t.origins))
        if final[A.NOT_TESTED]:
            found.append(w("f_untested", n=final[A.NOT_TESTED], all=t.origins))
        if t.missing_origins:
            found.append(w("f_missing", n=t.missing_origins))
        found.append(w("f_route", n=t.routes[S.ROUTED], all=t.applications))
        for key, status in (
            ("f_other", S.OTHER), ("f_not_routed", S.NOT_ROUTED), ("f_unverified", S.UNVERIFIED),
        ):  # fmt: skip
            if t.routes[status]:
                found.append(w(key, n=t.routes[status], all=t.applications))
        if inspection.excluded:
            found.append(w("f_excluded", n=len(inspection.excluded)))
        return found

    def limitations(self) -> list[str]:
        keys = ["l_view", "l_firewall", "l_dns", "l_scope"]
        if any(r.target.health for r in self.rows):
            keys.append("l_health")
        return [self.words(k) for k in keys]

    def recommendation(self, row: AppRow) -> str:
        """The engineer's text, or the standard one for what was found."""
        if row.recommendation:
            return row.recommendation
        keys = {
            A.CONFIRMED: "r_confirmed", A.OBSERVED: "r_observed", A.REVIEW: "r_review",
            A.INCONCLUSIVE: "r_inconclusive",
        }  # fmt: skip
        found = [keys[row.final]] if row.final in keys else []
        if row.route in OPEN_ROUTES:
            found.append("r_route")
        if not row.target.origins:
            found.append("r_origin")
        return "\n".join(self.words(k) for k in found)

    def recommendations(self) -> list[tuple[str, str]]:
        """Each recommendation once, with the applications it is for."""
        found: dict[str, list[str]] = {}
        for row in self.actions():
            for text in self.recommendation(row).splitlines():
                if text.strip():
                    found.setdefault(text.strip(), []).append(row.target.name)
        return [(text, ", ".join(dict.fromkeys(names))) for text, names in found.items()]

    def actions(self) -> list[AppRow]:
        """The most telling findings first."""
        order = [A.CONFIRMED, A.OBSERVED, A.REVIEW, A.INCONCLUSIVE, A.UNREACHABLE, A.NOT_TESTED]
        rows = [r for r in self.rows if r.needs_action or not r.target.origins]
        return sorted(rows, key=lambda r: (order.index(r.final), r.route is not S.ROUTED))

    def exposed(self) -> list[AppRow]:
        """Routed to the expected provider, and still directly accessible."""
        return [r for r in self.rows if r.combined is C.EXPOSED]

    # -- cells ---------------------------------------------------------------------------------

    def route_text(self, row: AppRow) -> str:
        return self.words.label(row.route)

    def expected_text(self, row: AppRow) -> str:
        return row.expected.name if row.expected else ""

    def detected_text(self, row: AppRow) -> str:
        if not row.evidence.dns:
            return ""
        return ", ".join(p.name for p in row.detected) or self.words("not_detected")

    def confirmed_text(self, row: AppRow) -> str:
        """The open origins with their answers; without one, an engineer decided."""
        lines = [f"{o.label}: {self.response_text(o.exchange)}" for o in row.confirmed]
        return "\n".join(lines) or self.words("m_manual")

    # -- distributions -------------------------------------------------------------------------

    def routes(self) -> list[tuple[str, int, str]]:
        """Label, number and colour."""
        w, routes = self.words, self.totals.routes
        return [(w.label(s), routes[s], ROUTE_CHART[s]) for s in RouteStatus]

    def combined(self) -> list[tuple[str, int, str]]:
        w, found = self.words, self.totals.combined
        return [(w.label(c), found[c], COMBINED_CHART[c]) for c in Combined]

    def exposed_providers(self) -> list[tuple[str, int]]:
        return [(p.name, n) for p, n, _ in exposed_by_provider(self.rows)]

    def providers(self) -> list[tuple[str, int, bytes]]:
        """Name, applications and logo. An application can have several."""
        return [
            (
                p.name if p else self.words("not_detected"),
                n,
                self.logos.get(p.key, b"") if p else b"",
            )
            for p, n in provider_counts(self.rows)
        ]

    def normal_responses(self) -> list[tuple[str, int, str]]:
        return self._groups(r.evidence.normal for r in self.rows)

    def direct_responses(self) -> list[tuple[str, int, str]]:
        return self._groups(o.exchange for r in self.rows for o in r.listed if o.origin)

    def _groups(self, exchanges: Iterable[Exchange | None]) -> list[tuple[str, int, str]]:
        return [
            (self.words.label(key) if key in RESPONSE_CHART else key, n,
             RESPONSE_CHART.get(key, "94A3B8"))
            for key, n in distribution(exchanges).items()
        ]  # fmt: skip

    def response_text(self, exchange: Exchange | None) -> str:
        if exchange is None:
            return self.words.label(TechnicalResult.NOT_TESTED)
        if exchange.has_response:
            text = f"{exchange.status} {exchange.reason}".rstrip()
            if exchange.result is not TechnicalResult.HTTP_RESPONSE:
                text += f" ({self.words.label(exchange.result)})"
            return text
        return self.words.label(exchange.result)

    def direct_text(self, row: AppRow) -> str:
        """The response of the only origin, or each origin with its own on a line."""
        listed = [o for o in row.listed if o.origin]
        if len(row.origins) == 1 and listed:
            return self.response_text(listed[0].exchange)
        return self._origins_text(row)

    def _origins_text(self, row: AppRow) -> str:
        lines = [f"{o.label}: {self.response_text(o.exchange)}" for o in row.listed if o.origin]
        if more := len(row.origins) - len(row.listed):
            lines.append(self.words("outside", n=more))
        return "\n".join(lines) or self.words("none_configured")

    def finding(self, row: AppRow) -> str:
        """The reasons of the origins that decided the assessment."""
        # Also outside a filter: what decided the assessment is never left out.
        telling = [o for o in row.origins if o.final is row.final] or list(row.origins)
        lines = [f"{o.label}: {self.response_text(o.exchange)}" for o in telling if o.origin]
        if row.route in OPEN_ROUTES:
            lines.append(f"{self.words('c_route')}: {self.route_text(row)}")
        return "\n".join(lines) or self.words("none_configured")

    # -- tables --------------------------------------------------------------------------------

    def _sheet(
        self,
        name: str,
        columns: Sequence[tuple[str, int]],
        rows: Iterable[tuple[object, ...]],
        empty: str = "",
    ) -> Sheet:
        titles = tuple((self.words(key), width) for key, width in columns)
        return Sheet(name, titles, tuple(rows), empty, tuple(key for key, _ in columns))

    def application_results(self) -> Sheet:
        w = self.words
        return self._sheet(
            "Application Results",
            (
                ("c_app", 28), ("c_domain", 32), ("c_combined", 34), ("c_expected", 18),
                ("c_detected", 20), ("c_keyword", 26), ("c_cname", 38), ("c_route", 19),
                ("c_origin_count", 12), ("c_normal", 24), ("c_direct", 42), ("c_auto", 24),
                ("c_final", 24),
                ("c_remarks", 40), ("c_recommendation", 48), ("c_remediation", 18),
            ),
            (
                (
                    r.target.name, r.target.domain, w.label(r.combined), self.expected_text(r),
                    self.detected_text(r), _keywords(r), _cname(r), self.route_text(r),
                    len(r.target.origins), self.response_text(r.evidence.normal),
                    self.direct_text(r),
                    w.label(r.automatic), w.label(r.final), r.remarks, self.recommendation(r),
                    w.label(r.remediation),
                )
                for r in self.rows
            ),
        )  # fmt: skip

    def dns_evidence(self) -> Sheet:
        """How the route was judged, with the rules of that time."""

        def values(row: AppRow) -> tuple[object, ...]:
            dns = row.evidence.dns
            addresses = dns.addresses if dns else []
            return (
                row.target.name, row.target.domain, self.expected_text(row),
                self.detected_text(row), _lines(v for p in row.detected for v in p.values),
                _keywords(row), _lines(rule_text(p) for p in row.detected), _cname(row),
                _lines(a for a in addresses if ":" not in a),
                _lines(a for a in addresses if ":" in a),
                _lines(o.label for o in row.listed if o.origin),
                _endpoint(row.evidence.normal) if row.evidence.normal else "",
                self.route_text(row), dns.route_reason if dns else "",
                dns.resolver if dns else "", (self.moment(dns.timestamp) if dns else "") or "",
            )  # fmt: skip

        return self._sheet(
            "DNS Evidence",
            (
                ("c_app", 26), ("c_domain", 30), ("c_expected", 18), ("c_detected", 20),
                ("c_value", 32), ("c_keyword", 26), ("c_rule", 32), ("c_cname", 38),
                ("c_ipv4", 18), ("c_ipv6", 26), ("c_origin", 26), ("c_endpoint", 24),
                ("c_route", 19), ("c_route_reason", 56), ("c_resolver", 24), ("c_tested", 18),
            ),
            map(values, self.rows),
        )  # fmt: skip

    def origin_details(self) -> Sheet:
        def values(row: AppRow, o: OriginRow) -> tuple[object, ...]:
            e, w = o.exchange, self.words
            return (
                row.target.name, row.target.domain,
                o.origin.address if o.origin else w("none_configured"), _endpoint(e),
                o.origin.protocol.upper() if o.origin else "", o.origin.port if o.origin else "",
                redact_text(row.target.path), self.response_text(e),
                e.status if e.has_response else "", e.reason,
                w.label(e.tls) if e.result.is_observation else "", e.error,
                e.duration_ms or "", e.location, w.label(e.result), w.label(o.final),
                o.reason, w.label(o.combined),
            )  # fmt: skip

        return self._sheet(
            "Origin Details",
            (
                ("c_app", 26), ("c_domain", 30), ("c_origin", 24), ("c_endpoint", 24),
                ("c_protocol", 10), ("c_port", 8), ("c_path", 18), ("c_response", 26),
                ("c_status", 9), ("c_reason", 18), ("c_tls", 18), ("c_error", 40), ("c_time", 12),
                ("c_redirect", 34), ("c_technical", 25), ("c_assessment", 24),
                ("c_reasoning", 52), ("c_origin_combined", 34),
            ),
            (values(row, o) for row in self.rows for o in row.listed),
        )  # fmt: skip

    def origin_table(self) -> Sheet:
        """For CSV, where one table has to hold everything: each origin with its application."""
        details = self.origin_details()
        more = ("c_expected", "c_detected", "c_keyword", "c_cname", "c_route", "c_route_reason",
                "c_normal", "c_final", "c_combined", "c_remarks")  # fmt: skip
        rows = [
            (
                self.expected_text(r), self.detected_text(r), _keywords(r), _cname(r),
                self.route_text(r), r.evidence.dns.route_reason if r.evidence.dns else "",
                self.response_text(r.evidence.normal), self.words.label(r.final),
                self.words.label(r.combined), r.remarks,
            )
            for r in self.rows
            for _ in r.listed
        ]  # fmt: skip
        return Sheet(
            details.name,
            (*details.columns, *((self.words(key), 0) for key in more)),
            tuple((*a, *b) for a, b in zip(details.rows, rows, strict=True)),
            details.empty,
            (*details.keys, *more),
        )

    def action_required(self) -> Sheet:
        w = self.words
        return self._sheet(
            "Action Required",
            (
                ("c_app", 28), ("c_domain", 32), ("c_owner", 22), ("c_environment", 16),
                ("c_combined", 34), ("c_route", 19), ("c_final", 24), ("c_finding", 48),
                ("c_recommendation", 52), ("c_remediation", 18), ("c_remarks", 36),
            ),
            (
                (
                    r.target.name, r.target.domain, r.target.owner, r.target.environment,
                    w.label(r.combined), self.route_text(r), w.label(r.final), self.finding(r),
                    self.recommendation(r), w.label(r.remediation), r.remarks,
                )
                for r in self.actions()
            ),
            w("no_action"),
        )  # fmt: skip

    def response_evidence(self) -> Sheet:
        w = self.words

        def values(row: AppRow, kind: str, e: Exchange) -> tuple[object, ...]:
            headers = {name.lower(): value for name, value in e.headers}
            return (
                row.target.name, w(kind), e.url, _endpoint(e), self.response_text(e), e.title,
                e.content_type, "" if e.content_length is None else e.content_length,
                headers.get("server", ""), w.label(e.tls), e.duration_ms or "",
                self.moment(e.timestamp) or "", "\n".join(e.notes), row.target.health,
            )  # fmt: skip

        rows = []
        for row in self.rows:
            if row.evidence.normal:
                rows.append(values(row, "normal", row.evidence.normal))
            rows += [
                values(row, "direct", o.exchange)
                for o in row.listed
                if o.exchange.result.is_observation
            ]
        sheet = self._sheet(
            "Response Evidence",
            (
                ("c_app", 26), ("c_access", 16), ("c_url", 40), ("c_endpoint", 24),
                ("c_technical", 26), ("c_title", 30), ("c_content", 24), ("c_length", 12),
                ("c_server", 18), ("c_tls", 18), ("c_time", 12), ("c_tested", 18),
                ("c_notes", 44), ("c_health", 22),
            ),
            rows,
        )  # fmt: skip
        # Here this column holds the responses of both kinds of access.
        keys = tuple("c_response" if k == "c_technical" else k for k in sheet.keys)
        return replace(sheet, keys=keys)

    def retest_comparison(self) -> Sheet:
        w = self.words
        return self._sheet(
            "Retest Comparison",
            (
                ("c_app", 28), ("c_domain", 32), ("c_original_response", 44), ("c_original", 24),
                ("c_retested", 18), ("c_retest_response", 44), ("c_retest_final", 24),
                ("c_changed", 11), ("c_reviewed", 11), ("c_remarks", 40),
            ),
            (
                (
                    p.original.target.name, p.original.target.domain,
                    self._origins_text(p.original), w.label(p.original.final),
                    self.moment(p.inspection.started_at) or "", self._origins_text(p.latest),
                    w.label(p.latest.final), w("yes" if p.changed else "no"),
                    w("yes" if p.latest.is_reviewed else "no"), p.latest.remarks,
                )
                for p in self.retests
                if p.latest and p.inspection
            ),
            w("no_retest"),
        )  # fmt: skip

    def methodology(self) -> Sheet:
        w, i = self.words, self.loaded.inspection
        settings = w(
            "m_settings_text", resolver=i.settings.target.label, timeout=i.settings.timeout_s,
            retries=i.settings.retries, workers=i.settings.workers,
            interval=i.settings.interval_ms, engine=i.engine,
        )  # fmt: skip
        routes = [s for s in RouteStatus if s is not RouteStatus.NOT_TESTED]
        rows = [
            (w("m_dns"), w("m_dns_text")),
            *((f"{w('c_route')}: {w.label(s)}", w(f"m_{s.value}")) for s in routes),
            (w("normal"), w("m_normal_text")),
            (w("direct"), w("m_direct_text")),
            (w("m_limits"), w("m_limits_text")),
            (w("m_colors"), w("m_colors_text")),
            *((w.label(a), w(f"m_{a.value}")) for a in A),
            (w("c_combined"), w("m_combined_text")),
            *(
                (w.label(c), w(f"m_{c.value}"))
                for c in (C.EXPOSED, C.POTENTIAL, C.UNREACHABLE, C.REVIEW, C.UNTESTED)
            ),
            (w("m_manual"), w("m_manual_text")),
            (w("m_settings"), settings),
            *((w("limitations"), text) for text in self.limitations()),
        ]
        return self._sheet("Methodology", (("c_topic", 32), ("c_explanation", 110)), rows)

    def sheets(self) -> list[Sheet]:
        return [
            self.application_results(),
            self.dns_evidence(),
            self.origin_details(),
            self.action_required(),
            self.response_evidence(),
            self.retest_comparison(),
            self.methodology(),
        ]


def _some(names: Sequence[str]) -> str:
    return ", ".join(names[:5]) + (f", +{len(names) - 5}" * (len(names) > 5))


def _lines(values: Iterable[str]) -> str:
    return "\n".join(dict.fromkeys(v for v in values if v))


def _keywords(row: AppRow) -> str:
    return _lines(k for p in row.detected for k in p.keywords)


def _cname(row: AppRow) -> str:
    return "\n".join(row.evidence.dns.cname_chain[1:]) if row.evidence.dns else ""


def _endpoint(e: Exchange) -> str:
    if not e.connected_ip:
        return ""
    host = f"[{e.connected_ip}]" if ":" in e.connected_ip else e.connected_ip
    return f"{host}:{e.connected_port}" if e.connected_port else host


# -- scope --------------------------------------------------------------------------------------


type Origins = Mapping[int, frozenset[int]]  # listed origins by application; missing: all


def only(loaded: Loaded, apps: Collection[int], origins: Origins | None = None) -> Loaded:
    """The same inspection with some of its applications. The totals are counted again."""
    chosen = origins or {}
    rows = [
        replace(r, scope=chosen.get(r.target.index)) for r in loaded.rows if r.target.index in apps
    ]
    return replace(loaded, rows=rows, totals=count(rows))


def with_responses(rows: Sequence[AppRow]) -> set[int]:
    """Applications of which at least one origin answered."""
    return {r.target.index for r in rows if any(o.exchange.has_response for o in r.origins)}


def with_errors(rows: Sequence[AppRow]) -> set[int]:
    """Applications with a connection error, in normal access or at an origin."""

    def failed(e: Exchange | None) -> bool:
        return e is not None and e.result.is_observation and not e.has_response

    return {
        r.target.index
        for r in rows
        if failed(r.evidence.normal) or any(failed(o.exchange) for o in r.origins)
    }


# Fill and text. Orange, red and green follow the page; none of them judges the security.
_GREEN, _BLUE = ("DCFCE7", "166534"), ("DBEAFE", "1E40AF")
_ORANGE, _RED, _GRAY = ("FFEDD5", "9A3412"), ("FEE2E2", "991B1B"), ("F1F5F9", "475569")
_ERROR = ("FCE7F3", "9D174D")
ROUTE_COLORS: Mapping[RouteStatus, tuple[str, str]] = {
    S.ROUTED: _GREEN, S.OTHER: _ORANGE, S.NOT_ROUTED: _RED, S.UNVERIFIED: _GRAY,
    S.DNS_FAILED: _ERROR, S.NOT_TESTED: _GRAY,
}  # fmt: skip
ROUTE_CHART: Mapping[RouteStatus, str] = {
    S.ROUTED: "2E8B57", S.OTHER: "D9822B", S.NOT_ROUTED: "C0392B", S.UNVERIFIED: "94A3B8",
    S.DNS_FAILED: "A23B62", S.NOT_TESTED: "CBD5E1",
}  # fmt: skip
CLASS_COLORS: Mapping[str, tuple[str, str]] = {"2": _GREEN, "3": _BLUE, "4": _ORANGE, "5": _RED}
RESULT_COLORS: Mapping[TechnicalResult, tuple[str, str]] = {
    TechnicalResult.TIMEOUT: _GRAY, TechnicalResult.REFUSED: _GRAY,
    TechnicalResult.TLS_FAILED: _ORANGE, TechnicalResult.DNS_FAILED: _ERROR,
    TechnicalResult.NETWORK_ERROR: _GRAY, TechnicalResult.CANCELLED: _GRAY,
    TechnicalResult.NOT_TESTED: _GRAY,
}  # fmt: skip
RESPONSE_CHART: Mapping[str, str] = {
    "2xx": "2E8B57", "3xx": "3B6FB6", "4xx": "D9822B", "5xx": "C0392B", "timeout": "94A3B8",
    "refused": "94A3B8", "tls": "D9822B", "dns": "A23B62", "network": "94A3B8",
    "cancelled": "CBD5E1", "untested": "CBD5E1",
}  # fmt: skip


def rule_text(provider: RouteProvider) -> str:
    """The reference profile of a rule, and the service it stands for."""
    text = ", ".join(provider.references)
    return f"{text} ({', '.join(provider.services)})" if provider.services else text


type Colors = Mapping[Assessment, tuple[str, str]]
# Fill and text. Green is not used: an unreachable origin is no confirmed protection.
ASSESSMENT_COLORS: Colors = {
    A.CONFIRMED: ("FEE2E2", "991B1B"),
    A.OBSERVED: ("FFEDD5", "9A3412"),
    A.REVIEW: ("FEF3C7", "854D0E"),
    A.INCONCLUSIVE: ("EDE9FE", "5B21B6"),
    A.UNREACHABLE: ("DBEAFE", "1E40AF"),
    A.NOT_TESTED: ("F1F5F9", "475569"),
}
CHART_COLORS: Mapping[Assessment, str] = {
    A.CONFIRMED: "C0392B",
    A.OBSERVED: "D9822B",
    A.REVIEW: "C9A227",
    A.INCONCLUSIVE: "7C5CBF",
    A.UNREACHABLE: "3B6FB6",
    A.NOT_TESTED: "94A3B8",
}
COMBINED_COLORS: Mapping[Combined, tuple[str, str]] = {
    C.EXPOSED: ASSESSMENT_COLORS[A.CONFIRMED],
    C.POTENTIAL: ASSESSMENT_COLORS[A.OBSERVED],
    C.UNREACHABLE: ASSESSMENT_COLORS[A.UNREACHABLE],
    C.REVIEW: ASSESSMENT_COLORS[A.REVIEW],
    C.UNTESTED: ASSESSMENT_COLORS[A.NOT_TESTED],
    C.NOT_ROUTED: ROUTE_COLORS[S.NOT_ROUTED],
    C.OTHER: ROUTE_COLORS[S.OTHER],
    C.UNVERIFIED: ROUTE_COLORS[S.UNVERIFIED],
    C.INCONCLUSIVE: ASSESSMENT_COLORS[A.INCONCLUSIVE],
}
COMBINED_CHART: Mapping[Combined, str] = {
    C.EXPOSED: CHART_COLORS[A.CONFIRMED],
    C.POTENTIAL: CHART_COLORS[A.OBSERVED],
    C.UNREACHABLE: CHART_COLORS[A.UNREACHABLE],
    C.REVIEW: CHART_COLORS[A.REVIEW],
    C.UNTESTED: CHART_COLORS[A.NOT_TESTED],
    C.NOT_ROUTED: ROUTE_CHART[S.NOT_ROUTED],
    C.OTHER: ROUTE_CHART[S.OTHER],
    C.UNVERIFIED: ROUTE_CHART[S.UNVERIFIED],
    C.INCONCLUSIVE: CHART_COLORS[A.INCONCLUSIVE],
}
