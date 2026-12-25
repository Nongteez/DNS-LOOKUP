"""The unchanged output of nslookup, with a button that copies it."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QHBoxLayout, QPlainTextEdit, QVBoxLayout, QWidget

from dns_inspector.models.lookup_result import LookupResult
from dns_inspector.ui.components.basic import Button, label
from dns_inspector.ui.themes.tokens import Space


class RawOutput(QWidget):
    copied = Signal(str)

    def __init__(self) -> None:
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(Space.SM)
        top = QHBoxLayout()
        top.addWidget(label("Raw nslookup output", "strong"))
        top.addStretch()
        self.copy_button = Button("Copy Raw Output", "copy", "ghost", on_click=self._copy)
        top.addWidget(self.copy_button)
        layout.addLayout(top)
        self.edit = QPlainTextEdit()
        self.edit.setReadOnly(True)
        self.edit.setAccessibleName("Raw nslookup output")
        self.edit.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.edit.setTabChangesFocus(True)
        self.edit.setMinimumHeight(200)
        layout.addWidget(self.edit, 1)

    def show_result(self, result: LookupResult | None) -> None:
        raw = result.raw_output if result else ""
        if self.edit.toPlainText() != raw:
            self.edit.setPlainText(raw)
        waiting = result is not None and not result.is_final
        self.edit.setPlaceholderText("Waiting for the lookup." if waiting else "No output.")
        self.copy_button.setEnabled(bool(raw))

    def _copy(self) -> None:
        QGuiApplication.clipboard().setText(self.edit.toPlainText())
        self.copied.emit("Raw output copied")
