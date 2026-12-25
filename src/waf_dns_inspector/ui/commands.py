"""Window commands: shortcuts on Windows, a native menu bar on macOS."""

from __future__ import annotations

import sys
from collections.abc import Callable
from dataclasses import dataclass

from PySide6.QtGui import QAction, QKeySequence, QShortcut
from PySide6.QtWidgets import QMainWindow, QMenuBar

from waf_dns_inspector import APP_NAME

IS_MAC = sys.platform == "darwin"
RUN_KEYS = "Ctrl+R" if IS_MAC else "F5"
CLICK_TO_ADD = "\u2318-click" if IS_MAC else "Ctrl+click"

_ROLES = {
    "About": QAction.MenuRole.AboutRole,
    "Settings": QAction.MenuRole.PreferencesRole,
    "Quit": QAction.MenuRole.QuitRole,
}


@dataclass(frozen=True, slots=True)
class Command:
    menu: str
    text: str
    run: Callable[[], object]
    keys: tuple[str, ...] = ()  # "Ctrl" is the Command key on macOS


def keys_text(keys: str) -> str:
    """The shortcut as this system writes it."""
    return QKeySequence(keys).toString(QKeySequence.SequenceFormat.NativeText)


def add_shortcuts(window: QMainWindow, commands: list[Command]) -> None:
    for command in commands:
        for keys in command.keys:
            QShortcut(QKeySequence(keys), window, activated=command.run)


def build_menu_bar(commands: list[Command]) -> QMenuBar:
    """macOS moves About, Settings and Quit to the application menu by their role."""
    bar = QMenuBar()
    menus = {}
    for command in commands:
        if not command.menu:
            continue
        menu = menus.get(command.menu) or bar.addMenu(command.menu)
        menus[command.menu] = menu
        action = menu.addAction(command.text)
        action.setMenuRole(_ROLES.get(command.text.split()[0].rstrip("…"), QAction.MenuRole.NoRole))
        action.setShortcuts([QKeySequence(keys) for keys in command.keys])
        action.triggered.connect(lambda _=False, run=command.run: run())
    return bar


ABOUT_TITLE = f"About {APP_NAME}"
