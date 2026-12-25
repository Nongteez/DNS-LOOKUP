"""The DNS resolvers of an inspection in one line that scrolls when there are many."""

from __future__ import annotations

from collections.abc import Sequence

from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QResizeEvent
from PySide6.QtWidgets import QFrame, QHBoxLayout, QScrollArea, QSizePolicy, QVBoxLayout, QWidget

from dns_inspector.analysis.side_by_side import ResolverInfo
from dns_inspector.ui.components.basic import IconLabel, label
from dns_inspector.ui.text import tooltip
from dns_inspector.ui.themes.tokens import Space

_HEIGHT, _BAR = 46, 12


class ResolverStrip(QScrollArea):
    def __init__(self) -> None:
        super().__init__()
        self.resolvers: list[ResolverInfo] = []
        self.setAccessibleName("DNS resolvers of this inspection")
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setWidgetResizable(True)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.setFixedHeight(_HEIGHT)

    def set_resolvers(self, resolvers: Sequence[ResolverInfo]) -> None:
        if list(resolvers) == self.resolvers:
            return
        self.resolvers = list(resolvers)
        body = QWidget()
        body.setObjectName("scrollBody")
        row = QHBoxLayout(body)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(Space.SM)
        for index, info in enumerate(self.resolvers):
            if index:
                row.addWidget(IconLabel("arrow-left-right", "text_muted"), 0, _MIDDLE)
            row.addWidget(_item(info), 0, Qt.AlignmentFlag.AlignTop)
        row.addStretch()
        self.setWidget(body)
        self._fit()

    def text(self) -> str:
        return "\n".join(item.accessibleName() for item in self.findChildren(QFrame, "resolver"))

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._fit()

    def event(self, event: QEvent) -> bool:
        if event.type() is QEvent.Type.LayoutRequest:
            self._fit()
        return super().event(event)

    def _fit(self) -> None:
        """Room for the scroll bar only when there is one."""
        if body := self.widget():
            scrolls = body.minimumSizeHint().width() > self.width()
            self.setFixedHeight(_HEIGHT + (_BAR if scrolls else 0))


_MIDDLE = Qt.AlignmentFlag.AlignVCenter


def _item(info: ResolverInfo) -> QWidget:
    frame = QFrame()
    frame.setObjectName("resolver")
    frame.setProperty("surface", "chip")
    frame.setFixedHeight(_HEIGHT)
    facts = (
        f"Resolver: {info.target.name}",
        f"Type: {info.kind}",
        f"Configured: {info.configured}",
        f"Reported by nslookup: {info.reported_text}",
    )
    frame.setToolTip(tooltip("\n".join(facts)))
    frame.setAccessibleName(", ".join(facts))
    box = QVBoxLayout(frame)
    box.setContentsMargins(Space.MD, Space.XS, Space.MD, Space.XS)
    box.setSpacing(0)
    top = QHBoxLayout()
    top.setSpacing(Space.SM)
    top.addWidget(label(info.target.name, "strong"))
    top.addWidget(label(info.configured, "caption"))
    top.addStretch()
    box.addLayout(top)
    # Several reported servers are in the tooltip in full.
    reported = info.reported[0] if info.reported else "nothing"
    more = f" and {len(info.reported) - 1} more" if len(info.reported) > 1 else ""
    box.addWidget(label(f"{info.kind}  ·  Reported: {reported}{more}", "caption"))
    return frame
