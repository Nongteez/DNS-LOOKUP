"""Commands in the look of a terminal. Nothing can be typed or started here."""

from __future__ import annotations

from collections.abc import Sequence

from PySide6.QtCore import Qt
from PySide6.QtGui import (
    QGuiApplication,
    QResizeEvent,
    QTextCharFormat,
    QTextCursor,
    QTextOption,
)
from PySide6.QtWidgets import QFrame, QHBoxLayout, QPlainTextEdit, QVBoxLayout

from dns_inspector.ui.components.basic import Button, IconLabel, label
from dns_inspector.ui.themes.theme import theme
from dns_inspector.ui.themes.tokens import Space

type CommandGroup = tuple[str, Sequence[str]]  # name of the server, its commands


class _Screen(QPlainTextEdit):
    """As high as its text, up to a limit; then it scrolls."""

    MAX_HEIGHT = 190

    def __init__(self) -> None:
        super().__init__()
        self.setProperty("terminal", True)
        self.setAccessibleName("Command preview")
        self.setReadOnly(True)
        self.setTabChangesFocus(True)
        # Breaks between words when it can, and never needs a horizontal scroll bar.
        self.setWordWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.document().setDocumentMargin(0)

    def fit(self) -> None:
        self.ensurePolished()
        lines = max(1, round(self.document().size().height()))  # in lines, not pixels
        needed = lines * self.fontMetrics().lineSpacing() + 2 * Space.SM + 2  # padding, rounding
        scrolls = needed > self.MAX_HEIGHT
        policy = Qt.ScrollBarPolicy
        self.setVerticalScrollBarPolicy(
            policy.ScrollBarAsNeeded if scrolls else policy.ScrollBarAlwaysOff
        )
        self.setFixedHeight(min(self.MAX_HEIGHT, needed))

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        if event.oldSize().width() != event.size().width():
            self.fit()


class CommandPreview(QFrame):
    def __init__(self, *, windows: bool) -> None:
        super().__init__()
        self._prompt, self._remark = ("C:\\> ", "REM ") if windows else ("$ ", "# ")
        self.commands: list[str] = []
        self.setProperty("surface", "terminal")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(1, 1, 1, 1)
        layout.setSpacing(0)
        bar = QFrame()
        bar.setProperty("surface", "terminal-bar")
        row = QHBoxLayout(bar)
        row.setContentsMargins(Space.MD, Space.XS, Space.XS, Space.XS)
        row.setSpacing(Space.SM)
        row.addWidget(IconLabel("terminal", "terminal_text"))
        row.addWidget(label("Command preview", "terminal-title"))
        row.addWidget(label("Command Prompt" if windows else "Terminal", "terminal-note"))
        row.addStretch()
        self.copy_button = Button(
            "Copy", "copy", "terminal", tooltip="Copy the commands", on_click=self._copy
        )
        row.addWidget(self.copy_button)
        layout.addWidget(bar)
        self.screen_text = _Screen()
        layout.addWidget(self.screen_text)

    def text(self) -> str:
        """Everything that is shown, with prompts."""
        return self.screen_text.toPlainText()

    def show_commands(self, groups: Sequence[CommandGroup]) -> None:
        self.commands = [command for _, commands in groups for command in commands]
        self.copy_button.setEnabled(bool(self.commands))
        parts: list[tuple[str, str]] = []
        for index, (name, commands) in enumerate(groups):
            gap = "\n\n" if index else ""
            parts.append((f"{gap}{self._remark}{name}", "terminal_muted"))
            for command in commands:
                parts += [(f"\n{self._prompt}", "terminal_muted"), *_highlight(command)]
        self._write(parts)

    def show_message(self, text: str) -> None:
        self.commands = []
        self.copy_button.setEnabled(False)
        self._write([(text, "terminal_muted")])

    def _write(self, parts: Sequence[tuple[str, str]]) -> None:
        if "".join(text for text, _ in parts) == self.text():
            return  # keeps a selection while other settings change
        self.screen_text.clear()
        cursor = QTextCursor(self.screen_text.document())
        for text, token in parts:
            style = QTextCharFormat()
            style.setForeground(theme().color(token))  # the same in both themes
            cursor.insertText(text, style)
        self.screen_text.fit()

    def _copy(self) -> None:
        QGuiApplication.clipboard().setText("\n".join(self.commands))


def _highlight(command: str) -> list[tuple[str, str]]:
    """nslookup, its options, the domain and the server."""
    parts, names = [], iter(("terminal_name", "terminal_server"))
    for index, word in enumerate(command.split(" ")):
        if index == 0:
            color = "terminal_program"
        elif word.startswith("-"):
            color = "terminal_text"
        else:
            color = next(names, "terminal_text")
        parts.append((word if index == 0 else f" {word}", color))
    return parts
