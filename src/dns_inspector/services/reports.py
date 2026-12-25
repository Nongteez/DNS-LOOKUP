"""Collect the content of a report. `export_service` writes it in every format."""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field

from dns_inspector.analysis.base_analyzer import RuleAnalyzer
from dns_inspector.analysis.dns_comparison import (
    DomainComparison,
    ResolverComparison,
    compare_resolvers,
)
from dns_inspector.analysis.provider_statistics import (
    DomainStatistics,
    domain_statistics,
    is_not_used,
)
from dns_inspector.analysis.providers import NOT_USED, find_providers
from dns_inspector.analysis.registry import rule_module
from dns_inspector.analysis.side_by_side import (
    ComparisonStatus,
    DnsComparison,
    Record,
    ResolverInfo,
    SideBySide,
    absent_text,
    record_values,
)
from dns_inspector.core.clock import local_text
from dns_inspector.core.validators import split_lines
from dns_inspector.models.analysis_result import (
    AnalysisResult,
    AnalysisRow,
    AnalysisSession,
    RuleMatch,
)
from dns_inspector.models.inspection import InspectionSession, Summary
from dns_inspector.models.lookup_result import LookupResult

DNS_NOTE = "This report shows what the DNS servers answered. It contains no analysis."


@dataclass(frozen=True, slots=True)
class Column:
    title: str
    width: int
    is_status: bool = False


@dataclass(slots=True)
class Table:
    title: str
    columns: list[Column]
    rows: list[list[object]]
    is_lookups: bool = False  # the text format shows these together with the raw output


@dataclass(slots=True)
class Report:
    title: str
    file_kind: str
    profile_name: str
    facts: list[tuple[str, object]]
    tables: list[Table]
    csv: Table
    notes: list[str]
    raw: list[LookupResult] = field(default_factory=list)


@dataclass(frozen=True, slots=True)
class AnalysisData:
    session: AnalysisSession
    rows: list[AnalysisRow]


type _Field[T] = tuple[str, int, Callable[[T], object]]

_IDENTITY: tuple[_Field[LookupResult], ...] = (
    ("No.", 6, lambda r: r.position + 1),
    ("Domain", 40, lambda r: r.domain),
)
_SERVER: tuple[_Field[LookupResult], ...] = (
    ("DNS Provider", 20, lambda r: r.resolver),
    ("Requested DNS Server", 22, lambda r: r.requested_text),
)
LOOKUP_FIELDS: tuple[_Field[LookupResult], ...] = (
    *_IDENTITY,
    ("Original Input", 40, lambda r: r.original),
    *_SERVER,
    ("DNS Status", 18, lambda r: r.dns_status.label),
    ("Resolved IPv4", 22, lambda r: "\n".join(r.ipv4)),
    ("Resolved IPv6", 34, lambda r: "\n".join(r.ipv6)),
    ("CNAME Chain", 44, lambda r: "\n".join(r.cname_chain[1:])),
    ("Reported Server Name", 26, lambda r: r.server_name),
    ("Reported Server IP", 20, lambda r: r.server_ip),
    ("Duration (ms)", 14, lambda r: r.duration_ms),
    ("Retries", 9, lambda r: r.retry_count),
    ("Exit Code", 10, lambda r: "" if r.exit_code is None else r.exit_code),
    ("Timestamp", 20, lambda r: local_text(r.timestamp, "")),
    ("Message", 48, lambda r: r.message),
)


def dns_report(
    session: InspectionSession, results: Sequence[LookupResult], scope: str = "All results"
) -> Report:
    table = _lookup_table(results)
    return Report(
        "DNS RESULTS",
        "DNS_Report",
        session.profile_name,
        [*_inspection_facts(session, results, scope), *_dns_counts(results)],
        [table],
        _with_constants(table, [("Inspection Date", local_text(session.started_at))]),
        [DNS_NOTE],
        list(results),
    )


def analysis_report(
    session: InspectionSession, data: AnalysisData, scope: str = "All results"
) -> Report:
    module = rule_module(data.session.module_id)
    table = _analysis_table(module, data)
    lookups = [row.lookup for row in data.rows]
    statistics = _statistics(module, data)
    counts = (
        statistics.counts
        if statistics
        else AnalysisSession.count_all(row.analysis for row in data.rows)
    )
    breakdown = [_breakdown_table(statistics)] if statistics else []
    constants = [
        ("Analysis Module", module.name),
        ("Reference Configuration", data.session.title),
        ("Inspection Date", local_text(session.started_at)),
        ("Analysis Date", local_text(data.session.created_at)),
    ]
    return Report(
        f"{module.name.upper()} ANALYSIS",
        f"{module.name.removesuffix(' Analysis').replace(' ', '_')}_Analysis",
        session.profile_name,
        [
            *constants[:2],
            constants[3],
            *_inspection_facts(session, lookups, scope),
            *((f"{s.label} Count", counts.get(s.value, 0)) for s in module.statuses),
            *([("Provider Breakdown", _breakdown_text(statistics))] if statistics else []),
        ],
        [table, *breakdown, _rules_table([data])],
        _with_constants(table, constants),
        [module.note],
    )


def comparison_report(
    session: InspectionSession, rows: Sequence[DomainComparison], scope: str = "All results"
) -> Report:
    table = _comparison_table(session, rows)
    lookups = [r for row in rows for r in row.results if r]
    return Report(
        "DNS RESOLVER COMPARISON",
        "Resolver_Comparison",
        session.profile_name,
        [
            ("Analysis Module", ResolverComparison.name),
            *_inspection_facts(session, lookups, scope),
            _difference_count(rows),
        ],
        [table],
        _with_constants(
            table,
            [
                ("Analysis Module", ResolverComparison.name),
                ("Inspection Date", local_text(session.started_at)),
            ],
        ),
        [ResolverComparison.note],
    )


def side_by_side_report(
    session: InspectionSession,
    rows: Sequence[SideBySide],
    resolvers: Sequence[ResolverInfo],
    scope: str = "All results",
) -> Report:
    table = _side_by_side_table(rows, resolvers)
    lookups = [r for row in rows for r in row.results if r]
    counts = Counter(row.status for row in rows)
    servers = Table(
        "DNS Resolvers",
        [
            Column("Resolver", 26),
            Column("Configured Address", 28),
            Column("Reported DNS Server", 40),
            Column("Type", 28),
        ],
        [[i.target.name, i.configured, "\n".join(i.reported), i.kind] for i in resolvers],
    )
    return Report(
        "DNS COMPARISON",
        "DNS_Comparison",
        session.profile_name,
        [
            ("Inspection ID", session.id),
            *_inspection_facts(session, lookups, scope),
            # The user can compare fewer resolvers than the inspection asked.
            ("Compared Resolvers", "\n".join(i.target.label for i in resolvers)),
            *((f"{s} Count", counts[s]) for s in ComparisonStatus),
        ],
        [table, servers],
        _with_constants(
            table,
            [
                ("Profile Name", session.profile_name),
                ("Inspection ID", session.id),
                ("Inspection Date", local_text(session.started_at)),
                ("Inspection Status", session.status.label),
            ],
        ),
        [DnsComparison.note],
    )


def combined_report(
    session: InspectionSession,
    results: Sequence[LookupResult],
    analyses: Sequence[AnalysisData],
) -> Report:
    """DNS results, the given analyses and the resolver comparison in one report."""
    lookups = _lookup_table(results)
    facts = [*_inspection_facts(session, results, "All results"), *_dns_counts(results)]
    tables, notes, extra = [lookups], [], []
    for data in analyses:
        module = rule_module(data.session.module_id)
        tables.append(_analysis_table(module, data))
        notes.append(f"{module.name}: {module.note}")
        when = local_text(data.session.created_at)
        statistics = _statistics(module, data)
        found = statistics.counts if statistics else data.session.counts
        counts = "\n".join(f"{s.label}: {found.get(s.value, 0)}" for s in module.statuses)
        facts += [
            (f"{module.name} Configuration", data.session.title),
            (f"{module.name} Analysis Date", when),
            (f"{module.name} Result", counts),
        ]
        if statistics:
            facts.append((f"{module.name} Provider Breakdown", _breakdown_text(statistics)))
            tables.append(_breakdown_table(statistics))
        by_position = {row.lookup.position: row for row in data.rows}
        extra.append((module, data.session, when, by_position))
    if session.dns.is_compare:
        rows = compare_resolvers(results, session.dns.targets)
        tables.append(_comparison_table(session, rows))
        facts.append(_difference_count(rows))
        notes.append(f"{ResolverComparison.name}: {ResolverComparison.note}")
    if analyses:
        tables.append(_rules_table(analyses))
    flat = _with_constants(lookups, [("Inspection Date", local_text(session.started_at))])
    for module, analysis, when, by_position in extra:
        titles = ["Status", "Matched Rule", "Configuration", "Analysis Date"]
        if module.provider_ids:
            titles.append("Matched Provider")
        flat.columns += [Column(f"{module.name}: {title}", 24) for title in titles]
        for result, row in zip(results, flat.rows, strict=True):
            found = by_position.get(result.position)
            row += [
                found.analysis.status.label if found else "",
                "\n".join(found.analysis.matched_rules) if found else "",
                analysis.title,
                when,
            ]
            if module.provider_ids:
                row.append(_provider_names(module, analysis, found) if found else "")
    return Report(
        "COMBINED INSPECTION REPORT",
        "Combined_Report",
        session.profile_name,
        facts,
        tables,
        flat,
        notes or [DNS_NOTE],
        list(results),
    )


def _inspection_facts(
    session: InspectionSession, results: Sequence[LookupResult], scope: str
) -> list[tuple[str, object]]:
    servers = dict.fromkeys(r.server_ip for r in results if r.server_ip)
    return [
        ("Profile Name", session.profile_name),
        ("Inspection Date", local_text(session.started_at)),
        ("Inspection Status", session.status.label),
        ("Scope", scope),
        ("DNS Configuration", session.dns.describe()),
        ("Reported DNS Server", "\n".join(servers) or "Not reported"),
        ("Total Domains", len({r.domain_label for r in results})),
        ("Total Lookups", len(results)),
    ]


def _dns_counts(results: Sequence[LookupResult]) -> list[tuple[str, object]]:
    summary = Summary.of(results)
    return [
        ("Resolved Count", summary.resolved),
        ("Unresolved Count", summary.unresolved),
        ("Error Count", summary.error),
        ("Cancelled Count", summary.cancelled),
    ]


def _difference_count(rows: Sequence[DomainComparison]) -> tuple[str, object]:
    different = sum(bool(row.differences) for row in rows)
    return "Domains with Differences", f"{different} of {len(rows)}"


def _lookup_table(results: Sequence[LookupResult]) -> Table:
    return Table(
        "DNS Results",
        [Column(name, width, name == "DNS Status") for name, width, _ in LOOKUP_FIELDS],
        [[value(r) for _, _, value in LOOKUP_FIELDS] for r in results],
        is_lookups=True,
    )


def _provider_names(module: RuleAnalyzer, session: AnalysisSession, row: AnalysisRow) -> str:
    if is_not_used(module, session, row):
        return NOT_USED
    return "\n".join(p.name for p in find_providers(module, session, row.analysis))


def _statistics(module: RuleAnalyzer, data: AnalysisData) -> DomainStatistics | None:
    return domain_statistics(module, data.session, data.rows) if module.by_provider else None


def _breakdown_text(statistics: DomainStatistics) -> str:
    return "\n".join(f"{p.name}: {p.domains} ({p.share})" for p in statistics.providers)


def _breakdown_table(statistics: DomainStatistics) -> Table:
    names = (("Provider", 34), ("Matched Domains", 18), ("Share of Domains", 18))
    rows: list[list[object]] = [[p.name, p.domains, p.share] for p in statistics.providers]
    return Table("Provider Breakdown", [Column(*name) for name in names], rows)


def _match_details(module: RuleAnalyzer, session: AnalysisSession, found: AnalysisResult) -> str:
    """With several references, every match says which one it belongs to."""
    marked = module.by_provider or bool(session.more)
    names = {r.id: r.name for r in session.more}

    def line(match: RuleMatch) -> str:
        text = f"{match.value} -> {match.text}"
        if marked and match.rule is not None:
            text += f" [{names.get(match.reference, session.config_name)}]"
        return text

    return "\n".join(map(line, found.matches))


def _analysis_table(module: RuleAnalyzer, data: AnalysisData) -> Table:
    session, rows = data.session, data.rows
    fields: list[_Field[AnalysisRow]] = [
        (name, width, lambda row, get=get: get(row.lookup))
        for name, width, get in (*_IDENTITY, *_SERVER)
    ]
    if module.provider_ids:
        fields.append(("Matched Provider", 20, lambda row: _provider_names(module, session, row)))
    fields += [
        ("Analysis Status", 20, lambda row: row.analysis.status.label),
        ("DNS Status", 18, lambda row: row.lookup.dns_status.label),
        ("Resolved IP Addresses", 34, lambda row: "\n".join(row.lookup.ips)),
    ]
    if module.uses_cname:
        fields.append(("CNAME Chain", 44, lambda row: "\n".join(row.lookup.cname_chain[1:])))
    fields += [
        (module.match_title, 26, lambda row: "\n".join(row.analysis.matched_rules)),
        (
            "Match Details",
            48,
            lambda row: _match_details(module, session, row.analysis),
        ),
        ("Matched IP Count", 12, lambda row: row.analysis.count_ips(matched=True)),
        ("Unmatched IP Count", 12, lambda row: row.analysis.count_ips(matched=False)),
        ("Message", 48, lambda row: row.analysis.message),
    ]
    return Table(
        module.name,
        [Column(name, width, name == "Analysis Status") for name, width, _ in fields],
        [[value(row) for _, _, value in fields] for row in rows],
    )


def _comparison_table(session: InspectionSession, rows: Sequence[DomainComparison]) -> Table:
    """One row per domain and a block of columns per resolver."""
    fields: tuple[_Field[LookupResult], ...] = (
        ("DNS Status", 14, lambda r: r.dns_status.label),
        ("IP Addresses", 24, lambda r: "\n".join(r.ips)),
        ("CNAME", 30, lambda r: "\n".join(r.cname_chain[1:])),
        ("Duration (ms)", 12, lambda r: r.duration_ms),
    )
    columns = [Column("Domain", 40), Column("Differences", 34)]
    columns += [
        Column(f"{t.label}\n{name}", width, name == "DNS Status")
        for t in session.dns.targets
        for name, width, _ in fields
    ]
    # Only when it is needed: the usual report keeps its columns.
    repeated = any(row.occurrence > 1 for row in rows)
    if repeated:
        columns.insert(1, Column("Occurrence", 12))
    cells: list[list[object]] = []
    for row in rows:
        blocks = [value(r) if r else "" for r in row.results for _, _, value in fields]
        number = [row.occurrence] if repeated else []
        cells.append([row.domain, *number, row.text, *blocks])
    return Table(ResolverComparison.name, columns, cells)


def _side_by_side_table(rows: Sequence[SideBySide], resolvers: Sequence[ResolverInfo]) -> Table:
    """The same record of all resolvers in neighbouring columns."""

    def shown(record: Record) -> Callable[[LookupResult | None], object]:
        return lambda r: "\n".join(record_values(r, record)) or absent_text(r, record)

    fields: tuple[_Field[LookupResult | None], ...] = (
        ("DNS Status", 18, shown(Record.STATUS)),
        ("IPv4", 22, shown(Record.IPV4)),
        ("IPv6", 34, shown(Record.IPV6)),
        ("CNAME Chain", 40, shown(Record.CNAME)),
        ("Response Time (ms)", 14, lambda r: r.duration_ms if r and r.timestamp else ""),
        ("Reported Server", 26, lambda r: r.server_ip if r else ""),
        ("Message", 36, lambda r: r.message if r else ""),
    )
    columns = [
        Column("Domain", 40),
        Column("Occurrence", 12),
        Column("Original Input", 36),
        Column("Comparison Status", 20, is_status=True),
        Column("Difference Details", 44),
    ]
    columns += [
        Column(f"{name}\n{info.target.label}", width, name == "DNS Status")
        for name, width, _ in fields
        for info in resolvers
    ]
    cells: list[list[object]] = []
    for row in rows:
        records = [value(r) for _, _, value in fields for r in row.results]
        cells.append(
            [row.domain, row.occurrence, row.original, row.status.value, row.reason, *records]
        )
    return Table(DnsComparison.name, columns, cells)


def _rules_table(analyses: Sequence[AnalysisData]) -> Table:
    """The reference data that was used, as it was entered."""
    rows: list[list[object]] = []
    for data in analyses:
        module = rule_module(data.session.module_id)
        for reference in data.session.all_references:
            for item in module.fields:
                for line in split_lines(reference.values.get(item.key, "")):
                    if line.strip():
                        rows.append([module.name, reference.name, item.label, line.strip()])
    names = (("Analysis Module", 24), ("Configuration", 30), ("Field", 34), ("Value", 60))
    return Table("Reference Rules", [Column(*name) for name in names], rows)


def _with_constants(table: Table, constants: Sequence[tuple[str, object]]) -> Table:
    """A CSV file has no summary, so every row says where it comes from."""
    values = [value for _, value in constants]
    return Table(
        table.title,
        [*table.columns, *(Column(name, 24) for name, _ in constants)],
        [[*row, *values] for row in table.rows],
    )
