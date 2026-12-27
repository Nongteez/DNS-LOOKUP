"""Read-only text of a diagnostic log, with search, for Raw Logs and for the details."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QFileDialog, QHBoxLayout, QVBoxLayout, QWidget

from dns_inspector.core.validators import sanitize_filename
from dns_inspector.ui.actions import Notify, open_folder
from dns_inspector.ui.components.basic import label
from dns_inspector.ui.components.editor import SearchEditor
from dns_inspector.ui.dialogs.base import show_error
from dns_inspector.ui.direct.parts import search_field
from dns_inspector.ui.themes.tokens import Space

MAX_SHOWN = 200_000  # characters; a copy or an export has everything
LEFT_OUT = "Cookies, credentials, tokens and page contents are never recorded."


class LogViewer(QWidget):
    def __init__(self, name: str = "Raw log", hint: str = "Find in this log") -> None:
        super().__init__()
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(Space.SM)
        self.tools = QHBoxLayout()
        self.tools.setSpacing(Space.SM)
        self.find = search_field(hint, self._find, 260)
        self.find.returnPressed.connect(lambda: self.viewer.find_next())
        self.tools.addWidget(self.find, 1)
        self.found = label("", "caption")
        self.tools.addWidget(self.found)
        self.tools.addStretch()
        box.addLayout(self.tools)
        self.viewer = SearchEditor(name, "")
        self.viewer.setReadOnly(True)
        self.viewer.setProperty("mono", True)
        self.viewer.installEventFilter(self)
        box.addWidget(self.viewer, 1)
        self.note = label("", "caption", wrap=True)
        box.addWidget(self.note)

    def show_text(self, text: str) -> None:
        self.viewer.setPlainText(text[:MAX_SHOWN])
        note = LEFT_OUT
        if len(text) > MAX_SHOWN:
            note = f"The first {MAX_SHOWN:,} characters are shown. Export has the complete text."
        self.note.setText(note)
        self._find()

    def _find(self) -> None:
        needle = self.find.text()
        count = self.viewer.search(needle)
        self.found.setText("" if not needle else f"{count:,} found")

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        """A read-only editor has no cursor, but Up and Down should still move the text."""
        if watched is self.viewer and isinstance(event, QKeyEvent):
            step = {Qt.Key.Key_Down: 1, Qt.Key.Key_Up: -1}.get(Qt.Key(event.key()))
            if step and event.type() is QEvent.Type.KeyPress and not event.modifiers():
                bar = self.viewer.verticalScrollBar()
                bar.setValue(bar.value() + step)
                return True
        return super().eventFilter(watched, event)


def save_log(parent: QWidget, folder: Path, name: str, text: str, notify: Notify) -> None:
    """Ask for a file and write one log to it."""
    start = folder / f"{sanitize_filename(name, 'Log')}.log"
    path, _ = QFileDialog.getSaveFileName(parent, "Export this log", str(start), "Log (*.log)")
    if not path:
        return
    try:
        Path(path).write_text(text, "utf-8")
    except OSError as exc:
        show_error(parent, f"The file could not be written: {exc.strerror or exc}")
        return
    target = Path(path).parent
    notify("Log saved", "Open folder", lambda: open_folder(target))
