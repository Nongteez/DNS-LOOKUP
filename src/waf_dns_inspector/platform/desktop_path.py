"""Locate the storage folder, including redirected Desktop folders."""

from __future__ import annotations

import json
import os
from pathlib import Path

from PySide6.QtCore import QStandardPaths

from waf_dns_inspector import APP_NAME

_CLOUD_MARKERS = {
    "onedrive": "OneDrive",
    "mobile documents": "iCloud Drive",
    "clouddocs": "iCloud Drive",
    "dropbox": "Dropbox",
    "google drive": "Google Drive",
}


def default_storage_dir() -> Path:
    location = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DesktopLocation)
    return Path(location or Path.home()) / APP_NAME


def _pointer_file() -> Path:
    """Small per-user file that remembers which storage folder was chosen."""
    location = QStandardPaths.writableLocation(
        QStandardPaths.StandardLocation.GenericConfigLocation
    )
    return Path(location) / APP_NAME / "location.json"


def load_storage_choice() -> Path | None:
    try:
        value = json.loads(_pointer_file().read_text("utf-8"))["storage_dir"]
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
