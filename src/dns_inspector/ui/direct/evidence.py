"""The stored evidence of one application in words: what every tool was asked and answered.

Only stored values are shown. What an inspection did not record is named as not recorded, and
never replaced by something that looks like it.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from dns_inspector.core.clock import local_text
from dns_inspector.core.direct_assessment import AppRow, OriginRow
from dns_inspector.core.direct_filter import NOT_DETECTED, response_text
from dns_inspector.core.http_probe import same_address
from dns_inspector.core.log_sections import (
    COMMAND,
    EXIT_CODE,
    MESSAGE,
    START_ERROR,
    STDOUT_BODY,
    LogPart,
    dns_command,
)
from dns_inspector.core.redaction import redact_text
from dns_inspector.models.direct_access import (
    AssessmentRecord,
    DnsEvidence,
    Exchange,
    InspectionKind,
    Origin,
    RouteProvider,
    Target,
    TechnicalResult,
    TlsState,
)
from dns_inspector.services.direct_service import Loaded
from dns_inspector.ui.direct.parts import endpoint_text
from dns_inspector.ui.status_style import ROUTE_STYLE, response_style

NOT_RECORDED = "Not recorded"
READING = "Reading the log…"


@dataclass(frozen=True, slots=True)
class Item:
    name: str
    value: str
    mono: bool = False
    style: tuple[str, str] | None = None  # icon and colour
    provider: RouteProvider | None = None  # its logo is shown before the value


@dataclass(frozen=True, slots=True)
class Section:
    title: str
    items: tuple[Item, ...]


def section(title: str, *items: Item | None) -> Section:
    return Section(title, tuple(i for i in items if i))


def text_of(sections: Sequence[Section]) -> str:
    """For the clipboard."""
    blocks = []
    for part in sections:
        lines = [part.title] if part.title else []
        for item in part.items:
            value = item.value.replace("\n", "\n    ")
            lines.append(f"{item.name}: {value}" if item.name else f"    {value}")
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks)


# -- DNS -------------------------------------------------------------------------------------------


def provider_items(name: str, providers: Sequence[RouteProvider], nothing: str) -> list[Item]:
    if not providers:
        return [Item(name, nothing)]
    return [
        Item(name if not number else "", p.name, provider=p) for number, p in enumerate(providers)
    ]


def route_item(row: AppRow) -> Item:
    return Item("Route Status", row.route.label, style=ROUTE_STYLE[row.route])


def rules_of(row: AppRow) -> list[Item]:
    """Which value of the answer met which rule."""
    found: list[Item] = []
    for provider in row.detected:
        of = f" of {provider.name}" if len(row.detected) > 1 else ""
        found += [
            Item(f"Matched value{of}", "\n".join(provider.values), True),
            Item(f"Matched keyword{of}", "\n".join(provider.keywords) or NOT_RECORDED, True),
            Item(f"Mapping rule{of}", rule_name(provider)),
        ]
    return found


def rule_name(provider: RouteProvider) -> str:
    text = ", ".join(provider.references) or NOT_RECORDED
    if provider.services:
        text += f"\nService: {', '.join(provider.services)}"
    return text


def dns_sections(row: AppRow, parts: Sequence[LogPart] | None) -> list[Section]:
    dns = row.evidence.dns
    if dns is None:
        return [section("", Item("DNS Lookup", "Not Tested. There is no evidence for this step"))]
    log = parts[-1] if parts else None
    command = dns_command(log) if log else ""
    if parts is None:
        command = READING
    return [
        section("", Item("Command", command or NOT_RECORDED, True)),
        section(
            "Route",
            *provider_items("Expected Provider", [row.expected] if row.expected else [], "None"),
            *provider_items("Detected Provider", row.detected, _none_detected(dns)),
            route_item(row),
            Item("Reason", dns.route_reason or NOT_RECORDED),
            Item("Earlier wording", f"Recorded as “{dns.earlier_route}” by an earlier version, "
                 "which knew fewer states") if dns.earlier_route else None,
            *rules_of(row),
        ),
        section(
            "Answer",
            Item("Query hostname", row.target.domain, True),
            Item("DNS status", dns.status or NOT_RECORDED),
            Item("CNAME chain", "\n→ ".join(dns.cname_chain[1:]) or "None in the answer", True),
            Item("IPv4", "\n".join(a for a in dns.addresses if ":" not in a) or "None", True),
            Item("IPv6", "\n".join(a for a in dns.addresses if ":" in a) or "None", True),
            Item("Error", dns.error) if dns.error else None,
        ),
        section(
            "Compared with the inventory",
            Item("Expected CNAME", row.target.cname, True) if row.target.cname else None,
            Item("Configured origins", configured(row.target), True),
            Item("Connected endpoint", _public_endpoint(row), True),
            Item("Hosts file", "\n".join(dns.hosts_override) or "No entry for this domain", True),
        ),
        section(
            "Execution",
            Item("Method", "nslookup of the operating system"),
            Item("DNS server", "\n".join(t for t in (dns.resolver, dns.server) if t)),
            Item("Started", local_text(dns.timestamp) if dns.timestamp else NOT_RECORDED),
            Item("Duration", f"{dns.duration_ms:,} ms"),
            Item("Exit code", _logged(parts, EXIT_CODE)),
            Item("Message", log.get(MESSAGE)) if log and log.get(MESSAGE) else None,
        ),
    ]  # fmt: skip


def _none_detected(dns: DnsEvidence) -> str:
    if not dns.addresses:
        return "—"
    return f"{NOT_DETECTED}. No name or address in the answer matches a known rule"


def configured(target: Target) -> str:
    return "\n".join(o.label for o in target.origins) or "None configured"


def _public_endpoint(row: AppRow) -> str:
    normal = row.evidence.normal
    return endpoint_text(normal) if normal and normal.attempts else "Not tested"


def _logged(parts: Sequence[LogPart] | None, name: str) -> str:
    if parts is None:
        return READING
    return (parts[-1].get(name) if parts else "") or NOT_RECORDED


# -- HTTP ------------------------------------------------------------------------------------------


def http_sections(
    row: AppRow, origin: OriginRow | None, parts: Sequence[LogPart] | None
) -> list[Section]:
    """One request: normal access, or the direct access to one origin."""
    exchange = (origin.exchange if origin else row.evidence.normal) or Exchange()
    place = origin.origin if origin else None
    result = Item("Result", response_text(exchange), style=response_style(exchange))
    if not exchange.attempts:
        return [section("", result, Item("", "No request was sent, so there is no evidence"))]
    log = parts[-1] if parts else None
    command = READING if parts is None else (log.get(COMMAND) if log else "") or NOT_RECORDED
    request = log.request if log else []
    waiting = READING if parts is None else NOT_RECORDED
    found = [section("", Item("Command", command, True), result)]
    if origin and place:
        host = next((h.partition(":")[2].strip() for h in request if h.lower()[:5] == "host:"), "")
        found[0] = section(
            "",
            *found[0].items,
            Item("Origin assessment", f"{origin.final.label}. {origin.reason}"),
        )
        found.append(
            section(
                "Endpoint",
                Item("Configured origin", place.label, True),
                Item("Connected to", endpoint_text(exchange), True),
                Item("Verification", endpoint_check(place, exchange)),
                Item("Application", row.target.domain, True),
                Item("Host header", host or waiting, True),
                Item("SNI", row.target.domain if place.protocol == "https" else "Not used (HTTP)",
                     place.protocol == "https"),
                Item("Protocol", place.protocol.upper()),
                Item("Port", str(place.port)),
                Item("Path", redact_text(row.target.path), True),
            )
        )  # fmt: skip
    has_response = exchange.has_response
    missing = "None in the answer" if has_response else "No response"
    found += [
        section(
            "Request",
            Item("Request URL", exchange.url or NOT_RECORDED, True),
            Item("Method", request[0].split(" ")[0] if request else waiting),
            None if origin else Item("Connected to", endpoint_text(exchange), True),
            Item("Request headers", "\n".join(request[1:]) or waiting, True),
        ),
        section(
            "Response",
            Item("Status", response_text(exchange) if has_response else "No response"),
            Item("Page title", exchange.title or missing),
            Item("Content type", exchange.content_type or missing),
            Item("Redirect location", exchange.location or missing, True),
            Item("Response headers", "\n".join(f"{k}: {v}" for k, v in exchange.headers) or missing,
                 True),
            Item("Page content", _body(exchange, log)),
        ),
        section("TLS", *_tls(exchange, log, waiting)),
        section(
            "Execution",
            Item("Error", exchange.error or "None"),
            Item("Notes", "\n".join(exchange.notes)) if exchange.notes else None,
            Item("Started", local_text(exchange.timestamp) if exchange.timestamp else NOT_RECORDED),
            Item("Timing", "\n".join(log.timing if log else []) or waiting),
            Item("Total time", f"{exchange.duration_ms:,} ms" if exchange.duration_ms
                 else NOT_RECORDED),
            Item("Exit code", NOT_RECORDED if exchange.exit_code is None
                 else str(exchange.exit_code)),
            Item("Start error", log.get(START_ERROR)) if log and log.get(START_ERROR) else None,
            Item("Attempts", f"{exchange.attempts}. The last one is shown" if exchange.attempts > 1
                 else "1"),
            Item("Log", "Cut because of its length") if log and log.is_cut else None,
        ),
    ]  # fmt: skip
    return found


def endpoint_check(origin: Origin, exchange: Exchange) -> str:
    if not exchange.connected_ip:
        return "No connection was made, so there is no endpoint to verify"
    if origin.is_name:
        return "The origin is a host name. The address that it led to is shown, but not compared"
    if exchange.result is TechnicalResult.UNEXPECTED_ENDPOINT:
        return "Another endpoint than the configured origin answered"
    if same_address(exchange.connected_ip, origin.address):
        return "The connection went to the configured origin"
    return "The connection went to another address than the configured origin"


def _body(exchange: Exchange, log: LogPart | None) -> str:
    if not exchange.has_response:
        return "No response"
    text = log.get(STDOUT_BODY) if log else ""
    return text or f"{exchange.body_bytes:,} bytes received. The content is not stored"


def _tls(exchange: Exchange, log: LogPart | None, waiting: str) -> list[Item | None]:
    items: list[Item | None] = [Item("Verification", exchange.tls.value)]
    if exchange.tls is TlsState.UNUSED:
        return items
    lines = log.certificate if log else []
    none = "Not reported by curl on this computer" if log and log.sections else waiting
    items.append(Item("Certificate", "\n".join(lines) or none))
    if log and log.tls:
        items.append(Item("Messages of curl", "\n".join(log.tls), True))
    return items


# -- the application -------------------------------------------------------------------------------


def inspection_name(loaded: Loaded) -> str:
    inspection = loaded.inspection
    kind = "Retest" if inspection.kind is InspectionKind.RETEST else "Inspection"
    return f"{kind} of {local_text(inspection.started_at)}"


def application_section(loaded: Loaded, row: AppRow) -> Section:
    target, dns = row.target, row.evidence.dns
    return section(
        "",
        Item("Domain", target.domain, True),
        *provider_items("Expected Provider", [row.expected] if row.expected else [], "None"),
        *provider_items("Detected Provider", row.detected, _none_detected(dns) if dns else "—"),
        route_item(row),
        Item("Configured Origins", configured(target), True),
        Item("Evidence from", inspection_name(loaded)),
    )


def inventory_section(target: Target) -> Section:
    health = f"{target.health} (from the inventory, not tested)" if target.health else ""
    found = (
        Item("URL", target.url(), True),
        Item("Origin host", target.origin_host, True),
        Item("Expected CNAME", target.cname, True),
        Item("Environment", target.environment),
        Item("Owner", target.owner),
        Item("Reported health", health),
        Item("Notes", target.notes),
    )
    return section("Inventory", *(i for i in found if i.value))


def record_items(record: AssessmentRecord) -> list[Item]:
    items = [
        ("Assessment", record.assessment.label if record.assessment else "Automatic result kept"),
        ("Remediation", record.remediation.label if record.remediation else ""),
        ("Remarks", record.remarks),
        ("Evidence", record.evidence),
        ("Recommendation", record.recommendation),
        ("Reviewer", f"{record.reviewer}, {local_text(record.created_at)}"),
    ]
    return [Item(name, value) for name, value in items if value]


def assessment_section(row: AppRow, origin: OriginRow) -> Section:
    several = len(row.origins) > 1
    reviewed = row.manual or origin.manual
    return section(
        "Assessment",
        Item("Origin", origin.label, True) if several else None,
        Item("Automatic", origin.automatic.label),
        Item("Reason", origin.reason),
        Item("This origin", origin.final.label) if several else None,
        *(record_items(reviewed) if reviewed else [Item("Manual", "Not reviewed yet")]),
        Item("Application", row.final.label),
        Item("Combined Result", row.combined.label),
        Item("Basis", row.combined_reason),
    )
