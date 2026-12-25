"""Side panel with the records of one domain, one column per resolver."""

from __future__ import annotations

from collections.abc import Sequence

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QComboBox, QFrame, QGridLayout, QHBoxLayout, QVBoxLayout, QWidget

from dns_inspector.analysis.side_by_side import Record, SideBySide
from dns_inspector.core.clock import local_text
from dns_inspector.models.lookup_result import LookupResult
from dns_inspector.models.resolver import DnsTarget
from dns_inspector.ui.components.basic import (
    Button,
    IconLabel,
    ignore_wheel,
    label,
    line,
    scroll,
)
from dns_inspector.ui.components.facts import ValueText
from dns_inspector.ui.components.raw_output import RawOutput
from dns_inspector.ui.status_style import COMPARISON_STYLE
from dns_inspector.ui.table_models.side_by_side_model import record_text, time_text
from dns_inspector.ui.themes.tokens import Space

_TOP = Qt.AlignmentFlag.AlignTop
_NAMES, _COLUMN = 96, 108  # smallest widths
# Muted, so that a missing value does not look like a record.
_ABSENT = ("Not collected", "Not reported", "Not checked", "Not known", "No record", "None",
           "Not measured", "Not recorded")  # fmt: skip


class ComparisonDetails(QFrame):
    closed = Signal()
    copied = Signal(str)

    def __init__(self) -> None:
        super().__init__()
        self.setProperty("surface", "details")
        self.setMinimumWidth(368)  # two resolvers without scrolling sideways
        self.row: SideBySide | None = None
        self._targets: list[DnsTarget] = []
        self.cells: dict[tuple[str, int], ValueText] = {}  # by record name and resolver
        outer = QVBoxLayout(self)
        outer.setContentsMargins(Space.LG, Space.MD, Space.SM, Space.LG)
        outer.setSpacing(Space.SM)
        top = QHBoxLayout()
        self._icon = IconLabel("clock", "text_muted")
        top.addWidget(self._icon)
        self.status = label("", "strong")
        top.addWidget(self.status)
        top.addStretch()
        close = Button(
            icon="x", variant="ghost", tooltip="Close details (Esc)", on_click=self.closed.emit
        )
        top.addWidget(close)
        outer.addLayout(top)
        self.domain = ValueText("", "section", "Domain")
        outer.addWidget(self.domain)
        self.reason = ValueText("", "caption", "Result of the comparison")
        outer.addWidget(self.reason)
        self._body = QWidget()
        self._content = QVBoxLayout(self._body)
        self._content.setContentsMargins(0, 0, Space.SM, 0)
        self._content.setSpacing(Space.SM)
        self._grid = QWidget()
        self._content.addWidget(self._grid)
        self._content.addWidget(line())
        self.raw_target = QComboBox()
        ignore_wheel(self.raw_target)
        self.raw_target.setAccessibleName("DNS resolver of the raw output")
        self.raw_target.currentIndexChanged.connect(self._show_raw)
        self.raw = RawOutput()
        self.raw.copied.connect(self.copied)
        self._content.addWidget(self.raw_target)
        self._content.addWidget(self.raw, 1)
        self.area = scroll(self._body)
        # Many resolvers scroll sideways instead of becoming too narrow to read.
        self.area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        outer.addWidget(self.area, 1)

    def set_targets(self, targets: Sequence[DnsTarget]) -> None:
        self.row = None
        self._targets = list(targets)
        self.raw_target.clear()
        self.raw_target.addItems([t.label for t in targets])
        self._body.setMinimumWidth(_NAMES + len(targets) * (_COLUMN + Space.XS) + Space.SM)

    def show_row(self, row: SideBySide, target: int | None = None) -> None:
        """`target` chooses the resolver of the raw output."""
        if row != self.row:
            self.row = row
            icon, token = COMPARISON_STYLE[row.status]
            self._icon.set_icon(icon, token)
            self.status.setText(row.status.value)
            self.domain.setText(row.label)
            self.reason.setText(row.reason.replace("; ", "\n"))
            self._replace_grid(row)
        if target is not None:
            self.raw_target.setCurrentIndex(target)
        self._show_raw()

    def _show_raw(self) -> None:
        index = self.raw_target.currentIndex()
        if self.row and 0 <= index < len(self.row.results):
            self.raw.show_result(self.row.results[index])

    def _replace_grid(self, row: SideBySide) -> None:
        widget = QWidget()
        grid = QGridLayout(widget)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(Space.XS)
        grid.setVerticalSpacing(Space.XS)
        grid.setColumnMinimumWidth(0, _NAMES)
        self.cells = {}
        for index, target in enumerate(self._targets):
            grid.setColumnStretch(index + 1, 1)
            # A widget, because a nested layout with an alignment cuts a wrapped name.
            top = QWidget()
            head = QVBoxLayout(top)
            head.setContentsMargins(Space.SM, 0, Space.SM, Space.XS)
            head.setSpacing(0)
            head.addWidget(ValueText(target.name, "strong", "DNS resolver"))
            head.addWidget(ValueText(target.server or "System setting", "caption", "Asked server"))
            head.addStretch()
            grid.addWidget(top, 0, index + 1)
        for number, (name, texts, different, mono) in enumerate(_lines(row), start=1):
            title = QHBoxLayout()
            title.setContentsMargins(0, Space.XS, 0, Space.XS)
            title.setSpacing(Space.XS)
            title.addWidget(label(name, "muted"))
            if different:
                title.addWidget(IconLabel("git-compare-arrows", "warning", 14))
            title.addStretch()
            grid.addLayout(title, number, 0, _TOP)
            for index, text in enumerate(texts):
                cell = QFrame()
                cell.setProperty("surface", "record")
                cell.setProperty("differs", index in different)
                box = QVBoxLayout(cell)
                box.setContentsMargins(Space.SM, Space.XS, Space.SM, Space.XS)
                mark = ", different" if index in different else ""
                about = f"{name}, {self._targets[index].label}{mark}"
                kind = "mono" if mono else "plain"
                value = ValueText(text, kind if text not in _ABSENT else "caption", about)
                box.addWidget(value, 0, _TOP)
                grid.addWidget(cell, number, index + 1)
                self.cells[name, index] = value
        self._content.replaceWidget(self._grid, widget)
        self._grid.deleteLater()
        self._grid = widget


type _Line = tuple[str, list[str], frozenset[int], bool]


def _lines(row: SideBySide) -> list[_Line]:
    """Name, a text per resolver, the resolvers that differ, and whether it is monospaced."""

    def record(name: str, kind: Record) -> _Line:
        texts = [record_text(r, kind, "\n") for r in row.results]
        return name, texts, row.outliers([kind]), kind is not Record.STATUS

    def plain(name: str, value) -> _Line:
        return name, [value(r) if r else "Not collected" for r in row.results], frozenset(), False

    aliases = [r.cname_chain[1:2] if r else [] for r in row.results]
    firsts = {a[0].rstrip(".").casefold() for a in aliases if a}
    target = [a[0] if a else record_text(r, Record.CNAME) for a, r in zip(aliases, row.results,
              strict=True)]  # fmt: skip
    differing = row.outliers([Record.CNAME]) if len(firsts) > 1 else frozenset[int]()
    chain = [
        "\n→ ".join(r.cname_chain) if r and r.cname_chain else record_text(r, Record.CNAME)
        for r in row.results
    ]
    lines = [
        record("Status", Record.STATUS),
        record("IPv4 (A)", Record.IPV4),
        record("IPv6 (AAAA)", Record.IPV6),
        ("CNAME target", target, differing, True),
        ("CNAME chain", chain, row.outliers([Record.CNAME]), True),
        plain("Response time", time_text),
        plain("Reported server", _server),
        plain("Looked up", lambda r: local_text(r.timestamp, "Not recorded")),
    ]
    if any(r and r.message for r in row.results):
        lines.append(plain("Message", lambda r: r.message or "None"))
    return lines


def _server(result: LookupResult) -> str:
    return "\n".join(x for x in (result.server_ip, result.server_name) if x) or "Not reported"
