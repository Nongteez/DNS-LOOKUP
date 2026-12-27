"""Small reusable widgets that follow the design tokens and the active theme."""

from __future__ import annotations

from collections.abc import Callable, Sequence

from PySide6.QtCore import QEvent, QObject, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (
    QFont,
    QFontMetrics,
    QHideEvent,
    QIcon,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QResizeEvent,
)
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from dns_inspector.ui.status_style import Part, parts_text
from dns_inspector.ui.text import tooltip as as_tooltip
from dns_inspector.ui.themes.theme import theme
from dns_inspector.ui.themes.tokens import Font, Size, Space


def label(
    text: str = "", role: str = "", *, wrap: bool = False, selectable: bool = False
) -> QLabel:
    widget = QLabel(text)
    widget.setTextFormat(Qt.TextFormat.PlainText)  # never interpret user data as HTML
    if role:
        widget.setProperty("role", role)
    widget.setWordWrap(wrap)
    if selectable:
        widget.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
            | Qt.TextInteractionFlag.TextSelectableByKeyboard
        )
    return widget


class ElidedLabel(QLabel):
    """One-line label that ends in an ellipsis and shows the full text as a tooltip."""

    def __init__(self, text: str = "", role: str = "") -> None:
        super().__init__()
        self.setTextFormat(Qt.TextFormat.PlainText)
        if role:
            self.setProperty("role", role)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.setText(text)

    def setText(self, text: str) -> None:
        super().setText(text)
        self.setToolTip(as_tooltip(text))

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setPen(self.palette().color(self.foregroundRole()))
        shown = self.fontMetrics().elidedText(
            self.text(), Qt.TextElideMode.ElideRight, self.width()
        )
        painter.drawText(self.rect(), Qt.AlignmentFlag.AlignVCenter, shown)


def set_role(widget: QWidget, role: str) -> None:
    if widget.property("role") != role:
        widget.setProperty("role", role)
        restyle(widget)


def restyle(widget: QWidget) -> None:
    widget.style().unpolish(widget)
    widget.style().polish(widget)


class _WheelGuard(QObject):
    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if event.type() is QEvent.Type.Wheel:
            event.ignore()  # the page behind the control scrolls instead
            return True
        return False


def ignore_wheel(widget: QWidget) -> None:
    """Stop a value from changing by accident while the user scrolls the page."""
    widget.installEventFilter(_WheelGuard(widget))


def line() -> QFrame:
    frame = QFrame()
    frame.setProperty("surface", "line")
    frame.setFixedHeight(1)
    return frame


def panel() -> tuple[QFrame, QVBoxLayout]:
    frame = QFrame()
    frame.setProperty("surface", "panel")
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(Space.LG, Space.LG, Space.LG, Space.LG)
    layout.setSpacing(Space.SM)
    return frame, layout


def scroll(body: QWidget) -> QScrollArea:
    area = QScrollArea()
    body.setObjectName("scrollBody")
    area.setWidget(body)
    area.setWidgetResizable(True)
    area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    area.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    return area


_ICON_TOKENS = {"primary": "on_primary", "danger": "danger", "terminal": "terminal_text"}


class Button(QPushButton):
    """Push button with a themed icon. Without text it needs a tooltip."""

    def __init__(
        self,
        text: str = "",
        icon: str = "",
        variant: str = "",
        *,
        tooltip: str = "",
        on_click: Callable[[], object] | None = None,
    ) -> None:
        super().__init__(text)
        self._icon_name = icon
        self._icon_token = _ICON_TOKENS.get(variant, "text_secondary")
        if variant:
            self.setProperty("variant", variant)
        if tooltip:
            self.setToolTip(as_tooltip(tooltip))
        if not text:
            self.setAccessibleName(tooltip)
            self.setFixedWidth(Size.CONTROL)
            self.setStyleSheet("padding: 0;")
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)  # a focus ring only for keyboard users
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self._gap = 3 if text else 0  # Qt puts the text very close to the icon
        self.setIconSize(QSize(Size.ICON + self._gap, Size.ICON))
        if on_click:
            self.clicked.connect(lambda: on_click())
        self._update_icon()
        theme().changed.connect(self._update_icon)

    def set_icon(self, name: str) -> None:
        self._icon_name = name
        self._update_icon()

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() is QEvent.Type.EnabledChange:
            self._update_icon()

    def _update_icon(self) -> None:
        if self._icon_name:
            token = self._icon_token if self.isEnabled() else "text_muted"
            self.setIcon(theme().icon(self._icon_name, token, gap=self._gap))
        else:
            self.setIcon(QIcon())


class IconLabel(QLabel):
    def __init__(self, name: str, token: str = "text_secondary", size: int = Size.ICON) -> None:
        super().__init__()
        self._name, self._token, self._size = name, token, size
        self.setFixedSize(size, size)
        self._update_icon()
        theme().changed.connect(self._update_icon)

    def set_icon(self, name: str, token: str) -> None:
        self._name, self._token = name, token
        self._update_icon()

    def _update_icon(self) -> None:
        icon = theme().icon(self._name, self._token, self._size)
        self.setPixmap(icon.pixmap(QSize(self._size, self._size), self.devicePixelRatioF()))


class Banner(QFrame):
    """Inline message with an icon and an optional action."""

    ICONS = {
        "info": ("info", "info"),
        "warning": ("triangle-alert", "warning"),
        "danger": ("circle-alert", "danger"),
        "success": ("circle-check", "success"),
        "neutral": ("info", "text_muted"),
    }

    def __init__(self, tone: str, text: str = "", action: Button | None = None) -> None:
        super().__init__()
        self.setProperty("surface", "banner")
        self.setProperty("tone", tone)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(Space.MD, Space.SM, Space.SM, Space.SM)
        layout.setSpacing(Space.SM)
        icon = IconLabel(*self.ICONS[tone])
        layout.addWidget(icon, 0, Qt.AlignmentFlag.AlignVCenter)
        self.text = label(text, "secondary", wrap=True)
        layout.addWidget(self.text, 1)
        if action:
            layout.addWidget(action)


class EmptyState(QWidget):
    def __init__(self, icon: str, title: str, text: str, action: Button | None = None) -> None:
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setSpacing(Space.SM)
        layout.addStretch(2)
        center = Qt.AlignmentFlag.AlignHCenter
        layout.addWidget(IconLabel(icon, "text_muted", Size.ICON_LARGE), 0, center)
        self.title = label(title, "section")
        layout.addWidget(self.title, 0, center)
        self.text = label(text, "muted", wrap=True)
        self.text.setAlignment(center)
        self.text.setFixedWidth(340)
        row = QHBoxLayout()
        row.addStretch()
        row.addWidget(self.text)
        row.addStretch()
        layout.addLayout(row)
        if action:
            layout.addSpacing(Space.SM)
            layout.addWidget(action, 0, center)
        layout.addStretch(3)


class DistributionBar(QWidget):
    """Stacked bar of the result counts; the wording is in the tooltip and nearby labels."""

    def __init__(self, height: int = 6) -> None:
        super().__init__()
        self._parts: list[Part] = []
        self._total = 0
        self.setFixedHeight(height)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set_parts(self, parts: Sequence[Part], total: int) -> None:
        self._parts, self._total = list(parts), total
        text = parts_text(parts) or "No results"
        self.setToolTip(text)
        self.setAccessibleName(f"Result distribution: {text}")
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        area = QRectF(self.rect())
        clip = QPainterPath()
        clip.addRoundedRect(area, area.height() / 2, area.height() / 2)
        painter.setClipPath(clip)
        painter.fillRect(area, theme().color("neutral_soft"))
        x = 0.0
        for _, count, token in self._parts:
            if count:
                width = area.width() * count / max(1, self._total)
                painter.fillRect(QRectF(x, 0, max(1.0, width - 1.5), area.height()),
                                 theme().color(token))  # fmt: skip
                x += width


class Toast(QFrame):
    """Short confirmation at the bottom of the window. It lies above the page."""

    DURATION_MS = 5000

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setProperty("surface", "toast")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(Space.MD, Space.SM, Space.SM, Space.SM)
        layout.addWidget(IconLabel("circle-check", "success"))
        self._text = label(role="secondary")
        layout.addWidget(self._text)
        self._action = Button("", "", "ghost", tooltip="Open")
        self._action.setMaximumWidth(16_777_215)
        self._action.setMinimumWidth(0)
        self._action.clicked.connect(self._run_action)
        layout.addWidget(self._action)
        self.close_button = Button("", "x", "ghost", tooltip="Dismiss", on_click=self.hide)
        layout.addWidget(self.close_button)
        self._callback: Callable[[], object] | None = None
        self._timer = QTimer(self, singleShot=True, interval=self.DURATION_MS)
        self._timer.timeout.connect(self.hide)
        parent.installEventFilter(self)
        self.hide()

    def show_message(
        self, text: str, action: str = "", callback: Callable[[], object] | None = None
    ) -> None:
        shown = self._text.fontMetrics().elidedText(text, Qt.TextElideMode.ElideMiddle, 420)
        self._text.setText(shown)
        self._text.setToolTip(as_tooltip(text))
        self._callback = callback
        self._action.setText(action)
        self._action.setAccessibleName(action)
        self._action.setStyleSheet("")
        self._action.setVisible(bool(callback))
        self.show()
        self.reposition()
        self.raise_()
        self._timer.start()  # starts again when the message replaces another one

    def hideEvent(self, event: QHideEvent) -> None:
        super().hideEvent(event)
        if not event.spontaneous():  # not when the whole window is minimised
            self._timer.stop()

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if event.type() is QEvent.Type.Resize and self.isVisible():
            self.reposition()
        return False

    def _run_action(self) -> None:
        self.hide()
        if self._callback:
            self._callback()

    def reposition(self) -> None:
        self.adjustSize()
        parent = self.parentWidget()
        left = (parent.width() - self.width()) // 2
        self.move(left, parent.height() - self.height() - Space.XL)


def bold_width(button: Button) -> int:
    """Width of the text when the button is selected and its text becomes bold."""
    bold = QFont(button.font())
    bold.setPixelSize(Font.BODY)
    bold.setWeight(QFont.Weight.DemiBold)
    return QFontMetrics(bold).horizontalAdvance(button.text())


class TabBar(QWidget):
    """Tabs with exclusive selection. Secondary tabs are smaller and have icons.

    Icons and some space are left out when the tabs would not fit; a name is never cut.
    """

    changed = Signal(int)

    def __init__(
        self, tabs: Sequence[tuple[str, str]], *, secondary: bool = False, tight: bool = False
    ) -> None:
        """`tight` lets tabs without icons give up some space in a narrow place too."""
        super().__init__()
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.buttons: list[Button] = []
        self._icons = [icon for _, icon in tabs]
        self._gives_way = any(self._icons) or tight
        self._compact = False
        for index, (name, icon) in enumerate(tabs):
            button = Button(name, icon, "subtab" if secondary else "tab")
            button.setCheckable(True)
            button.setAutoExclusive(True)
            button.clicked.connect(lambda _=False, i=index: self.changed.emit(i))
            layout.addWidget(button)
            self.buttons.append(button)
        layout.addStretch()
        self._set_widths()

    def _widths(self, *, compact: bool) -> list[int]:
        return [
            bold_width(button)
            + 2 * Space.SM
            + (Space.XS if compact else Space.LG + (Size.ICON if icon else 0))
            for button, icon in zip(self.buttons, self._icons, strict=True)
        ]

    def _set_widths(self) -> None:
        for button, width in zip(self.buttons, self._widths(compact=self._compact), strict=True):
            button.setMinimumWidth(width)

    def minimumSizeHint(self) -> QSize:
        """The compact width, or the window could not become small enough to use it."""
        height = super().minimumSizeHint().height()
        return QSize(sum(self._widths(compact=True)), height)

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        compact = self._gives_way and self.width() < sum(self._widths(compact=False))
        if compact != self._compact:
            self._compact = compact
            for button, icon in zip(self.buttons, self._icons, strict=True):
                button.set_icon("" if compact else icon)
            self._set_widths()

    def select(self, index: int) -> None:
        self.buttons[index].setChecked(True)
