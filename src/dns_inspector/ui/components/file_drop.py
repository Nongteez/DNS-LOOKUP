"""A slim area that takes one file."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from PySide6.QtCore import QMimeData, Qt, Signal
from PySide6.QtGui import QDragEnterEvent, QDragLeaveEvent, QDropEvent
from PySide6.QtWidgets import QFrame, QHBoxLayout, QSizePolicy

from dns_inspector.ui.components.basic import IconLabel, label, restyle
from dns_inspector.ui.text import tooltip
from dns_inspector.ui.themes.tokens import Size, Space


def dropped_file(mime: QMimeData) -> Path | None:
    """The local file that is dragged, if it is exactly one."""
    urls = mime.urls()
    if len(urls) == 1 and urls[0].isLocalFile():
        return Path(urls[0].toLocalFile())
    return None


class FileDropArea(QFrame):
    """As high as a button. Other files are refused while they are still being dragged."""

    file_dropped = Signal(Path)

    def __init__(self, text: str, extensions: Sequence[str]) -> None:
        super().__init__()
        self._extensions = tuple(extensions)
        self.setProperty("surface", "drop")
        self.setAccessibleName(text)
        self.setAcceptDrops(True)
        self.setFixedHeight(Size.CONTROL)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setToolTip(tooltip(f"Supported files: {', '.join(self._extensions)}"))
        row = QHBoxLayout(self)
        row.setContentsMargins(Space.SM, 0, Space.SM, 0)
        row.setSpacing(Space.SM)
        row.addStretch()
        row.addWidget(IconLabel("file-up"), 0, Qt.AlignmentFlag.AlignVCenter)
        row.addWidget(label(text, "secondary"))
        row.addStretch()

    def _supported(self, event: QDropEvent) -> Path | None:
        path = dropped_file(event.mimeData())
        return path if path and path.suffix.lower() in self._extensions else None

    def _highlight(self, on: bool) -> None:
        if bool(self.property("active")) != on:
            self.setProperty("active", on)
            restyle(self)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if self._supported(event):
            event.acceptProposedAction()
            self._highlight(True)
        else:
            event.ignore()

    def dragLeaveEvent(self, event: QDragLeaveEvent) -> None:
        self._highlight(False)

    def dropEvent(self, event: QDropEvent) -> None:
        self._highlight(False)
        if path := self._supported(event):
            event.acceptProposedAction()
            self.file_dropped.emit(path)
