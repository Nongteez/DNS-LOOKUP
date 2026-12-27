"""Side panel with everything known about one result."""

from __future__ import annotations

from collections.abc import Sequence

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QVBoxLayout,
    QWidget,
)

from dns_inspector.analysis.providers import ProviderMatch
from dns_inspector.core.clock import local_text
from dns_inspector.models.analysis_result import (
    AnalysisResult,
    AnalysisStatus,
    EvidenceKind,
    RuleMatch,
)
from dns_inspector.models.lookup_result import LookupResult
from dns_inspector.models.resolver import DnsTarget
from dns_inspector.ui.components.basic import Button, IconLabel, label, line, scroll
from dns_inspector.ui.components.facts import Fact, ValueText, add_facts, fact_grid
from dns_inspector.ui.components.provider_logo import LogoImages, ProviderLogo
from dns_inspector.ui.components.raw_output import RawOutput
from dns_inspector.ui.status_style import ANALYSIS_STYLE, LOOKUP_STYLE
from dns_inspector.ui.themes.tokens import Space

_TOP = Qt.AlignmentFlag.AlignTop


class ResultDetails(QFrame):
    closed = Signal()
    copied = Signal(str)
    target_chosen = Signal(int)  # index of the resolver in the inspection

    def __init__(self, images: LogoImages) -> None:
        super().__init__()
        self._images = images
        self.providers: list[ProviderMatch] = []
        self.setProperty("surface", "details")
        self.setMinimumWidth(320)
        self.result: LookupResult | None = None
        self.analysis: AnalysisResult | None = None
        self._targets: list[DnsTarget] = []
        outer = QVBoxLayout(self)
        outer.setContentsMargins(Space.LG, Space.MD, Space.SM, Space.LG)
        outer.setSpacing(Space.SM)
        top = self._top = QHBoxLayout()
        self._icon = IconLabel("clock", "text_muted")
        top.addWidget(self._icon)
        self._status = label("", "strong")
        top.addWidget(self._status)
        top.addStretch()
        top.addWidget(
            Button(
                icon="x", variant="ghost", tooltip="Close details (Esc)", on_click=self.closed.emit
            )
        )
        outer.addLayout(top)
        self._domain = ValueText("", "section", "Domain")
        outer.addWidget(self._domain)
        self.target = QComboBox()
        self.target.setAccessibleName("DNS resolver of this result")
        self.target.activated.connect(self.target_chosen)
        self.target.hide()
        outer.addWidget(self.target)
        self._body = QWidget()
        self._content = QVBoxLayout(self._body)
        self._content.setContentsMargins(0, 0, Space.SM, 0)
        self._content.setSpacing(Space.SM)
        self._facts = QWidget()
        self._content.addWidget(self._facts)
        self._sections = QVBoxLayout()  # what a view adds; empty in most of them
        self._sections.setSpacing(Space.SM)
        self._content.addLayout(self._sections)
        self._content.addWidget(line())
        self._output = RawOutput()
        self._output.copied.connect(self.copied)
        self.raw, self.copy_raw = self._output.edit, self._output.copy_button
        self._content.addWidget(self._output, 1)
        outer.addWidget(scroll(self._body), 1)

    def add_section(self, widget: QWidget, mark: QWidget) -> None:
        """Show more about a result above the raw output, and a mark beside its status."""
        self._top.insertSpacing(2, Space.MD)
        self._top.insertWidget(3, mark)
        self._sections.addWidget(line())
        self._sections.addWidget(widget)

    def set_targets(self, targets: Sequence[DnsTarget]) -> None:
        """Offer a choice of resolvers when an inspection compared several."""
        self._targets = list(targets)
        self.target.clear()
        self.target.addItems([t.label for t in targets])
        self.target.setVisible(len(targets) > 1)

    def show_result(
        self,
        result: LookupResult,
        analysis: AnalysisResult | None = None,
        providers: Sequence[ProviderMatch] = (),
    ) -> None:
        """Show a DNS answer, and what an analysis says about it when there is one."""
        shown = (self.result, self.analysis, self.providers)
        if (result, analysis, list(providers)) == shown:
            return
        self.result, self.analysis, self.providers = result, analysis, list(providers)
        if analysis:
            self._icon.set_icon(*ANALYSIS_STYLE[analysis.status])
            self._status.setText(analysis.status.label)
        else:
            self._icon.set_icon(*LOOKUP_STYLE[result.state])
            self._status.setText(result.dns_status.label)
        self._domain.setText(result.domain)
        if result.target in self._targets:
            self.target.setCurrentIndex(self._targets.index(result.target))
        self._replace_facts(result, analysis)
        self._output.show_result(result)

    def _replace_facts(self, result: LookupResult, analysis: AnalysisResult | None) -> None:
        facts = QWidget()
        grid = fact_grid()
        facts.setLayout(grid)
        row = 0

        def fact(name: str, value: str, *, mono: bool = False) -> None:
            nonlocal row
            row = add_facts(grid, row, [Fact(name, value, mono)])

        if analysis:
            for provider in self.providers:
                grid.addWidget(self._provider_block(provider), row, 0, 1, 2)
                row += 1
            if analysis.message:
                fact("Analysis", analysis.message)
            for index, match in enumerate(analysis.matches):
                grid.addWidget(label("" if index else "Compared", "muted"), row, 0, _TOP)
                grid.addWidget(self._match_row(match), row, 1)
                row += 1
            grid.addWidget(line(), row, 0, 1, 2)
            row += 1
        if result.message:
            fact("Note", result.message)
        fact("Resolved IP", "\n".join(result.ips) or "None", mono=bool(result.ips))
        if result.cname_chain:
            fact("CNAME chain", "\n→ ".join(result.cname_chain), mono=True)
        fact("DNS status", result.dns_status.label)
        server = "\n".join(x for x in (result.server_ip, result.server_name) if x)
        fact("Requested resolver", result.target.label)
        fact("Reported server", server or "Not reported")
        if result.original != result.domain:
            fact("Original input", result.original)
        if result.occurrence > 1:
            fact("Occurrence", f"{result.occurrence} (the domain is in the list more than once)")
        if result.timestamp:
            fact("Looked up", local_text(result.timestamp))
            fact("Duration", f"{result.duration_ms} ms")
            fact("Retries", str(result.retry_count))
            code = "None" if result.exit_code is None else str(result.exit_code)
            fact("Exit code", code)
        self._content.replaceWidget(self._facts, facts)
        self._facts.deleteLater()
        self._facts = facts

    def _provider_block(self, provider: ProviderMatch) -> QWidget:
        widget = QWidget()
        layout = QHBoxLayout(widget)
        layout.setContentsMargins(0, 0, 0, Space.SM)
        layout.setSpacing(Space.MD)
        logo = ProviderLogo(self._images)
        logo.show_logo(provider.provider_id, provider.logo, provider.name)
        layout.addWidget(logo, 0, _TOP)
        column = QVBoxLayout()
        column.setSpacing(Space.XS)
        column.addWidget(ValueText(provider.name, "strong", "Provider"))
        facts = [Fact("Reference profile", "\n".join(provider.references))]
        if provider.services:
            facts.append(Fact("Matched service", "\n".join(provider.services)))
        for kind, name, rule in (
            (EvidenceKind.CNAME, "Matched CNAME", "Matching rule"),
            (EvidenceKind.IP, "Matched IP", "Matched range"),
        ):
            found = [m for m in provider.evidence if m.kind is kind]
            if found:
                facts.append(Fact(name, "\n".join(dict.fromkeys(m.value for m in found)), True))
                facts.append(
                    Fact(rule, "\n".join(dict.fromkeys(m.rule or "" for m in found)), True)
                )
        if provider.sources:
            facts.append(Fact("Reference source", "\n".join(provider.sources)))
        grid = fact_grid()
        add_facts(grid, 0, facts)
        column.addLayout(grid)
        layout.addLayout(column, 1)
        return widget

    @staticmethod
    def _match_row(match: RuleMatch) -> QWidget:
        widget = QWidget()
        layout = QHBoxLayout(widget)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(Space.SM)
        style = ANALYSIS_STYLE[AnalysisStatus.MATCHED]
        if match.rule is None:
            style = ("circle-minus", "text_muted")
        layout.addWidget(IconLabel(*style), 0, _TOP)
        text = QVBoxLayout()
        text.setSpacing(0)
        text.addWidget(ValueText(match.value, "mono", "Compared value"))
        where = f"matches {match.text}" if match.rule else "No matching rule"
        text.addWidget(ValueText(where, "caption", "Rule"))
        layout.addLayout(text, 1)
        return widget
