"""Differences between two inspections, or two analyses, of one profile."""

from __future__ import annotations

from PySide6.QtWidgets import QComboBox, QHBoxLayout, QWidget

from waf_dns_inspector.analysis.registry import module_name
from waf_dns_inspector.core.clock import local_text
from waf_dns_inspector.models.analysis_result import AnalysisRow, AnalysisStatus
from waf_dns_inspector.models.lookup_result import LookupResult
from waf_dns_inspector.services.analysis_service import AnalysisChange, AnalysisComparison
from waf_dns_inspector.services.history_service import Change, Comparison, DomainChange
from waf_dns_inspector.ui.components.basic import Banner, label
from waf_dns_inspector.ui.components.table import DataTable
from waf_dns_inspector.ui.dialogs.base import Dialog
from waf_dns_inspector.ui.status_style import ANALYSIS_STYLE, LOOKUP_STYLE
from waf_dns_inspector.ui.table_models.list_model import ListColumn, ListModel


def transition(row: DomainChange) -> str:
    old, new = (r.dns_status.label if r else "—" for r in (row.old, row.new))
    if Change.STATUS in row.changes:
        return f"{old} → {new}"
    return new if row.new else old


def _transition_token(row: DomainChange) -> str:
    """Colour a changed status by where it ended up."""
    if row.new and Change.STATUS in row.changes:
        return LOOKUP_STYLE[row.new.state][1]
    return "text_secondary"


def _transition_icon(row: DomainChange) -> tuple[str, str] | None:
    result = row.new or row.old
    return LOOKUP_STYLE[result.state] if result else None


def _ips(result: LookupResult | None) -> str:
    return ", ".join(result.ips) if result else ""


def _cname(row: DomainChange) -> str:
    if row.old and row.new and Change.CNAME in row.changes:
        return f"{row.old.cname_text or 'none'} → {row.new.cname_text or 'none'}"
    return ""


_COLUMNS: list[ListColumn[DomainChange]] = [
    ListColumn("Domain", 210, lambda r: r.domain),
    ListColumn("DNS status", 220, transition, _transition_icon, _transition_token),
    ListColumn("What changed", 250, lambda r: ", ".join(r.changes), token=lambda _: "text"),
    ListColumn("IP before", 150, lambda r: _ips(r.old), token=lambda _: "text_secondary"),
    ListColumn("IP after", 150, lambda r: _ips(r.new), token=lambda _: "text_secondary"),
    ListColumn("CNAME", 320, _cname, token=lambda _: "text_secondary"),
]


_RESOLVER: ListColumn[DomainChange] = ListColumn(
    "DNS server", 170, lambda r: r.target.label if r.target else "", token=lambda _: "text"
)


class CompareDialog(Dialog):
    def __init__(self, parent: QWidget | None, comparison: Comparison) -> None:
        older, newer = comparison.older, comparison.newer
        super().__init__(
            parent,
            "Compare inspections",
            f"{newer.profile_name}: {local_text(older.started_at)} → "
            f"{local_text(newer.started_at)}",
            width=980,
        )
        self.resize(1100, 620)
        self._rows = comparison.rows
        if comparison.resolvers_differ:
            several = older.dns.is_compare or newer.dns.is_compare
            self.body.addWidget(
                Banner(
                    "warning",
                    "The two inspections used different DNS resolvers. "
                    + (
                        "Only the resolvers that both used are compared."
                        if several
                        else "A change can come from the resolver instead of the domain."
                    ),
                )
            )
        bar = QHBoxLayout()
        text = f"{len(comparison.rows)} changed, {comparison.unchanged} unchanged"
        if comparison.not_comparable:
            text += f", {comparison.not_comparable} without an answer in both"
        self.summary = label(text, "secondary")
        bar.addWidget(self.summary)
        bar.addStretch()
        self.filter = QComboBox()
        self.filter.setAccessibleName("Show changes")
        self.filter.addItem("All changes")
        self.filter.addItems([c.value for c in Change])
        self.filter.currentTextChanged.connect(self._apply_filter)
        bar.addWidget(self.filter)
        self.body.addLayout(bar)
        columns = list(_COLUMNS)
        if any(r.target for r in comparison.rows):
            columns.insert(1, _RESOLVER)
        self.model: ListModel[DomainChange] = ListModel(columns)
        self.model.set_rows(self._rows)
        table = DataTable(self.model, "Changes between inspections", multi=False)
        for index, column in enumerate(columns):
            table.setColumnWidth(index, column.width)
        table.horizontalHeader().setStretchLastSection(True)
        self.body.addWidget(table, 1)
        self.add_button("Close", "primary", default=True)

    def _apply_filter(self, text: str) -> None:
        self.model.set_rows([r for r in self._rows if text == "All changes" or text in r.changes])


def _analysis_status(row: AnalysisRow | None) -> str:
    return row.analysis.status.label if row else "—"


def _analysis_transition(change: AnalysisChange) -> str:
    old, new = _analysis_status(change.old), _analysis_status(change.new)
    return new if old == new else f"{old} → {new}"


def _rules(row: AnalysisRow | None) -> str:
    return ", ".join(row.analysis.matched_rules) if row else ""


def _addresses(row: AnalysisRow | None) -> str:
    return ", ".join(row.lookup.ips) if row else ""


def _analysis_style(change: AnalysisChange) -> tuple[str, str] | None:
    row = change.new or change.old
    return ANALYSIS_STYLE[row.analysis.status] if row else None


_ANALYSIS_COLUMNS: list[ListColumn[AnalysisChange]] = [
    ListColumn("Domain", 200, lambda c: c.domain),
    ListColumn("DNS server", 160, lambda c: c.resolver, token=lambda _: "text_secondary"),
    ListColumn(
        "Status",
        230,
        _analysis_transition,
        _analysis_style,
        lambda c: ANALYSIS_STYLE[c.new.analysis.status][1] if c.new else "text_secondary",
    ),
    ListColumn("Rule before", 150, lambda c: _rules(c.old), token=lambda _: "text_secondary"),
    ListColumn("Rule after", 150, lambda c: _rules(c.new), token=lambda _: "text_secondary"),
    ListColumn("IP before", 150, lambda c: _addresses(c.old), token=lambda _: "text_secondary"),
    ListColumn("IP after", 150, lambda c: _addresses(c.new), token=lambda _: "text_secondary"),
]


class AnalysisCompareDialog(Dialog):
    def __init__(self, parent: QWidget | None, comparison: AnalysisComparison) -> None:
        older, newer = comparison.older, comparison.newer
        super().__init__(
            parent,
            f"Compare analyses: {module_name(newer.module_id)}",
            f"{older.config_name}, {local_text(older.created_at)} → "
            f"{newer.config_name}, {local_text(newer.created_at)}",
            width=980,
        )
        self.resize(1100, 620)
        reasons = [
            text
            for differs, text in (
                (comparison.rules_differ, "different rules"),
                (comparison.lookups_differ, "different DNS inspections"),
            )
            if differs
        ]
        if reasons:
            self.body.addWidget(Banner("info", f"The two analyses used {' and '.join(reasons)}."))
        lost = sum(
            bool(c.old and c.new)
            and c.old.analysis.status is AnalysisStatus.MATCHED
            and c.new.analysis.status is not AnalysisStatus.MATCHED
            for c in comparison.rows
        )
        text = f"{len(comparison.rows)} changed, {comparison.unchanged} unchanged"
        if lost:
            text += f". {lost} no longer fully matched"
        self.summary = label(text, "secondary")
        self.body.addWidget(self.summary)
        columns = [
            c
            for c in _ANALYSIS_COLUMNS
            if c.title != "DNS server" or any(r.resolver for r in comparison.rows)
        ]
        self.model: ListModel[AnalysisChange] = ListModel(columns)
        self.model.set_rows(comparison.rows)
        table = DataTable(self.model, "Changes between analyses", multi=False)
        for index, column in enumerate(columns):
            table.setColumnWidth(index, column.width)
        table.horizontalHeader().setStretchLastSection(True)
        self.body.addWidget(table, 1)
        self.add_button("Close", "primary", default=True)
