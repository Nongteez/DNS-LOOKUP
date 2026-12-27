"""Start check for packaged builds: proves that the bundled parts work.

It sends no DNS query unless a domain is given on the command line.
"""

from __future__ import annotations

import logging
import tempfile
import threading
from pathlib import Path

from PySide6.QtWidgets import QApplication

from dns_inspector.analysis.providers import PRESETS
from dns_inspector.app import AppContext
from dns_inspector.core.clock import utc_now
from dns_inspector.core.dns_resolver import NslookupResolver
from dns_inspector.models.inspection import InspectionSession
from dns_inspector.models.lookup_result import DnsStatus, LookupResult
from dns_inspector.models.profile import ExecutionSettings
from dns_inspector.models.resolver import DnsConfig
from dns_inspector.platform.command_runner import find_nslookup
from dns_inspector.services.export_service import ExportFormat
from dns_inspector.services.import_service import read_table
from dns_inspector.services.reports import dns_report
from dns_inspector.ui.main_window import MainWindow
from dns_inspector.ui.themes.theme import theme

log = logging.getLogger(__name__)


def run_self_check(window: MainWindow, context: AppContext, domain: str = "") -> list[str]:
    """Draw every main page in both themes, export and read files. Returns the problems."""
    problems = []
    for mode in ("light", "dark"):
        theme().apply(mode)
        for page in range(window.pages.count()):
            window.navigate(page)
            QApplication.processEvents()
            if window.grab().isNull():
                problems.append(f"Page {page} was not drawn in the {mode} theme")
    if QApplication.windowIcon().isNull() or theme().icon("folder").isNull():
        problems.append("The icons are missing")
    if not context.storage.layout.database.is_file():
        problems.append("The database was not created")
    missing = [p.name for p in PRESETS if not context.logos.provider(p.id, "")]
    if missing:
        problems.append(f"Provider logos are missing: {', '.join(missing)}")
    problems += _check_reports(context)
    engine = context.direct_planner.environment(()).engine  # asks curl for its version only
    log.info("Self-check curl: %s", engine.label)
    if engine.problem:
        problems.append(engine.problem)
    if not find_nslookup():
        problems.append("nslookup was not found")
    elif domain:
        problems += _check_lookup(domain)
    return problems


def _check_reports(context: AppContext) -> list[str]:
    """Synthetic data in a temporary folder; nothing is stored in the profile list."""
    session = InspectionSession(
        id="self-check",
        profile_id="self-check",
        profile_name="Self-check",
        started_at=utc_now(),
        domains=[],
        dns=DnsConfig(),
        settings=ExecutionSettings(),
    )
    report = dns_report(session, [LookupResult(0, "example.com", "example.com")])
    problems = []
    with tempfile.TemporaryDirectory() as folder:
        for fmt in ExportFormat:
            path = context.exports.export(Path(folder), fmt, report)[0]
            sheets = read_table(path).sheets or [None]  # a workbook starts with a summary
            if not any("example.com" in str(read_table(path, name).rows) for name in sheets):
                problems.append(f"The {fmt} report could not be read again")
    return problems


def _check_lookup(domain: str) -> list[str]:
    found = NslookupResolver().lookup(domain, None, 15, threading.Event())
    status, addresses = found.parsed.status, found.parsed.addresses
    log.info("Self-check lookup: %s, %d addresses", status.label, len(addresses))
    if status is DnsStatus.RESOLVED and addresses:
        return []
    return [f"The lookup ended with {status.label}"]
