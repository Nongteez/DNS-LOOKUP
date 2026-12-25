"""Offers to copy data that was stored under the application's former name."""

from __future__ import annotations

from pathlib import Path

from dns_inspector import APP_NAME, FORMER_NAME
from dns_inspector.services.storage_migration import copy_storage
from dns_inspector.storage.layout import StorageLayout
from dns_inspector.ui.components.basic import Banner, label
from dns_inspector.ui.dialogs.base import Dialog
from dns_inspector.workers.task import run_in_background


class FormerStorageDialog(Dialog):
    """`path` is the chosen folder after the dialog was accepted."""

    def __init__(self, former: Path, target: Path) -> None:
        both = StorageLayout(target).database.exists()
        super().__init__(
            None,
            "Two data folders were found" if both else f"{FORMER_NAME} is now {APP_NAME}",
            "Choose the folder to open. Nothing is copied, merged or deleted."
            if both
            else "Your data can be copied to a folder with the new name: profiles, inspection "
            "history, analyses, reports, backups and settings. The copy is checked and an extra "
            "backup of the database is added. The earlier folder stays as it is.",
            width=560,
        )
        self.path = former
        self._former = former
        self._target = target
        self._busy = False
        for name, path in (("Earlier folder", former), ("New folder", target)):
            self.body.addWidget(label(name, "strong"))
            self.body.addWidget(label(str(path), "mono", wrap=True, selectable=True))
        self._message = Banner("danger")
        self._message.hide()
        self.body.addWidget(self._message)
        self.body.addStretch()
        self._keep = self.add_button("Use Earlier Folder", on_click=self._use_former)
        self._new = self.add_button(
            "Use New Folder" if both else "Copy to New Folder",
            "primary",
            self._use_target if both else self._copy,
            default=True,
        )

    def _use_former(self) -> None:
        self.path = self._former
        self.accept()

    def _use_target(self) -> None:
        self.path = self._target
        self.accept()

    def _copy(self) -> None:
        self._set_busy(True)
        former, target = self._former, self._target
        run_in_background(
            self, lambda: copy_storage(former, target), lambda _: self._copied(), self._failed
        )

    def _copied(self) -> None:
        self._set_busy(False)
        self._use_target()

    def _failed(self, message: str) -> None:
        self._set_busy(False)
        self._message.text.setText(message)
        self._message.show()

    def _set_busy(self, busy: bool) -> None:
        self._busy = busy
        self._keep.setEnabled(not busy)
        self._new.setEnabled(not busy)
        self._new.setText("Copying…" if busy else "Copy to New Folder")

    def reject(self) -> None:
        if not self._busy:  # a copy in progress always ends by itself
            super().reject()
