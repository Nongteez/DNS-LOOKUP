"""The DNS resolvers of an inspection in one line that scrolls when there are many."""

from __future__ import annotations

from collections.abc import Callable, Sequence

from PySide6.QtCore import QEvent, Qt, Signal
from PySide6.QtGui import QResizeEvent
from PySide6.QtWidgets import QFrame, QHBoxLayout, QScrollArea, QSizePolicy, QVBoxLayout, QWidget

from dns_inspector.analysis.side_by_side import DnsComparison, ResolverInfo
from dns_inspector.ui.components.basic import IconLabel, label
from dns_inspector.ui.components.provider_logo import LogoImages
from dns_inspector.ui.components.resolver_selector import OptionFrame, resolver_logo
from dns_inspector.ui.text import tooltip
from dns_inspector.ui.themes.tokens import Space

_HEIGHT, _BAR = 46, 12
_MIDDLE = Qt.AlignmentFlag.AlignVCenter
_MIN = DnsComparison.min_resolvers


class ResolverCard(OptionFrame):
    """One resolver. A locked card is one of the last that a comparison needs."""

    refused = Signal()

    def __init__(self, info: ResolverInfo, logo: QWidget) -> None:
        super().__init__()
        self.setObjectName("resolver")
        self.setFixedHeight(_HEIGHT)
        self._facts = (
            f"Resolver: {info.target.name}",
            f"Type: {info.kind}",
            f"Configured: {info.configured}",
            f"Reported by nslookup: {info.reported_text}",
        )
        self.setAccessibleName(", ".join(self._facts))
        self.check.setAccessibleName(f"Compare {info.target.label}")
        row = QHBoxLayout(self)
        row.setContentsMargins(Space.SM, 0, Space.MD, 0)
        row.setSpacing(Space.SM)
        row.addWidget(self.check, 0, _MIDDLE)
        row.addWidget(logo, 0, _MIDDLE)
        box = QVBoxLayout()
        box.setContentsMargins(0, Space.XS, 0, Space.XS)
        box.setSpacing(0)
        row.addLayout(box)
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

    def show_state(self, *, locked: bool) -> None:
        self.check.setEnabled(not locked)
        self.setCursor(Qt.CursorShape.ArrowCursor if locked else Qt.CursorShape.PointingHandCursor)
        why = [f"A comparison needs at least {_MIN} resolvers"] if locked else []
        self.setToolTip(tooltip("\n".join([*self._facts, *why])))
        self._highlight()

    def clicked(self) -> None:
        if self.check.isEnabled():
            super().clicked()
        else:
            self.refused.emit()


class ResolverStrip(QScrollArea):
    """The check boxes choose what is compared. At least two resolvers stay selected."""

    changed = Signal()  # the selection, by the user
    refused = Signal()  # the user tried to deselect a resolver that the comparison needs

    def __init__(self, images: LogoImages, logo_of: Callable[[str], str]) -> None:
        """`logo_of` gives the user's image for the key of a resolver, or nothing."""
        super().__init__()
        self._images, self._logo_of = images, logo_of
        self.resolvers: list[ResolverInfo] = []
        self._logos: list[tuple[str, str]] = []  # key of the resolver and the user's image
        self.cards: list[ResolverCard] = []
        self.setAccessibleName("DNS resolvers of this inspection")
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setWidgetResizable(True)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.setFixedHeight(_HEIGHT)

    def set_resolvers(self, resolvers: Sequence[ResolverInfo], keys: Sequence[str]) -> None:
        """`keys` says which resolver each of them is."""
        logos = [(key, self._logo_of(key)) for key in keys]
        if list(resolvers) == self.resolvers and logos == self._logos:
            return
        same = [i.target for i in resolvers] == [i.target for i in self.resolvers]
        chosen = self.selected() if same else range(len(resolvers))
        self.resolvers, self._logos = list(resolvers), logos
        self.cards = []
        body = QWidget()
        body.setObjectName("scrollBody")
        row = QHBoxLayout(body)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(Space.SM)
        for index, (info, logo) in enumerate(zip(self.resolvers, logos, strict=True)):
            if index:
                row.addWidget(IconLabel("arrow-left-right", "text_muted"), 0, _MIDDLE)
            key, logo_id = logo
            card = ResolverCard(info, resolver_logo(self._images, key, info.target.name, logo_id))
            card.check.setChecked(index in chosen)
            card.check.toggled.connect(self._toggled)
            card.refused.connect(self.refused)
            self.cards.append(card)
            row.addWidget(card, 0, Qt.AlignmentFlag.AlignTop)
        row.addStretch()
        self._show_states()
        if old := self.takeWidget():
            old.deleteLater()  # one of its check boxes may have caused this
        self.setWidget(body)
        self._fit()

    # -- selection -------------------------------------------------------------------

    def selected(self) -> list[int]:
        """Positions in `resolvers`."""
        return [i for i, card in enumerate(self.cards) if card.check.isChecked()]

    def select_all(self) -> None:
        """For another inspection; it does not count as a choice of the user."""
        for card in self.cards:
            card.check.blockSignals(True)
            card.check.setChecked(True)
            card.check.blockSignals(False)
        self._show_states()

    def _toggled(self) -> None:
        self._show_states()
        self.changed.emit()

    def _show_states(self) -> None:
        few = len(self.selected()) <= _MIN
        for card in self.cards:
            card.show_state(locked=few and card.check.isChecked())

    # -- layout ----------------------------------------------------------------------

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
