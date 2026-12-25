"""Facts for the diagnostic log: program, operating system and build. No user or network data."""

from __future__ import annotations

import json
import platform
import sys
from pathlib import Path

from PySide6 import __version__ as qt_version

from dns_inspector import APP_NAME, __version__


def is_packaged() -> bool:
    return bool(getattr(sys, "frozen", False))


def _build() -> str:
    """The source revision a package was built from; the build writes this file."""
    if not is_packaged():
        return "source"
    try:
        info = json.loads((Path(sys._MEIPASS) / "build-info.json").read_text("utf-8"))  # type: ignore[attr-defined]
        return f"package {info['revision']}"
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return "package of unknown origin"


def describe() -> str:
    system = "macOS" if sys.platform == "darwin" else platform.system()
    release = platform.mac_ver()[0] if sys.platform == "darwin" else platform.version()
    return (
        f"{APP_NAME} {__version__} ({_build()}), {system} {release} {platform.machine()}, "
        f"Python {platform.python_version()}, Qt {qt_version}"
    )
