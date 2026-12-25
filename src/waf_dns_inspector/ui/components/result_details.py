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
from waf_dns_inspector.models.lookup_result import IpMatch, LookupResult, WafStatus
from waf_dns_inspector.models.resolver import DnsTarget
from waf_dns_inspector.ui.components.basic import Button, IconLabel, label, line, scroll
from waf_dns_inspector.ui.status_style import WAF_STYLE
from waf_dns_inspector.ui.themes.tokens import Space


class ResultDetails(QFrame):
    closed = Signal()
    copied = Signal(str)
    target_chosen = Signal(int)  # index of the resolver in the inspection

    def __init__(self) -> None:
        super().__init__()
        self.setProperty("surface", "details")
        self.setMinimumWidth(320)
        self.result: LookupResult | None = None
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

    def show_result(self, result: LookupResult) -> None:
        if result == self.result:
            return
        self.result = result
        self._icon.set_icon(*WAF_STYLE[result.waf_status])
        self._status.setText(result.waf_status.label)
        self._domain.setText(result.domain)
        target = DnsTarget(result.resolver, result.requested_server)
        if target in self._targets:
            self.target.setCurrentIndex(self._targets.index(target))
        self._replace_facts(result)
        raw = result.raw_output
        if self.raw.toPlainText() != raw:
            self.raw.setPlainText(raw)
        waiting = result.waf_status in (WafStatus.PENDING, WafStatus.RUNNING)
        self.raw.setPlaceholderText("Waiting for the lookup." if waiting else "No output.")
        self.copy_raw.setEnabled(bool(raw))

    def _replace_facts(self, result: LookupResult) -> None:
        facts = QWidget()
        grid = QGridLayout(facts)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(Space.MD)
        grid.setVerticalSpacing(6)
        grid.setColumnStretch(1, 1)
        row = 0

        def fact(name: str, value: str, role: str = "") -> None:
            nonlocal row
            top = Qt.AlignmentFlag.AlignTop
            grid.addWidget(label(name, "muted"), row, 0, top)
            grid.addWidget(label(value, role, wrap=True, selectable=True), row, 1, top)
            row += 1

        if result.message:
            fact("Note", result.message)
        if result.ips:
            for index, match in enumerate(result.ips):
                grid.addWidget(label("Resolved IP" if not index else "", "muted"), row, 0)
                grid.addWidget(self._ip_row(result, match), row, 1)
                row += 1
        else:
            fact("Resolved IP", "None")
        if result.cname_chain:
            fact("CNAME chain", "\n→ ".join(result.cname_chain), "mono")
        fact("DNS status", result.dns_status.label)
        server = "  ".join(x for x in (result.server_ip, result.server_name) if x)
        fact("DNS provider", result.resolver)
        fact("Requested server", result.requested_text)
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
    def _ip_row(result: LookupResult, match: IpMatch) -> QWidget:
        widget = QWidget()
        layout = QHBoxLayout(widget)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(Space.SM)
        if result.waf_status is WafStatus.NOT_EVALUATED:
            style = WAF_STYLE[WafStatus.NOT_EVALUATED]
        else:
            style = WAF_STYLE[WafStatus.MATCHED if match.subnet else WafStatus.NOT_MATCHED]
        layout.addWidget(IconLabel(*style), 0, Qt.AlignmentFlag.AlignTop)
        text = QVBoxLayout()
        text.setSpacing(0)
        text.addWidget(label(match.ip, "mono", selectable=True))
        where = result.subnet_text(match)
        if match.subnet:
            where = f"in {match.subnet}" + (f" ({match.label})" if match.label else "")
        text.addWidget(label(where, "caption", wrap=True))
        layout.addLayout(text, 1)
        return widget

    def _copy_raw(self) -> None:
        QGuiApplication.clipboard().setText(self.raw.toPlainText())
        self.copied.emit("Raw output copied")
