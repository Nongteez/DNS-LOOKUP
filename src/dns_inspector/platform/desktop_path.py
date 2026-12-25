"""Locate the storage folder, including redirected Desktop folders."""

from __future__ import annotations

import json
import os
from pathlib import Path

from PySide6.QtCore import QStandardPaths

from dns_inspector import APP_NAME, FORMER_NAME

_CLOUD_MARKERS = {
    "onedrive": "OneDrive",
    "mobile documents": "iCloud Drive",
    "clouddocs": "iCloud Drive",
    "dropbox": "Dropbox",
    "google drive": "Google Drive",
}


def _desktop() -> Path:
    location = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DesktopLocation)
    return Path(location or Path.home())


def default_storage_dir() -> Path:
    return _desktop() / APP_NAME


def fallback_storage_dir() -> Path:
    """The system's place for application data, for when the Desktop cannot be used."""
    location = QStandardPaths.StandardLocation.GenericDataLocation
    return Path(QStandardPaths.writableLocation(location)) / APP_NAME


def startup_log() -> Path:
    """For errors that happen before the storage folder and its log are open."""
    return _config_dir() / APP_NAME / "startup-error.log"


def _config_dir() -> Path:
    return Path(
        QStandardPaths.writableLocation(QStandardPaths.StandardLocation.GenericConfigLocation)
    )


def _pointer_file(name: str = APP_NAME) -> Path:
    """Small per-user file that remembers which storage folder was chosen."""
    return _config_dir() / name / "location.json"


def load_storage_choice() -> Path | None:
    return _read_pointer(_pointer_file())


def former_storage_dirs() -> list[Path]:
    """Where the application stored data under its former name: the chosen folder, the default."""
    chosen = _read_pointer(_pointer_file(FORMER_NAME))
    default = _desktop() / FORMER_NAME
    return [default] if chosen in (None, default) else [chosen, default]


def _read_pointer(pointer: Path) -> Path | None:
    try:
        value = json.loads(pointer.read_text("utf-8"))["storage_dir"]
        path = Path(value)
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return path if path.is_absolute() else None


def save_storage_choice(path: Path) -> None:
    pointer = _pointer_file()
    pointer.parent.mkdir(parents=True, exist_ok=True)
    pointer.write_text(json.dumps({"storage_dir": str(path)}), "utf-8")


def cloud_service_for(path: Path) -> str | None:
    """Best guess at the cloud service that synchronises this path."""
    lowered = str(path).lower()
    for marker, name in _CLOUD_MARKERS.items():
        if marker in lowered:
            return name
    home = Path.home()
    icloud_desktop = home / "Library/Mobile Documents/com~apple~CloudDocs/Desktop"
    if os.name == "posix" and icloud_desktop.exists() and path.is_relative_to(home / "Desktop"):
        return "iCloud Drive"
    return None
