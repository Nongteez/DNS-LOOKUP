"""Keep user data from being read as markup by Qt."""

from __future__ import annotations

from html import escape

from PySide6.QtGui import Qt


def tooltip(text: str) -> str:
    """Qt renders tooltips that look like HTML, which could even load remote images."""
    return f"<span>{escape(text)}</span>" if Qt.mightBeRichText(text) else text


def button_text(text: str) -> str:
    """Show '&' instead of turning it into a keyboard shortcut."""
    return text.replace("&", "&&")
