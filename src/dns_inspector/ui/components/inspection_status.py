"""The status row above every result, and the popover with the details of an inspection."""

from __future__ import annotations

from collections.abc import Sequence

from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QFrame, QHBoxLayout, QVBoxLayout, QWidget

from dns_inspector.ui.components.basic import Button, IconLabel, label, line, scroll
from dns_inspector.ui.components.facts import FactGroup, add_facts, fact_grid, facts_text
from dns_inspector.ui.themes.tokens import Size, Space

_NAME_WIDTH = 136


class InspectionStatusRow(QWidget):
    """Status on the left, details on the right, and room for the controls of a module."""

    details_requested = Signal()

    def __init__(self) -> None:
        super().__init__()
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(Space.SM)
        self._icon = IconLabel("clock", "text_muted")
        row.addWidget(self._icon)
        self.text = label("", "strong")
        row.addWidget(self.text)
        self._extras = QHBoxLayout()
        self._extras.setContentsMargins(Space.LG, 0, 0, 0)
        row.addLayout(self._extras, 1)
        self.details_button = Button(
            "Inspection Details",
            "info",
            tooltip="Times, DNS servers and the analysis that is shown",
            on_click=self.details_requested.emit,
        )
        row.addWidget(self.details_button)

    def set_status(self, text: str, icon: str, token: str) -> None:
        self.text.setText(text)
        self._icon.set_icon(icon, token)

    def add_extra(self, widget: QWidget) -> None:
        self._extras.addWidget(widget)


class DetailsPopover(QWidget):
    """Closes with Esc or a click outside, like a menu."""

    copied = Signal(str)

    def __init__(self, parent: QWidget, title: str, groups: Sequence[FactGroup]) -> None:
        flags = Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint
        super().__init__(parent, flags | Qt.WindowType.NoDropShadowWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)  # for the round corners
        self.setAttribute(Qt.WidgetAttribute.WA_NoMouseReplay)  # its button closes it, too
        self.setAccessibleName(title)
        self.setFixedWidth(Size.POPOVER)
        self.groups = list(groups)
        # The window is transparent and this frame draws the rounded surface.
        frame = QFrame()
        frame.setProperty("surface", "popover")
        around = QVBoxLayout(self)
        around.setContentsMargins(0, 0, 0, 0)
        around.addWidget(frame)
        outer = QVBoxLayout(frame)
        outer.setContentsMargins(Space.LG, Space.MD, Space.SM, Space.LG)
        outer.setSpacing(Space.SM)
        top = QHBoxLayout()
        top.addWidget(label(title, "section"))
        top.addStretch()
        self.copy_button = Button("Copy", "copy", "ghost", on_click=self._copy)
        self.copy_button.setAccessibleName("Copy all details")
        top.addWidget(self.copy_button)
        outer.addLayout(top)
        self._body = QWidget()
        content = QVBoxLayout(self._body)
        content.setContentsMargins(0, 0, Space.SM, 0)
        content.setSpacing(Space.SM)
        for index, group in enumerate(self.groups):
            if index:
                content.addWidget(line())
            content.addWidget(label(group.title, "strong"))
            grid = fact_grid()
            add_facts(grid, 0, group.facts, name_width=_NAME_WIDTH)
            content.addLayout(grid)
        content.addStretch()
        self._area = scroll(self._body)
        outer.addWidget(self._area)

    def open_below(self, anchor: QWidget) -> None:
        """Right edges aligned, and always completely on the screen."""
        self.ensurePolished()
        screen = anchor.screen().availableGeometry()
        corner = anchor.mapToGlobal(QPoint(anchor.width(), anchor.height() + Space.XS))
        inner = Size.POPOVER - Space.LG - Space.SM - 2
        needed = self._body.layout().heightForWidth(inner)
        room = screen.bottom() - corner.y() - Space.SM
        head = self.layout().sizeHint().height() - self._area.sizeHint().height()
        self._area.setMinimumHeight(max(120, min(needed, room - head)))
        self.adjustSize()
        x = min(max(corner.x() - self.width(), screen.left()), screen.right() - self.width())
        y = min(corner.y(), max(screen.top(), screen.bottom() - self.height()))
        self.move(x, y)
        self.show()
        self.copy_button.setFocus(Qt.FocusReason.PopupFocusReason)

    def _copy(self) -> None:
        QGuiApplication.clipboard().setText(facts_text(self.groups))
        self.copied.emit("Inspection details copied")
        self.close()
