"""Dialog frame plus message, confirmation and name dialogs."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtWidgets import QDialog, QHBoxLayout, QLineEdit, QVBoxLayout, QWidget

from waf_dns_inspector.core.errors import AppError
from waf_dns_inspector.ui.components.basic import Button, label, restyle
from waf_dns_inspector.ui.themes.tokens import Space


class Dialog(QDialog):
    """Title, optional text, `body` for content and a right-aligned button row."""

    def __init__(
        self, parent: QWidget | None, title: str, text: str = "", *, width: int = 440
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumWidth(width)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(Space.XL, Space.XL, Space.XL, Space.LG)
        outer.setSpacing(Space.MD)
        outer.addWidget(label(title, "section"))
        if text:
            outer.addWidget(label(text, "secondary", wrap=True, selectable=True))
        self.body = QVBoxLayout()
        self.body.setSpacing(Space.SM)
        outer.addLayout(self.body, 1)
        self._buttons = QHBoxLayout()
        self._buttons.setSpacing(Space.SM)
        self._buttons.addStretch()
        outer.addLayout(self._buttons)

    def done(self, result: int) -> None:
        super().done(result)
        self.deleteLater()  # after the caller has read the outcome

    def add_button(
        self,
        text: str,
        variant: str = "",
        on_click: Callable[[], object] | None = None,
        *,
        default: bool = False,
    ) -> Button:
        button = Button(text, variant=variant, on_click=on_click or self.reject)
        button.setAutoDefault(default)
        button.setDefault(default)
        self._buttons.addWidget(button)
        return button


def show_error(parent: QWidget | None, message: str, title: str = "That did not work") -> None:
    dialog = Dialog(parent, title, message)
    dialog.add_button("Close", "primary", default=True)
    dialog.exec()


def confirm(
    parent: QWidget | None,
    title: str,
    text: str,
    action: str,
    *,
    danger: bool = False,
    cancel_first: bool = False,
) -> bool:
    """Ask before doing something.

    Enter chooses Cancel for destructive actions and with `cancel_first`.
    """
    dialog = Dialog(parent, title, text)
    careful = danger or cancel_first
    dialog.add_button("Cancel", default=careful)
    dialog.add_button(action, "danger" if danger else "primary", dialog.accept, default=not careful)
    return dialog.exec() == QDialog.DialogCode.Accepted


class NameDialog(Dialog):
    """Ask for a name; stays open and explains when it is refused."""

    def __init__(
        self,
        parent: QWidget | None,
        title: str,
        action: str,
        submit: Callable[[str], object],
        name: str = "",
        *,
        what: str = "Profile name",
        example: str = "Production Internal WAF",
    ) -> None:
        super().__init__(parent, title)
        self._submit = submit
        self.result_value: object = None
        self.body.addWidget(label(what, "strong"))
        self.input = QLineEdit(name)
        self.input.setAccessibleName(what)
        self.input.setPlaceholderText(f"For example: {example}")
        self.input.setMaxLength(200)
        self.input.selectAll()
        self.input.textChanged.connect(self._clear_error)
        self.body.addWidget(self.input)
        self.error = label("", "error", wrap=True)
        self.body.addWidget(self.error)
        self.add_button("Cancel")
        self.submit_button = self.add_button(action, "primary", self._try, default=True)
        self.input.setFocus()

    def _clear_error(self) -> None:
        self._show_error("")

    def _show_error(self, text: str) -> None:
        self.error.setText(text)
        self.input.setProperty("invalid", bool(text))
        restyle(self.input)

    def _try(self) -> None:
        try:
            self.result_value = self._submit(self.input.text())
        except AppError as exc:
            self._show_error(str(exc))
            self.input.setFocus()
        else:
            self.accept()
