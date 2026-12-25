"""Create or edit a reference profile: name, logo and reference data."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFileDialog, QGridLayout, QHBoxLayout, QLineEdit, QVBoxLayout, QWidget

from dns_inspector.analysis.base_analyzer import ConfigField, RuleAnalyzer
from dns_inspector.analysis.providers import provider_preset
from dns_inspector.core.errors import AppError
from dns_inspector.services.logo_service import EXTENSIONS, MAX_BYTES, LogoService
from dns_inspector.ui.components.basic import Button, label, restyle
from dns_inspector.ui.components.editor import LineEditor
from dns_inspector.ui.components.provider_logo import LogoImages, ProviderLogo
from dns_inspector.ui.dialogs.base import Dialog
from dns_inspector.ui.themes.tokens import Size, Space

type Save = Callable[[str, dict[str, str]], object]


class ReferenceDialog(Dialog):
    """`save` gets the name and the values. An error from it is shown and the dialog stays.

    The text is kept as typed, including invalid lines, like in the panel. A new image is
    stored only when the profile is saved.
    """

    def __init__(
        self,
        parent: QWidget | None,
        title: str,
        action: str,
        module: RuleAnalyzer,
        images: LogoImages,
        logos: LogoService,
        save: Save,
        *,
        name: str = "",
        values: dict[str, str] | None = None,
    ) -> None:
        super().__init__(parent, title, width=720)
        self._module, self._logos, self._save_profile = module, logos, save
        self._values = dict(values or {})
        self._provider = self._values.get("provider") or module.default_provider
        self._new_logo = b""
        self.result_value: object = None

        self.logo = ProviderLogo(images, Size.LOGO_LARGE)
        self.upload = Button("Upload Image…", "upload", on_click=self._choose)
        self.remove = Button("Remove Image", "trash-2", "ghost", on_click=self.remove_image)
        self.name = QLineEdit(name)
        self.name.setAccessibleName("Profile name")
        self.name.setPlaceholderText("For example: Partner CDN")
        self.name.setMaxLength(200)
        self.name.textChanged.connect(self._name_changed)
        self.name_error = label("", "error", wrap=True)
        self.name_error.hide()
        self.logo_error = label("", "error", wrap=True)
        self.logo_error.hide()

        top = QHBoxLayout()
        top.setSpacing(Space.LG)
        top.addWidget(self.logo)
        side = QVBoxLayout()
        side.setSpacing(Space.XS)
        side.addWidget(label("Profile name", "strong"))
        side.addWidget(self.name)
        side.addWidget(self.name_error)
        row = QHBoxLayout()
        row.setSpacing(Space.SM)
        row.addWidget(self.upload)
        row.addWidget(self.remove)
        row.addWidget(
            label(f"Optional. PNG, JPG or SVG, up to {MAX_BYTES // 1024 // 1024} MB", "caption")
        )
        row.addStretch()
        side.addLayout(row)
        side.addWidget(self.logo_error)
        top.addLayout(side, 1)
        self.body.addLayout(top)
        if preset := provider_preset(self._provider):
            self.body.addWidget(
                label(f"Matches of this profile are shown as {preset.name}.", "caption", wrap=True)
            )

        self.editors: dict[str, LineEditor | QLineEdit] = {}
        self.messages = {}
        grid = QGridLayout()
        grid.setHorizontalSpacing(Space.LG)
        grid.setVerticalSpacing(Space.SM)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        for index, field in enumerate(module.fields):
            grid.addLayout(self._field(field), index // 2, index % 2)
        grid.setRowStretch(0, 1)
        self.body.addLayout(grid, 1)
        self.add_button("Cancel")
        self.save_button = self.add_button(action, "primary", self._try, default=True)
        self._show_logo()
        self._check()
        self.name.setFocus()

    def _field(self, field: ConfigField) -> QVBoxLayout:
        column = QVBoxLayout()
        column.setSpacing(Space.XS)
        column.addWidget(label(field.label, "strong"))
        text = self._values.get(field.key, "")
        if field.kind.is_rules:
            hint = label(field.hint, "caption", wrap=True)
            hint.setAlignment(Qt.AlignmentFlag.AlignTop)
            hint.setMinimumHeight(2 * hint.fontMetrics().lineSpacing())  # editors side by side
            column.addWidget(hint)
            editor = LineEditor(field.label, field.placeholder)
            editor.setMinimumHeight(120)
            editor.setPlainText(text)
            column.addWidget(editor, 1)
        else:
            editor = QLineEdit(text)
            editor.setAccessibleName(field.label)
            editor.setPlaceholderText(field.placeholder)
            column.addWidget(editor)
        editor.textChanged.connect(self._check)
        self.editors[field.key] = editor
        self.messages[field.key] = label("", "error", wrap=True)
        column.addWidget(self.messages[field.key])
        return column

    def values(self) -> dict[str, str]:
        typed = {
            key: e.toPlainText() if isinstance(e, LineEditor) else e.text()
            for key, e in self.editors.items()
        }
        return self._values | typed

    def _check(self) -> None:
        checks = self._module.check(self.values())
        for field in self._module.fields:
            check, editor = checks[field.key], self.editors[field.key]
            if isinstance(editor, LineEditor):
                editor.set_marks(
                    [(e.line, "danger_soft") for e in check.errors]
                    + [(d.line, "warning_soft") for d in check.duplicates]
                )
            text = ""
            if check.errors:
                first = check.errors[0]
                where = f"Line {first.line}: " if field.kind.is_rules else ""
                text = where + first.message
            self.messages[field.key].setText(text)
            self.messages[field.key].setVisible(bool(text))

    # -- logo --------------------------------------------------------------------------

    def _show_logo(self) -> None:
        own = bool(self._new_logo or self._values.get("logo"))
        self.logo.show_logo(self._provider, self._values.get("logo", ""), self.name.text())
        if self._new_logo:
            self.logo.show_preview(self._new_logo)
        self.upload.setText("Replace Image…" if own else "Upload Image…")
        self.remove.setVisible(own)

    def _choose(self) -> None:
        kinds = " ".join(f"*{e}" for e in EXTENSIONS)
        name, _ = QFileDialog.getOpenFileName(self, "Choose a logo", "", f"Images ({kinds})")
        if name:
            self.use_image(Path(name))

    def use_image(self, path: Path) -> None:
        try:
            self._new_logo = self._logos.read_file(path)
        except AppError as exc:
            self._explain(self.logo_error, str(exc))
        else:
            self._explain(self.logo_error, "")
            self._show_logo()

    def remove_image(self) -> None:
        """Only the profile forgets the image; finished analyses still show it."""
        self._new_logo = b""
        self._values.pop("logo", None)
        self._explain(self.logo_error, "")
        self._show_logo()

    # -- saving ------------------------------------------------------------------------

    @staticmethod
    def _explain(message, text: str) -> None:
        message.setText(text)
        message.setVisible(bool(text))

    def _name_changed(self) -> None:
        self._name_problem("")

    def _name_problem(self, text: str) -> None:
        self._explain(self.name_error, text)
        self.name.setProperty("invalid", bool(text))
        restyle(self.name)

    def _try(self) -> None:
        values = self.values()
        try:
            if self._new_logo:
                values["logo"] = self._logos.save(self._new_logo)
                # A second attempt after a refused name must not store it again.
                self._values["logo"], self._new_logo = values["logo"], b""
            self.result_value = self._save_profile(self.name.text(), values)
        except AppError as exc:
            self._name_problem(str(exc))
            self.name.setFocus()
        else:
            self.accept()
