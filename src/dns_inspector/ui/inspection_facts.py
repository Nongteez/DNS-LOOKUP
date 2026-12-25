"""What the details of an inspection say. Values that were not recorded are named as such."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime

from dns_inspector.core.clock import duration_text, local_text, plural
from dns_inspector.models.inspection import InspectionSession, SessionStatus
from dns_inspector.models.lookup_result import LookupResult, LookupState
from dns_inspector.models.resolver import DnsTarget
from dns_inspector.ui.components.facts import Fact, FactGroup


def inspection_facts(
    session: InspectionSession, results: Sequence[LookupResult]
) -> list[FactGroup]:
    live = session.status is SessionStatus.RUNNING
    targets = session.dns.targets
    facts = [
        Fact("Inspection status", session.status.label),
        Fact("Started", local_text(session.started_at)),
        Fact("Completed" if session.status is SessionStatus.COMPLETED else "Ended", _end(session)),
        Fact("Execution duration", _duration(session)),
        Fact("Domains", _domains(session, results)),
    ]
    if cancelled := sum(r.state is LookupState.CANCELLED for r in results):
        facts.append(Fact("Cancelled lookups", f"{cancelled:,}"))
    if session.parent_id:
        facts.append(Fact("Retry of", session.parent_id, mono=True))
    facts.append(Fact("Inspection ID", session.id, mono=True))
    compares = session.dns.is_compare
    addresses = [t.server or "Set by the operating system" for t in targets]
    names = list(dict.fromkeys(t.name for t in targets))
    if compares:
        addresses = [f"{t.name}: {a}" for t, a in zip(targets, addresses, strict=True)]
    dns = [
        Fact("Resolver mode", "Compare resolvers" if compares else "Single resolver"),
        Fact("Requested resolver", "\n".join(names)),
        Fact("Requested server", "\n".join(addresses)),
        Fact("Reported server", _reported(targets, results, compares=compares, live=live)),
    ]
    return [FactGroup("Inspection", facts), FactGroup("DNS servers", dns)]


def _end(session: InspectionSession) -> str:
    if session.status is SessionStatus.RUNNING:
        return "Still running"
    return local_text(session.ended_at, "Not recorded")


def _duration(session: InspectionSession) -> str:
    if session.status is SessionStatus.RUNNING:
        return "Still running"
    if not session.ended_at:
        return "Not recorded"
    start, end = map(datetime.fromisoformat, (session.started_at, session.ended_at))
    seconds = (end - start).total_seconds()
    return duration_text(seconds) if seconds >= 1 else "Less than 1s"


def _domains(session: InspectionSession, results: Sequence[LookupResult]) -> str:
    servers = len(session.dns.targets)
    text = f"{len(results) // max(1, servers):,}"
    if session.dns.is_compare:
        text += f", {plural(servers, 'DNS server')} each"
    repeated = sum(d.is_duplicate for d in session.domains)
    if repeated and not session.settings.remove_duplicates:
        text += f", including {plural(repeated, 'duplicate')}"
    if skipped := sum(d.domain is None for d in session.domains):
        text += f" ({plural(skipped, 'invalid line')} skipped)"
    return text


def _reported(
    targets: Sequence[DnsTarget], results: Sequence[LookupResult], *, compares: bool, live: bool
) -> str:
    """What nslookup printed as its server, which can differ from the one that was asked."""
    missing = "Not known yet" if live else "Not reported"
    lines = []
    for target in targets:
        seen = dict.fromkeys(
            "  ".join(x for x in (r.server_ip, r.server_name) if x)
            for r in results
            if r.server_ip and r.target == target
        )
        found = list(seen) or [missing]
        lines += [f"{target.name}: {x}" for x in found] if compares else found
    return "\n".join(lines)
