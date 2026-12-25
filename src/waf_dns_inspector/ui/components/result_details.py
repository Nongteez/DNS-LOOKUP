"""Side panel with everything known about one result."""

from __future__ import annotations

from collections.abc import Sequence

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QPlainTextEdit,
    QVBoxLayout,
    QWidget,
)

from waf_dns_inspector.core.clock import local_text
from waf_dns_inspector.models.analysis_result import AnalysisResult, AnalysisStatus, RuleMatch
from waf_dns_inspector.models.lookup_result import LookupResult
from waf_dns_inspector.models.resolver import DnsTarget
from waf_dns_inspector.ui.components.basic import Button, IconLabel, label, line, scroll
from waf_dns_inspector.ui.status_style import ANALYSIS_STYLE, LOOKUP_STYLE
from waf_dns_inspector.ui.themes.tokens import Space

_TOP = Qt.AlignmentFlag.AlignTop


class ResultDetails(QFrame):
    closed = Signal()
    copied = Signal(str)
    target_chosen = Signal(int)  # index of the resolver in the inspection

    def __init__(self) -> None:
        super().__init__()
        self.setProperty("surface", "details")
        self.setMinimumWidth(320)
        self.result: LookupResult | None = None
        self.analysis: AnalysisResult | None = None
        self._targets: list[DnsTarget] = []
        outer = QVBoxLayout(self)
        outer.setContentsMargins(Space.LG, Space.MD, Space.SM, Space.LG)
        outer.setSpacing(Space.SM)
        top = QHBoxLayout()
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
        self._domain = label("", "section", wrap=True, selectable=True)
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
        self._content.addWidget(line())
        raw_top = QHBoxLayout()
        raw_top.addWidget(label("Raw nslookup output", "strong"))
        raw_top.addStretch()
        self.copy_raw = Button("Copy Raw Output", "copy", "ghost", on_click=self._copy_raw)
        raw_top.addWidget(self.copy_raw)
        self._content.addLayout(raw_top)
        self.raw = QPlainTextEdit()
        self.raw.setReadOnly(True)
        self.raw.setAccessibleName("Raw nslookup output")
        self.raw.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.raw.setTabChangesFocus(True)
        self.raw.setMinimumHeight(200)
        self._content.addWidget(self.raw, 1)
        outer.addWidget(scroll(self._body), 1)

    def set_targets(self, targets: Sequence[DnsTarget]) -> None:
        """Offer a choice of resolvers when an inspection compared several."""
        self._targets = list(targets)
        self.target.clear()
        self.target.addItems([t.label for t in targets])
        self.target.setVisible(len(targets) > 1)

    def show_result(self, result: LookupResult, analysis: AnalysisResult | None = None) -> None:
        """Show a DNS answer, and what an analysis says about it when there is one."""
        if result == self.result and analysis == self.analysis:
            return
        self.result, self.analysis = result, analysis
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
        raw = result.raw_output
        if self.raw.toPlainText() != raw:
            self.raw.setPlainText(raw)
        waiting = "No output." if result.is_final else "Waiting for the lookup."
        self.raw.setPlaceholderText(waiting)
        self.copy_raw.setEnabled(bool(raw))

    def _replace_facts(self, result: LookupResult, analysis: AnalysisResult | None) -> None:
        facts = QWidget()
        grid = QGridLayout(facts)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(Space.MD)
        grid.setVerticalSpacing(6)
        grid.setColumnStretch(1, 1)
        row = 0

        def fact(name: str, value: str, role: str = "") -> None:
            nonlocal row
            grid.addWidget(label(name, "muted"), row, 0, _TOP)
            grid.addWidget(label(value, role, wrap=True, selectable=True), row, 1, _TOP)
            row += 1

        if analysis:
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
        fact("Resolved IP", "\n".join(result.ips) or "None", "mono" if result.ips else "")
        if result.cname_chain:
            fact("CNAME chain", "\n→ ".join(result.cname_chain), "mono")
        fact("DNS status", result.dns_status.label)
        server = "  ".join(x for x in (result.server_ip, result.server_name) if x)
        fact("Requested resolver", result.target.label)
        fact("Reported server", server or "Not reported")
        if result.original != result.domain:
            fact("Original input", result.original)
        if result.timestamp:
            fact("Looked up", local_text(result.timestamp))
            fact("Duration", f"{result.duration_ms} ms")
            fact("Retries", str(result.retry_count))
            code = "None" if result.exit_code is None else str(result.exit_code)
            fact("Exit code", code)
        self._content.replaceWidget(self._facts, facts)
        self._facts.deleteLater()
        self._facts = facts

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
        text.addWidget(label(match.value, "mono", wrap=True, selectable=True))
        where = f"matches {match.text}" if match.rule else "No matching rule"
        text.addWidget(label(where, "caption", wrap=True))
        layout.addLayout(text, 1)
        return widget

    def _copy_raw(self) -> None:
        QGuiApplication.clipboard().setText(self.raw.toPlainText())
        self.copied.emit("Raw output copied")
