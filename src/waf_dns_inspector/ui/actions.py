"""UI actions shared by several pages."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from pathlib import Path

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QMenu, QWidget

from waf_dns_inspector.app import AppContext
from waf_dns_inspector.models.inspection import InspectionSession
from waf_dns_inspector.models.lookup_result import LookupResult
from waf_dns_inspector.services.export_service import ExportFormat
from waf_dns_inspector.ui.dialogs.base import show_error
from waf_dns_inspector.ui.themes.theme import theme
from waf_dns_inspector.workers.task import run_in_background

Notify = Callable[..., None]  # (text, action label, callback)

FORMATS = (
    (ExportFormat.XLSX, "Excel workbook (.xlsx)", "file-spreadsheet"),
    (ExportFormat.CSV, "CSV (.csv)", "file-text"),
    (ExportFormat.TXT, "Raw output (.txt)", "file-text"),
)


def open_folder(path: Path) -> None:
    QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))


def export_results(
    owner: QWidget,
    context: AppContext,
    fmt: ExportFormat,
    session: InspectionSession,
    results: Sequence[LookupResult],
    scope: str,
    notify: Notify,
) -> None:
    folder = context.storage.layout.exports

    def done(paths: list[Path]) -> None:
        extra = " and a raw output file" if len(paths) > 1 else ""
        notify(f"Saved {paths[0].name}{extra}", "Open folder", lambda: open_folder(paths[0].parent))

    run_in_background(
        owner,
        lambda: context.exports.export(folder, fmt, session, results, scope),
        done,
        lambda message: show_error(owner, message, "Export failed"),
    )


def add_format_actions(menu: QMenu, run: Callable[[ExportFormat], object]) -> None:
    for fmt, text, icon in FORMATS:
        action = menu.addAction(theme().icon(icon), text)
        action.triggered.connect(lambda _=False, f=fmt: run(f))
