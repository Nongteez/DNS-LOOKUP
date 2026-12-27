"""Choose, replace and remove an optional logo. Used by the dialogs that have one."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from PySide6.QtWidgets import QFileDialog, QHBoxLayout, QWidget

from dns_inspector.core.errors import AppError
from dns_inspector.services.logo_service import EXTENSIONS, MAX_BYTES, LogoService
from dns_inspector.ui.components.basic import Button, label
from dns_inspector.ui.components.provider_logo import LogoImages, ProviderLogo
from dns_inspector.ui.themes.tokens import Size, Space


class LogoPicker:
    """The widgets, which a dialog places itself. `store` keeps a new image when it saves."""

    def __init__(
        self,
        parent: QWidget,
        images: LogoImages,
        logos: LogoService,
        *,
        provider: str = "",
        logo_id: str = "",
        name: str = "",
        fallback: str = "cloud",
    ) -> None:
        self.changed: Callable[[], object] = lambda: None  # an image was chosen or removed
        self._logos = logos
        self._provider, self._name = provider, name
        self._stored, self._new = logo_id, b""
        self.logo = ProviderLogo(images, Size.LOGO_LARGE, fallback)
        self.upload = Button("Upload Image…", "upload", on_click=self._choose)
        self.remove = Button("Remove Image", "trash-2", "ghost", on_click=self.remove_image)
        for button in (self.upload, self.remove):
            button.setAutoDefault(False)
            button.setParent(parent)  # without one, showing it would open a window
        self.error = label("", "error", wrap=True)
        self.error.hide()
        self.row = QHBoxLayout()
        self.row.setSpacing(Space.SM)
        self.row.addWidget(self.upload)
        self.row.addWidget(self.remove)
        self.hint = label(
            f"Optional. PNG, JPG or SVG, up to {MAX_BYTES // 1024 // 1024} MB", "caption"
        )
        self.row.addWidget(self.hint)
        self.row.addStretch()
        self._show()

    def _show(self) -> None:
        own = bool(self._new or self._stored)
        self.logo.show_logo(self._provider, self._stored, self._name)
        if self._new:
            self.logo.show_preview(self._new)
        self.upload.setText("Replace Image…" if own else "Upload Image…")
        self.remove.setVisible(own)

    def _choose(self) -> None:
        kinds = " ".join(f"*{e}" for e in EXTENSIONS)
        name, _ = QFileDialog.getOpenFileName(
            self.upload.window(), "Choose a logo", "", f"Images ({kinds})"
        )
        if name:
            self.use_image(Path(name))

    def use_image(self, path: Path) -> None:
        try:
            self._new = self._logos.read_file(path)
        except AppError as exc:
            self._explain(str(exc))
        else:
            self._explain("")
            self._show()
            self.changed()

    def remove_image(self) -> None:
        """Only the owner forgets the image; what already refers to it still shows it."""
        self._stored, self._new = "", b""
        self._explain("")
        self._show()
        self.changed()

    def _explain(self, text: str) -> None:
        self.error.setText(text)
        self.error.setVisible(bool(text))

    def store(self) -> str:
        """The ID of the image, or nothing. A second attempt does not store it again."""
        if self._new:
            self._stored = self._logos.save(self._new)
            self._new = b""
        return self._stored
