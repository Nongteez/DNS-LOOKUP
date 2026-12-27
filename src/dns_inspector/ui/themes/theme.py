"""Apply the tokens: theme switching, stylesheet and recoloured Lucide icons."""

from __future__ import annotations

import tempfile
from importlib import resources
from pathlib import Path

from PySide6.QtCore import QByteArray, QObject, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QGuiApplication, QIcon, QPainter, QPalette, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QApplication

from dns_inspector.ui.themes.stylesheet import build_stylesheet
from dns_inspector.ui.themes.tokens import DARK, LIGHT, Palette, Size

_SCHEMES = {
    "system": Qt.ColorScheme.Unknown,
    "light": Qt.ColorScheme.Light,
    "dark": Qt.ColorScheme.Dark,
}


def _svg(name: str, color: str) -> str:
    source = resources.files("dns_inspector") / "assets" / "icons" / f"{name}.svg"
    return source.read_text("utf-8").replace("currentColor", color)


class Theme(QObject):
    changed = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.palette: Palette = LIGHT
        self._icons: dict[tuple[str, str, int, int], QIcon] = {}
        self._fresh = False
        # Qt stylesheets can only load arrow and check images from files.
        self._images = tempfile.TemporaryDirectory(
            prefix="dnsinspector-", ignore_cleanup_errors=True
        )
        QGuiApplication.styleHints().colorSchemeChanged.connect(self._refresh)

    @property
    def is_dark(self) -> bool:
        return self.palette is DARK

    def apply(self, mode: str) -> None:
        """`mode` is system, light or dark. Also themes the native title bar."""
        self._fresh = False
        QGuiApplication.styleHints().setColorScheme(_SCHEMES.get(mode, Qt.ColorScheme.Unknown))
        if not self._fresh:  # the scheme did not change, so Qt sent no signal
            self._refresh()

    def _refresh(self) -> None:
        dark = QGuiApplication.styleHints().colorScheme() is Qt.ColorScheme.Dark
        self.palette = DARK if dark else LIGHT
        app = QApplication.instance()
        if not isinstance(app, QApplication):
            return
        p = self.palette
        colors = QPalette()
        for role, value in (
            (QPalette.ColorRole.Window, p.background),
            (QPalette.ColorRole.Base, p.surface),
            (QPalette.ColorRole.AlternateBase, p.background),
            (QPalette.ColorRole.Text, p.text),
            (QPalette.ColorRole.WindowText, p.text),
            (QPalette.ColorRole.Button, p.surface),
            (QPalette.ColorRole.ButtonText, p.text),
            (QPalette.ColorRole.PlaceholderText, p.text_muted),
            (QPalette.ColorRole.Highlight, p.selected),
            (QPalette.ColorRole.HighlightedText, p.text),
            (QPalette.ColorRole.ToolTipBase, p.raised),
            (QPalette.ColorRole.ToolTipText, p.text),
        ):
            colors.setColor(role, QColor(value))
        app.setPalette(colors)
        app.setStyleSheet(build_stylesheet(p, self._write_images()))
        self._fresh = True
        self.changed.emit()

    def _write_images(self) -> dict[str, str]:
        p, suffix = self.palette, "dark" if self.is_dark else "light"
        images = {}
        for key, name, color in (
            ("down", "chevron-down", p.text_muted),
            ("up", "chevron-up", p.text_muted),
            ("right", "chevron-right", p.text_muted),
            ("check", "check", p.on_primary),
        ):
            path = Path(self._images.name) / f"{key}-{suffix}.svg"
            path.write_text(_svg(name, color), "utf-8")
            images[key] = path.as_posix()
        return images

    def color(self, token: str) -> QColor:
        return QColor(getattr(self.palette, token))

    def icon(
        self, name: str, token: str = "text_secondary", size: int = Size.ICON, gap: int = 0
    ) -> QIcon:
        """A Lucide icon drawn in the colour of a token, with `gap` empty pixels after it."""
        color = getattr(self.palette, token)
        key = (name, color, size, gap)
        if key not in self._icons:
            icon = QIcon()
            pixmap = self._pixmap(name, color, size, gap, 1.0)
            icon.addPixmap(pixmap)
            icon.addPixmap(pixmap, QIcon.Mode.Selected)  # else Qt fades it on a selected row
            icon.addPixmap(self._pixmap(name, color, size, gap, 0.4), QIcon.Mode.Disabled)
            self._icons[key] = icon
        return self._icons[key]

    def draw(self, name: str, color: str, size: int) -> QPixmap:
        """An icon in a fixed colour, for a surface that is the same in both themes."""
        return self._pixmap(name, color, size, 0, 1.0)

    @staticmethod
    def _pixmap(name: str, color: str, size: int, gap: int, opacity: float) -> QPixmap:
        scale = 3  # sharp up to 300 % display scaling
        pixmap = QPixmap((size + gap) * scale, size * scale)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        painter.setOpacity(opacity)
        renderer = QSvgRenderer(QByteArray(_svg(name, color).encode()))
        renderer.render(painter, QRectF(0, 0, size * scale, size * scale))
        painter.end()
        pixmap.setDevicePixelRatio(scale)
        return pixmap


_theme: Theme | None = None


def theme() -> Theme:
    """The theme of the running application."""
    global _theme
    if _theme is None:
        _theme = Theme()
    return _theme
