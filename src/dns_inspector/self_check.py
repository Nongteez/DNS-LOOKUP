"""Start check for packaged builds: proves that the bundled parts load. Sends no DNS query."""

from __future__ import annotations

import tempfile
from pathlib import Path

from openpyxl import Workbook
from PySide6.QtWidgets import QApplication

from dns_inspector.app import AppContext
from dns_inspector.platform.command_runner import find_nslookup
from dns_inspector.services.import_service import read_table
from dns_inspector.ui.main_window import MainWindow
from dns_inspector.ui.themes.theme import theme


def run_self_check(window: MainWindow, context: AppContext) -> list[str]:
    """Draw every main page in both themes and read an Excel file. Returns the problems."""
    problems = []
    for mode in ("light", "dark"):
        theme().apply(mode)
        for page in range(window.pages.count()):
            window.navigate(page)
            QApplication.processEvents()
            if window.grab().isNull():
                problems.append(f"Page {page} was not drawn in the {mode} theme")
    if window.windowIcon().isNull() or theme().icon("folder").isNull():
        problems.append("The icons are missing")
    if not find_nslookup():
        problems.append("nslookup was not found")
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "check.xlsx"
        book = Workbook()
        book.active.append(["example.com"])
        book.save(path)
        if "example.com" not in str(read_table(path)):
            problems.append("An Excel file could not be read")
    if not context.storage.layout.database.is_file():
        problems.append("The database was not created")
    return problems
