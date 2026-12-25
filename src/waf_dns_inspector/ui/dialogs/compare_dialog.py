"""Differences between two inspections of one profile."""

from __future__ import annotations

from PySide6.QtWidgets import QComboBox, QHBoxLayout, QWidget

from waf_dns_inspector.core.clock import local_text
from waf_dns_inspector.models.lookup_result import LookupResult, WafStatus
from waf_dns_inspector.services.history_service import Change, Comparison, DomainChange
from waf_dns_inspector.ui.components.basic import Banner, label
from waf_dns_inspector.ui.components.table import DataTable
from waf_dns_inspector.ui.dialogs.base import Dialog
from waf_dns_inspector.ui.status_style import WAF_STYLE
from waf_dns_inspector.ui.table_models.list_model import ListColumn, ListModel


def _status(result: LookupResult | None, *, dns: bool = False) -> str:
    if not result:
        return "—"
    return result.dns_status.label if dns else result.waf_status.label


def transition(row: DomainChange) -> str:
    if Change.STATUS in row.changes:
        dns = any(r and r.waf_status is WafStatus.NOT_EVALUATED for r in (row.old, row.new))
        return f"{_status(row.old, dns=dns)} → {_status(row.new, dns=dns)}"
    return _status(row.new or row.old)


def _transition_token(row: DomainChange) -> str:
    """Colour a changed status by where it ended up."""
    if row.new and Change.STATUS in row.changes:
        return WAF_STYLE[row.new.outcome][1]
    return "text_secondary"


def _transition_icon(row: DomainChange) -> tuple[str, str] | None:
    result = row.new or row.old
    return WAF_STYLE[result.outcome] if result else None


def _ips(result: LookupResult | None) -> str:
    return ", ".join(m.ip for m in result.ips) if result else ""


def _detail(row: DomainChange) -> str:
    """Before and after for whatever else changed."""
    parts = []
    old, new = row.old, row.new
    if old and new:
        if Change.CNAME in row.changes:
            parts.append(f"CNAME: {old.cname_text or 'none'} → {new.cname_text or 'none'}")
        if Change.SUBNETS in row.changes:
            before = ", ".join(old.matched_subnets) or "none"
            parts.append(f"Subnet: {before} → {', '.join(new.matched_subnets) or 'none'}")
    return "; ".join(parts)


_COLUMNS: list[ListColumn[DomainChange]] = [
    ListColumn("Domain", 210, lambda r: r.domain),
    ListColumn("Status", 220, transition, _transition_icon, _transition_token),
    ListColumn("What changed", 250, lambda r: ", ".join(r.changes), token=lambda _: "text"),
    ListColumn("IP before", 150, lambda r: _ips(r.old), token=lambda _: "text_secondary"),
    ListColumn("IP after", 150, lambda r: _ips(r.new), token=lambda _: "text_secondary"),
    ListColumn("Details", 320, _detail, token=lambda _: "text_secondary"),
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
        if comparison.evaluation_differs:
            self.body.addWidget(
                Banner(
                    "warning",
                    "One of the inspections had no WAF subnets, so only the DNS answers are "
                    "compared.",
                )
            )
        elif comparison.subnets_differ:
            self.body.addWidget(
                Banner(
                    "warning",
                    "The two inspections used different WAF subnets, so a status can change "
                    "even when DNS did not.",
                )
            )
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
        lost = sum(
            bool(r.old and r.new)
            and r.old.waf_status is WafStatus.MATCHED
            and r.new.waf_status in (WafStatus.NOT_MATCHED, WafStatus.MIXED)
            for r in comparison.rows
        )
        text = f"{len(comparison.rows)} changed, {comparison.unchanged} unchanged"
        if comparison.not_comparable:
            text += f", {comparison.not_comparable} without an answer in both"
        if lost:
            text += f". {lost} no longer fully matched"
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
