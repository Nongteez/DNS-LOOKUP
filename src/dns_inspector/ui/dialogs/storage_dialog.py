"""First-launch privacy notice and choice of the storage folder."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import QFileDialog, QWidget

from dns_inspector import APP_NAME, FORMER_NAME
from dns_inspector.platform.desktop_path import cloud_service_for
from dns_inspector.storage.layout import StorageLayout
from dns_inspector.ui.components.basic import Banner, label
from dns_inspector.ui.dialogs.base import Dialog


def pick_storage_folder(parent: QWidget | None, start: Path) -> Path | None:
    """Ask for a parent folder; the application folder is created inside it."""
    chosen = QFileDialog.getExistingDirectory(parent, "Choose a storage location", str(start))
    if not chosen:
        return None
    path = Path(chosen)
    is_ours = path.name in (APP_NAME, FORMER_NAME) or StorageLayout(path).has_data()
    return path if is_ours else path / APP_NAME


class StorageDialog(Dialog):
    def __init__(self, path: Path, note: str = "") -> None:
        super().__init__(
            None,
            "Where your data is stored",
            "Profiles, DNS results and reports stay in a folder on this computer. The application "
            "sends nothing to any service except the DNS queries that you start.",
            width=520,
        )
        self.path = path
        if note:
            self.body.addWidget(Banner("warning", note))
        self.body.addWidget(label("Storage folder", "strong"))
        self._folder = label("", "mono", wrap=True, selectable=True)
        self.body.addWidget(self._folder)
        self._cloud = Banner("warning")
        self.body.addWidget(self._cloud)
        self.body.addWidget(label("You can change this later in Settings.", "caption"))
        self.body.addStretch()
        self.add_button("Choose another folder…", on_click=self._choose)
        self.add_button("Use this folder", "primary", self.accept, default=True)
        self._show()

    def _show(self) -> None:
        self._folder.setText(str(self.path))
        service = cloud_service_for(self.path)
        self._cloud.setVisible(bool(service))
        self._cloud.text.setText(
            f"This folder appears to be synchronised by {service}. Copies of your DNS data would "
            "be uploaded to that account. Choose another folder if policy does not allow this."
        )
        # Wrapped labels report too much height before their width is known.
        self.layout().activate()
        self.resize(self.minimumWidth(), self.layout().totalHeightForWidth(self.minimumWidth()))

    def _choose(self) -> None:
        if chosen := pick_storage_folder(self, self.path.parent):
            self.path = chosen
            self._show()
