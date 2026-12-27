"""Application settings: theme, storage, backups and information."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QButtonGroup,
    QFileDialog,
    QHBoxLayout,
    QRadioButton,
    QVBoxLayout,
    QWidget,
)

from dns_inspector import APP_NAME, TAGLINE, __version__
from dns_inspector.app import AppContext
from dns_inspector.core.errors import AppError
from dns_inspector.platform.command_runner import find_nslookup
from dns_inspector.platform.desktop_path import cloud_service_for
from dns_inspector.ui.actions import Notify, open_folder
from dns_inspector.ui.components.basic import Banner, Button, label, panel, scroll
from dns_inspector.ui.dialogs.base import confirm, show_error
from dns_inspector.ui.dialogs.storage_dialog import pick_storage_folder
from dns_inspector.ui.themes.theme import theme
from dns_inspector.ui.themes.tokens import Space

_THEMES = (("system", "Same as system"), ("light", "Light"), ("dark", "Dark"))


ABOUT_TEXT = (
    "Uses Qt and PySide6 (LGPL 3), openpyxl (MIT), defusedxml (PSF) and Lucide icons (ISC)."
)


class SettingsPage(QWidget):
    data_replaced = Signal()
    before_data_change = Signal()

    def __init__(self, context: AppContext, notify: Notify) -> None:
        super().__init__()
        self.setObjectName("page")
        self._context = context
        self._notify = notify
        outer = QVBoxLayout(self)
        outer.setContentsMargins(Space.XL, Space.XL, Space.XL, Space.LG)
        outer.setSpacing(Space.LG)
        outer.addWidget(label("Settings", "title"))
        body = QWidget()
        body.setMaximumWidth(760)
        column = QVBoxLayout(body)
        column.setContentsMargins(0, 0, Space.SM, 0)
        column.setSpacing(Space.LG)
        for section in (self._appearance(), self._storage(), self._backup(), self._about()):
            column.addWidget(section)
        column.addStretch()
        area = scroll(body)
        area.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        outer.addWidget(area, 1)
        self.refresh()

    def _appearance(self) -> QWidget:
        frame, box = panel()
        box.addWidget(label("Theme", "section"))
        row = QHBoxLayout()
        row.setSpacing(Space.XL)
        self._theme_group = QButtonGroup(self)
        self.theme_buttons: dict[str, QRadioButton] = {}
        for mode, text in _THEMES:
            button = QRadioButton(text)
            button.setChecked(self._context.settings.values.theme == mode)
            button.toggled.connect(lambda on, m=mode: on and self._set_theme(m))
            self._theme_group.addButton(button)
            self.theme_buttons[mode] = button
            row.addWidget(button)
        row.addStretch()
        box.addLayout(row)
        return frame

    def _storage(self) -> QWidget:
        frame, box = panel()
        box.addWidget(label("Storage folder", "section"))
        box.addWidget(
            label(
                "Profiles, DNS results, reports and logs stay in this folder. The application has "
                "no telemetry. It sends only what you start: DNS queries, and Direct Access "
                "requests to the endpoints you entered.",
                "secondary",
                wrap=True,
            )
        )
        self.folder = label("", "mono", wrap=True, selectable=True)
        box.addWidget(self.folder)
        self.cloud = Banner("warning")
        box.addWidget(self.cloud)
        row = QHBoxLayout()
        row.addWidget(
            Button(
                "Open Storage Folder",
                "folder-open",
                on_click=lambda: open_folder(self._context.storage.layout.root),
            )
        )
        row.addWidget(Button("Change Location…", "folder", on_click=self._change_location))
        row.addStretch()
        box.addLayout(row)
        return frame

    def _backup(self) -> QWidget:
        frame, box = panel()
        box.addWidget(label("Backup", "section"))
        box.addWidget(
            label(
                "The database is backed up once a day when the application starts, and before a "
                "restore or an update. The last ten of each kind are kept; backups you create are "
                "never removed.",
                "secondary",
                wrap=True,
            )
        )
        row = QHBoxLayout()
        row.addWidget(Button("Back Up Now", "archive", on_click=self._create_backup))
        row.addWidget(Button("Restore…", "rotate-ccw", on_click=self._choose_backup))
        row.addStretch()
        box.addLayout(row)
        return frame

    def _about(self) -> QWidget:
        frame, box = panel()
        box.addWidget(label("About", "section"))
        box.addWidget(label(f"{APP_NAME} {__version__}"))
        box.addWidget(label(TAGLINE, "secondary"))
        tool = find_nslookup()
        if tool:
            box.addWidget(label(f"nslookup: {tool}", "secondary", selectable=True, wrap=True))
        else:
            box.addWidget(
                Banner("danger", "The nslookup command was not found, so lookups cannot run.")
            )
        box.addWidget(label(ABOUT_TEXT, "caption", wrap=True))
        return frame

    def refresh(self) -> None:
        root = self._context.storage.layout.root
        self.folder.setText(str(root))
        service = cloud_service_for(root)
        self.cloud.setVisible(bool(service))
        self.cloud.text.setText(
            f"This folder appears to be synchronised by {service}, so copies of your DNS data may "
            "be uploaded to that account."
        )

    def _set_theme(self, mode: str) -> None:
        self._context.settings.values.theme = mode
        self._context.settings.save()
        theme().apply(mode)

    def _blocked(self) -> bool:
        if self._context.inspections.is_running or self._context.direct_runs.is_running:
            show_error(self, "Wait for the running inspection or cancel it first.", "Not now")
            return True
        return False

    def _change_location(self) -> None:
        if self._blocked():
            return
        root = pick_storage_folder(self, self._context.storage.layout.root.parent)
        if root:
            self.move_storage(root)

    def move_storage(self, root: Path) -> None:
        existing = self._context.storage.has_existing_data(root)
        text = (
            f"{root}\n\nThis folder already holds {APP_NAME} data. That data will be opened; "
            "nothing is copied into it."
            if existing
            else f"{root}\n\nThe database, preferences and logos will be copied there."
        )
        text += (
            "\n\nThe current folder is left as it is, including exported reports. Delete it "
            "yourself if you no longer need it."
        )
        if not confirm(self, "Change storage folder?", text, "Change Folder"):
            return
        self.before_data_change.emit()
        try:
            self._context.storage.move_to(root)
        except AppError as exc:
            show_error(self, str(exc))
        else:
            self._notify("Storage folder changed")
        self.refresh()
        self.data_replaced.emit()

    def _create_backup(self) -> None:
        try:
            path = self._context.storage.db.backup()
        except AppError as exc:
            show_error(self, str(exc))
        else:
            self._notify(f"Saved {path.name}", "Open folder", lambda: open_folder(path.parent))

    def _choose_backup(self) -> None:
        if self._blocked():
            return
        folder = str(self._context.storage.layout.backups)
        name, _ = QFileDialog.getOpenFileName(self, "Restore a backup", folder, "Backups (*.db)")
        if name:
            self.restore(Path(name))

    def restore(self, path: Path) -> None:
        if not confirm(
            self,
            "Replace all current data?",
            f"All profiles and inspections will be replaced with the contents of {path.name}. "
            "The current data is backed up first.",
            "Restore",
            danger=True,
        ):
            return
        self.before_data_change.emit()
        try:
            safety = self._context.storage.db.restore(path)
            self._context.history.recover_interrupted()
        except AppError as exc:
            show_error(self, str(exc))
        else:
            self._notify(f"Restored. Previous data: {safety.name}")
        self.data_replaced.emit()
